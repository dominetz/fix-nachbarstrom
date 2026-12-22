"""Gemeinschaftliche Erzeugungsanlage (GEA) aus Sicht des Betreibers (VERTRAG-GEMEINSCHAFT.md 5.3, Texte 7.4).

Die Zahlen stammen vom Netzbetreiber (Smart Meter, Viertelstundenwerte über die Plattform EDA) und werden
nie mit den Huawei-Werten verrechnet: abgegeben (G.01T am Anlagenzählpunkt), im Haus genutzt (Σ G.03 aller
Wohnungen), ins Netz (P.01T), Verbrauch der Wohnungen. Nur Anlagen in `GEA_ZUORDNUNG` haben eine GEA.

Quellen (`GEA_QUELLE`): `GeaDemo` (aus den Tageswerten von demo-3), `GeaDatei` (`gea-<schlüssel>-<jahr>.json`
in `GEA_ORDNER`) und `GeaHttp` (Nachbarstrom-Plattform, `GET {GEA_URL}/api/v1/gea/{schlüssel}/jahr/{jahr}` mit
Bearer-Token). Alle liefern dasselbe Schema (`GeaRoh`, Version 1); unbekannte Felder fallen weg. Jeder Fehler
(Netz, Status, Schema) gilt als „keine GEA-Daten“: Die Einblicke kommen dann ohne `gea`, nie mit 5xx.

Schutzregeln [G 5], gleich welche Quelle: nur Summen; unter 3 Wohnungen weder Verbrauch der Wohnungen noch
Deckung; nie EDA-Gemeinschafts-ID, Zählpunkte, Namen oder Werte einzelner Wohnungen; keine Datenbank, nur ein
Zwischenspeicher im Arbeitsspeicher (laufendes Jahr 24 h, Vorjahre 7 Tage, Fehler 1 h); GEA-Zahlen und das
Token nie ins Protokoll (protokolliert werden nur Fehlerart und Schlüssel).

Endgültig ist ein Monat, wenn `daten_bis` mindestens sein letzter Tag ist und seit dem Monatsende 17 Tage
vergangen sind (EDA liefert spätestens dann endgültige Werte).
"""
from __future__ import annotations

import asyncio
import calendar
import json
import logging
import random
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import config
from .einblicke import MONATSNAMEN, _kurz, datum_text, runden
from .modelle import Gea, GeaBilanz, GeaDatenstand, GeaFakt, GeaJahr

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MINDEST_WOHNUNGEN = 3              # darunter kein Verbrauch der Wohnungen und keine Deckung [G 5]
ENDGUELTIG_NACH_TAGEN = 17
ZEITLIMIT_S = 10.0
HOECHSTENS_BYTES = 512 * 1024      # eine Jahresdatei hat wenige KB
SCHLUESSEL_MUSTER = re.compile(r"[A-Za-z0-9_-]{1,64}")
ZAEHLPUNKT_MUSTER = re.compile(r"AT\d{6}")   # Zählpunkte beginnen mit AT und der Netzbetreibernummer
CACHE_LAUFEND = timedelta(hours=24)
CACHE_VORJAHR = timedelta(days=7)
CACHE_FEHLER = timedelta(hours=1)
SATZ_OHNE_GEA = "Der Vorteil ist ohne die Gemeinschaftliche Erzeugungsanlage gerechnet."


class GeaFehler(Exception):
    """Daten einer GEA-Quelle nicht verwendbar (Text ohne Token und ohne Werte)."""


# ------------------------------------------------------------------ Schema (5.3 Nr. 2)

class _Roh(BaseModel):
    model_config = ConfigDict(extra="ignore")


class GeaDatenstandRoh(_Roh):
    daten_bis: date | None = None
    werte_bis: date | None = None
    endgueltig_bis: date | None = None
    quelle: Literal["energiedatenreport", "viertelstundenexport", "monatsreport", "ecprofiledata", "demo"]
    eingelesen_am: datetime


class GeaSummeRoh(_Roh):
    abgegeben_kwh: float = Field(ge=0, allow_inf_nan=False)
    im_haus_genutzt_kwh: float = Field(ge=0, allow_inf_nan=False)
    ins_netz_kwh: float = Field(ge=0, allow_inf_nan=False)
    verbrauch_wohnungen_kwh: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    abgegeben_geschaetzt: bool = False
    tage_mit_daten: int = Field(default=0, ge=0, le=366)


