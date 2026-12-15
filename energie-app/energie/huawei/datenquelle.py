"""HuaweiDatenquelle: echte Anlagendaten aus FusionSolar (Northbound API) im Format von modelle.py.

Quellenkürzel [H1], [H2], [H3], [HA], [IO], [PY] wie in client.py. Unsicheres ist mit ANNAHME
markiert und muss mit einem echten Northbound-Konto geprüft werden.

Abbildung
---------
Anlage        <- stations: plantCode -> id, plantName -> name, plantAddress -> ort,
                 capacity -> leistung_kwp (ANNAHME: kWp), gridConnectionDate -> inbetriebnahme.
                 speicher_kwh: rated_capacity des Speichers aus getDevRealKpi (Typ 39, seit 24.7.0
                 [H2], ANNAHME: kWh), sonst aus der Modellbezeichnung "LUNA2000-<kWh>-…" (ANNAHME),
                 sonst None, ebenso ohne Speicher.
                 hat_wallbox = False: Die API kennt laut [H1] keinen Gerätetyp für Ladestationen.
                 latitude/longitude -> breitengrad/laengengrad, auf zwei Nachkommastellen gerundet
                 (Ortsebene, rund 1 km; mehr braucht die App für den Sonnenstand nicht). Leer ("" laut
                 [IO]), ungültig, nur eines der beiden oder 0/0 (ANNAHME: nicht gepflegt) -> beide None.
LiveWerte     <- getDevRealKpi je Gerätetyp:
                 Wechselrichter, Typ 38 "Residential inverter" oder Typ 1 "String inverter" (ein
                 Hybrid-Wechselrichter SUN2000-10KTL-M1 meldet sich laut [IO] als Typ 1):
                 active_power (kW, Wechselstromseite, enthält beim Hybrid-WR die Speicher-Entladung),
                 mppt_power (kW, Gleichstrom von den Modulen) [H1], run_state (0 = getrennt) [HA].
                 Speicher, Typ 39 (LUNA2000): ch_discharge_power (W), battery_soc (%) [H1][IO].
                 Zähler, Typ 47 "Power sensor" (DTSU666-H): active_power (W) [H1][IO]; ersatzweise
                 Typ 17 "Grid meter": active_power seit SmartPVMS 24.7.0 in W, davor kW [H2].
                 pv_kw      = mppt_power; fehlt er: AC-Leistung + Laden − Entladen
                 haus_kw    = AC-Leistung Wechselrichter − Zählerleistung (übliche Rechnung für den
                              Verbrauch hinter dem Netzanschluss). Weil die API keine Wallbox liefert,
                              steckt eine Wallbox-Ladung in haus_kw; wallbox_kw ist immer None.
                 Netz       = Zählerleistung; ANNAHME: positiv = Einspeisung, negativ = Bezug
                 Speicher   = ch_discharge_power; ANNAHME: positiv = Laden, negativ = Entladen
                 (beide Vorzeichen wie in Huaweis Modbus-Beschreibung; Konstanten unten umstellen,
                 falls die Cloud es anders liefert)
Tagesverlauf  <- getDevHistoryKpi (5-Minuten-Werte) derselben Geräte und Felder (ANNAHME: gleiche
                 Feldnamen wie getDevRealKpi, laut [H1] "ähnlich"). Bilanz vergangener Tage aus
                 getKpiStationDay wie in monat() (damit Tag und Monat dieselben Zahlen zeigen),
                 heute aus den 5-Minuten-Werten.
Monatsverlauf <- getKpiStationDay, ein Aufruf liefert alle Tage des Monats [HA]:
                 PVYield (kWh, ab 24.5.0 [H2]) sonst inverter_power, ongrid_power (Einspeisung),
                 buy_power (Bezug), use_power (Verbrauch), charge_cap/discharge_cap [HA].
Meldung       <- getAlarmList (nur aktive Alarme, Sprache de_DE) [PY]; Feldnamen ANNAHME.

Abrufgrenzen
------------
Huawei erlaubt je Schnittstelle einen Aufruf pro Minute (Drossel im Client), und alle Kunden teilen
sich ein Northbound-Konto. Deshalb wird, wo die API es zulässt, für alle Anlagen zusammen gefragt
(wie [HA]); gleichzeitige Anfragen teilen sich einen Abruf:
- getDevRealKpi je Gerätetyp für alle Geräte dieses Typs aller Anlagen (bis 100 je Aufruf [H1]).
  Ein vollständiger Live-Wert braucht drei Aufrufe (Wechselrichter, Speicher, Zähler), also gut
  zwei Minuten, dann aber für alle Anlagen. Die Werte je Typ werden zwischengespeichert: Sind sie
  älter als ECHTZEIT_FRISCH, liefert live() sofort den letzten Stand und holt im Hintergrund neu.
  Nur ohne jeden Stand (nach dem Start) wird gewartet.
- getKpiStationDay für alle Anlagen (bis 100 je Aufruf [H1]). Huawei erlaubt nur
  Roundup(Anlagen/100) + 24 Aufrufe am Tag [HA]: laufender Monat höchstens alle
  TAGESWERTE_GUELTIG (12 Aufrufe am Tag), der Rest bleibt für Vormonate (je einmal am Tag).
  Vormonate bleiben höchstens TAGESWERTE_BEHALTEN im Speicher (Größe, Datenminimierung).
- getAlarmList für alle Anlagen, höchstens alle ALARME_FRISCH; stations und getDevList täglich.
- getDevHistoryKpi (tag()) je Anlage und Gerätetyp, also bis zu drei Aufrufe: Ein Tag, der noch
  nicht im Zwischenspeicher des Backends liegt, braucht bis zu zwei Minuten.
Lehnt Huawei wegen der Abrufgrenze ab, sperrt der Client die Schnittstelle eine Weile; Anfragen
warten dann nicht, sondern bekommen den letzten bekannten Stand oder, wenn es keinen gibt, sofort
einen Fehler (in der App 503).
"""
import asyncio
import logging
import math
import re
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from .. import config
from ..modelle import (VERALTET_NACH, Anlage, LiveWerte, Meldung, Monatsverlauf, Tagesbilanz, Tagesverlauf,
                       Zeitpunkt, bilanz_berechnen, bilanz_summe)
