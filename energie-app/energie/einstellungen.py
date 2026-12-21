"""Einstellungen des Kunden (VERTRAG-GEMEINSCHAFT 4.5, 6.2, 6.3): Anzeigename, anonymer Vergleich,
Hinweise auf Angebote und was Freunde sehen. GET und PUT /api/einstellungen.

Gespeichert in der Tabelle `kunden` (datenbank.py), angelegt erst, wenn der Kunde etwas speichert
oder Freunde nutzt. Ohne Zeile gelten die Standardwerte: Anzeigename = Name aus der Kundenliste,
Vergleich = `config.VERGLEICH_STANDARD`, Angebote an, Freunde sehen nur Stufen, alle eigenen Anlagen.
`vergleich` bleibt NULL („keine eigene Wahl“), solange der Kunde den Standard nicht ändert: So gilt
ein späterer Wechsel von `VERGLEICH_STANDARD` auch für ihn.

Für andere Module: `lesen(kunde)` (Filter je Kunde in main.py, B1), `vergleich_ausgeschlossen(kunden)`
(Wochenlauf des Vergleichs, B1), `zeile`/`zeile_sichern` (freunde.py). Anzeigenamen kommen nie ins
Protokoll.
"""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StrictBool

from . import auth, config, datenbank
from .bremse import bremse_der_app, bremsen

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS kunden (benutzer TEXT PRIMARY KEY, kennung TEXT NOT NULL UNIQUE,
  anzeigename TEXT, vergleich INTEGER, angebote INTEGER NOT NULL DEFAULT 1, freunde_werte INTEGER NOT NULL DEFAULT 0,
  freunde_anlagen TEXT, fiktiv INTEGER NOT NULL DEFAULT 0, geaendert TEXT NOT NULL);
