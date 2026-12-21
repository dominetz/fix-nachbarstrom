"""Stufen Bronze bis Diamant in sechs Kategorien, Chronik und Hebel (VERTRAG-GEMEINSCHAFT.md 5.1,
Texte 7.1 nach [K 6.1]–[K 6.6], Schwellen und Formeln nach [K 2.0]–[K 2.6], Hebel nach [K 4.2]).

Kategorien (Summen über den Zeitraum, nie Mittel aus Tagesprozenten; die Stufe folgt dem genauen Wert):
- Unabhängigkeit U = (Σ Verbrauch − Σ Netzbezug) / Σ Verbrauch, laufend über 365 Tage bis gestern.
- Direktnutzung D = Σ direkt / Σ möglich mit direkt = max(PV − Einspeisung − Speicherladung; 0) und
  möglich = min(PV; Verbrauch) je Tag. Ohne Speicher zählt die Ladung als 0; Tage ohne Ladewert (mit
  Speicher) und Tage mit Ladung aus dem Netz zählen nicht.
- Winter: U vom 1. November bis Ende Februar; die Übersicht zeigt die letzte abgeschlossene Saison.
- Gemeinschaft: Σ im Haus genutzt / Σ abgegeben laut Netzbetreiber über die letzten 12 endgültigen Monate
  (nur GEA-Anlagen, gea.py); Bronze ab dem ersten Monat mit geteiltem Strom, höher erst nach 12 Monaten.
- Lebensleistung in Sonnenjahren = Σ PV seit der Inbetriebnahme / kWp / 1000. Liegt die Inbetriebnahme
  vor den geladenen 24 Monaten, zählt für jeden Tag davor der Ertrag desselben Kalendertags in einem späteren,
  geladenen Jahr (Jahreszeit statt Mittelwert; ohne passenden Tag das Mittel der geladenen Tage).
- Solar laden = Σ Wallbox aus Sonne / Σ Wallbox (nur mit Ladewerten, heute nur demo-1).

Datenregel: endgültig ab 330 Tagen mit Tagesbilanz in 365 Tagen (Winter 100 von 120), vorläufig ab 30.
Hebel sind Schätzungen aus den eigenen Tageswerten eines abgeschlossenen Zeitraums, als Spanne; das
Stufenwort folgt der Untergrenze. Sie erscheinen nur, wenn die Untergrenze eine höhere Stufe erreicht
oder den Wert um mindestens 5 Prozentpunkte hebt (Ausnahme: Hebel ohne Zahl).
"""
from __future__ import annotations

import calendar
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING

from . import config, smartassistant, vergleich
from .einblicke import (
    MONATSNAMEN,
    SPEICHER_NUTZBAR,
    SPEICHER_WIRKUNGSGRAD,
    _monate_von_bis,
    _zahl,
    co2_faktor,
    datum_text,
    monat_text,
    runden,
    vorgeschlagene_speichergroesse,
    zeitraum_beginn,
)
from .modelle import (
    Abzeichen,
    Anlage,
    Hebel,
    Jahreswert,
    Kategorie,
    Stufen,
    Tagesbilanz,
)

if TYPE_CHECKING:
    from .cache import DatenquelleMitCache
    from .gea import GeaAuswertung, GeaMonat
    from .vergleich import Tabellen

KATEGORIEN = ("unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft", "lebensleistung", "solar_laden")
STUFEN = ("bronze", "silber", "gold", "platin", "diamant")
STUFEN_NAME = {"bronze": "Bronze", "silber": "Silber", "gold": "Gold", "platin": "Platin", "diamant": "Diamant"}
SCHWELLEN = {
    "unabhaengigkeit": (30.0, 40.0, 55.0, 70.0, 85.0),
    "direktnutzung": (35.0, 50.0, 60.0, 70.0, 80.0),
    "winter": (15.0, 25.0, 35.0, 50.0, 65.0),
    "gemeinschaft": (0.0, 15.0, 30.0, 50.0, 70.0),      # Bronze = Teilnahme
    "lebensleistung": (1.0, 3.0, 6.0, 10.0, 20.0),
    "solar_laden": (30.0, 40.0, 55.0, 70.0, 85.0),
}
SKALA_MAX = {"lebensleistung": 40.0}                   # sonst 100 %

TAGE_LAUFEND = 365
FINAL_TAGE = 330
MINDEST_TAGE = 30
WINTER_FINAL_TAGE = 100
GEMEINSCHAFT_MONATE = 12
GEMEINSCHAFT_ABSCHLUSS_TAG = 17                        # Dezember endgültig: 17. Jänner
LADUNG_MIN_KWH = 10.0
NETZLADUNG_TOLERANZ_KWH = 0.01
HEBEL_MIN_PUNKTE = 5.0
SPEICHER_ABSCHLAG = (0.8, 1.0)                         # vorsichtig 80 bis 100 % der Mehrnutzung
GESCHIRRSPUELER_KWH = 1.0                              # Umweltbundesamt (Stand 17.04.2026): moderne Geräte
                                                       # brauchen „weniger als 1 kWh Strom pro Spülgang“
NACHBARSTROM_MIN_KWH = 1000.0

# ------------------------------------------------------------------ Texte (7.1)

NAME = {"unabhaengigkeit": "Unabhängigkeit", "direktnutzung": "Direktnutzung", "winter": "Winter",
        "gemeinschaft": "Gemeinschaft", "lebensleistung": "Lebensleistung", "solar_laden": "Solar laden"}
UNTERTITEL = {
    "unabhaengigkeit": "Anteil Ihres Verbrauchs aus eigener Anlage",
    "direktnutzung": "Verbrauch zur Sonnenzeit",
    "winter": "Unabhängigkeit von November bis Februar",
    "gemeinschaft": "Ihr Strom für Nachbarn und Wohnungen im Haus",
    "lebensleistung": "Erzeugt seit {monat_jahr}",
    "solar_laden": "Sonnenstrom im Auto",
}
ERKLAERUNG = {
    "unabhaengigkeit": "Wie viel Ihres Stromverbrauchs Ihre Anlage in den letzten 12 Monaten selbst gedeckt hat, "
                       "direkt oder über den Speicher. Auch Autarkie genannt.",
    "direktnutzung": "Wie viel Sonnenstrom Sie im Moment der Erzeugung genutzt haben, gemessen an dem, was an jedem "
                     "Tag möglich war. Der Speicher zählt hier nicht. Es kommt auf Ihre Gewohnheiten und Ihre "
                     "Steuerung an.",
    "winter": "Ihre Unabhängigkeit in den vier dunkelsten Monaten. Die Saison endet Ende Februar, das Ergebnis "
              "steht am 1. März fest.",
    "gemeinschaft": "Welcher Anteil des Stroms, den Ihre Anlage abgibt, in Ihrer Gemeinschaft genutzt wurde.",
    "lebensleistung": "Ein Sonnenjahr sind 1 000 kWh je kWp Leistung, etwa ein durchschnittliches Jahr in "
                      "Österreich. So zählen kleine und große Anlagen gleich.",
    "solar_laden": "Welcher Anteil der Ladung Ihres Autos von Ihrer Anlage kam, direkt oder über den Speicher.",
}
ZU_WENIGE_DATEN = "Noch zu wenige Daten. Die Stufe erscheint ab {monat_jahr}."
VORLAEUFIG = "Vorläufig seit {monat}: {wert}. Endgültig ab {monat_jahr}."
OHNE_VERBRAUCH = "Für diese Stufe fehlt eine Verbrauchsmessung."
NAECHSTE_SAISON = "Nächste Saison ab 1. November."
NICHT_DABEI = "Noch nicht dabei. Bronze ab dem ersten Monat mit geteiltem Strom."
ZU_WENIGE_LADUNGEN = "Noch zu wenige Ladungen für eine Stufe."
HOECHSTE_STUFE = "Diamant ist die höchste Stufe."
NACHBARSTROM_HEBEL = "Teilen Sie Ihren Überschuss mit Nachbarn. Bronze ab dem ersten Monat mit geteiltem Strom."
WALLBOX_HEBEL = "Laden mit Sonnenstrom hebt Ihren Anteil. Unter Wallbox sehen Sie, wo Sie den Lademodus einstellen."
JAHRESZEITEN = {12: "Winter", 1: "Winter", 2: "Winter", 3: "Frühjahr", 4: "Frühjahr", 5: "Frühjahr",
                6: "Sommer", 7: "Sommer", 8: "Sommer", 9: "Herbst", 10: "Herbst", 11: "Herbst"}
SONNENJAHRE_WORT = {"bronze": "ein Sonnenjahr", "silber": "drei Sonnenjahre", "gold": "sechs Sonnenjahre",
                    "platin": "zehn Sonnenjahre", "diamant": "zwanzig Sonnenjahre"}


# ------------------------------------------------------------------ Kennzahlen (rein, auch für die Demo-Flotte)

@dataclass(frozen=True)
class Kennzahl:
    """Genauer Wert einer Kennzahl über einen Zeitraum (None: nicht berechenbar), zählende Tage und der
    erste zählende Tag."""
    wert: float | None
    tage: int
    erster: date | None = None
    menge: float = 0.0          # Nenner (kWh), z. B. Ladung beim Solar laden


