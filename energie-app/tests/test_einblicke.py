"""Einblicke und Jahresrückblick (energie/einblicke.py, VERTRAG-WOW.md): Rechenregeln, Endpunkte,
Cache-Zeiten und sparsames Nachladen (energie/cache.py), Demo-Anlage 2, Koordinaten, Einstellungen.

Rechenregeln mit erfundenen Tagesbilanzen (Tagesquelle), Endpunkte mit den Demo-Anlagen über eine
gemeinsame DemoDatenquelle (sie rechnet jeden vergangenen Tag nur einmal), Huawei-Abrufkosten mit
dem gefälschten Client aus test_huawei_datenquelle.py. Zeit fest: Mittwoch, 17.6.2026, 13:07 (Wien).
"""
import asyncio
import json
import re
import statistics
import subprocess
import sys
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import vertrag
from energie import config, einblicke
from energie.cache import (TTL_EINBLICKE, TTL_JAHR_LAUFEND, TTL_JAHR_VERGANGEN, TTL_VORLAEUFIG, DatenquelleMitCache,
                           Zwischenspeicher)
from energie.demo import DemoDatenquelle
from energie.huawei import datenquelle as hd
from energie.huawei.datenquelle import HuaweiDatenquelle
from energie.huawei.drossel import VERLAUF
from energie.main import erstelle_app
from energie.modelle import (Anlage, LiveWerte, Monatsverlauf, SpeicherPotenzial, Tagesbilanz, Tagesverlauf,
                             bilanz_berechnen, bilanz_summe)
from huawei_beispiele import ANLAGE as HUAWEI_ANLAGE
from huawei_beispiele import BASIS
from test_huawei_datenquelle import ANLAGE_2 as HUAWEI_ANLAGE_2
from test_huawei_datenquelle import FalscherClient, Szenario, juni_und_mai

WIEN = vertrag.WIEN
JETZT = datetime(2026, 6, 17, 13, 7, 30, tzinfo=WIEN)
HEUTE = JETZT.date()
MINUTE, STUNDE, TAG = 60, 3600, 86400
APP_ORDNER = Path(__file__).resolve().parent.parent
DEMO_QUELLE = DemoDatenquelle()      # Zeit aus config.jetzt (Fixture jetzt)
NOCH_GELADEN = "noch geladen"        # Teil von annahmen.hinweis, solange Monate fehlen
NBSP = "\N{NO-BREAK SPACE}"          # Tausendertrennzeichen wie Intl.NumberFormat('de-AT') in der App


# ------------------------------------------------------------------ Hilfen

class Zeit:
    """Fester Wiener Zeitpunkt zum Weiterstellen, für Tagesquelle und Zwischenspeicher."""

    def __init__(self, jetzt: datetime = JETZT) -> None:
        self.jetzt = jetzt

    def __call__(self) -> datetime:
        return self.jetzt

    def vor(self, **dauer: float) -> None:
        self.jetzt += timedelta(**dauer)


def anlage(id="a", kwp=10.0, speicher=None, wallbox=False, seit=date(2024, 1, 1)) -> Anlage:
    return Anlage(id=id, name=f"Anlage {id}", ort="Rankweil", leistung_kwp=kwp, speicher_kwh=speicher,
                  hat_wallbox=wallbox, inbetriebnahme=seit)


def bilanz(tag: date, pv=20.0, verbrauch=10.0, bezug=2.0, einspeisung=12.0) -> Tagesbilanz:
    return bilanz_berechnen(tag, pv, verbrauch, bezug, einspeisung)


def tage(von: date, bis: date, **werte) -> dict[date, Tagesbilanz]:
    """Gleiche Tagesbilanz für jeden Tag von `von` bis `bis` (einschließlich)."""
    return {von + timedelta(days=i): bilanz(von + timedelta(days=i), **werte) for i in range((bis - von).days + 1)}


def live(**werte) -> LiveWerte:
    standard = dict(zeitpunkt=JETZT, pv_kw=0.0, haus_kw=0.5, netz_bezug_kw=0.0, netz_einspeisung_kw=0.0,
                    speicher_laden_kw=0.0, speicher_entladen_kw=0.0, speicher_soc=None, wallbox_kw=None,
                    veraltet=False)
    return LiveWerte(**{**standard, **werte})


class Tagesquelle:
    """Datenquelle aus erfundenen Tagesbilanzen {anlage_id: {datum: Tagesbilanz}}; zählt die Abrufe.

    `warten`: Vormonate warten auf dieses Ereignis (langsame Huawei-Abrufe), `kaputt`: diese Monate
    scheitern, `fehler`: tag() und monat() scheitern immer. Live-Werte je Anlage, eine Exception
    dort lässt live() scheitern.
    """

    def __init__(self, anlagen, tage=None, live_werte=None, zeit=None) -> None:
        self.anlagen_liste = list(anlagen)
        self.tage = tage or {}
        self.live_werte = live_werte or {}
        self.zeit = zeit or Zeit()
        self.abrufe: list[tuple] = []
        self.warten: asyncio.Event | None = None
        self.kaputt: set[tuple[int, int]] = set()
        self.fehler: Exception | None = None
        self.laufend = self.hoechstens_zugleich = 0

    def _pruefen(self, anlage_id):
        if anlage_id not in {a.id for a in self.anlagen_liste}:
            raise KeyError(anlage_id)
        if self.fehler is not None:
            raise self.fehler

    async def anlagen(self):
        return list(self.anlagen_liste)

    async def live(self, anlage_id):
        self.abrufe.append(("live", anlage_id))
        werte = self.live_werte.get(anlage_id) or live()
        if isinstance(werte, Exception):
            raise werte
        return werte

    async def tag(self, anlage_id, datum):
        self.abrufe.append(("tag", anlage_id, datum))
        self._pruefen(anlage_id)
        leer = bilanz_berechnen(datum, 0, 0, 0, 0)
        return Tagesverlauf(datum=datum, punkte=[], bilanz=self.tage.get(anlage_id, {}).get(datum) or leer)

    async def monat(self, anlage_id, jahr, monat):
        self.abrufe.append(("monat", anlage_id, jahr, monat))
        self._pruefen(anlage_id)
        heute = self.zeit().date()
        self.laufend += 1
        self.hoechstens_zugleich = max(self.hoechstens_zugleich, self.laufend)
        try:
            await asyncio.sleep(0)
            if self.warten is not None and (jahr, monat) != (heute.year, heute.month):
                await self.warten.wait()
            if (jahr, monat) in self.kaputt:
                raise RuntimeError("Datenquelle gestört")
        finally:
            self.laufend -= 1
        liste = [b for d, b in sorted(self.tage.get(anlage_id, {}).items())
                 if (d.year, d.month) == (jahr, monat) and d <= heute]
        return Monatsverlauf(jahr=jahr, monat=monat, tage=liste, summe=bilanz_summe(date(jahr, monat, 1), liste))

    async def meldungen(self, anlage_id):
        return []

    def monatsabrufe(self, anlage_id="a") -> list[tuple[int, int]]:
        return [a[2:] for a in self.abrufe if a[0] == "monat" and a[1] == anlage_id]


def mit_cache(quelle: Tagesquelle, uhr=None, **optionen) -> DatenquelleMitCache:
    speicher = Zwischenspeicher(uhr=uhr) if uhr is not None else None
    return DatenquelleMitCache(quelle, speicher, jetzt=quelle.zeit, **optionen)


async def einblicke_fuer(a: Anlage, daten=None, live_werte=None, jetzt=JETZT):
    """Einblicke einer erfundenen Anlage (frischer Zwischenspeicher) samt der Datenquelle."""
    quelle = Tagesquelle([a], {a.id: daten or {}}, {a.id: live_werte}, Zeit(jetzt))
    cache = mit_cache(quelle)
    try:
        ergebnis = await cache.einblicke(a.id)
    finally:
        await cache.schliessen()
    vertrag.einblicke(ergebnis.model_dump(mode="json"))
    return ergebnis, quelle


def nach_id(liste) -> dict:
    return {eintrag.id: eintrag for eintrag in liste}


def anmelden(client, benutzer="demo", passwort="demo"):
    antwort = client.post("/api/login", json={"benutzer": benutzer, "passwort": passwort})
    assert antwort.status_code == 200, antwort.text


@pytest.fixture
def jetzt(feste_zeit):
    return feste_zeit(JETZT)


@pytest.fixture
def demo(jetzt, starten):
    """Laufende App im Demo-Betrieb, angemeldet als demo (sieht demo-1 und demo-2)."""
    app = erstelle_app(datenquelle=DEMO_QUELLE)
    app.state.quelle.zeitbudget = 60     # nie vorläufig, auch auf langsamen Rechnern
    client = starten(app=app)
    anmelden(client)
    return client


# ------------------------------------------------------------------ Vorteil, Annahmen, CO2

