"""Gemeinschaftliche Erzeugungsanlage (VERTRAG-GEMEINSCHAFT.md 5.3, Texte 7.4; Rolle B1).

Schema und Schutzregeln, Endgültigkeit, Fakten 2026/2027, die drei Quellen (Demo, Datei im tmp-Ordner,
Plattform nur mit respx nachgebildet), der Zwischenspeicher und die Vorteil-Korrektur. Das Token ist erfunden.
"""
import asyncio
import calendar
import copy
import json
import logging
from datetime import date, datetime, timedelta

import httpx
import pytest
import respx
import vertrag
from conftest import anmelden

from energie import config, einblicke, gea
from energie.demo import DemoDatenquelle
from energie.gea import GeaAuswertung, GeaDatei, GeaDemo, GeaFehler, GeaHttp, GeaMonat
from energie.main import erstelle_app
from energie.modelle import GeaBilanz, bilanz_berechnen

WIEN = config.ZEITZONE
JETZT = datetime(2026, 12, 21, 13, 30, tzinfo=WIEN)
HEUTE = JETZT.date()
DEMO_QUELLE = DemoDatenquelle()
PLATTFORM = "https://plattform.test"
TOKEN = "erfundenes-token-7Hq2Lm9Zx4"
SCHLUESSEL = "gea-test"

# Beispiel aus VERTRAG-GEMEINSCHAFT.md 5.3 Nr. 2
BEISPIEL = {
    "version": 1, "schluessel": "gea-demo-sonnenhof", "name": "Haus Sonnenhof", "jahr": 2026,
    "aktiv_seit": "2025-04-01", "wohnungen": 6, "aufteilung": "dynamisch",
    "messkonzept": "huawei_hinter_allgemeinzaehler", "tarif_eur_kwh": 0.0,
    "datenstand": {"daten_bis": "2026-11-30", "werte_bis": "2026-12-18", "endgueltig_bis": "2026-11-30",
                   "quelle": "energiedatenreport", "eingelesen_am": "2026-12-19T06:10:00+01:00"},
    "summe": {"abgegeben_kwh": 14381.2, "im_haus_genutzt_kwh": 5236.0, "ins_netz_kwh": 9145.2,
              "verbrauch_wohnungen_kwh": 15890.4, "abgegeben_geschaetzt": False, "tage_mit_daten": 352},
    "monate": [{"monat": "2026-01", "abgegeben_kwh": 296.4, "im_haus_genutzt_kwh": 231.0, "ins_netz_kwh": 65.4,
                "verbrauch_wohnungen_kwh": 1712.9, "abgegeben_geschaetzt": False, "tage_mit_daten": 31,
                "vollstaendig": True}]}


@pytest.fixture(autouse=True)
def _gea_leer():
    gea.zuruecksetzen()
    yield
    gea.zuruecksetzen()


def monat(jahr, m, abgegeben=1000.0, im_haus=400.0, verbrauch=1500.0, **anders) -> dict:
    return {"monat": f"{jahr}-{m:02d}", "abgegeben_kwh": abgegeben, "im_haus_genutzt_kwh": im_haus,
            "ins_netz_kwh": round(abgegeben - im_haus, 1), "verbrauch_wohnungen_kwh": verbrauch,
            "abgegeben_geschaetzt": False, "tage_mit_daten": calendar.monthrange(jahr, m)[1], "vollstaendig": True,
            **anders}


def roh(jahr=2026, monate=None, schluessel=SCHLUESSEL, **anders) -> dict:
    """Jahresdaten nach dem Schema: Jänner bis November vollständig, Daten bis 30. November."""
    daten = {"version": 1, "schluessel": schluessel, "name": "Haus am Bach", "jahr": jahr,
             "aktiv_seit": "2025-04-01", "wohnungen": 6, "aufteilung": "dynamisch",
             "messkonzept": "huawei_hinter_allgemeinzaehler", "tarif_eur_kwh": 0.0,
             "datenstand": {"daten_bis": f"{jahr}-11-30", "werte_bis": f"{jahr}-12-18",
                            "endgueltig_bis": f"{jahr}-11-30", "quelle": "energiedatenreport",
                            "eingelesen_am": f"{jahr}-12-19T06:10:00+01:00"},
             "monate": monate if monate is not None else [monat(jahr, m) for m in range(1, 12)]}
    daten.update(anders)
    return daten


def auswerten(daten: dict, heute=HEUTE):
    antwort, monate = gea.jahr_auswerten(gea.roh_pruefen(daten, SCHLUESSEL, daten["jahr"]), heute)
    if antwort is not None:
        vertrag.gea_jahr(antwort.model_dump(mode="json"))
    return antwort, monate


