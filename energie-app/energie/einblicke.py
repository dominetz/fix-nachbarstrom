"""Einblicke und Jahresrückblick (VERTRAG-WOW.md): Ersparnis, CO2, Rekord, Serie, Abzeichen,
Tipps und Speicher-Potenzial, berechnet nur aus der Datenquelle (über den Zwischenspeicher).

Alles hier sind Schätzungen. Die Annahmen (Strompreise, CO2-Faktor mit Quelle) kommen aus
config.py und stehen in jeder Antwort im Feld "annahmen"; die App nennt Werte "ca." bzw. "geschätzt".

Datenbedarf (gleich für Demo und Huawei, nur über DatenquelleMitCache):
- tag(heute): Bilanz von heute (teilt sich den Zwischenspeicher mit der Ansicht "Heute").
- monat(): laufender Monat sowie bis zu REKORD_MONATE Kalendermonate zurück, nie vor der
  Inbetriebnahme. Ältere Monate über DatenquelleMitCache.monate(): nacheinander, abgeschlossene
  Monate lange im Monatsarchiv, und höchstens `zeitbudget` Sekunden Wartezeit (Rest lädt im
  Hintergrund weiter, die Antwort ist dann vorläufig und gilt nur kurz).
- live(): nur für die Tipps; fehlt er oder ist er veraltet, gibt es keine Tipps zum Augenblick.

Huawei-Abrufe eines kalten Einblicke-Aufrufs (nach einem Neustart, nichts im Zwischenspeicher,
Anlage älter als zwei Jahre):
- Im Aufruf selbst: getKpiStationDay 1 (laufender Monat, derselbe wie in der Monatsansicht),
  Verlauf je Gerät (device/history) bis zu 3 (heute, derselbe wie in der Ansicht "Heute",
  meist schon im Speicher), getDevRealKpi bis zu 3 (live, nur für Tipps und höchstens `zeitbudget` gewartet;
  meist schon im Speicher, die App wärmt ihn beim Start vor), stations/getDevList 0.
- Im Hintergrund: getKpiStationDay für bis zu 23 Vormonate, einer nach dem anderen (Huawei erlaubt
  Roundup(Anlagen/100) + 24 am Tag, siehe huawei/drossel.py) und höchstens config.VERLAUF_MONATE_JE_TAG (Standard 10)
  verschiedene in 24 h. Ein Abruf liefert den Monat für bis zu 100 Anlagen, cache.py übernimmt
  ihn gleich für alle ins Monatsarchiv. Bis alles da ist, sind die Einblicke vorläufig
  (Hinweis in annahmen.hinweis, nur 1 min gespeichert).
Nach drei Tagen ist der Verlauf so für alle Anlagen vollständig. Danach kosten Einblicke im Mittel
weniger als einen getKpiStationDay-Aufruf am Tag (der Vormonat, bis er ins Archiv kommt, und alle
90 Tage die Archivmonate neu), Aufrufe innerhalb der Cache-Zeiten nichts.
"""
import asyncio
import calendar
import logging
import math
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal
from typing import TYPE_CHECKING, NamedTuple

from . import config
from .modelle import (
    Abzeichen,
    Anlage,
    Annahmen,
    Einblicke,
    Jahresrueckblick,
    Kategorie,
    LiveWerte,
    SmartAssistantKarte,
    SpeicherPotenzial,
    Stufen,
    Tagesbilanz,
    Tipp,
    bilanz_berechnen,
    bilanz_summe,
)

if TYPE_CHECKING:   # nur für Typangaben: cache.py importiert dieses Modul
    from .cache import DatenquelleMitCache
    from .gea import GeaAuswertung

log = logging.getLogger(__name__)

# Zeitraum für Rekord, Serie und Abzeichen: Kalendermonate einschließlich des laufenden
# (Vertrag: höchstens 24 Monate zurück, nicht vor der Inbetriebnahme).
REKORD_MONATE = 24
MINDESTTAGE_REKORD = 7         # "Heute ist Rekord" erst, wenn es genug Vergleichstage gibt
SERIE_AUTARKIE = 50.0          # Prozent: Serie = Tage in Folge bis gestern mit mindestens so viel Autarkie

# Tipps zum Augenblick (Live-Werte)
UEBERSCHUSS_KW = 1.0           # so viel Einspeisung: "jetzt verbrauchen"
SPEICHER_VOLL_SOC = 95.0
SPEICHER_VOLL_EINSPEISUNG_KW = 0.3
SPEICHER_ABENDS_KW = 0.2       # Entladung bei (fast) ohne PV: der Speicher versorgt das Haus
NACHBARSTROM_TAGE = 30
NACHBARSTROM_AB_KWH = 100.0    # Einspeisung in den letzten NACHBARSTROM_TAGE Tagen
MAX_TIPPS = 3

# Speicher-Potenzial (nur ohne Speicher). SCHÄTZUNG, kein Angebot:
# - Größe ≈ 1 kWh je kWp, gerundet, mindestens 5 und höchstens 15 kWh (übliche Heimspeicher).
# - Nutzbar sind 90 % der Kapazität (Entladetiefe), von gespeichertem Strom kommen 90 % wieder
#   heraus (Lade- und Entladeverluste zusammen).
# - Je Tag nutzt der Speicher zusätzlich ≈ min(Einspeisung × 90 %, Netzbezug, nutzbare Kapazität):
#   Er kann nicht mehr speichern als übrig ist, nicht mehr abgeben als später gebraucht wird und
#   nicht mehr fassen als seine Kapazität. Tageswerte, also ohne Blick auf die Uhrzeit, ein
#   Speicher je Tag höchstens einmal voll.
# - Letzte bis zu 365 Tage, aufs Jahr hochgerechnet (bei weniger als einem Jahr linear; im Sommer
#   begonnen wird das eher zu hoch). Unter SPEICHER_MINDESTTAGE Tagen keine Schätzung.
SPEICHER_TAGE = 365
SPEICHER_MINDESTTAGE = 30
SPEICHER_KWH_JE_KWP = 1.0
SPEICHER_MIN_KWH, SPEICHER_MAX_KWH = 5.0, 15.0
SPEICHER_NUTZBAR = 0.9
SPEICHER_WIRKUNGSGRAD = 0.9
SPEICHER_TIPP_AB_EUR = 50.0    # erst ab so viel geschätzter Ersparnis im Jahr ein Tipp