def _quote(zaehler: float, nenner: float) -> float | None:
    if nenner <= 0:
        return None
    return min(max(zaehler / nenner * 100, 0.0), 100.0)


def ist_speicher(anlage: Anlage) -> bool:
    return bool(anlage.speicher_kwh and anlage.speicher_kwh > 0)


def unabhaengigkeit(tage: Sequence[Tagesbilanz]) -> Kennzahl:
    """U = (V − B) / V über alle Tage mit Tagesbilanz."""
    v = sum(max(t.verbrauch_kwh, 0.0) for t in tage)
    b = sum(max(t.netz_bezug_kwh, 0.0) for t in tage)
    return Kennzahl(_quote(v - b, v), len(tage), min((t.datum for t in tage), default=None), v)


def direktnutzung_tag(t: Tagesbilanz, mit_speicher: bool) -> tuple[float, float] | None:
    """(direkt, möglich) eines Tages oder None, wenn der Tag nicht zählt (5.1 Nr. 6)."""
    laden = t.speicher_laden_kwh
    if laden is None:
        if mit_speicher:
            return None
        laden = 0.0
    if laden > t.pv_kwh - t.einspeisung_kwh + NETZLADUNG_TOLERANZ_KWH:
        return None    # Ladung aus dem Netz: die Direktnutzung wäre unterschätzt
    return max(t.pv_kwh - t.einspeisung_kwh - laden, 0.0), max(min(t.pv_kwh, t.verbrauch_kwh), 0.0)


def direktnutzung(tage: Sequence[Tagesbilanz], mit_speicher: bool) -> Kennzahl:
    direkt = moeglich = 0.0
    zaehlend = []
    for t in tage:
        werte = direktnutzung_tag(t, mit_speicher)
        if werte is not None:
            direkt += werte[0]
            moeglich += werte[1]
            zaehlend.append(t.datum)
    return Kennzahl(_quote(direkt, moeglich), len(zaehlend), min(zaehlend, default=None), moeglich)


def solar_laden(tage: Sequence[Tagesbilanz]) -> Kennzahl:
    """SL = Σ Wallbox aus Sonne / Σ Wallbox über Tage mit Ladewerten; unter 10 kWh Ladung kein Wert."""
    mit = [t for t in tage if t.wallbox_kwh is not None and t.wallbox_sonne_kwh is not None]
    ladung = sum(t.wallbox_kwh for t in mit)
    sonne = sum(t.wallbox_sonne_kwh for t in mit)
    wert = _quote(sonne, ladung) if ladung >= LADUNG_MIN_KWH else None
    return Kennzahl(wert, len(mit), min((t.datum for t in mit), default=None), ladung)


def stufe_nummer(schluessel: str, wert: float | None) -> int:
    """0 (keine Stufe) bis 5 (Diamant) nach dem genauen Wert."""
    if wert is None:
        return 0
    return sum(1 for schwelle in SCHWELLEN[schluessel] if wert >= schwelle)


def stufe_aus_nummer(nummer: int) -> str | None:
    return STUFEN[nummer - 1] if nummer > 0 else None


def saison_schluessel(beginn_jahr: int) -> str:
    return f"{beginn_jahr}-{(beginn_jahr + 1) % 100:02d}"


def saison_kurz(beginn_jahr: int) -> str:
    return f"{beginn_jahr}/{(beginn_jahr + 1) % 100:02d}"


def saison_tage(beginn_jahr: int) -> tuple[date, date]:
    return date(beginn_jahr, 11, 1), date(beginn_jahr + 1, 3, 1) - timedelta(days=1)


def letzte_abgeschlossene_saison(heute: date) -> int:
    """Beginnjahr der letzten Saison, deren Ergebnis feststeht (ab 1. März)."""
    return heute.year - 1 if heute >= date(heute.year, 3, 1) else heute.year - 2


def laufende_saison(stand: date, heute: date) -> int | None:
    """Beginnjahr der Saison, in der `stand` liegt, solange sie noch nicht abgeschlossen ist."""
    beginn = stand.year if stand.month >= 11 else stand.year - 1 if stand.month <= 2 else None
    if beginn is None or heute >= date(beginn + 1, 3, 1):
        return None
    return beginn


def im_zeitraum(tage: Iterable[Tagesbilanz], von: date, bis: date) -> list[Tagesbilanz]:
    return [t for t in tage if von <= t.datum <= bis]


def speicher_bekannt(anlage: Anlage, tage: Sequence[Tagesbilanz], hinweis: bool | None = None) -> bool | None:
    """Hat die Anlage einen Speicher? Größe oder gemessene Ladung zeigen ihn; sonst gilt `hinweis` (Live-Werte);
    ohne Hinweis heißt „überall Ladewert 0“ kein Speicher, fehlende Ladewerte „unklar“ (None)."""
    if ist_speicher(anlage):
        return True
    if any((t.speicher_laden_kwh or 0.0) > 0.05 or (t.speicher_entladen_kwh or 0.0) > 0.05 for t in tage):
        return True
    if hinweis is not None:
        return hinweis
    if tage and all(t.speicher_laden_kwh is not None for t in tage):
        return False
    return None


# ------------------------------------------------------------------ Anzeige (5.1 Nr. 5, Nr. 11)

def _einheit(schluessel: str) -> str:
    return "Sonnenjahre" if schluessel == "lebensleistung" else "%"


def wert_text(schluessel: str, wert: float, stellen: int = 1) -> str:
    zahl = _zahl(wert, stellen)
    return f"{zahl} Sonnenjahre" if schluessel == "lebensleistung" else f"{zahl} %"


def anzeige(schluessel: str, exakt: float, nummer: int) -> tuple[float, int]:
    """Angezeigter Wert und Stellen: eine Nachkommastelle, zwei, wenn die Rundung die nächste Schwelle
    zeigt, obwohl sie knapp verfehlt ist (49,96 %); zeigen auch zwei sie noch, wird abgeschnitten."""
    schwellen = SCHWELLEN[schluessel]
    wert = runden(exakt, 1)
    naechste = schwellen[nummer] if nummer < 5 else None
    if naechste is not None and exakt < naechste <= wert:
        wert = runden(exakt, 2)
        if wert >= naechste:
            wert = math.floor(exakt * 100) / 100
        return wert, 2
    return wert, 1


def skala_position(schluessel: str, exakt: float, nummer: int) -> float:
    """Abschnitt 0 bis 5 plus linearer Anteil darin, an die Stufe gebunden (höchstens Nummer + 0,99)."""
    skala = SCHWELLEN[schluessel]
    hoechst = SKALA_MAX.get(schluessel, 100.0)
    if exakt >= skala[4]:
        position = 5 + min((exakt - skala[4]) / (hoechst - skala[4]), 1.0)
    elif exakt < skala[0]:
        position = exakt / skala[0] if skala[0] > 0 else 0.0
    else:
        k = max(i for i in range(5) if exakt >= skala[i])
        position = k + 1 + (exakt - skala[k]) / (skala[k + 1] - skala[k])
    obergrenze = 6.0 if nummer >= 5 else nummer + 0.99
    return round(min(max(position, float(nummer)), obergrenze), 2)


@dataclass
class _Wert:
    """Was eine Kategorie über ihren Wert wissen muss."""
    exakt: float | None
    nummer: int
    vorlaeufig: bool = False
    gedeckelt: bool = False         # Gemeinschaft unter 12 Monaten


def _kategorie(schluessel: str, zeitraum: str, zeitraum_text: str, w: _Wert, *, untertitel: str | None = None,
               erklaerung_zusatz: str = "", zustand: str | None = None, zusatz: str | None = None,
               prognose: str | None = None) -> Kategorie:
    """Kategorie mit Wert, Stufe, Abstand, Fortschritt und Skala; Vergleich, Hebel und Verlauf setzt der
    Aufrufer."""
    nummer = w.nummer
    wert = text = naechste = abstand = fortschritt = position = None
    if w.exakt is not None:
        wert, stellen = anzeige(schluessel, w.exakt, nummer)
        text = wert_text(schluessel, wert, stellen)
        position = skala_position(schluessel, w.exakt, nummer)
        if nummer >= 5:
            fortschritt = HOECHSTE_STUFE
        else:
            naechste = STUFEN[nummer]
            schwelle = SCHWELLEN[schluessel][nummer]
            if not (w.gedeckelt and w.exakt >= schwelle):
                minimum = 0.1 if stellen == 1 else 0.01
                abstand = round(max(schwelle - wert, minimum), stellen)
                einheit = "Sonnenjahre" if schluessel == "lebensleistung" else "Prozentpunkte"
                fortschritt = f"Noch {_zahl(abstand, stellen)} {einheit} bis {STUFEN_NAME[naechste]}"
                if prognose:
                    fortschritt += f", {prognose}"
    elif nummer < 5:
        naechste = STUFEN[nummer]
    stufe = stufe_aus_nummer(nummer)
    return Kategorie(
        schluessel=schluessel, name=NAME[schluessel], untertitel=untertitel or UNTERTITEL[schluessel],
        erklaerung=f"{ERKLAERUNG[schluessel]} {_schwellen_satz(schluessel)}{erklaerung_zusatz}",
        zeitraum=zeitraum, zeitraum_text=zeitraum_text, einheit=_einheit(schluessel), wert=wert, wert_text=text,
        stufe=stufe, stufe_nummer=nummer, vorlaeufig=w.vorlaeufig and w.exakt is not None, naechste=naechste,
        abstand=abstand, fortschritt_text=fortschritt, zustand_text=zustand, zusatz_text=zusatz,
        skala=list(SCHWELLEN[schluessel]), skala_position=position)