# ------------------------------------------------------------------ Schema (5.3 Nr. 2)

def test_beispiel_aus_dem_vertrag_ist_gueltig():
    daten = gea.roh_pruefen(BEISPIEL, "gea-demo-sonnenhof", 2026)
    assert (daten.name, daten.wohnungen, daten.aktiv_seit, daten.monate[0].monat) == (
        "Haus Sonnenhof", 6, date(2025, 4, 1), "2026-01")
    antwort, _ = gea.jahr_auswerten(daten, HEUTE)
    assert antwort.monate[0].genutzt_prozent == 77.9           # rechnet die App selbst: 231,0 / 296,4


@pytest.mark.parametrize("feld", ["version", "name", "jahr", "aktiv_seit", "wohnungen", "datenstand", "monate"])
def test_pflichtfelder(feld):
    daten = roh()
    del daten[feld]
    with pytest.raises(GeaFehler, match=rf"^Schema ungültig \(1 Fehler in {feld}\)$"):
        gea.roh_pruefen(daten, SCHLUESSEL, 2026)


@pytest.mark.parametrize("anders", [
    {"version": 2}, {"wohnungen": 0}, {"name": ""}, {"aufteilung": "gleich"}, {"tarif_eur_kwh": -0.1},
    {"monate": [monat(2026, 1, abgegeben=-5.0)]}, {"monate": [monat(2026, 1, im_haus=float("nan"))]},
    {"monate": [monat(2026, 1, monat="2026-13")]}, {"monate": [monat(2026, 1)] * 13},
])
def test_ungueltige_werte_ohne_werte_in_der_meldung(anders):
    with pytest.raises(GeaFehler) as fehler:
        gea.roh_pruefen(roh(**anders), SCHLUESSEL, 2026)
    assert str(fehler.value).startswith("Schema ungültig (")
    assert "-5" not in str(fehler.value) and "nan" not in str(fehler.value).lower()


def test_standardwerte():
    daten = roh()
    for feld in ("aufteilung", "messkonzept", "tarif_eur_kwh", "schluessel"):
        del daten[feld]
    geprueft = gea.roh_pruefen(daten, SCHLUESSEL, 2026)
    assert (geprueft.aufteilung, geprueft.messkonzept, geprueft.tarif_eur_kwh) == ("dynamisch", "unbekannt", 0.0)


def test_unbekannte_felder_fallen_weg():
    daten = roh(eda_gemeinschaft_id="AT00999900000000000000000RC100001",
                zaehlpunkte=["AT0030000000000000000000000012345"],
                monate=[monat(2026, m, wohnungen_einzeln=[{"wohnung": "Top 3", "kwh": 123.4}]) for m in range(1, 12)])
    daten["datenstand"]["bearbeiter"] = "Frau Muster"
    geprueft = gea.roh_pruefen(daten, SCHLUESSEL, 2026)
    assert "eda_gemeinschaft_id" not in geprueft.model_dump() and "wohnungen_einzeln" not in geprueft.monate[0].model_dump()
    antwort, _ = gea.jahr_auswerten(geprueft, HEUTE)
    text = antwort.model_dump_json()
    for verboten in ("AT0099", "AT0030", "Top 3", "123.4", "Frau Muster", "zaehlpunkt", "einzeln"):
        assert verboten not in text


@pytest.mark.parametrize("daten, schluessel, jahr, meldung", [
    (roh(jahr=2025), SCHLUESSEL, 2026, "falsches Jahr"),
    (roh(schluessel="gea-anders"), SCHLUESSEL, 2026, "falscher Schlüssel"),
    (roh(name="AT 003000 Haus"), SCHLUESSEL, 2026, "Anzeigename sieht aus wie ein Zählpunkt"),
])
def test_falsches_jahr_schluessel_oder_zaehlpunkt_als_name(daten, schluessel, jahr, meldung):
    with pytest.raises(GeaFehler, match=meldung):
        gea.roh_pruefen(daten, schluessel, jahr)


def test_json_und_schluessel_pruefen():
    with pytest.raises(GeaFehler, match="kein gültiges JSON"):
        gea._json_pruefen(b"{kaputt", SCHLUESSEL, 2026)
    with pytest.raises(GeaFehler, match="Antwort zu groß"):
        gea._json_pruefen(b" " * (gea.HOECHSTENS_BYTES + 1), SCHLUESSEL, 2026)
    for schluessel in ("../geheim", "gea/test", "", "x" * 65, "gea test"):
        with pytest.raises(GeaFehler, match="ungültiger GEA-Schlüssel"):
            gea.schluessel_pruefen(schluessel)


# ------------------------------------------------------------------ Auswertung, Schutzregeln (5.3 Nr. 2, 4, 8)