# Abzeichen (in der App „Meilensteine“). Konstanten heißen wie die festen IDs, die Titel sind sachlich.
SONNENKOENIG_KWH_JE_KWP = 5.0  # „Spitzentag“
WINTERHELD_KWH_JE_KWP = 2.0    # „Starker Wintertag“
WINTERMONATE = (12, 1)         # Dezember und Jänner: die dunkelsten Monate
AUTARKIE_TAG_PROZENT = 90.0    # „Autarker Tag“
SERIE_ABZEICHEN_TAGE = 7       # „7-Tage-Serie“ (Autarkie mindestens SERIE_AUTARKIE)
MONAT_AUTARKIE_PROZENT = 50.0  # „Überwiegend autarker Monat“
MONAT_LUECKE_TAGE = 3          # ein "ganzer Monat" darf so viele Tage ohne Daten haben

# Jahresrückblick: Vorjahr gilt als vollständig mit Daten für mindestens so viele Tage
VORJAHR_MINDESTANTEIL = 0.95
TAGESREIHE_STELLEN = 2         # Jahresrueckblick.tage: kWh mit 2 Nachkommastellen (hält die Antwort klein)


class VerlaufUnvollstaendig(Exception):
    """Monate für den Jahresrückblick sind (noch) nicht geladen; sie laden im Hintergrund weiter.
    In der App 503: lieber später die richtige Geschichte als jetzt eine mit Lücken."""


# ------------------------------------------------------------------ Annahmen und Formatierung

# Zahlen in Texten wie Intl.NumberFormat('de-AT') in der App (VERTRAG-DESIGN.md, Feinschliff 8).
NBSP = "\N{NO-BREAK SPACE}"     # Tausendertrennzeichen U+00A0: geschütztes Leerzeichen, bricht nicht um
_RUNDEN = Context(prec=400, rounding=ROUND_HALF_UP)   # genug Stellen für jede endliche Gleitkommazahl


def _zahl(wert: float, stellen: int = 0) -> str:
    """Zahl für Texte wie Intl.NumberFormat('de-AT') in der App, damit dieselbe Zahl auf einem Bildschirm
    gleich aussieht: Tausender mit geschütztem Leerzeichen, Dezimalkomma (1 550; 10 136,5; 999).
    Gerundet wie Intl: die kürzeste Dezimaldarstellung, …5 vom Nullpunkt weg (96,5 → 97, Python allein
    rundet auf 96). Nicht endliche Werte: „–“ wie in der App."""
    if not math.isfinite(wert):
        return "–"
    gerundet = _RUNDEN.quantize(Decimal(repr(float(wert))), Decimal(1).scaleb(-stellen))
    return f"{gerundet:,f}".replace(",", NBSP).replace(".", ",")


def _kurz(wert: float) -> str:
    """Wie _zahl, eine Nachkommastelle nur wenn nötig (Intl mit maximumFractionDigits 1): 49,5 bzw. 36."""
    return _zahl(wert, 1).removesuffix(",0")


def _cent(eur_kwh: float) -> str:
    return f"{_kurz(eur_kwh * 100)} ct"


# Gemeinschaft (B1): Datum in Texten wie in der App (Intl de-AT): „20. Dezember 2026“, „April 2025“.
MONATSNAMEN = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
               "November", "Dezember")


def datum_text(tag: date, mit_jahr: bool = True) -> str:
    text = f"{tag.day}. {MONATSNAMEN[tag.month - 1]}"
    return f"{text} {tag.year}" if mit_jahr else text


def monat_text(tag: date, mit_jahr: bool = True) -> str:
    return f"{MONATSNAMEN[tag.month - 1]} {tag.year}" if mit_jahr else MONATSNAMEN[tag.month - 1]


def runden(wert: float, stellen: int = 0) -> float:
    """Kaufmännisch gerundet (…5 vom Nullpunkt weg) wie _zahl(), als Zahl; stellen < 0 rundet auf Zehner usw."""
    return float(_RUNDEN.quantize(Decimal(repr(float(wert))), Decimal(1).scaleb(-stellen)))


def co2_faktor() -> tuple[float | None, str | None]:
    """CO2-Faktor nur mit belegter Quelle; 0 oder ohne Quelle: kein CO2 (None, None)."""
    faktor, quelle = config.CO2_KG_KWH, config.CO2_QUELLE
    if not faktor or faktor <= 0 or not quelle:
        return None, None
    return faktor, quelle


def annahmen(vorlaeufig: bool = False, gea_satz: str | None = None) -> Annahmen:
    """Annahmen samt einem Satz für die UI; `vorlaeufig`: ältere Monate fehlen noch. `gea_satz`: wie der
    Vorteil bei einer GEA gerechnet ist (Gemeinschaft, B1: VERTRAG-GEMEINSCHAFT.md 5.3 Nr. 5)."""
    bezug, verguetung = config.BEZUGSPREIS_EUR_KWH, config.EINSPEISEVERGUETUNG_EUR_KWH
    faktor, quelle = co2_faktor()
    satz = f"Geschätzt mit {_cent(bezug)} Bezugspreis und {_cent(verguetung)} Einspeisevergütung je kWh"
    if config.PREISE_SIND_BEISPIELWERTE:
        satz += " (Beispielwerte)"
    if faktor is not None:
        satz += f" und {_zahl(faktor * 1000)} g CO₂ je kWh Netzstrom ({quelle})"
    satz += "."
    if gea_satz:
        satz += f" {gea_satz}"
    if vorlaeufig:
        satz += " Ältere Monate werden noch geladen, bis dahin fehlen einzelne Werte."
    return Annahmen(bezugspreis_eur_kwh=bezug, einspeiseverguetung_eur_kwh=verguetung,
                    co2_kg_kwh=faktor, co2_quelle=quelle, hinweis=satz)


