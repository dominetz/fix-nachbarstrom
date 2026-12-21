"""Anonymer Vergleich als Bänder (VERTRAG-GEMEINSCHAFT.md 5.2, Texte 7.1; Rolle B1).

Bandfunktion mit erfundenen Quantil-Tabellen, Story- und Gemeinsam-Folie, die mitgelieferte Demo-Flotte und
der Wochenlauf mit einer kleinen erfundenen Flotte im tmp-Ordner (nie im Repo, keine fremden Adressen).
"""
import asyncio
import json
import logging
import stat
from datetime import UTC, date, datetime, timedelta

import pytest
import vertrag
from fastapi.testclient import TestClient

from energie import auth, config, vergleich
from energie.demo import DemoDatenquelle
from energie.main import erstelle_app
from energie.modelle import (
    Anlage,
    Kategorie,
    Monatsverlauf,
    Vergleichsband,
    bilanz_berechnen,
)

WIEN = config.ZEITZONE
NBSP = "\N{NO-BREAK SPACE}"
HEUTE = date(2026, 12, 21)                          # ein Montag
STAND = HEUTE
GLEICH = tuple(float(i) for i in range(1, 100))     # P_i = i, also F(v) = v zwischen P1 und P99
ERKLAERUNG = ("Neu berechnet jeden Montag. Sie sehen nur Ihre eigene Einordnung, niemand sieht Ihre Werte. "
              "In den Einstellungen können Sie den Vergleich ausschalten.")


def tabelle(n=300, p=GLEICH, median=50.0) -> vergleich.Tabelle:
    return vergleich.Tabelle(n=n, p=tuple(p), median=median)


def tabellen(eintraege=None, *, beispieldaten=False, gemeinsam=None) -> vergleich.Tabellen:
    return vergleich.Tabellen(beispieldaten=beispieldaten, stand=STAND, tabellen=eintraege or {},
                              gemeinsam=gemeinsam)


def einordnen(wert, n=300, gruppe="alle", median=50.0, **art) -> Vergleichsband:
    band = vergleich.einordnen(wert, tabelle(n, median=median), gruppe, tabellen(**art))
    vertrag.vergleichsband(band.model_dump(mode="json"))
    return band


# ------------------------------------------------------------------ Rang und Band (5.2 Nr. 1)

def test_rang_linear_interpoliert_mit_raendern():
    assert vergleich.rang(50.5, GLEICH) == 50.5
    assert vergleich.rang(1.0, GLEICH) == 1.0
    assert vergleich.rang(0.99, GLEICH) == 0.5           # unter P1
    assert vergleich.rang(99.0, GLEICH) == 99.5          # ab P99
    assert vergleich.rang(250.0, GLEICH) == 99.5
    assert vergleich.rang(5.0, tuple(2.0 * i for i in range(1, 100))) == 2.5
    # Gleiche Perzentile (viele Anlagen mit demselben Wert): oberer Rang, keine Division durch null
    stufig = (0.0,) * 60 + tuple(float(i) for i in range(1, 40))
    assert vergleich.rang(0.0, stufig) == 60.0


@pytest.mark.parametrize("wert, n, band", [
    (99.6, 300, 1),       # ab P99: r = 0,5; 1 · 300 = 300 reicht
    (99.6, 299, 2),       # 1 · 299 < 300
    (99.6, 129, 5),       # 2 · 129 < 300 ≤ 5 · 129
    (99.6, 20, 15),       # kleinste erlaubte Gruppe: 10 · 20 < 300 ≤ 15 · 20
    (80.5, 300, 20),      # r = 19,5
    (80.0, 300, 20),      # r = 20: die Grenze gehört zum Band
    (79.9, 300, 25),      # r = 20,1
    (60.0, 300, 40),      # r = 40: letztes Band
])
def test_band_kleinstes_p_mit_mindestens_drei_anlagen(wert, n, band):
    ergebnis = einordnen(wert, n)
    assert (ergebnis.band_prozent, ergebnis.text) == (band, f"Top {band} % aller Anlagen")
    assert not ergebnis.obere_haelfte and ergebnis.median_text is None