class GeaMonatRoh(GeaSummeRoh):
    monat: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    vollstaendig: bool = False


class GeaRoh(_Roh):
    """Jahresdaten einer GEA, wie Plattform und Datei sie liefern (Version 1)."""
    version: Literal[1]
    schluessel: str | None = None
    name: str = Field(min_length=1, max_length=80)
    jahr: int = Field(ge=2000, le=2100)
    aktiv_seit: date
    wohnungen: int = Field(ge=1, le=10_000)
    aufteilung: Literal["dynamisch", "statisch"] = "dynamisch"
    messkonzept: Literal["huawei_hinter_allgemeinzaehler", "huawei_im_vorzaehlerfeld", "unbekannt"] = "unbekannt"
    tarif_eur_kwh: float = Field(default=0.0, ge=0, le=5, allow_inf_nan=False)
    datenstand: GeaDatenstandRoh
    summe: GeaSummeRoh | None = None
    monate: list[GeaMonatRoh] = Field(max_length=12)


class GeaQuelle(Protocol):
    async def jahr(self, schluessel: str, jahr: int) -> GeaRoh | None: ...


def roh_pruefen(daten: object, schluessel: str, jahr: int) -> GeaRoh:
    """Schema prüfen; Fehler ohne Werte (nur Anzahl und Orte der Fehler)."""
    try:
        roh = GeaRoh.model_validate(daten)
    except ValidationError as fehler:
        orte = sorted({".".join(str(teil) for teil in f["loc"][:1]) for f in fehler.errors()})
        raise GeaFehler(f"Schema ungültig ({fehler.error_count()} Fehler in {', '.join(orte)})") from None
    if roh.jahr != jahr:
        raise GeaFehler("falsches Jahr")
    if roh.schluessel is not None and roh.schluessel != schluessel:
        raise GeaFehler("falscher Schlüssel")
    if ZAEHLPUNKT_MUSTER.search(roh.name.replace(" ", "")):
        raise GeaFehler("Anzeigename sieht aus wie ein Zählpunkt")
    return roh


def _json_pruefen(inhalt: bytes, schluessel: str, jahr: int) -> GeaRoh:
    if len(inhalt) > HOECHSTENS_BYTES:
        raise GeaFehler("Antwort zu groß")
    try:
        daten = json.loads(inhalt)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GeaFehler("kein gültiges JSON") from None
    return roh_pruefen(daten, schluessel, jahr)


def schluessel_pruefen(schluessel: str) -> str:
    if not SCHLUESSEL_MUSTER.fullmatch(schluessel):
        raise GeaFehler("ungültiger GEA-Schlüssel")
    return schluessel


# ------------------------------------------------------------------ Quellen

def _monatsende(jahr: int, monat: int) -> date:
    return date(jahr, monat, calendar.monthrange(jahr, monat)[1])


def _vormonatsende(tag: date) -> date:
    return tag.replace(day=1) - timedelta(days=1)