def vorteil_eur(tage: Iterable[Tagesbilanz], gea: "GeaAuswertung | None" = None) -> float:
    """Geschätzter Vorteil: selbst verbrauchter Sonnenstrom spart den Bezugspreis, eingespeister
    bringt die Vergütung (Vertrag). Je Tag gerechnet, Werte nie negativ.

    Gemeinschaft (B1): Misst Huawei hinter dem Allgemeinzähler einer GEA, zählt der Anteil q der Einspeisung,
    den die Wohnungen im Haus genutzt haben, mit dem GEA-Preis statt der Vergütung
    (VERTRAG-GEMEINSCHAFT.md 5.3 Nr. 5)."""
    bezug, verguetung = config.BEZUGSPREIS_EUR_KWH, config.EINSPEISEVERGUETUNG_EUR_KWH
    korrigiert = gea is not None and gea.vorteil_korrigiert
    summe = 0.0
    for t in tage:
        preis = verguetung
        if korrigiert:
            q, tarif = gea.anteil(t.datum)
            preis = (1 - q) * verguetung + q * tarif
        summe += max(t.eigenverbrauch_kwh, 0.0) * bezug + max(t.einspeisung_kwh, 0.0) * preis
    return summe


def _co2_kg(pv_kwh: float) -> float | None:
    faktor, _ = co2_faktor()
    return None if faktor is None else round(max(pv_kwh, 0.0) * faktor, 1)


def _eur(wert: float) -> float:
    return round(max(wert, 0.0), 2)


# ------------------------------------------------------------------ Monate und Zeitraum

def _monat_plus(jahr: int, monat: int, anzahl: int) -> tuple[int, int]:
    index = jahr * 12 + (monat - 1) + anzahl
    return index // 12, index % 12 + 1


def _monate_von_bis(von: tuple[int, int], bis: tuple[int, int]) -> list[tuple[int, int]]:
    """Kalendermonate von `von` bis `bis` (je einschließlich), neueste zuerst."""
    liste, monat = [], bis
    while monat >= von:
        liste.append(monat)
        monat = _monat_plus(*monat, -1)
    return liste


def zeitraum_beginn(anlage: Anlage, heute: date) -> date:
    """Erster Tag für Rekord, Serie und Abzeichen: Beginn des Monats REKORD_MONATE − 1 Monate vor
    dem laufenden, aber nicht vor der Inbetriebnahme."""
    return max(date(*_monat_plus(heute.year, heute.month, 1 - REKORD_MONATE), 1), anlage.inbetriebnahme)


# ------------------------------------------------------------------ Einblicke

async def einblicke_berechnen(quelle: "DatenquelleMitCache", anlage: Anlage) -> tuple[Einblicke, bool]:
    """Einblicke für heute. Zweiter Wert: True, wenn alle Monate des Zeitraums geladen waren und die
    Live-Werte kamen (sonst ist das Ergebnis vorläufig, cache.py merkt es sich nur kurz: ohne Live-Werte
    fehlen Tipps und der Speicher-Hinweis, die sollen nicht für TTL_EINBLICKE ausbleiben)."""
    heute = quelle.jetzt().date()
    beginn = zeitraum_beginn(anlage, heute)
    monate = _monate_von_bis((beginn.year, beginn.month), (heute.year, heute.month)) if beginn <= heute else []
    laufend = (heute.year, heute.month)

    # Pflicht: heute und der laufende Monat. Fehler hier → 503 wie bei den anderen Endpunkten.
    if anlage.inbetriebnahme <= heute:
        heute_verlauf, monat_jetzt = await asyncio.gather(quelle.tag(anlage.id, heute),
                                                          quelle.monat(anlage.id, *laufend))
        heute_bilanz, tage_jetzt = heute_verlauf.bilanz, monat_jetzt.tage
    else:   # Inbetriebnahme erst in der Zukunft: noch nichts zu zeigen
        heute_bilanz, tage_jetzt = bilanz_berechnen(heute, 0, 0, 0, 0), []
    # Live-Werte nur für Tipps, ältere Monate für Rekord, Serie, Abzeichen und Speicher-Potenzial.
    live, verlauf = await asyncio.gather(_live_oder_none(quelle, anlage.id),
                                         quelle.monate(anlage.id, [m for m in monate if m != laufend]))
    vollstaendig = all(m in verlauf for m in monate if m != laufend)

    tage: dict[date, Tagesbilanz] = {}
    for liste in [*(v.tage for v in verlauf.values()), tage_jetzt]:
        for tag in liste:
            if beginn <= tag.datum < heute:
                tage[tag.datum] = tag
    if anlage.inbetriebnahme <= heute:
        tage[heute] = heute_bilanz
    alle = [tage[d] for d in sorted(tage)]

    dieses_jahr = [t for t in alle if t.datum.year == heute.year]
    rekord, heute_ist_rekord = _rekord(alle, heute_bilanz, heute, vollstaendig)
    serie = _serie(tage, heute)
    hat_speicher = _hat_speicher(anlage, live)
    potenzial = None if hat_speicher is not False else speicher_potenzial(anlage, alle, heute)
    # Datum eines Abzeichens nur, wenn der ganze Verlauf seit der Inbetriebnahme vorliegt.
    datum_bekannt = vollstaendig and beginn <= anlage.inbetriebnahme

    # Gemeinschaft (B1): GEA, Stufen mit Vergleich und Chronik, SmartAssistant (VERTRAG-GEMEINSCHAFT.md 5.1 bis 5.4)
    gea_anlage = anlage.id in config.GEA_ZUORDNUNG
    gea_daten = await _gea_auswertung(quelle, anlage, range(heute.year - 2, heute.year + 1))
    erweiterung = _gemeinschaft_einblicke(anlage, alle, heute, vollstaendig=vollstaendig, hat_speicher=hat_speicher,
                                          gea_daten=gea_daten, datum_bekannt=datum_bekannt)
    if potenzial is not None and erweiterung.stufen_zeile:
        potenzial = potenzial.model_copy(update={"stufen_zeile": erweiterung.stufen_zeile})

    ergebnis = Einblicke(
        datum=heute,
        vorteil_heute_eur=_eur(vorteil_eur([heute_bilanz], gea_daten)),
        vorteil_monat_eur=_eur(vorteil_eur((t for t in dieses_jahr if t.datum.month == heute.month), gea_daten)),
        vorteil_jahr_eur=_eur(vorteil_eur(dieses_jahr, gea_daten)),
        co2_heute_kg=_co2_kg(heute_bilanz.pv_kwh),
        co2_jahr_kg=_co2_kg(sum(t.pv_kwh for t in dieses_jahr)),
        rekord_tag=rekord,
        heute_ist_rekord=heute_ist_rekord,
        serie_tage=serie,
        abzeichen=abzeichen(anlage, alle, heute, serie, datum_bekannt) + erweiterung.chronik,
        tipps=tipps(anlage, live, hat_speicher, alle, heute, potenzial),
        speicher_potenzial=potenzial,
        annahmen=annahmen(vorlaeufig=not vollstaendig, gea_satz=_gea_satz(gea_anlage, gea_daten)),
        stufen=erweiterung.stufen,
        smartassistant=erweiterung.smartassistant,
        gea=gea_daten.jahre.get(heute.year) if gea_daten is not None else None,
    )
    return ergebnis, vollstaendig and live is not None