def _schwellen_satz(schluessel: str) -> str:
    s = SCHWELLEN[schluessel]
    if schluessel == "gemeinschaft":
        return ("Bronze ab dem ersten Monat mit geteiltem Strom, Silber ab 15 %, Gold ab 30 %, Platin ab 50 %, "
                "Diamant ab 70 %.")
    if schluessel == "lebensleistung":
        return "Bronze ab 1, Silber ab 3, Gold ab 6, Platin ab 10, Diamant ab 20 Sonnenjahren."
    teile = [f"{STUFEN_NAME[STUFEN[i]]} ab {_zahl(s[i])} %" for i in range(5)]
    return ", ".join(teile) + "."


def _datenregel(kennzahl: Kennzahl, heute: date, final: int = FINAL_TAGE) -> tuple[bool, bool, str | None]:
    """(hat Wert, vorläufig, Zustandssatz) nach 5.1 Nr. 3 für einen laufenden Zeitraum."""
    if kennzahl.tage < MINDEST_TAGE:
        ab = heute + timedelta(days=MINDEST_TAGE - kennzahl.tage)
        return False, False, ZU_WENIGE_DATEN.format(monat_jahr=monat_text(ab))
    if kennzahl.tage < final:
        return True, True, None
    return True, False, None


def _vorlaeufig_satz(schluessel: str, kennzahl: Kennzahl, kategorie_wert: str, heute: date) -> str:
    ab = heute + timedelta(days=FINAL_TAGE - kennzahl.tage)
    return VORLAEUFIG.format(monat=MONATSNAMEN[kennzahl.erster.month - 1], wert=kategorie_wert,
                             monat_jahr=monat_text(ab))


# ------------------------------------------------------------------ Rollende Werte (Präfixsummen)

class _Praefix:
    """Summen über Kalendertage: summe(von, bis) in O(1). `werte` je Tag ein Tupel gleicher Länge."""

    def __init__(self, werte: dict[date, tuple[float, ...]], breite: int) -> None:
        self.beginn = min(werte) if werte else date(2000, 1, 1)   # leer: beliebiger Anfang, alle Summen 0
        ende = max(werte) if werte else self.beginn
        self.breite = breite
        laenge = (ende - self.beginn).days + 1
        self.summen = [(0.0,) * breite]
        for i in range(laenge):
            tag = self.beginn + timedelta(days=i)
            zeile = werte.get(tag)
            vorher = self.summen[-1]
            self.summen.append(vorher if zeile is None else tuple(a + b for a, b in zip(vorher, zeile)))

    def summe(self, von: date, bis: date) -> tuple[float, ...]:
        i = min(max((von - self.beginn).days, 0), len(self.summen) - 1)
        j = min(max((bis - self.beginn).days + 1, 0), len(self.summen) - 1)
        if j <= i:
            return (0.0,) * self.breite
        return tuple(b - a for a, b in zip(self.summen[i], self.summen[j]))


@dataclass
class _Rollend:
    """Stufen des laufenden Werts an allen finalen Tagen: erster Tag je Stufe und höchste Stufe."""
    erster_tag: dict[int, date] = field(default_factory=dict)   # Nummer -> erster Tag mit mindestens dieser Stufe
    am_ersten_finalen: int = 0                                   # Stufe am ersten finalen Tag
    erster_finaler: date | None = None
    hoechste: int = 0
    hoechste_seit: date | None = None


def _rollend(praefix: _Praefix, schluessel: str, von: date, bis: date, wert) -> _Rollend:
    """Laufender Wert für jeden Tag e in [von, bis] über [e − 364, e]; nur finale Tage (≥ 330)."""
    ergebnis = _Rollend()
    tag = von
    while tag <= bis:
        summen = praefix.summe(tag - timedelta(days=TAGE_LAUFEND - 1), tag)
        if summen[-1] >= FINAL_TAGE:
            nummer = stufe_nummer(schluessel, wert(summen))
            if ergebnis.erster_finaler is None:
                ergebnis.erster_finaler, ergebnis.am_ersten_finalen = tag, nummer
            for n in range(1, nummer + 1):
                ergebnis.erster_tag.setdefault(n, tag)
            if nummer > ergebnis.hoechste:
                ergebnis.hoechste, ergebnis.hoechste_seit = nummer, tag
        tag += timedelta(days=1)
    return ergebnis


# ------------------------------------------------------------------ Hebel (5.1 Nr. 13, [K 4.2], Texte [K 6.5])

@dataclass(frozen=True)
class Zeitraum:
    """Zeitraum einer Schätzung für Texte: „2026“ bzw. „in den letzten 12 Monaten“, Saison „2025/26“."""
    jahr_text: str                  # für „wäre {Jahr} … erreichbar gewesen“
    annahmen_text: str              # „der letzten 12 Monate“, „im Winter 2025/26“, „des Jahres 2025“
    saison: str | None = None


def jahr_text_laufend(stand: date) -> str:
    """Das Jahr des Stands, wenn mindestens 330 der 365 Tage darin liegen, sonst „in den letzten 12 Monaten“."""
    beginn = stand - timedelta(days=TAGE_LAUFEND - 1)
    im_jahr = (stand - max(beginn, date(stand.year, 1, 1))).days + 1
    return str(stand.year) if im_jahr >= FINAL_TAGE else "in den letzten 12 Monaten"


def _hebel_stufe(schluessel: str, exakt: float, nummer: int, von: float) -> tuple[bool, str | None]:
    """(zeigen, Stufe): Untergrenze erreicht eine höhere Stufe, sonst mindestens 5 Prozentpunkte mehr."""
    neu = stufe_nummer(schluessel, von)
    if neu > nummer:
        return True, STUFEN[neu - 1]
    return von - exakt >= HEBEL_MIN_PUNKTE, None


def _prozent_ganz(wert: float) -> str:
    return _zahl(runden(wert))


def speicher_hebel(schluessel: str, anlage: Anlage, tage: Sequence[Tagesbilanz], exakt: float, nummer: int,
                   zeitraum: Zeitraum) -> Hebel | None:
    """Speicher für Anlagen ohne Speicher (Unabhängigkeit, Winter): je Tag M = min(0,9·E; B; 0,9·K),
    U' = (V − B + f·ΣM) / V mit f = 0,8 bis 1,0 (wie speicher_potenzial())."""
    if anlage.leistung_kwp <= 0:
        return None
    groesse = vorgeschlagene_speichergroesse(anlage.leistung_kwp)
    nutzbar = groesse * SPEICHER_NUTZBAR
    v = sum(max(t.verbrauch_kwh, 0.0) for t in tage)
    b = sum(max(t.netz_bezug_kwh, 0.0) for t in tage)
    if v <= 0:
        return None
    mehr = sum(max(min(t.einspeisung_kwh * SPEICHER_WIRKUNGSGRAD, t.netz_bezug_kwh, nutzbar), 0.0) for t in tage)
    von, bis = ((v - b + f * mehr) / v * 100 for f in SPEICHER_ABSCHLAG)
    von, bis = min(von, 100.0), min(bis, 100.0)
    zeigen, stufe = _hebel_stufe(schluessel, exakt, nummer, von)
    if not zeigen:
        return None
    if stufe is None:
        text = f"Mit einem Speicher wären geschätzt {_zahl(von, 1)} bis {_zahl(bis, 1)} % möglich gewesen."
        beratung = "Ich interessiere mich für einen Speicher."
    elif schluessel == "winter":
        text = f"Mit einem Speicher wäre der Winter {zeitraum.saison} {STUFEN_NAME[stufe]} gewesen, geschätzt."
        beratung = (f"Ich interessiere mich für einen Speicher. Laut Energie-App wäre der Winter {zeitraum.saison} "
                    f"{STUFEN_NAME[stufe]} gewesen.")
    else:
        text = (f"Mit einem Speicher wäre {zeitraum.jahr_text} {STUFEN_NAME[stufe]} in der Unabhängigkeit "
                "erreichbar gewesen, geschätzt.")
        beratung = (f"Ich interessiere mich für einen Speicher. Laut Energie-App wäre {zeitraum.jahr_text} "
                    f"{STUFEN_NAME[stufe]} in der Unabhängigkeit erreichbar gewesen.")
    annahmen = (f"Geschätzt aus Ihren Tageswerten {zeitraum.annahmen_text}: Speicher {_zahl(groesse)} kWh, davon "
                f"90 % nutzbar, Wirkungsgrad 90 %. Vorsichtig gerechnet mit 80 bis 100 % der berechneten "
                f"Mehrnutzung: {_prozent_ganz(von)} bis {_prozent_ganz(bis)} % statt {_prozent_ganz(exakt)} %.")
    return Hebel(art="speicher", produkt=True, text=text, von=runden(von, 1), bis=runden(bis, 1), stufe=stufe,
                 annahmen=annahmen, aktion="beratung", beratung_text=beratung)