"""

NAME_MIN, NAME_MAX = 2, 40
BREMSE_FENSTER_S, BREMSE_HOECHSTENS = 3600, 60    # PUT: 60 je Stunde und Kunde (6.1)

NAME_LAENGE = "Der Anzeigename muss 2 bis 40 Zeichen lang sein."
NAME_FIX_PV = "Der Anzeigename darf nicht wie FIX PV aussehen."
FREMDE_ANLAGE = "Diese Anlage gehört nicht zu Ihrem Konto."

# Steuer- und Formatzeichen (auch unsichtbare Richtungswechsel), Ersatzzeichen, private Zeichen,
# Zeilen- und Absatztrenner: fallen aus Anzeigenamen weg. Sicherheit (Gemeinschaft): auch nicht
# vergebene Zeichen (Cn) und Füllzeichen, die wie Buchstaben zählen, aber nichts zeigen (Hangul-Füller).
_ENTFERNEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
_FUELLZEICHEN = frozenset("\u115f\u1160\u3164\uffa0")
_WIE_LEERZEICHEN = frozenset("\u2800")      # leeres Braille-Muster
# Sicherheit (Gemeinschaft): höchstens so viele Zeichen zum Kombinieren (Akzente) je Grundzeichen;
# mehr ergibt nur übereinander gestapelte Zeichen, die in andere Zeilen ragen.
MARKEN_HOECHSTENS = 3

# Sicherheit (Gemeinschaft): Freunde sehen den Anzeigenamen in „Einladung von …“ und in ihrer Liste. Er darf
# nicht wie „FIX PV“ aussehen, auch nicht mit Zeichen, die lateinischen Buchstaben gleichen (Auswahl aus den
# Unicode-Verwechslungstabellen: Kyrillisch, Griechisch, Kapitälchen, Lisu, Cherokee, Ziffern und Striche).
# Vollbreite, mathematische, hoch- und eingekreiste Buchstaben erledigt NFKD.
_AEHNLICH = str.maketrans({
    **dict.fromkeys("ƒꜰϝғꓝ", "f"),
    **dict.fromkeys("ıιіӏǀɩɪꓲᎥl1|!¡׀│∣ⵏ", "i"),
    **dict.fromkeys("хχ×ҳꓫ✕✖✗✘╳⨯", "x"),
    **dict.fromkeys("рρᴘⲣꓑᏢ", "p"),
    **dict.fromkeys("νѵᴠ∨⋁ʋꓦᏙ", "v"),
})
# Buchstaben ohne Zerlegung: negativ eingekreist, negativ im Quadrat, Regionalindikatoren (je A bis Z)
_BUCHSTABEN_BLOECKE = (0x1F150, 0x1F170, 0x1F1E6)
MARKE = "fixpv"


class Einstellungen(BaseModel):
    """GET- und PUT-Körper von /api/einstellungen, immer vollständig."""
    anzeigename: str                    # 2–40 Zeichen, getrimmt, ohne Steuerzeichen; Standard Kunde.name
    vergleich: StrictBool               # wirksamer Wert (Standard config.VERGLEICH_STANDARD)
    angebote: StrictBool                # „Hinweise auf Angebote von FIX PV“, Standard True
    freunde_werte: StrictBool           # Freunde sehen auch Werte, Standard False
    freunde_anlagen: list[str]          # für Freunde freigegebene eigene Anlagen; Standard alle


@dataclass(frozen=True)
class KundenZeile:
    benutzer: str
    kennung: str
    anzeigename: str | None
    vergleich: bool | None
    angebote: bool
    freunde_werte: bool
    freunde_anlagen: tuple[str, ...] | None    # None = alle eigenen Anlagen
    fiktiv: bool
    geaendert: str


# ------------------------------------------------------------------ Hilfen

def db() -> datenbank.Datenbank:
    """Die Datenbank mit der Tabelle `kunden`."""
    instanz = datenbank.datenbank()
    instanz.schema(SCHEMA)
    return instanz


def jetzt_text() -> str:
    return config.jetzt().isoformat(timespec="seconds")


def eigene_anlagen(kunde: auth.Kunde) -> list[str]:
    """Anlagen, die dem Kunden ausdrücklich zugeordnet sind (ohne "*"), nach ID sortiert."""
    return sorted(a for a in kunde.anlagen if a != auth.ALLE_ANLAGEN)


def anzeigename_normalisieren(text: str) -> str:
    """NFC, ohne Steuer-, Format- und Füllzeichen, höchstens MARKEN_HOECHSTENS Zeichen zum Kombinieren
    hintereinander, Leerraum zu einem Leerzeichen, getrimmt."""
    text = unicodedata.normalize("NFC", text)
    behalten: list[str] = []
    marken = 0
    for z in text:
        if z.isspace() or z in _WIE_LEERZEICHEN:                  # Tabulator, Zeilenumbruch: Leerzeichen
            z = " "
        kategorie = unicodedata.category(z)
        if kategorie in _ENTFERNEN or z in _FUELLZEICHEN:
            continue
        marken = marken + 1 if kategorie.startswith("M") else 0
        if marken > MARKEN_HOECHSTENS:
            continue
        behalten.append(z)
    return " ".join("".join(behalten).split())


def sichtbare_zeichen(name: str) -> int:
    """Zeichen, die selbst etwas zeigen: Buchstaben, Ziffern, Satzzeichen, Symbole (keine Leerzeichen, keine
    Zeichen zum Kombinieren)."""
    return sum(1 for z in name if unicodedata.category(z)[0] in "LNPS")


def _skelett(text: str) -> str:
    """Grobe Lesart eines Namens: ohne Akzente, Kompatibilitätsformen und Groß-/Kleinschreibung, ähnliche
    Zeichen als lateinische Buchstaben; alles außer a bis z (Leerraum, Punkte, Striche, Ziffern) fällt weg."""
    zerlegt = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    zerlegt = "".join(z for z in zerlegt if not unicodedata.category(z).startswith("M")).translate(_AEHNLICH)
    buchstaben: list[str] = []
    for z in zerlegt:
        for beginn in _BUCHSTABEN_BLOECKE:
            if beginn <= ord(z) < beginn + 26:
                z = chr(ord("a") + ord(z) - beginn)
                break
        if "a" <= z <= "z":
            buchstaben.append(z)
    return "".join(buchstaben)


def sieht_aus_wie_fix_pv(name: str) -> bool:
    """Enthält der Name „FIX PV“, auch getrennt, verziert oder mit ähnlichen Zeichen geschrieben?"""
    return MARKE in _skelett(name)


def _freigabe_aus_text(text: str | None) -> tuple[str, ...] | None:
    if text is None:
        return None
    try:
        werte = json.loads(text)
    except ValueError:
        log.warning("kunden.freunde_anlagen ist kein JSON; gilt als keine Freigabe")
        return ()
    return tuple(str(w) for w in werte) if isinstance(werte, list) else ()


def zeile(verbindung: sqlite3.Connection, benutzer: str) -> KundenZeile | None:
    """Die Zeile des Benutzers oder None (innerhalb einer Transaktion)."""
    roh = verbindung.execute(
        "SELECT benutzer, kennung, anzeigename, vergleich, angebote, freunde_werte, freunde_anlagen, fiktiv, "
        "geaendert FROM kunden WHERE benutzer = ?", (benutzer,)).fetchone()
    if roh is None:
        return None
    return KundenZeile(benutzer=roh[0], kennung=roh[1], anzeigename=roh[2],
                       vergleich=None if roh[3] is None else bool(roh[3]), angebote=bool(roh[4]),
                       freunde_werte=bool(roh[5]), freunde_anlagen=_freigabe_aus_text(roh[6]),
                       fiktiv=bool(roh[7]), geaendert=roh[8])


def neue_kennung() -> str:
    """Zufällige öffentliche Kennung, 12 Zeichen [A-Za-z0-9_-] (nie der Login-Name)."""
    return secrets.token_urlsafe(9)


def zeile_sichern(verbindung: sqlite3.Connection, kunde: auth.Kunde) -> KundenZeile:
    """Zeile des Kunden; fehlt sie, wird sie mit Standardwerten und neuer Kennung angelegt."""
    vorhanden = zeile(verbindung, kunde.benutzer)
    if vorhanden is not None:
        return vorhanden
    for _ in range(5):   # Kennungen haben 72 Bit Zufall; ein Treffer ist praktisch ausgeschlossen
        try:
            verbindung.execute("INSERT INTO kunden (benutzer, kennung, geaendert) VALUES (?, ?, ?)",
                               (kunde.benutzer, neue_kennung(), jetzt_text()))
            break
        except sqlite3.IntegrityError:
            if zeile(verbindung, kunde.benutzer) is not None:
                break
    angelegt = zeile(verbindung, kunde.benutzer)
    if angelegt is None:
        raise RuntimeError("Kundenzeile ließ sich nicht anlegen.")
    return angelegt


def wirksam(kunde: auth.Kunde, eintrag: KundenZeile | None) -> Einstellungen:
    """Gespeicherte Werte samt Standardwerten."""
    eigene = eigene_anlagen(kunde)
    if eintrag is None:
        return Einstellungen(anzeigename=kunde.name, vergleich=config.VERGLEICH_STANDARD, angebote=True,
                             freunde_werte=False, freunde_anlagen=eigene)
    freigabe = eigene if eintrag.freunde_anlagen is None else [a for a in eigene if a in eintrag.freunde_anlagen]
    return Einstellungen(
        anzeigename=eintrag.anzeigename or kunde.name,
        vergleich=config.VERGLEICH_STANDARD if eintrag.vergleich is None else eintrag.vergleich,
        angebote=eintrag.angebote, freunde_werte=eintrag.freunde_werte, freunde_anlagen=freigabe)


# ------------------------------------------------------------------ Für andere Module

def lesen(kunde: auth.Kunde) -> Einstellungen:
    """Wirksame Einstellungen des Kunden (für den Filter je Kunde, 6.3). Legt nichts an.

    Ist die Datenbank nicht lesbar, gilt das Zurückhaltende: kein Vergleich und keine Angebote
    (die Einblicke selbst bleiben abrufbar)."""
    try:
        with db().transaktion() as verbindung:
            return wirksam(kunde, zeile(verbindung, kunde.benutzer))
    except (sqlite3.Error, OSError, RuntimeError):
        log.exception("Einstellungen nicht lesbar; es gelten Vergleich und Angebote aus")
        standard = wirksam(kunde, None)
        return standard.model_copy(update={"vergleich": False, "angebote": False})


def vergleich_ausgeschlossen(kunden: dict[str, auth.Kunde]) -> set[str]:
    """Anlagen-IDs, die nicht in den Vergleich dürfen (5.2 Nr. 5): Anlagen eines Kunden mit
    ausdrücklichem Zugriff (nicht "*"), dessen wirksamer Vergleich aus ist (Widerspruch, oder ohne
    eigene Wahl bei VERGLEICH_STANDARD aus). Fehler der Datenbank gehen an den Aufrufer: Der
    Wochenlauf soll dann ausfallen, statt Widersprüche zu übergehen."""
    mit_anlagen = {k.benutzer: k for k in kunden.values() if eigene_anlagen(k)}
    if not mit_anlagen:
        return set()
    with db().transaktion() as verbindung:
        gespeichert = {b: v for b, v in verbindung.execute("SELECT benutzer, vergleich FROM kunden")
                       if b in mit_anlagen}
    ausgeschlossen: set[str] = set()
    for benutzer, kunde in mit_anlagen.items():
        wahl = gespeichert.get(benutzer)
        if not (config.VERGLEICH_STANDARD if wahl is None else bool(wahl)):
            ausgeschlossen.update(eigene_anlagen(kunde))
    return ausgeschlossen


# ------------------------------------------------------------------ API

router = APIRouter(prefix="/api", tags=["Einstellungen"])
AngemeldeterKunde = Annotated[auth.Kunde, Depends(auth.angemeldeter_kunde)]


@router.get("/einstellungen")
def einstellungen_abrufen(kunde: AngemeldeterKunde) -> Einstellungen:
    with db().transaktion() as verbindung:
        return wirksam(kunde, zeile(verbindung, kunde.benutzer))


@router.put("/einstellungen")
def einstellungen_speichern(daten: Einstellungen, request: Request, kunde: AngemeldeterKunde,
                            kunden: auth.Kundenverzeichnis) -> Einstellungen:
    """Alle fünf Felder sind Pflicht (422 im Listenformat von Pydantic, wenn eines fehlt)."""
    bremsen(bremse_der_app(request, "einstellungen", BREMSE_FENSTER_S, BREMSE_HOECHSTENS), kunde.benutzer)
    name = anzeigename_normalisieren(daten.anzeigename)
    if name == anzeigename_normalisieren(kunde.name):
        name_gespeichert = None             # Standard: folgt dem Namen in der Kundenliste
    elif not (len(name) <= NAME_MAX and sichtbare_zeichen(name) >= NAME_MIN):
        raise HTTPException(422, NAME_LAENGE)
    elif sieht_aus_wie_fix_pv(name):        # Sicherheit (Gemeinschaft): niemand gibt sich als FIX PV aus
        raise HTTPException(422, NAME_FIX_PV)
    else:
        name_gespeichert = name

    eigene = eigene_anlagen(kunde)
    gewaehlt: list[str] = []
    for anlage_id in daten.freunde_anlagen:
        if not kunde.sieht(anlage_id):
            raise HTTPException(422, FREMDE_ANLAGE)
        if anlage_id not in gewaehlt:
            gewaehlt.append(anlage_id)
    # Nur ausdrücklich zugeordnete Anlagen lassen sich teilen ("*"-Konten haben keine Freunde).
    gewaehlt = [a for a in gewaehlt if a in eigene]
    freigabe = None if set(gewaehlt) == set(eigene) else json.dumps(sorted(gewaehlt), ensure_ascii=False)

    from . import freunde  # erst hier: freunde.py importiert dieses Modul
    instanz = db()
    instanz.schema(freunde.SCHEMA)          # die Stände der Freunde liegen in den Tabellen von freunde.py
    with instanz.transaktion() as verbindung:
        alt = zeile_sichern(verbindung, kunde)
        if alt.vergleich is None and daten.vergleich == config.VERGLEICH_STANDARD:
            vergleich = None                # keine eigene Wahl: bleibt beim Standard
        else:
            vergleich = int(daten.vergleich)
        verbindung.execute(
            "UPDATE kunden SET anzeigename = ?, vergleich = ?, angebote = ?, freunde_werte = ?, freunde_anlagen = ?, "
            "geaendert = ? WHERE benutzer = ?",
            (name_gespeichert, vergleich, int(daten.angebote), int(daten.freunde_werte), freigabe, jetzt_text(),
             kunde.benutzer))
        neu = zeile(verbindung, kunde.benutzer)
        if alt.freunde_anlagen != neu.freunde_anlagen:
            freunde.staende_aufraeumen(verbindung, eigene, kunden)
        return wirksam(kunde, neu)
