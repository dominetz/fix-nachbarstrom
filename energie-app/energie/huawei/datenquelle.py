"""HuaweiDatenquelle: echte Anlagendaten aus FusionSolar (Northbound API, API-Konto) im Format von modelle.py.

Quellenkürzel wie in client.py, vor allem [H26] (SmartPVMS 26.2.0) mit Kapitel. Was die Doku nicht
klärt, ist mit ANNAHME markiert und muss mit einem echten API-Konto geprüft werden.

Abbildung
---------
Anlage        <- stations [H26 5.1.1.1]: plantCode -> id, plantName -> name, plantAddress -> ort
                 (null -> ""), capacity (kWp) -> leistung_kwp, gridConnectionDate -> inbetriebnahme.
                 speicher_kwh: rated_capacity (kWh) der Speicher (Typ 39 oder 23093) aus getDevRealKpi
                 [H26 5.1.2.2], sonst aus dem Modell "LUNA2000-<kWh>-…" im Feld model [H26 5.1.1.2]
                 (ANNAHME: die Zahl sind kWh), sonst None, ebenso ohne Speicher.
                 hat_wallbox = False: Ladestationen (devTypeId 45577, 45578) stehen zwar in der
                 Geräteliste, ihre Werte liefert die API aber nicht [H26 8.10] (laut Huawei Austria
                 derzeit nicht unterstützt). Die App zeigte sonst eine Wallbox mit 0 kW; ihre Ladung
                 steckt in haus_kw.
                 hat_ladestation: 45577 oder 45578 in der Geräteliste [H26 8.10] (zeigt den Tab Wallbox),
                 hat_smartassistant: 23070 in der Geräteliste (VERTRAG-GEMEINSCHAFT.md 4.1); beide None,
                 solange die Geräteliste der Anlage unbekannt ist.
                 latitude/longitude -> breitengrad/laengengrad, auf zwei Nachkommastellen gerundet
                 (Ortsebene, rund 1 km; mehr braucht die App für den Sonnenstand nicht). null, leer
                 ("" laut [IO]), ungültig, nur eines der beiden oder 0/0 (ANNAHME: nicht gepflegt)
                 -> beide None.
LiveWerte     <- getDevRealKpi je Gerätetyp [H26 5.1.2.2]:
                 Wechselrichter, Typ 38 (Wohnhaus), 1 (String; so meldet sich laut [IO] auch ein
                 Hybrid-Wechselrichter SUN2000-10KTL-M1) oder 23093 (PV&ESS): active_power (kW,
                 Wechselstromseite, beim Hybrid-Wechselrichter samt Speicher-Entladung), mppt_power
                 (kW, von den Modulen), run_state (0 = getrennt).
                 Speicher, Typ 39 oder 23093: ch_discharge_power (W), battery_soc (%).
                 23093 (PV&ESS) ist Wechselrichter und Speicher in einem Gerät und liefert die Felder
                 beider mit denselben Namen und Einheiten; es zählt deshalb in beiden Rollen.
                 ANNAHME: Ein PV&ESS meldet seinen Speicher nicht zusätzlich als Typ 39.
                 Netz, nach Vorrang: Typ 47 "Power sensor" (active_power in W), 17 "Grid meter" (W),
                 23070 SmartAssistant/EMMA (active_power in kW; die Felder ex_* eines externen
                 Wandlers bleiben unbenutzt). Bei mehreren Geräten das erste (ANNAHME: eines je Anlage).
                 pv_kw      = mppt_power; fehlt er: AC-Leistung + Laden − Entladen
                 haus_kw    = AC-Leistung Wechselrichter − Netzleistung: Keine Schnittstelle liefert
                              einen Hausverbrauch, auch EMMA nicht. Eine Wallbox-Ladung steckt in
                              haus_kw; wallbox_kw ist immer None.
                 Vorzeichen: Die Doku nennt sie für keine dieser Leistungen. ANNAHME (wie in Huaweis
                 Modbus-Beschreibung): Netz positiv = Einspeisung, Speicher positiv = Laden. Die
                 Konstanten unten umstellen, falls die Cloud es anders liefert.
Tagesverlauf  <- Verlauf (device/history [H26 5.1.2.3]): 5-Minuten-Werte derselben Geräte mit
                 denselben Feldnamen und Einheiten (im Feld dataItems), siehe unten. Bilanz
                 vergangener Tage aus getKpiStationDay wie in monat() (damit Tag und Monat dieselben
                 Zahlen zeigen), heute aus den 5-Minuten-Werten.
Monatsverlauf <- getKpiStationDay [H26 5.1.4.2], ein Aufruf liefert alle Tage des Monats (kWh):
                 PVYield (fehlt er: inverterYield bzw. inverter_power + Laden − Entladen, ANNAHME),
                 ongrid_power (Einspeisung), buyPower (Bezug), use_power (Verbrauch), chargeCap,
                 dischargeCap (auch als speicher_laden_kwh/speicher_entladen_kwh; Wallbox-Werte gibt es
                 nicht, also None). ANNAHME: alle Anlagen in ZEITZONE (einen Sammelabruf rechnet Huawei in
                 der Zeitzone einer seiner Anlagen).
Meldung       <- getAlarmList [H26 5.1.3.1]: nur aktive Alarme, Sprache de_DE. lev 1 und 2 -> stoerung,
                 3 -> warnung, 4 (Huawei "warning", die leichteste Stufe) -> info.

Abrufgrenzen
------------
Alle Kunden teilen sich ein API-Konto, und Huawei begrenzt die Aufrufe je Konto [H26 4.2]; die
Drossel im Client setzt das um, die Datenquelle meldet ihr dafür Anlagen- und Gerätezahl. Wo die API
es zulässt, wird für alle Anlagen zusammen gefragt; gleichzeitige Anfragen teilen sich einen Abruf.
- getDevRealKpi je Gerätetyp für alle Geräte dieses Typs aller Anlagen (100 je Aufruf), höchstens
  alle ECHTZEIT_FRISCH: Huawei aktualisiert die Werte alle 5 Minuten, und die Grenze erlaubt je Typ
  und angefangene 100 Geräte einen Aufruf in 5 Minuten. Ist der Stand älter, liefert live() ihn
  sofort und holt im Hintergrund neu; gewartet wird nur ohne Stand, höchstens VORDERGRUND_WARTEN.
- getKpiStationDay für alle Anlagen (100 je Aufruf), Roundup(Anlagen/100) + 24 am Tag: laufender
  Monat höchstens alle TAGESWERTE_GUELTIG (12 Aufrufe am Tag), der Rest bleibt für Vormonate (je
  einmal am Tag; wie viele, begrenzt cache.py). Vormonate bleiben höchstens TAGESWERTE_BEHALTEN.
- getAlarmList für alle Anlagen, höchstens alle ALARME_FRISCH; erlaubt die 30-Minuten-Grenze gerade
  keinen Aufruf, gilt der letzte Stand. stations und getDevList einmal am Tag.
- Fehlt einer Anlage im Sammelabruf die Freigabe (KeineBerechtigung mit einem failCode aus
  FREIGABE_FEHLT), lädt die Datenquelle die Anlagenliste neu (höchstens alle ANLAGEN_NEU_FRUEHESTENS)
  und wiederholt den Abruf ohne die weggefallenen Anlagen. Eine Anlage, die nicht mehr in der Liste
  steht, ist unbekannt (KeyError, in der App 404); ihre Daten werden verworfen.
Lehnt Huawei wegen einer Abrufgrenze ab oder lässt die Drossel nichts mehr durch, gilt der letzte
bekannte Stand oder, wenn es keinen gibt, sofort ein Fehler (AbrufLimitErreicht, in der App 503).

Tagesverlauf und Verlaufsgrenze
-------------------------------
Nur der Verlauf liefert Verbrauch und Netzbezug im Tagesverlauf. getKpiStationHour hat je Stunde
weder Verbrauch noch Netzbezug [H26 5.1.4.1] und taugt deshalb auch für vergangene Tage nicht.
Von getDevHistoryKpi (10 Geräte, 3 Tage je Aufruf) rät Huawei ab; der Verlauf nimmt ein Gerät und
höchstens 24 Stunden je Aufruf, Bündeln geht also nicht. Ein Tag kostet je Gerät der Anlage einen
Aufruf (Wechselrichter, Netz, Speicher: meist 2 bis 3; am Tag der Umstellung auf Winterzeit mit
25 Stunden je zwei). Die Grenze erlaubt einen Aufruf je 600/N Sekunden, N = Geräte des Kontos. Die
Menge reicht: in 10 Minuten so viele Aufrufe wie Geräte, also etwa ein Tag je Anlage, und cache.py
hält heute 15 Minuten, vergangene Tage 24 Stunden. Die Wartezeit reicht nicht: Bei wenigen Geräten
liegen Minuten zwischen zwei Aufrufen. Deshalb:
- Ein Tag wird je Anlage in einer gemeinsamen Hintergrundaufgabe geholt (Geräte nacheinander, jeder
  Aufruf wartet bis zu HINTERGRUND_WARTEN auf seinen Platz) und hier zwischengespeichert.
- tag() wartet darauf höchstens VORDERGRUND_WARTEN. Ist der Tag bis dahin nicht da, kommt für heute
  der letzte Stand, sonst AbrufLimitErreicht (in der App 503; der nächste Aufruf findet den Tag
  fertig vor). Liegt für heute ein Stand vor, der älter als VERLAUF_HEUTE_FRISCH ist, kommt er sofort,
  und der neue wird im Hintergrund geholt. Vergangene Tage nie unvollständig (cache.py hielte sie
  24 Stunden).
- Vergangene Tage bleiben hier VERLAUF_BEHALTEN (Datenminimierung; danach hält sie cache.py).
"""
import asyncio
import logging
import math
import re
from collections.abc import Awaitable, Callable, Coroutine, Hashable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, TypeVar

