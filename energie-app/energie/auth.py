"""Kunden-Anmeldung (Prototyp): signiertes Sitzungs-Cookie, Kunden und Anlagen aus der Konfiguration.

Das Cookie enthält Benutzername und Ablaufzeit, signiert mit HMAC-SHA256 und ENERGIE_SECRET
(ohne Secret: zufälliger Schlüssel je Prozess). Welche Anlagen ein Kunde sieht, steht vorerst
in einer einfachen Zuordnung (ENERGIE_KUNDEN, bei DATENQUELLE=demo zusätzlich der Demo-Kunde),
später kommt sie aus dem CRM.

Endpunkte: POST /api/login {benutzer, passwort}, GET /api/ich, POST /api/logout.
Passwort-Hash für ENERGIE_KUNDEN erzeugen:  python -m energie.auth

Durchprobieren bremst `LoginBremse`: Nach zu vielen Fehlversuchen je IP-Adresse oder je
Benutzername antwortet POST /api/login eine Weile mit 429 (Retry-After), ohne das Passwort zu
prüfen. Die Zähler liegen im Arbeitsspeicher der App (je Prozess, ein Neustart setzt sie zurück).
Tests: frische App mit main.erstelle_app() oder app.dependency_overrides[auth.login_bremse] = ….
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import config

log = logging.getLogger(__name__)

COOKIE_NAME = "energie_sitzung"
ALLE_ANLAGEN = "*"          # in der Kundenliste: sieht alle Anlagen (nur FIX PV intern)
ITERATIONEN = 600_000       # PBKDF2-SHA256, Empfehlung OWASP
SECRET_MINDESTLAENGE = 32   # ENERGIE_SECRET: kürzere Schlüssel ließen sich aus einem Cookie erraten

# Login-Bremse: höchstens so viele Fehlversuche in BREMSE_ZEITRAUM Sekunden, dann 429.
BREMSE_ZEITRAUM = 15 * 60
BREMSE_JE_BENUTZER = 10     # je Benutzername, gleich ob es ihn gibt (sonst verriete die Bremse gültige Namen)
BREMSE_JE_IP = 30           # je IP-Adresse (IPv6: je /64-Netz), auch über verschiedene Benutzernamen
BREMSE_MAX_EINTRAEGE = 10_000

NICHT_ANGEMELDET = "Bitte melden Sie sich an."
FALSCHE_ANMELDUNG = "Benutzername oder Passwort ist falsch."
ZU_VIELE_VERSUCHE = "Zu viele Anmeldeversuche. Bitte warten Sie einige Minuten."


@dataclass(frozen=True)
class Kunde:
    benutzer: str
    name: str
    anlagen: frozenset[str]
    passwort_hash: str = field(default="", repr=False)

    def sieht(self, anlage_id: str) -> bool:
        return ALLE_ANLAGEN in self.anlagen or anlage_id in self.anlagen


# ------------------------------------------------------------------ Passwörter

def _b64(daten: bytes) -> str:
    return base64.urlsafe_b64encode(daten).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def passwort_hash_erzeugen(passwort: str, iterationen: int = ITERATIONEN) -> str:
    """Hash im Format pbkdf2_sha256:<iterationen>:<salz>:<hash> (ohne $, damit .env-Dateien ihn nicht umdeuten)."""
    salz = secrets.token_bytes(16)
    wert = hashlib.pbkdf2_hmac("sha256", passwort.encode(), salz, iterationen)
    return f"pbkdf2_sha256:{iterationen}:{_b64(salz)}:{_b64(wert)}"


def passwort_pruefen(passwort: str, passwort_hash: str) -> bool:
    try:
        verfahren, iterationen, salz, soll = passwort_hash.split(":")
        if verfahren != "pbkdf2_sha256":
            return False
        ist = hashlib.pbkdf2_hmac("sha256", passwort.encode(), _unb64(salz), int(iterationen))
        return hmac.compare_digest(ist, _unb64(soll))
    except ValueError:
        return False


@lru_cache(maxsize=1)
def _hash_fuer_unbekannte() -> str:
    return passwort_hash_erzeugen(secrets.token_urlsafe(16))


# ------------------------------------------------------------------ Kunden

# Demo-Zugang, nur bei DATENQUELLE=demo. Das Passwort ist öffentlich, ein schneller Hash genügt.
# Gemeinschaft (B1): dazu demo-3 (Haus Sonnenhof mit GEA, VERTRAG-GEMEINSCHAFT.md 9.1)
DEMO_KUNDE = Kunde(benutzer="demo", name="Familie Muster", anlagen=frozenset({"demo-1", "demo-2", "demo-3"}),
                   passwort_hash=passwort_hash_erzeugen("demo", iterationen=1_000))


def _benutzername(text: str) -> str:
    # Handy-Tastaturen schreiben das erste Zeichen gern groß: Groß/klein spielt keine Rolle.
    return text.strip().lower()


@lru_cache(maxsize=8)
def _kunden_aus_json(text: str) -> dict[str, Kunde]:
    if not text.strip():
        return {}
    try:
        kunden = {}
        for benutzer, eintrag in json.loads(text).items():
            anlagen = eintrag.get("anlagen", [])
            if isinstance(anlagen, str):
                anlagen = [anlagen]
            name = _benutzername(benutzer)
            kunden[name] = Kunde(benutzer=name, name=str(eintrag.get("name") or benutzer),
                                 anlagen=frozenset(str(a) for a in anlagen),
                                 passwort_hash=str(eintrag["passwort_hash"]))
    except (ValueError, KeyError, TypeError, AttributeError) as fehler:
        raise ValueError('ENERGIE_KUNDEN muss JSON der Form {"benutzer": {"name": "…", '
                         f'"passwort_hash": "…", "anlagen": ["…"]}}}} sein ({fehler!r}).') from None
    return kunden


def kunden_aus_config() -> dict[str, Kunde]:
    """Alle Kunden mit Zugang (Benutzername klein geschrieben -> Kunde)."""
    kunden = dict(_kunden_aus_json(config.KUNDEN_JSON))
    if config.DATENQUELLE == "demo":
        kunden[DEMO_KUNDE.benutzer] = DEMO_KUNDE
    return kunden


async def kundenverzeichnis() -> dict[str, Kunde]:
    """Abhängigkeit der Endpunkte. Tests: app.dependency_overrides[auth.kundenverzeichnis] = …"""
    return kunden_aus_config()


def einstellungen_pruefen() -> None:
    """Beim Start: Kundenliste lesbar und ENERGIE_SECRET nicht zu kurz (außer im Demo-Modus),
    sonst Fehler; Warnungen für unsichere Einstellungen."""
    kunden = kunden_aus_config()
    if not config.ENERGIE_SECRET:
        log.warning("ENERGIE_SECRET fehlt: zufälliger Schlüssel, Anmeldungen gelten nur bis zum Neustart.")
    elif len(config.ENERGIE_SECRET) < SECRET_MINDESTLAENGE:
        # Ein kurzer Schlüssel lässt sich aus einem einzigen gültigen Cookie offline erraten; damit
        # könnte jeder Kunde Sitzungen für andere Benutzer fälschen (auch für "*"-Zugänge).
        meldung = (f"ENERGIE_SECRET ist kürzer als {SECRET_MINDESTLAENGE} Zeichen. Erzeugen mit: "
                   'python3 -c "import secrets; print(secrets.token_urlsafe(48))"')
        if config.DATENQUELLE != "demo":
            raise RuntimeError(meldung)
        log.warning(meldung)
    if not config.COOKIE_SECURE:
        log.warning("COOKIE_SECURE ist aus: Sitzungs-Cookie auch über HTTP. Nur für lokale Tests.")
    if not kunden:
        log.warning("Keine Kunden konfiguriert (ENERGIE_KUNDEN): niemand kann sich anmelden.")


# ------------------------------------------------------------------ Sitzung

_PROZESS_SCHLUESSEL = secrets.token_bytes(32)


def _signatur(daten: str) -> bytes:
    schluessel = config.ENERGIE_SECRET.encode() if config.ENERGIE_SECRET else _PROZESS_SCHLUESSEL
    return hmac.new(schluessel, b"energie-sitzung:" + daten.encode("ascii"), hashlib.sha256).digest()


def sitzung_erzeugen(benutzer: str, jetzt: float | None = None) -> str:
    """Cookie-Wert <base64 JSON [benutzer, ablauf]>.<base64 HMAC>."""
    ablauf = int((time.time() if jetzt is None else jetzt) + config.SITZUNG_TAGE * 86400)
    daten = _b64(json.dumps([benutzer, ablauf]).encode())
    return f"{daten}.{_b64(_signatur(daten))}"


def sitzung_pruefen(wert: str, jetzt: float | None = None) -> str | None:
    """Benutzername aus einem echten, nicht abgelaufenen Cookie-Wert, sonst None."""
    daten, _, signatur = wert.partition(".")
    try:
        if not hmac.compare_digest(_unb64(signatur), _signatur(daten)):
            return None
        benutzer, ablauf = json.loads(_unb64(daten))
    except (ValueError, TypeError):
        return None
    if not isinstance(benutzer, str) or not isinstance(ablauf, int):
        return None
    if ablauf <= (time.time() if jetzt is None else jetzt):
        return None
    return benutzer


Kundenverzeichnis = Annotated[dict[str, Kunde], Depends(kundenverzeichnis)]


async def angemeldeter_kunde(request: Request, kunden: Kundenverzeichnis) -> Kunde:
    """Abhängigkeit: der angemeldete Kunde, sonst 401."""
    wert = request.cookies.get(COOKIE_NAME)
    benutzer = sitzung_pruefen(wert) if wert else None
    kunde = kunden.get(benutzer) if benutzer else None
    if kunde is None:
        raise HTTPException(401, NICHT_ANGEMELDET)
    return kunde


# ------------------------------------------------------------------ Login-Bremse

class LoginBremse:
    """Zählt Anmeldeversuche je IP-Adresse und je Benutzername in einem gleitenden Zeitfenster.

    `versuch()` prüft und zählt in einem Schritt (unter einer Sperre, login() läuft im Threadpool),
    damit auch gleichzeitige Anfragen nicht mehr als `je_…` Versuche durchbringen. Jeder Versuch
    zählt zunächst als Fehlversuch, `erfolg()` nimmt ihn zurück. Höchstens `max_eintraege`
    Schlüssel; die am längsten ruhenden fliegen zuerst. `uhr` ist in Tests ersetzbar.
    """

    def __init__(self, je_benutzer: int = BREMSE_JE_BENUTZER, je_ip: int = BREMSE_JE_IP,
                 zeitraum: float = BREMSE_ZEITRAUM, max_eintraege: int = BREMSE_MAX_EINTRAEGE,
                 uhr: Callable[[], float] = time.monotonic) -> None:
        self._grenzen = {"ip": je_ip, "benutzer": je_benutzer}
        self._zeitraum = zeitraum
        self._max = max_eintraege
        self._uhr = uhr
        self._sperre = threading.Lock()
        self._versuche: dict[tuple[str, str], deque[float]] = {}   # (Art, Wert) -> Zeitpunkte, Reihenfolge = zuletzt aktiv

    def _rest(self, zeiten: deque[float] | None, jetzt: float) -> float:
        """Wartezeit für einen Schlüssel: Fenster voll -> bis der älteste Versuch herausfällt."""
        if zeiten is None or len(zeiten) < zeiten.maxlen:
            return 0.0
        return max(zeiten[0] + self._zeitraum - jetzt, 0.0)

    def versuch(self, ip: str, benutzer: str) -> float:
        """Meldet einen Anmeldeversuch an. 0: erlaubt (und gezählt); sonst Sekunden bis zum nächsten Versuch."""
        schluessel = (("ip", ip), ("benutzer", benutzer))
        jetzt = self._uhr()
        with self._sperre:
            # Abgelaufene Einträge vorne wegräumen (Reihenfolge = zuletzt aktiv): IP und Name nicht länger als nötig halten.
            while self._versuche:
                aeltester = next(iter(self._versuche))
                zeiten = self._versuche[aeltester]
                if zeiten and zeiten[-1] > jetzt - self._zeitraum:
                    break
                del self._versuche[aeltester]
            warten = max(self._rest(self._versuche.get(s), jetzt) for s in schluessel)
            if warten > 0:
                return warten
            for s in schluessel:
                zeiten = self._versuche.pop(s, None) or deque(maxlen=self._grenzen[s[0]])
                zeiten.append(jetzt)
                self._versuche[s] = zeiten   # ans Ende: zuletzt aktiv
            while len(self._versuche) > self._max:
                del self._versuche[next(iter(self._versuche))]
        return 0.0

    def fehlschlag(self, ip: str, benutzer: str) -> None:
        """Nach einem Fehlversuch (schon gezählt): melden, wenn die Bremse jetzt greift."""
        jetzt = self._uhr()
        with self._sperre:
            ip_voll = self._rest(self._versuche.get(("ip", ip)), jetzt) > 0
            name_voll = self._rest(self._versuche.get(("benutzer", benutzer)), jetzt) > 0
        if ip_voll:
            log.warning("Login-Bremse: zu viele Fehlversuche von IP %s", ip)
        if name_voll:   # Benutzername nicht protokollieren: Oft steht dort versehentlich das Passwort.
            log.warning("Login-Bremse: zu viele Fehlversuche für einen Benutzernamen")

    def erfolg(self, ip: str, benutzer: str) -> None:
        """Anmeldung geglückt: Versuche dieses Benutzernamens verfallen. Bei der IP zählt nur dieser
        Versuch nicht; ältere Fehlversuche bleiben, sonst setzte ein eigener Zugang den Zähler zurück."""
        with self._sperre:
            self._versuche.pop(("benutzer", benutzer), None)
            zeiten = self._versuche.get(("ip", ip))
            if zeiten:
                zeiten.pop()


def _ip_fuer_bremse(request: Request) -> str:
    """Client-IP (hinter einem Proxy nur richtig mit FORWARDED_ALLOW_IPS, siehe .env.beispiel).
    IPv6 je /64-Netz: Ein Anschluss hat meist ein ganzes /64 und könnte sonst die Adresse wechseln."""
    host = request.client.host if request.client else ""
    try:
        adresse = ipaddress.ip_address(host)
    except ValueError:
        return host[:100] or "unbekannt"
    if adresse.version == 6:
        if adresse.ipv4_mapped is not None:
            return str(adresse.ipv4_mapped)
        return str(ipaddress.ip_network((adresse.packed, 64), strict=False))
    return str(adresse)


async def login_bremse(request: Request) -> LoginBremse:
    """Abhängigkeit: die Login-Bremse der App (je App eine, entsteht beim ersten Login)."""
    bremse = getattr(request.app.state, "login_bremse", None)
    if bremse is None:
        bremse = request.app.state.login_bremse = LoginBremse()
    return bremse


# ------------------------------------------------------------------ Endpunkte

router = APIRouter(prefix="/api", tags=["Anmeldung"])


class Anmeldedaten(BaseModel):
    benutzer: str = Field(max_length=200)
    passwort: str = Field(max_length=200)


def _ich(kunde: Kunde) -> dict[str, str]:
    return {"benutzer": kunde.benutzer, "name": kunde.name}


@router.post("/login")
def login(daten: Anmeldedaten, request: Request, response: Response, kunden: Kundenverzeichnis,
          bremse: Annotated[LoginBremse, Depends(login_bremse)]) -> dict[str, str]:
    # Bewusst "def": der Passwort-Hash kostet Rechenzeit und läuft so im Threadpool.
    # CSRF: Der Körper muss JSON mit Content-Type application/json sein (FastAPI strict_content_type,
    # in main.py ausdrücklich gesetzt). Das kann eine fremde Seite nur mit CORS-Vorabfrage senden,
    # die hier scheitert; zusätzlich lehnt main.py ändernde Anfragen fremder Seiten ab (Sec-Fetch-Site).
    name = _benutzername(daten.benutzer)
    ip = _ip_fuer_bremse(request)
    warten = bremse.versuch(ip, name)
    if warten > 0:
        # Ohne Passwortprüfung ablehnen: sonst verriete die Antwort trotz Bremse ein richtiges Passwort.
        raise HTTPException(429, ZU_VIELE_VERSUCHE, headers={"Retry-After": str(math.ceil(warten))})
    kunde = kunden.get(name)
    # Auch für unbekannte Namen einen Hash rechnen: gleiche Antwortzeit, gültige Namen bleiben geheim.
    richtig = passwort_pruefen(daten.passwort, kunde.passwort_hash if kunde else _hash_fuer_unbekannte())
    if kunde is None or not richtig:
        bremse.fehlschlag(ip, name)
        raise HTTPException(401, FALSCHE_ANMELDUNG)
    bremse.erfolg(ip, name)
    response.set_cookie(COOKIE_NAME, sitzung_erzeugen(kunde.benutzer), max_age=config.SITZUNG_TAGE * 86400,
                        path="/", httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    return _ich(kunde)


@router.get("/ich")
async def ich(kunde: Annotated[Kunde, Depends(angemeldeter_kunde)]) -> dict[str, str]:
    return _ich(kunde)


@router.post("/logout")
async def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    return {"status": "abgemeldet"}


if __name__ == "__main__":
    import getpass

    eingabe = getpass.getpass("Passwort: ")
    if eingabe != getpass.getpass("Wiederholen: "):
        raise SystemExit("Die Eingaben stimmen nicht überein.")
    print(passwort_hash_erzeugen(eingabe))