@pytest.mark.parametrize("wert", [59.9, 55.0, 50.0])     # r = 40,1 / 45 / 50
def test_obere_haelfte_zwischen_40_und_50(wert):
    ergebnis = einordnen(wert, gruppe="mit_speicher")
    assert (ergebnis.band_prozent, ergebnis.obere_haelfte) == (None, True)
    assert ergebnis.text == "Obere Hälfte der Anlagen mit Speicher" and ergebnis.median_text is None


@pytest.mark.parametrize("wert, gruppe, median, satz", [
    (49.9, "alle", 58.4, "FIX-PV-Anlagen liegen meist um 60 %."),          # r = 50,1
    (0.5, "alle", 48.4, "FIX-PV-Anlagen liegen meist um 50 %."),           # unter P1: r = 99,5
    (30.0, "ohne_speicher", 57.4, "Ähnliche Anlagen liegen meist um 55 %."),
    (30.0, "mit_speicher", 57.5, "Ähnliche Anlagen liegen meist um 60 %."),  # …5 vom Nullpunkt weg
])
def test_unter_dem_median_nur_der_gerundete_median(wert, gruppe, median, satz):
    ergebnis = einordnen(wert, gruppe=gruppe, median=median)
    assert (ergebnis.text, ergebnis.band_prozent, ergebnis.obere_haelfte) == (None, None, False)
    assert ergebnis.median_text == satz


def test_gruppentexte_und_erklaerung():
    assert einordnen(80.0, gruppe="ohne_speicher").text == "Top 20 % der Anlagen ohne Speicher"
    band = einordnen(80.0, n=129, gruppe="mit_speicher")
    assert (band.gruppe, band.gruppe_gerundet, band.stand) == ("mit_speicher", 130, STAND)
    assert band.erklaerung == f"Verglichen mit rund 130 FIX-PV-Anlagen mit Speicher. {ERKLAERUNG}"
    assert einordnen(80.0, n=1234).erklaerung == f"Verglichen mit rund 1{NBSP}230 FIX-PV-Anlagen. {ERKLAERUNG}"
    assert [einordnen(80.0, n=n).gruppe_gerundet for n in (20, 21, 24, 25)] == [20, 20, 20, 30]
    demo = einordnen(80.0, beispieldaten=True, gemeinsam={"jahr": 2025, "haushalte": 300, "pv_mwh": 2781.9})
    assert demo.erklaerung == (f"Verglichen mit rund 300 FIX-PV-Anlagen. {ERKLAERUNG} "
                               "In der Demo sind es 300 erfundene Anlagen.")


# ------------------------------------------------------------------ Gruppen und Suche (5.2 Nr. 2, 3)

def test_gruppen_unter_20_entfallen():
    eintraege = {"unabhaengigkeit|*|mit_speicher": tabelle(n=19), "unabhaengigkeit|*|alle": tabelle(n=300)}
    baender, hinweis = vergleich.vergleich("unabhaengigkeit", "laufend", 80.0, ["mit_speicher", "alle"],
                                           tabellen(eintraege))
    assert [(b.gruppe, b.text) for b in baender] == [("alle", "Top 20 % aller Anlagen")] and hinweis is None


def test_alle_gruppen_zu_klein_oder_ohne_tabelle_gibt_den_hinweis():
    zu_klein = tabellen({"winter|*|ohne_speicher": tabelle(n=19), "winter|*|alle": tabelle(n=19)})
    erwartet = ([], "Für einen Vergleich sind noch zu wenige ähnliche Anlagen dabei.")
    assert vergleich.vergleich("winter", "2025-26", 30.0, ["ohne_speicher", "alle"], zu_klein) == erwartet
    assert vergleich.vergleich("solar_laden", "laufend", 30.0, ["alle"], zu_klein) == erwartet
    assert vergleich.vergleich("winter", "2025-26", 30.0, ["alle"], None) == erwartet
    assert vergleich.vergleich("winter", "2025-26", None, ["alle"], zu_klein) == ([], None)   # kein Wert


def test_suche_erst_genauer_zeitraum_dann_stern():
    t = tabellen({"winter|2025-26|alle": tabelle(n=300), "winter|*|alle": tabelle(n=200)})
    assert t.suchen("winter", "2025-26", "alle").n == 300
    assert t.suchen("winter", "2024-25", "alle").n == 200
    assert t.suchen("winter", "2025-26", "mit_speicher") is None
    baender, _ = vergleich.vergleich("winter", "2024-25", 80.0, ["alle"], t)
    assert [b.gruppe_gerundet for b in baender] == [200]


