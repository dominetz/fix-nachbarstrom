"""Huawei SmartAssistant: Heizstab-Schätzung, Karte und Erkennung (VERTRAG-GEMEINSCHAFT.md 5.4, 4.1, Texte 7.3;
Rolle B1).

Die Beispieltage aus [SA 4.7], die Spanne von demo-2, die Fälle der Tabelle in 5.4 mit erfundenen Tageswerten
und die Zuordnung der Huawei-Antworten (Geräte 23070, 45577/45578, Tageswerte chargeCap/dischargeCap) mit dem
gefälschten Client aus test_huawei_datenquelle.py.
"""
import asyncio
import math
from datetime import date, datetime, timedelta

import pytest
import vertrag
from huawei_beispiele import ANLAGE, BASIS, WIEN, emma_geraet
from test_huawei_datenquelle import FalscherClient, Szenario, juni_und_mai

from energie import config
from energie import smartassistant as sa
from energie.demo import DemoDatenquelle
from energie.huawei.datenquelle import HuaweiDatenquelle
from energie.modelle import Anlage, bilanz_berechnen

HEUTE = date(2026, 12, 21)
NBSP = "\N{NO-BREAK SPACE}"


def tag(datum: date, einspeisung: float, **extra):
    """Tag mit dieser Einspeisung; 5 kWh selbst genutzt, 3 kWh Bezug."""
    return bilanz_berechnen(datum, einspeisung + 5.0, 8.0, 3.0, einspeisung, **extra)


def jahr_tage(anzahl=365, sonnig=lambda i: i % 2 == 0, heute=HEUTE) -> list:
    """`anzahl` Tage bis gestern; an sonnigen Tagen 20 kWh Einspeisung, sonst 2 kWh."""
    beginn = heute - timedelta(days=anzahl)
    return [tag(beginn + timedelta(days=i), 20.0 if sonnig(i) else 2.0) for i in range(anzahl)]


def anlage(**felder) -> Anlage:
    werte = {"id": "t-1", "name": "Test", "ort": "Feldkirch", "leistung_kwp": 7.2, "speicher_kwh": None,
             "hat_wallbox": False, "inbetriebnahme": date(2024, 1, 1), "breitengrad": 47.24,
             "hat_smartassistant": False}
    werte.update(felder)
    return Anlage(**werte)


def karte(a=None, tage=None, heute=HEUTE, gea=False):
    ergebnis = sa.karte(a or anlage(), jahr_tage() if tage is None else tage, heute, gea=gea)
    if ergebnis is not None:
        vertrag.smartassistant_karte(ergebnis.model_dump(mode="json"))
    return ergebnis


@pytest.fixture
def preise(monkeypatch):
    monkeypatch.setattr(config, "BEZUGSPREIS_EUR_KWH", 0.30)
    monkeypatch.setattr(config, "EINSPEISEVERGUETUNG_EUR_KWH", 0.08)


# ------------------------------------------------------------------ Heizstab (5.4, [SA 4.2], [SA 4.7])

# Tag, Einspeisung, T_d = 0,6 × Tageslänge (h), Spitze (kW), geregelt (kWh), ein/aus (kWh)
BEISPIELTAGE = [
    (date(2026, 6, 21), 30.0, 9.4, 5.0, 3.49, 3.49),
    (date(2026, 4, 15), 6.0, 8.0, 1.2, 3.49, 0.0),
    (date(2026, 10, 10), 2.0, 6.5, 0.5, 2.00, 0.0),
    (date(2026, 12, 15), 0.4, 5.0, 0.1, 0.40, 0.0),
]


def test_band_und_bedarf():
    assert round(sa.Q_BAND_KWH, 2) == 3.49 and sa.BEDARF_KWH == 5.0 and sa.HEIZSTAB_KW == 3.0