def test_jahr_auswerten_summe_monate_und_fusszeile():
    antwort, monate = auswerten(roh(monate=[monat(2026, m) for m in range(1, 12)]
                                    + [monat(2026, 12, abgegeben=300.0, im_haus=250.0, verbrauch=900.0,
                                             tage_mit_daten=18, vollstaendig=False)]))
    s = antwort.summe
    assert (s.abgegeben_kwh, s.im_haus_genutzt_kwh, s.ins_netz_kwh, s.verbrauch_wohnungen_kwh) == (
        11300.0, 4650.0, 6650.0, 17400.0)
    assert (s.genutzt_prozent, s.deckung_prozent, s.von, s.bis, s.vollstaendig) == (
        41.2, 26.7, date(2026, 1, 1), date(2026, 12, 18), False)
    assert [m.endgueltig for m in monate] == [True] * 11 + [False]
    assert antwort.monate[-1].bis == date(2026, 12, 18) and antwort.monate[0].bis == date(2026, 1, 31)
    assert antwort.fusszeile == "Werte des Netzbetreibers, Daten bis 30. November 2026. Dezember vorläufig."
    assert antwort.gea.datenstand.hinweis == "Dezember noch vorläufig."
    assert antwort.gea.datenstand.endgueltig_bis == date(2026, 11, 30)
    assert antwort.bester_monat.von == date(2026, 1, 1)               # Gleichstand: der frühere Monat
    assert antwort.gea.rolle == "betreiber"


def test_unter_3_wohnungen_weder_verbrauch_noch_deckung():
    daten = roh(wohnungen=2, summe={"abgegeben_kwh": 11000.0, "im_haus_genutzt_kwh": 4400.0, "ins_netz_kwh": 6600.0,
                                    "verbrauch_wohnungen_kwh": 16500.0})
    antwort, _ = auswerten(daten)
    for bilanz in (antwort.summe, *antwort.monate):
        assert (bilanz.verbrauch_wohnungen_kwh, bilanz.deckung_prozent) == (None, None)
        assert bilanz.genutzt_prozent == 40.0
    antwort, _ = auswerten(roh(wohnungen=3))
    assert (antwort.summe.verbrauch_wohnungen_kwh, antwort.summe.deckung_prozent) == (16500.0, 26.7)


def test_unstimmige_monate_und_summen(caplog):
    monate = [monat(2026, m) for m in range(1, 12)]
    monate[2] = {**monat(2026, 3, abgegeben=500.0, im_haus=600.0), "ins_netz_kwh": 0.0}   # fällt weg
    monate[3] = {**monat(2026, 4), "ins_netz_kwh": 900.0}                         # nur Warnung
    with caplog.at_level(logging.WARNING, logger="energie.gea"):
        antwort, _ = auswerten(roh(monate=monate, summe={"abgegeben_kwh": 20000.0, "im_haus_genutzt_kwh": 9000.0,
                                                         "ins_netz_kwh": 11000.0}))
    assert [b.von.month for b in antwort.monate] == [1, 2, 4, 5, 6, 7, 8, 9, 10, 11]
    assert antwort.summe.abgegeben_kwh == 10000.0                                  # Σ Monate statt der Summe
    assert caplog.messages == ["GEA-Monat 2026-03 ausgelassen: im Haus genutzt größer als abgegeben",
                               "GEA-Monat 2026-04: abgegeben, im Haus und ins Netz passen nicht zusammen",
                               "GEA-Summe 2026 weicht mehr als 1 % von den Monaten ab; es gelten die Monate"]
    for zahl in ("500", "600", "900", "20000", "9000"):                            # nie GEA-Zahlen ins Protokoll
        assert zahl not in caplog.text
    knapp = {"abgegeben_kwh": 11050.0, "im_haus_genutzt_kwh": 4420.0, "ins_netz_kwh": 6630.0, "tage_mit_daten": 330}
    antwort, _ = auswerten(roh(summe=knapp))                                       # unter 1 %: die Summe gilt
    assert (antwort.summe.abgegeben_kwh, antwort.summe.tage_mit_daten) == (11050.0, 330)


@pytest.mark.parametrize("daten_bis, heute, ergebnis", [
    (date(2026, 11, 30), date(2026, 12, 17), True),       # Monatsende + 17 Tage
    (date(2026, 11, 30), date(2026, 12, 16), False),
    (date(2026, 11, 29), date(2027, 1, 31), False),       # Werte nicht bis zum Monatsende
    (None, date(2027, 1, 31), False),
])
def test_endgueltig_nach_17_tagen_mit_vollstaendigen_werten(daten_bis, heute, ergebnis):
    assert gea.endgueltig(date(2026, 11, 30), daten_bis, heute) is ergebnis