def test_quantil_tabelle():
    t = vergleich.quantil_tabelle([100, 0])
    assert (t["n"], len(t["p"]), t["p"][0], t["p"][49], t["p"][-1], t["median"]) == (2, 99, 1.0, 50.0, 99.0, 50.0)
    with pytest.raises(ValueError):
        vergleich.quantil_tabelle([42.0])


# ------------------------------------------------------------------ Tabellen laden (5.2 Nr. 3)

@pytest.mark.parametrize("heute, montag", [
    (date(2026, 12, 21), date(2026, 12, 21)),
    (date(2026, 12, 27), date(2026, 12, 21)),
    (date(2026, 12, 20), date(2026, 12, 14)),
    (date(2027, 1, 1), date(2026, 12, 28)),
])
def test_demo_stand_ist_der_letzte_montag(heute, montag):
    assert vergleich.datei() == vergleich.DEMO_DATEI
    t = vergleich.tabellen_laden(heute)
    assert t.beispieldaten is True and t.stand == montag


def test_demo_stand_ohne_datum_aus_der_uhr_der_app(feste_zeit):
    feste_zeit(datetime(2026, 12, 23, 10, 0, tzinfo=WIEN))
    assert vergleich.tabellen_laden().stand == date(2026, 12, 21)


def _tabellen_datei(n: int, **anders) -> str:
    inhalt = {"version": 1, "beispieldaten": False, "stand": "2026-12-14",
              "tabellen": {"unabhaengigkeit|*|alle": vergleich.quantil_tabelle(range(n))}, "gemeinsam": None}
    inhalt.update(anders)
    return json.dumps(inhalt)


def test_tabellen_im_betrieb_aus_dem_daten_ordner(monkeypatch, caplog):
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    pfad = config.DATEN_ORDNER / "vergleich.json"
    assert vergleich.datei() == pfad
    assert vergleich.tabellen_laden(HEUTE) is None                     # noch kein Wochenlauf
    vergleich._atomar_schreiben(pfad, _tabellen_datei(30))
    t = vergleich.tabellen_laden(HEUTE)
    assert (t.beispieldaten, t.stand, t.gemeinsam) == (False, date(2026, 12, 14), None)   # Stand bleibt
    assert t.suchen("unabhaengigkeit", "laufend", "alle").n == 30
    vergleich._atomar_schreiben(pfad, _tabellen_datei(40))
    assert vergleich.tabellen_laden(HEUTE).suchen("unabhaengigkeit", "2026", "alle").n == 40   # neu gelesen
    with caplog.at_level(logging.WARNING, logger="energie.vergleich"):
        vergleich._atomar_schreiben(pfad, _tabellen_datei(50, version=2))
        assert vergleich.tabellen_laden(HEUTE) is None
    assert "Vergleichstabellen nicht lesbar (vergleich.json): ValueError" in caplog.text


@pytest.mark.parametrize("kaputt", [
    {"p": list(range(98)), "n": 30, "median": 1.0},                   # nur 98 Perzentile
    {"p": list(range(99, 0, -1)), "n": 30, "median": 1.0},            # absteigend
    {"p": [float("nan")] * 99, "n": 30, "median": 1.0},
    {"n": 30, "median": 1.0},
])
def test_ungueltige_tabellen_gelten_als_keine(monkeypatch, kaputt):
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    vergleich._atomar_schreiben(config.DATEN_ORDNER / "vergleich.json",
                                _tabellen_datei(30, tabellen={"unabhaengigkeit|*|alle": kaputt}))
    assert vergleich.tabellen_laden(HEUTE) is None


