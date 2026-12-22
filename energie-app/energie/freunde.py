"""Freunde (VERTRAG-GEMEINSCHAFT 0.2 Nr. 3–6, 4.5, 6.2, 9.2): Einladung per Link mit Einmal-Code,
Freundschaft erst nach Annahme, Freunde sehen nur einen gespeicherten Stand der Stufen.

- Einladung: Code `secrets.token_urlsafe(18)` (24 Zeichen) nur in der Antwort auf POST; gespeichert
  wird nur sein SHA-256. Der Code steht nie in einem Pfad (nur im Anker `#einladung/<code>` und in
  POST-Körpern), nie im Protokoll. 7 Tage gültig, einmal annehmbar; unbekannt, abgelaufen und
  verbraucht ergeben denselben 404-Text. Höchstens 10 offene Einladungen und 50 Freunde.
- Was Freunde sehen: je freigegebener Anlage den `stufen_stand` (Kategorie, Stufe, vorläufig, Wert nur
  mit `freunde_werte`), nie Gemeinschaft, Vergleich, Hebel, Anlagenname, Ort oder Anlagen-ID. Der Stand
  entsteht, wenn der Besitzer seine Einblicke abruft (`stufen_merken`, gerufen in main.py); das
  Ansehen von Freunden löst nie einen Huawei-Abruf aus.
- Konten mit Zugriff "*" (FIX PV intern) haben keine Freunde (403). Freundschaften mit Konten, die es
  nicht mehr gibt, fallen beim Lesen weg.
- Demo (`DATENQUELLE=demo`): vier erfundene Freunde des Demo-Kunden (`fiktiv`), angelegt beim Start
  und beim ersten Zugriff; ein entfernter kommt nach einem Neustart zurück.
- Aufräumen einmal täglich beim ersten Zugriff: Einladungen 30 Tage nach Ablauf bzw. Annahme,
  Stufen-Stände von Anlagen, die niemand mehr teilt.

Anzeigenamen und Codes kommen nie ins Protokoll.
Alles zu einem Benutzer löschen (Kunde entfernt, Art. 17 DSGVO):  python -m energie.freunde --loeschen <benutzer>
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import sqlite3
import unicodedata
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError

from . import auth, config, datenbank, einstellungen
from .bremse import ZU_VIELE_VERSUCHE, bremse_der_app, bremsen
from .einstellungen import KundenZeile
from .modelle import KategorieSchluessel, Stufen, StufenSchluessel

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS einladungen (id TEXT PRIMARY KEY, code_hash TEXT NOT NULL UNIQUE, von TEXT NOT NULL,
  erstellt TEXT NOT NULL, ablauf TEXT NOT NULL, angenommen_von TEXT, angenommen_am TEXT);
CREATE TABLE IF NOT EXISTS freundschaften (a TEXT NOT NULL, b TEXT NOT NULL, seit TEXT NOT NULL,
  PRIMARY KEY (a, b), CHECK (a < b));
CREATE TABLE IF NOT EXISTS stufen_stand (anlage_id TEXT PRIMARY KEY, stand TEXT NOT NULL, daten TEXT NOT NULL);
"""

GRENZE_EINLADUNGEN = 10
GRENZE_FREUNDE = 50
GUELTIGKEIT = timedelta(days=7)
AUFBEWAHREN = timedelta(days=30)     # Einladungen nach Ablauf bzw. Annahme, dann gelöscht
EINLADUNGEN_FENSTER_S, EINLADUNGEN_HOECHSTENS = 24 * 3600, 20   # POST /einladungen: 20 je Tag
CODE_FENSTER_S, CODE_HOECHSTENS = 3600, 20                      # prüfen + annehmen: zusammen 20 je Stunde

CODE_MUSTER = re.compile(r"[A-Za-z0-9_-]{24}")
ID_MUSTER = re.compile(r"[0-9a-f]{12}")
KENNUNG_MUSTER = re.compile(r"[A-Za-z0-9_-]{12}")
FIKTIV = "fiktiv:"                   # Präfix der Benutzer und Anlagen der Demo-Freunde

