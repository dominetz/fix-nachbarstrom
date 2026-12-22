"""QA der WOW-Runde: Randfälle von Einblicken und Jahresrückblick (Jahreswechsel, Jänner, Inbetriebnahme
mitten im Jahr, Tage mit Zeitumstellung), App-Shell des Service Workers und offene Backend-Befunde.

Die Backend-Befunde B1 (Summen-Abzeichen) und B2 (unabhängigster Tag) sind behoben; ihre Tests
laufen jetzt regulär mit.
Rechenregeln mit erfundenen Tagesbilanzen (Tagesquelle aus test_einblicke.py), Endpunkte mit den
Demo-Anlagen über die gemeinsame DemoDatenquelle von test_einblicke.py (rechnet jeden Tag nur einmal).
"""
import re
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

import vertrag
from energie import einblicke
from energie.main import erstelle_app
from test_einblicke import (DEMO_QUELLE, HEUTE, JETZT, Tagesquelle, Zeit, anlage, bilanz, einblicke_fuer, mit_cache,
                            nach_id, tage)

WIEN = vertrag.WIEN
STATIC = Path(__file__).resolve().parent.parent / "static"


# ------------------------------------------------------------------ Service Worker: App-Shell vollständig

def _shell() -> list[str]:
    text = (STATIC / "sw.js").read_text(encoding="utf-8")
    block = re.search(r"const SHELL = \[(.*?)\];", text, re.S)
    assert block, "SHELL-Liste in sw.js nicht gefunden"
    return re.findall(r"'(/static/[^']+)'", block.group(1))


def _static_pfad(datei: Path) -> str:
    return "/static/" + datei.relative_to(STATIC).as_posix()


def test_app_shell_enthaelt_alle_module_stile_und_verweise():
    """Ohne jede Datei, die app.js beim Start braucht, startet die App offline nicht (Modul-Import scheitert)."""
    shell = _shell()
    assert len(shell) == len(set(shell)), "doppelte Einträge in SHELL"
    for pfad in shell:
        assert (STATIC / pfad.removeprefix("/static/")).is_file(), f"{pfad} fehlt"

    benoetigt = {_static_pfad(d) for d in [*STATIC.glob("js/*.js"), *STATIC.glob("css/*.css")]}
    # Importe (statisch und dynamisch) und Dateien, die Module per new URL(…, import.meta.url) laden
    for datei in [STATIC / "app.js", *STATIC.glob("js/*.js")]:
        quelltext = datei.read_text(encoding="utf-8")
        for relativ in re.findall(r"""(?:from\s+|import\s+|import\s*\(\s*|new URL\(\s*)['"](\.{1,2}/[^'"]+)['"]""",
                                  quelltext):
            benoetigt.add(_static_pfad((datei.parent / relativ).resolve()))
        # feste Pfade wie RUECKBLICK_CSS; sw.js selbst gehört nicht in den Cache
        benoetigt |= set(re.findall(r"""['"](/static/[^'"]+\.(?:js|css|png))['"]""", quelltext)) - {"/static/sw.js"}
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    benoetigt |= set(re.findall(r'(?:href|src|srcset)="(/static/[^"]+)"', index))
    # Stichprobe, dass die Suche greift: Story-Stil und Logos lädt rueckblick.js selbst nach
    assert {"/static/app.js", "/static/js/format.js", "/static/css/rueckblick.css", "/static/logo.png",
            "/static/icons/logo-dunkel.png"} <= benoetigt
    assert sorted(benoetigt - set(shell)) == []


# ------------------------------------------------------------------ Jahreswechsel und Jänner

async def test_jaenner_rueckblick_auf_das_vorjahr_ist_vollstaendig():
    """Im Jänner zeigt die App das Vorjahr (rueckblick.js): bis 31.12., alle 12 Monate, auch der Dezember,
    der noch nicht im Monatsarchiv liegt; Vergleich mit dem Jahr davor."""
    seit = date(2024, 1, 1)
    zeit = Zeit(datetime(2027, 1, 10, 9, 0, tzinfo=WIEN))
    daten = tage(seit, zeit().date(), pv=20)
    cache = mit_cache(Tagesquelle([anlage(seit=seit)], {"a": daten}, zeit=zeit))
    try:
        vorjahr = await cache.jahresrueckblick("a", 2026)
        laufend = await cache.jahresrueckblick("a", 2027)
    finally:
        await cache.schliessen()
    vertrag.jahresrueckblick(vorjahr.model_dump(mode="json"))
    assert vorjahr.bis == date(2026, 12, 31) and vorjahr.tage_mit_daten == 365
    assert [m.datum.month for m in vorjahr.monate] == list(range(1, 13))
    assert vorjahr.summe.pv_kwh == 365 * 20 and vorjahr.vorjahr_pv_kwh == 365 * 20
    assert vorjahr.tage == [20.0] * 365                                                # Tagesreihe bis Silvester
    assert laufend.bis == date(2027, 1, 10) and laufend.tage_mit_daten == 10
    assert laufend.vorjahr_pv_kwh == 365 * 20
    vertrag.jahresrueckblick(laufend.model_dump(mode="json"))
    assert laufend.tage == [20.0] * 10                                                 # 1. bis 10. Jänner