from .client import MAX_ANLAGEN, MAX_GERAETE, AbrufLimitErreicht, HuaweiClient, HuaweiFehler
from .drossel import Drossel

log = logging.getLogger(__name__)

ZEITZONE = config.ZEITZONE   # Europe/Vienna

# devTypeId laut [H1], [HA] (const.py), [IO]
TYP_STRANG_WECHSELRICHTER = 1
TYP_NETZZAEHLER = 17
TYP_WECHSELRICHTER = 38
TYP_SPEICHER = 39
TYP_ZAEHLER = 47
WECHSELRICHTER_TYPEN = (TYP_WECHSELRICHTER, TYP_STRANG_WECHSELRICHTER)
ZAEHLER_TYPEN = (TYP_ZAEHLER, TYP_NETZZAEHLER)   # Reihenfolge = Vorrang
# Nicht ausgewertet: 10 Umweltmessgerät, 41 Gewerbespeicher, 62 Dongle (liefert keine Werte [IO]),
# 23070 EMMA ([HA], in [H1] nicht beschrieben). Anlagen nur mit EMMA statt Zähler: offener Punkt.

ZAEHLER_POSITIV_IST_EINSPEISUNG = True    # ANNAHME, siehe oben
SPEICHER_POSITIV_IST_LADEN = True         # ANNAHME, siehe oben