def test_vorteil_nach_vertrag(monkeypatch):
    tag = bilanz(HEUTE, pv=20, verbrauch=10, bezug=2, einspeisung=12)    # Eigenverbrauch 8 kWh
    assert einblicke.vorteil_eur([tag]) == pytest.approx(8 * 0.30 + 12 * 0.08)
    assert einblicke.vorteil_eur([]) == 0
    monkeypatch.setattr(config, "BEZUGSPREIS_EUR_KWH", 0.25)
    monkeypatch.setattr(config, "EINSPEISEVERGUETUNG_EUR_KWH", 0.10)
    assert einblicke.vorteil_eur([tag, tag]) == pytest.approx(2 * (8 * 0.25 + 12 * 0.10))


async def test_vorteil_und_co2_heute_monat_und_jahr():
    daten = tage(date(2025, 12, 1), HEUTE, pv=20, verbrauch=10, bezug=2, einspeisung=12)   # je Tag 3,36 €
    e, _ = await einblicke_fuer(anlage(seit=date(2025, 12, 1)), daten)
    tage_im_jahr = (HEUTE - date(2026, 1, 1)).days + 1                                     # 168
    assert e.datum == HEUTE
    assert e.vorteil_heute_eur == 3.36
    assert e.vorteil_monat_eur == pytest.approx(17 * 3.36)
    assert e.vorteil_jahr_eur == pytest.approx(tage_im_jahr * 3.36)                       # nur das Kalenderjahr
    assert e.co2_heute_kg == round(20 * 0.123, 1)
    assert e.co2_jahr_kg == round(tage_im_jahr * 20 * 0.123, 1)


def test_annahmen_nennen_beispielpreise_und_co2_quelle(monkeypatch):
    annahmen = einblicke.annahmen()
    vertrag.annahmen(annahmen.model_dump(mode="json"))
    assert (annahmen.bezugspreis_eur_kwh, annahmen.einspeiseverguetung_eur_kwh) == (0.30, 0.08)
    assert (annahmen.co2_kg_kwh, annahmen.co2_quelle) == (0.123, "Umweltbundesamt 2025")
    assert annahmen.hinweis == ("Geschätzt mit 30 ct Bezugspreis und 8 ct Einspeisevergütung je kWh "
                                "(Beispielwerte) und 123 g CO₂ je kWh Netzstrom (Umweltbundesamt 2025).")
    assert NOCH_GELADEN in einblicke.annahmen(vorlaeufig=True).hinweis
    # eigene Tarife: keine "Beispielwerte" mehr, Cent mit Komma
    monkeypatch.setattr(config, "BEZUGSPREIS_EUR_KWH", 0.285)
    monkeypatch.setattr(config, "EINSPEISEVERGUETUNG_EUR_KWH", 0.07)
    monkeypatch.setattr(config, "PREISE_SIND_BEISPIELWERTE", False)
    assert einblicke.annahmen().hinweis.startswith(
        "Geschätzt mit 28,5 ct Bezugspreis und 7 ct Einspeisevergütung je kWh und 123 g CO₂")


@pytest.mark.parametrize("wert, stellen, erwartet", [
    (1550, 0, f"1{NBSP}550"),
    (10136.5, 1, f"10{NBSP}136,5"),
    (999, 0, "999"),
    (1000.0, 0, f"1{NBSP}000"),
    (1234567.891, 2, f"1{NBSP}234{NBSP}567,89"),
    (7.0, 0, "7"),
    (0.0, 1, "0,0"),
    # gerundet wie Intl: kürzeste Dezimaldarstellung, …5 vom Nullpunkt weg (Python allein: "96", "1,1", "1,00")
    (96.5, 0, "97"),
    (1.15, 1, "1,2"),
    (1.005, 2, "1,01"),
    (float("nan"), 0, "–"),           # wie die App bei fehlenden Werten
    (float("inf"), 1, "–"),
])
def test_zahlen_in_texten_wie_intl_de_at_in_der_app(wert, stellen, erwartet):
    """Feinschliff 8 (VERTRAG-DESIGN.md): Texte vom Server schreiben Zahlen wie Intl.NumberFormat('de-AT') in
    der App, sonst steht dieselbe Zahl auf einem Bildschirm zweimal verschieden da: Tausender mit geschütztem
    Leerzeichen (U+00A0, bricht nicht um), Dezimalkomma, gleiche Rundung."""
    assert einblicke._zahl(wert, stellen) == erwartet


@pytest.mark.parametrize("wert, erwartet", [
    (36.0, "36"), (49.5, "49,5"), (14.4, "14,4"), (0.285 * 100, "28,5"), (0.07 * 100, "7"),
    (36.04, "36"), (36.96, "37"), (1000.0, f"1{NBSP}000"), (10136.46, f"10{NBSP}136,5"),
])
def test_kurz_mit_nachkommastelle_nur_wenn_noetig(wert, erwartet):
    """_kurz wie Intl mit maximumFractionDigits 1: eine Nachkommastelle nur, wenn sie gerundet nicht 0 ist."""
    assert einblicke._kurz(wert) == erwartet


@pytest.mark.parametrize("faktor, quelle", [(None, None), (0.0, "Umweltbundesamt 2025"), (0.2, None)])
async def test_ohne_belegten_co2_faktor_kein_co2(monkeypatch, faktor, quelle):
    monkeypatch.setattr(config, "CO2_KG_KWH", faktor)
    monkeypatch.setattr(config, "CO2_QUELLE", quelle)
    a = anlage(seit=date(2026, 1, 1))
    daten = tage(date(2026, 1, 1), HEUTE)
    e, _ = await einblicke_fuer(a, daten)
    assert e.co2_heute_kg is None and e.co2_jahr_kg is None
    assert e.annahmen.co2_kg_kwh is None and e.annahmen.co2_quelle is None
    assert "CO₂" not in e.annahmen.hinweis and "CO2" not in e.annahmen.hinweis
    cache = mit_cache(Tagesquelle([a], {"a": daten}))
    rueckblick = await cache.jahresrueckblick("a", 2026)
    assert rueckblick.co2_kg is None and rueckblick.annahmen.co2_kg_kwh is None
    await cache.schliessen()


# ------------------------------------------------------------------ Rekord, Zeitraum, Serie

async def test_rekord_ist_der_beste_tag_im_zeitraum_bei_gleichstand_der_fruehere():
    daten = tage(date(2024, 1, 1), HEUTE, pv=20)
    daten[date(2024, 6, 30)] = bilanz(date(2024, 6, 30), pv=99)    # vor dem Zeitraum (24 Monate: ab 1.7.2024)
    daten[date(2025, 5, 5)] = bilanz(date(2025, 5, 5), pv=70)
    daten[date(2025, 8, 8)] = bilanz(date(2025, 8, 8), pv=70)      # gleich gut, aber später
    e, _ = await einblicke_fuer(anlage(seit=date(2024, 1, 1)), daten)
    assert e.rekord_tag.datum == date(2025, 5, 5) and e.rekord_tag.pv_kwh == 70
    assert not e.heute_ist_rekord


async def test_heute_ist_rekord_erst_mit_genug_vergleichstagen():
    daten = tage(date(2026, 5, 1), HEUTE, pv=20)
    daten[HEUTE] = bilanz(HEUTE, pv=45)
    e, _ = await einblicke_fuer(anlage(seit=date(2026, 5, 1)), daten)
    assert e.heute_ist_rekord and e.rekord_tag.datum == HEUTE
    # erst seit fünf Tagen in Betrieb: bester Tag ja, aber noch kein "neuer Rekord"
    e, _ = await einblicke_fuer(anlage(seit=date(2026, 6, 12)), {d: b for d, b in daten.items() if d.day >= 12
                                                                    and d.month == 6})
    assert e.rekord_tag.datum == HEUTE and not e.heute_ist_rekord


async def test_zeitraum_hoechstens_24_monate_und_nie_vor_der_inbetriebnahme():
    _, quelle = await einblicke_fuer(anlage(seit=date(2020, 3, 1)), tage(date(2020, 3, 1), HEUTE))
    monate = sorted(set(quelle.monatsabrufe()))
    assert len(monate) == 24 and monate[0] == (2024, 7) and monate[-1] == (2026, 6)
    _, quelle = await einblicke_fuer(anlage(seit=date(2026, 3, 15)), tage(date(2026, 3, 15), HEUTE))
    assert sorted(set(quelle.monatsabrufe())) == [(2026, 3), (2026, 4), (2026, 5), (2026, 6)]
    # tag() nur für heute (vergangene Tage kommen aus den Monaten)
    assert [a[2] for a in quelle.abrufe if a[0] == "tag"] == [HEUTE]


async def test_serie_zaehlt_tage_bis_gestern_mit_mindestens_50_prozent_autarkie():
    gestern = HEUTE - timedelta(days=1)
    daten = tage(date(2026, 5, 1), HEUTE, verbrauch=10, bezug=8)                 # 20 % Autarkie
    daten[gestern] = bilanz(gestern, verbrauch=10, bezug=2)                          # 80 %
    daten[gestern - timedelta(days=1)] = bilanz(gestern - timedelta(days=1), verbrauch=10, bezug=5)      # genau 50 %
    daten[gestern - timedelta(days=2)] = bilanz(gestern - timedelta(days=2), verbrauch=10, bezug=5.01)   # knapp darunter
    daten[HEUTE] = bilanz(HEUTE, verbrauch=10, bezug=10)                             # heute zählt (noch) nicht
    e, _ = await einblicke_fuer(anlage(seit=date(2026, 5, 1)), daten)
    assert e.serie_tage == 2
    del daten[gestern - timedelta(days=1)]                                           # ein Tag ohne Daten beendet sie
    e, _ = await einblicke_fuer(anlage(seit=date(2026, 5, 1)), daten)
    assert e.serie_tage == 1