def geschirrspueler_hebel(tage: Sequence[Tagesbilanz], mit_speicher: bool, exakt: float, nummer: int,
                          zeitraum: Zeitraum) -> Hebel | None:
    """Ein Geschirrspüler je Woche mittags (rund 1 kWh) in jeder Woche mit mindestens einem Tag, an dem so
    viel eingespeist wurde: D steigt um diese kWh / Σ möglich."""
    moeglich = 0.0
    wochen = set()
    for t in tage:
        werte = direktnutzung_tag(t, mit_speicher)
        if werte is None:
            continue
        moeglich += werte[1]
        if t.einspeisung_kwh >= GESCHIRRSPUELER_KWH:
            wochen.add(t.datum.isocalendar()[:2])
    if moeglich <= 0 or not wochen:
        return None
    kwh = GESCHIRRSPUELER_KWH * len(wochen)
    delta = kwh / moeglich * 100
    neu = min(exakt + delta, 100.0)
    zeigen, stufe = _hebel_stufe("direktnutzung", exakt, nummer, neu)
    if not zeigen:
        return None
    return Hebel(
        art="verhalten", produkt=False,
        text=(f"Starten Sie den Geschirrspüler an sonnigen Tagen mittags. Einmal pro Woche bringt das etwa "
              f"{_zahl(delta, 1)} Prozentpunkte, geschätzt."),
        von=runden(neu, 1), bis=runden(neu, 1), stufe=stufe,
        annahmen=(f"Geschätzt aus Ihren Tageswerten {zeitraum.annahmen_text}: je Woche ein Lauf mit rund "
                  f"{_zahl(GESCHIRRSPUELER_KWH)} kWh (moderne Geräte brauchen laut Umweltbundesamt weniger als 1 kWh "
                  "je Spülgang), an einem sonnigen Tag in die Mittagszeit verschoben. Gezählt "
                  f"{'ist die eine Woche' if len(wochen) == 1 else f'sind die {len(wochen)} Wochen'} mit "
                  f"mindestens einem Tag, an dem mindestens {_zahl(GESCHIRRSPUELER_KWH)} kWh ins Netz ging. Das sind "
                  f"{_zahl(kwh)} kWh mehr direkt genutzter Sonnenstrom."))


def smartassistant_hebel(anlage: Anlage, tage: Sequence[Tagesbilanz], mit_speicher: bool, exakt: float,
                         nummer: int, zeitraum: Zeitraum) -> Hebel | None:
    """Heizstab über den SmartAssistant als neue Last (5.4): direkt + R, möglich = min(PV; Verbrauch + R),
    R von ein/aus (Untergrenze) bis geregelt (Obergrenze)."""
    stab = {s.datum: s for s in smartassistant.heizstab_tage(tage, anlage.breitengrad)}
    summen = [[0.0, 0.0], [0.0, 0.0]]       # je Variante: direkt, möglich
    for t in tage:
        werte = direktnutzung_tag(t, mit_speicher)
        if werte is None or t.datum not in stab:
            continue
        for i, r in enumerate((stab[t.datum].ein_aus_kwh, stab[t.datum].geregelt_kwh)):
            summen[i][0] += werte[0] + r
            summen[i][1] += max(min(t.pv_kwh, t.verbrauch_kwh + r), 0.0)
    von, bis = (_quote(d, m) for d, m in summen)
    if von is None or bis is None:
        return None
    zeigen, stufe = _hebel_stufe("direktnutzung", exakt, nummer, von)
    if not zeigen:
        return None
    if stufe is None:
        text = f"Mit Huawei SmartAssistant und Heizstab wären geschätzt {_zahl(von, 1)} bis {_zahl(bis, 1)} % möglich gewesen."
        beratung = "Ich interessiere mich für den Huawei SmartAssistant mit Heizstab."
    else:
        text = (f"Mit Huawei SmartAssistant und Heizstab im Boiler wäre {zeitraum.jahr_text} {STUFEN_NAME[stufe]} "
                "in der Direktnutzung erreichbar gewesen, geschätzt.")
        beratung = (f"Ich interessiere mich für den Huawei SmartAssistant mit Heizstab. Laut Energie-App wäre "
                    f"{zeitraum.jahr_text} {STUFEN_NAME[stufe]} in der Direktnutzung erreichbar gewesen.")
    annahmen = (f"Geschätzt aus Ihren Tageswerten {zeitraum.annahmen_text}: Boiler 200 Liter, Erwärmung mit "
                "Überschuss von 55 auf 70 °C, Heizstab 3 kW. Untere Zahl bei einem Heizstab, der nur ein- und "
                "ausschaltet, obere bei einem geregelten.")
    if mit_speicher:
        annahmen += " Ihr Speicher wird zuerst geladen."
    return Hebel(art="smartassistant", produkt=True, text=text, von=runden(von, 1), bis=runden(bis, 1), stufe=stufe,
                 annahmen=annahmen, aktion="beratung", beratung_text=beratung)


def _produkt_zuletzt(hebel: list[Hebel]) -> list[Hebel]:
    """Erst Verhalten, dann höchstens ein Produkt (größter Stufensprung, dann größter Zuwachs)."""
    verhalten = [h for h in hebel if not h.produkt][:1]
    produkte = sorted((h for h in hebel if h.produkt),
                      key=lambda h: (-(STUFEN.index(h.stufe) + 1 if h.stufe else 0), -(h.von or 0.0)))
    return verhalten + produkte[:1]


# ------------------------------------------------------------------ Chronik (5.1 Nr. 12)

def _stufe_eintrag(schluessel: str, nummer: int, am: date | None) -> Abzeichen:
    stufe = STUFEN[nummer - 1]
    schwelle = SCHWELLEN[schluessel][nummer - 1]
    if schluessel == "lebensleistung":
        titel = f"Lebensleistung {STUFEN_NAME[stufe]}: {SONNENJAHRE_WORT[stufe]}"
        text = (f"Erzeugung seit der Inbetriebnahme erstmals mindestens {_zahl(schwelle)} "
                f"{'Sonnenjahr' if schwelle == 1 else 'Sonnenjahre'}.")
    elif schluessel == "gemeinschaft" and nummer == 1:
        titel = "Gemeinschaft: erster Monat mit geteiltem Strom"
        text = "Erster endgültiger Monat, in dem Strom Ihrer Anlage im Haus genutzt wurde (Werte des Netzbetreibers)."
    else:
        titel = f"{STUFEN_NAME[stufe]} in {NAME[schluessel]}"
        text = f"Laufender Wert erstmals mindestens {_zahl(schwelle)} %."
    return Abzeichen(id=f"stufe_{schluessel}_{stufe}", titel=titel, text=text, icon="stern", erreicht=True,
                     erreicht_am=am, fortschritt=1.0)


def _abschluss_eintrag(schluessel: str, zeitraum: str, nummer: int, text_wert: str, am: date) -> Abzeichen:
    stufe = STUFEN_NAME[STUFEN[nummer - 1]]
    if schluessel == "winter":
        titel = f"Winter {zeitraum.replace('-', '/')}: {stufe}"
    else:
        titel = f"Jahresabschluss {zeitraum}: {NAME[schluessel]} {stufe}"
    return Abzeichen(id=f"abschluss_{schluessel}_{zeitraum}", titel=titel, text=f"Ergebnis: {text_wert}.",
                     icon="krone", erreicht=True, erreicht_am=am, fortschritt=1.0)


def _stufen_eintraege(schluessel: str, rollend: _Rollend, datum_bekannt: bool) -> list[Abzeichen]:
    """Je erreichte Stufe ein Eintrag; Datum nur, wenn es sicher das erste Mal war (vollständiger Verlauf
    oder später als der erste finale Tag erreicht)."""
    liste = []
    for nummer, tag in sorted(rollend.erster_tag.items()):
        sicher = datum_bekannt or not (tag == rollend.erster_finaler and nummer <= rollend.am_ersten_finalen)
        liste.append(_stufe_eintrag(schluessel, nummer, tag if sicher else None))
    return liste


# ------------------------------------------------------------------ Gemeinsame Rechnung je Anlage

@dataclass
class Ergebnis:
    stufen: Stufen
    chronik: list[Abzeichen]
    stufen_zeile: str | None         # für die Speicher-Karte (SpeicherPotenzial.stufen_zeile)


@dataclass
class _Kontext:
    anlage: Anlage
    fertig: list[Tagesbilanz]        # abgeschlossene Tage im geladenen Zeitraum, sortiert
    heute: date
    stand: date
    hat_speicher: bool | None
    gea: GeaAuswertung | None
    gea_anlage: bool
    tabellen: Tabellen | None
    datum_bekannt: bool

    @property
    def mit_speicher(self) -> bool:
        """Für die Direktnutzung (5.1 Nr. 6): ohne Speichergröße zählt ein fehlender Ladewert als 0."""
        return ist_speicher(self.anlage)


def _gruppen(hat_speicher: bool | None) -> list[str]:
    if hat_speicher is None:
        return ["alle"]
    return ["mit_speicher" if hat_speicher else "ohne_speicher", "alle"]