def test_beispieltage_aus_sa_4_7():
    for datum, einspeisung, dauer, spitze, _, _ in BEISPIELTAGE:
        t_d = sa.UEBERSCHUSS_ANTEIL_TAG * sa.tageslaenge(datum, sa.BREITE_STANDARD)
        assert (round(t_d, 1), round(math.pi * einspeisung / (2 * t_d), 1)) == (dauer, spitze)
    assert round(sa.heizstab_ein_aus_kwh(30.0, date(2026, 6, 21), 47.3), 1) == 16.7     # vor dem Boilerband
    stab = {s.datum: s for s in sa.heizstab_tage([tag(d, e) for d, e, *_ in BEISPIELTAGE], None)}   # ohne Breite: 47,3°
    for datum, _, _, _, geregelt, ein_aus in BEISPIELTAGE:
        assert (round(stab[datum].geregelt_kwh, 2), round(stab[datum].ein_aus_kwh, 2)) == (geregelt, ein_aus)
    assert round(sum(s.geregelt_kwh for s in stab.values()), 2) == 9.38
    assert round(sum(s.ein_aus_kwh for s in stab.values()), 2) == 3.49


def test_nur_die_letzten_365_tage_bis_gestern():
    tage = jahr_tage(anzahl=400) + [tag(HEUTE, 20.0)]
    jahr = sa.heizstab_jahr(anlage(), tage, HEUTE)
    assert (jahr.tage, jahr.einspeisung_kwh) == (365, 182 * 20.0 + 183 * 2.0)   # Tage 35 bis 399, ohne heute


def test_demo_2_spanne(feste_zeit):
    feste_zeit(datetime(2026, 12, 21, 13, 30, tzinfo=WIEN))
    quelle = DemoDatenquelle()
    demo_2 = next(a for a in asyncio.run(quelle.anlagen()) if a.id == "demo-2")
    monate = [(2025, 12)] + [(2026, m) for m in range(1, 13)]
    tage = [t for j, m in monate for t in asyncio.run(quelle.monat("demo-2", j, m)).tage]
    jahr = sa.heizstab_jahr(demo_2, tage, HEUTE)
    assert jahr.tage == 365
    assert abs(jahr.ein_aus_kwh - 710) <= 10 and abs(jahr.geregelt_kwh - 1060) <= 10       # Kartenwert [SA 4.7]
    ergebnis = karte(demo_2, tage)
    assert ergebnis.art == "heizstab"
    assert abs(ergebnis.von_kwh - 710) <= 10 and abs(ergebnis.bis_kwh - 1060) <= 10


# ------------------------------------------------------------------ Karte: Fälle aus 5.4

def test_unbekannt_keine_karte():
    assert karte(anlage(hat_smartassistant=None)) is None


def test_vorhanden():
    ergebnis = karte(anlage(hat_smartassistant=True), tage=[])
    assert (ergebnis.art, ergebnis.titel) == ("vorhanden", "Ihr SmartAssistant")
    assert ergebnis.zeilen == [
        ("Ihr Huawei SmartAssistant misst am Netzanschluss und steuert die eingebundenen Geräte nach Sonne und "
         "Strompreis."),
        "Welche Geräte Vorrang haben und wann sie laufen, stellen Sie in der FusionSolar-App ein."]
    assert ergebnis.beratung_text == "Ich möchte weitere Geräte in meinen Huawei SmartAssistant einbinden."
    assert (ergebnis.von_kwh, ergebnis.foerderung, ergebnis.annahmen) == (None, None, None)


OHNE_ZAHL = ["Der Huawei SmartAssistant steuert Speicher, Wallbox, Wärmepumpe oder Heizstab nach Sonne und Strompreis.",
             "So bleibt mehr von Ihrem Sonnenstrom im Haus, statt ins Netz zu gehen.",
             "Wir prüfen gern, was bei Ihrer Anlage möglich ist."]


@pytest.mark.parametrize("fall, tage, gea", [
    ("GEA-Anlage", jahr_tage(), True),
    ("329 Tage Daten", jahr_tage(anzahl=329), False),
    ("Untergrenze 0 kWh", jahr_tage(sonnig=lambda i: False), False),
    ("Untergrenze 290 kWh", jahr_tage(sonnig=lambda i: i < 84), False),    # 84 × 3,49 = 293 → 290
])
def test_ohne_zahl(fall, tage, gea):
    ergebnis = karte(tage=tage, gea=gea)
    assert (ergebnis.art, ergebnis.titel, ergebnis.zeilen) == ("ohne_zahl", "Sonnenstrom gezielt im Haus nutzen",
                                                               OHNE_ZAHL), fall
    assert ergebnis.beratung_text == "Ich interessiere mich für den Huawei SmartAssistant."