# ------------------------------------------------------------------ Abzeichen

async def test_abzeichen_mit_datum_und_fortschritt():
    seit = date(2026, 1, 1)
    daten = tage(seit, HEUTE, pv=10, verbrauch=10, bezug=2, einspeisung=2)          # 80 % Autarkie
    daten[date(2026, 1, 15)] = bilanz(date(2026, 1, 15), pv=25, verbrauch=10, bezug=2, einspeisung=17)
    daten[date(2026, 3, 3)] = bilanz(date(2026, 3, 3), pv=10, verbrauch=10, bezug=0.5, einspeisung=2)   # 95 %
    e, _ = await einblicke_fuer(anlage(kwp=10, seit=seit), daten)
    abzeichen = nach_id(e.abzeichen)
    assert 6 <= len(abzeichen) <= 8
    erreicht = {i: (a.erreicht_am, a.fortschritt) for i, a in abzeichen.items() if a.erreicht}
    assert erreicht == {
        "erste_mwh": (date(2026, 4, 9), 1.0),            # 14 × 10 + 25 + 83 × 10 kWh
        "winterheld": (date(2026, 1, 15), 1.0),          # 25 kWh ≥ 2 kWh je kWp im Jänner
        "autarkie_tag": (date(2026, 3, 3), 1.0),
        "serie_7": (date(2026, 1, 7), 1.0),
        "eigenverbrauch_monat": (date(2026, 1, 31), 1.0),
    }
    offen = {i: a.fortschritt for i, a in abzeichen.items() if not a.erreicht}
    assert offen == {
        "zehn_mwh": 0.17,                                # 1.695 von 10.000 kWh
        "sonnenkoenig": 0.5,                             # bester Tag 25 von 50 kWh
        "ein_jahr": 0.46,                                # 167 von 365 Tagen
    }
    assert e.serie_tage == 167
    assert "50 kWh" in abzeichen["sonnenkoenig"].text and "20 kWh" in abzeichen["winterheld"].text


async def test_abzeichen_ohne_bekanntes_erstes_mal_ohne_datum():
    """Anlage älter als der Zeitraum (24 Monate): erreicht ja, aber wann zum ersten Mal, ist unbekannt."""
    seit = date(2023, 1, 1)
    e, _ = await einblicke_fuer(anlage(kwp=10, seit=seit), tage(seit, HEUTE, pv=10, verbrauch=10, bezug=2,
                                                                einspeisung=2))
    abzeichen = nach_id(e.abzeichen)
    assert abzeichen["erste_mwh"].erreicht and abzeichen["erste_mwh"].erreicht_am is None
    assert abzeichen["ein_jahr"].erreicht_am == date(2024, 1, 1)


async def test_abzeichen_ohne_daten_und_ohne_leistung_ohne_division_durch_null():
    e, _ = await einblicke_fuer(anlage(kwp=0, seit=HEUTE), {})
    assert all(not a.erreicht and 0 <= a.fortschritt < 1 for a in e.abzeichen)
    assert e.rekord_tag is None and e.serie_tage == 0 and e.speicher_potenzial is None
    assert e.vorteil_heute_eur == e.vorteil_jahr_eur == 0
    # Inbetriebnahme erst morgen: nichts zu zeigen, aber kein Fehler
    e, _ = await einblicke_fuer(anlage(seit=HEUTE + timedelta(days=1)), {})
    assert e.rekord_tag is None and all(not a.erreicht for a in e.abzeichen)


async def test_meilensteine_sachlich_benannt_ids_und_icons_bleiben():
    """Design-Runde: sachliche Titel (in der App „Meilensteine“). IDs und Icons bleiben gleich, denn die App
    merkt sich gesehene Meilensteine je ID (localStorage, „Neu“-Markierung)."""
    seit = date(2026, 1, 1)
    e, _ = await einblicke_fuer(anlage(kwp=10, seit=seit), tage(seit, HEUTE, pv=10, verbrauch=10, bezug=2,
                                                                einspeisung=2))
    assert [(a.id, a.icon, a.titel) for a in e.abzeichen] == [
        ("erste_mwh", "blitz", "Erste Megawattstunde"),
        ("zehn_mwh", "stern", "Zehn Megawattstunden"),
        ("sonnenkoenig", "krone", "Spitzentag"),
        ("winterheld", "schneeflocke", "Starker Wintertag"),
        ("autarkie_tag", "haus", "Autarker Tag"),
        ("serie_7", "flamme", "7-Tage-Serie"),
        ("eigenverbrauch_monat", "blatt", "Überwiegend autarker Monat"),
        ("ein_jahr", "sonne", "Ein Jahr in Betrieb"),
    ]
    texte = {a.id: a.text for a in e.abzeichen}
    assert texte == {
        "erste_mwh": f"1{NBSP}000 kWh Sonnenstrom erzeugt.",
        "zehn_mwh": f"10{NBSP}000 kWh Sonnenstrom erzeugt.",
        "sonnenkoenig": "An einem Tag mindestens 50 kWh erzeugt (5 kWh je kWp).",
        "winterheld": "An einem Tag im Dezember oder Jänner mindestens 20 kWh erzeugt (2 kWh je kWp).",
        "autarkie_tag": "An einem Tag mindestens 90 % selbst versorgt.",
        "serie_7": "7 Tage in Folge mindestens 50 % selbst versorgt.",
        "eigenverbrauch_monat": "Einen Kalendermonat lang mindestens 50 % selbst versorgt.",
        "ein_jahr": "Ein Jahr seit der Inbetriebnahme.",
    }


def test_texte_sachlich_in_sie_form_ohne_ausrufezeichen_und_emojis(monkeypatch):
    """Alle Texte, die die App anzeigt (Meilensteine, Tipps, Annahmen): sachlich, Sie-Form, keine
    Ausrufezeichen, keine Emojis oder Bildsymbole; Schätzungen heißen „ca.“ bzw. „geschätzt“."""
    monkeypatch.setattr(config, "NACHBARSTROM_URL", "https://example.org/nachbarstrom")
    seit = date(2025, 1, 1)
    alle = list(tage(seit, HEUTE, pv=30, verbrauch=10, bezug=4, einspeisung=20).values())
    potenzial = einblicke.speicher_potenzial(anlage(kwp=10, seit=seit), alle, HEUTE)
    alle_tipps = [
        *tipps(anlage(wallbox=True), live(pv_kw=6, netz_einspeisung_kw=3, wallbox_kw=0.0), False, alle, potenzial),
        *tipps(anlage(), live(pv_kw=6, netz_einspeisung_kw=3)),
        *tipps(anlage(speicher=10), live(pv_kw=6, netz_einspeisung_kw=2, speicher_soc=98)),
        *tipps(anlage(speicher=10), live(pv_kw=0, speicher_entladen_kw=0.8, speicher_soc=60)),
    ]
    assert {t.art for t in alle_tipps} == {"jetzt_verbrauchen", "speicher_voll", "speicher_abends",
                                           "speicher_nachruesten", "nachbarstrom"}
    texte = [einblicke.annahmen().hinweis, einblicke.annahmen(vorlaeufig=True).hinweis]
    for a in einblicke.abzeichen(anlage(kwp=10, seit=seit), alle, HEUTE, 3, True):
        texte += [a.titel, a.text]
    for t in alle_tipps:
        texte += [t.titel, t.text, *([t.link_text] if t.link_text else [])]
    for text in texte:
        assert text and text == text.strip(), repr(text)
        assert "!" not in text, f"Ausrufezeichen: {text!r}"
        assert not any(unicodedata.category(z) in ("So", "Sk") for z in text), f"Symbol oder Emoji: {text!r}"
        assert not re.search(r"\b(du|dich|dir|dein\w*|euch|euer\w*)\b", text, re.IGNORECASE), f"Du-Form: {text!r}"
        assert "Abzeichen" not in text, f"in der App heißen sie Meilensteine: {text!r}"
        # Zahlen wie in der App (Feinschliff 8): weder Punkt noch gewöhnliches Leerzeichen in einer Zahl
        assert not re.search(r"\d\.\d|\d \d", text), f"Zahl nicht wie Intl de-AT: {text!r}"
    # Schätzung (Feinschliff 5): „geschätzt“ einmal für den ganzen Satz statt „ca.“ vor jeder Zahl;
    # „ca.“ nur vor der vorgeschlagenen Speichergröße
    nachruesten = nach_id(alle_tipps)["speicher_nachruesten"].text
    assert nachruesten.count("geschätzt") == 1 and nachruesten.count("ca.") == 1, nachruesten
    assert "ca. 10 kWh" in nachruesten and f"geschätzt 1{NBSP}460 kWh" in nachruesten and "321 €" in nachruesten


# ------------------------------------------------------------------ Speicher-Potenzial