async def test_erste_minuten_des_jahres():
    """1.1. 00:30: Einblicke zählen das neue Jahr ab heute, die Serie läuft über Silvester weiter,
    der Rückblick aufs alte Jahr ist komplett."""
    seit = date(2024, 1, 1)
    jetzt = datetime(2027, 1, 1, 0, 30, tzinfo=WIEN)
    daten = tage(seit, jetzt.date(), pv=20, verbrauch=10, bezug=2, einspeisung=12)    # 80 % Autarkie
    daten[jetzt.date()] = bilanz(jetzt.date(), pv=0, verbrauch=0.3, bezug=0.3, einspeisung=0)
    e, quelle = await einblicke_fuer(anlage(seit=seit), daten, jetzt=jetzt)
    assert e.datum == date(2027, 1, 1)
    assert e.vorteil_jahr_eur == e.vorteil_monat_eur == e.vorteil_heute_eur == 0
    assert e.co2_jahr_kg == 0
    beginn = einblicke.zeitraum_beginn(anlage(seit=seit), jetzt.date())
    assert beginn == date(2025, 2, 1)                                                  # 24 Kalendermonate
    assert e.serie_tage == (date(2026, 12, 31) - beginn).days + 1                      # bis Silvester
    assert e.rekord_tag is not None and e.rekord_tag.datum == beginn                   # Gleichstand: der frühere
    assert not e.heute_ist_rekord
    cache = mit_cache(Tagesquelle([anlage(seit=seit)], {"a": daten}, zeit=Zeit(jetzt)))
    try:
        altes_jahr = await cache.jahresrueckblick("a", 2026)
    finally:
        await cache.schliessen()
    assert altes_jahr.bis == date(2026, 12, 31) and altes_jahr.tage_mit_daten == 365


# ------------------------------------------------------------------ Inbetriebnahme mitten im Jahr

async def test_inbetriebnahme_mitten_im_jahr_zaehlt_erst_ab_dem_ersten_tag():
    """Messwerte vor der Inbetriebnahme (z. B. Probelauf des Installateurs) zählen nirgends mit."""
    seit = date(2026, 4, 23)
    a = anlage(seit=seit)
    daten = tage(date(2026, 4, 1), HEUTE, pv=20)
    daten[date(2026, 4, 10)] = bilanz(date(2026, 4, 10), pv=99, verbrauch=10, bezug=2, einspeisung=91)   # Probelauf
    cache = mit_cache(Tagesquelle([a], {"a": daten}))
    try:
        r = await cache.jahresrueckblick("a", 2026)
    finally:
        await cache.schliessen()
    tage_seit = (HEUTE - seit).days + 1                                                  # 56
    assert r.tage_mit_daten == tage_seit and r.summe.pv_kwh == tage_seit * 20
    assert [(m.datum, m.pv_kwh) for m in r.monate] == [(date(2026, 4, 1), 8 * 20), (date(2026, 5, 1), 31 * 20),
                                                       (date(2026, 6, 1), 17 * 20)]
    assert r.bester_tag.datum == seit and r.vorjahr_pv_kwh is None
    # Tagesreihe: bis zum 22.4. (auch am Probelauf-Tag) keine Werte, danach jeder Tag
    vor_seit = (seit - date(2026, 1, 1)).days
    assert len(r.tage) == (HEUTE - date(2026, 1, 1)).days + 1
    assert r.tage[:vor_seit] == [None] * vor_seit and r.tage[vor_seit:] == [20.0] * tage_seit
    e, quelle = await einblicke_fuer(a, daten)
    assert e.rekord_tag.datum == seit and e.rekord_tag.pv_kwh == 20
    assert nach_id(e.abzeichen)["ein_jahr"].fortschritt == round(55 / 365, 2)


# ------------------------------------------------------------------ Tage mit Zeitumstellung (Demo, Endpunkte)

