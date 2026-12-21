"""Stufen, Chronik, Hebel und Filter je Kunde (VERTRAG-GEMEINSCHAFT.md 5.1, 6.3, 9.1; Rolle B1).

Formeln und Regeln mit erfundenen Tagesbilanzen, die Demo-Erwartungen am 21.12.2026 über die API.
"""
import calendar
from datetime import date, datetime, timedelta

import pytest
import vertrag

from energie import config, einblicke, gea, stufen
from energie.demo import DemoDatenquelle
from energie.gea import GeaAuswertung, GeaMonat
from energie.main import erstelle_app
from energie.modelle import Anlage, GeaBilanz, Tagesbilanz, bilanz_berechnen

HEUTE = date(2026, 12, 21)
JETZT = datetime(2026, 12, 21, 13, 30, tzinfo=config.ZEITZONE)
DEMO_QUELLE = DemoDatenquelle()      # merkt sich vergangene Tage über die Tests hinweg (Zeit aus config.jetzt)
NBSP = "\N{NO-BREAK SPACE}"
FESTE_ABZEICHEN = 8                  # die bestehenden Meilensteine stehen vor der Chronik der Stufen


@pytest.fixture(autouse=True)
def _gea_leer():
    gea.zuruecksetzen()
    yield
    gea.zuruecksetzen()


def tag(datum: date, pv=10.0, verbrauch=10.0, bezug=5.0, einspeisung=5.0, **extra) -> Tagesbilanz:
    return bilanz_berechnen(datum, pv, verbrauch, bezug, einspeisung, **extra)


def reihe(von: date, bis: date, **werte) -> list[Tagesbilanz]:
    return [tag(von + timedelta(days=i), **werte) for i in range((bis - von).days + 1)]


def anlage(**felder) -> Anlage:
    werte = {"id": "t-1", "name": "Test", "ort": "Rankweil", "leistung_kwp": 10.0, "speicher_kwh": None,
             "hat_wallbox": False, "inbetriebnahme": date(2020, 1, 1)}
    werte.update(felder)
    return Anlage(**werte)


def rechnen(alle, heute=HEUTE, *, a=None, hat_speicher=False, gea_daten=None, datum_bekannt=True):
    a = a or anlage(inbetriebnahme=alle[0].datum)
    ergebnis = stufen.berechnen(a, alle, heute, hat_speicher=hat_speicher, gea=gea_daten, tabellen=None,
                                datum_bekannt=datum_bekannt)
    vertrag.stufen(ergebnis.stufen.model_dump(mode="json"))
    return {k.schluessel: k for k in ergebnis.stufen.kategorien}, ergebnis


# ------------------------------------------------------------------ Schwellen und Formeln (5.1 Nr. 1, 6, 9)

@pytest.mark.parametrize("schluessel, schwellen", [
    ("unabhaengigkeit", (30, 40, 55, 70, 85)),
    ("direktnutzung", (35, 50, 60, 70, 80)),
    ("winter", (15, 25, 35, 50, 65)),
    ("gemeinschaft", (0, 15, 30, 50, 70)),
    ("lebensleistung", (1, 3, 6, 10, 20)),
    ("solar_laden", (30, 40, 55, 70, 85)),
])
def test_schwellen_und_stufe_folgen_dem_genauen_wert(schluessel, schwellen):
    assert stufen.SCHWELLEN[schluessel] == schwellen
    for nummer, schwelle in enumerate(schwellen, start=1):
        assert stufen.stufe_nummer(schluessel, schwelle) == nummer
        if schwelle > 0:
            assert stufen.stufe_nummer(schluessel, schwelle - 0.001) == nummer - 1
    assert stufen.stufe_nummer(schluessel, None) == 0
    assert [stufen.stufe_aus_nummer(n) for n in range(6)] == [None, "bronze", "silber", "gold", "platin", "diamant"]


def test_unabhaengigkeit_mit_summen_nie_mit_mitteln():
    tage = [tag(HEUTE, verbrauch=10, bezug=0, pv=12, einspeisung=2),      # 100 %
            tag(HEUTE + timedelta(days=1), verbrauch=30, bezug=30, pv=0, einspeisung=0)]   # 0 %
    kennzahl = stufen.unabhaengigkeit(tage)
    assert kennzahl.wert == pytest.approx(25.0)                     # (40 − 30) / 40, nicht (100 + 0) / 2
    assert (kennzahl.tage, kennzahl.erster) == (2, HEUTE)
    assert stufen.unabhaengigkeit([tag(HEUTE, verbrauch=0, bezug=0)]).wert is None