# ------------------------------------------------------------------ Gemeinschaft (B1): Stufen, GEA, SmartAssistant

class _Erweiterung(NamedTuple):
    stufen: Stufen | None
    chronik: list[Abzeichen]
    stufen_zeile: str | None
    smartassistant: SmartAssistantKarte | None


async def _gea_auswertung(quelle: "DatenquelleMitCache", anlage: Anlage,
                          jahre: Iterable[int]) -> "GeaAuswertung | None":
    """GEA-Daten nur für Anlagen in GEA_ZUORDNUNG; Fehler der Quelle ergeben None (ohne GEA weiter)."""
    if anlage.id not in config.GEA_ZUORDNUNG:
        return None
    from . import gea  # erst hier: gea.py nutzt Hilfen aus diesem Modul
    return await gea.auswertung(quelle, anlage.id, jahre)


def _gea_satz(gea_anlage: bool, gea_daten: "GeaAuswertung | None") -> str | None:
    """Satz für annahmen.hinweis: nur bei Anlagen mit GEA (5.3 Nr. 5)."""
    if not gea_anlage:
        return None
    from . import gea
    return gea_daten.satz() if gea_daten is not None else gea.SATZ_OHNE_GEA


def _gemeinschaft_einblicke(anlage: Anlage, alle: list[Tagesbilanz], heute: date, *, vollstaendig: bool,
                            hat_speicher: bool | None, gea_daten: "GeaAuswertung | None",
                            datum_bekannt: bool) -> _Erweiterung:
    """Stufen, Chronik und Speicher-Zeile nur mit vollständigem Verlauf (sonst wären Werte und Daten falsch);
    die SmartAssistant-Karte ebenso, außer der Kunde hat schon einen."""
    from . import smartassistant, stufen, vergleich
    karte = smartassistant.karte(anlage, alle, heute, gea=anlage.id in config.GEA_ZUORDNUNG)
    if karte is not None and karte.art != "vorhanden" and not vollstaendig:
        karte = None
    if not vollstaendig:
        return _Erweiterung(None, [], None, karte)
    ergebnis = stufen.berechnen(anlage, alle, heute, hat_speicher=hat_speicher, gea=gea_daten,
                                tabellen=vergleich.tabellen_laden(heute), datum_bekannt=datum_bekannt)
    return _Erweiterung(ergebnis.stufen, ergebnis.chronik, ergebnis.stufen_zeile, karte)


async def _live_oder_none(quelle: "DatenquelleMitCache", anlage_id: str) -> LiveWerte | None:
    """Live-Werte für die Tipps, höchstens `zeitbudget` Sekunden warten. Ein laufender Abruf wird
    nicht abgebrochen, er füllt den Zwischenspeicher fürs nächste Mal."""
    try:
        return await quelle.hoechstens(quelle.live(anlage_id))
    except asyncio.TimeoutError:
        return None
    except Exception as fehler:   # Tipps sind entbehrlich, die übrigen Einblicke nicht
        log.info("Live-Werte für Tipps nicht verfügbar (%s): %s", anlage_id, type(fehler).__name__)
        return None


def _hat_speicher(anlage: Anlage, live: LiveWerte | None) -> bool | None:
    """True/False, None = unklar. Huawei kennt die Speichergröße nicht immer (speicher_kwh None
    trotz Speicher); dann verrät ihn der Ladestand der Live-Werte. Ohne Live-Werte: unklar, und
    dann gibt es keinen Vorschlag, einen Speicher nachzurüsten."""
    if anlage.speicher_kwh and anlage.speicher_kwh > 0:
        return True
    if live is None:
        return None
    return live.speicher_soc is not None or live.speicher_laden_kw > 0 or live.speicher_entladen_kw > 0


def _rekord(alle: list[Tagesbilanz], heute_bilanz: Tagesbilanz, heute: date,
            vollstaendig: bool) -> tuple[Tagesbilanz | None, bool]:
    """Bester PV-Tag im Zeitraum (bei Gleichstand der frühere) und ob heute einen neuen Rekord
    aufstellt: mehr als jeder frühere Tag, genug Vergleichstage, Verlauf vollständig geladen."""
    if not alle:
        return None, False
    bester = max(alle, key=lambda t: (t.pv_kwh, -t.datum.toordinal()))
    if bester.pv_kwh <= 0:
        return None, False
    frueher = [t for t in alle if t.datum < heute]
    vergleich = sum(1 for t in frueher if t.pv_kwh > 0)
    neu = (vollstaendig and vergleich >= MINDESTTAGE_REKORD and heute_bilanz.datum == heute
           and heute_bilanz.pv_kwh > max(t.pv_kwh for t in frueher))
    return bester, neu


def _serie(tage: dict[date, Tagesbilanz], heute: date) -> int:
    """Tage in Folge bis gestern mit Autarkie ≥ SERIE_AUTARKIE; ein Tag ohne Daten beendet sie."""
    anzahl, tag = 0, heute - timedelta(days=1)
    while tag in tage and tage[tag].autarkie_prozent >= SERIE_AUTARKIE:
        anzahl += 1
        tag -= timedelta(days=1)
    return anzahl


# ------------------------------------------------------------------ Abzeichen

def _fortschritt(wert: float, erreicht: bool) -> float:
    """0..1; nicht erreicht höchstens 0,99, damit die UI keinen vollen Balken ohne Abzeichen zeigt."""
    if erreicht:
        return 1.0
    if not math.isfinite(wert):
        return 0.0
    return min(max(round(wert, 2), 0.0), 0.99)