def test_vorgeschlagene_speichergroesse_aus_der_leistung():
    groessen = [einblicke.vorgeschlagene_speichergroesse(k) for k in (0, 3.0, 7.2, 7.5, 9.9, 14.4, 30)]
    assert groessen == [5, 5, 7, 8, 10, 14, 15]


async def test_speicher_potenzial_formel():
    seit = date(2026, 5, 8)                                              # 40 abgeschlossene Tage bis gestern
    daten = tage(seit, HEUTE, pv=15, verbrauch=10, bezug=4, einspeisung=3)
    e, _ = await einblicke_fuer(anlage(kwp=7.2, seit=seit), daten)
    potenzial = e.speicher_potenzial
    assert potenzial.groesse_kwh == 7 and potenzial.zeitraum_tage == 40
    # je Tag min(3 × 0,9; 4; 7 × 0,9) = 2,7 kWh, aufs Jahr 2,7 × 365 = 985,5 → 990 (auf 10 kWh gerundet)
    assert potenzial.mehr_eigenverbrauch_kwh_jahr == 990
    assert potenzial.ersparnis_eur_jahr == pytest.approx(990 * (0.30 - 0.08))
    assert potenzial.autarkie_vorher_prozent == 60.0
    assert potenzial.autarkie_nachher_prozent == pytest.approx((400 - 160 + 108) / 400 * 100)
    tipp = nach_id(e.tipps)["speicher_nachruesten"]
    assert "7 kWh" in tipp.text and "990 kWh" in tipp.text and "218 €" in tipp.text and tipp.link is None


async def test_speicher_potenzial_nur_ohne_speicher_und_mit_genug_tagen():
    seit = date(2026, 5, 8)
    daten = tage(seit, HEUTE, pv=15, verbrauch=10, bezug=4, einspeisung=3)
    for a, live_werte in ((anlage(kwp=7.2, speicher=10, seit=seit), None),        # Speicher bekannt
                          (anlage(kwp=7.2, seit=seit), live(speicher_soc=55.0)),   # Huawei: Größe fehlt, SoC verrät ihn
                          (anlage(kwp=7.2, seit=seit), RuntimeError("weg"))):      # ohne Live-Werte: unklar
        e, _ = await einblicke_fuer(a, daten, live_werte)
        assert e.speicher_potenzial is None and "speicher_nachruesten" not in nach_id(e.tipps)
    kurz = {d: b for d, b in daten.items() if d >= date(2026, 6, 1)}                    # 16 Tage: zu wenig
    e, _ = await einblicke_fuer(anlage(kwp=7.2, seit=date(2026, 6, 1)), kurz)
    assert e.speicher_potenzial is None


async def test_speicher_potenzial_der_demo_2_plausibel(jetzt):
    anlagen = nach_id(await DEMO_QUELLE.anlagen())
    seit = HEUTE - timedelta(days=365)
    letzte = []
    for jahr, monat in [(2025, m) for m in range(6, 13)] + [(2026, m) for m in range(1, 7)]:
        letzte += [t for t in (await DEMO_QUELLE.monat("demo-2", jahr, monat)).tage if seit <= t.datum < HEUTE]
    assert len(letzte) == 365
    assert einblicke.speicher_potenzial(anlagen["demo-1"], letzte, HEUTE) is None      # hat einen Speicher
    potenzial = einblicke.speicher_potenzial(anlagen["demo-2"], letzte, HEUTE)
    vertrag.speicher_potenzial(potenzial.model_dump(mode="json"))
    einspeisung = sum(t.einspeisung_kwh for t in letzte)
    bezug = sum(t.netz_bezug_kwh for t in letzte)
    assert potenzial.groesse_kwh == 7                                                  # 7,2 kWp
    assert 0 < potenzial.mehr_eigenverbrauch_kwh_jahr <= min(0.9 * einspeisung, bezug) + 5
    assert potenzial.mehr_eigenverbrauch_kwh_jahr <= 365 * 0.9 * potenzial.groesse_kwh
    # üblich für einen Heimspeicher dieser Größe: rund 15 bis 40 Prozentpunkte mehr Autarkie
    assert 15 <= potenzial.autarkie_nachher_prozent - potenzial.autarkie_vorher_prozent <= 40
    assert potenzial.ersparnis_eur_jahr == pytest.approx(potenzial.mehr_eigenverbrauch_kwh_jahr * 0.22)


# ------------------------------------------------------------------ Tipps

def tipps(a, live_werte, hat_speicher=None, alle=(), potenzial=None):
    hat_speicher = bool(a.speicher_kwh) if hat_speicher is None else hat_speicher
    ergebnis = einblicke.tipps(a, live_werte, hat_speicher, list(alle), HEUTE, potenzial)
    for i, tipp in enumerate(ergebnis):
        vertrag.tipp(tipp.model_dump(mode="json"), f"tipps[{i}]")
    return ergebnis


def test_tipp_jetzt_verbrauchen_bei_ueberschuss():
    ueberschuss = tipps(anlage(), live(pv_kw=4, netz_einspeisung_kw=2.5))
    assert [t.art for t in ueberschuss] == ["jetzt_verbrauchen"]
    assert "2,5 kW" in ueberschuss[0].text and "Auto" not in ueberschuss[0].text
    mit_wallbox = anlage(wallbox=True)
    assert "Auto" in tipps(mit_wallbox, live(pv_kw=4, netz_einspeisung_kw=2.5, wallbox_kw=0.0))[0].text
    assert "Auto" not in tipps(mit_wallbox, live(pv_kw=8, netz_einspeisung_kw=2.5, wallbox_kw=3.7))[0].text
    assert tipps(anlage(), live(pv_kw=1, netz_einspeisung_kw=0.5)) == []               # zu wenig übrig


def test_tipps_zum_speicher_und_nur_mit_aktuellen_live_werten():
    a = anlage(speicher=10)
    voll = tipps(a, live(pv_kw=6, netz_einspeisung_kw=1.2, speicher_soc=97))
    assert [t.art for t in voll] == ["speicher_voll"] and "97 %" in voll[0].text
    abends = tipps(a, live(pv_kw=0, haus_kw=0.9, speicher_entladen_kw=0.8, speicher_soc=60))
    assert [t.art for t in abends] == ["speicher_abends"] and "0,8 kW" in abends[0].text
    assert tipps(anlage(), live(pv_kw=0, speicher_entladen_kw=0.8)) == []              # ohne Speicher nicht
    assert tipps(a, live(pv_kw=6, netz_einspeisung_kw=3, speicher_soc=100, veraltet=True)) == []
    assert tipps(a, None) == []


def test_tipp_nachbarstrom_nur_mit_adresse_und_viel_einspeisung(monkeypatch):
    letzte_30 = tage(HEUTE - timedelta(days=30), HEUTE - timedelta(days=1), einspeisung=4.0).values()   # 120 kWh
    assert tipps(anlage(), None, alle=letzte_30) == []                                  # ohne NACHBARSTROM_URL
    monkeypatch.setattr(config, "NACHBARSTROM_URL", "https://example.org/nachbarstrom")
    nachbarstrom = tipps(anlage(), None, alle=letzte_30)
    assert [t.art for t in nachbarstrom] == ["nachbarstrom"] and "120 kWh" in nachbarstrom[0].text
    assert nachbarstrom[0].link == "https://example.org/nachbarstrom" and nachbarstrom[0].link_text
    wenig = tage(HEUTE - timedelta(days=30), HEUTE - timedelta(days=1), einspeisung=3.0).values()        # 90 kWh
    assert tipps(anlage(), None, alle=wenig) == []


def test_hoechstens_drei_tipps_wichtigster_zuerst(monkeypatch):
    monkeypatch.setattr(config, "NACHBARSTROM_URL", "https://example.org/nachbarstrom")
    potenzial = SpeicherPotenzial(groesse_kwh=7, zeitraum_tage=365, mehr_eigenverbrauch_kwh_jahr=1500,
                                  ersparnis_eur_jahr=330, autarkie_vorher_prozent=35, autarkie_nachher_prozent=65)
    viel = tage(HEUTE - timedelta(days=30), HEUTE - timedelta(days=1), einspeisung=10.0).values()
    alles = tipps(anlage(speicher=10), live(pv_kw=0.1, netz_einspeisung_kw=0.5, speicher_entladen_kw=0.5,
                                           speicher_soc=98), True, viel, potenzial)
    assert [t.art for t in alles] == ["speicher_voll", "speicher_abends", "speicher_nachruesten"]
    klein = potenzial.model_copy(update={"ersparnis_eur_jahr": 20.0})                     # lohnt kaum: kein Tipp
    assert [t.art for t in tipps(anlage(), None, False, (), klein)] == []


async def test_ohne_live_werte_trotzdem_einblicke_nur_ohne_tipps():
    seit = date(2026, 5, 1)
    e, _ = await einblicke_fuer(anlage(seit=seit), tage(seit, HEUTE), RuntimeError("Huawei weg"))
    assert e.tipps == [] and e.rekord_tag is not None