def test_grenzen_mit_zahl():
    assert karte(tage=jahr_tage(anzahl=330)).art == "heizstab"                         # 165 × 3,49 = 576 kWh
    grenze = karte(tage=jahr_tage(sonnig=lambda i: i < 86))                            # 86 × 3,49 = 300 kWh
    assert (grenze.art, grenze.von_kwh) == ("heizstab", 300.0)


def test_heizstab_karte(preise):
    ergebnis = karte()
    assert (ergebnis.art, ergebnis.titel, ergebnis.von_kwh, ergebnis.bis_kwh) == (
        "heizstab", "Überschuss für Warmwasser nutzen", 640.0, 1000.0)     # 183 × 3,49 und dazu 182 × 2,0
    assert ergebnis.zeilen == [
        f"In den letzten 12 Monaten haben Sie 4{NBSP}020 kWh Sonnenstrom ins Netz eingespeist.",
        (f"Mit dem Huawei SmartAssistant und einem Heizstab im Boiler könnten Sie davon geschätzt 640 bis 1{NBSP}000 "
         "kWh pro Jahr für Warmwasser nutzen."),
        "Ihre Anlage erzeugt dadurch nicht mehr Strom, Sie nutzen aber mehr davon selbst."]
    assert ergebnis.zeilen_waermepumpe == [
        OHNE_ZAHL[0],
        "Bei einer Wärmepumpe mit SG Ready kann er Überschuss gezielt für Heizung und Warmwasser einsetzen.",
        OHNE_ZAHL[2]]
    assert ergebnis.eur_zeile == "Wird Ihr Warmwasser heute mit Strom erwärmt, sind das geschätzt 140 bis 220 € im Jahr."
    assert ergebnis.eur_hinweis == "Der Wert in Euro hängt davon ab, wie Ihr Warmwasser heute erwärmt wird."
    assert ergebnis.annahmen == (
        "Geschätzt aus Ihren Tageswerten der letzten 12 Monate: Boiler 200 Liter, Erwärmung mit Überschuss von 55 auf "
        "70 °C, Heizstab 3 kW; untere Zahl bei einem Heizstab, der nur ein- und ausschaltet, obere bei einem "
        "geregelten. Euro mit 30 ct Bezugspreis und 8 ct Einspeisevergütung je kWh (Beispielwerte).")
    assert ergebnis.beratung_text == ("Ich interessiere mich für den Huawei SmartAssistant mit Heizstab. Laut "
                                      f"Energie-App wären geschätzt 640 bis 1{NBSP}000 kWh im Jahr für Warmwasser "
                                      "nutzbar.")
    assert ergebnis.foerderung is None


def test_speicher_wird_zuerst_geladen(preise):
    mit_speicher = karte(anlage(speicher_kwh=10.0))
    assert "Heizstab 3 kW; untere Zahl" in mit_speicher.annahmen
    assert " geregelten. Ihr Speicher wird zuerst geladen. Euro mit 30 ct" in mit_speicher.annahmen


def test_ohne_preisvorteil_keine_euro(monkeypatch):
    monkeypatch.setattr(config, "BEZUGSPREIS_EUR_KWH", 0.08)
    monkeypatch.setattr(config, "EINSPEISEVERGUETUNG_EUR_KWH", 0.10)
    ergebnis = karte()
    assert ergebnis.art == "heizstab" and (ergebnis.eur_zeile, ergebnis.eur_hinweis) == (None, None)


@pytest.mark.parametrize("text, quelle, bis, heute, zeile", [
    ("Für Energiemanagementsysteme gibt es derzeit eine Förderung.", "Klimafonds, Stand 1. Dezember 2026",
     date(2026, 12, 31), HEUTE,
     "Für Energiemanagementsysteme gibt es derzeit eine Förderung. Quelle: Klimafonds, Stand 1. Dezember 2026."),
    ("Förderung", "Klimafonds", date(2026, 12, 21), HEUTE, "Förderung. Quelle: Klimafonds."),     # bis einschließlich
    ("Förderung", "Klimafonds", date(2026, 12, 20), HEUTE, None),                                  # vorbei
    ("", "Klimafonds", date(2026, 12, 31), HEUTE, None),
    ("Förderung", "", date(2026, 12, 31), HEUTE, None),
    ("Förderung", "Klimafonds", None, HEUTE, None),
])
def test_foerderzeile_nur_mit_allen_drei_werten(monkeypatch, text, quelle, bis, heute, zeile):
    monkeypatch.setattr(config, "SMARTASSISTANT_FOERDERUNG_TEXT", text)
    monkeypatch.setattr(config, "SMARTASSISTANT_FOERDERUNG_QUELLE", quelle)
    monkeypatch.setattr(config, "SMARTASSISTANT_FOERDERUNG_BIS", bis)
    assert sa.foerderung(heute) == zeile
    assert karte().foerderung == zeile and karte(gea=True).foerderung == zeile
    assert karte(anlage(hat_smartassistant=True)).foerderung is None