ECHTZEIT_FRISCH = timedelta(minutes=4)    # Vertrag: live wird 5 min zwischengespeichert
STAMMDATEN_GUELTIG = timedelta(hours=24)  # Anlagen- und Geräteliste
TAGESWERTE_GUELTIG = timedelta(hours=2)   # laufender Monat: 12 der ~24 Aufrufe am Tag [HA]
TAGESWERTE_ABGESCHLOSSEN = timedelta(hours=24)
# Rohdaten vergangener Monate danach verwerfen (der laufende Monat bleibt als letzter Stand). Ein Abruf
# liefert einen Monat für alle Anlagen, rund 30 KB je Anlage; ohne Aufräumen wüchse der Speicher mit
# jedem je gefragten Monat (Einblicke holen 24, Rückblicke und Monatsansicht beliebig alte) und hielte
# Verbrauchsdaten aller Kunden bis zum Neustart. Abgeschlossene Monate hält cache.py gepackt im Archiv.
TAGESWERTE_BEHALTEN = timedelta(hours=48)
ALARME_FRISCH = timedelta(minutes=5)      # Vertrag: Meldungen werden 10 min zwischengespeichert
ALARME_ZEITRAUM = timedelta(days=30)      # ANNAHME: zulässige Spanne von getAlarmList unbekannt
STUNDEN_JE_PUNKT = 5 / 60

# Alarmstufe lev: 1 kritisch, 2 schwer, 3 leicht, 4 Hinweis (ANNAHME)
STUFE_AUS_LEV = {1: "stoerung", 2: "stoerung", 3: "warnung", 4: "info"}


# ---------------------------------------------------------------------------
# Umrechnung
# ---------------------------------------------------------------------------

def _zahl(wert: Any) -> float | None:
    """Zahl aus einem Huawei-Feld; None bei fehlenden oder Textwerten wie "N/A" [IO]."""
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
    """Huawei-Zeitstempel (ms seit 1970, UTC [PY]) als Wiener Zeit."""
    zahl = _zahl(ms)
    return None if zahl is None else datetime.fromtimestamp(zahl / 1000, ZEITZONE)


def _datum(text: Any) -> date | None:
    """gridConnectionDate, z. B. "2023-03-31T09:56:55+01:00" [IO]."""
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


def _fluss(wechselrichter: list[dict], speicher: list[dict], zaehler: dict | None) -> _Fluss:
    """Leistungsfluss (kW) aus den dataItemMaps eines Zeitpunkts, Formeln siehe Moduldoku."""
    ac = _summe(m.get("active_power") for m in wechselrichter) or 0.0              # kW [H1]
    mppt = _summe(m.get("mppt_power") for m in wechselrichter)                      # kW [H1]
    speicher_kw = (_summe(m.get("ch_discharge_power") for m in speicher) or 0.0) / 1000   # W [H1]
    if not SPEICHER_POSITIV_IST_LADEN:
        speicher_kw = -speicher_kw
    laden, entladen = max(speicher_kw, 0.0), max(-speicher_kw, 0.0)
    socs = [z for z in (_zahl(m.get("battery_soc")) for m in speicher) if z is not None]
    soc = round(sum(socs) / len(socs), 1) if socs else None

    pv = mppt if mppt is not None else ac + laden - entladen
    netz_w = _zahl(zaehler.get("active_power")) if zaehler else None                # W [H1][H2]
    if netz_w is None:
        # Ohne Zähler kennt Huawei weder Netz noch Hausverbrauch; das Modell erlaubt hier kein None.
        einspeisung = bezug = haus = 0.0
    else:
        netz = netz_w / 1000 if ZAEHLER_POSITIV_IST_EINSPEISUNG else -netz_w / 1000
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
    """Tagesbilanz aus einem dataItemMap von getKpiStationDay (Feldnamen siehe Moduldoku)."""
    einspeisung = _zahl(werte.get("ongrid_power")) or 0.0
    laden, entladen = _zahl(werte.get("charge_cap")), _zahl(werte.get("discharge_cap"))
    speicher_netto = (laden - entladen) if laden is not None and entladen is not None else 0.0
    pv = _zahl(werte.get("PVYield"))
    if pv is None:
        # ANNAHME: inverter_power ist der Wechselstrom-Ertrag; beim Hybrid-Wechselrichter enthält er
        # die Speicher-Entladung und nicht die Ladung, daher korrigieren.
        ertrag = _zahl(werte.get("inverter_power"))
        pv = None if ertrag is None else max(ertrag + speicher_netto, 0.0)   # Vertrag: nie negativ
    if pv is None:
        return None
    verbrauch = _zahl(werte.get("use_power"))
    bezug = _zahl(werte.get("buy_power"))
    # Energiebilanz: verbrauch = pv − einspeisung − laden + entladen + bezug
    if verbrauch is None and bezug is not None:
        verbrauch = max(pv - einspeisung - speicher_netto + bezug, 0.0)
    if bezug is None and verbrauch is not None:
        bezug = max(verbrauch - pv + einspeisung + speicher_netto, 0.0)
    if verbrauch is None or bezug is None:
        return None
    return bilanz_berechnen(datum, pv, verbrauch, bezug, einspeisung)