def test_direktnutzung_formel_und_rueckfall():
    ohne = tag(HEUTE, pv=20, verbrauch=10, bezug=2, einspeisung=12)               # direkt 8, möglich 10
    assert stufen.direktnutzung([ohne], mit_speicher=False).wert == pytest.approx(80.0)
    mit = tag(HEUTE, pv=20, verbrauch=10, bezug=0, einspeisung=9, speicher_laden=3.0)   # 20 − 9 − 3 = 8
    assert stufen.direktnutzung([mit], mit_speicher=True).wert == pytest.approx(80.0)
    # Mit Speicher ohne Ladewert zählt der Tag nicht; ohne Speicher zählt ein fehlender Ladewert als 0
    unbekannt = tag(HEUTE, pv=20, verbrauch=10, bezug=2, einspeisung=12)
    assert stufen.direktnutzung([unbekannt], mit_speicher=True) == stufen.Kennzahl(None, 0, None, 0.0)
    # Laden aus dem Netz: Ladung größer als PV − Einspeisung + 0,01 → der Tag zählt nicht
    netz = tag(HEUTE, pv=20, verbrauch=10, bezug=9, einspeisung=12, speicher_laden=8.02)
    knapp = tag(HEUTE, pv=20, verbrauch=10, bezug=9, einspeisung=12, speicher_laden=8.01)
    assert stufen.direktnutzung([netz], mit_speicher=True).tage == 0
    assert stufen.direktnutzung([knapp], mit_speicher=True).tage == 1


def test_direktnutzung_datenregel_gilt_fuer_zaehlende_tage():
    alle = reihe(date(2025, 12, 1), HEUTE - timedelta(days=1))          # mit Speicher, aber nie ein Ladewert
    kategorien, _ = rechnen(alle, a=anlage(speicher_kwh=10.0, inbetriebnahme=alle[0].datum), hat_speicher=True)
    d = kategorien["direktnutzung"]
    assert d.wert is None and d.stufe is None
    assert d.zustand_text == "Noch zu wenige Daten. Die Stufe erscheint ab Jänner 2027."
    assert kategorien["unabhaengigkeit"].wert == 50.0                    # U braucht keine Ladewerte


def test_solar_laden_nur_mit_genug_ladung():
    tage = [tag(HEUTE, wallbox=4.0, wallbox_sonne=1.0), tag(HEUTE, wallbox=5.9, wallbox_sonne=5.9)]
    assert stufen.solar_laden(tage).wert is None                        # 9,9 kWh: zu wenig für einen Wert
    tage.append(tag(HEUTE, wallbox=10.1, wallbox_sonne=0.1))
    assert stufen.solar_laden(tage).wert == pytest.approx(7.0 / 20.0 * 100)
    assert stufen.solar_laden([tag(HEUTE)]).tage == 0                    # ohne Ladewerte keine Tage


# ------------------------------------------------------------------ Anzeige (5.1 Nr. 5, Nr. 11)

def test_anzeige_an_der_schwelle_mit_zwei_stellen():
    assert stufen.anzeige("direktnutzung", 49.96, 1) == (49.96, 2)
    assert stufen.anzeige("direktnutzung", 49.996, 1) == (49.99, 2)     # zeigt nie die verfehlte Schwelle
    assert stufen.anzeige("direktnutzung", 49.94, 1) == (49.9, 1)
    assert stufen.anzeige("direktnutzung", 50.04, 2) == (50.0, 1)       # erreicht: eine Stelle
    k = stufen._kategorie("direktnutzung", "laufend", "Letzte 12 Monate", stufen._Wert(49.96, 1))
    assert (k.wert, k.wert_text, k.stufe, k.abstand) == (49.96, "49,96 %", "bronze", 0.04)
    assert k.fortschritt_text == "Noch 0,04 Prozentpunkte bis Silber"
    k = stufen._kategorie("unabhaengigkeit", "laufend", "Letzte 12 Monate", stufen._Wert(62.6, 3))
    assert (k.abstand, k.fortschritt_text, k.skala_position) == (7.4, "Noch 7,4 Prozentpunkte bis Platin", 3.51)
    assert k.skala == [30, 40, 55, 70, 85]
    oben = stufen._kategorie("unabhaengigkeit", "laufend", "x", stufen._Wert(96.6, 5))
    assert (oben.naechste, oben.abstand, oben.fortschritt_text) == (None, None, "Diamant ist die höchste Stufe.")


def test_skala_position_bleibt_in_der_stufe():
    assert stufen.skala_position("unabhaengigkeit", 15.0, 0) == 0.5
    assert stufen.skala_position("unabhaengigkeit", 92.5, 5) == 5.5
    assert stufen.skala_position("lebensleistung", 1.8, 1) == 1.4
    assert stufen.skala_position("gemeinschaft", 36.1, 1) == 1.99        # gedeckelt (unter 12 Monaten)


# ------------------------------------------------------------------ Datenregel (5.1 Nr. 3)