def test_keine_werbeworte_in_allen_karten(preise):
    karten = [karte(anlage(hat_smartassistant=True)), karte(gea=True), karte(), karte(anlage(speicher_kwh=10.0))]
    for ergebnis in karten:
        text = ergebnis.model_dump_json()
        for wort in ("höhere Erträge", "mehr Ertrag", "+10 %", "kostenlos", "förderfähig", "!", "EMMA"):
            assert wort not in text, (ergebnis.art, wort)


# ------------------------------------------------------------------ Erkennung (4.1): Demo und Huawei

def test_demo_anlagen_felder(feste_zeit):
    feste_zeit(datetime(2026, 12, 21, 13, 30, tzinfo=WIEN))
    felder = {a.id: (a.hat_smartassistant, a.hat_ladestation) for a in asyncio.run(DemoDatenquelle().anlagen())}
    assert felder == {"demo-1": (True, True), "demo-2": (False, False), "demo-3": (False, False)}


def ladestation(typ: int, nummer: int = 51) -> dict:
    return {"devName": "Charger-1", "devTypeId": typ, "esnCode": f"HV23500777{nummer}", "id": 1000000035436800 + nummer,
            "devDn": f"NE=354368{nummer}", "model": None, "invType": None, "latitude": None, "longitude": None,
            "optimizerNumber": None, "softwareVersion": None, "stationCode": ANLAGE}


@pytest.fixture
def huawei_szenario(feste_zeit):
    feste_zeit(datetime(2026, 6, 17, 13, 7, 30, tzinfo=WIEN))
    return Szenario()


@pytest.mark.parametrize("dazu, erwartet", [
    ([], (False, False)),
    ([emma_geraet()], (True, False)),                          # devTypeId 23070
    ([ladestation(45577)], (False, True)),
    ([ladestation(45578)], (False, True)),
    ([emma_geraet(), ladestation(45577), ladestation(45578, 52)], (True, True)),
])
async def test_huawei_geraeteliste(huawei_szenario, dazu, erwartet):
    huawei_szenario.geraete[ANLAGE] += dazu
    quelle = HuaweiDatenquelle(BASIS, "", "", client=FalscherClient(huawei_szenario))
    try:
        (gefunden,) = await quelle.anlagen()
    finally:
        await quelle.schliessen()
    assert (gefunden.hat_smartassistant, gefunden.hat_ladestation) == erwartet
    assert gefunden.hat_wallbox is False                       # Ladewerte liefert Huawei nicht [H26 8.10]
    vertrag.anlage(gefunden.model_dump(mode="json"))


async def test_huawei_tageswerte_laden_und_entladen(huawei_szenario):
    huawei_szenario.tageswerte[ANLAGE] = juni_und_mai()
    quelle = HuaweiDatenquelle(BASIS, "", "", client=FalscherClient(huawei_szenario))
    try:
        juni = await quelle.monat(ANLAGE, 2026, 6)
    finally:
        await quelle.schliessen()
    erster = next(t for t in juni.tage if t.datum.day == 1)          # chargeCap 6,3 und dischargeCap 5,9
    assert (erster.speicher_laden_kwh, erster.speicher_entladen_kwh) == (6.3, 5.9)
    assert erster.pv_kwh == pytest.approx(32.21)                     # inverter_power + Laden − Entladen
    fuenfter = next(t for t in juni.tage if t.datum.day == 5)        # ohne Speicherfelder
    assert (fuenfter.speicher_laden_kwh, fuenfter.speicher_entladen_kwh) == (None, None)
    vertrag.monatsverlauf(juni.model_dump(mode="json"))