class GeaDemo:
    """Demo-GEA „Haus Sonnenhof“ (5.3 Nr. 9) aus den Tageswerten von demo-3, deterministisch je Datum.
    `datenquelle` liefert Monate (`monat(anlage_id, jahr, monat)`) und die Uhrzeit (`jetzt()`)."""

    SCHLUESSEL = "gea-demo-sonnenhof"
    ANLAGE = "demo-3"
    AKTIV_SEIT = date(2025, 4, 1)
    WOHNUNGEN = 6
    # Anteil der Abgabe, den die Wohnungen im Mittel nutzen, Jänner bis Dezember
    ANTEIL = (0.78, 0.66, 0.45, 0.33, 0.28, 0.26, 0.27, 0.30, 0.38, 0.52, 0.70, 0.80)

    def __init__(self, datenquelle) -> None:
        self.datenquelle = datenquelle

    @staticmethod
    def datenstand(heute: date) -> tuple[date, date]:
        """(daten_bis, werte_bis) am Tag `heute`: vollständig bis zum Ende des Vormonats ab dem 17.,
        sonst bis zum Ende des Monats davor; irgendwelche Werte bis vor drei Tagen."""
        daten_bis = _vormonatsende(heute) if heute.day >= ENDGUELTIG_NACH_TAGEN else _vormonatsende(
            _vormonatsende(heute))
        return daten_bis, heute - timedelta(days=3)

    async def jahr(self, schluessel: str, jahr: int) -> GeaRoh | None:
        from .demo import _winteranteil  # nur die Demo braucht die Demo-Physik
        if schluessel != self.SCHLUESSEL:
            return None
        heute = getattr(self.datenquelle, "jetzt", config.jetzt)().date()
        daten_bis, werte_bis = self.datenstand(heute)
        von, bis = max(date(jahr, 1, 1), self.AKTIV_SEIT), min(date(jahr, 12, 31), werte_bis)
        monate = []
        for monat in range(von.month, bis.month + 1) if von <= bis else ():
            verlauf = await self.datenquelle.monat(self.ANLAGE, jahr, monat)
            summe = {"abgegeben": 0.0, "im_haus": 0.0, "verbrauch": 0.0}
            tage = 0
            for t in verlauf.tage:
                if not von <= t.datum <= bis:
                    continue
                r = random.Random(f"{self.ANLAGE}|{t.datum.isoformat()}|gea")
                abgegeben = max(t.einspeisung_kwh, 0.0)
                wohnungen = self.WOHNUNGEN * (6.2 + 2.2 * _winteranteil(t.datum)) * r.uniform(0.9, 1.1)
                im_haus = min(abgegeben * self.ANTEIL[monat - 1] * r.uniform(0.9, 1.1), abgegeben, wohnungen)
                summe["abgegeben"] += abgegeben
                summe["im_haus"] += im_haus
                summe["verbrauch"] += wohnungen
                tage += 1
            if not tage:
                continue
            abgegeben, im_haus = round(summe["abgegeben"], 1), round(summe["im_haus"], 1)
            monate.append({"monat": f"{jahr}-{monat:02d}", "abgegeben_kwh": abgegeben,
                           "im_haus_genutzt_kwh": im_haus, "ins_netz_kwh": round(abgegeben - im_haus, 1),
                           "verbrauch_wohnungen_kwh": round(summe["verbrauch"], 1), "abgegeben_geschaetzt": False,
                           "tage_mit_daten": tage, "vollstaendig": _monatsende(jahr, monat) <= daten_bis})
        if not monate:
            return None
        return roh_pruefen({
            "version": SCHEMA_VERSION, "schluessel": self.SCHLUESSEL, "name": "Haus Sonnenhof", "jahr": jahr,
            "aktiv_seit": self.AKTIV_SEIT.isoformat(), "wohnungen": self.WOHNUNGEN, "aufteilung": "dynamisch",
            "messkonzept": "huawei_hinter_allgemeinzaehler", "tarif_eur_kwh": 0.0,
            "datenstand": {"daten_bis": daten_bis.isoformat(), "werte_bis": werte_bis.isoformat(),
                           "endgueltig_bis": daten_bis.isoformat(), "quelle": "demo",
                           "eingelesen_am": datetime.combine(heute, time(6, 10), tzinfo=config.ZEITZONE).isoformat()},
            "monate": monate}, schluessel, jahr)


class GeaDatei:
    """Liest `gea-<schlüssel>-<jahr>.json` aus einem Ordner (Export der Plattform oder von Hand)."""

    def __init__(self, ordner: Path) -> None:
        self.ordner = Path(ordner)

    async def jahr(self, schluessel: str, jahr: int) -> GeaRoh | None:
        pfad = self.ordner / f"gea-{schluessel_pruefen(schluessel)}-{int(jahr)}.json"
        try:
            with pfad.open("rb") as datei:
                inhalt = datei.read(HOECHSTENS_BYTES + 1)
        except FileNotFoundError:
            return None
        except OSError:
            raise GeaFehler("Datei nicht lesbar") from None
        return _json_pruefen(inhalt, schluessel, jahr)