def _vergleich(kx: _Kontext, kategorie: Kategorie, exakt: float | None, zeitraum: str) -> None:
    """Bänder nach 5.2 Nr. 2, nur für endgültige Werte."""
    if exakt is None:
        return
    schluessel = kategorie.schluessel
    if schluessel == "lebensleistung":
        return
    if kx.gea_anlage:
        kategorie.vergleich_hinweis = vergleich.MEHRPARTEIENHAUS
        return
    if schluessel == "gemeinschaft":
        kategorie.vergleich_hinweis = vergleich.ZU_WENIGE
        return
    if kategorie.vorlaeufig:
        return
    gruppen = _gruppen(kx.hat_speicher) if schluessel in ("unabhaengigkeit", "winter") else ["alle"]
    kategorie.vergleich, kategorie.vergleich_hinweis = vergleich.vergleich(schluessel, zeitraum, exakt, gruppen,
                                                                           kx.tabellen)


def _jahre_abgeschlossen(kx: _Kontext) -> list[int]:
    """Kalenderjahre im geladenen Zeitraum, deren Ergebnis feststeht (ab 2. Jänner), neueste zuerst."""
    if not kx.fertig:
        return []
    erstes = kx.fertig[0].datum.year
    return [j for j in range(kx.heute.year - 1, erstes - 1, -1) if kx.heute >= date(j + 1, 1, 2)]


def _laufend_tage(kx: _Kontext) -> list[Tagesbilanz]:
    return im_zeitraum(kx.fertig, kx.stand - timedelta(days=TAGE_LAUFEND - 1), kx.stand)


def _prozent_kategorie(kx: _Kontext, schluessel: str, rechnen, komponenten, wert_aus_summen,
                       chronik: list[Abzeichen]) -> tuple[Kategorie, Kennzahl]:
    """Unabhängigkeit, Direktnutzung, Solar laden: laufender Wert, Verlauf, Chronik, höchste Stufe."""
    laufend = _laufend_tage(kx)
    kennzahl = rechnen(laufend)
    hat_wert, vorlaeufig, zustand = _datenregel(kennzahl, kx.heute)
    if schluessel == "solar_laden" and hat_wert and kennzahl.wert is None:
        zustand = ZU_WENIGE_LADUNGEN
    if hat_wert and kennzahl.wert is None and schluessel != "solar_laden":
        zustand = OHNE_VERBRAUCH
    exakt = kennzahl.wert if hat_wert else None
    nummer = stufe_nummer(schluessel, exakt)

    # rollender Wert über den geladenen Zeitraum: höchste Stufe und Chronik
    werte = {t.datum: komponenten(t) for t in kx.fertig}
    werte = {d: w for d, w in werte.items() if w is not None}
    rollend = _Rollend()
    if werte:
        praefix = _Praefix(werte, len(next(iter(werte.values()))))
        rollend = _rollend(praefix, schluessel, min(werte), kx.stand, wert_aus_summen)
    chronik.extend(_stufen_eintraege(schluessel, rollend, kx.datum_bekannt))

    zusatz = None
    if schluessel == "unabhaengigkeit" and exakt is not None and not vorlaeufig and ist_speicher(kx.anlage):
        mit = [t for t in laufend if t.speicher_entladen_kwh is not None]
        verbrauch = sum(t.verbrauch_kwh for t in mit)
        if len(mit) >= FINAL_TAGE and verbrauch > 0:
            beitrag = sum(t.speicher_entladen_kwh for t in mit) / verbrauch * 100
            zusatz = f"Ihr Speicher hat in den letzten 12 Monaten rund {_zahl(beitrag)} Prozentpunkte beigetragen."
    kategorie = _kategorie(schluessel, "laufend", "Letzte 12 Monate", _Wert(exakt, nummer, vorlaeufig),
                           erklaerung_zusatz=f" Stand der Daten: {datum_text(kx.stand)}.", zustand=zustand,
                           zusatz=zusatz)
    if vorlaeufig and exakt is not None:
        kategorie.zustand_text = _vorlaeufig_satz(schluessel, kennzahl, kategorie.wert_text, kx.heute)
    if exakt is not None and not vorlaeufig and rollend.hoechste > nummer and rollend.hoechste_seit is not None:
        kategorie.hoechste = STUFEN[rollend.hoechste - 1]
        kategorie.hoechste_seit = rollend.hoechste_seit
        jetzt_name = STUFEN_NAME[STUFEN[nummer - 1]] if nummer else "unter Bronze"
        kategorie.zustand_text = (f"Laufend {jetzt_name}. Höchste Stufe: {STUFEN_NAME[kategorie.hoechste]}, "
                                  f"{monat_text(rollend.hoechste_seit)}.")

    # Verlauf und Jahresabschlüsse
    for jahr in _jahre_abgeschlossen(kx):
        kz = rechnen(im_zeitraum(kx.fertig, date(jahr, 1, 1), date(jahr, 12, 31)))
        if kz.tage < FINAL_TAGE or kz.wert is None:
            continue
        n = stufe_nummer(schluessel, kz.wert)
        w, stellen = anzeige(schluessel, kz.wert, n)
        text = wert_text(schluessel, w, stellen)
        kategorie.verlauf.append(Jahreswert(zeitraum=str(jahr), zeitraum_text=str(jahr), stufe=stufe_aus_nummer(n),
                                            wert_text=text))
        if n:
            chronik.append(_abschluss_eintrag(schluessel, str(jahr), n, text, date(jahr + 1, 1, 2)))
    _vergleich(kx, kategorie, exakt, "laufend")
    return kategorie, kennzahl


def _u_summen(t: Tagesbilanz) -> tuple[float, float, float]:
    return max(t.verbrauch_kwh, 0.0), max(t.netz_bezug_kwh, 0.0), 1.0


def _u_wert(summen: tuple[float, ...]) -> float | None:
    return _quote(summen[0] - summen[1], summen[0])


def _sl_summen(t: Tagesbilanz) -> tuple[float, float, float] | None:
    if t.wallbox_kwh is None or t.wallbox_sonne_kwh is None:
        return None
    return t.wallbox_kwh, t.wallbox_sonne_kwh, 1.0


def _sl_wert(summen: tuple[float, ...]) -> float | None:
    return _quote(summen[1], summen[0]) if summen[0] >= LADUNG_MIN_KWH else None


def _quote_wert(summen: tuple[float, ...]) -> float | None:
    return _quote(summen[0], summen[1])


def _unabhaengigkeit(kx: _Kontext, chronik: list[Abzeichen], zeitraum: Zeitraum) -> Kategorie:
    kategorie, kennzahl = _prozent_kategorie(kx, "unabhaengigkeit", unabhaengigkeit, _u_summen, _u_wert, chronik)
    if kategorie.wert is not None and not kategorie.vorlaeufig and kx.hat_speicher is False:
        hebel = speicher_hebel("unabhaengigkeit", kx.anlage, _laufend_tage(kx), kennzahl.wert,
                               kategorie.stufe_nummer, zeitraum)
        kategorie.hebel = _produkt_zuletzt([hebel] if hebel else [])
    return kategorie


def _direktnutzung(kx: _Kontext, chronik: list[Abzeichen], zeitraum: Zeitraum) -> Kategorie:
    mit_speicher = kx.mit_speicher

    def komponenten(t: Tagesbilanz):
        werte = direktnutzung_tag(t, mit_speicher)
        return None if werte is None else (werte[0], werte[1], 1.0)

    kategorie, kennzahl = _prozent_kategorie(kx, "direktnutzung", lambda tage: direktnutzung(tage, mit_speicher),
                                             komponenten, _quote_wert, chronik)
    if kategorie.wert is not None and not kategorie.vorlaeufig and kategorie.stufe_nummer < 5:
        kategorie.hebel = direktnutzung_hebel(kx.anlage, _laufend_tage(kx), mit_speicher, kennzahl.wert,
                                              kategorie.stufe_nummer, zeitraum, gea=kx.gea_anlage)
    return kategorie


def direktnutzung_hebel(anlage: Anlage, tage: Sequence[Tagesbilanz], mit_speicher: bool, exakt: float, nummer: int,
                        zeitraum: Zeitraum, *, gea: bool) -> list[Hebel]:
    liste = []
    tipp = geschirrspueler_hebel(tage, mit_speicher, exakt, nummer, zeitraum)
    if tipp:
        liste.append(tipp)
    if anlage.hat_smartassistant is False and not gea:
        produkt = smartassistant_hebel(anlage, tage, mit_speicher, exakt, nummer, zeitraum)
        if produkt:
            liste.append(produkt)
    return _produkt_zuletzt(liste)


def _solar_laden(kx: _Kontext, chronik: list[Abzeichen]) -> Kategorie | None:
    """Nur mit Wallbox und mindestens 30 Tagen mit Ladewerten in den letzten 12 Monaten."""
    if not kx.anlage.hat_wallbox:
        return None
    if solar_laden(_laufend_tage(kx)).tage < MINDEST_TAGE:
        return None
    kategorie, _ = _prozent_kategorie(kx, "solar_laden", solar_laden, _sl_summen, _sl_wert, chronik)
    if kategorie.wert is not None and kategorie.stufe_nummer < 5 and kx.anlage.hat_ladestation:
        kategorie.hebel = [Hebel(art="verhalten", produkt=False, text=WALLBOX_HEBEL, aktion="wallbox")]
    return kategorie