def _abzeichen(id: str, titel: str, text: str, icon: str, am: date | None, fortschritt: float,
               datum_bekannt: bool, erreicht: bool | None = None) -> Abzeichen:
    erreicht = am is not None if erreicht is None else erreicht
    return Abzeichen(id=id, titel=titel, text=text, icon=icon, erreicht=erreicht,
                     erreicht_am=am if erreicht and datum_bekannt else None,
                     fortschritt=_fortschritt(fortschritt, erreicht))


# Vorsichtige Schätzung für die Zeit vor dem 24-Monats-Zeitraum: 80 % des mittleren Tagesertrags
# im Zeitraum (dieser umfasst dann volle Jahreszeiten). Der Abschlag deckt Ausfälle und Schwankungen ab.
VORHER_ANTEIL = 0.8


def _vorher_geschaetzt(anlage: Anlage, alle: list[Tagesbilanz]) -> float:
    """Geschätzter PV-Ertrag (kWh) zwischen Inbetriebnahme und Beginn der vorhandenen Tageswerte."""
    if not alle:
        return 0.0
    vorher_tage = (alle[0].datum - anlage.inbetriebnahme).days
    if vorher_tage <= 0 or len(alle) < 365:
        return 0.0
    mittel = sum(t.pv_kwh for t in alle) / len(alle)
    return max(VORHER_ANTEIL * mittel * vorher_tage, 0.0)


def _jahrestag(tag: date) -> date:
    try:
        return tag.replace(year=tag.year + 1)
    except ValueError:   # 29. Februar
        return tag.replace(year=tag.year + 1, day=28)


def abzeichen(anlage: Anlage, alle: list[Tagesbilanz], heute: date, serie: int,
              datum_bekannt: bool) -> list[Abzeichen]:
    """Acht feste Abzeichen, immer in derselben Reihenfolge. `alle`: Tage des Zeitraums, sortiert,
    heute (angefangen) eingeschlossen. Kriterien, die im Lauf des Tages wieder sinken können
    (Autarkie), zählen nur für abgeschlossene Tage. `datum_bekannt`: Verlauf seit der
    Inbetriebnahme vollständig, sonst bleibt erreicht_am leer (das erste Mal kann davor liegen).

    IDs und Icons ändern sich nie: Die App merkt sich gesehene Meilensteine je ID. Titel und Texte
    sachlich (VERTRAG-DESIGN.md, Sprache): Titel kurz und ohne Prozentzahl (die zeigt der Fortschritt),
    der Text nennt das genaue Kriterium; Autarkie heißt dort wie in der App „selbst versorgt“."""
    kwp = anlage.leistung_kwp
    fertig = [t for t in alle if t.datum < heute]
    liste = []

    # Summen-Abzeichen zählen seit der Inbetriebnahme. Liegt die Zeit davor außerhalb des
    # 24-Monats-Zeitraums, wird sie vorsichtig geschätzt (sonst erreicht eine ältere Anlage
    # „Zehn Megawattstunden“ nie, und ein erreichtes Abzeichen verschwindet, wenn der Zeitraum weiterrückt).
    vorher_kwh = _vorher_geschaetzt(anlage, alle) if not datum_bekannt else 0.0
    for id, titel, grenze, icon in (("erste_mwh", "Erste Megawattstunde", 1_000.0, "blitz"),
                                    ("zehn_mwh", "Zehn Megawattstunden", 10_000.0, "stern")):
        summe, am = vorher_kwh, None
        if summe >= grenze and alle:
            am = alle[0].datum   # schon vor dem Zeitraum erreicht; Datum unbekannt (erreicht_am bleibt leer)
        for t in alle:
            summe += t.pv_kwh
            if am is None and summe >= grenze:
                am = t.datum
        liste.append(_abzeichen(id, titel, f"{_zahl(grenze)} kWh Sonnenstrom erzeugt.", icon, am,
                                summe / grenze, datum_bekannt))

    # Tageswerte je kWp: ohne bekannte Leistung (kWp 0) nicht erreichbar
    for id, titel, je_kwp, tage, text, icon in (
            ("sonnenkoenig", "Spitzentag", SONNENKOENIG_KWH_JE_KWP, alle,
             "An einem Tag mindestens {kwh} kWh erzeugt ({je} kWh je kWp).", "krone"),
            ("winterheld", "Starker Wintertag", WINTERHELD_KWH_JE_KWP,
             [t for t in alle if t.datum.month in WINTERMONATE],
             "An einem Tag im Dezember oder Jänner mindestens {kwh} kWh erzeugt ({je} kWh je kWp).",
             "schneeflocke")):
        grenze = je_kwp * kwp
        am = next((t.datum for t in tage if t.pv_kwh >= grenze), None) if grenze > 0 else None
        bestwert = max((t.pv_kwh for t in tage), default=0.0)
        liste.append(_abzeichen(id, titel, text.format(kwh=_kurz(grenze), je=_kurz(je_kwp)), icon, am,
                                bestwert / grenze if grenze > 0 else 0.0, datum_bekannt))

    mit_verbrauch = [t for t in fertig if t.verbrauch_kwh > 0]
    am = next((t.datum for t in mit_verbrauch if t.autarkie_prozent >= AUTARKIE_TAG_PROZENT), None)
    bestwert = max((t.autarkie_prozent for t in mit_verbrauch), default=0.0)
    liste.append(_abzeichen("autarkie_tag", "Autarker Tag",
                            f"An einem Tag mindestens {_kurz(AUTARKIE_TAG_PROZENT)} % selbst versorgt.", "haus", am,
                            bestwert / AUTARKIE_TAG_PROZENT, datum_bekannt))

    am, lauf, vorher = None, 0, None
    for t in fertig:
        zusammenhaengend = vorher is not None and t.datum - vorher == timedelta(days=1)
        lauf = (lauf + 1 if zusammenhaengend else 1) if t.autarkie_prozent >= SERIE_AUTARKIE else 0
        vorher = t.datum
        if lauf >= SERIE_ABZEICHEN_TAGE:
            am = t.datum
            break
    liste.append(_abzeichen("serie_7", f"{SERIE_ABZEICHEN_TAGE}-Tage-Serie",
                            f"{SERIE_ABZEICHEN_TAGE} Tage in Folge mindestens {_kurz(SERIE_AUTARKIE)} % "
                            "selbst versorgt.", "flamme", am, serie / SERIE_ABZEICHEN_TAGE, datum_bekannt))

    # Monat: Autarkie ≥ 50 % heißt, mehr eigener Sonnenstrom verbraucht als Strom aus dem Netz bezogen.
    am, bestwert = None, 0.0
    for (jahr, monat), tage in _ganze_monate(anlage, fertig, heute):
        autarkie = bilanz_summe(date(jahr, monat, 1), tage).autarkie_prozent
        bestwert = max(bestwert, autarkie)
        if am is None and autarkie >= MONAT_AUTARKIE_PROZENT:
            am = date(jahr, monat, calendar.monthrange(jahr, monat)[1])
    liste.append(_abzeichen("eigenverbrauch_monat", "Überwiegend autarker Monat",
                            f"Einen Kalendermonat lang mindestens {_kurz(MONAT_AUTARKIE_PROZENT)} % selbst versorgt.",
                            "blatt", am, bestwert / MONAT_AUTARKIE_PROZENT, datum_bekannt))

    jahrestag = _jahrestag(anlage.inbetriebnahme)
    tage_in_betrieb = max((heute - anlage.inbetriebnahme).days, 0)
    liste.append(_abzeichen("ein_jahr", "Ein Jahr in Betrieb", "Ein Jahr seit der Inbetriebnahme.",
                            "sonne", jahrestag if jahrestag <= heute else None,
                            tage_in_betrieb / (jahrestag - anlage.inbetriebnahme).days, True))
    return liste