@pytest.mark.parametrize("anzahl, wert, vorlaeufig, zustand", [
    (29, None, False, "Noch zu wenige Daten. Die Stufe erscheint ab Dezember 2026."),
    (30, 50.0, True, "Vorläufig seit November: 50,0 %. Endgültig ab Oktober 2027."),
    (329, 50.0, True, "Vorläufig seit Jänner: 50,0 %. Endgültig ab Dezember 2026."),
    (330, 50.0, False, None),
])
def test_datenregel_330_tage(anzahl, wert, vorlaeufig, zustand):
    alle = reihe(HEUTE - timedelta(days=anzahl), HEUTE - timedelta(days=1))
    kategorien, _ = rechnen(alle)
    u = kategorien["unabhaengigkeit"]
    assert (u.wert, u.vorlaeufig, u.zustand_text) == (wert, vorlaeufig, zustand)
    assert u.stufe == ("silber" if wert else None)
    if vorlaeufig:
        assert u.hebel == [] and u.vergleich == []                       # vorläufig: weder Hebel noch Band


@pytest.mark.parametrize("beginn, vorlaeufig", [(date(2025, 11, 21), False), (date(2025, 11, 22), True)])
def test_winter_final_ab_100_tagen(beginn, vorlaeufig):
    alle = reihe(beginn, date(2026, 6, 14), verbrauch=10, bezug=6)      # U 40 % → Winter Gold
    kategorien, _ = rechnen(alle, date(2026, 6, 15))
    w = kategorien["winter"]
    assert (w.zeitraum, w.zeitraum_text, w.wert, w.stufe, w.vorlaeufig) == (
        "2025-26", "Winter 2025/26", 40.0, "gold", vorlaeufig)


@pytest.mark.parametrize("heute, saison, zustand", [
    (date(2026, 12, 21), "2025-26", "Saison 2026/27 läuft, Stand 20. Dezember: 40,0 %."),
    (date(2026, 6, 15), "2025-26", "Nächste Saison ab 1. November."),
    (date(2026, 3, 1), "2025-26", "Nächste Saison ab 1. November."),
    (date(2026, 2, 15), "2024-25", "Saison 2025/26 läuft, Stand 14. Februar: 40,0 %."),
])
def test_winter_in_und_ausserhalb_der_saison(heute, saison, zustand):
    alle = reihe(date(2024, 10, 1), heute - timedelta(days=1), verbrauch=10, bezug=6)
    kategorien, ergebnis = rechnen(alle, heute)
    w = kategorien["winter"]
    assert (w.zeitraum, w.zustand_text, w.stufe) == (saison, zustand, "gold")
    abschluesse = [a.id for a in ergebnis.chronik if a.id.startswith("abschluss_winter")]
    assert abschluesse == [f"abschluss_winter_{s}" for s in ("2024-25", "2025-26") if s <= saison]


# ------------------------------------------------------------------ Gemeinschaft (5.1 Nr. 7)

def gea_monat(jahr, monat, abgegeben=1000.0, im_haus=400.0, endgueltig=True) -> GeaMonat:
    beginn = date(jahr, monat, 1)
    ende = date(jahr, monat, calendar.monthrange(jahr, monat)[1])
    bilanz = GeaBilanz(von=beginn, bis=ende, abgegeben_kwh=abgegeben, im_haus_genutzt_kwh=im_haus,
                       ins_netz_kwh=abgegeben - im_haus, tage_mit_daten=ende.day, vollstaendig=endgueltig)
    return GeaMonat(beginn, bilanz, endgueltig)


def gea_auswertung(monate, aktiv_seit, daten_bis) -> GeaAuswertung:
    return GeaAuswertung(jahre={}, monate=monate, aktiv_seit=aktiv_seit, tarif_eur_kwh=0.0,
                         messkonzept="huawei_hinter_allgemeinzaehler", daten_bis=daten_bis)


def test_gemeinschaft_nummer_bronze_und_12_monats_deckel():
    assert stufen.gemeinschaft_nummer(36.1, True, 9) == (1, True)       # Silber und höher erst nach 12 Monaten
    assert stufen.gemeinschaft_nummer(36.1, True, 12) == (3, False)
    assert stufen.gemeinschaft_nummer(10.0, True, 3) == (1, False)
    assert stufen.gemeinschaft_nummer(0.0, False, 12) == (0, False)     # nichts geteilt: keine Stufe
    assert stufen.gemeinschaft_nummer(None, True, 12) == (0, False)


def test_gemeinschaft_zwischenstand_unter_12_monaten(monkeypatch):
    monkeypatch.setattr(config, "GEA_ZUORDNUNG", {"t-1": "gea-test"})
    monate = [gea_monat(2026, m) for m in range(7, 12)] + [gea_monat(2026, 12, endgueltig=False)]
    alle = reihe(date(2025, 12, 1), HEUTE - timedelta(days=1))
    kategorien, ergebnis = rechnen(alle, gea_daten=gea_auswertung(monate, date(2026, 7, 1), date(2026, 11, 30)))
    g = kategorien["gemeinschaft"]
    assert (g.wert, g.stufe, g.fortschritt_text, g.skala_position) == (40.0, "bronze", None, 1.99)
    assert g.zustand_text == "Zwischenstand nach 5 Monaten: 40,0 %. Silber und höher nach 12 Monaten."
    assert g.vergleich == [] and g.vergleich_hinweis == "Für Mehrparteienhäuser gibt es noch keinen Vergleich."
    bronze = next(a for a in ergebnis.chronik if a.id == "stufe_gemeinschaft_bronze")
    assert (bronze.titel, bronze.erreicht_am) == ("Gemeinschaft: erster Monat mit geteiltem Strom", date(2026, 7, 31))
    assert not [a for a in ergebnis.chronik if a.id == "stufe_gemeinschaft_silber"]