from .. import config
from ..modelle import (VERALTET_NACH, Anlage, LiveWerte, Meldung, Monatsverlauf, Tagesbilanz, Tagesverlauf,
                       Zeitpunkt, bilanz_berechnen, bilanz_summe)
from .client import (FREIGABE_FEHLT, MAX_ANLAGEN, MAX_GERAETE, VERLAUF_HOECHSTENS, AbrufLimitErreicht,
                     HuaweiClient, HuaweiFehler, KeineBerechtigung)
from .drossel import Abrufgrenzen, Drossel

log = logging.getLogger(__name__)

T = TypeVar("T")

ZEITZONE = config.ZEITZONE   # Europe/Vienna

# devTypeId [H26 5.1.1.2, 5.1.2.2]
TYP_STRANG_WECHSELRICHTER = 1
TYP_NETZZAEHLER = 17
TYP_WECHSELRICHTER = 38
TYP_SPEICHER = 39
TYP_ZAEHLER = 47
TYP_EMMA = 23070            # SmartAssistant (EMMA)
TYP_PV_SPEICHER = 23093     # PV&ESS: Wechselrichter und Speicher in einem Gerät
LADESTATION_TYPEN = (45577, 45578)   # Gemeinschaft (B1): Ladestationen [H26 8.10], nur für hat_ladestation
WECHSELRICHTER_TYPEN = (TYP_WECHSELRICHTER, TYP_STRANG_WECHSELRICHTER, TYP_PV_SPEICHER)
SPEICHER_TYPEN = (TYP_SPEICHER, TYP_PV_SPEICHER)
NETZ_TYPEN = (TYP_ZAEHLER, TYP_NETZZAEHLER, TYP_EMMA)   # Reihenfolge = Vorrang
NETZ_IN_KW = (TYP_EMMA,)    # active_power in kW; Zähler 17 und 47 in W [H26 5.1.2.2, 5.1.2.3]
# Nicht ausgewertet: 10 Umweltmessgerät, 41 Gewerbespeicher, 62 Dongle (liefert keine Werte [IO]),
# Ladestationen 45577/45578 (nicht abfragbar [H26 8.10]).

ZAEHLER_POSITIV_IST_EINSPEISUNG = True    # ANNAHME, siehe oben (Typ 47 und 17)
EMMA_POSITIV_IST_EINSPEISUNG = True       # ANNAHME, siehe oben (Typ 23070)
SPEICHER_POSITIV_IST_LADEN = True         # ANNAHME, siehe oben (Typ 39 und 23093)

ECHTZEIT_FRISCH = timedelta(minutes=5)    # neue Werte alle 5 min [H26 5.1.2.2]; Grenze je Typ: 5 min [H26 4.2]
STAMMDATEN_GUELTIG = timedelta(hours=24)  # Anlagen- und Geräteliste
# Anlagenliste nach fehlender Freigabe neu laden, höchstens so oft (stations: 34 Aufrufe am Tag
# bis 100 Anlagen [H26 4.2], also Platz für 12 solche und die tägliche).
ANLAGEN_NEU_FRUEHESTENS = timedelta(hours=2)
TAGESWERTE_GUELTIG = timedelta(hours=2)   # laufender Monat: 12 der 25 Aufrufe am Tag [H26 4.2]
TAGESWERTE_ABGESCHLOSSEN = timedelta(hours=24)
# Rohdaten vergangener Monate danach verwerfen (der laufende Monat bleibt als letzter Stand). Ein Abruf
# liefert einen Monat für alle Anlagen, rund 30 KB je Anlage; ohne Aufräumen wüchse der Speicher mit
# jedem je gefragten Monat (Einblicke holen 24, Rückblicke und Monatsansicht beliebig alte) und hielte
# Verbrauchsdaten aller Kunden bis zum Neustart. Abgeschlossene Monate hält cache.py gepackt im Archiv.
TAGESWERTE_BEHALTEN = timedelta(hours=48)
ALARME_FRISCH = timedelta(minutes=10)     # wie cache.py (Meldungen 10 min); Grenze: 30-min-Fenster [H26 4.2]
ALARME_ZEITRAUM = timedelta(days=30)      # ANNAHME: die zulässige Spanne von getAlarmList steht nicht in [H26]
VERLAUF_HEUTE_FRISCH = timedelta(minutes=10)   # heutiger Tagesverlauf: danach im Hintergrund neu holen
VERLAUF_BEHALTEN = timedelta(hours=1)          # vergangene Tage hier; cache.py hält sie 24 h
VORDERGRUND_WARTEN = 20.0       # Sekunden, die eine Anfrage der App höchstens auf Huawei wartet
HINTERGRUND_WARTEN = 15 * 60.0  # Sekunden, die ein Verlaufsaufruf im Hintergrund auf seinen Platz wartet
STUNDEN_JE_PUNKT = 5 / 60