async def test_ohne_live_werte_nur_kurz_gespeichert_dann_mit_speicher_hinweis(uhr):
    """Kamen die Live-Werte nicht rechtzeitig (kalter Start, Huawei langsam), fehlen Tipps und der
    Speicher-Hinweis. Das gilt dann nur kurz (TTL_VORLAEUFIG), nicht für TTL_EINBLICKE."""
    seit = date(2026, 5, 8)
    daten = tage(seit, HEUTE, pv=15, verbrauch=10, bezug=4, einspeisung=3)
    quelle = Tagesquelle([anlage(kwp=7.2, seit=seit)], {"a": daten}, {"a": RuntimeError("Huawei langsam")})
    cache = mit_cache(quelle, uhr)
    ohne = await cache.einblicke("a")
    assert ohne.speicher_potenzial is None and ohne.tipps == []
    assert NOCH_GELADEN not in ohne.annahmen.hinweis           # die Monate sind vollständig
    quelle.live_werte["a"] = live()
    uhr.vor(TTL_VORLAEUFIG - 1)
    assert (await cache.einblicke("a")).speicher_potenzial is None   # noch gespeichert ...
    uhr.vor(2)                                                         # ... aber nur kurz
    mit = await cache.einblicke("a")
    assert mit.speicher_potenzial is not None and "speicher_nachruesten" in nach_id(mit.tipps)
    uhr.vor(TTL_VORLAEUFIG + 1)                                        # mit Live-Werten wieder TTL_EINBLICKE
    quelle.live_werte["a"] = RuntimeError("weg")
    assert (await cache.einblicke("a")).speicher_potenzial is not None
    await cache.schliessen()


# ------------------------------------------------------------------ Jahresrückblick (Regeln)

async def test_jahresrueckblick_regeln():
    seit = date(2024, 1, 1)
    daten = tage(seit, HEUTE, pv=10, verbrauch=10, bezug=4, einspeisung=4)
    daten[date(2026, 3, 3)] = bilanz(date(2026, 3, 3), pv=40, verbrauch=10, bezug=4, einspeisung=34)
    daten[date(2026, 2, 2)] = bilanz(date(2026, 2, 2), pv=10, verbrauch=10, bezug=0.5, einspeisung=4)
    cache = mit_cache(Tagesquelle([anlage(seit=seit)], {"a": daten}))
    laufend = await cache.jahresrueckblick("a", 2026)
    vertrag.jahresrueckblick(laufend.model_dump(mode="json"))
    assert laufend.bis == HEUTE and laufend.tage_mit_daten == 168 and len(laufend.monate) == 6
    assert laufend.bester_tag.datum == date(2026, 3, 3) and laufend.bester_monat.datum == date(2026, 3, 1)
    assert laufend.autarkster_tag.datum == date(2026, 2, 2)
    dieses_jahr = [b for d, b in daten.items() if d.year == 2026]
    assert laufend.vorteil_eur == round(einblicke.vorteil_eur(dieses_jahr), 2)
    assert laufend.co2_kg == round(sum(t.pv_kwh for t in dieses_jahr) * 0.123, 1)
    assert laufend.vorjahr_pv_kwh == 3650.0                                    # 2025 ganz: 365 × 10 kWh
    # Tagesreihe: ein Wert je Kalendertag vom 1.1. bis heute
    assert len(laufend.tage) == 168 and laufend.tage[(date(2026, 3, 3) - date(2026, 1, 1)).days] == 40.0
    assert sorted(set(laufend.tage)) == [10.0, 40.0] and laufend.tage.count(40.0) == 1
    vergangen = await cache.jahresrueckblick("a", 2025)
    vertrag.jahresrueckblick(vergangen.model_dump(mode="json"))
    assert vergangen.bis == date(2025, 12, 31) and vergangen.tage_mit_daten == 365
    assert vergangen.vorjahr_pv_kwh == 3660.0                                  # 2024: Schaltjahr
    assert vergangen.tage == [10.0] * 365
    schaltjahr = await cache.jahresrueckblick("a", 2024)
    vertrag.jahresrueckblick(schaltjahr.model_dump(mode="json"))
    assert len(schaltjahr.tage) == 366 and schaltjahr.tage[31 + 28] == 10.0     # mit dem 29. Februar
    await cache.schliessen()


async def test_jahresrueckblick_tage_ein_wert_je_kalendertag():
    """tage (Design-Runde): PV-Ertrag je Kalendertag vom 1.1. bis `bis` aus denselben Tagesbilanzen wie die
    Summen; None für Tage ohne Daten (vor der Inbetriebnahme oder fehlend), 0 kWh bleibt 0, 2 Nachkommastellen."""
    seit = date(2026, 3, 10)
    daten = tage(date(2026, 3, 1), HEUTE, pv=10, einspeisung=4)                   # Messwerte schon vor dem 10.3.
    daten[date(2026, 4, 1)] = bilanz(date(2026, 4, 1), pv=12.3456, einspeisung=4)
    daten[date(2026, 4, 2)] = bilanz(date(2026, 4, 2), pv=0.004, verbrauch=10, bezug=10, einspeisung=0)
    daten[date(2026, 4, 3)] = bilanz(date(2026, 4, 3), pv=0, verbrauch=10, bezug=10, einspeisung=0)   # Schnee
    del daten[date(2026, 5, 5)]                                                    # Datenlücke
    daten[HEUTE] = bilanz(HEUTE, pv=7.891, einspeisung=1)                          # heute bis 13:07
    cache = mit_cache(Tagesquelle([anlage(seit=seit)], {"a": daten}))
    try:
        r = await cache.jahresrueckblick("a", 2026)
    finally:
        await cache.schliessen()
    vertrag.jahresrueckblick(r.model_dump(mode="json"))
    erster = date(2026, 1, 1)
    kalender = [erster + timedelta(days=i) for i in range((HEUTE - erster).days + 1)]
    assert len(r.tage) == len(kalender) == 168
    je_tag = dict(zip(kalender, r.tage, strict=True))
    assert all(je_tag[d] is None for d in kalender if d < seit)                    # Probelauf zählt nicht
    assert je_tag[date(2026, 5, 5)] is None
    assert [je_tag[date(2026, 4, tag)] for tag in (1, 2, 3)] == [12.35, 0.0, 0.0]
    assert r.tage[-1] == je_tag[HEUTE] == 7.89                                     # laufendes Jahr: heute bisher
    assert r.tage == [round(daten[d].pv_kwh, 2) if d >= seit and d in daten else None for d in kalender]
    assert sum(w is not None for w in r.tage) == r.tage_mit_daten == 99            # 100 Tage in Betrieb, einer fehlt
    assert r.bester_tag.datum == date(2026, 4, 1)


async def test_vorjahr_nur_wenn_es_vollstaendig_vorliegt():
    daten = tage(date(2024, 1, 1), HEUTE)
    for i in range(20):                                                        # 20 Tage Lücke 2025: unter 95 %
        del daten[date(2025, 3, 1) + timedelta(days=i)]
    cache = mit_cache(Tagesquelle([anlage(seit=date(2024, 1, 1))], {"a": daten}))
    assert (await cache.jahresrueckblick("a", 2026)).vorjahr_pv_kwh is None
    spaet = mit_cache(Tagesquelle([anlage(seit=date(2025, 2, 1))], {"a": tage(date(2025, 2, 1), HEUTE)}))
    assert (await spaet.jahresrueckblick("a", 2026)).vorjahr_pv_kwh is None    # 2025 erst ab Februar
    await cache.schliessen()
    await spaet.schliessen()


# ------------------------------------------------------------------ Zwischenspeicher und Nachladen

@pytest.fixture
def berechnungen(monkeypatch):
    """Zählt, wie oft Einblicke und Jahresrückblick wirklich berechnet werden."""
    zaehler = {"einblicke": 0, "jahr": 0}
    echt_einblicke, echt_jahr = einblicke.einblicke_berechnen, einblicke.jahresrueckblick_berechnen

    async def einblicke_zaehlen(*argumente):
        zaehler["einblicke"] += 1
        return await echt_einblicke(*argumente)

    async def jahr_zaehlen(*argumente):
        zaehler["jahr"] += 1
        return await echt_jahr(*argumente)

    monkeypatch.setattr(einblicke, "einblicke_berechnen", einblicke_zaehlen)
    monkeypatch.setattr(einblicke, "jahresrueckblick_berechnen", jahr_zaehlen)
    return zaehler


async def test_cache_zeiten_laut_vertrag(uhr, berechnungen):
    assert (TTL_EINBLICKE, TTL_JAHR_LAUFEND, TTL_JAHR_VERGANGEN) == (10 * MINUTE, STUNDE, 24 * STUNDE)
    cache = mit_cache(Tagesquelle([anlage(seit=date(2025, 1, 1))], {"a": tage(date(2025, 1, 1), HEUTE)}), uhr)
    for aufruf, art, ttl in ((lambda: cache.einblicke("a"), "einblicke", TTL_EINBLICKE),
                             (lambda: cache.jahresrueckblick("a", 2026), "jahr", TTL_JAHR_LAUFEND),
                             (lambda: cache.jahresrueckblick("a", 2025), "jahr", TTL_JAHR_VERGANGEN)):
        vorher = berechnungen[art]
        await aufruf()
        uhr.vor(ttl - 1)
        await aufruf()
        assert berechnungen[art] == vorher + 1, f"{art}: vor Ablauf neu berechnet"
        uhr.vor(2)
        await aufruf()
        assert berechnungen[art] == vorher + 2, f"{art}: nach Ablauf nicht neu berechnet"
    await cache.schliessen()