def _ganze_monate(anlage: Anlage, fertig: list[Tagesbilanz],
                  heute: date) -> list[tuple[tuple[int, int], list[Tagesbilanz]]]:
    """Abgeschlossene Kalendermonate, die ganz in die Betriebszeit fallen und (fast) lückenlos sind."""
    gruppen: dict[tuple[int, int], list[Tagesbilanz]] = {}
    for t in fertig:
        gruppen.setdefault((t.datum.year, t.datum.month), []).append(t)
    ergebnis = []
    for (jahr, monat), tage in sorted(gruppen.items()):
        laenge = calendar.monthrange(jahr, monat)[1]
        if (date(jahr, monat, 1) >= anlage.inbetriebnahme and date(jahr, monat, laenge) < heute
                and len(tage) >= laenge - MONAT_LUECKE_TAGE):
            ergebnis.append(((jahr, monat), tage))
    return ergebnis


# ------------------------------------------------------------------ Tipps

def tipps(anlage: Anlage, live: LiveWerte | None, hat_speicher: bool | None, alle: list[Tagesbilanz],
          heute: date, potenzial: SpeicherPotenzial | None) -> list[Tipp]:
    """0–3 Tipps, wichtigster zuerst: was man jetzt tun kann, dann was der Speicher gerade tut,
    dann Angebote (Speicher nachrüsten, Nachbarstrom)."""
    liste: list[Tipp] = []
    if live is not None and not live.veraltet:
        einspeisung = live.netz_einspeisung_kw
        if (hat_speicher and live.speicher_soc is not None and live.speicher_soc >= SPEICHER_VOLL_SOC
                and einspeisung >= SPEICHER_VOLL_EINSPEISUNG_KW):
            liste.append(Tipp(
                id="speicher_voll", art="speicher_voll", titel="Speicher voll",
                text=(f"Ihr Speicher ist voll ({_zahl(live.speicher_soc)} %), derzeit werden "
                      f"{_zahl(einspeisung, 1)} kW ins Netz eingespeist. Ein guter Zeitpunkt für Waschmaschine "
                      "oder Geschirrspüler.")))
        elif einspeisung >= UEBERSCHUSS_KW:
            if anlage.hat_wallbox and (live.wallbox_kw or 0) < 0.1:
                geraete = "Waschmaschine, Geschirrspüler, Trockner oder das Laden des E-Autos"
            else:
                geraete = "Waschmaschine, Geschirrspüler oder Trockner"
            liste.append(Tipp(id="jetzt_verbrauchen", art="jetzt_verbrauchen", titel="Überschuss jetzt nutzen",
                              text=f"Derzeit werden {_zahl(einspeisung, 1)} kW ins Netz eingespeist. "
                                   f"Ein guter Zeitpunkt für {geraete}."))
        if hat_speicher and live.speicher_entladen_kw >= SPEICHER_ABENDS_KW and live.pv_kw < SPEICHER_ABENDS_KW:
            liste.append(Tipp(
                id="speicher_abends", art="speicher_abends", titel="Speicher versorgt das Haus",
                text=f"Ihr Speicher liefert derzeit {_zahl(live.speicher_entladen_kw, 1)} kW Sonnenstrom, "
                     "den die Anlage tagsüber gespeichert hat."))

    if potenzial is not None and potenzial.ersparnis_eur_jahr >= SPEICHER_TIPP_AB_EUR:
        # „geschätzt“ gilt für beide Ergebnisse, „ca.“ nur für die vorgeschlagene Größe (Feinschliff 5)
        liste.append(Tipp(
            id="speicher_nachruesten", art="speicher_nachruesten", titel="Mehr Sonnenstrom selbst nutzen",
            text=(f"Mit einem Speicher von ca. {_zahl(potenzial.groesse_kwh)} kWh könnten Sie pro Jahr geschätzt "
                  f"{_zahl(potenzial.mehr_eigenverbrauch_kwh_jahr)} kWh mehr Sonnenstrom selbst nutzen und "
                  f"{_zahl(potenzial.ersparnis_eur_jahr)} € sparen.")))

    if config.NACHBARSTROM_URL:
        seit = heute - timedelta(days=NACHBARSTROM_TAGE)
        eingespeist = sum(t.einspeisung_kwh for t in alle if seit <= t.datum < heute)
        if eingespeist >= NACHBARSTROM_AB_KWH:
            liste.append(Tipp(
                id="nachbarstrom", art="nachbarstrom", titel="Überschuss an Nachbarn liefern",
                text=(f"In den letzten {NACHBARSTROM_TAGE} Tagen haben Sie {_zahl(eingespeist)} kWh ins Netz "
                      "eingespeist. Mit Nachbarstrom können Sie Ihren Überschuss an Haushalte in Ihrer Nähe "
                      "liefern."),
                link=config.NACHBARSTROM_URL, link_text="Mehr zu Nachbarstrom"))
    return liste[:MAX_TIPPS]


