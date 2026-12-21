"""Anonymer Vergleich als Bänder (VERTRAG-GEMEINSCHAFT.md 5.2, Texte 7.1).

Jede Kundin und jeder Kunde sieht nur die eigene Einordnung als Band („Top 20 % aller Anlagen“), nie
Werte, Rangplätze oder Namen anderer. Grundlage sind Quantil-Tabellen (P1 bis P99) je Kategorie,
Zeitraum und Gruppe:
- Betrieb (DATENQUELLE=huawei): `<DATEN_ORDNER>/vergleich.json`, geschrieben vom Wochenlauf (montags
  03:00 Europe/Vienna im Lebenszyklus der App, von Hand mit `python -m energie.vergleich`). Gespeichert
  werden nur Tabellen und Anzahlen, keine Werte einzelner Anlagen, auch nicht im Protokoll.
- Demo: `energie/demo_flotte.json` mit 300 erfundenen Anlagen (werkzeuge/demo_flotte.py), als
  Beispieldaten gekennzeichnet; Stand ist der letzte Montag bis heute.

Rechnung: F(v) ist der zwischen den Perzentilen linear interpolierte Rang in % (unter P1 0,5, ab P99
99,5), r = 100 − F(v). Angezeigt wird das kleinste Band p aus BAENDER mit p ≥ r und mindestens drei
Anlagen im Band (p · N ≥ 300); 40 < r ≤ 50 heißt „Obere Hälfte“, darunter gibt es im Detail nur den
auf 5 gerundeten Median der Gruppe. Gruppen unter 20 Anlagen entfallen.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import statistics
import tempfile
from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import config
from .einblicke import _zahl, datum_text, runden
from .modelle import Kategorie, VergleichFolie, Vergleichsband

if TYPE_CHECKING:
    from .auth import Kunde
    from .cache import DatenquelleMitCache

log = logging.getLogger(__name__)

BAENDER = (1, 2, 5, 10, 15, 20, 25, 30, 40)
MINDEST_GRUPPE = 20             # kleinere Gruppen erscheinen nie
MINDEST_IM_BAND = 300           # p · N ≥ 300: mindestens drei Anlagen im Band
STORY_HOECHSTENS = 30           # Story-Folie „vergleich“ nur bis Top 30 %
DATEINAME = "vergleich.json"
DEMO_DATEI = Path(__file__).resolve().parent / "demo_flotte.json"
VERSION = 1
GRUPPEN = ("mit_speicher", "ohne_speicher", "alle")

ZU_WENIGE = "Für einen Vergleich sind noch zu wenige ähnliche Anlagen dabei."
MEHRPARTEIENHAUS = "Für Mehrparteienhäuser gibt es noch keinen Vergleich."
_GRUPPE_TEXT = {"alle": "aller Anlagen", "mit_speicher": "der Anlagen mit Speicher",
                "ohne_speicher": "der Anlagen ohne Speicher"}
_GRUPPE_I = {"alle": "", "mit_speicher": " mit Speicher", "ohne_speicher": " ohne Speicher"}
_STORY_GRUPPE = {"alle": "allen FIX-PV-Anlagen", "mit_speicher": "FIX-PV-Anlagen mit Speicher",
                 "ohne_speicher": "FIX-PV-Anlagen ohne Speicher"}
_STORY_KATEGORIE = {"unabhaengigkeit": "Ihre Unabhängigkeit", "direktnutzung": "Ihre Direktnutzung",
                    "winter": "Ihr {zeitraum}", "solar_laden": "Ihr Sonnenanteil beim Laden"}

# Wochenlauf: montags um 03:00 Wiener Zeit; je Anlage höchstens so lange auf fehlende Monate warten.
LAUF_WOCHENTAG = 0
LAUF_UHRZEIT = time(3, 0)
LAUF_WARTEN_JE_ANLAGE = 120.0


# ------------------------------------------------------------------ Tabellen

@dataclass(frozen=True)
class Tabelle:
    n: int                      # Anlagen der Gruppe
    p: tuple[float, ...]        # P1 … P99, aufsteigend
    median: float


@dataclass(frozen=True)
class Tabellen:
    beispieldaten: bool
    stand: date                 # Montag der Berechnung
    tabellen: dict[str, Tabelle]
    gemeinsam: dict[str, Any] | None     # {"jahr", "haushalte", "pv_mwh"}

    def suchen(self, kategorie: str, zeitraum: str, gruppe: str) -> Tabelle | None:
        """Erst der genaue Zeitraum („laufend“, „2026“, „2025-26“), dann „*“."""
        return (self.tabellen.get(f"{kategorie}|{zeitraum}|{gruppe}")
                or self.tabellen.get(f"{kategorie}|*|{gruppe}"))


def quantil_tabelle(werte: Iterable[float]) -> dict[str, Any]:
    """Tabelle für die Datei: n, P1 bis P99 (linear interpoliert, wie numpy „linear“) und Median."""
    liste = sorted(float(w) for w in werte)
    if len(liste) < 2:
        raise ValueError("Für eine Quantil-Tabelle braucht es mindestens zwei Werte.")
    perzentile = statistics.quantiles(liste, n=100, method="inclusive")
    return {"n": len(liste), "p": [round(p, 2) for p in perzentile], "median": round(statistics.median(liste), 1)}


def _tabelle(daten: Any) -> Tabelle:
    p = tuple(float(x) for x in daten["p"])
    n = int(daten["n"])
    if len(p) != 99 or any(not math.isfinite(x) for x in p) or list(p) != sorted(p) or n < 0:
        raise ValueError("Quantil-Tabelle ungültig")
    return Tabelle(n=n, p=p, median=float(daten["median"]))


def _lesen(text: str) -> Tabellen:
    daten = json.loads(text)
    if daten.get("version") != VERSION:
        raise ValueError(f"Version {daten.get('version')!r} unbekannt")
    gemeinsam = daten.get("gemeinsam")
    if gemeinsam is not None:
        gemeinsam = {"jahr": int(gemeinsam["jahr"]), "haushalte": int(gemeinsam["haushalte"]),
                     "pv_mwh": float(gemeinsam["pv_mwh"])}
    return Tabellen(beispieldaten=bool(daten.get("beispieldaten", False)),
                    stand=date.fromisoformat(daten["stand"]),
                    tabellen={str(k): _tabelle(v) for k, v in daten.get("tabellen", {}).items()},
                    gemeinsam=gemeinsam)


_geladen: dict[Path, tuple[tuple[int, int], Tabellen | None]] = {}


def datei() -> Path:
    """Woher die Tabellen kommen: Demo-Flotte im Demo-Modus, sonst die Datei des Wochenlaufs."""
    return DEMO_DATEI if config.DATENQUELLE == "demo" else Path(config.DATEN_ORDNER) / DATEINAME


def tabellen_laden(heute: date | None = None) -> Tabellen | None:
    """Quantil-Tabellen oder None (noch kein Lauf, Datei unlesbar). Bleibt im Speicher, bis sich die
    Datei ändert. In der Demo ist der Stand der letzte Montag bis heute."""
    pfad = datei()
    try:
        info = pfad.stat()
    except OSError:
        return None
    kennung = (info.st_mtime_ns, info.st_size)
    gemerkt = _geladen.get(pfad)
    if gemerkt is not None and gemerkt[0] == kennung:
        tabellen = gemerkt[1]
    else:
        try:
            tabellen = _lesen(pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError) as fehler:
            log.warning("Vergleichstabellen nicht lesbar (%s): %s", pfad.name, type(fehler).__name__)
            tabellen = None
        _geladen[pfad] = (kennung, tabellen)
    if tabellen is not None and tabellen.beispieldaten:
        heute = heute or config.jetzt().date()
        tabellen = replace(tabellen, stand=heute - timedelta(days=heute.weekday()))
    return tabellen


# ------------------------------------------------------------------ Band

def rang(wert: float, p: Sequence[float]) -> float:
    """F(v) in %: zwischen den Perzentilen linear interpoliert, unter P1 0,5, ab P99 99,5."""
    if wert < p[0]:
        return 0.5
    if wert >= p[-1]:
        return 99.5
    i = bisect_right(p, wert)            # p[i - 1] = P_i ≤ wert < p[i] = P_(i+1)
    unten, oben = p[i - 1], p[i]
    return i + (wert - unten) / (oben - unten)


def _gerundet(n: int) -> int:
    return int(runden(n, -1))


def einordnen(wert: float, tabelle: Tabelle, gruppe: str, tabellen: Tabellen) -> Vergleichsband:
    """Band eines Werts in einer Gruppe (VERTRAG-GEMEINSCHAFT.md 5.2 Nr. 1, Texte 7.1)."""
    r = 100 - rang(wert, tabelle.p)
    n_gerundet = max(_gerundet(tabelle.n), MINDEST_GRUPPE)
    erklaerung = (f"Verglichen mit rund {_zahl(n_gerundet)} FIX-PV-Anlagen{_GRUPPE_I[gruppe]}. Neu berechnet "
                  "jeden Montag. Sie sehen nur Ihre eigene Einordnung, niemand sieht Ihre Werte. In den "
                  "Einstellungen können Sie den Vergleich ausschalten.")
    if tabellen.beispieldaten:
        anzahl = tabellen.gemeinsam["haushalte"] if tabellen.gemeinsam else tabelle.n
        erklaerung += f" In der Demo sind es {_zahl(anzahl)} erfundene Anlagen."
    band = next((p for p in BAENDER if p >= r and p * tabelle.n >= MINDEST_IM_BAND), None)
    text = median_text = None
    obere_haelfte = False
    if band is not None:
        text = f"Top {band} % {_GRUPPE_TEXT[gruppe]}"
    elif r <= 50:
        obere_haelfte = True
        text = f"Obere Hälfte {_GRUPPE_TEXT[gruppe]}"
    else:
        median = _zahl(5 * runden(tabelle.median / 5))
        median_text = (f"FIX-PV-Anlagen liegen meist um {median} %." if gruppe == "alle"
                       else f"Ähnliche Anlagen liegen meist um {median} %.")
    return Vergleichsband(gruppe=gruppe, text=text, band_prozent=band, obere_haelfte=obere_haelfte,
                          median_text=median_text, gruppe_gerundet=n_gerundet, stand=tabellen.stand,
                          erklaerung=erklaerung)


def vergleich(kategorie: str, zeitraum: str, wert: float | None, gruppen: Sequence[str],
              tabellen: Tabellen | None) -> tuple[list[Vergleichsband], str | None]:
    """Bänder für `gruppen` (erst die ähnliche Gruppe, dann „alle“) und der Hinweis, wenn keine passt."""
    if wert is None:
        return [], None
    baender = []
    for gruppe in gruppen:
        tabelle = tabellen.suchen(kategorie, zeitraum, gruppe) if tabellen is not None else None
        if tabelle is not None and tabelle.n >= MINDEST_GRUPPE:
            baender.append(einordnen(wert, tabelle, gruppe, tabellen))
    return (baender, None) if baender else ([], ZU_WENIGE)


# ------------------------------------------------------------------ Story

def story_band(kategorien: Sequence[Kategorie], tabellen: Tabellen | None) -> VergleichFolie | None:
    """Folie „vergleich“ (5.2 Nr. 7): das kleinste Band bis Top 30 % über alle Kategorien und beide
    Gruppen; bei Gleichstand erst die ähnliche Gruppe, dann die Reihenfolge der Kategorien."""
    beste = None
    for reihe, kategorie in enumerate(kategorien):
        for band in kategorie.vergleich:
            if band.band_prozent is None or band.band_prozent > STORY_HOECHSTENS:
                continue
            schluessel = (band.band_prozent, band.gruppe == "alle", reihe)
            if beste is None or schluessel < beste[0]:
                beste = (schluessel, kategorie, band)
    if beste is None:
        return None
    _, kategorie, band = beste
    wer = _STORY_KATEGORIE[kategorie.schluessel].format(zeitraum=kategorie.zeitraum_text)
    demo = tabellen is not None and tabellen.beispieldaten
    anlagen, rund = ("erfundene Anlagen", "") if demo else ("Anlagen", "rund ")
    return VergleichFolie(kategorie=kategorie.schluessel, gross=f"Top {band.band_prozent} %",
                          zeile=f"{wer} im Vergleich mit {_STORY_GRUPPE[band.gruppe]}",
                          klein=f"{rund}{_zahl(band.gruppe_gerundet)} {anlagen}, Stand "
                                f"{datum_text(band.stand, mit_jahr=False)}")


def gemeinsam_folie(tabellen: Tabellen | None, jahr: int) -> VergleichFolie | None:
    """Gemeinsame Leistung aller Anlagen im Vergleich (Folie „vergleich“ ohne Band). Im Betrieb nur für
    das Jahr der Tabelle; die Beispieldaten der Demo gelten für jedes Jahr."""
    if tabellen is None or not tabellen.gemeinsam:
        return None
    gemeinsam = tabellen.gemeinsam
    if not tabellen.beispieldaten and gemeinsam["jahr"] != jahr:
        return None
    mwh = gemeinsam["pv_mwh"]
    gross = f"{_zahl(mwh / 1000, 1)} GWh" if mwh >= 1000 else f"{_zahl(mwh)} MWh"
    haushalte = gemeinsam["haushalte"]
    stand = datum_text(tabellen.stand, mit_jahr=False)
    if tabellen.beispieldaten:
        rund_n, klein = _zahl(haushalte), f"{_zahl(haushalte)} erfundene Anlagen, Stand {stand}"
    else:
        rund_n = _zahl(_gerundet(haushalte))
        klein = f"rund {rund_n} Anlagen, Stand {stand}"
    return VergleichFolie(kategorie=None, gross=gross,
                          zeile=f"Sonnenstrom gemeinsam mit rund {rund_n} Haushalten im Jahr {jahr}", klein=klein)


# ------------------------------------------------------------------ Wochenlauf (nur Huawei)

def _atomar_schreiben(pfad: Path, inhalt: str) -> None:
    """Temporäre Datei im selben Ordner, dann umbenennen: Leser sehen nie eine halbe Datei."""
    pfad.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    griff, temporaer = tempfile.mkstemp(prefix=".vergleich-", suffix=".json", dir=pfad.parent)
    try:
        with os.fdopen(griff, "w", encoding="utf-8") as ziel:
            ziel.write(inhalt)
        os.chmod(temporaer, 0o600)
        os.replace(temporaer, pfad)
    except BaseException:
        Path(temporaer).unlink(missing_ok=True)
        raise


async def wochenlauf(quelle: DatenquelleMitCache, kunden: dict[str, Kunde]) -> int:
    """Quantil-Tabellen aus allen teilnehmenden Anlagen neu rechnen und speichern; Ergebnis: Anzahl der
    Anlagen im Vergleich. Ausgenommen sind Anlagen mit Widerspruch, unter 330 Tagen Daten, mit GEA und
    Demo-Anlagen. Werte einzelner Anlagen gibt es nur in dieser Funktion, gespeichert und protokolliert
    werden nur Tabellen und Anzahlen."""
    from . import einstellungen, stufen  # erst hier: stufen nutzt dieses Modul
    heute = quelle.jetzt().date()
    ausgeschlossen = einstellungen.vergleich_ausgeschlossen(kunden)
    werte: dict[str, list[float]] = {}
    teilnehmer, pv_jahr, ohne_daten = 0, 0.0, 0
    for anlage in await quelle.anlagen():
        if (anlage.id.startswith("demo-") or anlage.id in ausgeschlossen
                or anlage.id in config.GEA_ZUORDNUNG):
            continue
        tage = await stufen.tage_fuer_vergleich(quelle, anlage, heute, LAUF_WARTEN_JE_ANLAGE)
        kennzahlen = stufen.kennzahlen_fuer_vergleich(anlage, tage, heute) if tage else {}
        if not kennzahlen:
            ohne_daten += 1
            continue
        teilnehmer += 1
        pv_jahr += sum(t.pv_kwh for t in tage if t.datum.year == heute.year)
        for schluessel, wert in kennzahlen.items():
            werte.setdefault(schluessel, []).append(wert)
    tabellen = {k: quantil_tabelle(v) for k, v in sorted(werte.items()) if len(v) >= MINDEST_GRUPPE}
    inhalt = {"version": VERSION, "beispieldaten": False, "stand": heute.isoformat(), "tabellen": tabellen,
              "gemeinsam": ({"jahr": heute.year, "haushalte": teilnehmer, "pv_mwh": round(pv_jahr / 1000, 1)}
                            if teilnehmer >= MINDEST_GRUPPE else None)}
    _atomar_schreiben(Path(config.DATEN_ORDNER) / DATEINAME, json.dumps(inhalt, ensure_ascii=False))
    log.info("Vergleich neu berechnet: %d Anlagen im Vergleich, %d ohne genug Daten, %d Tabellen",
             teilnehmer, ohne_daten, len(tabellen))
    return teilnehmer


def naechster_lauf(jetzt: datetime) -> datetime:
    """Nächster Montag 03:00 Wiener Zeit nach `jetzt`."""
    ort = jetzt.astimezone(config.ZEITZONE)
    tag = ort.date() + timedelta(days=(LAUF_WOCHENTAG - ort.weekday()) % 7)
    termin = datetime.combine(tag, LAUF_UHRZEIT, tzinfo=config.ZEITZONE)
    if termin <= ort:
        termin = datetime.combine(tag + timedelta(days=7), LAUF_UHRZEIT, tzinfo=config.ZEITZONE)
    return termin


async def wochenlauf_schleife(quelle: DatenquelleMitCache) -> None:
    """Im Lebenszyklus der App (nur DATENQUELLE=huawei): jeden Montag um 03:00 ein Wochenlauf.
    Fehler werden protokolliert, der nächste Lauf kommt trotzdem."""
    from . import auth
    while True:
        jetzt = config.jetzt()
        warten = (naechster_lauf(jetzt) - jetzt).total_seconds()
        await asyncio.sleep(max(warten, 1.0))
        try:
            await wochenlauf(quelle, auth.kunden_aus_config())
        except asyncio.CancelledError:
            raise
        except Exception as fehler:  # noqa: BLE001 - nur der Fehlertyp, keine Werte oder Adressen ins Protokoll
            log.warning("Wochenlauf des Vergleichs gescheitert: %s", type(fehler).__name__)


async def _von_hand() -> int:
    from . import auth
    from .cache import DatenquelleMitCache
    from .datenquelle import datenquelle_aus_config
    if config.DATENQUELLE == "demo":
        print("Im Demo-Modus gibt es keinen Wochenlauf: die Demo nutzt energie/demo_flotte.json.")
        return 0
    quelle = DatenquelleMitCache(datenquelle_aus_config(), monate_je_tag=config.VERLAUF_MONATE_JE_TAG)
    try:
        anzahl = await wochenlauf(quelle, auth.kunden_aus_config())
    finally:
        await quelle.schliessen()
    print(f"Vergleich neu berechnet: {anzahl} Anlagen, gespeichert in {Path(config.DATEN_ORDNER) / DATEINAME}.")
    return 0


if __name__ == "__main__":   # python -m energie.vergleich
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    raise SystemExit(asyncio.run(_von_hand()))