def test_letztes_endgueltiges_monatsende_und_mehrere_vorlaeufige_monate():
    assert gea.letztes_endgueltiges_monatsende(date(2026, 11, 30), HEUTE, date(2025, 4, 1)) == date(2026, 11, 30)
    assert gea.letztes_endgueltiges_monatsende(date(2026, 11, 30), date(2026, 12, 10), date(2025, 4, 1)) == \
        date(2026, 10, 31)
    assert gea.letztes_endgueltiges_monatsende(date(2026, 12, 5), HEUTE, date(2025, 4, 1)) == date(2026, 11, 30)
    assert gea.letztes_endgueltiges_monatsende(date(2026, 11, 30), HEUTE, date(2026, 12, 1)) is None
    daten = roh(monate=[monat(2026, m) for m in range(1, 13)])
    daten["datenstand"].update(daten_bis="2026-10-31", endgueltig_bis="2026-10-31")
    antwort, _ = auswerten(daten)
    assert antwort.fusszeile == "Werte des Netzbetreibers, Daten bis 31. Oktober 2026. November und Dezember vorläufig."
    assert antwort.gea.datenstand.hinweis == "November und Dezember noch vorläufig."
    antwort, _ = auswerten(daten, heute=date(2026, 11, 10))
    assert antwort.fusszeile.endswith("Oktober, November und Dezember vorläufig.")


FAKTEN_2026 = [
    ("F1", "§ 71 Abs. 4 ElWG; Koordinationsstelle für Energiegemeinschaften: Messung und Aufteilung",
     "https://energiegemeinschaften.gv.at/messung-und-aufteilung/"),
    ("F5", "Koordinationsstelle für Energiegemeinschaften: Laufender Betrieb – GEA, Stand 02.10.2026",
     "https://energiegemeinschaften.gv.at/laufender-betrieb-gea/"),
    ("F6", "Koordinationsstelle: FAQs zum ElWG, 4.6, Stand 24.11.2026", "https://energiegemeinschaften.gv.at/faqs-zum-elwg/"),
    ("F7", "Koordinationsstelle: FAQs zum ElWG, 4.6, Stand 24.11.2026", "https://energiegemeinschaften.gv.at/faqs-zum-elwg/"),
    ("F9", "Koordinationsstelle: Datenaustausch und Verwaltung über die EDA Infrastruktur, Stand 19.10.2026",
     "https://energiegemeinschaften.gv.at/registrierung-in-der-eda-infrastruktur/"),
]


def test_fakten_2026_und_2027():
    assert [(f.id, f.quelle, f.url) for f in gea.fakten(2026, "dynamisch")] == FAKTEN_2026
    assert [f.id for f in gea.fakten(2026, "statisch")] == ["F5", "F6", "F7", "F9"]       # F1 nur dynamisch
    ab_2027 = gea.fakten(2027, "dynamisch")
    assert [f.id for f in ab_2027] == ["F1", "F6a", "F9"]
    assert ab_2027[1].quelle == "Unternehmensserviceportal: Elektrizitätsabgabe"
    assert ab_2027[1].url == ("https://www.usp.gv.at/steuern-finanzen/weitere-steuern-und-abgaben/"
                              "verbrauchsteuern_und_energieabgaben/elektrizitaetsabgabe.html")
    assert ab_2027[1].text.startswith("Seit 1. Jänner 2027")
    for fakt in gea.fakten(2026, "dynamisch") + ab_2027:
        assert fakt.text and "!" not in fakt.text and fakt.url.startswith("https://")
    antwort, _ = auswerten(roh(jahr=2027, monate=[monat(2027, 1)]), heute=date(2027, 2, 20))
    assert [f.id for f in antwort.fakten] == ["F1", "F6a", "F9"]


# ------------------------------------------------------------------ Demo-Quelle (5.3 Nr. 9)

@pytest.mark.parametrize("heute, daten_bis, werte_bis", [
    (date(2026, 12, 21), date(2026, 11, 30), date(2026, 12, 18)),
    (date(2026, 12, 17), date(2026, 11, 30), date(2026, 12, 14)),
    (date(2026, 12, 16), date(2026, 10, 31), date(2026, 12, 13)),
    (date(2027, 1, 5), date(2026, 11, 30), date(2027, 1, 2)),
])
def test_demo_datenstand(heute, daten_bis, werte_bis):
    assert GeaDemo.datenstand(heute) == (daten_bis, werte_bis)