def test_mitgelieferte_demo_flotte():
    """energie/demo_flotte.json (werkzeuge/demo_flotte.py, Startwert fixpv-flotte-2025): nur Tabellen."""
    roh = vergleich.DEMO_DATEI.read_bytes()
    assert len(roh) <= 200 * 1000
    daten = json.loads(roh)
    assert (daten["version"], daten["beispieldaten"]) == (1, True)
    assert set(daten) == {"version", "beispieldaten", "stand", "tabellen", "gemeinsam"}
    n = {}
    for schluessel, t in daten["tabellen"].items():
        kategorie, zeitraum, gruppe = schluessel.split("|")
        assert kategorie in ("unabhaengigkeit", "direktnutzung", "winter", "solar_laden") and zeitraum == "*"
        assert gruppe in vergleich.GRUPPEN and set(t) == {"n", "p", "median"}
        assert len(t["p"]) == 99 and t["p"] == sorted(t["p"]) and t["n"] >= 20
        n[f"{kategorie}|{gruppe}"] = t["n"]
    for kategorie in ("unabhaengigkeit", "winter"):
        assert n[f"{kategorie}|mit_speicher"] + n[f"{kategorie}|ohne_speicher"] == n[f"{kategorie}|alle"] == 300
    assert n["direktnutzung|alle"] == 300 and "direktnutzung|mit_speicher" not in n
    assert 20 <= n["solar_laden|alle"] < 300                         # nur Häuser mit E-Auto
    assert daten["gemeinsam"]["haushalte"] == 300 and daten["gemeinsam"]["pv_mwh"] > 1000
    assert vergleich.tabellen_laden(HEUTE).gemeinsam == daten["gemeinsam"]


# ------------------------------------------------------------------ Story (5.2 Nr. 7, Texte 7.1)

def kategorie(schluessel, *baender, zeitraum_text="Letzte 12 Monate") -> Kategorie:
    return Kategorie(schluessel=schluessel, name="Name", untertitel="Untertitel", erklaerung="Erklärung",
                     zeitraum="laufend", zeitraum_text=zeitraum_text, einheit="%", vergleich=list(baender))


def band(prozent, gruppe="alle", n=300) -> Vergleichsband:
    return Vergleichsband(gruppe=gruppe, text=f"Top {prozent} %", band_prozent=prozent, gruppe_gerundet=n,
                          stand=STAND, erklaerung="Erklärung")


def folie(kategorien, **art):
    ergebnis = vergleich.story_band(kategorien, tabellen(**art))
    if ergebnis is not None:
        vertrag.vergleich_folie(ergebnis.model_dump(mode="json"))
    return ergebnis


def test_story_band_das_kleinste_bis_30():
    ergebnis = folie([kategorie("unabhaengigkeit", band(20)), kategorie("direktnutzung", band(10))])
    assert ergebnis.model_dump() == {"kategorie": "direktnutzung", "gross": "Top 10 %",
                                     "zeile": "Ihre Direktnutzung im Vergleich mit allen FIX-PV-Anlagen",
                                     "klein": "rund 300 Anlagen, Stand 21. Dezember"}
    assert folie([kategorie("unabhaengigkeit", band(30))]).gross == "Top 30 %"
    assert folie([kategorie("unabhaengigkeit", band(40))]) is None
    obere = Vergleichsband(gruppe="alle", text="Obere Hälfte aller Anlagen", obere_haelfte=True,
                           gruppe_gerundet=300, stand=STAND, erklaerung="Erklärung")
    assert folie([kategorie("unabhaengigkeit", obere), kategorie("winter")]) is None


def test_story_band_gleichstand_erst_aehnliche_gruppe_dann_reihenfolge():
    gleich = folie([kategorie("unabhaengigkeit", band(10, "mit_speicher", 130), band(10))])
    assert (gleich.zeile, gleich.klein) == ("Ihre Unabhängigkeit im Vergleich mit FIX-PV-Anlagen mit Speicher",
                                            "rund 130 Anlagen, Stand 21. Dezember")
    reihenfolge = folie([kategorie("unabhaengigkeit", band(10)), kategorie("direktnutzung", band(10))])
    assert reihenfolge.kategorie == "unabhaengigkeit"
    winter = folie([kategorie("unabhaengigkeit", band(10)),
                    kategorie("winter", band(10, "ohne_speicher", 170), zeitraum_text="Winter 2025/26")])
    assert winter.zeile == "Ihr Winter 2025/26 im Vergleich mit FIX-PV-Anlagen ohne Speicher"
    laden = folie([kategorie("solar_laden", band(5))])
    assert laden.zeile == "Ihr Sonnenanteil beim Laden im Vergleich mit allen FIX-PV-Anlagen"


def test_story_band_in_der_demo_mit_erfundenen_anlagen():
    ergebnis = folie([kategorie("unabhaengigkeit", band(20))], beispieldaten=True)
    assert ergebnis.klein == "300 erfundene Anlagen, Stand 21. Dezember"