@pytest.mark.parametrize("zeitpunkt", [
    datetime(2026, 3, 29, 12, 0, tzinfo=WIEN),                                  # 23-Stunden-Tag
    datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc).astimezone(WIEN),        # 02:30 Sommerzeit, gleich wieder 02:00
    datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc).astimezone(WIEN),        # 02:30 Winterzeit (25-Stunden-Tag)
], ids=["sommerzeit-beginn", "vor-der-umstellung", "nach-der-umstellung"])
def test_einblicke_und_jahr_an_tagen_mit_zeitumstellung(feste_zeit, starten, angemeldet, zeitpunkt):
    feste_zeit(zeitpunkt)
    app = erstelle_app(datenquelle=DEMO_QUELLE)
    app.state.quelle.zeitbudget = 60
    client = starten(app=app)
    angemeldet(client)
    heute = zeitpunkt.date()
    for anlage_id in ("demo-1", "demo-2"):
        antwort = client.get(f"/api/anlagen/{anlage_id}/einblicke")
        assert antwort.status_code == 200, antwort.text
        e = antwort.json()
        vertrag.einblicke(e)
        assert e["datum"] == heute.isoformat()
        antwort = client.get(f"/api/anlagen/{anlage_id}/jahr")
        assert antwort.status_code == 200, antwort.text
        j = antwort.json()
        vertrag.jahresrueckblick(j)
        assert j["bis"] == heute.isoformat()
        assert j["tage_mit_daten"] == (heute - date(2026, 1, 1)).days + 1
        assert j["summe"]["pv_kwh"] >= e["rekord_tag"]["pv_kwh"] > 0
        # Tagesreihe nach Kalendertagen, nicht nach 24-Stunden-Schritten: der Umstellungstag ist genau ein Wert
        assert len(j["tage"]) == j["tage_mit_daten"] and None not in j["tage"]


# ------------------------------------------------------------------ Rekord-Zeitraum (Text der Feier-Karte)

@pytest.mark.parametrize("seit, ab_inbetriebnahme", [
    (date(2025, 1, 20), True), (date(2025, 1, 1), True),      # 23 Monate Abstand
    (date(2024, 12, 31), False), (date(2024, 12, 1), False),  # 24 Monate: Zeitraum beginnt erst am 1.1.2025
])
def test_rekord_zeitraum_reicht_bis_zur_inbetriebnahme_hoechstens_23_monate_zurueck(seit, ab_inbetriebnahme):
    """einblicke.js nennt „seit Inbetriebnahme“ genau dann, wenn der Zeitraum dort beginnt (browser_qa.js)."""
    beginn = einblicke.zeitraum_beginn(anlage(seit=seit), date(2026, 12, 15))
    assert (beginn == seit) is ab_inbetriebnahme
    assert beginn >= date(2025, 1, 1)


# ------------------------------------------------------------------ Backend-Befunde B1/B2 (behoben)

async def test_abzeichen_zehn_mwh_zaehlen_seit_der_inbetriebnahme():
    seit = date(2020, 3, 1)
    e, _ = await einblicke_fuer(anlage(kwp=4, seit=seit), tage(seit, HEUTE, pv=12, verbrauch=10, bezug=4,
                                                                einspeisung=6))
    assert nach_id(e.abzeichen)["zehn_mwh"].erreicht


async def test_erreichtes_abzeichen_bleibt_erreicht():
    seit = date(2022, 1, 1)
    a = anlage(kwp=10, seit=seit)
    daten = tage(seit, date(2026, 7, 1), pv=14, einspeisung=6)
    juni, _ = await einblicke_fuer(a, daten, jetzt=JETZT)
    juli, _ = await einblicke_fuer(a, daten, jetzt=datetime(2026, 7, 1, 13, 0, tzinfo=WIEN))
    assert nach_id(juni.abzeichen)["zehn_mwh"].erreicht
    assert nach_id(juli.abzeichen)["zehn_mwh"].erreicht


async def test_jahresrueckblick_unabhaengigster_tag_nur_aus_abgeschlossenen_tagen():
    seit = date(2026, 1, 1)
    daten = tage(seit, HEUTE, pv=20, verbrauch=10, bezug=2, einspeisung=12)             # jeder Tag 80 %
    daten[HEUTE] = bilanz(HEUTE, pv=6, verbrauch=3, bezug=0, einspeisung=3)              # 13 Uhr: bisher 100 %
    cache = mit_cache(Tagesquelle([anlage(seit=seit)], {"a": daten}))
    try:
        r = await cache.jahresrueckblick("a", 2026)
    finally:
        await cache.schliessen()
    assert r.autarkster_tag is not None and r.autarkster_tag.datum < HEUTE