def test_gemeinschaft_12_endgueltige_monate_und_vorlaeufiger_monat(monkeypatch):
    monkeypatch.setattr(config, "GEA_ZUORDNUNG", {"t-1": "gea-test"})
    monate = ([gea_monat(2025, m, im_haus=100.0) for m in range(4, 13)]               # 10 % (Bronze)
              + [gea_monat(2026, m, im_haus=360.0) for m in range(1, 12)]
              + [gea_monat(2026, 12, im_haus=900.0, endgueltig=False)])               # zählt noch nicht
    alle = reihe(date(2025, 1, 1), HEUTE - timedelta(days=1))
    kategorien, ergebnis = rechnen(alle, gea_daten=gea_auswertung(monate, date(2025, 4, 1), date(2026, 11, 30)))
    g = kategorien["gemeinschaft"]
    # die letzten 12 endgültigen Monate: Dezember 2025 bis November 2026
    assert g.wert == pytest.approx(runde((100 + 11 * 360) / 12000 * 100))
    assert (g.stufe, g.zustand_text) == ("gold", "Dezember noch vorläufig.")
    chronik = {a.id: a.erreicht_am for a in ergebnis.chronik}
    assert chronik["stufe_gemeinschaft_bronze"] == date(2025, 4, 30)
    assert chronik["stufe_gemeinschaft_silber"] == date(2026, 3, 31)     # erster 12-Monats-Wert ab 15 %
    assert chronik["stufe_gemeinschaft_gold"] == date(2026, 10, 31)     # November 2025 bis Oktober 2026: 31,7 %
    assert chronik["abschluss_gemeinschaft_2025"] == date(2026, 1, 17)   # Dezember endgültig: 17. Jänner
    assert [(j.zeitraum, j.stufe) for j in g.verlauf] == [("2025", "bronze")]


def runde(wert: float) -> float:
    return stufen.runden(wert, 1)


def test_gemeinschaft_ohne_gea_nicht_dabei(monkeypatch):
    monkeypatch.setattr(config, "NACHBARSTROM_URL", "https://nachbarstrom.example")
    alle = reihe(date(2025, 12, 1), HEUTE - timedelta(days=1), einspeisung=5.0)   # 1 905 kWh eingespeist
    kategorien, _ = rechnen(alle)
    g = kategorien["gemeinschaft"]
    assert (g.wert, g.stufe, g.naechste) == (None, None, "bronze")
    assert g.zustand_text == "Noch nicht dabei. Bronze ab dem ersten Monat mit geteiltem Strom."
    assert [(h.art, h.produkt, h.aktion, h.von) for h in g.hebel] == [("nachbarstrom", True, "nachbarstrom", None)]
    monkeypatch.setattr(config, "NACHBARSTROM_URL", "")
    assert rechnen(alle)[0]["gemeinschaft"].hebel == []


# ------------------------------------------------------------------ Chronik (5.1 Nr. 12)