# Alarmstufe lev [H26 5.1.3.1]: 1 kritisch, 2 schwer, 3 leicht, 4 Warnung (die leichteste)
STUFE_AUS_LEV = {1: "stoerung", 2: "stoerung", 3: "warnung", 4: "info"}


# ---------------------------------------------------------------------------
# Umrechnung
# ---------------------------------------------------------------------------

def _zahl(wert: Any) -> float | None:
    """Zahl aus einem Huawei-Feld; None bei fehlenden oder Textwerten wie "N/A" [H26 5.1.2.2]."""
    if wert is None or isinstance(wert, bool):
        return None
    try:
        zahl = float(wert)
    except (TypeError, ValueError):
        return None
    return zahl if math.isfinite(zahl) else None


def _koordinaten(station: dict) -> tuple[float | None, float | None]:
    """(breitengrad, laengengrad) aus der Anlagenliste, gerundet auf Ortsebene; sonst (None, None)."""
    breite, laenge = _zahl(station.get("latitude")), _zahl(station.get("longitude"))
    if breite is None or laenge is None or not (-90 <= breite <= 90 and -180 <= laenge <= 180):
        return None, None
    breite, laenge = round(breite, 2), round(laenge, 2)
    if breite == 0 and laenge == 0:
        return None, None
    return breite, laenge


def _summe(werte: Iterable[Any]) -> float | None:
    zahlen = [z for z in map(_zahl, werte) if z is not None]
    return sum(zahlen) if zahlen else None


def _aus_ms(ms: Any) -> datetime | None:
    """Huawei-Zeitstempel (ms seit 1970, UTC) als Wiener Zeit."""
    zahl = _zahl(ms)
    return None if zahl is None else datetime.fromtimestamp(zahl / 1000, ZEITZONE)


def _datum(text: Any) -> date | None:
    """gridConnectionDate mit Zeitzone, z. B. "2023-03-31T09:56:55+01:00" [H26 5.1.1.1]."""
    if not text:
        return None
    try:
        zeit = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return zeit.astimezone(ZEITZONE).date() if zeit.tzinfo else zeit.date()


@dataclass(frozen=True)
class _Fluss:
    pv: float
    haus: float
    bezug: float
    einspeisung: float
    laden: float
    entladen: float
    soc: float | None


def _netz_kw(typ: int | None, karte: dict | None) -> float | None:
    """Netzleistung in kW, positiv = Einspeisung (Einheit und Vorzeichen je Gerätetyp, siehe oben)."""
    wert = _zahl(karte.get("active_power")) if karte else None
    if wert is None:
        return None
    if typ in NETZ_IN_KW:
        return wert if EMMA_POSITIV_IST_EINSPEISUNG else -wert
    return wert / 1000 if ZAEHLER_POSITIV_IST_EINSPEISUNG else -wert / 1000


def _fluss(wechselrichter: list[dict], speicher: list[dict], netz: float | None) -> _Fluss:
    """Leistungsfluss (kW) eines Zeitpunkts aus den Datenkarten der Wechselrichter und Speicher und
    der Netzleistung (kW, positiv = Einspeisung), Formeln siehe Moduldoku."""
    ac = _summe(m.get("active_power") for m in wechselrichter) or 0.0              # kW
    mppt = _summe(m.get("mppt_power") for m in wechselrichter)                      # kW
    speicher_kw = (_summe(m.get("ch_discharge_power") for m in speicher) or 0.0) / 1000   # W
    if not SPEICHER_POSITIV_IST_LADEN:
        speicher_kw = -speicher_kw
    laden, entladen = max(speicher_kw, 0.0), max(-speicher_kw, 0.0)
    socs = [z for z in (_zahl(m.get("battery_soc")) for m in speicher) if z is not None]
    soc = round(sum(socs) / len(socs), 1) if socs else None

    pv = mppt if mppt is not None else ac + laden - entladen
    if netz is None:
        # Ohne Netzmessung kennt Huawei weder Netz noch Hausverbrauch; das Modell erlaubt hier kein None.
        einspeisung = bezug = haus = 0.0
    else:
        einspeisung, bezug = max(netz, 0.0), max(-netz, 0.0)
        haus = ac - netz
    return _Fluss(
        pv=round(max(pv, 0.0), 3),
        haus=round(max(haus, 0.0), 3),
        bezug=round(bezug, 3),
        einspeisung=round(einspeisung, 3),
        laden=round(laden, 3),
        entladen=round(entladen, 3),
        soc=soc,
    )


def _abstand(von: datetime, bis: datetime) -> timedelta:
    """bis − von in echter Zeit. Bei gleicher tzinfo rechnet Python sonst mit der Wanduhrzeit,
    in der Nacht der Umstellung auf Winterzeit also um 1 h falsch."""
    return bis.astimezone(timezone.utc) - von.astimezone(timezone.utc)


def _bilanz_aus_kpi(datum: date, werte: dict) -> Tagesbilanz | None:
    """Tagesbilanz aus einer dataItemMap von getKpiStationDay [H26 5.1.4.2] (Feldnamen siehe Moduldoku)."""
    einspeisung = _zahl(werte.get("ongrid_power")) or 0.0
    laden, entladen = _zahl(werte.get("chargeCap")), _zahl(werte.get("dischargeCap"))
    speicher_netto = (laden - entladen) if laden is not None and entladen is not None else 0.0
    pv = _zahl(werte.get("PVYield"))
    if pv is None:
        # ANNAHME: inverterYield bzw. (älter, laut Huawei mehrdeutig) inverter_power ist der
        # Wechselstrom-Ertrag; beim Hybrid-Wechselrichter enthält er die Speicher-Entladung und nicht
        # die Ladung, daher korrigieren.
        ertrag = _zahl(werte.get("inverterYield"))
        if ertrag is None:
            ertrag = _zahl(werte.get("inverter_power"))
        pv = None if ertrag is None else max(ertrag + speicher_netto, 0.0)   # Vertrag: nie negativ
    if pv is None:
        return None
    verbrauch = _zahl(werte.get("use_power"))
    bezug = _zahl(werte.get("buyPower"))
    # Energiebilanz: verbrauch = pv − einspeisung − laden + entladen + bezug
    if verbrauch is None and bezug is not None:
        verbrauch = max(pv - einspeisung - speicher_netto + bezug, 0.0)
    if bezug is None and verbrauch is not None:
        bezug = max(verbrauch - pv + einspeisung + speicher_netto, 0.0)
    if verbrauch is None or bezug is None:
        return None
    # Gemeinschaft (B1): Speicherwerte für Direktnutzung und Stufen (VERTRAG-GEMEINSCHAFT.md 4.1)
    return bilanz_berechnen(datum, pv, verbrauch, bezug, einspeisung,
                            speicher_laden=laden, speicher_entladen=entladen)