def test_demo_haus_sonnenhof(feste_zeit):
    feste_zeit(JETZT)
    quelle = GeaDemo(DEMO_QUELLE)
    daten = asyncio.run(quelle.jahr("gea-demo-sonnenhof", 2026))
    assert (daten.name, daten.wohnungen, daten.aufteilung, daten.messkonzept, daten.tarif_eur_kwh) == (
        "Haus Sonnenhof", 6, "dynamisch", "huawei_hinter_allgemeinzaehler", 0.0)
    assert (daten.datenstand.quelle, daten.datenstand.daten_bis, daten.datenstand.werte_bis) == (
        "demo", date(2026, 11, 30), date(2026, 12, 18))
    assert daten.datenstand.eingelesen_am == datetime(2026, 12, 21, 6, 10, tzinfo=WIEN)
    assert [m.monat for m in daten.monate] == [f"2026-{m:02d}" for m in range(1, 13)]
    assert [m.vollstaendig for m in daten.monate] == [True] * 11 + [False]
    assert daten.monate[-1].tage_mit_daten == 18
    for m in daten.monate:
        assert 0 < m.im_haus_genutzt_kwh <= m.abgegeben_kwh
        assert m.ins_netz_kwh == pytest.approx(m.abgegeben_kwh - m.im_haus_genutzt_kwh, abs=0.11)
    assert asyncio.run(quelle.jahr("gea-demo-sonnenhof", 2026)) == daten       # deterministisch je Datum
    vorjahr = asyncio.run(quelle.jahr("gea-demo-sonnenhof", 2025))
    assert vorjahr.monate[0].monat == "2025-04" and vorjahr.aktiv_seit == date(2025, 4, 1)
    assert asyncio.run(quelle.jahr("gea-demo-sonnenhof", 2024)) is None       # vor aktiv_seit
    assert asyncio.run(quelle.jahr("gea-anders", 2026)) is None


# ------------------------------------------------------------------ Datei-Quelle

def test_datei_quelle(tmp_path):
    ordner = tmp_path / "gea"
    ordner.mkdir()
    quelle = GeaDatei(ordner)
    assert asyncio.run(quelle.jahr(SCHLUESSEL, 2026)) is None                  # keine Datei: keine Daten
    (ordner / "gea-gea-test-2026.json").write_text(json.dumps(roh()), encoding="utf-8")
    assert asyncio.run(quelle.jahr(SCHLUESSEL, 2026)).name == "Haus am Bach"
    (ordner / "gea-gea-test-2025.json").write_text("{kaputt", encoding="utf-8")
    with pytest.raises(GeaFehler, match="kein gültiges JSON"):
        asyncio.run(quelle.jahr(SCHLUESSEL, 2025))
    (ordner / "gea-gea-test-2024.json").mkdir()                                # nicht lesbar
    with pytest.raises(GeaFehler, match="Datei nicht lesbar"):
        asyncio.run(quelle.jahr(SCHLUESSEL, 2024))
    with pytest.raises(GeaFehler, match="ungültiger GEA-Schlüssel"):
        asyncio.run(quelle.jahr("../gea", 2026))