def test_chronik_ids_titel_und_daten():
    alle = reihe(date(2025, 1, 1), HEUTE - timedelta(days=1), pv=10, verbrauch=10, bezug=4, einspeisung=4)
    a = anlage(leistung_kwp=2.0, inbetriebnahme=date(2025, 1, 1))
    _, ergebnis = rechnen(alle, a=a)
    chronik = {e.id: e for e in ergebnis.chronik}
    erster_finaler = date(2025, 1, 1) + timedelta(days=329)
    for stufe in ("bronze", "silber", "gold"):
        assert chronik[f"stufe_unabhaengigkeit_{stufe}"].erreicht_am == erster_finaler
    gold = chronik["stufe_unabhaengigkeit_gold"]
    assert (gold.titel, gold.text, gold.icon, gold.erreicht, gold.fortschritt) == (
        "Gold in Unabhängigkeit", "Laufender Wert erstmals mindestens 55 %.", "stern", True, 1.0)
    assert "stufe_unabhaengigkeit_platin" not in chronik
    assert chronik["stufe_direktnutzung_gold"].erreicht_am == erster_finaler   # D 60 %
    # Lebensleistung: 2 kWp, 10 kWh am Tag → 1 Sonnenjahr am 200. Tag, 3 am 600.
    leben = chronik["stufe_lebensleistung_silber"]
    assert (leben.titel, leben.text, leben.erreicht_am) == (
        "Lebensleistung Silber: drei Sonnenjahre",
        "Erzeugung seit der Inbetriebnahme erstmals mindestens 3 Sonnenjahre.", date(2025, 1, 1) + timedelta(days=599))
    assert chronik["stufe_lebensleistung_bronze"].titel == "Lebensleistung Bronze: ein Sonnenjahr"
    assert chronik["stufe_lebensleistung_bronze"].erreicht_am == date(2025, 1, 1) + timedelta(days=199)
    abschluss = chronik["abschluss_unabhaengigkeit_2025"]
    assert (abschluss.titel, abschluss.text, abschluss.icon, abschluss.erreicht_am) == (
        "Jahresabschluss 2025: Unabhängigkeit Gold", "Ergebnis: 60,0 %.", "krone", date(2026, 1, 2))
    winter = chronik["abschluss_winter_2025-26"]
    assert (winter.titel, winter.erreicht_am) == ("Winter 2025/26: Platin", date(2026, 3, 1))
    assert "abschluss_winter_2024-25" not in chronik                      # nur 59 Tage: vorläufig
    daten = [e.erreicht_am for e in ergebnis.chronik]
    assert daten == sorted(daten)
    for eintrag in ergebnis.chronik:
        vertrag.abzeichen(eintrag.model_dump(mode="json"))


def test_chronik_ohne_ganzen_verlauf_ohne_datum():
    alle = reihe(date(2025, 1, 1), HEUTE - timedelta(days=1), pv=10, verbrauch=10, bezug=4, einspeisung=4)
    a = anlage(leistung_kwp=2.0, inbetriebnahme=date(2024, 6, 1))        # vor dem geladenen Zeitraum
    _, ergebnis = rechnen(alle, a=a, datum_bekannt=False)
    chronik = {e.id: e.erreicht_am for e in ergebnis.chronik}
    assert chronik["stufe_unabhaengigkeit_gold"] is None                 # schon am ersten finalen Tag erreicht
    assert chronik["stufe_lebensleistung_bronze"] is None
    assert chronik["abschluss_unabhaengigkeit_2025"] == date(2026, 1, 2)  # Abschlüsse haben immer ein Datum


def test_hoechste_stufe_wenn_der_laufende_wert_sinkt():
    alle = (reihe(date(2025, 1, 1), date(2025, 12, 31), verbrauch=10, bezug=4)          # 60 % → Gold
            + reihe(date(2026, 1, 1), HEUTE - timedelta(days=1), verbrauch=10, bezug=6))  # 40 % → Silber
    kategorien, _ = rechnen(alle)
    u = kategorien["unabhaengigkeit"]
    assert (u.stufe, u.hoechste, u.hoechste_seit) == ("silber", "gold", date(2025, 11, 26))
    assert u.zustand_text == "Laufend Silber. Höchste Stufe: Gold, November 2025."
    assert [(j.zeitraum, j.wert_text, j.stufe) for j in u.verlauf] == [("2025", "60,0 %", "gold")]


# ------------------------------------------------------------------ Hebel (5.1 Nr. 13)

def test_hebel_nur_mit_hoeherer_stufe_oder_5_punkten():
    assert stufen._hebel_stufe("direktnutzung", 49.7, 1, 50.0) == (True, "silber")
    assert stufen._hebel_stufe("direktnutzung", 40.0, 1, 44.99) == (False, None)
    assert stufen._hebel_stufe("direktnutzung", 40.0, 1, 45.0) == (True, None)
    assert stufen._hebel_stufe("unabhaengigkeit", 38.9, 1, 65.6) == (True, "gold")


def test_speicher_hebel_texte_und_spanne():
    zeitraum = stufen.Zeitraum(jahr_text="2026", annahmen_text="der letzten 12 Monate")
    tage = reihe(date(2026, 1, 1), date(2026, 12, 20), pv=20, verbrauch=10, bezug=6, einspeisung=16)
    hebel = stufen.speicher_hebel("unabhaengigkeit", anlage(), tage, 40.0, 2, zeitraum)
    # je Tag M = min(0,9 · 16; 6; 0,9 · 10) = 6 → U' = 40 % + 0,8 bis 1,0 · 60 %
    assert (hebel.von, hebel.bis, hebel.stufe, hebel.produkt, hebel.aktion) == (88.0, 100.0, "diamant", True,
                                                                                 "beratung")
    assert hebel.text == "Mit einem Speicher wäre 2026 Diamant in der Unabhängigkeit erreichbar gewesen, geschätzt."
    klein = reihe(date(2026, 1, 1), date(2026, 12, 20), pv=20, verbrauch=10, bezug=6, einspeisung=0.45)
    ohne_stufe = stufen.speicher_hebel("unabhaengigkeit", anlage(), klein, 40.0, 2, zeitraum)
    assert ohne_stufe is None                     # 3,2 bis 4,1 Punkte mehr, keine höhere Stufe: kein Hebel