# ------------------------------------------------------------------ Speicher-Potenzial

def vorgeschlagene_speichergroesse(leistung_kwp: float) -> float:
    """≈ 1 kWh je kWp, auf ganze kWh gerundet (kaufmännisch), 5 bis 15 kWh."""
    return float(min(max(math.floor(leistung_kwp * SPEICHER_KWH_JE_KWP + 0.5), SPEICHER_MIN_KWH),
                     SPEICHER_MAX_KWH))


def speicher_potenzial(anlage: Anlage, alle: list[Tagesbilanz], heute: date) -> SpeicherPotenzial | None:
    """Geschätzter Nutzen eines nachgerüsteten Speichers (Annahmen oben bei SPEICHER_…);
    None mit Speicher, ohne bekannte Leistung oder mit zu wenig abgeschlossenen Tagen."""
    if (anlage.speicher_kwh and anlage.speicher_kwh > 0) or anlage.leistung_kwp <= 0:
        return None
    seit = heute - timedelta(days=SPEICHER_TAGE)
    tage = [t for t in alle if seit <= t.datum < heute]
    if len(tage) < SPEICHER_MINDESTTAGE:
        return None
    groesse = vorgeschlagene_speichergroesse(anlage.leistung_kwp)
    nutzbar = groesse * SPEICHER_NUTZBAR
    mehr = sum(min(t.einspeisung_kwh * SPEICHER_WIRKUNGSGRAD, t.netz_bezug_kwh, nutzbar) for t in tage)
    mehr = max(mehr, 0.0)
    vorher = bilanz_summe(tage[0].datum, tage)
    verbrauch = vorher.verbrauch_kwh
    nachher = ((verbrauch - vorher.netz_bezug_kwh + mehr) / verbrauch * 100) if verbrauch > 0 else 0.0
    # Auf 10 kWh gerundet (mehr Genauigkeit gibt die Schätzung nicht her); die Ersparnis aus dem
    # gerundeten Wert, damit die Zahlen in der App zueinander passen.
    mehr_jahr = round(mehr * 365 / len(tage), -1)
    ersparnis = mehr_jahr * max(config.BEZUGSPREIS_EUR_KWH - config.EINSPEISEVERGUETUNG_EUR_KWH, 0.0)
    return SpeicherPotenzial(
        groesse_kwh=groesse,
        zeitraum_tage=len(tage),
        mehr_eigenverbrauch_kwh_jahr=mehr_jahr,
        ersparnis_eur_jahr=_eur(ersparnis),
        autarkie_vorher_prozent=round(vorher.autarkie_prozent, 1),
        autarkie_nachher_prozent=round(min(max(nachher, vorher.autarkie_prozent), 100.0), 1),
    )


def _kategorien_filtern(kategorien: Iterable[Kategorie], *, vergleich: bool, angebote: bool) -> None:
    for kategorie in kategorien:
        if not vergleich:
            kategorie.vergleich = []
            kategorie.vergleich_hinweis = None
        if not angebote:
            kategorie.hebel = [h for h in kategorie.hebel if not h.produkt]


def einblicke_filtern(einblicke: Einblicke, *, vergleich: bool, angebote: bool) -> Einblicke:
    """Gemeinschaft (B1): Einblicke nach den Einstellungen eines Kunden (VERTRAG-GEMEINSCHAFT.md 6.3), auf einer
    Kopie, damit die zwischengespeicherte Antwort für andere Kunden unverändert bleibt."""
    if vergleich and angebote:
        return einblicke
    kopie = einblicke.model_copy(deep=True)
    if kopie.stufen is not None:
        _kategorien_filtern(kopie.stufen.kategorien, vergleich=vergleich, angebote=angebote)
    if not angebote:
        if kopie.speicher_potenzial is not None:
            kopie.speicher_potenzial.stufen_zeile = None
        if kopie.smartassistant is not None and kopie.smartassistant.art != "vorhanden":
            kopie.smartassistant = None
    return kopie


def rueckblick_filtern(rueckblick: Jahresrueckblick, *, vergleich: bool, angebote: bool) -> Jahresrueckblick:
    """Gemeinschaft (B1): Jahresrückblick nach den Einstellungen eines Kunden (6.3), auf einer Kopie."""
    if vergleich and angebote:
        return rueckblick
    kopie = rueckblick.model_copy(deep=True)
    _kategorien_filtern(kopie.stufen, vergleich=vergleich, angebote=angebote)
    if not vergleich:
        kopie.vergleich_band = None
    if not angebote:
        kopie.stufen_schaetzung = None
    return kopie


# ------------------------------------------------------------------ Jahresrückblick