async def test_gleichzeitige_anfragen_teilen_eine_berechnung(uhr, berechnungen):
    quelle = Tagesquelle([anlage(seit=date(2025, 1, 1))], {"a": tage(date(2025, 1, 1), HEUTE)})
    cache = mit_cache(quelle, uhr)
    ergebnisse = await asyncio.gather(*[cache.einblicke("a") for _ in range(5)],
                                      *[cache.jahresrueckblick("a", 2026) for _ in range(3)])
    assert berechnungen == {"einblicke": 1, "jahr": 1}
    assert all(e == ergebnisse[0] for e in ergebnisse[:5]) and all(j == ergebnisse[5] for j in ergebnisse[5:])
    assert len(quelle.monatsabrufe()) == len(set(quelle.monatsabrufe())), "ein Monat mehrfach abgerufen"
    await cache.schliessen()


async def test_vorlaeufig_solange_monate_fehlen_und_nur_kurz_gespeichert(uhr, hintergrund):
    quelle = Tagesquelle([anlage(seit=date(2025, 1, 1))], {"a": tage(date(2025, 1, 1), HEUTE)})
    quelle.warten = asyncio.Event()                       # Vormonate kommen erst später (Huawei-Drossel)
    cache = mit_cache(quelle, uhr, zeitbudget=0.05)
    vorlaeufig = await cache.einblicke("a")
    vertrag.einblicke(vorlaeufig.model_dump(mode="json"))
    assert NOCH_GELADEN in vorlaeufig.annahmen.hinweis and not vorlaeufig.heute_ist_rekord
    with pytest.raises(einblicke.VerlaufUnvollstaendig):  # in der App 503
        await cache.jahresrueckblick("a", 2026)
    quelle.warten.set()
    await hintergrund()
    assert NOCH_GELADEN in (await cache.einblicke("a")).annahmen.hinweis      # noch gespeichert ...
    uhr.vor(TTL_VORLAEUFIG + 1)                                                  # ... aber nur kurz
    assert NOCH_GELADEN not in (await cache.einblicke("a")).annahmen.hinweis
    assert (await cache.jahresrueckblick("a", 2026)).tage_mit_daten == 168
    await cache.schliessen()


async def test_monate_nacheinander_und_abgeschlossene_aus_dem_archiv(uhr):
    quelle = Tagesquelle([anlage(seit=date(2024, 1, 1))], {"a": tage(date(2024, 1, 1), HEUTE)})
    cache = mit_cache(quelle, uhr)
    await cache.einblicke("a")
    assert quelle.hoechstens_zugleich == 1                 # nie mehrere Monate zugleich
    assert len(quelle.monatsabrufe()) == 24
    assert len(cache.archiv) == 23                         # alle Vormonate abgeschlossen (Mai: seit 8.6.)
    assert all(isinstance(wert, bytes) for _, wert in cache.archiv._eintraege.values())    # gepackt
    uhr.vor(2 * STUNDE)                                    # 1-h-Speicher abgelaufen, Archiv nicht
    await cache.einblicke("a")
    assert quelle.monatsabrufe()[24:] == [(2026, 6)]       # nur der laufende Monat neu
    await cache.schliessen()


async def test_tagesgrenze_fuer_vormonate_und_ein_abruf_fuer_alle_anlagen(uhr, hintergrund):
    a, b = anlage("a", seit=date(2024, 1, 1)), anlage("b", seit=date(2025, 9, 1))
    quelle = Tagesquelle([a, b], {"a": tage(date(2024, 1, 1), HEUTE), "b": tage(date(2025, 9, 1), HEUTE)})
    cache = mit_cache(quelle, uhr, monate_je_tag=4)
    erste = await cache.einblicke("a")
    await hintergrund()
    assert NOCH_GELADEN in erste.annahmen.hinweis
    assert quelle.monatsabrufe("a") == [(2026, 6), (2026, 5), (2026, 4), (2026, 3), (2026, 2)]   # neueste zuerst
    assert sorted(quelle.monatsabrufe("b")) == [(2026, 2), (2026, 3), (2026, 4), (2026, 5)]       # gleich mit
    vorher = len(quelle.abrufe)
    await cache.einblicke("b")                             # Vormonate aus dem Archiv, Tagesgrenze erreicht
    await hintergrund()
    assert [x for x in quelle.abrufe[vorher:] if x[0] == "monat"] == [("monat", "b", 2026, 6)]
    uhr.vor(TAG + MINUTE)                                  # am nächsten Tag die nächsten vier
    await cache.einblicke("a")
    await hintergrund()
    assert [m for m in quelle.monatsabrufe("a") if m != (2026, 6)][4:] == [(2026, 1), (2025, 12), (2025, 11),
                                                                           (2025, 10)]
    await cache.schliessen()


async def test_gestoerter_monat_beendet_das_nachladen_der_naechste_aufruf_versucht_es_wieder(uhr, hintergrund):
    quelle = Tagesquelle([anlage(seit=date(2025, 1, 1))], {"a": tage(date(2025, 1, 1), HEUTE)})
    quelle.kaputt = {(2026, 4)}
    cache = mit_cache(quelle, uhr)
    assert NOCH_GELADEN in (await cache.einblicke("a")).annahmen.hinweis
    await hintergrund()
    assert (2026, 3) not in quelle.monatsabrufe()          # nach dem Fehler nichts weiter probiert
    quelle.kaputt.clear()
    uhr.vor(TTL_VORLAEUFIG + 1)
    assert NOCH_GELADEN not in (await cache.einblicke("a")).annahmen.hinweis
    await cache.schliessen()


async def test_schliessen_beendet_das_nachladen_im_hintergrund(uhr):
    quelle = Tagesquelle([anlage(seit=date(2025, 1, 1))], {"a": tage(date(2025, 1, 1), HEUTE)})
    quelle.warten = asyncio.Event()
    cache = mit_cache(quelle, uhr, zeitbudget=0.01)
    await cache.einblicke("a")
    assert any(not a.done() for a in asyncio.all_tasks() if a is not asyncio.current_task())
    await cache.schliessen()
    assert all(a.done() for a in asyncio.all_tasks() if a is not asyncio.current_task())


# ------------------------------------------------------------------ Endpunkte (Demo)

def test_einblicke_endpunkt_fuer_beide_demo_anlagen(demo):
    antwort = demo.get("/api/anlagen/demo-1/einblicke")
    assert antwort.status_code == 200
    eins = antwort.json()
    vertrag.einblicke(eins)
    assert eins["datum"] == "2026-06-17" and NOCH_GELADEN not in eins["annahmen"]["hinweis"]
    # Gemeinschaft (B1): Chronik der Stufen (stufe_…, abschluss_…) steht hinter den festen Abzeichen
    assert 6 <= len([a for a in eins["abzeichen"] if not a["id"].startswith(("stufe_", "abschluss_"))]) <= 8
    assert eins["speicher_potenzial"] is None and "speicher_nachruesten" not in [t["art"] for t in eins["tipps"]]
    assert eins["rekord_tag"] is not None and eins["vorteil_jahr_eur"] > 0
    zwei = demo.get("/api/anlagen/demo-2/einblicke").json()
    vertrag.einblicke(zwei)
    assert zwei["speicher_potenzial"]["groesse_kwh"] == 7 and zwei["speicher_potenzial"]["zeitraum_tage"] == 365
    assert "speicher_nachruesten" in [t["art"] for t in zwei["tipps"]]
    assert eins["annahmen"] == zwei["annahmen"] and eins["annahmen"]["co2_quelle"] == "Umweltbundesamt 2025"


def test_jahr_endpunkt_nach_vertrag(demo):
    laufend = demo.get("/api/anlagen/demo-1/jahr").json()                 # Standard: laufendes Jahr
    vertrag.jahresrueckblick(laufend)
    assert (laufend["jahr"], laufend["bis"], laufend["tage_mit_daten"]) == (2026, "2026-06-17", 168)
    assert len(laufend["monate"]) == 6 and laufend["vorjahr_pv_kwh"] is None    # 2025 erst ab 23.4. in Betrieb
    vorjahr = demo.get("/api/anlagen/demo-1/jahr", params={"jahr": 2025}).json()
    vertrag.jahresrueckblick(vorjahr)
    assert vorjahr["bis"] == "2025-12-31" and vorjahr["tage_mit_daten"] == 253
    assert vorjahr["monate"][0]["datum"] == "2025-04-01"
    zwei = demo.get("/api/anlagen/demo-2/jahr").json()
    zwei_2025 = demo.get("/api/anlagen/demo-2/jahr", params={"jahr": 2025}).json()
    vertrag.jahresrueckblick(zwei)
    assert zwei["vorjahr_pv_kwh"] == pytest.approx(zwei_2025["summe"]["pv_kwh"], abs=0.05)