# ------------------------------------------------------------------ Demo am 21.12.2026 über die API (9.1)

def anmelden(client, benutzer="demo", passwort="demo"):
    antwort = client.post("/api/login", json={"benutzer": benutzer, "passwort": passwort})
    assert antwort.status_code == 200, antwort.text


@pytest.fixture
def demo(feste_zeit, starten):
    feste_zeit(JETZT)
    app = erstelle_app(datenquelle=DEMO_QUELLE)
    app.state.quelle.zeitbudget = 60     # nie vorläufig, auch auf langsamen Rechnern
    client = starten(app=app)
    anmelden(client)
    return client


def einblicke_von(client, anlage_id) -> dict:
    antwort = client.get(f"/api/anlagen/{anlage_id}/einblicke")
    assert antwort.status_code == 200, antwort.text
    daten = antwort.json()
    vertrag.einblicke(daten)
    return daten


def kategorien_von(daten) -> dict:
    return {k["schluessel"]: k for k in daten["stufen"]["kategorien"]}


def texte(kategorie) -> list:
    return [b["text"] for b in kategorie["vergleich"]]


def test_demo_1_erwartungen(demo):
    daten = einblicke_von(demo, "demo-1")
    assert daten["stufen"]["stand"] == "2026-12-20"
    k = kategorien_von(daten)
    assert list(k) == ["unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft", "lebensleistung", "solar_laden"]
    u = k["unabhaengigkeit"]
    assert (u["wert"], u["stufe"], u["fortschritt_text"]) == (62.6, "gold", "Noch 7,4 Prozentpunkte bis Platin")
    assert texte(u) == ["Obere Hälfte der Anlagen mit Speicher", "Top 20 % aller Anlagen"]
    assert u["zusatz_text"] == "Ihr Speicher hat in den letzten 12 Monaten rund 33 Prozentpunkte beigetragen."
    assert u["hebel"] == []                                               # mit Speicher kein Speicher-Hebel
    d = k["direktnutzung"]
    assert (d["wert"], d["stufe"], texte(d)) == (38.9, "bronze", [None])
    assert d["vergleich"][0]["median_text"] == "FIX-PV-Anlagen liegen meist um 50 %."
    w = k["winter"]
    assert (w["zeitraum"], w["wert"], w["stufe"], texte(w)[0]) == ("2025-26", 42.9, "gold",
                                                                   "Obere Hälfte der Anlagen mit Speicher")
    assert w["zustand_text"] == "Saison 2026/27 läuft, Stand 20. Dezember: 46,1 %."
    leben = k["lebensleistung"]
    assert (leben["wert"], leben["stufe"], leben["vergleich"], leben["vergleich_hinweis"]) == (1.8, "bronze", [], None)
    assert leben["fortschritt_text"] == "Noch 1,2 Sonnenjahre bis Silber, voraussichtlich im Frühjahr 2028"
    assert leben["zusatz_text"] == "18,0 MWh erzeugt, 2,2 t CO₂ vermieden"
    laden = k["solar_laden"]
    assert (laden["wert"], laden["stufe"]) == (1.5, None)
    assert [(h["art"], h["produkt"], h["aktion"]) for h in laden["hebel"]] == [("verhalten", False, "wallbox")]
    assert k["gemeinschaft"]["zustand_text"] == "Noch nicht dabei. Bronze ab dem ersten Monat mit geteiltem Strom."
    assert daten["smartassistant"]["art"] == "vorhanden" and daten["gea"] is None
    # Chronik hinter den 8 festen Abzeichen, nach Datum
    chronik = daten["abzeichen"][FESTE_ABZEICHEN:]
    assert chronik and all(a["id"].startswith(("stufe_", "abschluss_")) for a in chronik)
    assert {"stufe_unabhaengigkeit_gold", "abschluss_winter_2025-26", "stufe_lebensleistung_bronze"} <= {
        a["id"] for a in chronik}
    jahr = demo.get("/api/anlagen/demo-1/jahr").json()
    vertrag.jahresrueckblick(jahr)
    assert jahr["vergleich_band"] == {"kategorie": "unabhaengigkeit", "gross": "Top 20 %",
                                      "zeile": "Ihre Unabhängigkeit im Vergleich mit allen FIX-PV-Anlagen",
                                      "klein": "300 erfundene Anlagen, Stand 21. Dezember"}
    assert jahr["stufen_hinweis"] == "Stand 20. Dezember. Der Jahreswert steht Anfang Jänner fest."