def test_quelle_aus_config(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(config, "GEA_QUELLE", "datei")
    monkeypatch.setattr(config, "GEA_ORDNER", None)
    assert gea.quelle_aus_config(None).ordner == config.DATEN_ORDNER / "gea"
    monkeypatch.setattr(config, "GEA_ORDNER", tmp_path)
    assert gea.quelle_aus_config(None).ordner == tmp_path
    monkeypatch.setattr(config, "GEA_QUELLE", "aus")
    assert gea.quelle_aus_config(None) is None
    monkeypatch.setattr(config, "GEA_QUELLE", "http")
    monkeypatch.setattr(config, "GEA_URL", PLATTFORM)
    monkeypatch.setattr(config, "GEA_TOKEN", "")
    with caplog.at_level(logging.WARNING, logger="energie.gea"):
        assert gea.quelle_aus_config(None) is None
    assert caplog.messages == ["GEA_QUELLE=http ohne GEA_URL oder GEA_TOKEN: keine GEA-Daten"]
    monkeypatch.setattr(config, "GEA_TOKEN", TOKEN)
    quelle = gea.quelle_aus_config(None)
    assert isinstance(quelle, GeaHttp) and TOKEN not in repr(quelle) and TOKEN not in str(quelle)


# ------------------------------------------------------------------ Plattform (HTTP, nur mit respx)

def adresse(jahr=2026, schluessel=SCHLUESSEL) -> str:
    return f"{PLATTFORM}/api/v1/gea/{schluessel}/jahr/{jahr}"


def test_http_quelle_mit_bearer_token():
    quelle = GeaHttp(PLATTFORM + "/", TOKEN)
    with respx.mock(assert_all_called=False) as nachbildung:
        route = nachbildung.get(adresse()).mock(return_value=httpx.Response(200, json=roh()))
        nachbildung.get(adresse(2025)).mock(return_value=httpx.Response(404))
        assert asyncio.run(quelle.jahr(SCHLUESSEL, 2026)).name == "Haus am Bach"
        assert asyncio.run(quelle.jahr(SCHLUESSEL, 2025)) is None              # 404: keine Daten
    anfrage = route.calls.last.request
    assert anfrage.headers["Authorization"] == f"Bearer {TOKEN}"
    assert anfrage.headers["Accept"] == "application/json"
    assert anfrage.url == adresse()


@pytest.mark.parametrize("antwort, meldung", [
    (httpx.Response(500, text=f"Fehler mit {TOKEN}"), "Status 500"),
    (httpx.Response(401), "Status 401"),
    (httpx.Response(302, headers={"Location": "https://anders.test/"}), "Status 302"),   # keine Weiterleitung
    (httpx.Response(200, text="<html>"), "kein gültiges JSON"),
    (httpx.Response(200, content=b"{" + b" " * gea.HOECHSTENS_BYTES + b"}"), "Antwort zu groß"),
    (httpx.Response(200, json=roh(jahr=2025)), "falsches Jahr"),
    (httpx.ConnectError("keine Verbindung"), "Netzfehler ConnectError"),
    (httpx.ReadTimeout("zu langsam"), "Netzfehler ReadTimeout"),
])
def test_http_fehler_ohne_token(antwort, meldung):
    quelle = GeaHttp(PLATTFORM, TOKEN)
    with respx.mock(assert_all_called=False) as nachbildung:
        route = nachbildung.get(adresse())
        if isinstance(antwort, Exception):
            route.mock(side_effect=antwort)
        else:
            route.mock(return_value=antwort)
        with pytest.raises(GeaFehler) as fehler:
            asyncio.run(quelle.jahr(SCHLUESSEL, 2026))
    assert str(fehler.value) == meldung and TOKEN not in str(fehler.value)


def test_http_nur_mit_https():
    with pytest.raises(GeaFehler, match="https"):
        GeaHttp("http://plattform.test", TOKEN)


def test_zwischenspeicher_24_stunden_vorjahre_7_tage_fehler_1_stunde(feste_zeit, caplog):
    zeit = feste_zeit(JETZT)
    quelle = GeaHttp(PLATTFORM, TOKEN)
    with respx.mock(assert_all_called=False) as nachbildung, caplog.at_level(logging.DEBUG):
        laufend = nachbildung.get(adresse()).mock(return_value=httpx.Response(200, json=roh()))
        vorjahr = nachbildung.get(adresse(2025)).mock(return_value=httpx.Response(200, json=roh(jahr=2025)))
        kaputt = nachbildung.get(adresse(2024)).mock(return_value=httpx.Response(503))
        for _ in range(3):
            for jahr in (2026, 2025, 2024):
                asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, jahr))
        assert (laufend.call_count, vorjahr.call_count, kaputt.call_count) == (1, 1, 1)
        zeit.vor(minutes=59)
        asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, 2024))
        assert kaputt.call_count == 1
        zeit.vor(minutes=1)                                                      # Fehler: nach 1 h neu
        asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, 2024))
        assert kaputt.call_count == 2
        zeit.vor(hours=22, minutes=59)
        asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, 2026))
        assert laufend.call_count == 1
        zeit.vor(minutes=1)                                                      # laufendes Jahr: nach 24 h neu
        assert asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, 2026)).name == "Haus am Bach"
        assert laufend.call_count == 2
        asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, 2025))
        assert vorjahr.call_count == 1
        zeit.vor(days=6)                                                         # Vorjahr: 7 Tage
        asyncio.run(gea.roh_laden(quelle, SCHLUESSEL, 2025))
        assert vorjahr.call_count == 2
    assert "GEA-Daten für gea-test/2024 nicht verwendbar: Status 503" in caplog.messages
    assert TOKEN not in caplog.text and "Haus am Bach" not in caplog.text


# ------------------------------------------------------------------ Über die API (5.3 Nr. 1, 5)

@pytest.fixture
def app_mit(feste_zeit, starten, monkeypatch):
    """App am 21.12.2026 mit GEA-Einstellungen; liefert einen angemeldeten TestClient."""
    feste_zeit(JETZT)

    def starten_mit(**einstellungen):
        for name, wert in einstellungen.items():
            monkeypatch.setattr(config, name, wert)
        app = erstelle_app(datenquelle=DEMO_QUELLE)
        app.state.quelle.zeitbudget = 60
        client = starten(app=app)
        anmelden(client)
        return client

    return starten_mit