KEINE_FREUNDE = "Für dieses Konto gibt es keine Freunde."
EINLADUNG_UNGUELTIG = "Diese Einladung ist ungültig oder abgelaufen."
EINLADUNG_WEG = "Diese Einladung gibt es nicht mehr."
FREUNDSCHAFT_WEG = "Diese Freundschaft gibt es nicht mehr."
EINLADUNGEN_VOLL = "Sie haben bereits 10 offene Einladungen. Bitte löschen Sie zuerst eine."
FREUNDE_VOLL = "Sie haben bereits 50 Freunde."
EINLADER_VOLL = "Diese Einladung kann nicht angenommen werden, weil schon 50 Freunde eingetragen sind."
SCHON_BEFREUNDET = "Sie sind bereits befreundet."
EIGENE_EINLADUNG = "Das ist Ihre eigene Einladung."
ZU_VIELE_EINLADUNGEN = "Heute wurden schon viele Einladungen erstellt. Bitte versuchen Sie es morgen wieder."


# ------------------------------------------------------------------ Modelle (4.5)

class FreundStufe(BaseModel):
    kategorie: KategorieSchluessel      # nie "gemeinschaft"
    name: str
    stufe: StufenSchluessel | None
    stufe_nummer: int
    vorlaeufig: bool
    wert_text: str | None               # None, wenn der Freund keine Werte teilt


class FreundAnlage(BaseModel):
    bezeichnung: str                    # "Anlage" bzw. "Anlage 1", "Anlage 2" (nach Anlagen-ID sortiert)
    stand: date | None                  # None: noch kein Stand gespeichert
    stufen: list[FreundStufe]


class Freund(BaseModel):
    kennung: str                        # zufällig, 12 Zeichen [A-Za-z0-9_-]; nie der Login-Name
    anzeigename: str
    seit: date
    werte_sichtbar: bool
    fiktiv: bool                        # Demo-Freund
    anlagen: list[FreundAnlage]


class Einladung(BaseModel):
    id: str                             # 12 Hex-Zeichen
    erstellt: datetime
    ablauf: datetime                    # erstellt + 7 Tage


class NeueEinladung(Einladung):
    code: str                           # nur in dieser Antwort


class EinladungVorschau(BaseModel):
    von_anzeigename: str
    ablauf: datetime


class FreundeUebersicht(BaseModel):
    ich: dict                           # {"kennung": str, "anzeigename": str}
    freunde: list[Freund]               # nach Anzeigename sortiert
    einladungen: list[Einladung]        # eigene offene
    grenzen: dict                       # {"einladungen": 10, "freunde": 50}


class CodeKoerper(BaseModel):
    code: str                           # Format prüft der Endpunkt (falsch → 404, nicht 422)


# ------------------------------------------------------------------ Datenbank