def _winter_wert(tage: Sequence[Tagesbilanz]) -> tuple[Kennzahl, bool, bool]:
    """(Kennzahl, hat Wert, vorläufig) einer Saison: final ab 100 Tagen, vorläufig ab 30."""
    kz = unabhaengigkeit(tage)
    return kz, kz.tage >= MINDEST_TAGE and kz.wert is not None, kz.tage < WINTER_FINAL_TAGE


def _winter(kx: _Kontext, chronik: list[Abzeichen]) -> Kategorie:
    beginn = letzte_abgeschlossene_saison(kx.heute)
    von, bis = saison_tage(beginn)
    tage = im_zeitraum(kx.fertig, von, bis)
    kz, hat_wert, vorlaeufig = _winter_wert(tage)
    exakt = kz.wert if hat_wert else None
    nummer = stufe_nummer("winter", exakt)
    laufend = laufende_saison(kx.stand, kx.heute)
    if laufend is not None:
        start, _ = saison_tage(laufend)
        jetzt = unabhaengigkeit(im_zeitraum(kx.fertig, start, kx.stand))
        zustand = None
        if jetzt.wert is not None:
            zustand = (f"Saison {saison_kurz(laufend)} läuft, Stand {datum_text(kx.stand, mit_jahr=False)}: "
                       f"{wert_text('winter', runden(jetzt.wert, 1))}.")
    else:
        zustand = NAECHSTE_SAISON
    if exakt is None and kz.tage and kz.wert is None and kz.tage >= MINDEST_TAGE:
        zustand = OHNE_VERBRAUCH
    kategorie = _kategorie("winter", saison_schluessel(beginn), f"Winter {saison_kurz(beginn)}",
                           _Wert(exakt, nummer, vorlaeufig), zustand=zustand,
                           erklaerung_zusatz=f" Gerechnet vom {datum_text(von)} bis {datum_text(bis)}.")
    # Verlauf: frühere abgeschlossene Saisons; Chronik: Abschlüsse aller abgeschlossenen Saisons
    if kx.fertig:
        for saison in range(beginn, kx.fertig[0].datum.year - 2, -1):
            s_von, s_bis = saison_tage(saison)
            s_kz, s_hat, s_vorl = _winter_wert(im_zeitraum(kx.fertig, s_von, s_bis))
            if not s_hat or s_vorl:
                continue
            n = stufe_nummer("winter", s_kz.wert)
            w, stellen = anzeige("winter", s_kz.wert, n)
            text = wert_text("winter", w, stellen)
            if saison != beginn:
                kategorie.verlauf.append(Jahreswert(zeitraum=saison_schluessel(saison),
                                                    zeitraum_text=f"Winter {saison_kurz(saison)}",
                                                    stufe=stufe_aus_nummer(n), wert_text=text))
            if n:
                chronik.append(_abschluss_eintrag("winter", saison_schluessel(saison), n, text,
                                                  date(saison + 1, 3, 1)))
    if exakt is not None and not vorlaeufig and kx.hat_speicher is False:
        hebel = speicher_hebel("winter", kx.anlage, tage, exakt, nummer,
                               Zeitraum(jahr_text=str(beginn + 1), annahmen_text=f"im Winter {saison_kurz(beginn)}",
                                        saison=saison_kurz(beginn)))
        kategorie.hebel = _produkt_zuletzt([hebel] if hebel else [])
    _vergleich(kx, kategorie, exakt, saison_schluessel(beginn))
    return kategorie


# --- Gemeinschaft

def _g_wert(monate: Sequence[GeaMonat]) -> float | None:
    abgegeben = sum(m.bilanz.abgegeben_kwh for m in monate)
    return _quote(sum(m.bilanz.im_haus_genutzt_kwh for m in monate), abgegeben)


def _monatsende(beginn: date) -> date:
    return date(beginn.year, beginn.month, calendar.monthrange(beginn.year, beginn.month)[1])


def gemeinschaft_nummer(wert: float | None, geteilt: bool, monate_final: int) -> tuple[int, bool]:
    """(Stufe, gedeckelt): Bronze ab dem ersten Monat mit geteiltem Strom, höher erst nach 12 Monaten."""
    if not geteilt or wert is None:
        return 0, False
    voll = max(stufe_nummer("gemeinschaft", wert), 1)
    if monate_final < GEMEINSCHAFT_MONATE:
        return 1, voll > 1
    return voll, False


def _gemeinschaft(kx: _Kontext, chronik: list[Abzeichen]) -> Kategorie:
    erklaerung_zusatz = ""
    if not kx.gea_anlage:
        kategorie = _kategorie("gemeinschaft", "laufend", "Letzte 12 Monate", _Wert(None, 0), zustand=NICHT_DABEI)
        eingespeist = sum(t.einspeisung_kwh for t in _laufend_tage(kx))
        if config.NACHBARSTROM_URL and eingespeist >= NACHBARSTROM_MIN_KWH:
            kategorie.hebel = [Hebel(art="nachbarstrom", produkt=True, text=NACHBARSTROM_HEBEL, aktion="nachbarstrom")]
        return kategorie
    gea = kx.gea
    if gea is None or not gea.monate:
        return _kategorie("gemeinschaft", "laufend", "Letzte 12 Monate", _Wert(None, 0))
    if gea.daten_bis is not None:
        erklaerung_zusatz = f" Werte des Netzbetreibers, Daten bis {datum_text(gea.daten_bis)}."
    final = [m for m in gea.monate if m.endgueltig]
    erster_geteilt = next((m for m in final if m.bilanz.im_haus_genutzt_kwh > 0), None)
    letzte = final[-GEMEINSCHAFT_MONATE:]
    exakt = _g_wert(letzte) if letzte else None
    nummer, gedeckelt = gemeinschaft_nummer(exakt, erster_geteilt is not None, len(final))
    zustand = None
    nach_final = [m for m in gea.monate if not m.endgueltig and (not final or m.beginn > final[-1].beginn)]
    if exakt is not None and len(final) < GEMEINSCHAFT_MONATE:
        zustand = (f"Zwischenstand nach {len(final)} {'Monat' if len(final) == 1 else 'Monaten'}: "
                   f"{wert_text('gemeinschaft', runden(exakt, 1))}. Silber und höher nach 12 Monaten.")
    elif nach_final:
        zustand = f"{MONATSNAMEN[nach_final[0].beginn.month - 1]} noch vorläufig."
    kategorie = _kategorie("gemeinschaft", "laufend", "Letzte 12 Monate", _Wert(exakt, nummer, gedeckelt=gedeckelt),
                           zustand=zustand, erklaerung_zusatz=erklaerung_zusatz)

    # Chronik: Bronze mit dem ersten geteilten Monat, höhere Stufen aus 12-Monats-Werten je Monatsende
    if erster_geteilt is not None:
        # sicher der erste Monat, wenn davor schon Monate geladen sind oder die Daten bei aktiv_seit beginnen
        sicher = erster_geteilt.beginn > gea.monate[0].beginn or gea.monate[0].beginn <= gea.aktiv_seit
        chronik.append(_stufe_eintrag("gemeinschaft", 1, _monatsende(erster_geteilt.beginn) if sicher else None))
        hoechste, seit = 0, None
        erreicht: dict[int, date] = {}
        for i in range(GEMEINSCHAFT_MONATE - 1, len(final)):
            n, _ = gemeinschaft_nummer(_g_wert(final[i - GEMEINSCHAFT_MONATE + 1:i + 1]), True, i + 1)
            for k in range(2, n + 1):
                erreicht.setdefault(k, _monatsende(final[i].beginn))
            if n > hoechste:
                hoechste, seit = n, _monatsende(final[i].beginn)
        for k, am in sorted(erreicht.items()):
            chronik.append(_stufe_eintrag("gemeinschaft", k, am))
        if exakt is not None and hoechste > nummer and seit is not None and not gedeckelt:
            kategorie.hoechste, kategorie.hoechste_seit = STUFEN[hoechste - 1], seit
    # Verlauf und Abschlüsse: Jahre mit endgültigem Dezember
    for jahr in sorted({m.beginn.year for m in final}, reverse=True):
        dezember = date(jahr, 12, 31)
        if gea.daten_bis is None or gea.daten_bis < dezember or kx.heute < date(jahr + 1, 1, GEMEINSCHAFT_ABSCHLUSS_TAG):
            continue
        im_jahr = [m for m in final if m.beginn.year == jahr]
        wert = _g_wert(im_jahr)
        bis_dahin = sum(1 for m in final if m.beginn.year <= jahr)
        n, _ = gemeinschaft_nummer(wert, any(m.bilanz.im_haus_genutzt_kwh > 0 for m in im_jahr), bis_dahin)
        if wert is None:
            continue
        w, stellen = anzeige("gemeinschaft", wert, n)
        text = wert_text("gemeinschaft", w, stellen)
        kategorie.verlauf.append(Jahreswert(zeitraum=str(jahr), zeitraum_text=str(jahr), stufe=stufe_aus_nummer(n),
                                            wert_text=text))
        if n:
            chronik.append(_abschluss_eintrag("gemeinschaft", str(jahr), n, text,
                                              date(jahr + 1, 1, GEMEINSCHAFT_ABSCHLUSS_TAG)))
    _vergleich(kx, kategorie, exakt, "laufend")
    return kategorie


# --- Lebensleistung

