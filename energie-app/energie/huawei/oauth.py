"""Huawei OAuth Connect: Freigabe je Eigentümer, vor allem für Steuerbefehle (VERTRAG-GEMEINSCHAFT 5.6, 6).

Warum: Steuer-Schnittstellen (Speicher, Ladeaufträge, Wirkleistung) gibt es laut Huawei Austria
(17.12.2026) nur über OAuth und nur für Wohnanlagen; jeder Eigentümer gibt die App selbst frei.
Die Anlagendaten kommen weiter über das API-Konto (client.py).

Ablauf nach [H26 3.1.2]; Parameter nach OAuth 2.0 (RFC 6749, Autorisierungscode):
1. POST /api/huawei/verbindung/start: Die App legt einen Einmal-Zustand an (nur sein SHA-256 steht in
   der Datenbank, gebunden an den angemeldeten Benutzer, 10 Minuten gültig) und gibt die Adresse der
   Huawei-Freigabeseite zurück (response_type=code, client_id, redirect_uri, state).
2. Der Eigentümer meldet sich bei FusionSolar an und gibt frei. Huawei leitet auf
   GET /api/huawei/verbindung/rueckruf?code=…&state=… zurück (oder mit `error`, wenn er ablehnt).
3. Die App löst den Zustand ein und tauscht den Code (5 Minuten gültig) gegen Zugangs-Token (60 Minuten)
   und Erneuerungs-Token (POST an die Token-Adresse, Formular, 10 s Zeitlimit).
4. `zugangstoken()` erneuert nur, wenn das Zugangs-Token abgelaufen ist oder in höchstens 300 s abläuft:
   Eine Erneuerung macht das alte Token sofort ungültig [H26 3.1.2]. Deshalb je Benutzer eine Sperre
   (zehn gleichzeitige Aufrufer lösen eine Erneuerung aus), und die neuen Tokens stehen in der
   Datenbank, bevor die Sperre frei wird. Lehnt Huawei das Erneuerungs-Token ab, ist die Verbindung weg.
   Die Sperre gilt je Prozess; die App läuft mit genau einem uvicorn-Prozess (Dockerfile).

Tokens sind vertraulich [H26 3.1.2]: In SQLite (Tabelle `huawei_token`) stehen sie nur mit AES-GCM
verschlüsselt (Schlüssel TOKEN_SCHLUESSEL, 12 Byte Zufalls-Nonce je Wert, gespeichert Nonce +
Geheimtext), mit `"{benutzer}|zugang"` bzw. `"{benutzer}|erneuerung"` als zusätzlichen Daten: Eine in
eine andere Zeile kopierte Spalte lässt sich nicht entschlüsseln. Tokens, Codes und Zustände stehen
nie in Protokollen, Antworten, Ausnahmetexten oder `repr`; der Rückruf löscht Code und Zustand
sogar aus der Zeile des Zugriffsprotokolls. Einen Widerruf bei Huawei schickt die App in dieser Runde
nicht; Trennen löscht die Tokens hier.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import logging
import re
import secrets
import weakref
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from .. import auth, bremse, config, datenbank
from .kontingent import KontingentStand, kontingent

log = logging.getLogger(__name__)

RUECKRUF_PFAD = "/api/huawei/verbindung/rueckruf"
ZUSTAND_GUELTIG = timedelta(minutes=10)
ERNEUERN_VOR = timedelta(seconds=300)     # erneuern, wenn das Zugangs-Token in höchstens 300 s abläuft
ZEITLIMIT_S = 10.0
STANDARD_GUELTIG_S = 3600                 # ANNAHME: fehlt expires_in, gilt die Doku (60 Minuten) [H26 3.1.2.3]
SCHLUESSEL_BYTES = 32
NONCE_BYTES = 12
START_JE_STUNDE = 10                      # Bremse für POST start (Vertrag 6.1 Nr. 15)

NICHT_EINGERICHTET = "Die Verbindung mit FusionSolar ist hier nicht eingerichtet."
# Huawei meldet die Ablehnung durch den Eigentümer mit error=10002 [H26 3.1.2.2], OAuth 2.0 mit access_denied
ABGELEHNT_VOM_EIGENTUEMER = frozenset({"10002", "access_denied"})
# Erneuerungs-Token ungültig: 400 invalid_grant (1110) [H26 8.1.2]; invalid_token (1106) wie beim Widerruf [H26 8.1.3]
TOKEN_UNGUELTIG = frozenset({"1110", "invalid_grant", "1106", "invalid_token"})
_FEHLERCODE = re.compile(r"[A-Za-z0-9_.-]{1,40}")
_ZUSTAND = re.compile(r"[A-Za-z0-9_-]{16,180}")       # höchstens 180 Zeichen [H26 3.1.2.2]
_CODE = re.compile(r"[\x21-\x7e]{1,2048}")            # druckbar, ohne Leerzeichen

SCHEMA = """
CREATE TABLE IF NOT EXISTS huawei_token (benutzer TEXT PRIMARY KEY, zugang BLOB NOT NULL, erneuerung BLOB NOT NULL,
  zugang_ablauf TEXT NOT NULL, verbunden_seit TEXT NOT NULL, erneuert_am TEXT);