def _bilanz_aus_punkten(datum: date, punkte: list[Zeitpunkt]) -> Tagesbilanz:
    """Näherung aus 5-Minuten-Werten; haus_kw enthält eine eventuelle Wallbox-Ladung."""
    return bilanz_berechnen(
        datum,
        sum(p.pv_kw for p in punkte) * STUNDEN_JE_PUNKT,
        sum(p.haus_kw for p in punkte) * STUNDEN_JE_PUNKT,
        sum(p.netz_bezug_kw for p in punkte) * STUNDEN_JE_PUNKT,
        sum(p.netz_einspeisung_kw for p in punkte) * STUNDEN_JE_PUNKT,
    )


def _gruppen(geraete: list[dict]) -> dict[int, list[dict]]:
    """Geräte je devTypeId, nach id sortiert (die Reihenfolge bestimmt z. B., welcher Zähler zählt)."""
    gruppen: dict[int, list[dict]] = {}
    for geraet in geraete:
        typ = _zahl(geraet.get("devTypeId"))
        if typ is not None and geraet.get("id") not in (None, ""):
            gruppen.setdefault(int(typ), []).append(geraet)
    return {typ: sorted(liste, key=lambda g: str(g["id"])) for typ, liste in gruppen.items()}


def _nach_typ(geraete: list[dict]) -> dict[int, list[str]]:
    """Geräte-IDs je devTypeId."""
    return {typ: [str(g["id"]) for g in liste] for typ, liste in _gruppen(geraete).items()}


@dataclass(frozen=True)
class _Rollen:
    """Welche der vorhandenen Gerätetypen einer Anlage welche Werte liefern."""
    wechselrichter: tuple[int, ...]
    speicher: tuple[int, ...]
    netz: int | None

    @property
    def typen(self) -> list[int]:
        """Alle abzufragenden Typen, jeder einmal (23093 ist Wechselrichter und Speicher)."""
        netz = (self.netz,) if self.netz is not None else ()
        return list(dict.fromkeys(self.wechselrichter + self.speicher + netz))


def _rollen(typen: Iterable[int]) -> _Rollen:
    vorhanden = set(typen)
    return _Rollen(
        wechselrichter=tuple(t for t in WECHSELRICHTER_TYPEN if t in vorhanden),
        speicher=tuple(t for t in SPEICHER_TYPEN if t in vorhanden),
        netz=next((t for t in NETZ_TYPEN if t in vorhanden), None),
    )


def _teile(werte: list[str], groesse: int) -> list[list[str]]:
    """Liste in Stücke zu höchstens `groesse` (Huawei: höchstens 100 Anlagen bzw. Geräte je Aufruf)."""
    return [werte[i:i + groesse] for i in range(0, len(werte), groesse)]


def _zuordnen(eintraege: list[dict], codes: list[str]) -> dict[str, list[dict]]:
    """Einträge einer Abfrage für mehrere Anlagen nach stationCode aufteilen. Ohne stationCode
    nur zuordnen, wenn nach einer einzigen Anlage gefragt wurde."""
    gruppen: dict[str, list[dict]] = {code: [] for code in codes}
    for eintrag in eintraege:
        code = str(eintrag.get("stationCode") or (codes[0] if len(codes) == 1 else ""))
        if code in gruppen:
            gruppen[code].append(eintrag)
    return gruppen


def _zeitfenster(beginn: datetime, ende: datetime) -> list[tuple[datetime, datetime]]:
    """[beginn, ende) in Stücke zu höchstens 24 Stunden (Grenze des Verlaufs [H26 5.1.2.3]). In UTC
    gerechnet: In Wiener Zeit wären "+ 24 Stunden" am Tag der Umstellung 23 bzw. 25 echte Stunden."""
    beginn, ende = beginn.astimezone(timezone.utc), ende.astimezone(timezone.utc)
    fenster = []
    while beginn < ende:
        bis = min(beginn + VERLAUF_HOECHSTENS, ende)
        fenster.append((beginn, bis))
        beginn = bis
    return fenster


def _punkte(datum: date, verlauf: list[tuple[int, str, list[dict]]]) -> list[Zeitpunkt]:
    """5-Minuten-Punkte eines Tages aus den Verlaufsdaten (devTypeId, devDn, Einträge) der Geräte.
    Nur Zeitpunkte dieses Tages (ob Huawei den Endzeitpunkt mitliefert, ist offen); doppelte Werte
    eines Geräts (Grenze zweier Abfragen) zählen einmal."""
    von_ms = datetime.combine(datum, time(0), tzinfo=ZEITZONE).timestamp() * 1000
    bis_ms = datetime.combine(datum + timedelta(days=1), time(0), tzinfo=ZEITZONE).timestamp() * 1000
    raster: dict[int, dict[str, tuple[int, dict]]] = {}
    for typ, dn, eintraege in verlauf:
        for eintrag in eintraege:
            ms = _zahl(eintrag.get("collectTime"))
            if ms is not None and von_ms <= ms < bis_ms:
                schritt = int(ms) // 300_000 * 300_000
                raster.setdefault(schritt, {})[dn] = (typ, eintrag.get("dataItems") or {})
    punkte = []
    for ms in sorted(raster):
        geraete = list(raster[ms].values())
        netz = next(((typ, karte) for typ, karte in geraete if typ in NETZ_TYPEN), None)
        fluss = _fluss([karte for typ, karte in geraete if typ in WECHSELRICHTER_TYPEN],
                       [karte for typ, karte in geraete if typ in SPEICHER_TYPEN],
                       _netz_kw(*netz) if netz else None)
        punkte.append(Zeitpunkt(zeit=_aus_ms(ms), pv_kw=fluss.pv, haus_kw=fluss.haus,
                                netz_bezug_kw=fluss.bezug, netz_einspeisung_kw=fluss.einspeisung,
                                speicher_soc=fluss.soc))
    return punkte


@dataclass(frozen=True)
class _Stand:
    zeit: datetime
    wert: Any


@dataclass(frozen=True)
class _Echtzeitstand:
    """Echtzeitwerte eines Gerätetyps für alle Anlagen."""
    zeit: datetime
    ids: frozenset[str]        # angefragte Geräte, auch solche, für die Huawei nichts lieferte
    wert: dict[str, dict]      # devId -> dataItemMap

    def auswahl(self, ids: Iterable[str]) -> list[dict]:
        return [self.wert[i] for i in ids if i in self.wert]


@dataclass(frozen=True)
class _Tagesstand:
    """Verlaufsdaten eines Tages einer Anlage: je Gerät (devTypeId, devDn, Einträge)."""
    zeit: datetime
    vollstaendig: bool         # nach Ende des Tages geholt
    wert: list[tuple[int, str, list[dict]]]


# ---------------------------------------------------------------------------
# Datenquelle
# ---------------------------------------------------------------------------