def _bilanz_aus_punkten(datum: date, punkte: list[Zeitpunkt]) -> Tagesbilanz:
    """Näherung aus 5-Minuten-Werten; haus_kw enthält eine eventuelle Wallbox-Ladung."""
    return bilanz_berechnen(
        datum,
        sum(p.pv_kw for p in punkte) * STUNDEN_JE_PUNKT,
        sum(p.haus_kw for p in punkte) * STUNDEN_JE_PUNKT,
        sum(p.netz_bezug_kw for p in punkte) * STUNDEN_JE_PUNKT,
        sum(p.netz_einspeisung_kw for p in punkte) * STUNDEN_JE_PUNKT,
    )


def _nach_typ(geraete: list[dict]) -> dict[int, list[str]]:
    """Geräte-IDs je devTypeId."""
    gruppen: dict[int, list[str]] = {}
    for geraet in geraete:
        typ, kennung = _zahl(geraet.get("devTypeId")), geraet.get("id")
        if typ is not None and kennung not in (None, ""):
            gruppen.setdefault(int(typ), []).append(str(kennung))
    return {typ: sorted(ids) for typ, ids in gruppen.items()}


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


# ---------------------------------------------------------------------------
# Datenquelle
# ---------------------------------------------------------------------------

class HuaweiDatenquelle:
    """Datenquelle für FusionSolar-Anlagen über die Northbound API.

    basis_url, benutzer, passwort: Northbound-Konto (aus der Konfiguration, nie im Code).
    mindestabstand: Sekunden zwischen zwei Aufrufen derselben Schnittstelle (Huawei: 60).
    client, jetzt:  austauschbar für Tests (jetzt: Standard config.jetzt()).
    """

    def __init__(
        self,
        basis_url: str,
        benutzer: str,
        passwort: str,
        *,
        mindestabstand: float = 60.0,
        client: HuaweiClient | None = None,
        jetzt: Callable[[], datetime] | None = None,
    ) -> None:
        self._client = client or HuaweiClient(basis_url, benutzer, passwort, drossel=Drossel(mindestabstand))
        self._jetzt_quelle = jetzt or (lambda: config.jetzt())
        self._stationen: _Stand | None = None
        self._geraete: dict[str, _Stand] = {}                       # Anlage -> Geräteliste
        self._echtzeit: dict[int, _Echtzeitstand] = {}               # devTypeId -> Werte aller Anlagen
        self._echtzeit_laufend: dict[int, asyncio.Task] = {}
        self._tageswerte: dict[tuple[str, int, int], _Stand] = {}  # (Anlage, Jahr, Monat) -> {Datum: dataItemMap}
        self._alarme: dict[str, _Stand] = {}                        # Anlage -> aktive Alarme
        self._einzeln_sperren: dict[Hashable, asyncio.Lock] = {}

    async def schliessen(self) -> None:
        """Hintergrundabfragen beenden, abmelden, Verbindungen schließen."""
        aufgaben = [a for a in self._echtzeit_laufend.values() if not a.done()]
        for aufgabe in aufgaben:
            aufgabe.cancel()
        await asyncio.gather(*aufgaben, return_exceptions=True)
        await self._client.schliessen()

    # --- Protokoll Datenquelle -------------------------------------------------

    async def anlagen(self) -> list[Anlage]:
        stationen = await self._stationen_laden()
        await self._geraete_aktualisieren([str(s["plantCode"]) for s in stationen if s.get("plantCode")])
        anlagen = []
        for station in stationen:
            if not station.get("plantCode"):
                continue
            code = str(station["plantCode"])
            leistung = _zahl(station.get("capacity")) or 0.0
            if 0 < leistung < 1:
                leistung *= 1000   # ANNAHME: Werte unter 1 sind MW (alte getStationList lieferte MW [IO])
            breite, laenge = _koordinaten(station)
            anlagen.append(Anlage(
                id=code,
                name=str(station.get("plantName") or code),
                ort=str(station.get("plantAddress") or ""),
                leistung_kwp=round(leistung, 3),
                speicher_kwh=await self._speicher_kwh(code),
                hat_wallbox=False,
                inbetriebnahme=_datum(station.get("gridConnectionDate")) or self._jetzt().date(),
                breitengrad=breite,
                laengengrad=laenge,
            ))
        return anlagen

    async def live(self, anlage_id: str) -> LiveWerte:
        code = await self._anlage_pruefen(anlage_id)
        typen = _nach_typ((await self._geraeteliste(code)).wert)
        abfragen = [(typ, typen[typ]) for typ in WECHSELRICHTER_TYPEN if typ in typen]
        if not abfragen:
            raise HuaweiFehler(f"Anlage {code}: kein Wechselrichter in der Geräteliste")
        if TYP_SPEICHER in typen:
            abfragen.append((TYP_SPEICHER, typen[TYP_SPEICHER]))
        zaehler_typ = next((t for t in ZAEHLER_TYPEN if t in typen), None)
        if zaehler_typ is not None:
            abfragen.append((zaehler_typ, typen[zaehler_typ][:1]))   # bei mehreren Zählern der erste (ANNAHME)
        # Alle Typen zugleich anstoßen, die Drossel reiht die Aufrufe ein.
        staende = await asyncio.gather(*(self._echtzeitwerte(typ, ids) for typ, ids in abfragen))
        werte = {typ: stand.auswahl(ids) for (typ, ids), stand in zip(abfragen, staende)}

        wechselrichter = [m for typ in WECHSELRICHTER_TYPEN for m in werte.get(typ, [])]
        zaehler = (werte.get(zaehler_typ) or [None])[0]
        fluss = _fluss(wechselrichter, werte.get(TYP_SPEICHER, []), zaehler)
        zeitpunkt = min(s.zeit for s in staende)
        getrennt = any(_zahl(m.get("run_state")) == 0 for m in wechselrichter)   # [HA]: 0 = getrennt
        return LiveWerte(
            zeitpunkt=zeitpunkt,
            pv_kw=fluss.pv,
            haus_kw=fluss.haus,
            netz_bezug_kw=fluss.bezug,
            netz_einspeisung_kw=fluss.einspeisung,
            speicher_laden_kw=fluss.laden,
            speicher_entladen_kw=fluss.entladen,
            speicher_soc=fluss.soc,
            wallbox_kw=None,   # API liefert keine Wallbox-Daten
            veraltet=getrennt or _abstand(zeitpunkt, self._jetzt()) > VERALTET_NACH,
        )

    async def tag(self, anlage_id: str, datum: date) -> Tagesverlauf:
        code = await self._anlage_pruefen(anlage_id)
        jetzt = self._jetzt()
        if datum > jetzt.date():
            raise ValueError(f"Datum {datum} liegt in der Zukunft")
        beginn = datetime.combine(datum, time(0), tzinfo=ZEITZONE)
        ende = min(datetime.combine(datum + timedelta(days=1), time(0), tzinfo=ZEITZONE), jetzt)
        typen = _nach_typ((await self._geraeteliste(code)).wert)

        abfragen: list[tuple[str, int, list[str]]] = [
            ("wechselrichter", typ, typen[typ]) for typ in WECHSELRICHTER_TYPEN if typ in typen
        ]
        if TYP_SPEICHER in typen:
            abfragen.append(("speicher", TYP_SPEICHER, typen[TYP_SPEICHER]))
        zaehler_typ = next((t for t in ZAEHLER_TYPEN if t in typen), None)
        if zaehler_typ is not None:
            abfragen.append(("zaehler", zaehler_typ, typen[zaehler_typ][:1]))
        # Huawei: höchstens 10 Geräte je Verlaufsabfrage [H1]; Wohnhausanlagen haben weniger.
        auftraege = [self._client.dev_history_kpi(ids[:10], typ, beginn, ende) for _, typ, ids in abfragen]
        if datum < jetzt.date():
            auftraege.append(self._tageswerte_fuer_bilanz(code, datum))
        ergebnisse = await asyncio.gather(*auftraege)

        # Werte je 5-Minuten-Zeitpunkt sammeln: {ms: {"wechselrichter": [...], "speicher": [...], "zaehler": [...]}}
        # Nur Zeitpunkte dieses Tages (ob Huawei den Endzeitpunkt mitliefert, ist offen).
        von_ms = beginn.timestamp() * 1000
        bis_ms = datetime.combine(datum + timedelta(days=1), time(0), tzinfo=ZEITZONE).timestamp() * 1000
        raster: dict[int, dict[str, list[dict]]] = {}
        for (rolle, _, _), eintraege in zip(abfragen, ergebnisse):
            for eintrag in eintraege:
                ms = _zahl(eintrag.get("collectTime"))
                if ms is not None and von_ms <= ms < bis_ms:
                    schritt = int(ms) // 300_000 * 300_000
                    raster.setdefault(schritt, {}).setdefault(rolle, []).append(eintrag.get("dataItemMap") or {})
        punkte = []
        for ms in sorted(raster):
            werte = raster[ms]
            fluss = _fluss(werte.get("wechselrichter", []), werte.get("speicher", []),
                           (werte.get("zaehler") or [None])[0])
            punkte.append(Zeitpunkt(zeit=_aus_ms(ms), pv_kw=fluss.pv, haus_kw=fluss.haus,
                                    netz_bezug_kw=fluss.bezug, netz_einspeisung_kw=fluss.einspeisung,
                                    speicher_soc=fluss.soc))

        bilanz = None
        if datum < jetzt.date():
            bilanz = _bilanz_aus_kpi(datum, ergebnisse[-1].get(datum, {}))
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

    # --- intern -----------------------------------------------------------------

    def _jetzt(self) -> datetime:
        return self._jetzt_quelle().astimezone(ZEITZONE)

    def _frisch(self, stand: _Stand | None, hoechstalter: timedelta) -> bool:
        return stand is not None and _abstand(stand.zeit, self._jetzt()) < hoechstalter

    def _einzeln(self, art: Hashable) -> asyncio.Lock:
        """Je Datenart nur ein Abruf zugleich; wer gewartet hat, findet danach den frischen Stand."""
        return self._einzeln_sperren.setdefault(art, asyncio.Lock())

    async def _stationen_laden(self) -> list[dict]:
        async with self._einzeln("stationen"):
            if self._frisch(self._stationen, STAMMDATEN_GUELTIG):
                return self._stationen.wert
            try:
                stationen = await self._client.alle_stations()
            except AbrufLimitErreicht:
                if self._stationen is None:
                    raise
                log.warning("Huawei-Abrufgrenze: Anlagenliste vom letzten Stand")
                return self._stationen.wert
            self._stationen = _Stand(self._jetzt(), stationen)
            return stationen

    async def _anlagencodes(self) -> list[str]:
        return [str(s["plantCode"]) for s in await self._stationen_laden() if s.get("plantCode")]

    async def _anlage_pruefen(self, anlage_id: str) -> str:
        """Unbekannte Anlage -> KeyError (Vertrag)."""
        if not any(str(s.get("plantCode")) == anlage_id for s in await self._stationen_laden()):
            raise KeyError(anlage_id)
        return anlage_id

    async def _geraete_aktualisieren(self, codes: list[str]) -> None:
        """Veraltete Gerätelisten neu laden, für alle Anlagen zusammen (bis 100 je Aufruf [H1]).
        Lehnt Huawei ab, gilt der letzte Stand; fehlt er für eine der `codes`, Fehler."""
        async with self._einzeln("geraete"):
            alt = [c for c in codes if not self._frisch(self._geraete.get(c), STAMMDATEN_GUELTIG)]
            if not alt:
                return
            alt += [c for c in await self._anlagencodes()
                    if c not in alt and not self._frisch(self._geraete.get(c), STAMMDATEN_GUELTIG)]
            try:
                for teil in _teile(alt, MAX_ANLAGEN):
                    gruppen = _zuordnen(await self._client.dev_list(teil), teil)
                    jetzt = self._jetzt()
                    for code, geraete in gruppen.items():
                        self._geraete[code] = _Stand(jetzt, geraete)
            except AbrufLimitErreicht:
                if any(c not in self._geraete for c in codes):
                    raise
                log.warning("Huawei-Abrufgrenze: Geräteliste vom letzten Stand")

    async def _geraeteliste(self, code: str) -> _Stand:
        await self._geraete_aktualisieren([code])
        return self._geraete[code]

    async def _echtzeitwerte(self, typ: int, ids: list[str]) -> _Echtzeitstand:
        """Echtzeitwerte eines Gerätetyps; `ids` sind die Geräte, die der Aufrufer braucht. Geholt
        wird für alle bekannten Geräte dieses Typs aller Anlagen. Ist der Stand älter als
        ECHTZEIT_FRISCH, kommt er sofort zurück und wird im Hintergrund erneuert; gewartet wird nur,
        wenn die Geräte noch in keinem Stand vorkommen. Gleichzeitige Anfragen teilen sich einen Abruf."""
        gesucht = set(ids)
        for _ in range(2):   # zweite Runde nur, falls ein laufender Abruf diese Geräte noch nicht kannte
            stand = self._echtzeit.get(typ)
            enthalten = stand is not None and gesucht <= stand.ids
            if enthalten and self._frisch(stand, ECHTZEIT_FRISCH):
                return stand
            aufgabe = self._echtzeit_laufend.get(typ)
            if aufgabe is None or aufgabe.done():
                aufgabe = asyncio.create_task(self._echtzeit_holen(typ))
                aufgabe.add_done_callback(_fehler_protokollieren)
                self._echtzeit_laufend[typ] = aufgabe
            if enthalten:
                return stand
            stand = await asyncio.shield(aufgabe)
            if gesucht <= stand.ids:
                return stand
        return stand

    async def _echtzeit_holen(self, typ: int) -> _Echtzeitstand:
        ids = sorted({str(g["id"]) for liste in self._geraete.values() for g in liste.wert
                      if _zahl(g.get("devTypeId")) == typ and g.get("id") not in (None, "")})
        werte: dict[str, dict] = {}
        for teil in _teile(ids, MAX_GERAETE):
            for eintrag in await self._client.dev_real_kpi(teil, typ):
                werte[str(eintrag.get("devId"))] = eintrag.get("dataItemMap") or {}
        stand = _Echtzeitstand(self._jetzt(), frozenset(ids), werte)
        self._echtzeit[typ] = stand
        return stand

    async def _speicher_kwh(self, code: str) -> float | None:
        geraete = self._geraete.get(code)
        speicher = [g for g in (geraete.wert if geraete else []) if _zahl(g.get("devTypeId")) == TYP_SPEICHER]
        if not speicher:
            return None
        ids = sorted(str(g["id"]) for g in speicher if g.get("id"))
        try:
            stand = await self._echtzeitwerte(TYP_SPEICHER, ids)
            kapazitaet = _summe(m.get("rated_capacity") for m in stand.auswahl(ids))   # [H2]
        except HuaweiFehler as fehler:
            log.warning("Speichergröße für %s nicht abrufbar: %s", code, fehler)
            kapazitaet = None
        if kapazitaet:
            return round(kapazitaet / 1000 if kapazitaet > 1000 else kapazitaet, 2)   # ANNAHME kWh, sonst Wh
        summe = 0.0
        for geraet in speicher:   # ANNAHME: Modell steht in einem dieser Felder, z. B. "LUNA2000-10-S0"
            for feld in ("model", "devModel", "invType", "devName"):
                treffer = re.search(r"LUNA2000-(\d+(?:\.\d+)?)", str(geraet.get(feld) or ""))
                if treffer:
                    summe += float(treffer.group(1))
                    break
        return summe or None

    async def _tageswerte_laden(self, code: str, jahr: int, monat: int) -> dict[date, dict]:
        """Tageswerte eines Monats (getKpiStationDay) für alle Anlagen zusammen (bis 100 je Aufruf
        [H1]); laufender Monat höchstens alle TAGESWERTE_GUELTIG, Vormonate einmal am Tag."""
        heute = self._jetzt().date()
        laufend = (jahr, monat) == (heute.year, heute.month)
        hoechstalter = TAGESWERTE_GUELTIG if laufend else TAGESWERTE_ABGESCHLOSSEN
        schluessel = (code, jahr, monat)
        async with self._einzeln(("tageswerte", jahr, monat)):
            if self._frisch(self._tageswerte.get(schluessel), hoechstalter):
                return self._tageswerte[schluessel].wert
            codes = [code] + [c for c in await self._anlagencodes()
                              if c != code and not self._frisch(self._tageswerte.get((c, jahr, monat)), hoechstalter)]
            try:
                for teil in _teile(codes, MAX_ANLAGEN):
                    eintraege = await self._client.kpi_station_day(teil, datetime(jahr, monat, 15, 12, tzinfo=ZEITZONE))
                    jetzt = self._jetzt()
                    for c, liste in _zuordnen(eintraege, teil).items():
                        werte: dict[date, dict] = {}
                        for eintrag in liste:
                            zeit = _aus_ms(eintrag.get("collectTime"))   # Tagesbeginn, Zeitzone der Anlage [HA]
                            if zeit is not None:
                                werte[zeit.date()] = eintrag.get("dataItemMap") or {}
                        self._tageswerte[(c, jahr, monat)] = _Stand(jetzt, werte)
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
        """Wie _tageswerte_laden, aber ohne Fehler: Dann rechnet tag() die Bilanz aus den Punkten."""
        try:
            return await self._tageswerte_laden(code, datum.year, datum.month)
        except HuaweiFehler as fehler:
            log.warning("Tageswerte für %s am %s nicht abrufbar: %s", code, datum, fehler)
            return {}

    async def _alarme_laden(self, code: str) -> list[dict]:
        """Aktive Alarme (getAlarmList) aller Anlagen in einem Abruf (bis 100 je Aufruf [H1]),
        höchstens alle ALARME_FRISCH."""
        async with self._einzeln("alarme"):
            if self._frisch(self._alarme.get(code), ALARME_FRISCH):
                return self._alarme[code].wert
            codes = [code] + [c for c in await self._anlagencodes() if c != code]
            jetzt = self._jetzt()
            try:
                for teil in _teile(codes, MAX_ANLAGEN):
                    gruppen = _zuordnen(await self._client.alarm_list(teil, jetzt - ALARME_ZEITRAUM, jetzt), teil)
                    for c, alarme in gruppen.items():
                        self._alarme[c] = _Stand(jetzt, alarme)
            except AbrufLimitErreicht:
                if code not in self._alarme:
                    raise
                log.warning("Huawei-Abrufgrenze: Meldungen vom letzten Stand")
            return self._alarme[code].wert

    def _meldung(self, alarm: dict) -> Meldung:
        """Aktiver Alarm -> Meldung. Feldnamen ANNAHME (siehe client.alarm_list)."""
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
            erledigt=False,   # getAlarmList liefert nur aktive Alarme [PY]
        )


def _fehler_protokollieren(aufgabe: asyncio.Task) -> None:
    """Fehler von Hintergrundabfragen protokollieren (sonst meldet asyncio "never retrieved")."""
    if not aufgabe.cancelled() and aufgabe.exception() is not None:
        log.warning("Huawei-Echtzeitwerte nicht aktualisiert: %s", aufgabe.exception())