def einblicke_von(client, anlage_id="demo-3") -> dict:
    antwort = client.get(f"/api/anlagen/{anlage_id}/einblicke")
    assert antwort.status_code == 200, antwort.text
    vertrag.einblicke(antwort.json())
    return antwort.json()


def test_plattform_ueber_die_api(app_mit, caplog):
    client = app_mit(GEA_QUELLE="http", GEA_URL=PLATTFORM, GEA_TOKEN=TOKEN)
    plattform_roh = roh(schluessel="gea-demo-sonnenhof", tarif_eur_kwh=0.08)
    with respx.mock(assert_all_called=False) as nachbildung, caplog.at_level(logging.DEBUG):
        route = nachbildung.get(adresse(schluessel="gea-demo-sonnenhof")).mock(
            return_value=httpx.Response(200, json=plattform_roh))
        nachbildung.get(adresse(2025, "gea-demo-sonnenhof")).mock(return_value=httpx.Response(404))
        nachbildung.route(host="plattform.test").mock(return_value=httpx.Response(404))
        daten = einblicke_von(client)
        jahr = client.get("/api/anlagen/demo-3/jahr").json()
    assert route.call_count == 1                                       # /jahr nutzt den Zwischenspeicher
    assert route.calls.last.request.headers["Authorization"] == f"Bearer {TOKEN}"
    assert daten["gea"]["gea"]["name"] == "Haus am Bach" and daten["gea"]["summe"]["abgegeben_kwh"] == 11000.0
    assert daten["annahmen"]["hinweis"].endswith("Strom für die Wohnungen im Haus zählt mit dem GEA-Preis von 8 ct "
                                                 "je kWh.")
    vertrag.jahresrueckblick(jahr)
    assert jahr["gea"]["summe"] == daten["gea"]["summe"]
    assert TOKEN not in caplog.text and "11000" not in caplog.text


@pytest.mark.parametrize("antwort", [httpx.Response(500), httpx.Response(200, json={"version": 1}),
                                     httpx.ConnectError("keine Verbindung")])
def test_plattform_fehler_einblicke_ohne_gea(app_mit, caplog, antwort):
    client = app_mit(GEA_QUELLE="http", GEA_URL=PLATTFORM, GEA_TOKEN=TOKEN)
    with respx.mock(assert_all_called=False) as nachbildung, caplog.at_level(logging.DEBUG):
        route = nachbildung.route(host="plattform.test")
        if isinstance(antwort, Exception):
            route.mock(side_effect=antwort)
        else:
            route.mock(return_value=antwort)
        daten = einblicke_von(client)
        jahr = client.get("/api/anlagen/demo-3/jahr")
    assert jahr.status_code == 200 and jahr.json()["gea"] is None and daten["gea"] is None
    assert daten["annahmen"]["hinweis"].endswith(gea.SATZ_OHNE_GEA)
    gemeinschaft = next(k for k in daten["stufen"]["kategorien"] if k["schluessel"] == "gemeinschaft")
    assert (gemeinschaft["wert"], gemeinschaft["stufe"]) == (None, None)      # ohne Daten keine Stufe
    assert any(m.startswith("GEA-Daten für gea-demo-sonnenhof/2026 nicht verwendbar") for m in caplog.messages)
    assert TOKEN not in caplog.text


def test_datei_ueber_die_api_und_ohne_zuordnung_keine_gea(app_mit, tmp_path):
    (tmp_path / "gea-gea-demo-sonnenhof-2026.json").write_text(
        json.dumps(roh(schluessel="gea-demo-sonnenhof", wohnungen=2)), encoding="utf-8")
    client = app_mit(GEA_QUELLE="datei", GEA_ORDNER=tmp_path)
    daten = einblicke_von(client)
    assert daten["gea"]["gea"]["wohnungen"] == 2 and daten["gea"]["summe"]["deckung_prozent"] is None
    assert einblicke_von(client, "demo-1")["gea"] is None                 # nicht in GEA_ZUORDNUNG


def test_vorteil_mit_und_ohne_gea(app_mit):
    mit = einblicke_von(app_mit())
    gea.zuruecksetzen()
    ohne = einblicke_von(app_mit(GEA_QUELLE="aus"))
    assert ohne["gea"] is None and ohne["annahmen"]["hinweis"].endswith(gea.SATZ_OHNE_GEA)
    # Tarif 0: Strom an die Wohnungen bringt keine Vergütung, der Vorteil ist kleiner
    assert mit["vorteil_jahr_eur"] < ohne["vorteil_jahr_eur"]
    assert mit["vorteil_heute_eur"] <= ohne["vorteil_heute_eur"]


# ------------------------------------------------------------------ Vorteil-Korrektur (5.3 Nr. 5)