def test_gemeinsame_leistung():
    assert vergleich.gemeinsam_folie(None, 2026) is None
    assert vergleich.gemeinsam_folie(tabellen(), 2026) is None
    betrieb = tabellen(gemeinsam={"jahr": 2026, "haushalte": 127, "pv_mwh": 812.4})
    ergebnis = vergleich.gemeinsam_folie(betrieb, 2026)
    vertrag.vergleich_folie(ergebnis.model_dump(mode="json"))
    assert ergebnis.model_dump() == {"kategorie": None, "gross": "812 MWh",
                                     "zeile": "Sonnenstrom gemeinsam mit rund 130 Haushalten im Jahr 2026",
                                     "klein": "rund 130 Anlagen, Stand 21. Dezember"}
    assert vergleich.gemeinsam_folie(betrieb, 2025) is None             # im Betrieb nur das Jahr der Tabelle
    gross = tabellen(gemeinsam={"jahr": 2026, "haushalte": 1270, "pv_mwh": 1000.0})
    assert vergleich.gemeinsam_folie(gross, 2026).gross == "1,0 GWh"
    demo = tabellen(beispieldaten=True, gemeinsam={"jahr": 2025, "haushalte": 300, "pv_mwh": 2781.9})
    ergebnis = vergleich.gemeinsam_folie(demo, 2026)                    # Beispieldaten gelten für jedes Jahr
    assert ergebnis.model_dump() == {"kategorie": None, "gross": "2,8 GWh",
                                     "zeile": "Sonnenstrom gemeinsam mit rund 300 Haushalten im Jahr 2026",
                                     "klein": "300 erfundene Anlagen, Stand 21. Dezember"}


# ------------------------------------------------------------------ Wochenlauf (5.2 Nr. 4, 5)

LAUF = datetime(2026, 12, 21, 3, 0, tzinfo=WIEN)


class FlottenQuelle:
    """Wie DatenquelleMitCache, soweit der Wochenlauf sie nutzt: jetzt(), anlagen() und monate()."""

    def __init__(self) -> None:
        self._anlagen: list[Anlage] = []
        self._monate: dict[str, dict[tuple[int, int], list]] = {}
        self.abgefragt: list[str] = []

    def hinzufuegen(self, anlage_id: str, u_prozent: float, *, ab=date(2025, 1, 1), speicher=False,
                    ohne_monat=None) -> None:
        """Erfundene Anlage mit gleichen Tagen bis gestern: 20 kWh PV, 10 kWh Verbrauch, U = u_prozent."""
        self._anlagen.append(Anlage(id=anlage_id, name="Haus", ort="Vorarlberg", leistung_kwp=8.0,
                                    speicher_kwh=10.0 if speicher else None, hat_wallbox=False,
                                    inbetriebnahme=ab))
        bezug = 10.0 * (1 - u_prozent / 100)
        monate = self._monate.setdefault(anlage_id, {})
        datum = ab
        while datum < LAUF.date():
            if (datum.year, datum.month) != ohne_monat:
                laden = None if speicher else 0.0
                monate.setdefault((datum.year, datum.month), []).append(
                    bilanz_berechnen(datum, 20.0, 10.0, bezug, 10.0 + bezug, speicher_laden=laden,
                                     speicher_entladen=laden))
            datum += timedelta(days=1)

    def jetzt(self) -> datetime:
        return LAUF

    async def anlagen(self) -> list[Anlage]:
        return list(self._anlagen)

    async def monate(self, anlage_id, monate, zeitbudget=None):
        self.abgefragt.append(anlage_id)
        vorhanden = self._monate.get(anlage_id, {})
        return {m: Monatsverlauf(jahr=m[0], monat=m[1], tage=vorhanden[m], summe=vorhanden[m][0])
                for m in monate if m in vorhanden}