def _lebensleistung(kx: _Kontext, chronik: list[Abzeichen], bis: date | None = None) -> Kategorie:
    anlage = kx.anlage
    bis = bis or kx.stand
    tage = [t for t in kx.fertig if t.datum <= bis]
    seit_text = monat_text(anlage.inbetriebnahme)
    untertitel = UNTERTITEL["lebensleistung"].format(monat_jahr=seit_text)
    if anlage.leistung_kwp <= 0 or not tage:
        return _kategorie("lebensleistung", "gesamt", f"Seit {seit_text}", _Wert(None, 0), untertitel=untertitel)
    geschaetzt = tage[0].datum > anlage.inbetriebnahme
    vorher = vorher_saisonal(anlage, tage) if geschaetzt else 0.0
    summe = vorher + sum(max(t.pv_kwh, 0.0) for t in tage)
    je_kwp = 1000 * anlage.leistung_kwp
    exakt = summe / je_kwp
    nummer = stufe_nummer("lebensleistung", exakt)

    # Chronik: erster Tag je Schwelle; schon vor dem Zeitraum erreicht → ohne Datum
    laufend_summe = vorher
    erreicht: dict[int, date | None] = {n: None for n in range(1, stufe_nummer("lebensleistung", vorher / je_kwp) + 1)}
    for t in tage:
        laufend_summe += max(t.pv_kwh, 0.0)
        for n in range(1, stufe_nummer("lebensleistung", laufend_summe / je_kwp) + 1):
            erreicht.setdefault(n, t.datum)
    for n, am in sorted(erreicht.items()):
        chronik.append(_stufe_eintrag("lebensleistung", n, am if kx.datum_bekannt else None))

    prognose = None
    if nummer < 5:
        prognose = _prognose(tage, anlage, summe, SCHWELLEN["lebensleistung"][nummer] * je_kwp, bis)
    faktor, _ = co2_faktor()
    zusatz = f"{_zahl(summe / 1000, 1)} MWh erzeugt"
    if faktor is not None:
        zusatz += f", {_zahl(summe * faktor / 1000, 1)} t CO₂ vermieden"
    erklaerung = f" Stand der Daten: {datum_text(bis)}."
    if geschaetzt and vorher > 0:
        erklaerung += (f" Der Ertrag vor {monat_text(tage[0].datum)} ist aus denselben Kalendertagen späterer "
                       "Jahre geschätzt.")
    return _kategorie("lebensleistung", "gesamt", f"Seit {seit_text}", _Wert(exakt, nummer), untertitel=untertitel,
                      erklaerung_zusatz=erklaerung, zusatz=zusatz, prognose=prognose)


def vorher_saisonal(anlage: Anlage, tage: Sequence[Tagesbilanz]) -> float:
    """Geschätzter PV-Ertrag (kWh) von der Inbetriebnahme bis zum ersten geladenen Tag: je Tag der Ertrag
    desselben Kalendertags im nächsten geladenen Jahr; fehlt er (29. Februar, Lücke), das Mittel der geladenen
    Tage. Ohne ein ganzes geladenes Jahr keine Schätzung (0)."""
    if len(tage) < TAGE_LAUFEND:
        return 0.0
    pv = {t.datum: max(t.pv_kwh, 0.0) for t in tage}
    mittel = sum(pv.values()) / len(pv)
    erster, letzter = tage[0].datum, tage[-1].datum
    summe = 0.0
    tag = anlage.inbetriebnahme
    while tag < erster:
        wert = None
        for jahr in range(erster.year, letzter.year + 1):
            if jahr <= tag.year:
                continue
            try:
                spaeter = tag.replace(year=jahr)
            except ValueError:      # 29. Februar
                break
            if spaeter in pv:
                wert = pv[spaeter]
                break
        summe += mittel if wert is None else wert
        tag += timedelta(days=1)
    return summe


def _prognose(tage: Sequence[Tagesbilanz], anlage: Anlage, summe: float, ziel: float, stand: date) -> str | None:
    """Monatserträge der letzten 12 Monate fortschreiben: „voraussichtlich im Herbst 2027“."""
    fenster = im_zeitraum(tage, stand - timedelta(days=TAGE_LAUFEND - 1), stand)
    if len(fenster) < FINAL_TAGE:
        return None
    je_monat = [0.0] * 13
    for t in fenster:
        je_monat[t.datum.month] += max(t.pv_kwh, 0.0)
    if sum(je_monat) <= 0:
        return None
    kumuliert = summe
    jahr, monat = stand.year, stand.month
    tage_im_monat = calendar.monthrange(jahr, monat)[1]
    kumuliert += je_monat[monat] * (tage_im_monat - stand.day) / tage_im_monat
    for _ in range(12 * 60):
        if kumuliert >= ziel:
            return f"voraussichtlich im {JAHRESZEITEN[monat]} {jahr}"
        jahr, monat = (jahr + 1, 1) if monat == 12 else (jahr, monat + 1)
        kumuliert += je_monat[monat]
    return None


# ------------------------------------------------------------------ Einblicke

def berechnen(anlage: Anlage, alle: Sequence[Tagesbilanz], heute: date, *, hat_speicher: bool | None,
              gea: GeaAuswertung | None, tabellen: Tabellen | None, datum_bekannt: bool) -> Ergebnis:
    """Stufen der Einblicke (laufend), Chronik-Einträge und die Zusatzzeile der Speicher-Karte.
    `alle`: Tage des geladenen Zeitraums (höchstens 24 Monate, heute eingeschlossen), sortiert."""
    stand = heute - timedelta(days=1)
    fertig = sorted((t for t in alle if t.datum <= stand), key=lambda t: t.datum)
    kx = _Kontext(anlage=anlage, fertig=fertig, heute=heute, stand=stand,
                  hat_speicher=speicher_bekannt(anlage, fertig, hat_speicher), gea=gea,
                  gea_anlage=anlage.id in config.GEA_ZUORDNUNG, tabellen=tabellen, datum_bekannt=datum_bekannt)
    zeitraum = Zeitraum(jahr_text=jahr_text_laufend(stand), annahmen_text="der letzten 12 Monate")
    chronik: list[Abzeichen] = []
    kategorien = [
        _unabhaengigkeit(kx, chronik, zeitraum),
        _direktnutzung(kx, chronik, zeitraum),
        _winter(kx, chronik),
        _gemeinschaft(kx, chronik),
        _lebensleistung(kx, chronik),
    ]
    laden = _solar_laden(kx, chronik)
    if laden is not None:
        kategorien.append(laden)
    stufen_zeile = None
    speicher = next((h for h in kategorien[0].hebel if h.art == "speicher" and h.stufe), None)
    if speicher is not None:
        stufen_zeile = (f"Damit wäre {zeitraum.jahr_text} {STUFEN_NAME[speicher.stufe]} in der Unabhängigkeit "
                        "erreichbar gewesen, geschätzt.")
    chronik.sort(key=_chronik_folge)
    return Ergebnis(stufen=Stufen(stand=stand, kategorien=kategorien), chronik=chronik, stufen_zeile=stufen_zeile)


def _chronik_folge(eintrag: Abzeichen) -> tuple:
    """Nach Datum (ohne Datum zuerst: vor dem geladenen Zeitraum), dann Stufen vor Abschlüssen, Reihenfolge
    der Kategorien und der Stufen."""
    art, rest = eintrag.id.split("_", 1)
    kategorie = next(k for k in KATEGORIEN if rest.startswith(k + "_"))
    teil = rest[len(kategorie) + 1:]
    return (eintrag.erreicht_am or date.min, art == "abschluss", KATEGORIEN.index(kategorie),
            STUFEN.index(teil) if teil in STUFEN else 0, teil)


# ------------------------------------------------------------------ Jahresrückblick

@dataclass
class JahresErgebnis:
    kategorien: list[Kategorie]
    hinweis: str | None
    schaetzung: str | None