CREATE TABLE IF NOT EXISTS oauth_zustand (zustand_hash TEXT PRIMARY KEY, benutzer TEXT NOT NULL, ablauf TEXT NOT NULL);
"""


class Verbindung(BaseModel):
    """GET /api/huawei/verbindung (Vertrag 4.6)."""
    verfuegbar: bool                 # OAuth eingerichtet (HUAWEI_OAUTH_CLIENT_ID, DATENQUELLE=huawei); Demo: False
    verbunden: bool
    seit: date | None
    basis: KontingentStand | None    # Zähler des Eigentümers heute, nur wenn verbunden
    steuerung: KontingentStand | None


class NichtVerbunden(Exception):
    """Für diesen Benutzer gibt es keine (gültige) Freigabe: Er muss die App in FusionSolar freigeben."""


class OAuthFehler(Exception):
    """Der OAuth-Dienst von Huawei war nicht erreichbar oder hat unbrauchbar geantwortet (Text ohne Geheimnisse)."""


class ZustandUngueltig(OAuthFehler):
    """Rückruf mit unbekanntem, abgelaufenem, schon benutztem oder fremdem Zustand."""


class _Abgelehnt(OAuthFehler):
    """Huawei lehnt Code oder Erneuerungs-Token ab (invalid_grant)."""


class _NichtLesbar(Exception):
    """Gespeichertes Token lässt sich nicht entschlüsseln (anderer Schlüssel oder fremde Zeile)."""


@dataclass(frozen=True)
class _Tokens:
    zugang: str = field(repr=False)
    erneuerung: str = field(repr=False)
    ablauf: datetime
    seit: datetime
    roh: bytes = field(repr=False, default=b"")   # gespeichertes Erneuerungs-Token, für bedingtes Ändern


# ------------------------------------------------------------------ Einstellungen

def verfuegbar() -> bool:
    """OAuth eingerichtet? Nur im Huawei-Betrieb; die Demo hat keine echten Eigentümer."""
    return config.DATENQUELLE == "huawei" and bool(config.HUAWEI_OAUTH_CLIENT_ID)


def _schluessel() -> bytes:
    """TOKEN_SCHLUESSEL: 32 Byte base64url (mit oder ohne '='). Die Meldungen nennen den Wert nie."""
    text = config.TOKEN_SCHLUESSEL
    erzeugen = ('Erzeugen mit: python -c "import base64, secrets; '
                'print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"')
    if not text:
        raise RuntimeError(f"TOKEN_SCHLUESSEL fehlt; er ist Pflicht, sobald HUAWEI_OAUTH_CLIENT_ID gesetzt ist. {erzeugen}")
    try:
        roh = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        raise RuntimeError(f"TOKEN_SCHLUESSEL ist kein base64url. {erzeugen}") from None
    if len(roh) != SCHLUESSEL_BYTES:
        raise RuntimeError(f"TOKEN_SCHLUESSEL muss genau {SCHLUESSEL_BYTES} Byte lang sein. {erzeugen}")
    return roh


def _adresse_pruefen(name: str) -> str:
    wert = getattr(config, name)
    if not wert:
        raise RuntimeError(f"{name} fehlt (nötig, sobald HUAWEI_OAUTH_CLIENT_ID gesetzt ist).")
    teile = urlsplit(wert)
    if teile.scheme != "https" or not teile.hostname or teile.username or teile.password or "#" in wert:
        raise RuntimeError(f"{name} muss eine https://-Adresse ohne Zugangsdaten und ohne # sein.")
    return wert


def einstellungen_pruefen() -> None:
    """Beim Start (Lebenszyklus in main.py): Ist HUAWEI_OAUTH_CLIENT_ID gesetzt, müssen Secret, Schlüssel
    und die drei https-Adressen stimmen, sonst RuntimeError. Ohne Client-ID ist OAuth aus."""
    if not config.HUAWEI_OAUTH_CLIENT_ID:
        return
    _schluessel()
    if not config.HUAWEI_OAUTH_CLIENT_SECRET:
        raise RuntimeError("HUAWEI_OAUTH_CLIENT_SECRET fehlt (nötig, sobald HUAWEI_OAUTH_CLIENT_ID gesetzt ist).")
    _adresse_pruefen("HUAWEI_OAUTH_AUTORISIERUNG_URL")
    if urlsplit(_adresse_pruefen("HUAWEI_OAUTH_TOKEN_URL")).query:
        raise RuntimeError("HUAWEI_OAUTH_TOKEN_URL darf keine Parameter enthalten [H26 8.1.2].")
    rueckruf = _adresse_pruefen("HUAWEI_OAUTH_RUECKRUF_URL")
    teile = urlsplit(rueckruf)
    # Huawei: höchstens 255 Zeichen, ohne "..", "redirect=" und "#", kein localhost [H26 3.1.1.1]
    if (len(rueckruf) > 255 or ".." in rueckruf or "redirect=" in rueckruf
            or "localhost" in (teile.hostname or "")):
        raise RuntimeError("HUAWEI_OAUTH_RUECKRUF_URL erfüllt die Regeln von Huawei nicht (höchstens 255 Zeichen, "
                           "ohne '..', 'redirect=', '#' und localhost).")
    if teile.path != RUECKRUF_PFAD or teile.query:
        raise RuntimeError(f"HUAWEI_OAUTH_RUECKRUF_URL muss https://<host>{RUECKRUF_PFAD} sein.")
    if config.DATENQUELLE != "huawei":
        log.warning("HUAWEI_OAUTH_CLIENT_ID ist gesetzt, OAuth gilt aber nur mit DATENQUELLE=huawei.")


# ------------------------------------------------------------------ Speicher und Verschlüsselung

def _db() -> datenbank.Datenbank:
    db = datenbank.datenbank()
    db.schema(SCHEMA)
    return db


def _jetzt() -> datetime:
    jetzt = config.jetzt()
    if jetzt.tzinfo is None:
        raise ValueError("config.jetzt() braucht eine Zeitzone")
    return jetzt.astimezone(config.ZEITZONE)


def _zeit_text(zeit: datetime) -> str:
    """ISO 8601 mit Versatz in Europe/Vienna (Vertrag 3)."""
    return zeit.astimezone(config.ZEITZONE).isoformat()


def _verschluesseln(benutzer: str, feld: str, klartext: str) -> bytes:
    nonce = secrets.token_bytes(NONCE_BYTES)
    return nonce + AESGCM(_schluessel()).encrypt(nonce, klartext.encode("utf-8"), f"{benutzer}|{feld}".encode("utf-8"))


def _entschluesseln(benutzer: str, feld: str, gespeichert: bytes) -> str:
    if not isinstance(gespeichert, bytes) or len(gespeichert) < NONCE_BYTES + 16:
        raise _NichtLesbar
    try:
        klartext = AESGCM(_schluessel()).decrypt(gespeichert[:NONCE_BYTES], gespeichert[NONCE_BYTES:],
                                                 f"{benutzer}|{feld}".encode("utf-8"))
    except InvalidTag:
        raise _NichtLesbar from None
    return klartext.decode("utf-8")


def _laden(benutzer: str) -> _Tokens | None:
    with _db().transaktion() as verbindung:
        zeile = verbindung.execute("SELECT zugang, erneuerung, zugang_ablauf, verbunden_seit FROM huawei_token "
                                   "WHERE benutzer = ?", (benutzer,)).fetchone()
    if zeile is None:
        return None
    try:
        return _Tokens(zugang=_entschluesseln(benutzer, "zugang", zeile[0]),
                       erneuerung=_entschluesseln(benutzer, "erneuerung", zeile[1]),
                       ablauf=datetime.fromisoformat(zeile[2]), seit=datetime.fromisoformat(zeile[3]),
                       roh=zeile[1])
    except (_NichtLesbar, ValueError):
        log.warning("Huawei-Freigabe von %r nicht lesbar (TOKEN_SCHLUESSEL geändert?); sie gilt als getrennt.",
                    benutzer)
        return None


def _neu_speichern(benutzer: str, tokens: _Tokens) -> None:
    """Neue Freigabe (Rückruf): ersetzt eine alte vollständig."""
    with _db().transaktion() as verbindung:
        verbindung.execute(
            "INSERT INTO huawei_token (benutzer, zugang, erneuerung, zugang_ablauf, verbunden_seit, erneuert_am) "
            "VALUES (?, ?, ?, ?, ?, NULL) ON CONFLICT (benutzer) DO UPDATE SET zugang = excluded.zugang, "
            "erneuerung = excluded.erneuerung, zugang_ablauf = excluded.zugang_ablauf, "
            "verbunden_seit = excluded.verbunden_seit, erneuert_am = NULL",
            (benutzer, _verschluesseln(benutzer, "zugang", tokens.zugang),
             _verschluesseln(benutzer, "erneuerung", tokens.erneuerung), _zeit_text(tokens.ablauf),
             _zeit_text(tokens.seit)))


def _erneuert_speichern(benutzer: str, alt: _Tokens, neu: _Tokens) -> bool:
    """Erneuerte Tokens speichern, nur wenn die Zeile noch die alte ist (nicht inzwischen getrennt)."""
    with _db().transaktion() as verbindung:
        return verbindung.execute(
            "UPDATE huawei_token SET zugang = ?, erneuerung = ?, zugang_ablauf = ?, erneuert_am = ? "
            "WHERE benutzer = ? AND erneuerung = ?",
            (_verschluesseln(benutzer, "zugang", neu.zugang), _verschluesseln(benutzer, "erneuerung", neu.erneuerung),
             _zeit_text(neu.ablauf), _zeit_text(_jetzt()), benutzer, alt.roh)).rowcount == 1


def _loeschen(benutzer: str, nur_wenn: bytes | None = None) -> None:
    with _db().transaktion() as verbindung:
        if nur_wenn is None:
            verbindung.execute("DELETE FROM huawei_token WHERE benutzer = ?", (benutzer,))
            verbindung.execute("DELETE FROM oauth_zustand WHERE benutzer = ?", (benutzer,))
        else:
            verbindung.execute("DELETE FROM huawei_token WHERE benutzer = ? AND erneuerung = ?", (benutzer, nur_wenn))


def _hash(zustand: str) -> str:
    return hashlib.sha256(zustand.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ Sperre je Benutzer

# Je Ereignisschleife eigene Sperren (asyncio.Lock gehört zu einer Schleife; Tests starten mehrere).
_SPERREN: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = weakref.WeakKeyDictionary()


def _sperre(benutzer: str) -> asyncio.Lock:
    schleife = asyncio.get_running_loop()
    sperren = _SPERREN.get(schleife)
    if sperren is None:
        sperren = _SPERREN[schleife] = {}
    return sperren.setdefault(benutzer, asyncio.Lock())


# ------------------------------------------------------------------ Huawei-OAuth-Dienst

async def _token_anfrage(daten: dict[str, str]) -> dict[str, Any]:
    """POST an die Token-Adresse (Formular, mit Client-ID und Secret) [H26 3.1.2.3]; liefert das JSON."""
    formular = {**daten, "client_id": config.HUAWEI_OAUTH_CLIENT_ID,
                "client_secret": config.HUAWEI_OAUTH_CLIENT_SECRET}
    try:
        # Zertifikat prüfen, keinen Weiterleitungen folgen (das Secret geht nur an diese Adresse).
        async with httpx.AsyncClient(timeout=ZEITLIMIT_S, verify=True, follow_redirects=False,
                                     headers={"Accept": "application/json"}) as http:
            antwort = await http.post(_adresse_pruefen("HUAWEI_OAUTH_TOKEN_URL"), data=formular)
    except httpx.HTTPError as fehler:
        raise OAuthFehler(f"OAuth-Dienst von Huawei nicht erreichbar ({type(fehler).__name__})") from None
    try:
        koerper = antwort.json()
    except ValueError:
        koerper = None
    if antwort.status_code == 200 and isinstance(koerper, dict):
        return koerper
    code = ""
    if isinstance(koerper, dict):
        for schluessel in ("error", "error_description"):
            wert = str(koerper.get(schluessel) or "")
            if wert in TOKEN_UNGUELTIG and antwort.status_code in (400, 401):
                raise _Abgelehnt(f"OAuth-Dienst von Huawei: HTTP {antwort.status_code}, {wert}")
        wert = str(koerper.get("error") or "")
        code = f", Fehler {wert}" if _FEHLERCODE.fullmatch(wert) else ""
    if antwort.status_code == 401:
        log.error("OAuth-Dienst von Huawei lehnt die App ab: HUAWEI_OAUTH_CLIENT_ID und _SECRET prüfen.")
    raise OAuthFehler(f"OAuth-Dienst von Huawei: HTTP {antwort.status_code}{code}")


def _tokens_aus(koerper: dict[str, Any], beginn: datetime, *, alt: _Tokens | None) -> _Tokens:
    """Antwort der Token-Adresse prüfen [H26 3.1.2.3]; Ablauf ab dem Senden der Anfrage gerechnet."""
    zugang = koerper.get("access_token")
    erneuerung = koerper.get("refresh_token")
    if erneuerung in (None, "") and alt is not None:
        erneuerung = alt.erneuerung   # ANNAHME: ohne neues Erneuerungs-Token bleibt das alte gültig
    if not (isinstance(zugang, str) and 0 < len(zugang) <= 8192 and isinstance(erneuerung, str)
            and 0 < len(erneuerung) <= 8192):
        raise OAuthFehler("OAuth-Dienst von Huawei: Antwort ohne gültige Tokens")
    art = koerper.get("token_type")
    if art is not None and str(art).lower() != "bearer":
        raise OAuthFehler("OAuth-Dienst von Huawei: unbekannte Token-Art")
    gueltig = koerper.get("expires_in", STANDARD_GUELTIG_S)
    try:
        sekunden = int(gueltig)
    except (TypeError, ValueError):
        sekunden = 0
    if not 0 < sekunden <= 30 * 86400:
        raise OAuthFehler("OAuth-Dienst von Huawei: ungültige Gültigkeitsdauer")
    return _Tokens(zugang=zugang, erneuerung=erneuerung, ablauf=beginn + timedelta(seconds=sekunden),
                   seit=alt.seit if alt is not None else beginn)


def _freigabe_text(koerper: dict[str, Any]) -> str:
    """Freigegebene Rechte (scope) für das Protokoll, ohne sonstigen Inhalt der Antwort."""
    rechte = [r for r in str(koerper.get("scope") or "").split() if _FEHLERCODE.fullmatch(r)]
    return " ".join(rechte) or "unbekannt"


# ------------------------------------------------------------------ Öffentliche Abläufe

def autorisierungs_adresse(benutzer: str) -> str:
    """Adresse der Freigabeseite von Huawei mit neuem Einmal-Zustand für `benutzer` [H26 3.1.2.2]."""
    if not verfuegbar():
        raise OAuthFehler(NICHT_EINGERICHTET)
    # Abweichung vom Vertrag (token_urlsafe): Huawei nennt für state nur Buchstaben und Ziffern
    # [H26 3.1.2.2]; 64 Hex-Zeichen haben dieselben 256 Bit.
    zustand = secrets.token_hex(32)
    jetzt = _jetzt()
    with _db().transaktion() as verbindung:
        abgelaufen = [h for h, ablauf in verbindung.execute("SELECT zustand_hash, ablauf FROM oauth_zustand")
                      if datetime.fromisoformat(ablauf) <= jetzt]
        verbindung.executemany("DELETE FROM oauth_zustand WHERE zustand_hash = ?", [(h,) for h in abgelaufen])
        verbindung.execute("INSERT INTO oauth_zustand (zustand_hash, benutzer, ablauf) VALUES (?, ?, ?)",
                           (_hash(zustand), benutzer, _zeit_text(jetzt + ZUSTAND_GUELTIG)))
    basis = _adresse_pruefen("HUAWEI_OAUTH_AUTORISIERUNG_URL")
    # Ohne scope: Es gelten die Rechte, die der Eigentümer auf der Seite wählt; ohne locale: Sprache des
    # Browsers (beides von Huawei empfohlen) [H26 3.1.2.2]. redirect_uri URL-kodiert.
    parameter = urlencode({"response_type": "code", "client_id": config.HUAWEI_OAUTH_CLIENT_ID,
                           "redirect_uri": _adresse_pruefen("HUAWEI_OAUTH_RUECKRUF_URL"), "state": zustand})
    return f"{basis}{'&' if urlsplit(basis).query else '?'}{parameter}"


def _zustand_einloesen(benutzer: str, zustand: str) -> None:
    """Zustand prüfen und verbrauchen: nur einmal, nur für denselben Benutzer, nur unverfallen."""
    if not isinstance(zustand, str) or not _ZUSTAND.fullmatch(zustand):
        raise ZustandUngueltig("Zustand ungültig")
    schluessel = _hash(zustand)
    with _db().transaktion() as verbindung:
        zeile = verbindung.execute("SELECT benutzer, ablauf FROM oauth_zustand WHERE zustand_hash = ?",
                                   (schluessel,)).fetchone()
        verbindung.execute("DELETE FROM oauth_zustand WHERE zustand_hash = ?", (schluessel,))
    if zeile is None:
        raise ZustandUngueltig("Zustand unbekannt oder schon benutzt")
    if not hmac.compare_digest(str(zeile[0]).encode("utf-8"), benutzer.encode("utf-8")):
        raise ZustandUngueltig("Zustand gehört zu einem anderen Benutzer")
    if datetime.fromisoformat(zeile[1]) <= _jetzt():
        raise ZustandUngueltig("Zustand abgelaufen")


async def rueckruf(benutzer: str, code: str, zustand: str) -> None:
    """Rückruf von Huawei: Zustand einlösen, Code gegen Tokens tauschen, verschlüsselt speichern."""
    if not verfuegbar():
        raise OAuthFehler(NICHT_EINGERICHTET)
    _zustand_einloesen(benutzer, zustand)
    if not isinstance(code, str) or not _CODE.fullmatch(code):
        raise OAuthFehler("Code ungültig")
    async with _sperre(benutzer):   # nie gleichzeitig mit einer Erneuerung desselben Benutzers
        beginn = _jetzt()
        koerper = await _token_anfrage({"grant_type": "authorization_code", "code": code,
                                        "redirect_uri": _adresse_pruefen("HUAWEI_OAUTH_RUECKRUF_URL")})
        _neu_speichern(benutzer, _tokens_aus(koerper, beginn, alt=None))
    log.info("FusionSolar-Freigabe gespeichert (Benutzer %r, Rechte: %s)", benutzer, _freigabe_text(koerper))


async def zugangstoken(benutzer: str) -> str:
    """Gültiges Zugangs-Token für Aufrufe im Namen des Eigentümers (Header `Authorization: Bearer …`).

    Erneuert nur, wenn es abgelaufen ist oder in höchstens ERNEUERN_VOR abläuft. NichtVerbunden: keine
    (lesbare) Freigabe, oder Huawei hat das Erneuerungs-Token abgelehnt (die Verbindung ist dann gelöscht).
    OAuthFehler: Huawei vorübergehend nicht erreichbar; die Freigabe bleibt."""
    if not verfuegbar():
        raise NichtVerbunden("OAuth ist nicht eingerichtet")
    async with _sperre(benutzer):
        tokens = _laden(benutzer)
        if tokens is None:
            raise NichtVerbunden("keine Freigabe gespeichert")
        beginn = _jetzt()
        if tokens.ablauf - beginn > ERNEUERN_VOR:
            return tokens.zugang
        try:
            koerper = await _token_anfrage({"grant_type": "refresh_token", "refresh_token": tokens.erneuerung})
        except _Abgelehnt:
            _loeschen(benutzer, nur_wenn=tokens.roh)
            log.warning("Huawei hat die Erneuerung abgelehnt: FusionSolar-Verbindung von %r getrennt.", benutzer)
            raise NichtVerbunden("Huawei hat die Freigabe nicht erneuert") from None
        neu = _tokens_aus(koerper, beginn, alt=tokens)
        if not _erneuert_speichern(benutzer, tokens, neu):
            raise NichtVerbunden("Verbindung wurde inzwischen getrennt")
        return neu.zugang


def status(benutzer: str) -> Verbindung:
    """Verbindung und heutige Zähler des Eigentümers (ohne Tokens)."""
    if not verfuegbar():
        return Verbindung(verfuegbar=False, verbunden=False, seit=None, basis=None, steuerung=None)
    tokens = _laden(benutzer)
    if tokens is None:
        return Verbindung(verfuegbar=True, verbunden=False, seit=None, basis=None, steuerung=None)
    zaehler = kontingent()
    return Verbindung(verfuegbar=True, verbunden=True, seit=tokens.seit.astimezone(config.ZEITZONE).date(),
                      basis=zaehler.stand(benutzer, "basis"), steuerung=zaehler.stand(benutzer, "steuerung"))


def trennen(benutzer: str) -> None:
    """Löscht Tokens und offene Zustände des Benutzers (kein Widerruf bei Huawei in dieser Runde)."""
    _loeschen(benutzer)
    _db().wal_leeren()      # Sicherheit (Gemeinschaft): die alten Tokens auch aus Datei und WAL
    log.info("FusionSolar-Verbindung von %r getrennt (lokal).", benutzer)


# ------------------------------------------------------------------ Endpunkte (Vertrag 6.1 Nr. 14 bis 17)

router = APIRouter(prefix="/api/huawei/verbindung", tags=["Huawei"])
AngemeldeterKunde = Annotated[auth.Kunde, Depends(auth.angemeldeter_kunde)]


@router.get("")
async def verbindung_lesen(kunde: AngemeldeterKunde) -> Verbindung:
    return status(kunde.benutzer)


@router.post("/start")
async def verbindung_starten(request: Request, kunde: AngemeldeterKunde) -> dict[str, str]:
    if not verfuegbar():
        raise HTTPException(409, NICHT_EINGERICHTET)
    bremse.bremsen(bremse.bremse_der_app(request, "huawei_start", 3600.0, START_JE_STUNDE), kunde.benutzer)
    return {"adresse": autorisierungs_adresse(kunde.benutzer)}


@router.get("/rueckruf", include_in_schema=False)
async def verbindung_rueckruf(request: Request, kunden: auth.Kundenverzeichnis) -> RedirectResponse:
    """Navigation von Huawei her: prüft die Anmeldung selbst und leitet immer weiter (303), ohne Details."""
    parameter = request.query_params
    code, zustand, fehler = parameter.get("code"), parameter.get("state"), parameter.get("error")
    # Code und Zustand nicht ins Zugriffsprotokoll: uvicorn schreibt die Zeile erst beim Antworten, aus
    # demselben Scope (Proxy-Protokolle davor siehe README).
    request.scope["query_string"] = b""
    return RedirectResponse(f"/#huawei/{await _rueckruf_ergebnis(request, kunden, code, zustand, fehler)}",
                            status_code=303)


async def _rueckruf_ergebnis(request: Request, kunden: dict[str, auth.Kunde], code: str | None,
                             zustand: str | None, fehler: str | None) -> str:
    try:
        kunde = await auth.angemeldeter_kunde(request, kunden)
    except HTTPException:
        return "fehler"
    if not verfuegbar():
        return "fehler"
    if fehler is not None:
        if zustand:
            try:
                _zustand_einloesen(kunde.benutzer, zustand)   # aufräumen; das Ergebnis zählt hier nicht
            except ZustandUngueltig:
                pass
        if not _FEHLERCODE.fullmatch(fehler):
            fehler = "unbekannt"
        log.info("FusionSolar-Freigabe nicht erteilt (error %s)", fehler)
        return "abgebrochen" if fehler in ABGELEHNT_VOM_EIGENTUEMER else "fehler"
    if not code or not zustand:
        return "fehler"
    try:
        await rueckruf(kunde.benutzer, code, zustand)
    except OAuthFehler as grund:
        log.warning("FusionSolar-Verbindung nicht hergestellt: %s", grund)
        return "fehler"
    except Exception:   # nie ein 500 bei einer Navigation; Ausnahmetexte enthalten keine Geheimnisse
        log.exception("FusionSolar-Verbindung nicht hergestellt")
        return "fehler"
    return "verbunden"


@router.delete("", status_code=204)
async def verbindung_trennen(kunde: AngemeldeterKunde) -> Response:
    trennen(kunde.benutzer)
    return Response(status_code=204)