@pytest.fixture
def flotte(monkeypatch):
    """25 teilnehmende Anlagen (21 ohne, 4 mit Speicher; U = 3, 6, …, 75 %) und sechs, die fehlen müssen."""
    quelle = FlottenQuelle()
    for i in range(1, 26):
        quelle.hinzufuegen(f"NE={i}", 3.0 * i, speicher=i > 21)
    quelle.hinzufuegen("demo-1", 50.0)                              # Demo-Anlage
    quelle.hinzufuegen("NE=26", 50.0)                               # GEA
    quelle.hinzufuegen("NE=27", 50.0)                               # Widerspruch
    quelle.hinzufuegen("NE=28", 50.0, ab=date(2026, 2, 24))         # 300 Tage Daten
    quelle.hinzufuegen("NE=29", 50.0, ohne_monat=(2026, 6))         # ein Monat fehlt
    monkeypatch.setattr(config, "GEA_ZUORDNUNG", {"NE=26": "gea-test"})
    monkeypatch.setattr(config, "VERGLEICH_STANDARD", False)        # ohne eigene Wahl: aus
    kunden = {"widerspruch": auth.Kunde(benutzer="widerspruch", name="Kunde W", anlagen=frozenset({"NE=27"})),
              "intern": auth.Kunde(benutzer="intern", name="Intern", anlagen=frozenset({"*"}))}
    return quelle, kunden


def test_wochenlauf_schreibt_nur_tabellen_und_anzahlen(flotte, monkeypatch, caplog):
    quelle, kunden = flotte
    with caplog.at_level(logging.INFO, logger="energie.vergleich"):
        anzahl = asyncio.run(vergleich.wochenlauf(quelle, kunden))
    assert anzahl == 25
    assert quelle.abgefragt == [f"NE={i}" for i in range(1, 26)] + ["NE=28", "NE=29"]
    assert caplog.messages == ["Vergleich neu berechnet: 25 Anlagen im Vergleich, 2 ohne genug Daten, 8 Tabellen"]

    pfad = config.DATEN_ORDNER / "vergleich.json"
    assert stat.S_IMODE(pfad.stat().st_mode) == 0o600
    assert [p.name for p in pfad.parent.iterdir() if p.name.startswith(".vergleich-")] == []
    text = pfad.read_text(encoding="utf-8")
    assert "NE=" not in text and "Haus" not in text
    daten = json.loads(text)
    assert (daten["version"], daten["beispieldaten"], daten["stand"]) == (1, False, "2026-12-21")
    assert daten["gemeinsam"] == {"jahr": 2026, "haushalte": 25, "pv_mwh": 177.0}   # 25 · 354 Tage · 20 kWh
    assert set(daten["tabellen"]) == {
        "unabhaengigkeit|laufend|ohne_speicher", "unabhaengigkeit|laufend|alle", "direktnutzung|laufend|alle",
        "winter|2025-26|ohne_speicher", "winter|2025-26|alle", "unabhaengigkeit|2025|ohne_speicher",
        "unabhaengigkeit|2025|alle", "direktnutzung|2025|alle"}            # 4 mit Speicher: keine Gruppe
    alle = daten["tabellen"]["unabhaengigkeit|laufend|alle"]
    assert (alle["n"], alle["median"], alle["p"][0], alle["p"][-1]) == (25, 39.0, 3.72, 74.28)
    assert daten["tabellen"]["unabhaengigkeit|laufend|ohne_speicher"]["n"] == 21

    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    geladen = vergleich.tabellen_laden(HEUTE)
    assert (geladen.beispieldaten, geladen.stand) == (False, HEUTE)
    baender, hinweis = vergleich.vergleich("unabhaengigkeit", "laufend", 70.0, ["ohne_speicher", "alle"], geladen)
    assert [(b.text, b.gruppe_gerundet) for b in baender] == [("Top 15 % der Anlagen ohne Speicher", 20),
                                                               ("Top 15 % aller Anlagen", 30)]
    assert hinweis is None


def test_wochenlauf_unter_20_anlagen_ohne_tabellen_und_ohne_gemeinsam(monkeypatch):
    quelle = FlottenQuelle()
    for i in range(1, 20):
        quelle.hinzufuegen(f"NE={i}", 3.0 * i)
    assert asyncio.run(vergleich.wochenlauf(quelle, {})) == 19
    daten = json.loads((config.DATEN_ORDNER / "vergleich.json").read_text(encoding="utf-8"))
    assert (daten["tabellen"], daten["gemeinsam"]) == ({}, None)
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    assert vergleich.vergleich("unabhaengigkeit", "laufend", 50.0, ["alle"], vergleich.tabellen_laden(HEUTE)) == \
        ([], vergleich.ZU_WENIGE)