def test_demo_2_erwartungen(demo):
    daten = einblicke_von(demo, "demo-2")
    k = kategorien_von(daten)
    assert "solar_laden" not in k                                         # keine Ladewerte
    u = k["unabhaengigkeit"]
    assert (u["wert"], u["stufe"]) == (38.9, "bronze")
    # Abweichung vom Vertrag (Top 30 %): Band aus der Flotte mit dem Startwert fixpv-flotte-2025
    assert u["vergleich"][0]["gruppe"] == "ohne_speicher" and u["vergleich"][0]["band_prozent"] == 25
    speicher = u["hebel"][0]
    assert (speicher["art"], speicher["stufe"], speicher["von"], speicher["bis"]) == ("speicher", "gold", 65.6, 72.3)
    assert speicher["text"] == "Mit einem Speicher wäre 2026 Gold in der Unabhängigkeit erreichbar gewesen, geschätzt."
    assert daten["speicher_potenzial"]["stufen_zeile"] == ("Damit wäre 2026 Gold in der Unabhängigkeit erreichbar "
                                                           "gewesen, geschätzt.")
    d = k["direktnutzung"]
    assert (d["wert"], d["stufe"], d["abstand"], d["skala_position"], texte(d)) == (
        49.7, "bronze", 0.3, 1.98, ["Top 40 % aller Anlagen"])
    assert [(h["art"], h["produkt"], h["stufe"]) for h in d["hebel"]] == [
        ("verhalten", False, "silber"), ("smartassistant", True, "silber")]
    assert (d["hebel"][1]["von"], d["hebel"][1]["bis"]) == (58.2, 65.9)   # [K]: 58,3 bis 65,9
    w = k["winter"]
    assert (w["wert"], w["stufe"], w["hebel"][0]["stufe"], w["hebel"][0]["von"], w["hebel"][0]["bis"]) == (
        21.5, "bronze", "gold", 40.0, 44.7)
    assert w["zustand_text"] == "Saison 2026/27 läuft, Stand 20. Dezember: 23,9 %."
    leben = k["lebensleistung"]
    assert (leben["wert"], leben["zusatz_text"]) == (2.2, "15,8 MWh erzeugt, 1,9 t CO₂ vermieden")
    assert leben["fortschritt_text"].endswith("voraussichtlich im Herbst 2027")
    karte = daten["smartassistant"]
    assert karte["art"] == "heizstab"
    assert abs(karte["von_kwh"] - 710) <= 10 and abs(karte["bis_kwh"] - 1060) <= 10
    assert karte["eur_zeile"] == "Wird Ihr Warmwasser heute mit Strom erwärmt, sind das geschätzt 150 bis 230 € im Jahr."
    jahr = demo.get("/api/anlagen/demo-2/jahr").json()
    vertrag.jahresrueckblick(jahr)
    assert jahr["stufen_schaetzung"] == ("Mit einem Speicher wäre 2026 Gold in der Unabhängigkeit erreichbar "
                                         "gewesen, geschätzt.")


def test_demo_3_regressionswerte(demo):
    daten = einblicke_von(demo, "demo-3")
    k = kategorien_von(daten)
    werte = {s: (v["wert"], v["stufe"]) for s, v in k.items()}
    assert werte == {"unabhaengigkeit": (96.6, "diamant"), "direktnutzung": (51.4, "silber"),
                     "winter": (84.8, "diamant"), "gemeinschaft": (36.1, "gold"),
                     "lebensleistung": (1.9, "bronze")}
    for schluessel in ("unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft"):
        assert k[schluessel]["vergleich"] == []
        assert k[schluessel]["vergleich_hinweis"] == "Für Mehrparteienhäuser gibt es noch keinen Vergleich."
    assert k["gemeinschaft"]["zustand_text"] == "Dezember noch vorläufig."
    assert all(not h["produkt"] for kat in k.values() for h in kat["hebel"])   # kein Produkt-Hebel bei einer GEA
    gea_jahr = daten["gea"]
    assert gea_jahr["gea"]["datenstand"]["daten_bis"] == "2026-11-30"
    assert gea_jahr["fusszeile"] == "Werte des Netzbetreibers, Daten bis 30. November 2026. Dezember vorläufig."
    assert (gea_jahr["summe"]["genutzt_prozent"], gea_jahr["summe"]["im_haus_genutzt_kwh"]) == (36.1, 5704.5)
    assert daten["smartassistant"]["art"] == "ohne_zahl"
    assert daten["annahmen"]["hinweis"].endswith("Strom für die Wohnungen im Haus zählt mit dem GEA-Preis von 0 ct "
                                                 "je kWh.")
    assert daten["vorteil_jahr_eur"] == pytest.approx(1956.53, abs=0.01)
    chronik = {a["id"]: a["erreicht_am"] for a in daten["abzeichen"][FESTE_ABZEICHEN:]}
    assert (chronik["stufe_gemeinschaft_bronze"], chronik["stufe_gemeinschaft_gold"]) == ("2025-04-30", "2026-03-31")
    jahr = demo.get("/api/anlagen/demo-3/jahr").json()
    vertrag.jahresrueckblick(jahr)
    assert jahr["vergleich_band"] is None and jahr["vergleich_gemeinsam"]["gross"] == "2,8 GWh"
    assert jahr["gea"]["fusszeile"] == gea_jahr["fusszeile"] and jahr["vorteil_eur"] == daten["vorteil_jahr_eur"]