def gea_monat(jahr, m, abgegeben, im_haus) -> GeaMonat:
    beginn = date(jahr, m, 1)
    bilanz = GeaBilanz(von=beginn, bis=beginn, abgegeben_kwh=abgegeben, im_haus_genutzt_kwh=im_haus,
                       ins_netz_kwh=abgegeben - im_haus, tage_mit_daten=1, vollstaendig=True)
    return GeaMonat(beginn, bilanz, True)


def auswertung(messkonzept="huawei_hinter_allgemeinzaehler", tarif=0.0) -> GeaAuswertung:
    return GeaAuswertung(jahre={}, monate=[gea_monat(2026, 1, 1000.0, 400.0), gea_monat(2026, 2, 800.0, 400.0)],
                         aktiv_seit=date(2026, 1, 1), tarif_eur_kwh=tarif, messkonzept=messkonzept,
                         daten_bis=date(2026, 2, 28))


def test_anteil_je_monat():
    a = auswertung()
    assert a.anteil(date(2025, 12, 31)) == (0.0, 0.0)               # vor aktiv_seit
    assert a.anteil(date(2026, 1, 15)) == (0.4, 0.0)
    assert a.anteil(date(2026, 2, 1)) == (0.5, 0.0)
    assert a.anteil(date(2026, 5, 1)) == (0.5, 0.0)                 # ohne Daten: q des letzten Monats


def test_vorteil_korrektur(monkeypatch):
    monkeypatch.setattr(config, "BEZUGSPREIS_EUR_KWH", 0.30)
    monkeypatch.setattr(config, "EINSPEISEVERGUETUNG_EUR_KWH", 0.08)
    tage = [bilanz_berechnen(date(2026, 1, 10), 15.0, 12.0, 7.0, 10.0)]      # 5 kWh selbst, 10 kWh eingespeist
    assert einblicke.vorteil_eur(tage) == pytest.approx(5 * 0.30 + 10 * 0.08)
    assert einblicke.vorteil_eur(tage, auswertung()) == pytest.approx(5 * 0.30 + 10 * 0.6 * 0.08)
    assert einblicke.vorteil_eur(tage, auswertung(tarif=0.12)) == pytest.approx(5 * 0.30 + 10 * (0.6 * 0.08 + 0.4 * 0.12))
    anders = auswertung(messkonzept="huawei_im_vorzaehlerfeld")
    assert einblicke.vorteil_eur(tage, anders) == pytest.approx(5 * 0.30 + 10 * 0.08)
    assert anders.satz() == "Der Vorteil ist ohne die Gemeinschaftliche Erzeugungsanlage gerechnet."
    assert auswertung().satz() == "Strom für die Wohnungen im Haus zählt mit dem GEA-Preis von 0 ct je kWh."
    assert auswertung(tarif=0.125).satz() == "Strom für die Wohnungen im Haus zählt mit dem GEA-Preis von 12,5 ct je kWh."
    leer = copy.copy(auswertung())
    leer.monate = []
    assert not leer.vorteil_korrigiert


def test_auswertung_ohne_zuordnung_oder_quelle(monkeypatch, feste_zeit):
    feste_zeit(JETZT)
    assert asyncio.run(gea.auswertung(None, "demo-1", [2026])) is None
    monkeypatch.setattr(config, "GEA_QUELLE", "aus")
    assert asyncio.run(gea.auswertung(None, "demo-3", [2026])) is None
    jahre = asyncio.run(gea.auswertung(None, "demo-3", [2024, 2025, 2026], quelle=GeaDemo(DEMO_QUELLE)))
    assert sorted(jahre.jahre) == [2025, 2026] and jahre.daten_bis == date(2026, 11, 30)
    assert jahre.monate[0].beginn == date(2025, 4, 1) and jahre.vorteil_korrigiert
    assert jahre.jahre[2026].summe.genutzt_prozent == 36.1
    assert asyncio.run(gea.auswertung(None, "demo-3", [], quelle=GeaDemo(DEMO_QUELLE))) is None


def test_auswertung_fehler_der_quelle_gefaehrden_nichts(feste_zeit, caplog):
    feste_zeit(JETZT)

    class Kaputt:
        async def jahr(self, schluessel, jahr):
            raise RuntimeError(f"geheim {TOKEN}")

    with caplog.at_level(logging.WARNING, logger="energie.gea"):
        assert asyncio.run(gea.auswertung(None, "demo-3", [2026], quelle=Kaputt())) is None
    assert caplog.messages == ["GEA-Daten für gea-demo-sonnenhof/2026 nicht verwendbar: RuntimeError"]
    assert timedelta(hours=1) == gea.CACHE_FEHLER