class HuaweiDatenquelle:
    """Datenquelle für FusionSolar-Anlagen über die Northbound API (API-Konto).

    basis_url, benutzer, passwort: API-Konto (aus der Konfiguration, nie im Code).
    drossel:            Abrufbegrenzung (Standard: Grenzen aus [H26 4.2], mit
                        config.HUAWEI_ALTE_ABRUFREGEL auch die alte Regel).
    client, jetzt:      austauschbar für Tests (jetzt: Standard config.jetzt()).
    vordergrund_warten: Sekunden, die eine Anfrage höchstens auf einen Abruf wartet.
    """

    def __init__(
        self,
        basis_url: str,
        benutzer: str,
        passwort: str,
        *,
        drossel: Drossel | None = None,
        client: HuaweiClient | None = None,
        jetzt: Callable[[], datetime] | None = None,
        vordergrund_warten: float = VORDERGRUND_WARTEN,
    ) -> None:
        if client is None:
            drossel = drossel or Drossel(Abrufgrenzen(alte_regel=config.HUAWEI_ALTE_ABRUFREGEL))
            client = HuaweiClient(basis_url, benutzer, passwort, drossel=drossel)
        self._client = client
        self._jetzt_quelle = jetzt or (lambda: config.jetzt())
        self._vordergrund_warten = vordergrund_warten
        self._stationen: _Stand | None = None
        self._geraete: dict[str, _Stand] = {}                       # Anlage -> Geräteliste
        self._echtzeit: dict[int, _Echtzeitstand] = {}               # devTypeId -> Werte aller Anlagen
        self._echtzeit_laufend: dict[Hashable, asyncio.Task] = {}
        self._tageswerte: dict[tuple[str, int, int], _Stand] = {}  # (Anlage, Jahr, Monat) -> {Datum: dataItemMap}
        self._verlaeufe: dict[tuple[str, date], _Tagesstand] = {}   # (Anlage, Tag) -> Verlaufsdaten
        self._verlauf_laufend: dict[Hashable, asyncio.Task] = {}
        self._alarme: dict[str, _Stand] = {}                        # Anlage -> aktive Alarme
        self._einzeln_sperren: dict[Hashable, asyncio.Lock] = {}

    async def schliessen(self) -> None:
        """Hintergrundabfragen beenden, abmelden, Verbindungen schließen."""
        aufgaben = [a for a in (*self._echtzeit_laufend.values(), *self._verlauf_laufend.values()) if not a.done()]
        for aufgabe in aufgaben:
            aufgabe.cancel()
        await asyncio.gather(*aufgaben, return_exceptions=True)
        await self._client.schliessen()

    # --- Protokoll Datenquelle -------------------------------------------------

    async def anlagen(self) -> list[Anlage]:
        stationen = await self._stationen_laden()
        await self._geraete_aktualisieren([str(s["plantCode"]) for s in stationen])
        anlagen = []
        for station in stationen:
            code = str(station["plantCode"])
            breite, laenge = _koordinaten(station)
            # Gemeinschaft (B1): Geräte laut Geräteliste, None solange sie unbekannt ist
            geraete = self._geraete.get(code)
            typen = set(_gruppen(geraete.wert)) if geraete is not None else None
            anlagen.append(Anlage(
                id=code,
                name=str(station.get("plantName") or code),
                ort=str(station.get("plantAddress") or ""),
                leistung_kwp=round(_zahl(station.get("capacity")) or 0.0, 3),   # kWp [H26 5.1.1.1]
                speicher_kwh=await self._speicher_kwh(code),
                hat_wallbox=False,
                inbetriebnahme=_datum(station.get("gridConnectionDate")) or self._jetzt().date(),
                breitengrad=breite,
                laengengrad=laenge,
                hat_smartassistant=None if typen is None else TYP_EMMA in typen,
                hat_ladestation=None if typen is None else any(t in typen for t in LADESTATION_TYPEN),
            ))
        return anlagen

    async def live(self, anlage_id: str) -> LiveWerte:
        code = await self._anlage_pruefen(anlage_id)
        typen = _nach_typ((await self._geraeteliste(code)).wert)
        rollen = _rollen(typen)
        if not rollen.wechselrichter:
            raise HuaweiFehler(f"Anlage {code}: kein Wechselrichter in der Geräteliste")
        # Netz: bei mehreren Geräten das erste (ANNAHME)
        abfragen = [(typ, typen[typ][:1] if typ == rollen.netz else typen[typ]) for typ in rollen.typen]
        # Alle Typen zugleich anstoßen, die Drossel zählt je Typ.
        staende = await asyncio.gather(*(self._echtzeitwerte(typ, ids) for typ, ids in abfragen))
        werte = {typ: stand.auswahl(ids) for (typ, ids), stand in zip(abfragen, staende)}

        wechselrichter = [m for typ in rollen.wechselrichter for m in werte.get(typ, [])]
        speicher = [m for typ in rollen.speicher for m in werte.get(typ, [])]
        netz = _netz_kw(rollen.netz, (werte.get(rollen.netz) or [None])[0]) if rollen.netz is not None else None
        fluss = _fluss(wechselrichter, speicher, netz)
        zeitpunkt = min(s.zeit for s in staende)
        getrennt = any(_zahl(m.get("run_state")) == 0 for m in wechselrichter)   # 0 = getrennt [H26 5.1.2.2]
        return LiveWerte(
            zeitpunkt=zeitpunkt,
            pv_kw=fluss.pv,
            haus_kw=fluss.haus,
            netz_bezug_kw=fluss.bezug,
            netz_einspeisung_kw=fluss.einspeisung,
            speicher_laden_kw=fluss.laden,
            speicher_entladen_kw=fluss.entladen,
            speicher_soc=fluss.soc,
            wallbox_kw=None,   # API liefert keine Wallbox-Daten [H26 8.10]
            veraltet=getrennt or _abstand(zeitpunkt, self._jetzt()) > VERALTET_NACH,
        )

    async def tag(self, anlage_id: str, datum: date) -> Tagesverlauf:
        code = await self._anlage_pruefen(anlage_id)
        jetzt = self._jetzt()
        if datum > jetzt.date():
            raise ValueError(f"Datum {datum} liegt in der Zukunft")
        vergangen = datum < jetzt.date()
        if vergangen:
            verlauf, tageswerte = await asyncio.gather(self._verlauf(code, datum),
                                                       self._tageswerte_fuer_bilanz(code, datum))
        else:
            verlauf, tageswerte = await self._verlauf(code, datum), {}
        punkte = _punkte(datum, verlauf)
        bilanz = _bilanz_aus_kpi(datum, tageswerte.get(datum, {})) if vergangen else None
        return Tagesverlauf(datum=datum, punkte=punkte, bilanz=bilanz or _bilanz_aus_punkten(datum, punkte))

    async def monat(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf:
        code = await self._anlage_pruefen(anlage_id)
        erster = date(jahr, monat, 1)   # ValueError bei ungültigem Monat
        heute = self._jetzt().date()
        if erster > heute:
            raise ValueError(f"Monat {jahr}-{monat:02d} liegt in der Zukunft")
        tageswerte = await self._tageswerte_laden(code, jahr, monat)
        tage = []
        for tag in sorted(tageswerte):
            if tag.year == jahr and tag.month == monat and tag <= heute:
                bilanz = _bilanz_aus_kpi(tag, tageswerte[tag])
                if bilanz is not None:
                    tage.append(bilanz)
        return Monatsverlauf(jahr=jahr, monat=monat, tage=tage, summe=bilanz_summe(erster, tage))

    async def meldungen(self, anlage_id: str) -> list[Meldung]:
        code = await self._anlage_pruefen(anlage_id)
        meldungen = [self._meldung(a) for a in await self._alarme_laden(code)]
        return sorted(meldungen, key=lambda m: m.zeit, reverse=True)

    # --- intern: Hilfen -----------------------------------------------------------

    def _jetzt(self) -> datetime:
        return self._jetzt_quelle().astimezone(ZEITZONE)

    def _frisch(self, stand: _Stand | _Tagesstand | None, hoechstalter: timedelta) -> bool:
        return stand is not None and _abstand(stand.zeit, self._jetzt()) < hoechstalter

    def _einzeln(self, art: Hashable) -> asyncio.Lock:
        """Je Datenart nur ein Abruf zugleich; wer gewartet hat, findet danach den frischen Stand."""
        return self._einzeln_sperren.setdefault(art, asyncio.Lock())

    def _belegt(self, schnittstelle: str) -> bool:
        """Lässt die Drossel `schnittstelle` gerade nicht zu (Grenze, Warteschlange oder Sperre)?"""
        return self._client.drossel.wartezeit(schnittstelle) > 0

    def _im_hintergrund(self, ablage: dict[Hashable, asyncio.Task], schluessel: Hashable,
                        abruf: Coroutine[Any, Any, T], was: str) -> "asyncio.Task[T]":
        """Abruf als gemeinsame Hintergrundaufgabe starten; Fehler werden protokolliert."""
        aufgabe = asyncio.create_task(abruf)
        ablage[schluessel] = aufgabe

        def fertig(erledigt: asyncio.Task) -> None:
            if ablage.get(schluessel) is erledigt:
                del ablage[schluessel]
            if not erledigt.cancelled() and erledigt.exception() is not None:   # sonst "never retrieved"
                log.warning("Huawei: %s nicht aktualisiert: %s", was, erledigt.exception())

        aufgabe.add_done_callback(fertig)
        return aufgabe

    async def _hoechstens(self, aufgabe: "asyncio.Future[T]", was: str) -> T:
        """Auf eine Hintergrundaufgabe höchstens `vordergrund_warten` Sekunden warten; sie läuft danach
        weiter und legt ihr Ergebnis ab. Zu lange: AbrufLimitErreicht (später erneut versuchen)."""
        try:
            return await asyncio.wait_for(asyncio.shield(aufgabe), self._vordergrund_warten)
        except TimeoutError:
            raise AbrufLimitErreicht(f"Huawei: {was} noch nicht geholt (Abrufgrenze), später erneut versuchen") \
                from None

    # --- intern: Anlagen und Geräte ---------------------------------------------

    def _codes(self) -> list[str]:
        """Anlagen der zuletzt geladenen Anlagenliste."""
        return [str(s["plantCode"]) for s in (self._stationen.wert if self._stationen else [])]

    async def _stationen_laden(self, *, neu: bool = False) -> list[dict]:
        """Anlagenliste (alle Seiten) höchstens einmal je STAMMDATEN_GUELTIG; mit `neu` (nach fehlender
        Freigabe) schon nach ANLAGEN_NEU_FRUEHESTENS."""
        async with self._einzeln("stationen"):
            alt = self._stationen
            if self._frisch(alt, ANLAGEN_NEU_FRUEHESTENS if neu else STAMMDATEN_GUELTIG):
                return alt.wert
            try:
                stationen = [s for s in await self._client.alle_stations() if s.get("plantCode")]
            except AbrufLimitErreicht:
                if alt is None:
                    raise
                log.warning("Huawei-Abrufgrenze: Anlagenliste vom letzten Stand")
                return alt.wert
            self._stationen = _Stand(self._jetzt(), stationen)
            self._verschwundene_verwerfen()
            self._bestand_melden()
            return stationen

    async def _anlagencodes(self) -> list[str]:
        return [str(s["plantCode"]) for s in await self._stationen_laden()]

    async def _anlage_pruefen(self, anlage_id: str) -> str:
        """Unbekannte Anlage (auch: nicht mehr freigegeben) -> KeyError (Vertrag)."""
        if anlage_id not in await self._anlagencodes():
            raise KeyError(anlage_id)
        return anlage_id

    async def _anlagenliste_erneuern(self) -> bool:
        """Nach einer fehlenden Freigabe: Anlagenliste neu laden (höchstens alle
        ANLAGEN_NEU_FRUEHESTENS). True, wenn dabei Anlagen weggefallen sind."""
        vorher = set(self._codes())
        try:
            await self._stationen_laden(neu=True)
        except HuaweiFehler as fehler:
            log.warning("Anlagenliste nicht neu geladen: %s", fehler)
            return False
        return bool(vorher - set(self._codes()))

    async def _mit_freigabe(self, abruf: Callable[[], Awaitable[T]]) -> T:
        """Sammelabruf für mehrere Anlagen. Fehlt einer die Freigabe [H26 8.3], schlägt der ganze
        Abruf fehl; dann Anlagenliste neu laden und, wenn Anlagen weggefallen sind, einmal ohne sie
        wiederholen (`abruf` bestimmt Anlagen und Geräte bei jedem Aufruf neu)."""
        try:
            return await abruf()
        except KeineBerechtigung as fehler:
            if fehler.fail_code not in FREIGABE_FEHLT or not await self._anlagenliste_erneuern():
                raise
            log.warning("Huawei: Freigabe fehlt (failCode %s), Abruf ohne die weggefallenen Anlagen wiederholt",
                        fehler.fail_code)
            return await abruf()

    def _verschwundene_verwerfen(self) -> None:
        """Daten von Anlagen, die nicht mehr in der Anlagenliste stehen (z. B. Freigabe entzogen
        [H26 8.9]), verwerfen: Sammelabrufe fragen sie nicht mehr ab, und nichts bleibt liegen."""
        codes = set(self._codes())
        weg = [c for c in self._geraete if c not in codes]
        if weg:
            log.info("Huawei: %d Anlage(n) nicht mehr in der Anlagenliste, ihre Daten verworfen", len(weg))
        for code in weg:
            del self._geraete[code]
        for code in [c for c in self._alarme if c not in codes]:
            del self._alarme[code]
        for schluessel in [s for s in self._tageswerte if s[0] not in codes]:
            del self._tageswerte[schluessel]
        for schluessel in [s for s in self._verlaeufe if s[0] not in codes]:
            del self._verlaeufe[schluessel]

    def _bestand_melden(self) -> None:
        """Anlagen und Geräte je Typ an die Drossel melden: Die Abrufgrenzen wachsen damit [H26 4.2]."""
        codes = self._codes()
        geraete: dict[int, int] = {}
        for code in codes:
            for typ, liste in _gruppen(self._geraete[code].wert if code in self._geraete else []).items():
                geraete[typ] = geraete.get(typ, 0) + len(liste)
        self._client.drossel.bestand(len(codes), geraete)

    async def _geraete_aktualisieren(self, codes: list[str]) -> None:
        """Veraltete Gerätelisten neu laden, für alle Anlagen zusammen (100 je Aufruf).
        Lehnt Huawei ab, gilt der letzte Stand; fehlt er für eine der `codes`, Fehler."""
        async with self._einzeln("geraete"):
            if all(self._frisch(self._geraete.get(c), STAMMDATEN_GUELTIG) for c in codes):
                return

            async def abruf() -> None:
                alt = [c for c in await self._anlagencodes()
                       if not self._frisch(self._geraete.get(c), STAMMDATEN_GUELTIG)]
                for teil in _teile(alt, MAX_ANLAGEN):
                    gruppen = _zuordnen(await self._client.dev_list(teil), teil)
                    jetzt = self._jetzt()
                    for code, geraete in gruppen.items():
                        self._geraete[code] = _Stand(jetzt, geraete)

            try:
                await self._mit_freigabe(abruf)
            except AbrufLimitErreicht:
                if any(c not in self._geraete for c in codes if c in self._codes()):
                    raise
                log.warning("Huawei-Abrufgrenze: Geräteliste vom letzten Stand")
            finally:
                self._bestand_melden()

    async def _geraeteliste(self, code: str) -> _Stand:
        await self._geraete_aktualisieren([code])
        return self._geraete[code]   # KeyError, wenn die Anlage inzwischen weggefallen ist

    # --- intern: Echtzeitwerte -----------------------------------------------------

    async def _echtzeitwerte(self, typ: int, ids: list[str]) -> _Echtzeitstand:
        """Echtzeitwerte eines Gerätetyps; `ids` sind die Geräte, die der Aufrufer braucht. Geholt
        wird für alle bekannten Geräte dieses Typs aller Anlagen. Ist der Stand älter als
        ECHTZEIT_FRISCH, kommt er sofort zurück und wird im Hintergrund erneuert; gewartet wird nur,
        wenn die Geräte noch in keinem Stand vorkommen (höchstens vordergrund_warten).
        Gleichzeitige Anfragen teilen sich einen Abruf."""
        gesucht = set(ids)
        for _ in range(2):   # zweite Runde nur, falls ein laufender Abruf diese Geräte noch nicht kannte
            stand = self._echtzeit.get(typ)
            enthalten = stand is not None and gesucht <= stand.ids
            if enthalten and self._frisch(stand, ECHTZEIT_FRISCH):
                return stand
            aufgabe = self._echtzeit_laufend.get(typ)
            if aufgabe is None or aufgabe.done():
                aufgabe = self._im_hintergrund(self._echtzeit_laufend, typ, self._echtzeit_holen(typ),
                                               f"Echtzeitwerte (Typ {typ})")
            if enthalten:
                return stand
            stand = await self._hoechstens(aufgabe, "Echtzeitwerte")
            if gesucht <= stand.ids:
                return stand
        return stand

    async def _echtzeit_holen(self, typ: int) -> _Echtzeitstand:
        async def abruf() -> tuple[list[str], dict[str, dict]]:
            await self._anlagencodes()
            codes = set(self._codes())
            ids = sorted({str(g["id"]) for code, stand in self._geraete.items() if code in codes
                          for g in stand.wert
                          if _zahl(g.get("devTypeId")) == typ and g.get("id") not in (None, "")})
            werte: dict[str, dict] = {}
            for teil in _teile(ids, MAX_GERAETE):
                # Im Hintergrund: höchstens bis zum nächsten 5-Minuten-Platz warten
                for eintrag in await self._client.dev_real_kpi(teil, typ,
                                                               hoechstens_warten=ECHTZEIT_FRISCH.total_seconds()):
                    werte[str(eintrag.get("devId"))] = eintrag.get("dataItemMap") or {}
            return ids, werte

        ids, werte = await self._mit_freigabe(abruf)
        stand = _Echtzeitstand(self._jetzt(), frozenset(ids), werte)
        self._echtzeit[typ] = stand
        return stand

    async def _speicher_kwh(self, code: str) -> float | None:
        stand = self._geraete.get(code)
        gruppen = _gruppen(stand.wert if stand else [])
        typen = [t for t in SPEICHER_TYPEN if t in gruppen]
        if not typen:
            return None
        try:
            kapazitaet = 0.0
            for typ in typen:
                ids = [str(g["id"]) for g in gruppen[typ]]
                echtzeit = await self._echtzeitwerte(typ, ids)
                kapazitaet += _summe(m.get("rated_capacity") for m in echtzeit.auswahl(ids)) or 0.0   # kWh
        except HuaweiFehler as fehler:
            log.warning("Speichergröße für %s nicht abrufbar: %s", code, fehler)
            kapazitaet = 0.0
        if kapazitaet > 0:
            return round(kapazitaet, 2)
        summe = 0.0
        for geraet in (g for typ in typen for g in gruppen[typ]):   # ANNAHME: z. B. model "LUNA2000-10-S0"
            for feld in ("model", "devName"):
                treffer = re.search(r"LUNA2000-(\d+(?:\.\d+)?)", str(geraet.get(feld) or ""))
                if treffer:
                    summe += float(treffer.group(1))
                    break
        return summe or None

    # --- intern: Tagesverlauf -------------------------------------------------------

    async def _verlauf(self, code: str, datum: date) -> list[tuple[int, str, list[dict]]]:
        """Verlaufsdaten eines Tages, Ablauf siehe Moduldoku (Tagesverlauf und Verlaufsgrenze)."""
        heute = datum == self._jetzt().date()
        schluessel = (code, datum)
        stand = self._verlaeufe.get(schluessel)
        if stand is not None and (stand.vollstaendig or (heute and self._frisch(stand, VERLAUF_HEUTE_FRISCH))):
            return stand.wert
        aufgabe = self._verlauf_laufend.get(schluessel)
        if aufgabe is None or aufgabe.done():
            aufgabe = self._im_hintergrund(self._verlauf_laufend, schluessel, self._verlauf_holen(code, datum),
                                           f"Tagesverlauf {datum}")
        if heute and stand is not None:
            return stand.wert   # letzter Stand sofort, der neue kommt im Hintergrund
        return (await self._hoechstens(aufgabe, f"Tagesverlauf {datum}")).wert

    async def _verlauf_holen(self, code: str, datum: date) -> _Tagesstand:
        """Verlauf aller Geräte der Anlage für einen Tag, Gerät für Gerät (je höchstens 24 Stunden)."""
        gruppen = _gruppen((await self._geraeteliste(code)).wert)
        rollen = _rollen(gruppen)
        if not rollen.wechselrichter:
            raise HuaweiFehler(f"Anlage {code}: kein Wechselrichter in der Geräteliste")
        geraete = [g for typ in rollen.wechselrichter for g in gruppen[typ]]
        if rollen.netz is not None:
            geraete.append(gruppen[rollen.netz][0])   # wie live(): das erste Gerät
        geraete += [g for typ in rollen.speicher if typ not in rollen.wechselrichter for g in gruppen[typ]]
        if any(not str(g.get("devDn") or "").strip() for g in geraete):
            raise HuaweiFehler(f"Anlage {code}: Gerät ohne devDn in der Geräteliste")

        beginn = datetime.combine(datum, time(0), tzinfo=ZEITZONE)
        tagesende = datetime.combine(datum + timedelta(days=1), time(0), tzinfo=ZEITZONE)
        jetzt = self._jetzt()
        verlauf = []
        try:
            for geraet in geraete:
                typ, dn, eintraege = int(geraet["devTypeId"]), str(geraet["devDn"]).strip(), []
                for von, bis in _zeitfenster(beginn, min(tagesende, jetzt)):
                    eintraege += await self._client.dev_history(dn, typ, von, bis,
                                                                hoechstens_warten=HINTERGRUND_WARTEN)
                verlauf.append((typ, dn, eintraege))
        except KeineBerechtigung as fehler:
            if fehler.fail_code in FREIGABE_FEHLT:
                await self._anlagenliste_erneuern()   # weggefallen: der nächste Aufruf ergibt KeyError
            raise
        stand = _Tagesstand(self._jetzt(), _abstand(tagesende, jetzt) >= timedelta(0), verlauf)
        self._verlaeufe[(code, datum)] = stand
        self._alte_verlaeufe_verwerfen()
        return stand

    def _alte_verlaeufe_verwerfen(self) -> None:
        """Vergangene Tage nach VERLAUF_BEHALTEN verwerfen (der heutige bleibt als letzter Stand)."""
        heute = self._jetzt().date()
        for schluessel in [s for s, stand in self._verlaeufe.items()
                           if s[1] < heute and not self._frisch(stand, VERLAUF_BEHALTEN)]:
            del self._verlaeufe[schluessel]

    # --- intern: Tageswerte und Alarme -------------------------------------------------

    async def _tageswerte_laden(self, code: str, jahr: int, monat: int) -> dict[date, dict]:
        """Tageswerte eines Monats (getKpiStationDay) für alle Anlagen zusammen (100 je Aufruf);
        laufender Monat höchstens alle TAGESWERTE_GUELTIG, Vormonate einmal am Tag."""
        heute = self._jetzt().date()
        laufend = (jahr, monat) == (heute.year, heute.month)
        hoechstalter = TAGESWERTE_GUELTIG if laufend else TAGESWERTE_ABGESCHLOSSEN
        schluessel = (code, jahr, monat)
        async with self._einzeln(("tageswerte", jahr, monat)):
            stand = self._tageswerte.get(schluessel)
            if self._frisch(stand, hoechstalter):
                return stand.wert
            if stand is not None and self._belegt("getKpiStationDay"):
                return stand.wert   # Tagesgrenze erreicht: letzter Stand, ohne Huawei zu fragen

            async def abruf() -> None:
                alle = await self._anlagencodes()
                if code not in alle:
                    raise KeyError(code)
                codes = [code] + [c for c in alle
                                  if c != code and not self._frisch(self._tageswerte.get((c, jahr, monat)), hoechstalter)]
                for teil in _teile(codes, MAX_ANLAGEN):
                    eintraege = await self._client.kpi_station_day(teil, datetime(jahr, monat, 15, 12, tzinfo=ZEITZONE))
                    jetzt = self._jetzt()
                    for c, liste in _zuordnen(eintraege, teil).items():
                        werte: dict[date, dict] = {}
                        for eintrag in liste:
                            zeit = _aus_ms(eintrag.get("collectTime"))   # Tagesbeginn, Zeitzone der Anlage
                            if zeit is not None:
                                werte[zeit.date()] = eintrag.get("dataItemMap") or {}
                        self._tageswerte[(c, jahr, monat)] = _Stand(jetzt, werte)

            try:
                await self._mit_freigabe(abruf)
            except AbrufLimitErreicht:
                if schluessel not in self._tageswerte:
                    raise
                log.warning("Huawei-Abrufgrenze: Tageswerte %d-%02d vom letzten Stand", jahr, monat)
            else:
                self._alte_tageswerte_verwerfen()
            return self._tageswerte[schluessel].wert

    def _alte_tageswerte_verwerfen(self) -> None:
        """Tageswerte vergangener Monate nach TAGESWERTE_BEHALTEN verwerfen (nach jedem Abruf, also
        selten; danach holt sie ein neuer Abruf, wenn jemand sie braucht)."""
        jetzt = self._jetzt()
        laufend = (jetzt.year, jetzt.month)
        for schluessel in [s for s, stand in self._tageswerte.items()
                           if s[1:] != laufend and _abstand(stand.zeit, jetzt) > TAGESWERTE_BEHALTEN]:
            del self._tageswerte[schluessel]

    async def _tageswerte_fuer_bilanz(self, code: str, datum: date) -> dict[date, dict]:
        """Wie _tageswerte_laden, aber ohne Huawei-Fehler: Dann rechnet tag() die Bilanz aus den Punkten."""
        try:
            return await self._tageswerte_laden(code, datum.year, datum.month)
        except HuaweiFehler as fehler:
            log.warning("Tageswerte für %s am %s nicht abrufbar: %s", code, datum, fehler)
            return {}

    async def _alarme_laden(self, code: str) -> list[dict]:
        """Aktive Alarme (getAlarmList) aller Anlagen in einem Abruf (100 je Aufruf), höchstens alle
        ALARME_FRISCH; lässt die 30-Minuten-Grenze gerade keinen Aufruf zu, der letzte Stand."""
        async with self._einzeln("alarme"):
            stand = self._alarme.get(code)
            if self._frisch(stand, ALARME_FRISCH):
                return stand.wert
            if stand is not None and self._belegt("getAlarmList"):
                return stand.wert
            jetzt = self._jetzt()

            async def abruf() -> None:
                alle = await self._anlagencodes()
                if code not in alle:
                    raise KeyError(code)
                codes = [code] + [c for c in alle if c != code]
                for teil in _teile(codes, MAX_ANLAGEN):
                    gruppen = _zuordnen(await self._client.alarm_list(teil, jetzt - ALARME_ZEITRAUM, jetzt), teil)
                    for c, alarme in gruppen.items():
                        self._alarme[c] = _Stand(jetzt, alarme)

            try:
                await self._mit_freigabe(abruf)
            except AbrufLimitErreicht:
                if code not in self._alarme:
                    raise
                log.warning("Huawei-Abrufgrenze: Meldungen vom letzten Stand")
            return self._alarme[code].wert

    def _meldung(self, alarm: dict) -> Meldung:
        """Aktiver Alarm -> Meldung, Felder laut [H26 5.1.3.1] (siehe client.alarm_list)."""
        zeit = _aus_ms(alarm.get("raiseTime")) or self._jetzt()
        lev = _zahl(alarm.get("lev"))
        titel = str(alarm.get("alarmName") or "Meldung der Anlage")
        teile = [str(t) for t in (alarm.get("devName"), alarm.get("alarmCause")) if t]
        kennung = "-".join(str(t) for t in (alarm.get("alarmId"), alarm.get("esnCode") or alarm.get("devName"),
                                            alarm.get("raiseTime")) if t not in (None, ""))
        return Meldung(
            id=kennung or f"alarm-{int(zeit.timestamp())}",
            zeit=zeit,
            stufe=STUFE_AUS_LEV.get(int(lev) if lev is not None else 0, "warnung"),
            titel=titel,
            text=": ".join(teile) or titel,
            erledigt=False,   # getAlarmList liefert nur aktive Alarme [H26 8.6]
        )