def test_alte_felder_unveraendert(demo):
    daten = einblicke_von(demo, "demo-1")
    alt = {"datum", "vorteil_heute_eur", "vorteil_monat_eur", "vorteil_jahr_eur", "co2_heute_kg", "co2_jahr_kg",
           "rekord_tag", "heute_ist_rekord", "serie_tage", "abzeichen", "tipps", "speicher_potenzial", "annahmen"}
    assert alt | {"stufen", "smartassistant", "gea"} == set(daten)
    assert [a["id"] for a in daten["abzeichen"][:FESTE_ABZEICHEN]] == [
        "erste_mwh", "zehn_mwh", "sonnenkoenig", "winterheld", "autarkie_tag", "serie_7", "eigenverbrauch_monat",
        "ein_jahr"]
    assert daten["annahmen"]["hinweis"] == einblicke.annahmen().hinweis          # ohne GEA kein Zusatzsatz


def test_ohne_ganzen_verlauf_keine_stufen_und_keine_chronik():
    alle = reihe(date(2025, 1, 1), HEUTE, pv=40, verbrauch=10, bezug=2, einspeisung=32)
    ohne = anlage(inbetriebnahme=date(2025, 1, 1), hat_smartassistant=False)
    teil = einblicke._gemeinschaft_einblicke(ohne, alle, HEUTE, vollstaendig=False, hat_speicher=False,
                                             gea_daten=None, datum_bekannt=False)
    assert (teil.stufen, teil.chronik, teil.stufen_zeile, teil.smartassistant) == (None, [], None, None)
    mit = anlage(inbetriebnahme=date(2025, 1, 1), hat_smartassistant=True)
    teil = einblicke._gemeinschaft_einblicke(mit, alle, HEUTE, vollstaendig=False, hat_speicher=False,
                                             gea_daten=None, datum_bekannt=False)
    assert teil.stufen is None and teil.smartassistant.art == "vorhanden"        # die Karte braucht keine Werte
    teil = einblicke._gemeinschaft_einblicke(ohne, alle, HEUTE, vollstaendig=True, hat_speicher=False,
                                             gea_daten=None, datum_bekannt=True)
    assert teil.stufen is not None and teil.chronik and teil.smartassistant.art == "heizstab"


# ------------------------------------------------------------------ Filter je Kunde (6.3)

def einstellungen_setzen(client, **werte):
    aktuell = client.get("/api/einstellungen").json()
    antwort = client.put("/api/einstellungen", json=aktuell | werte)
    assert antwort.status_code == 200, antwort.text


def test_filter_widerspruch_und_angebote_aus(demo):
    einstellungen_setzen(demo, vergleich=False)
    zwei = einblicke_von(demo, "demo-2")
    for kategorie in zwei["stufen"]["kategorien"]:
        assert kategorie["vergleich"] == [] and kategorie["vergleich_hinweis"] is None
    assert any(h["produkt"] for k in zwei["stufen"]["kategorien"] for h in k["hebel"])   # Angebote noch an
    jahr = demo.get("/api/anlagen/demo-2/jahr").json()
    assert jahr["vergleich_band"] is None and jahr["vergleich_gemeinsam"] is not None
    assert all(k["vergleich"] == [] for k in jahr["stufen"])

    einstellungen_setzen(demo, vergleich=True, angebote=False)
    zwei = einblicke_von(demo, "demo-2")
    assert kategorien_von(zwei)["unabhaengigkeit"]["vergleich"]                        # Vergleich wieder da
    assert not any(h["produkt"] for k in zwei["stufen"]["kategorien"] for h in k["hebel"])
    assert [h["art"] for h in kategorien_von(zwei)["direktnutzung"]["hebel"]] == ["verhalten"]
    assert zwei["speicher_potenzial"] is not None and zwei["speicher_potenzial"]["stufen_zeile"] is None
    assert zwei["smartassistant"] is None
    assert einblicke_von(demo, "demo-1")["smartassistant"]["art"] == "vorhanden"        # bleibt
    jahr = demo.get("/api/anlagen/demo-2/jahr").json()
    assert jahr["stufen_schaetzung"] is None and jahr["vergleich_band"] is not None
    assert not any(h["produkt"] for k in jahr["stufen"] for h in k["hebel"])

    # Der Zwischenspeicher bleibt ungefiltert: wieder alles an, wieder alles da
    einstellungen_setzen(demo, angebote=True)
    zwei = einblicke_von(demo, "demo-2")
    assert zwei["smartassistant"]["art"] == "heizstab"
    assert zwei["speicher_potenzial"]["stufen_zeile"] == ("Damit wäre 2026 Gold in der Unabhängigkeit erreichbar "
                                                          "gewesen, geschätzt.")