def test_atomar_schreiben_laesst_die_alte_datei_bei_einem_fehler(monkeypatch):
    pfad = config.DATEN_ORDNER / "vergleich.json"
    vergleich._atomar_schreiben(pfad, '{"alt": 1}')
    assert stat.S_IMODE(pfad.parent.stat().st_mode) == 0o700 and stat.S_IMODE(pfad.stat().st_mode) == 0o600

    def scheitern(*_):
        raise OSError("Datenträger voll")

    with monkeypatch.context() as nur_hier, pytest.raises(OSError):
        nur_hier.setattr(vergleich.os, "replace", scheitern)
        vergleich._atomar_schreiben(pfad, '{"neu": 2}')
    assert pfad.read_text() == '{"alt": 1}'
    assert [p.name for p in pfad.parent.iterdir()] == ["vergleich.json"]


@pytest.mark.parametrize("jetzt, termin", [
    (datetime(2026, 12, 20, 12, 0, tzinfo=WIEN), datetime(2026, 12, 21, 3, 0, tzinfo=WIEN)),   # Sonntag
    (datetime(2026, 12, 21, 2, 59, tzinfo=WIEN), datetime(2026, 12, 21, 3, 0, tzinfo=WIEN)),
    (datetime(2026, 12, 21, 3, 0, tzinfo=WIEN), datetime(2026, 12, 28, 3, 0, tzinfo=WIEN)),    # gerade gelaufen
    (datetime(2026, 12, 21, 13, 30, tzinfo=WIEN), datetime(2026, 12, 28, 3, 0, tzinfo=WIEN)),
    (datetime(2026, 12, 21, 1, 30, tzinfo=UTC), datetime(2026, 12, 21, 3, 0, tzinfo=WIEN)),    # 02:30 in Wien
    (datetime(2027, 3, 28, 12, 0, tzinfo=WIEN), datetime(2027, 3, 29, 3, 0, tzinfo=WIEN)),     # Sommerzeit
])
def test_naechster_lauf_montags_um_drei_wiener_zeit(jetzt, termin):
    ergebnis = vergleich.naechster_lauf(jetzt)
    assert ergebnis == termin
    assert (ergebnis.weekday(), ergebnis.hour, ergebnis.minute, ergebnis.utcoffset()) == \
        (0, 3, 0, termin.utcoffset())


def test_wochenlauf_schleife_protokolliert_nur_den_fehlertyp(monkeypatch, caplog, feste_zeit):
    feste_zeit(datetime(2026, 12, 20, 12, 0, tzinfo=WIEN))
    gewartet, laeufe = [], []

    async def schlafen(sekunden):
        gewartet.append(sekunden)

    async def lauf(quelle, kunden):
        laeufe.append(quelle)
        if len(laeufe) == 1:
            raise RuntimeError("NE=7 mit 4321,5 kWh")
        raise asyncio.CancelledError

    monkeypatch.setattr(vergleich.asyncio, "sleep", schlafen)
    monkeypatch.setattr(vergleich, "wochenlauf", lauf)
    with caplog.at_level(logging.WARNING, logger="energie.vergleich"), pytest.raises(asyncio.CancelledError):
        asyncio.run(vergleich.wochenlauf_schleife("quelle"))
    assert gewartet == [15 * 3600.0, 15 * 3600.0]          # Sonntag 12:00 bis Montag 03:00, nach dem Fehler weiter
    assert laeufe == ["quelle", "quelle"]
    assert caplog.messages == ["Wochenlauf des Vergleichs gescheitert: RuntimeError"]
    assert "4321" not in caplog.text and "NE=7" not in caplog.text


def test_wochenlauf_nur_im_huawei_betrieb_und_endet_mit_der_app(monkeypatch, kunden):
    ereignisse = []

    async def schleife(quelle):
        ereignisse.append("gestartet")
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            ereignisse.append("beendet")
            raise

    monkeypatch.setattr(vergleich, "wochenlauf_schleife", schleife)
    with TestClient(erstelle_app(datenquelle=DemoDatenquelle()), base_url="https://testserver"):
        pass
    assert ereignisse == []
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    kunden({"muster": ("Sonne-und-Speicher-2026", ["NE=1"])})
    with TestClient(erstelle_app(datenquelle=DemoDatenquelle()), base_url="https://testserver") as app:
        assert app.get("/api/gesundheit").json()["datenquelle"] == "huawei"
        assert ereignisse == ["gestartet"]
    assert ereignisse == ["gestartet", "beendet"]