def _pv_laut_monatsansicht(client, anlage_id: str, jahr: int, bis: date, seit: date) -> dict[date, float]:
    """PV-Ertrag je Tag aus /monat (Monate ab der Inbetriebnahme bis `bis`), zum Vergleich mit `tage`."""
    werte = {}
    for monat in range(1, bis.month + 1):
        if (jahr, monat) >= (seit.year, seit.month):
            antwort = client.get(f"/api/anlagen/{anlage_id}/monat", params={"jahr": jahr, "monat": monat})
            assert antwort.status_code == 200, antwort.text
            werte |= {date.fromisoformat(t["datum"]): t["pv_kwh"] for t in antwort.json()["tage"]}
    return werte


@pytest.mark.parametrize("anlage_id, jahr, ohne_daten", [
    ("demo-1", 2026, 0),
    ("demo-1", 2025, 112),          # 1.1. bis 22.4.2025: vor der Inbetriebnahme
    ("demo-2", 2026, 0),
    ("demo-2", 2024, 246),          # Schaltjahr, 1.1. bis 2.9.2024
])
def test_jahr_endpunkt_tage_fuer_beide_demo_anlagen(demo, anlage_id, jahr, ohne_daten):
    """Tagesreihe für die Story („Sonnenjahr“): ein Wert je Kalendertag vom 1.1. bis `bis`, gleich den
    Tageswerten der Monatsansicht (2 Nachkommastellen), None nur vor der Inbetriebnahme."""
    anlagen = {a["id"]: a for a in demo.get("/api/anlagen").json()}
    seit = date.fromisoformat(anlagen[anlage_id]["inbetriebnahme"])
    antwort = demo.get(f"/api/anlagen/{anlage_id}/jahr", params={"jahr": jahr})
    assert antwort.status_code == 200, antwort.text
    j = antwort.json()
    vertrag.jahresrueckblick(j)
    erster, bis = date(jahr, 1, 1), date.fromisoformat(j["bis"])
    kalender = [erster + timedelta(days=i) for i in range((bis - erster).days + 1)]
    assert len(j["tage"]) == len(kalender)
    pv = _pv_laut_monatsansicht(demo, anlage_id, jahr, bis, seit)
    assert j["tage"] == [round(pv[d], 2) if d in pv else None for d in kalender]
    assert ohne_daten == max((seit - erster).days, 0)                   # Tage des Jahres vor der Inbetriebnahme
    assert j["tage"][:ohne_daten] == [None] * ohne_daten and None not in j["tage"][ohne_daten:]
    # Gemeinschaft (B1): ohne die neuen Felder der Story (Stufen, Vergleich, GEA) gemessen
    neu = {"stufen", "stufen_hinweis", "stufen_schaetzung", "vergleich_band", "vergleich_gemeinsam", "gea"}
    bisher = json.dumps({k: v for k, v in j.items() if k not in neu}, ensure_ascii=False, separators=(",", ":"))
    assert len(bisher.encode()) < 8_000, len(bisher.encode())          # Zahlen statt Objekten: bleibt klein


@pytest.mark.parametrize("anlage_id, jahr, status", [
    ("demo-1", "2027", 422),        # Zukunft
    ("demo-1", "2024", 422),        # vor dem Jahr der Inbetriebnahme (2025)
    ("demo-2", "2024", 200),        # demo-2 seit September 2024
    ("demo-2", "2023", 422),
    ("demo-1", "1999", 422),
    ("demo-1", "zwanzig", 422),
])
def test_jahr_in_der_zukunft_oder_vor_der_inbetriebnahme_422(demo, anlage_id, jahr, status):
    antwort = demo.get(f"/api/anlagen/{anlage_id}/jahr", params={"jahr": jahr})
    assert antwort.status_code == status
    if status == 422:
        assert jahr not in antwort.text          # wie überall: 422 ohne Echo der Eingabe


@pytest.mark.parametrize("endpunkt", ["einblicke", "jahr"])
def test_nur_angemeldet_und_nur_eigene_anlagen(jetzt, starten, endpunkt):
    client = starten(DEMO_QUELLE)
    assert client.get(f"/api/anlagen/demo-1/{endpunkt}").status_code == 401
    anmelden(client)
    fremd = client.get(f"/api/anlagen/NE%3D35436844/{endpunkt}")
    unbekannt = client.get(f"/api/anlagen/demo-4/{endpunkt}")   # demo-3 gibt es seit Gemeinschaft (B1)
    assert fremd.status_code == unbekannt.status_code == 404 and fremd.json() == unbekannt.json()


@pytest.mark.parametrize("endpunkt", ["einblicke", "jahr"])
def test_503_wenn_die_datenquelle_nicht_liefert(jetzt, starten, endpunkt):
    quelle = Tagesquelle([anlage("demo-1", seit=date(2025, 4, 23))])
    quelle.fehler = RuntimeError("Huawei antwortet nicht")
    client = starten(quelle)
    anmelden(client)
    antwort = client.get(f"/api/anlagen/demo-1/{endpunkt}")
    assert antwort.status_code == 503 and antwort.json()["detail"]


# ------------------------------------------------------------------ Demo-Anlage 2

async def test_demo_anlagen_mit_koordinaten_auf_ortsebene(jetzt):
    anlagen = nach_id(await DEMO_QUELLE.anlagen())
    assert (anlagen["demo-1"].breitengrad, anlagen["demo-1"].laengengrad) == (47.27, 9.64)    # Rankweil
    assert (anlagen["demo-2"].breitengrad, anlagen["demo-2"].laengengrad) == (47.24, 9.60)    # Feldkirch
    zwei = anlagen["demo-2"]
    assert (zwei.leistung_kwp, zwei.speicher_kwh, zwei.hat_wallbox, zwei.inbetriebnahme.year) == (7.2, None, False, 2024)


async def test_demo_2_ohne_speicher_und_ohne_wallbox(jetzt):
    werte = await DEMO_QUELLE.live("demo-2")
    vertrag.livewerte(werte.model_dump(mode="json"))
    assert werte.speicher_soc is None and werte.wallbox_kw is None
    assert werte.speicher_laden_kw == werte.speicher_entladen_kw == 0
    gestern = await DEMO_QUELLE.tag("demo-2", HEUTE - timedelta(days=1))
    vertrag.tagesverlauf(gestern.model_dump(mode="json"))
    assert len(gestern.punkte) == 288
    for punkt in gestern.punkte:
        assert punkt.speicher_soc is None and punkt.wallbox_kw is None
        # ohne Speicher: Erzeugung + Bezug = Haus + Einspeisung, in jedem 5-Minuten-Schritt
        assert punkt.pv_kw + punkt.netz_bezug_kw == pytest.approx(punkt.haus_kw + punkt.netz_einspeisung_kw, abs=1e-9)
    assert gestern.bilanz.pv_kwh == pytest.approx(sum(p.pv_kw for p in gestern.punkte) / 12)
    assert gestern.bilanz.verbrauch_kwh == pytest.approx(sum(p.haus_kw for p in gestern.punkte) / 12)


async def test_demo_2_jahr_plausibel_und_eigene_lastkurve(jetzt):
    jahr = bilanz_summe(date(2025, 1, 1), [t for m in range(1, 13)
                                           for t in (await DEMO_QUELLE.monat("demo-2", 2025, m)).tage])
    assert 900 <= jahr.pv_kwh / 7.2 <= 1150              # Vorarlberg, 25° Südwest: rund 1.000 kWh je kWp
    assert 3500 <= jahr.verbrauch_kwh <= 6000            # Familie, ohne Wallbox
    assert 25 <= jahr.autarkie_prozent <= 50             # ohne Speicher üblich: rund 30 bis 40 %
    assert 15 <= jahr.eigenverbrauch_prozent <= 40
    # andere Lastkurve als demo-1: Stundenprofil im Juni ähnlich (Haushalt), aber nicht gleich
    profile = {}
    for anlage_id in ("demo-1", "demo-2"):
        stunden = [0.0] * 24
        for tag in range(1, 17):
            for punkt in (await DEMO_QUELLE.tag(anlage_id, date(2026, 6, tag))).punkte:
                stunden[punkt.zeit.hour] += punkt.haus_kw / 12
        profile[anlage_id] = stunden
    assert statistics.correlation(profile["demo-1"], profile["demo-2"]) < 0.98
    assert abs(sum(profile["demo-1"]) - sum(profile["demo-2"])) > 5


def test_demo_kunde_sieht_beide_anlagen(demo):
    anlagen = demo.get("/api/anlagen").json()
    assert [a["id"] for a in anlagen] == ["demo-1", "demo-2", "demo-3"]   # Gemeinschaft (B1): demo-3 dazu
    for i, eintrag in enumerate(anlagen):
        vertrag.anlage(eintrag, f"anlagen[{i}]")
    assert demo.get("/api/anlagen/demo-2/live").status_code == 200


# ------------------------------------------------------------------ Huawei: Koordinaten und Abrufkosten