def jahr_berechnen(anlage: Anlage, tage: Sequence[Tagesbilanz], jahr: int, heute: date, *,
                   hat_speicher: bool | None, gea: GeaAuswertung | None,
                   tabellen: Tabellen | None) -> JahresErgebnis:
    """Stufen eines Kalenderjahres für die Story (Winter: die Saison, die im Jahr endete). `tage`: die
    geladenen Tage (Jahr und Vorjahr)."""
    stand = min(heute - timedelta(days=1), date(jahr, 12, 31))
    fertig = sorted((t for t in tage if t.datum <= stand), key=lambda t: t.datum)
    kx = _Kontext(anlage=anlage, fertig=fertig, heute=heute, stand=stand,
                  hat_speicher=speicher_bekannt(anlage, fertig, hat_speicher), gea=gea,
                  gea_anlage=anlage.id in config.GEA_ZUORDNUNG, tabellen=tabellen, datum_bekannt=False)
    laufendes_jahr = heute < date(jahr + 1, 1, 2)
    tabelle_zeitraum = "laufend" if jahr == heute.year or laufendes_jahr else str(jahr)
    zeitraum = Zeitraum(jahr_text=str(jahr), annahmen_text=f"des Jahres {jahr}")
    im_jahr = im_zeitraum(fertig, date(jahr, 1, 1), stand)
    kategorien: list[Kategorie] = []

    def prozent(schluessel: str, kennzahl: Kennzahl) -> tuple[Kategorie, float | None]:
        hat_wert = kennzahl.tage >= MINDEST_TAGE and kennzahl.wert is not None
        exakt = kennzahl.wert if hat_wert else None
        nummer = stufe_nummer(schluessel, exakt)
        kategorie = _kategorie(schluessel, str(jahr), str(jahr),
                               _Wert(exakt, nummer, hat_wert and kennzahl.tage < FINAL_TAGE),
                               erklaerung_zusatz=f" Gerechnet für {jahr}, Stand der Daten: {datum_text(stand)}.")
        _vergleich(kx, kategorie, exakt, tabelle_zeitraum)
        return kategorie, exakt

    u, u_wert = prozent("unabhaengigkeit", unabhaengigkeit(im_jahr))
    if u_wert is not None and not u.vorlaeufig and kx.hat_speicher is False:
        hebel = speicher_hebel("unabhaengigkeit", anlage, im_jahr, u_wert, u.stufe_nummer, zeitraum)
        u.hebel = _produkt_zuletzt([hebel] if hebel else [])
    kategorien.append(u)
    mit_speicher = kx.mit_speicher
    d, d_wert = prozent("direktnutzung", direktnutzung(im_jahr, mit_speicher))
    if d_wert is not None and not d.vorlaeufig and d.stufe_nummer < 5:
        d.hebel = direktnutzung_hebel(anlage, im_jahr, mit_speicher, d_wert, d.stufe_nummer, zeitraum,
                                      gea=kx.gea_anlage)
    kategorien.append(d)

    # Winter: die Saison, die im Jahr endete
    saison = jahr - 1
    s_von, s_bis = saison_tage(saison)
    s_tage = im_zeitraum(fertig, s_von, min(s_bis, stand))
    kz, hat_wert, vorlaeufig = _winter_wert(s_tage)
    exakt = kz.wert if hat_wert else None
    nummer = stufe_nummer("winter", exakt)
    w = _kategorie("winter", saison_schluessel(saison), f"Winter {saison_kurz(saison)}",
                   _Wert(exakt, nummer, vorlaeufig),
                   erklaerung_zusatz=f" Gerechnet vom {datum_text(s_von)} bis {datum_text(s_bis)}.")
    if exakt is not None and not vorlaeufig and kx.hat_speicher is False:
        hebel = speicher_hebel("winter", anlage, s_tage, exakt, nummer,
                               Zeitraum(jahr_text=str(jahr), annahmen_text=f"im Winter {saison_kurz(saison)}",
                                        saison=saison_kurz(saison)))
        w.hebel = _produkt_zuletzt([hebel] if hebel else [])
    _vergleich(kx, w, exakt, saison_schluessel(saison))
    kategorien.append(w)

    kategorien.append(_gemeinschaft_jahr(kx, jahr))
    kategorien.append(_lebensleistung(kx, [], bis=stand))
    if anlage.hat_wallbox:
        sl = solar_laden(im_jahr)
        if sl.tage >= MINDEST_TAGE:
            k, _ = prozent("solar_laden", sl)
            if sl.wert is None:
                k.zustand_text = ZU_WENIGE_LADUNGEN
            kategorien.append(k)

    hinweis = None
    if laufendes_jahr:
        hinweis = f"Stand {datum_text(stand, mit_jahr=False)}. Der Jahreswert steht Anfang Jänner fest."
    return JahresErgebnis(kategorien=kategorien, hinweis=hinweis, schaetzung=_schaetzung(kategorien))


def _gemeinschaft_jahr(kx: _Kontext, jahr: int) -> Kategorie:
    if not kx.gea_anlage:
        return _kategorie("gemeinschaft", str(jahr), str(jahr), _Wert(None, 0), zustand=NICHT_DABEI)
    gea = kx.gea
    if gea is None:
        return _kategorie("gemeinschaft", str(jahr), str(jahr), _Wert(None, 0))
    final = [m for m in gea.monate if m.endgueltig]
    im_jahr = [m for m in final if m.beginn.year == jahr]
    wert = _g_wert(im_jahr) if im_jahr else None
    bis_dahin = sum(1 for m in final if m.beginn.year <= jahr)
    nummer, gedeckelt = gemeinschaft_nummer(wert, any(m.bilanz.im_haus_genutzt_kwh > 0 for m in im_jahr), bis_dahin)
    zustand = None
    offen = [m for m in gea.monate if not m.endgueltig and m.beginn.year == jahr]
    if wert is not None and bis_dahin < GEMEINSCHAFT_MONATE:
        zustand = (f"Zwischenstand nach {bis_dahin} {'Monat' if bis_dahin == 1 else 'Monaten'}: "
                   f"{wert_text('gemeinschaft', runden(wert, 1))}. Silber und höher nach 12 Monaten.")
    elif offen:
        zustand = f"{MONATSNAMEN[offen[0].beginn.month - 1]} noch vorläufig."
    zusatz = f" Werte des Netzbetreibers, Daten bis {datum_text(gea.daten_bis)}." if gea.daten_bis else ""
    kategorie = _kategorie("gemeinschaft", str(jahr), str(jahr), _Wert(wert, nummer, gedeckelt=gedeckelt),
                           zustand=zustand, erklaerung_zusatz=zusatz)
    _vergleich(kx, kategorie, wert, str(jahr))
    return kategorie


def _schaetzung(kategorien: Sequence[Kategorie]) -> str | None:
    """Der größte Stufensprung eines Produkts im Jahr als Satz (bei Gleichstand der größte Zuwachs)."""
    beste = None
    for kategorie in kategorien:
        for h in kategorie.hebel:
            if not h.produkt or h.stufe is None or kategorie.wert is None:
                continue
            sprung = STUFEN.index(h.stufe) + 1 - kategorie.stufe_nummer
            zuwachs = (h.von or 0.0) - kategorie.wert
            if beste is None or (sprung, zuwachs) > beste[0]:
                beste = ((sprung, zuwachs), h.text)
    return beste[1] if beste else None


# ------------------------------------------------------------------ Wochenlauf des Vergleichs

async def tage_fuer_vergleich(quelle: DatenquelleMitCache, anlage: Anlage, heute: date,
                              warten: float) -> list[Tagesbilanz]:
    """Abgeschlossene Tage der letzten 24 Monate (wie die Einblicke); fehlt ein Monat, keine (leere Liste)."""
    beginn = zeitraum_beginn(anlage, heute)
    if beginn >= heute:
        return []
    monate = _monate_von_bis((beginn.year, beginn.month), (heute.year, heute.month))
    geladen = await quelle.monate(anlage.id, monate, zeitbudget=warten)
    if any(m not in geladen for m in monate):
        return []
    return sorted((t for v in geladen.values() for t in v.tage if beginn <= t.datum < heute), key=lambda t: t.datum)


def kennzahlen_fuer_vergleich(anlage: Anlage, tage: Sequence[Tagesbilanz], heute: date) -> dict[str, float]:
    """Endgültige Werte einer Anlage für die Quantil-Tabellen: `<kategorie>|<zeitraum>|<gruppe>`. Leer,
    wenn die letzten 365 Tage weniger als 330 Tage Daten haben (die Anlage nimmt dann nicht teil)."""
    stand = heute - timedelta(days=1)
    fertig = [t for t in tage if t.datum <= stand]
    laufend = im_zeitraum(fertig, stand - timedelta(days=TAGE_LAUFEND - 1), stand)
    if len(laufend) < FINAL_TAGE:
        return {}
    speicher = speicher_bekannt(anlage, fertig)
    gruppen = (["mit_speicher" if speicher else "ohne_speicher"] if speicher is not None else []) + ["alle"]
    mit_speicher = bool(speicher)
    werte: dict[str, float] = {}

    def eintragen(kategorie: str, zeitraum: str, kz: Kennzahl, final: int, mit_gruppen: bool) -> None:
        if kz.wert is None or kz.tage < final:
            return
        for gruppe in (gruppen if mit_gruppen else ["alle"]):
            werte[f"{kategorie}|{zeitraum}|{gruppe}"] = round(kz.wert, 2)

    eintragen("unabhaengigkeit", "laufend", unabhaengigkeit(laufend), FINAL_TAGE, True)
    eintragen("direktnutzung", "laufend", direktnutzung(laufend, mit_speicher), FINAL_TAGE, False)
    if anlage.hat_wallbox:
        eintragen("solar_laden", "laufend", solar_laden(laufend), FINAL_TAGE, False)
    saison = letzte_abgeschlossene_saison(heute)
    eintragen("winter", saison_schluessel(saison), unabhaengigkeit(im_zeitraum(fertig, *saison_tage(saison))),
              WINTER_FINAL_TAGE, True)
    jahr = heute.year - 1 if heute >= date(heute.year, 1, 2) else heute.year - 2
    im_jahr = im_zeitraum(fertig, date(jahr, 1, 1), date(jahr, 12, 31))
    eintragen("unabhaengigkeit", str(jahr), unabhaengigkeit(im_jahr), FINAL_TAGE, True)
    eintragen("direktnutzung", str(jahr), direktnutzung(im_jahr, mit_speicher), FINAL_TAGE, False)
    if anlage.hat_wallbox:
        eintragen("solar_laden", str(jahr), solar_laden(im_jahr), FINAL_TAGE, False)
    return werte