async def jahresrueckblick_berechnen(quelle: "DatenquelleMitCache", anlage: Anlage,
                                     jahr: int) -> tuple[Jahresrueckblick, bool]:
    """Rückblick auf ein Kalenderjahr bis heute (laufendes Jahr) bzw. bis 31.12. Fehlen Monate des
    Jahres → VerlaufUnvollstaendig. Zweiter Wert: True, wenn auch das Vorjahr geladen werden konnte
    (sonst vorjahr_pv_kwh None und nur kurz gültig). Summen, Monate, beste Tage und die Tagesreihe
    `tage` stammen aus denselben Tagesbilanzen."""
    heute = quelle.jetzt().date()
    start = anlage.inbetriebnahme
    bis = min(heute, date(jahr, 12, 31))
    von = max((jahr, 1), (start.year, start.month))
    monate = _monate_von_bis(von, (bis.year, bis.month)) if von <= (bis.year, bis.month) else []
    vorjahr = _monate_von_bis((jahr - 1, 1), (jahr - 1, 12)) if start <= date(jahr - 1, 1, 1) else []
    # Gemeinschaft (B1): Für Winter und Lebensleistung braucht die Story auch das Vorjahr, wenn die Anlage
    # in ihm in Betrieb ging (VERTRAG-GEMEINSCHAFT.md 5.1).
    vorjahr_ab_start = (_monate_von_bis((start.year, start.month), (jahr - 1, 12))
                        if not vorjahr and start.year == jahr - 1 else [])
    geladen = await quelle.monate(anlage.id, monate + vorjahr + vorjahr_ab_start)
    fehlend = [m for m in monate if m not in geladen]
    if fehlend:
        raise VerlaufUnvollstaendig(f"{anlage.id}: {len(fehlend)} Monate von {jahr} noch nicht geladen")

    tage = sorted((t for m in monate for t in geladen[m].tage if start <= t.datum <= bis), key=lambda t: t.datum)
    je_monat: dict[int, list[Tagesbilanz]] = {}
    for t in tage:
        je_monat.setdefault(t.datum.month, []).append(t)
    monatsbilanzen = [bilanz_summe(date(jahr, m, 1), je_monat[m]) for m in sorted(je_monat)]

    vorjahr_pv = None
    vorjahr_geladen = all(m in geladen for m in vorjahr)
    if vorjahr and vorjahr_geladen:
        vorjahr_tage = [t for m in vorjahr for t in geladen[m].tage if t.datum.year == jahr - 1]
        if len(vorjahr_tage) >= VORJAHR_MINDESTANTEIL * (366 if calendar.isleap(jahr - 1) else 365):
            vorjahr_pv = round(sum(t.pv_kwh for t in vorjahr_tage), 1)

    # Gemeinschaft (B1): GEA, Stufen des Jahres und Vergleich (VERTRAG-GEMEINSCHAFT.md 5.1 bis 5.3)
    gea_anlage = anlage.id in config.GEA_ZUORDNUNG
    gea_daten = await _gea_auswertung(quelle, anlage, range(jahr - 1, jahr + 1))
    vorjahr_vollstaendig = all(m in geladen for m in vorjahr + vorjahr_ab_start)
    stufen_teil = _gemeinschaft_jahr(anlage, tage, [t for m in vorjahr + vorjahr_ab_start if m in geladen
                                                    for t in geladen[m].tage if start <= t.datum],
                                     jahr, heute, vorjahr_vollstaendig=vorjahr_vollstaendig, gea_daten=gea_daten)

    # Unabhängigster Tag nur aus abgeschlossenen Tagen: Der angefangene heutige Tag hat mittags
    # leicht 100 %, abends sinkt der Wert wieder (wie bei den Abzeichen).
    mit_verbrauch = [t for t in tage if t.verbrauch_kwh > 0 and t.datum < heute]
    rueckblick = Jahresrueckblick(
        jahr=jahr,
        bis=bis,
        tage_mit_daten=len(tage),
        summe=bilanz_summe(date(jahr, 1, 1), tage),
        monate=monatsbilanzen,
        tage=_tagesreihe(tage, date(jahr, 1, 1), bis),
        bester_tag=_bestes(tage, lambda t: t.pv_kwh),
        bester_monat=_bestes(monatsbilanzen, lambda t: t.pv_kwh),
        autarkster_tag=max(mit_verbrauch, key=lambda t: (t.autarkie_prozent, t.verbrauch_kwh), default=None),
        vorteil_eur=_eur(vorteil_eur(tage, gea_daten)),
        co2_kg=_co2_kg(sum(t.pv_kwh for t in tage)),
        vorjahr_pv_kwh=vorjahr_pv,
        annahmen=annahmen(gea_satz=_gea_satz(gea_anlage, gea_daten)),
        gea=gea_daten.jahre.get(jahr) if gea_daten is not None else None,
        **stufen_teil,
    )
    return rueckblick, vorjahr_geladen and vorjahr_vollstaendig


def _gemeinschaft_jahr(anlage: Anlage, tage: list[Tagesbilanz], vorjahr_tage: list[Tagesbilanz], jahr: int,
                       heute: date, *, vorjahr_vollstaendig: bool, gea_daten: "GeaAuswertung | None") -> dict:
    """Gemeinschaft (B1): Stufen des Jahres, Schätzzeile und Folie „vergleich“ für den Rückblick. Ohne das
    ganze Vorjahr (Winter, Lebensleistung) bleiben die Stufen leer; die Antwort gilt dann nur kurz."""
    from . import stufen, vergleich
    tabellen = vergleich.tabellen_laden(heute)
    felder: dict = {"vergleich_gemeinsam": vergleich.gemeinsam_folie(tabellen, jahr)}
    if not vorjahr_vollstaendig:
        return felder
    alle = sorted([*vorjahr_tage, *tage], key=lambda t: t.datum)
    ergebnis = stufen.jahr_berechnen(anlage, alle, jahr, heute, hat_speicher=None, gea=gea_daten, tabellen=tabellen)
    felder.update(stufen=ergebnis.kategorien, stufen_hinweis=ergebnis.hinweis, stufen_schaetzung=ergebnis.schaetzung,
                  vergleich_band=vergleich.story_band(ergebnis.kategorien, tabellen))
    return felder


def _tagesreihe(tage: Iterable[Tagesbilanz], erster: date, bis: date) -> list[float | None]:
    """PV-Ertrag (kWh) je Kalendertag von `erster` bis `bis` (je einschließlich), in Datumsfolge, genau
    ein Wert je Tag, gerundet und nie negativ. None: keine Tagesbilanz für den Tag (vor der
    Inbetriebnahme oder von der Datenquelle nicht geliefert); die App zeigt dort eine Lücke."""
    pv = {t.datum: t.pv_kwh for t in tage}
    reihe: list[float | None] = []
    for i in range((bis - erster).days + 1):
        wert = pv.get(erster + timedelta(days=i))
        reihe.append(None if wert is None else round(wert, TAGESREIHE_STELLEN) if wert > 0 else 0.0)
    return reihe


def _bestes(tage: list[Tagesbilanz], wert) -> Tagesbilanz | None:
    """Höchster Wert, bei Gleichstand der frühere; None ohne Tage oder wenn alles 0 ist."""
    bestes = max(tage, key=lambda t: (wert(t), -t.datum.toordinal()), default=None)
    return bestes if bestes is not None and wert(bestes) > 0 else None