@pytest.mark.parametrize("breite, laenge, erwartet", [
    ("", "", (None, None)),                     # so liefert Huawei es laut Beispiel [IO]
    (None, None, (None, None)),
    ("47.27341", "9.64218", (47.27, 9.64)),     # auf Ortsebene gerundet
    (47.2, 9.6, (47.2, 9.6)),
    (0, 0, (None, None)),                       # nicht gepflegt
    (47.2, None, (None, None)),                 # nur beide zusammen
    ("N/A", 9.6, (None, None)),
    (95, 9.6, (None, None)),                    # außerhalb des Wertebereichs
])
def test_huawei_koordinaten(breite, laenge, erwartet):
    assert hd._koordinaten({"latitude": breite, "longitude": laenge}) == erwartet


@pytest.fixture
async def huawei(feste_zeit):
    zeit = feste_zeit(JETZT)
    szenario = Szenario()
    szenario.zweite_anlage()          # NE=51234567, seit 2.5.2025, ohne Speicher
    client = FalscherClient(szenario)
    quelle = HuaweiDatenquelle(BASIS, "", "", client=client)
    yield szenario, client, quelle, zeit
    await quelle.schliessen()


async def test_huawei_koordinaten_in_der_anlagenliste(huawei):
    szenario, _, quelle, _ = huawei
    szenario.stationen[0].update(latitude="47.27341", longitude="9.64218")
    anlagen = nach_id(await quelle.anlagen())
    for eintrag in anlagen.values():
        vertrag.anlage(eintrag.model_dump(mode="json"))
    assert (anlagen[HUAWEI_ANLAGE].breitengrad, anlagen[HUAWEI_ANLAGE].laengengrad) == (47.27, 9.64)
    assert (anlagen[HUAWEI_ANLAGE_2].breitengrad, anlagen[HUAWEI_ANLAGE_2].laengengrad) == (None, None)   # leer


async def test_huawei_kalter_einblicke_aufruf_kostet_wenige_monatsabrufe(huawei, uhr, hintergrund):
    """Kalter Aufruf für eine Anlage mit 24 Monaten Verlauf: 1 getKpiStationDay für den laufenden
    Monat und höchstens VERLAUF_MONATE_JE_TAG (hier 10) für Vormonate, je für alle Anlagen zugleich.
    Die zweite Anlage kostet dann keinen Monatsabruf; nach drei Tagen ist alles da."""
    _, client, quelle, zeit = huawei
    cache = DatenquelleMitCache(quelle, Zwischenspeicher(uhr=uhr), jetzt=zeit, monate_je_tag=10)
    erste = await cache.einblicke(HUAWEI_ANLAGE)                      # Inbetriebnahme 31.3.2023
    await hintergrund()
    vertrag.einblicke(erste.model_dump(mode="json"))
    assert NOCH_GELADEN in erste.annahmen.hinweis
    assert client.anzahl("getKpiStationDay") == 1 + 10
    assert client.anzahl(VERLAUF) <= 3 and client.anzahl("getDevRealKpi") <= 4   # Verlauf: je Gerät einer
    await cache.einblicke(HUAWEI_ANLAGE_2)                            # seit Mai 2025: Monate schon im Archiv
    await hintergrund()
    assert client.anzahl("getKpiStationDay") == 11
    for erwartet in (11 + 1 + 10, 22 + 1 + 3):                         # je Tag laufender Monat + Vormonate
        uhr.vor(TAG + MINUTE)
        zeit.vor(days=1)
        ergebnis = await cache.einblicke(HUAWEI_ANLAGE)
        await hintergrund()
        assert client.anzahl("getKpiStationDay") == erwartet
    assert NOCH_GELADEN not in ergebnis.annahmen.hinweis
    await cache.schliessen()


async def test_huawei_jahresrueckblick_tage_mit_datenluecken(huawei, uhr):
    """Huawei: Tagesreihe aus denselben getKpiStationDay-Werten wie die Summen. Huawei liefert nur Mai und
    Juni; Jänner bis April und der 3.6. (ohne Ertragsfelder) sind Lücken, obwohl die Anlage seit 2023 läuft."""
    szenario, _, quelle, zeit = huawei
    szenario.tageswerte[HUAWEI_ANLAGE] = juni_und_mai()
    cache = DatenquelleMitCache(quelle, Zwischenspeicher(uhr=uhr), jetzt=zeit)
    try:
        r = await cache.jahresrueckblick(HUAWEI_ANLAGE, 2026)
    finally:
        await cache.schliessen()
    vertrag.jahresrueckblick(r.model_dump(mode="json"))
    erster = date(2026, 1, 1)
    je_tag = {erster + timedelta(days=i): wert for i, wert in enumerate(r.tage)}
    assert len(r.tage) == 168 and r.tage_mit_daten == 31 + 16
    assert all(je_tag[d] is None for d in je_tag if d < date(2026, 5, 1))
    assert je_tag[date(2026, 6, 3)] is None                     # Datenlücke bei Huawei
    assert je_tag[date(2026, 6, 5)] == 12.4                     # PVYield
    assert je_tag[date(2026, 6, 4)] == je_tag[HEUTE] == 32.21   # inverter_power + Laden − Entladen


# ------------------------------------------------------------------ Einstellungen (config.py)

_KONFIG_LESEN = r"""
import importlib, json, os, sys
from energie import config
NAMEN = ("BEZUGSPREIS_EUR_KWH", "EINSPEISEVERGUETUNG_EUR_KWH", "CO2_KG_KWH", "CO2_QUELLE", "NACHBARSTROM_URL",
         "VERLAUF_MONATE_JE_TAG", "DATENQUELLE")
ergebnisse = []
for umgebung in json.loads(sys.argv[1]):
    for name in NAMEN:
        os.environ.pop(name, None)
    os.environ.update(umgebung)
    try:
        importlib.reload(config)
        ergebnisse.append([config.BEZUGSPREIS_EUR_KWH, config.EINSPEISEVERGUETUNG_EUR_KWH,
                           config.PREISE_SIND_BEISPIELWERTE, config.CO2_KG_KWH, config.CO2_QUELLE,
                           config.NACHBARSTROM_URL, config.VERLAUF_MONATE_JE_TAG])
    except RuntimeError:
        ergebnisse.append("Fehler")
print(json.dumps(ergebnisse))
"""
STANDARD = [0.30, 0.08, True, 0.123, "Umweltbundesamt 2025", None, None]


def test_einstellungen_fuer_preise_co2_nachbarstrom_und_verlauf():
    faelle = [
        ({}, STANDARD),
        ({"BEZUGSPREIS_EUR_KWH": "0,285", "EINSPEISEVERGUETUNG_EUR_KWH": "0.07"},
         [0.285, 0.07, False, *STANDARD[3:]]),
        ({"BEZUGSPREIS_EUR_KWH": "0.32"}, [0.32, 0.08, True, *STANDARD[3:]]),     # nur einer: noch Beispielwert
        ({"CO2_KG_KWH": ""}, [*STANDARD[:3], None, None, None, None]),            # leer: CO2 aus
        ({"CO2_KG_KWH": "0.2"}, [*STANDARD[:3], 0.2, None, None, None]),          # ohne Quelle: App zeigt keins
        ({"CO2_KG_KWH": "0.2", "CO2_QUELLE": "Eigene Rechnung 2026"},
         [*STANDARD[:3], 0.2, "Eigene Rechnung 2026", None, None]),
        ({"CO2_QUELLE": "Irgendwas"}, STANDARD),                                   # Standardfaktor behält seine Quelle
        ({"NACHBARSTROM_URL": "https://example.org/nachbarstrom"},
         [*STANDARD[:5], "https://example.org/nachbarstrom", None]),
        ({"DATENQUELLE": "huawei"}, [*STANDARD[:6], 10]),
        ({"DATENQUELLE": "huawei", "VERLAUF_MONATE_JE_TAG": "4"}, [*STANDARD[:6], 4]),
        ({"NACHBARSTROM_URL": "http://example.org"}, "Fehler"),                    # nur https
        ({"NACHBARSTROM_URL": "javascript:alert(1)"}, "Fehler"),
        ({"NACHBARSTROM_URL": "https://wer:geheim@example.org"}, "Fehler"),
        ({"BEZUGSPREIS_EUR_KWH": "dreißig"}, "Fehler"),
        ({"BEZUGSPREIS_EUR_KWH": "-0.1"}, "Fehler"),
        ({"EINSPEISEVERGUETUNG_EUR_KWH": "nan"}, "Fehler"),
        ({"CO2_KG_KWH": "123"}, "Fehler"),                                          # g statt kg
        ({"DATENQUELLE": "huawei", "VERLAUF_MONATE_JE_TAG": "viele"}, "Fehler"),
        ({"DATENQUELLE": "huawei", "VERLAUF_MONATE_JE_TAG": "0"}, "Fehler"),        # bliebe nie vollständig
    ]
    lauf = subprocess.run([sys.executable, "-c", _KONFIG_LESEN, json.dumps([f for f, _ in faelle])],
                          cwd=APP_ORDNER, capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0, lauf.stderr
    for (umgebung, erwartet), ergebnis in zip(faelle, json.loads(lauf.stdout), strict=True):
        assert ergebnis == erwartet, umgebung