def _db() -> datenbank.Datenbank:
    """Datenbank mit allen Tabellen der Freunde; räumt einmal täglich auf und legt im Demo-Modus
    beim ersten Zugriff die Demo-Freunde an (je Instanz einmal, also je Start)."""
    instanz = einstellungen.db()
    instanz.schema(SCHEMA)
    jetzt = config.jetzt()
    if instanz.merker.get("freunde.aufgeraeumt") != jetzt.date():
        with instanz.transaktion() as verbindung:
            _aufraeumen(verbindung, jetzt, auth.kunden_aus_config())
        instanz.wal_leeren()                # Sicherheit (Gemeinschaft): Gelöschtes auch aus Datei und WAL
        instanz.merker["freunde.aufgeraeumt"] = jetzt.date()
    if config.DATENQUELLE == "demo" and not instanz.merker.get("freunde.demo"):
        with instanz.transaktion() as verbindung:
            _demo_freunde_schreiben(verbindung, jetzt)
        instanz.merker["freunde.demo"] = True
    return instanz


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def _zeit(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _sichtbar(eintrag: KundenZeile, kunden: dict[str, auth.Kunde]) -> bool:
    """Kann dieses Konto Freund sein? Fiktive nur in der Demo; echte nur mit Zugang, ohne "*"."""
    if eintrag.fiktiv:
        return config.DATENQUELLE == "demo"
    kunde = kunden.get(eintrag.benutzer)
    return kunde is not None and auth.ALLE_ANLAGEN not in kunde.anlagen


def _freundschaften(verbindung: sqlite3.Connection, benutzer: str,
                    kunden: dict[str, auth.Kunde]) -> Iterator[tuple[KundenZeile, str]]:
    """(Zeile des Freundes, seit) für jede Freundschaft mit einem Konto, das es noch gibt."""
    zeilen = verbindung.execute("SELECT a, b, seit FROM freundschaften WHERE a = ? OR b = ?",
                                (benutzer, benutzer)).fetchall()
    for a, b, seit in zeilen:
        anderer = einstellungen.zeile(verbindung, b if a == benutzer else a)
        if anderer is not None and _sichtbar(anderer, kunden):
            yield anderer, seit


def _anzahl_freunde(verbindung: sqlite3.Connection, benutzer: str, kunden: dict[str, auth.Kunde]) -> int:
    return sum(1 for _ in _freundschaften(verbindung, benutzer, kunden))


def _freigegeben(eintrag: KundenZeile, kunden: dict[str, auth.Kunde]) -> list[str]:
    """Anlagen, die dieses Konto für Freunde freigibt, nach ID sortiert (fiktive ohne Abgleich)."""
    if eintrag.fiktiv:
        return sorted(eintrag.freunde_anlagen or ())
    kunde = kunden.get(eintrag.benutzer)
    eigene = einstellungen.eigene_anlagen(kunde) if kunde is not None else []
    if eintrag.freunde_anlagen is None:
        return eigene
    return [a for a in eigene if a in eintrag.freunde_anlagen]


def _geteilt(verbindung: sqlite3.Connection, anlage_id: str, kunden: dict[str, auth.Kunde]) -> bool:
    """Gibt ein Kunde mit ausdrücklichem Zugriff diese Anlage frei und hat mindestens einen Freund?"""
    for kunde in kunden.values():
        if anlage_id not in kunde.anlagen or auth.ALLE_ANLAGEN in kunde.anlagen:
            continue
        eintrag = einstellungen.zeile(verbindung, kunde.benutzer)
        if eintrag is None or anlage_id not in _freigegeben(eintrag, kunden):
            continue
        if _anzahl_freunde(verbindung, kunde.benutzer, kunden):
            return True
    return False


def staende_aufraeumen(verbindung: sqlite3.Connection, anlagen: Iterable[str],
                       kunden: dict[str, auth.Kunde]) -> None:
    """Löscht den Stufen-Stand der genannten Anlagen, die niemand mehr mit einem Freund teilt
    (nach dem Beenden einer Freundschaft oder einer geänderten Freigabe)."""
    for anlage_id in set(anlagen):
        if not _geteilt(verbindung, anlage_id, kunden):
            verbindung.execute("DELETE FROM stufen_stand WHERE anlage_id = ?", (anlage_id,))


def _aufraeumen(verbindung: sqlite3.Connection, jetzt: datetime, kunden: dict[str, auth.Kunde]) -> None:
    grenze = jetzt - AUFBEWAHREN
    weg = []
    for einladung_id, ablauf, angenommen_am in verbindung.execute(
            "SELECT id, ablauf, angenommen_am FROM einladungen").fetchall():
        try:
            if _zeit(angenommen_am or ablauf) < grenze:
                weg.append((einladung_id,))
        except ValueError:
            weg.append((einladung_id,))
    verbindung.executemany("DELETE FROM einladungen WHERE id = ?", weg)
    demo = config.DATENQUELLE == "demo"
    staende = [a for (a,) in verbindung.execute("SELECT anlage_id FROM stufen_stand").fetchall()
               if not (demo and a.startswith(FIKTIV))]
    staende_aufraeumen(verbindung, staende, kunden)
    if weg:
        log.info("Freunde: %d alte Einladungen gelöscht", len(weg))


# ------------------------------------------------------------------ Lesen

def _sortierschluessel(text: str) -> tuple[str, str]:
    """Deutsche Sortierung ohne Locale: Umlaute wie Grundbuchstaben (DIN 5007-1), ß wie ss."""
    zerlegt = unicodedata.normalize("NFKD", text.casefold())
    return "".join(z for z in zerlegt if not unicodedata.combining(z)), text


def _stufen_aus_stand(daten: str, werte: bool) -> list[FreundStufe]:
    try:
        roh = json.loads(daten)
    except ValueError:
        log.warning("stufen_stand: ungültiges JSON, Stand ignoriert")
        return []
    stufen = []
    for eintrag in roh if isinstance(roh, list) else []:
        try:
            stufe = FreundStufe.model_validate(eintrag)
        except ValidationError:
            continue
        if stufe.kategorie == "gemeinschaft":
            continue
        stufen.append(stufe if werte else stufe.model_copy(update={"wert_text": None}))
    return stufen


def _freund(verbindung: sqlite3.Connection, eintrag: KundenZeile, seit: str,
            kunden: dict[str, auth.Kunde]) -> Freund:
    if eintrag.fiktiv:
        name = eintrag.anzeigename or eintrag.kennung
    else:
        name = eintrag.anzeigename or kunden[eintrag.benutzer].name
    anlagen = _freigegeben(eintrag, kunden)
    freund_anlagen = []
    for nummer, anlage_id in enumerate(anlagen, start=1):
        stand = verbindung.execute("SELECT stand, daten FROM stufen_stand WHERE anlage_id = ?",
                                   (anlage_id,)).fetchone()
        freund_anlagen.append(FreundAnlage(
            bezeichnung="Anlage" if len(anlagen) == 1 else f"Anlage {nummer}",
            stand=date.fromisoformat(stand[0]) if stand else None,
            stufen=_stufen_aus_stand(stand[1], eintrag.freunde_werte) if stand else []))
    return Freund(kennung=eintrag.kennung, anzeigename=name, seit=_zeit(seit).astimezone(config.ZEITZONE).date(),
                  werte_sichtbar=eintrag.freunde_werte, fiktiv=eintrag.fiktiv, anlagen=freund_anlagen)


def _offene_einladungen(verbindung: sqlite3.Connection, benutzer: str, jetzt: datetime) -> list[Einladung]:
    offen = []
    for einladung_id, erstellt, ablauf in verbindung.execute(
            "SELECT id, erstellt, ablauf FROM einladungen WHERE von = ? AND angenommen_von IS NULL",
            (benutzer,)).fetchall():
        if _zeit(ablauf) > jetzt:
            offen.append(Einladung(id=einladung_id, erstellt=_zeit(erstellt), ablauf=_zeit(ablauf)))
    return sorted(offen, key=lambda e: e.erstellt)


# ------------------------------------------------------------------ Für main.py (B1)

def stufen_merken(anlage_id: str, stufen: Stufen | None) -> None:
    """Nach dem Rechnen der Einblicke (Route 2): speichert den Stand der Stufen, den Freunde sehen.

    Nur wenn die Anlage mit mindestens einem Freund geteilt ist, nur bei Änderung, ohne Gemeinschaft.
    `stufen` None (Einblicke vorläufig): der alte Stand bleibt. Nicht mehr geteilt: Stand gelöscht.
    Fehler werden nur protokolliert, die Einblicke kommen trotzdem."""
    if stufen is None:
        return
    try:
        kunden = auth.kunden_aus_config()
        with _db().transaktion() as verbindung:
            if not _geteilt(verbindung, anlage_id, kunden):
                verbindung.execute("DELETE FROM stufen_stand WHERE anlage_id = ?", (anlage_id,))
                return
            liste = [FreundStufe(kategorie=k.schluessel, name=k.name, stufe=k.stufe, stufe_nummer=k.stufe_nummer,
                                 vorlaeufig=k.vorlaeufig, wert_text=k.wert_text).model_dump(mode="json")
                     for k in stufen.kategorien if k.schluessel != "gemeinschaft"]
            daten = json.dumps(liste, ensure_ascii=False, separators=(",", ":"))
            stand = stufen.stand.isoformat()
            alt = verbindung.execute("SELECT stand, daten FROM stufen_stand WHERE anlage_id = ?",
                                     (anlage_id,)).fetchone()
            if alt is None or tuple(alt) != (stand, daten):
                verbindung.execute("INSERT INTO stufen_stand (anlage_id, stand, daten) VALUES (?, ?, ?) "
                                   "ON CONFLICT (anlage_id) DO UPDATE SET stand = excluded.stand, daten = excluded.daten",
                                   (anlage_id, stand, daten))
    except Exception:
        log.exception("Stufen-Stand für Anlage %r nicht gespeichert", anlage_id)


# ------------------------------------------------------------------ Demo (9.2)

DEMO_KUNDE = auth.DEMO_KUNDE.benutzer
_KATEGORIEN = (("unabhaengigkeit", "Unabhängigkeit", "%"), ("direktnutzung", "Direktnutzung", "%"),
               ("winter", "Winter", "%"), ("lebensleistung", "Lebensleistung", "Sonnenjahre"))
_STUFEN_NUMMER = {"bronze": 1, "silber": 2, "gold": 3, "platin": 4, "diamant": 5}
# Kennung, Anzeigename, Werte sichtbar, Tage seit der Freundschaft, je Anlage vier Stufen
# (Unabhängigkeit, Direktnutzung, Winter, Lebensleistung) als (Stufe, Wert, vorläufig)
DEMO_FREUNDE = (
    ("beispiel0001", "Familie Morgenrot", True, 280, (
        (("platin", 71.4, False), ("silber", 52.8, False), ("gold", 38.0, False), ("silber", 3.4, False)),
        (("gold", 58.0, False), ("silber", 50.4, False), ("silber", 27.9, False), ("bronze", 1.1, False)))),
    ("beispiel0002", "Hof Sonnseite", False, 230, (
        (("gold", None, False), ("bronze", None, False), ("silber", None, False), ("gold", None, False)),)),
    ("beispiel0003", "WG Lichtblick", False, 120, (
        (("bronze", None, False), ("gold", None, False), ("bronze", None, True), ("bronze", None, False)),)),
    ("beispiel0004", "Familie Abendrot", True, 44, (
        (("silber", 45.2, False), ("bronze", 41.0, False), (None, 12.3, False), ("bronze", 1.2, False)),)),
)


def _demo_stufen(werte: tuple) -> list[dict]:
    stufen = []
    for (schluessel, name, einheit), (stufe, wert, vorlaeufig) in zip(_KATEGORIEN, werte, strict=True):
        text = None if wert is None else f"{wert:.1f}".replace(".", ",") + f" {einheit}"
        stufen.append(FreundStufe(kategorie=schluessel, name=name, stufe=stufe,
                                  stufe_nummer=_STUFEN_NUMMER.get(stufe, 0), vorlaeufig=vorlaeufig,
                                  wert_text=text).model_dump(mode="json"))
    return stufen


def _demo_freunde_schreiben(verbindung: sqlite3.Connection, jetzt: datetime) -> None:
    """Idempotent: legt die Demo-Freunde an bzw. setzt sie auf den Stand von heute zurück."""
    for kennung, name, werte, tage, anlagen in DEMO_FREUNDE:
        benutzer = FIKTIV + kennung
        ids = [f"{FIKTIV}{kennung}:{nummer}" for nummer in range(1, len(anlagen) + 1)]
        try:
            verbindung.execute(
                "INSERT INTO kunden (benutzer, kennung, anzeigename, angebote, freunde_werte, freunde_anlagen, fiktiv, "
                "geaendert) VALUES (?, ?, ?, 1, ?, ?, 1, ?) ON CONFLICT (benutzer) DO UPDATE SET "
                "kennung = excluded.kennung, anzeigename = excluded.anzeigename, freunde_werte = excluded.freunde_werte, "
                "freunde_anlagen = excluded.freunde_anlagen, fiktiv = 1, geaendert = excluded.geaendert",
                (benutzer, kennung, name, int(werte), json.dumps(ids), jetzt.isoformat(timespec="seconds")))
        except sqlite3.IntegrityError:   # Kennung zufällig schon vergeben (praktisch ausgeschlossen)
            log.warning("Demo-Freund %s nicht angelegt: Kennung belegt", kennung)
            continue
        for anlage_id, stufen in zip(ids, anlagen, strict=True):
            verbindung.execute(
                "INSERT INTO stufen_stand (anlage_id, stand, daten) VALUES (?, ?, ?) ON CONFLICT (anlage_id) "
                "DO UPDATE SET stand = excluded.stand, daten = excluded.daten",
                (anlage_id, jetzt.date().isoformat(),
                 json.dumps(_demo_stufen(stufen), ensure_ascii=False, separators=(",", ":"))))
        a, b = sorted((DEMO_KUNDE, benutzer))
        verbindung.execute("INSERT INTO freundschaften (a, b, seit) VALUES (?, ?, ?) ON CONFLICT (a, b) "
                           "DO UPDATE SET seit = excluded.seit",
                           (a, b, (jetzt - timedelta(days=tage)).isoformat(timespec="seconds")))


def demo_freunde_anlegen() -> None:
    """Beim Start (Lebenszyklus): öffnet die Tabellen, räumt auf und legt im Demo-Modus die
    Demo-Freunde an (idempotent; ohne Lebenszyklus geschieht das beim ersten Zugriff)."""
    _db()


# ------------------------------------------------------------------ API

router = APIRouter(prefix="/api", tags=["Freunde"])
AngemeldeterKunde = Annotated[auth.Kunde, Depends(auth.angemeldeter_kunde)]


def _mit_freunden(kunde: auth.Kunde) -> None:
    if auth.ALLE_ANLAGEN in kunde.anlagen:
        raise HTTPException(403, KEINE_FREUNDE)


def _gueltige_einladung(verbindung: sqlite3.Connection, code: str, jetzt: datetime,
                        kunden: dict[str, auth.Kunde]) -> tuple[str, KundenZeile, datetime]:
    """(id, Zeile des Einladenden, Ablauf) einer offenen Einladung; sonst 404 mit immer demselben Text."""
    if not CODE_MUSTER.fullmatch(code):
        raise HTTPException(404, EINLADUNG_UNGUELTIG)
    roh = verbindung.execute("SELECT id, von, ablauf, angenommen_von FROM einladungen WHERE code_hash = ?",
                             (code_hash(code),)).fetchone()
    if roh is None or roh[3] is not None or _zeit(roh[2]) <= jetzt:
        raise HTTPException(404, EINLADUNG_UNGUELTIG)
    von = einstellungen.zeile(verbindung, roh[1])
    if von is None or von.fiktiv or not _sichtbar(von, kunden):
        raise HTTPException(404, EINLADUNG_UNGUELTIG)
    return roh[0], von, _zeit(roh[2])


def _anzeigename(eintrag: KundenZeile, kunden: dict[str, auth.Kunde]) -> str:
    kunde = kunden.get(eintrag.benutzer)
    return eintrag.anzeigename or (kunde.name if kunde else eintrag.kennung)


@router.get("/freunde")
def freunde_abrufen(kunde: AngemeldeterKunde, kunden: auth.Kundenverzeichnis) -> FreundeUebersicht:
    _mit_freunden(kunde)
    jetzt = config.jetzt()
    with _db().transaktion() as verbindung:
        ich = einstellungen.zeile_sichern(verbindung, kunde)
        freunde = [_freund(verbindung, eintrag, seit, kunden)
                   for eintrag, seit in _freundschaften(verbindung, kunde.benutzer, kunden)]
        offen = _offene_einladungen(verbindung, kunde.benutzer, jetzt)
    freunde.sort(key=lambda f: (_sortierschluessel(f.anzeigename), f.kennung))
    return FreundeUebersicht(ich={"kennung": ich.kennung, "anzeigename": ich.anzeigename or kunde.name},
                             freunde=freunde, einladungen=offen,
                             grenzen={"einladungen": GRENZE_EINLADUNGEN, "freunde": GRENZE_FREUNDE})


@router.post("/freunde/einladungen", status_code=201)
def einladung_erstellen(request: Request, kunde: AngemeldeterKunde,
                        kunden: auth.Kundenverzeichnis) -> NeueEinladung:
    _mit_freunden(kunde)
    bremsen(bremse_der_app(request, "einladungen", EINLADUNGEN_FENSTER_S, EINLADUNGEN_HOECHSTENS),
            kunde.benutzer, ZU_VIELE_EINLADUNGEN)
    jetzt = config.jetzt().replace(microsecond=0)
    code = secrets.token_urlsafe(18)
    with _db().transaktion() as verbindung:
        einstellungen.zeile_sichern(verbindung, kunde)
        if len(_offene_einladungen(verbindung, kunde.benutzer, jetzt)) >= GRENZE_EINLADUNGEN:
            raise HTTPException(409, EINLADUNGEN_VOLL)
        if _anzahl_freunde(verbindung, kunde.benutzer, kunden) >= GRENZE_FREUNDE:
            raise HTTPException(409, FREUNDE_VOLL)
        for _ in range(5):
            einladung_id = secrets.token_hex(6)
            if verbindung.execute("SELECT 1 FROM einladungen WHERE id = ?", (einladung_id,)).fetchone() is None:
                break
        verbindung.execute(
            "INSERT INTO einladungen (id, code_hash, von, erstellt, ablauf) VALUES (?, ?, ?, ?, ?)",
            (einladung_id, code_hash(code), kunde.benutzer, jetzt.isoformat(), (jetzt + GUELTIGKEIT).isoformat()))
    return NeueEinladung(id=einladung_id, code=code, erstellt=jetzt, ablauf=jetzt + GUELTIGKEIT)


@router.delete("/freunde/einladungen/{einladung_id}", status_code=204)
def einladung_loeschen(einladung_id: str, kunde: AngemeldeterKunde) -> Response:
    if not ID_MUSTER.fullmatch(einladung_id):
        raise HTTPException(404, EINLADUNG_WEG)
    with _db().transaktion() as verbindung:
        geloescht = verbindung.execute(
            "DELETE FROM einladungen WHERE id = ? AND von = ? AND angenommen_von IS NULL",
            (einladung_id, kunde.benutzer)).rowcount
    if not geloescht:
        raise HTTPException(404, EINLADUNG_WEG)
    return Response(status_code=204)


@router.post("/freunde/einladung/pruefen")
def einladung_pruefen(daten: CodeKoerper, request: Request, kunde: AngemeldeterKunde,
                      kunden: auth.Kundenverzeichnis) -> EinladungVorschau:
    _mit_freunden(kunde)
    bremsen(bremse_der_app(request, "einladung_code", CODE_FENSTER_S, CODE_HOECHSTENS), kunde.benutzer,
            ZU_VIELE_VERSUCHE)
    with _db().transaktion() as verbindung:
        _, von, ablauf = _gueltige_einladung(verbindung, daten.code, config.jetzt(), kunden)
        if von.benutzer == kunde.benutzer:
            raise HTTPException(422, EIGENE_EINLADUNG)
        return EinladungVorschau(von_anzeigename=_anzeigename(von, kunden), ablauf=ablauf)


@router.post("/freunde/einladung/annehmen")
def einladung_annehmen(daten: CodeKoerper, request: Request, kunde: AngemeldeterKunde,
                       kunden: auth.Kundenverzeichnis) -> Freund:
    _mit_freunden(kunde)
    bremsen(bremse_der_app(request, "einladung_code", CODE_FENSTER_S, CODE_HOECHSTENS), kunde.benutzer,
            ZU_VIELE_VERSUCHE)
    jetzt = config.jetzt().replace(microsecond=0)
    with _db().transaktion() as verbindung:
        einladung_id, von, _ = _gueltige_einladung(verbindung, daten.code, jetzt, kunden)
        if von.benutzer == kunde.benutzer:
            raise HTTPException(422, EIGENE_EINLADUNG)
        einstellungen.zeile_sichern(verbindung, kunde)
        a, b = sorted((kunde.benutzer, von.benutzer))
        if verbindung.execute("SELECT 1 FROM freundschaften WHERE a = ? AND b = ?", (a, b)).fetchone():
            raise HTTPException(409, SCHON_BEFREUNDET)
        if _anzahl_freunde(verbindung, kunde.benutzer, kunden) >= GRENZE_FREUNDE:
            raise HTTPException(409, FREUNDE_VOLL)
        if _anzahl_freunde(verbindung, von.benutzer, kunden) >= GRENZE_FREUNDE:
            raise HTTPException(409, EINLADER_VOLL)
        verbraucht = verbindung.execute(
            "UPDATE einladungen SET angenommen_von = ?, angenommen_am = ? WHERE id = ? AND angenommen_von IS NULL",
            (kunde.benutzer, jetzt.isoformat(), einladung_id)).rowcount
        if verbraucht != 1:
            raise HTTPException(404, EINLADUNG_UNGUELTIG)
        seit = jetzt.isoformat()
        verbindung.execute("INSERT INTO freundschaften (a, b, seit) VALUES (?, ?, ?)", (a, b, seit))
        return _freund(verbindung, von, seit, kunden)


@router.delete("/freunde/{kennung}", status_code=204)
def freund_entfernen(kennung: str, kunde: AngemeldeterKunde, kunden: auth.Kundenverzeichnis) -> Response:
    """Beide Seiten dürfen beenden; offene Einladungen bleiben."""
    if not KENNUNG_MUSTER.fullmatch(kennung):
        raise HTTPException(404, FREUNDSCHAFT_WEG)
    with _db().transaktion() as verbindung:
        roh = verbindung.execute("SELECT benutzer FROM kunden WHERE kennung = ?", (kennung,)).fetchone()
        if roh is None or roh[0] == kunde.benutzer:
            raise HTTPException(404, FREUNDSCHAFT_WEG)
        anderer = roh[0]
        a, b = sorted((kunde.benutzer, anderer))
        if not verbindung.execute("DELETE FROM freundschaften WHERE a = ? AND b = ?", (a, b)).rowcount:
            raise HTTPException(404, FREUNDSCHAFT_WEG)
        betroffen = einstellungen.eigene_anlagen(kunde)
        if anderer in kunden:
            betroffen += einstellungen.eigene_anlagen(kunden[anderer])
        staende_aufraeumen(verbindung, betroffen, kunden)
    return Response(status_code=204)


# ------------------------------------------------------------------ Löschen (Kommandozeile)

def kunde_loeschen(benutzer: str) -> dict[str, int]:
    """Löscht Einstellungen, Freundschaften und Einladungen eines Benutzers; Stände von Anlagen, die
    danach niemand mehr teilt, gleich mit. Liefert die Zahl der gelöschten Zeilen je Tabelle."""
    benutzer = benutzer.strip().lower()
    kunden = auth.kunden_aus_config()
    with _db().transaktion() as verbindung:
        anzahl = {
            "einladungen": verbindung.execute("DELETE FROM einladungen WHERE von = ? OR angenommen_von = ?",
                                              (benutzer, benutzer)).rowcount,
            "freundschaften": verbindung.execute("DELETE FROM freundschaften WHERE a = ? OR b = ?",
                                                 (benutzer, benutzer)).rowcount,
            "kunden": verbindung.execute("DELETE FROM kunden WHERE benutzer = ?", (benutzer,)).rowcount,
        }
        vorher = verbindung.total_changes
        staende = [a for (a,) in verbindung.execute("SELECT anlage_id FROM stufen_stand").fetchall()
                   if not a.startswith(FIKTIV)]
        staende_aufraeumen(verbindung, staende, kunden)
        anzahl["stufen_stand"] = verbindung.total_changes - vorher
    datenbank.datenbank().wal_leeren()      # Sicherheit (Gemeinschaft): Gelöschtes auch aus Datei und WAL
    return anzahl


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Gespeicherte Daten eines Benutzers löschen: Einstellungen, "
                                                 "Freunde, Einladungen, Stände und die Huawei-Verbindung.")
    parser.add_argument("--loeschen", metavar="BENUTZER", required=True,
                        help="Benutzername wie in ENERGIE_KUNDEN (Kunde entfernt oder Löschwunsch)")
    argumente = parser.parse_args()
    ergebnis = kunde_loeschen(argumente.loeschen)
    from .huawei import oauth   # Tokens und offene Anmelde-Zustände (B3); die Kontingent-Zähler bleiben 30 Tage
    oauth.trennen(argumente.loeschen.strip().lower())
    print("Gelöscht in", datenbank.datenbank().pfad, "(Zeilen je Tabelle):",
          ", ".join(f"{tabelle} {zahl}" for tabelle, zahl in ergebnis.items()), "und die Huawei-Verbindung.")