class GeaHttp:
    """Nachbarstrom-Plattform: GET {url}/api/v1/gea/{schlüssel}/jahr/{jahr} mit Bearer-Token, nur https,
    10 s Zeitlimit, ohne Weiterleitungen; 404 heißt „keine Daten für dieses Jahr“."""

    def __init__(self, url: str, token: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if not url.startswith("https://"):
            raise GeaFehler("GEA_URL muss mit https:// beginnen")
        self.url = url.rstrip("/")
        self._token = token
        self._transport = transport

    def __repr__(self) -> str:   # das Token nie in Protokollen oder Fehlerausgaben
        return f"GeaHttp({self.url!r})"

    async def jahr(self, schluessel: str, jahr: int) -> GeaRoh | None:
        adresse = f"{self.url}/api/v1/gea/{schluessel_pruefen(schluessel)}/jahr/{int(jahr)}"
        try:
            kopf = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
            # Sicherheit (Gemeinschaft): auch eine Frist für alles zusammen. Das Zeitlimit von httpx gilt je
            # Schritt (Verbinden, jedes Lesen); eine tröpfelnde Antwort hielte die Einblicke sonst lange auf.
            async with (asyncio.timeout(ZEITLIMIT_S),
                        httpx.AsyncClient(timeout=ZEITLIMIT_S, verify=True, follow_redirects=False,
                                          transport=self._transport) as client,
                        client.stream("GET", adresse, headers=kopf) as antwort):
                if antwort.status_code == 404:
                    return None
                if antwort.status_code != 200:
                    raise GeaFehler(f"Status {antwort.status_code}")
                inhalt = bytearray()        # bytes += je Stück wäre quadratisch
                async for stueck in antwort.aiter_bytes():
                    inhalt += stueck
                    if len(inhalt) > HOECHSTENS_BYTES:
                        raise GeaFehler("Antwort zu groß")
        except TimeoutError:
            raise GeaFehler("Zeitlimit") from None
        except httpx.HTTPError as fehler:
            raise GeaFehler(f"Netzfehler {type(fehler).__name__}") from None
        return _json_pruefen(bytes(inhalt), schluessel, jahr)


def quelle_aus_config(datenquelle) -> GeaQuelle | None:
    """Quelle nach GEA_QUELLE; `datenquelle` (DatenquelleMitCache) braucht nur die Demo."""
    art = config.GEA_QUELLE
    if art == "demo":
        if config.DATENQUELLE != "demo":    # Sicherheit (Gemeinschaft): nie erfundene GEA-Werte bei echten Kunden
            log.warning("GEA_QUELLE=demo geht nur mit DATENQUELLE=demo: keine GEA-Daten")
            return None
        return GeaDemo(datenquelle)
    if art == "datei":
        return GeaDatei(config.GEA_ORDNER or Path(config.DATEN_ORDNER) / "gea")
    if art == "http":
        if not config.GEA_URL or not config.GEA_TOKEN:
            log.warning("GEA_QUELLE=http ohne GEA_URL oder GEA_TOKEN: keine GEA-Daten")
            return None
        return GeaHttp(config.GEA_URL, config.GEA_TOKEN)
    return None


# ------------------------------------------------------------------ Zwischenspeicher (nur Arbeitsspeicher)

@dataclass
class _Eintrag:
    gespeichert: datetime
    gueltig_bis: datetime
    wert: GeaRoh | None


_speicher: dict[tuple, _Eintrag] = {}


def zuruecksetzen() -> None:
    """Zwischenspeicher leeren (Tests)."""
    _speicher.clear()


def _speicher_schluessel(quelle: GeaQuelle, schluessel: str, jahr: int, heute: date) -> tuple:
    if isinstance(quelle, GeaDemo):     # die Demo ändert sich mit dem Datum
        return ("demo", schluessel, jahr, heute)
    if isinstance(quelle, GeaDatei):
        return ("datei", str(quelle.ordner), schluessel, jahr)
    if isinstance(quelle, GeaHttp):
        return ("http", quelle.url, schluessel, jahr)
    return (type(quelle).__name__, id(quelle), schluessel, jahr)


async def roh_laden(quelle: GeaQuelle, schluessel: str, jahr: int) -> GeaRoh | None:
    """Jahresdaten über den Zwischenspeicher; Fehler → None (eine Stunde lang gemerkt)."""
    jetzt = config.jetzt()
    schluessel_cache = _speicher_schluessel(quelle, schluessel, jahr, jetzt.date())
    eintrag = _speicher.get(schluessel_cache)
    if eintrag is not None and eintrag.gespeichert <= jetzt < eintrag.gueltig_bis:
        return eintrag.wert
    try:
        wert = await quelle.jahr(schluessel, jahr)
        dauer = CACHE_LAUFEND if jahr >= jetzt.year else CACHE_VORJAHR
    except Exception as fehler:  # noqa: BLE001 - Netz, Status, Schema: ohne Token und ohne Werte protokollieren
        grund = str(fehler) if isinstance(fehler, GeaFehler) else type(fehler).__name__
        log.warning("GEA-Daten für %s/%d nicht verwendbar: %s", schluessel, jahr, grund)
        wert, dauer = None, CACHE_FEHLER
    if len(_speicher) > 500:
        _speicher.clear()
    _speicher[schluessel_cache] = _Eintrag(jetzt, jetzt + dauer, wert)
    return wert


# ------------------------------------------------------------------ Auswertung

@dataclass(frozen=True)
class GeaMonat:
    beginn: date             # 1. des Monats
    bilanz: GeaBilanz
    endgueltig: bool


@dataclass
class GeaAuswertung:
    """Alles, was Einblicke, Rückblick und Stufen aus den GEA-Daten brauchen."""
    jahre: dict[int, GeaJahr]                       # Antworten je Jahr (nur Jahre mit Monaten)
    monate: list[GeaMonat]                          # alle geladenen Monate, aufsteigend
    aktiv_seit: date
    tarif_eur_kwh: float
    messkonzept: str
    daten_bis: date | None
    _anteile: dict[tuple[int, int], float] = field(default_factory=dict)

    @property
    def vorteil_korrigiert(self) -> bool:
        """Vorteil mit GEA (5.3 Nr. 5) nur, wenn die Huawei-Werte hinter dem Allgemeinzähler messen."""
        return self.messkonzept == "huawei_hinter_allgemeinzaehler" and bool(self.monate)

    def anteil(self, tag: date) -> tuple[float, float]:
        """(q, Tarif) für einen Tag: q = im Haus / abgegeben des Monats; Monate ohne Daten seit aktiv_seit
        nehmen das q des letzten Monats mit Daten, vor aktiv_seit ist q = 0."""
        if tag < self.aktiv_seit:
            return 0.0, self.tarif_eur_kwh
        if not self._anteile:
            for monat in self.monate:
                if monat.bilanz.abgegeben_kwh > 0:
                    self._anteile[(monat.beginn.year, monat.beginn.month)] = (
                        monat.bilanz.im_haus_genutzt_kwh / monat.bilanz.abgegeben_kwh)
        q = self._anteile.get((tag.year, tag.month))
        if q is None:
            frueher = [k for k in self._anteile if k < (tag.year, tag.month)]
            q = self._anteile[max(frueher)] if frueher else 0.0
        return min(max(q, 0.0), 1.0), self.tarif_eur_kwh

    def satz(self) -> str:
        if self.vorteil_korrigiert:
            return (f"Strom für die Wohnungen im Haus zählt mit dem GEA-Preis von {_kurz(self.tarif_eur_kwh * 100)} "
                    "ct je kWh.")
        return SATZ_OHNE_GEA


def endgueltig(monatsende: date, daten_bis: date | None, heute: date) -> bool:
    """Monat endgültig: vollständige Werte bis zum Monatsende und seither 17 Tage vergangen."""
    return daten_bis is not None and daten_bis >= monatsende and heute >= monatsende + timedelta(
        days=ENDGUELTIG_NACH_TAGEN)


def letztes_endgueltiges_monatsende(daten_bis: date | None, heute: date, aktiv_seit: date) -> date | None:
    if daten_bis is None:
        return None
    ende = daten_bis if (daten_bis + timedelta(days=1)).day == 1 else _vormonatsende(daten_bis)
    while not endgueltig(ende, daten_bis, heute):
        ende = _vormonatsende(ende)
    return ende if ende >= aktiv_seit else None


def _prozent(teil: float, ganzes: float | None) -> float | None:
    if ganzes is None or ganzes <= 0:
        return None
    return runden(min(max(teil / ganzes * 100, 0.0), 100.0), 1)


def _bilanz(von: date, bis: date, abgegeben: float, im_haus: float, ins_netz: float, verbrauch: float | None,
            geschaetzt: bool, tage: int, vollstaendig: bool, wohnungen: int) -> GeaBilanz:
    """Bilanz mit den Schutzregeln: unter 3 Wohnungen weder Verbrauch noch Deckung."""
    if wohnungen < MINDEST_WOHNUNGEN:
        verbrauch = None
    return GeaBilanz(
        von=von, bis=bis, abgegeben_kwh=round(abgegeben, 1), abgegeben_geschaetzt=geschaetzt,
        im_haus_genutzt_kwh=round(im_haus, 1), ins_netz_kwh=round(ins_netz, 1),
        genutzt_prozent=_prozent(im_haus, abgegeben),
        verbrauch_wohnungen_kwh=None if verbrauch is None else round(verbrauch, 1),
        deckung_prozent=None if verbrauch is None else _prozent(im_haus, verbrauch),
        tage_mit_daten=tage, vollstaendig=vollstaendig)


def _aufzaehlung(namen: list[str]) -> str:
    return namen[0] if len(namen) == 1 else f"{', '.join(namen[:-1])} und {namen[-1]}"


_TEXT_F1 = ("In jeder Viertelstunde wird der Strom, den die Anlage abgibt, auf die teilnehmenden Wohnungen "
            "aufgeteilt, die gerade Strom verbrauchen. Jede Wohnung erhält höchstens so viel, wie sie in dieser "
            "Viertelstunde verbraucht.")
_TEXT_F5 = ("Strom aus der Anlage im Haus fließt nur über die Hausleitungen, nicht über das öffentliche Netz. "
            "Dafür verrechnet der Netzbetreiber keine Netzentgelte je Kilowattstunde.")
_TEXT_F6A = ("Seit 1. Jänner 2027 beträgt die Elektrizitätsabgabe wieder 1,5 Cent je kWh (netto). Für Strom aus "
             "der Anlage im Haus fällt sie weiterhin nicht an.")
_TEXT_F9 = ("Die Werte stammen von den Smart Metern des Netzbetreibers (Viertelstundenwerte) und kommen über die "
            "Plattform EDA. Neue Werte gibt es meist am Folgetag, manchmal erst nach bis zu 17 Tagen. Vorläufige "
            "Werte können sich noch ändern.")
_URL_F6A = ("https://www.usp.gv.at/steuern-finanzen/weitere-steuern-und-abgaben/"
            "verbrauchsteuern_und_energieabgaben/elektrizitaetsabgabe.html")
_FAQ_ELWG = ("Koordinationsstelle: FAQs zum ElWG, 4.6, Stand 24.11.2026", "https://energiegemeinschaften.gv.at/faqs-zum-elwg/")

FAKTEN = {
    "F1": (_TEXT_F1, "§ 71 Abs. 4 ElWG; Koordinationsstelle für Energiegemeinschaften: Messung und Aufteilung",
           "https://energiegemeinschaften.gv.at/messung-und-aufteilung/"),
    "F5": (_TEXT_F5, "Koordinationsstelle für Energiegemeinschaften: Laufender Betrieb – GEA, Stand 02.10.2026",
           "https://energiegemeinschaften.gv.at/laufender-betrieb-gea/"),
    "F6": ("Für Strom aus der Anlage im Haus fällt keine Elektrizitätsabgabe an.", *_FAQ_ELWG),
    "F6a": (_TEXT_F6A, "Unternehmensserviceportal: Elektrizitätsabgabe", _URL_F6A),
    "F7": ("Für Strom aus der Anlage im Haus fällt kein Erneuerbaren-Förderbeitrag an.", *_FAQ_ELWG),
    "F9": (_TEXT_F9, "Koordinationsstelle: Datenaustausch und Verwaltung über die EDA Infrastruktur, Stand 19.10.2026",
           "https://energiegemeinschaften.gv.at/registrierung-in-der-eda-infrastruktur/"),
}


def fakten(jahr: int, aufteilung: str) -> list[GeaFakt]:
    """Fakten, die für `jahr` gelten (5.3 Nr. 6): F1 nur bei dynamischer Aufteilung, F9 immer, F5 und F7 bis
    2026, F6 bis 2026 und ab 2027 F6a."""
    ids = (["F1"] if aufteilung == "dynamisch" else []) + (["F5", "F6", "F7"] if jahr <= 2026 else ["F6a"]) + ["F9"]
    return [GeaFakt(id=i, text=FAKTEN[i][0], quelle=FAKTEN[i][1], url=FAKTEN[i][2]) for i in ids]


def jahr_auswerten(roh: GeaRoh, heute: date) -> tuple[GeaJahr | None, list[GeaMonat]]:
    """Antwort für ein Jahr und die Monate (mit Endgültigkeit). None ohne Monat mit Daten."""
    stand = roh.datenstand
    jahr = roh.jahr
    werte_bis = stand.werte_bis or stand.daten_bis
    monate: list[GeaMonat] = []
    gesehen: set[str] = set()
    for m in sorted(roh.monate, key=lambda m: m.monat):
        j, n = int(m.monat[:4]), int(m.monat[5:])
        if j != jahr or m.monat in gesehen:
            log.warning("GEA-Monat %s außerhalb des Jahres %d oder doppelt, ausgelassen", m.monat, jahr)
            continue
        if m.im_haus_genutzt_kwh > m.abgegeben_kwh + 1e-6:
            log.warning("GEA-Monat %s ausgelassen: im Haus genutzt größer als abgegeben", m.monat)
            continue
        if abs(m.abgegeben_kwh - m.im_haus_genutzt_kwh - m.ins_netz_kwh) > 0.01 * max(m.abgegeben_kwh, 1.0):
            log.warning("GEA-Monat %s: abgegeben, im Haus und ins Netz passen nicht zusammen", m.monat)
        gesehen.add(m.monat)
        beginn, ende = date(j, n, 1), _monatsende(j, n)
        bis = min(ende, werte_bis) if werte_bis is not None else ende
        if bis < beginn:
            bis = ende
        ist_endgueltig = endgueltig(ende, stand.daten_bis, heute)
        monate.append(GeaMonat(beginn, _bilanz(
            beginn, bis, m.abgegeben_kwh, m.im_haus_genutzt_kwh, m.ins_netz_kwh, m.verbrauch_wohnungen_kwh,
            m.abgegeben_geschaetzt, m.tage_mit_daten, m.vollstaendig or ist_endgueltig, roh.wohnungen), ist_endgueltig))
    if not monate:
        return None, []

    # Summe: die der Quelle, solange sie höchstens 1 % von der Summe der Monate abweicht
    abgegeben = sum(m.bilanz.abgegeben_kwh for m in monate)
    im_haus = sum(m.bilanz.im_haus_genutzt_kwh for m in monate)
    ins_netz = sum(m.bilanz.ins_netz_kwh for m in monate)
    mit_verbrauch = [m.bilanz.verbrauch_wohnungen_kwh for m in monate]
    verbrauch = None if any(v is None for v in mit_verbrauch) else sum(mit_verbrauch)
    tage = sum(m.bilanz.tage_mit_daten for m in monate)
    geschaetzt = any(m.bilanz.abgegeben_geschaetzt for m in monate)
    s = roh.summe
    if s is not None and all(abs(a - b) <= 0.01 * max(abs(b), 1.0) for a, b in
                             ((s.abgegeben_kwh, abgegeben), (s.im_haus_genutzt_kwh, im_haus))):
        abgegeben, im_haus, ins_netz = s.abgegeben_kwh, s.im_haus_genutzt_kwh, s.ins_netz_kwh
        verbrauch = s.verbrauch_wohnungen_kwh if s.verbrauch_wohnungen_kwh is not None else verbrauch
        tage = s.tage_mit_daten or tage
        geschaetzt = s.abgegeben_geschaetzt or geschaetzt
    elif s is not None:
        log.warning("GEA-Summe %d weicht mehr als 1 %% von den Monaten ab; es gelten die Monate", jahr)
    im_haus = min(im_haus, abgegeben)
    bis = max(m.bilanz.bis for m in monate)
    von = max(date(jahr, 1, 1), roh.aktiv_seit)
    if von > bis:   # aktiv_seit passt nicht zu den Monaten: dann ab dem ersten Monat
        von = monate[0].beginn
    summe = _bilanz(von, bis, abgegeben, im_haus, ins_netz, verbrauch, geschaetzt, tage,
                    all(m.endgueltig for m in monate) and bis >= date(jahr, 12, 31), roh.wohnungen)

    vorlaeufig = [MONATSNAMEN[m.beginn.month - 1] for m in monate if not m.endgueltig]
    endgueltig_bis = letztes_endgueltiges_monatsende(stand.daten_bis, heute, roh.aktiv_seit)
    fusszeile = ("Werte des Netzbetreibers" + (f", Daten bis {datum_text(stand.daten_bis)}." if stand.daten_bis
                                                else "."))
    if vorlaeufig:
        fusszeile += f" {_aufzaehlung(vorlaeufig)} vorläufig."
    bester = max(monate, key=lambda m: (m.bilanz.im_haus_genutzt_kwh, -m.beginn.toordinal()))
    gea = Gea(name=roh.name, aktiv_seit=roh.aktiv_seit, wohnungen=roh.wohnungen, aufteilung=roh.aufteilung,
              messkonzept=roh.messkonzept, rolle="betreiber",
              datenstand=GeaDatenstand(daten_bis=stand.daten_bis, werte_bis=werte_bis, endgueltig_bis=endgueltig_bis,
                                       quelle=stand.quelle, eingelesen_am=_mit_zone(stand.eingelesen_am),
                                       hinweis=f"{_aufzaehlung(vorlaeufig)} noch vorläufig." if vorlaeufig else None))
    antwort = GeaJahr(jahr=jahr, gea=gea, summe=summe, monate=[m.bilanz for m in monate],
                      bester_monat=bester.bilanz if bester.bilanz.im_haus_genutzt_kwh > 0 else None,
                      fakten=fakten(jahr, roh.aufteilung), fusszeile=fusszeile)
    return antwort, monate


def _mit_zone(zeit: datetime) -> datetime:
    return zeit if zeit.tzinfo is not None else zeit.replace(tzinfo=config.ZEITZONE)


async def auswertung(datenquelle, anlage_id: str, jahre: Iterable[int],
                     quelle: GeaQuelle | None = None) -> GeaAuswertung | None:
    """GEA-Daten einer Anlage für mehrere Jahre (Antworten, Monate, Anteile für den Vorteil). None ohne
    Zuordnung, ohne Quelle oder ohne Daten; Fehler der Quelle sind schon protokolliert."""
    schluessel = config.GEA_ZUORDNUNG.get(anlage_id)
    if not schluessel:
        return None
    try:
        quelle = quelle or quelle_aus_config(datenquelle)
        if quelle is None:
            return None
        heute = config.jetzt().date()
        jahresliste = sorted(set(jahre))
        if not jahresliste:
            return None
        neuestes = await roh_laden(quelle, schluessel, jahresliste[-1])
        roh_je_jahr: dict[int, GeaRoh] = {} if neuestes is None else {jahresliste[-1]: neuestes}
        aktiv_seit = None if neuestes is None else neuestes.aktiv_seit
        for jahr in reversed(jahresliste[:-1]):
            if aktiv_seit is not None and jahr < aktiv_seit.year:
                break
            roh = await roh_laden(quelle, schluessel, jahr)
            if roh is not None:
                roh_je_jahr[jahr] = roh
                aktiv_seit = aktiv_seit or roh.aktiv_seit
        if not roh_je_jahr:
            return None
        antworten: dict[int, GeaJahr] = {}
        monate: list[GeaMonat] = []
        for jahr in sorted(roh_je_jahr):
            antwort, liste = jahr_auswerten(roh_je_jahr[jahr], heute)
            if antwort is not None:
                antworten[jahr] = antwort
                monate.extend(liste)
        if not antworten:
            return None
        letztes = roh_je_jahr[max(roh_je_jahr)]
        return GeaAuswertung(jahre=antworten, monate=monate, aktiv_seit=letztes.aktiv_seit,
                             tarif_eur_kwh=letztes.tarif_eur_kwh, messkonzept=letztes.messkonzept,
                             daten_bis=letztes.datenstand.daten_bis)
    except Exception as fehler:  # noqa: BLE001 - nie die Einblicke gefährden
        log.warning("GEA-Auswertung für %s gescheitert: %s", anlage_id, type(fehler).__name__)
        return None
