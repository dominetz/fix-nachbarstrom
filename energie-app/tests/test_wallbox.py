"""Wallbox (energie/wallbox.py), VERTRAG-GEMEINSCHAFT 4.6, 5.5, 6.4, 7.5, 7.7.

Demo: Status aus der Simulation, Einstellungen je Anlage und Wiener Tag, jedes übernommene Ändern zählt einen
Steuerbefehl im Kontingent (huawei/kontingent.py, Datenbank im tmp_path). Huawei: keine Schnittstelle →
`unterstuetzt` False und 409, ohne Abruf und ohne Kontingent. CSRF und 401 prüft auch tests/test_freunde.py.
"""
import asyncio
import json
import logging
import sqlite3
from datetime import date, datetime, timedelta

import httpx
import pytest
import vertrag
from fastapi.testclient import TestClient

from energie import auth, config, wallbox
from energie.huawei.kontingent import kontingent
from energie.main import erstelle_app
from energie.modelle import Anlage, LiveWerte, Tagesbilanz, Tagesverlauf, Zeitpunkt

WIEN = vertrag.WIEN
JETZT = datetime(2026, 12, 21, 13, 2, 11, tzinfo=WIEN)
STATUS = "/api/anlagen/demo-1/wallbox"
EINSTELLEN = "/api/anlagen/demo-1/wallbox/einstellungen"
STANDARD = {"modus": "sofort", "min_leistung_kw": None, "max_leistung_kw": 11.0, "zeitplan_beginn": None,
            "zeitplan_ende": None, "ziel_kwh": None}
SONNE_NETZ = {"modus": "sonne_netz", "min_leistung_kw": 1.4, "max_leistung_kw": 7.4, "zeitplan_beginn": None,
              "zeitplan_ende": None, "ziel_kwh": None}
HINWEIS = ("Huawei bietet für Wallboxen derzeit keine Schnittstelle an, über die diese App Werte lesen oder "
           "Einstellungen ändern kann. Lademodus und Ladeleistung stellen Sie in der FusionSolar-App ein.")
NICHT_STEUERBAR = "Diese Wallbox lässt sich in der App nicht steuern. Einstellungen nehmen Sie in der FusionSolar-App vor."
NICHT_ABRUFBAR = "Die Anlagendaten sind gerade nicht abrufbar. Bitte versuchen Sie es später noch einmal."


def angemeldet(app, benutzer: str = "demo") -> TestClient:
    client = TestClient(app, base_url="https://testserver")
    client.cookies.set(auth.COOKIE_NAME, auth.sitzung_erzeugen(benutzer))
    return client


@pytest.fixture
def zeit(feste_zeit):
    return feste_zeit(JETZT)


@pytest.fixture
def demo(zeit) -> TestClient:
    return angemeldet(erstelle_app())


def verbraucht(benutzer: str = "demo") -> int:
    return kontingent().stand(benutzer, "steuerung").verbraucht


def einstellen(client: TestClient, werte: dict, pfad: str = EINSTELLEN):
    return client.put(pfad, json=werte)


# ------------------------------------------------------------------ Status (Demo)

def test_status_demo_1_aus_der_simulation(demo):
    antwort = demo.get(STATUS)
    assert antwort.status_code == 200 and antwort.headers["cache-control"] == "no-store"
    status = antwort.json()
    assert set(status) == {"anlage_id", "unterstuetzt", "hinweis", "demo", "zustand", "leistung_kw",
                           "energie_heute_kwh", "sonnenanteil_heute_prozent", "nennleistung_kw",
                           "mindestleistung_kw", "einstellungen", "kontingent", "zeitpunkt"}
    assert (status["anlage_id"], status["unterstuetzt"], status["hinweis"], status["demo"]) == ("demo-1", True, None,
                                                                                                True)
    assert (status["nennleistung_kw"], status["mindestleistung_kw"]) == (11.0, 1.4)
    assert status["einstellungen"] == STANDARD
    assert status["kontingent"] == {"art": "steuerung", "grenze": 100, "reserve": 10, "verbraucht": 0, "rest": 90,
                                    "neu_ab": "2026-12-22T01:00:00+01:00"}
    # Messwerte wie in /live und /tag (gleiche Simulation)
    live = demo.get("/api/anlagen/demo-1/live").json()
    tag = demo.get("/api/anlagen/demo-1/tag").json()
    assert status["leistung_kw"] == round(live["wallbox_kw"], 1)
    assert status["zustand"] == ("laedt" if status["leistung_kw"] > 0 else "bereit")
    assert status["zeitpunkt"] == live["zeitpunkt"]
    assert vertrag.zeit(status["zeitpunkt"], "zeitpunkt") <= JETZT
    if tag["bilanz"].get("wallbox_kwh") is not None:
        geladen, sonne = tag["bilanz"]["wallbox_kwh"], tag["bilanz"]["wallbox_sonne_kwh"]
    else:
        geladen = sum(p["wallbox_kw"] or 0 for p in tag["punkte"]) * 5 / 60
        sonne = sum(max((p["wallbox_kw"] or 0) - p["netz_bezug_kw"], 0) for p in tag["punkte"]) * 5 / 60
    assert status["energie_heute_kwh"] == round(geladen, 1)
    assert status["sonnenanteil_heute_prozent"] == (round(sonne / geladen * 100) if geladen >= 0.05 else None)


@pytest.mark.parametrize("anlage_id,text", [
    ("demo-2", "Diese Anlage hat keine Wallbox."),
    ("demo-3", "Diese Anlage hat keine Wallbox."),
    ("demo-9", "Diese Anlage wurde nicht gefunden."),
    ("NE=1", "Diese Anlage wurde nicht gefunden."),
])
def test_ohne_ladestation_oder_unbekannt_404(demo, anlage_id, text):
    for antwort in (demo.get(f"/api/anlagen/{anlage_id}/wallbox"),
                    einstellen(demo, SONNE_NETZ, f"/api/anlagen/{anlage_id}/wallbox/einstellungen")):
        assert (antwort.status_code, antwort.json()) == (404, {"detail": text})
    assert verbraucht() == 0


def test_fremde_wallbox_weder_lesen_noch_aendern(zeit, monkeypatch):
    monkeypatch.setattr(config, "KUNDEN_JSON", json.dumps(
        {"anna": {"name": "Familie Anna", "passwort_hash": "nur-fuer-tests", "anlagen": ["demo-2"]}}))
    app = erstelle_app()
    anna, demo = angemeldet(app, "anna"), angemeldet(app)
    for antwort in (anna.get(STATUS), einstellen(anna, SONNE_NETZ)):
        assert (antwort.status_code, antwort.json()) == (404, {"detail": "Diese Anlage wurde nicht gefunden."})
    assert demo.get(STATUS).json()["einstellungen"] == STANDARD
    assert (verbraucht("anna"), verbraucht()) == (0, 0)


# ------------------------------------------------------------------ Prüfung (6.4, Texte 7.7)

LADEMODUS = "Bitte wählen Sie einen Lademodus."
HOECHST = "Bitte wählen Sie eine Höchstleistung zwischen 1,4 und 11,0 kW."
MINDEST = "Bitte wählen Sie eine Mindestleistung zwischen 1,4 kW und der Höchstleistung."
VIERTEL = "Bitte geben Sie Beginn und Ende im Viertelstundentakt an, zum Beispiel 22:00."
GLEICH = "Beginn und Ende dürfen nicht gleich sein."
ZIEL = "Bitte geben Sie eine Zielenergie zwischen 1 und 100 kWh an."
ZEITPLAN = {"modus": "zeitplan", "max_leistung_kw": 11.0}

FALSCH = [
    ({}, LADEMODUS),
    ({"modus": "turbo", "max_leistung_kw": 11.0}, LADEMODUS),
    ({"modus": "Sofort", "max_leistung_kw": 11.0}, LADEMODUS),
    ({"modus": "sofort"}, HOECHST),
    ({"modus": "sofort", "max_leistung_kw": None}, HOECHST),
    ({"modus": "sofort", "max_leistung_kw": 1.3}, HOECHST),
    ({"modus": "sofort", "max_leistung_kw": 11.06}, HOECHST),          # gerundet 11,1
    ({"modus": "sonne", "max_leistung_kw": 0}, HOECHST),
    ({"modus": "sonne_netz", "max_leistung_kw": 7.4}, MINDEST),
    ({"modus": "sonne_netz", "min_leistung_kw": 1.3, "max_leistung_kw": 7.4}, MINDEST),
    ({"modus": "sonne_netz", "min_leistung_kw": 7.5, "max_leistung_kw": 7.4}, MINDEST),
    (ZEITPLAN | {"zeitplan_beginn": "22:10", "zeitplan_ende": "06:00"}, VIERTEL),
    (ZEITPLAN | {"zeitplan_beginn": "24:00", "zeitplan_ende": "06:00"}, VIERTEL),
    (ZEITPLAN | {"zeitplan_beginn": "7:00", "zeitplan_ende": "06:00"}, VIERTEL),
    (ZEITPLAN | {"zeitplan_beginn": "22:00"}, VIERTEL),
    (ZEITPLAN | {"zeitplan_beginn": "22:00", "zeitplan_ende": "22:00:00"}, GLEICH),
    ({"modus": "sofort", "max_leistung_kw": 11.0, "ziel_kwh": 0}, ZIEL),
    ({"modus": "sofort", "max_leistung_kw": 11.0, "ziel_kwh": 101}, ZIEL),
    ({"modus": "sofort", "max_leistung_kw": 11.0, "ziel_kwh": 12.5}, ZIEL),
]


@pytest.mark.parametrize("werte,text", FALSCH, ids=[f"{i}-{t[:20]}" for i, (_, t) in enumerate(FALSCH)])
def test_falsche_einstellungen_422_mit_text(demo, werte, text):
    antwort = einstellen(demo, werte)
    assert (antwort.status_code, antwort.json()) == (422, {"detail": text})
    assert demo.get(STATUS).json()["einstellungen"] == STANDARD
    assert verbraucht() == 0


@pytest.mark.parametrize("roh,text", [('{"modus":"sofort","max_leistung_kw":NaN}', HOECHST),
                                      ('{"modus":"sofort","max_leistung_kw":11,"ziel_kwh":Infinity}', ZIEL)])
def test_nan_und_unendlich_422(demo, roh, text):
    antwort = demo.put(EINSTELLEN, content=roh, headers={"content-type": "application/json"})
    assert (antwort.status_code, antwort.json()) == (422, {"detail": text})


def test_kein_json_objekt_422_ohne_echo(demo):
    antwort = demo.put(EINSTELLEN, json=["sofort", 11])
    assert antwort.status_code == 422 and "sofort" not in antwort.text
    assert demo.put(EINSTELLEN, content="modus=sofort", headers={"content-type": "text/plain"}).status_code == 422


def test_normalisiert_unpassende_felder_auf_null(demo):
    antwort = einstellen(demo, {"modus": "sonne", "min_leistung_kw": 3, "max_leistung_kw": 7.36,
                                "zeitplan_beginn": "22:00", "zeitplan_ende": "06:00", "ziel_kwh": 40.0,
                                "unbekannt": "weg"})
    assert antwort.status_code == 200
    assert antwort.json()["status"]["einstellungen"] == {"modus": "sonne", "min_leistung_kw": None,
                                                         "max_leistung_kw": 7.4, "zeitplan_beginn": None,
                                                         "zeitplan_ende": None, "ziel_kwh": 40}
    antwort = einstellen(demo, ZEITPLAN | {"min_leistung_kw": 2, "zeitplan_beginn": " 22:00:00 ",
                                           "zeitplan_ende": "06:15"})
    assert antwort.json()["status"]["einstellungen"] == {"modus": "zeitplan", "min_leistung_kw": None,
                                                         "max_leistung_kw": 11.0, "zeitplan_beginn": "22:00",
                                                         "zeitplan_ende": "06:15", "ziel_kwh": None}
    antwort = einstellen(demo, {"modus": "sonne_netz", "min_leistung_kw": 1.44, "max_leistung_kw": 1.36})
    assert antwort.json()["status"]["einstellungen"] == SONNE_NETZ | {"max_leistung_kw": 1.4}


# ------------------------------------------------------------------ Steuerbefehle und Kontingent

def test_ein_befehl_je_aenderung_gleichheit_zaehlt_nicht(demo):
    antwort = einstellen(demo, SONNE_NETZ)
    assert antwort.status_code == 200
    assert antwort.json()["geaendert"] is True
    status = antwort.json()["status"]
    assert status["einstellungen"] == SONNE_NETZ
    assert (status["kontingent"]["verbraucht"], status["kontingent"]["rest"]) == (1, 89)
    # gleiche Werte (auch anders geschrieben): nichts zu tun, zählt nicht
    for gleich in (SONNE_NETZ, {"modus": "sonne_netz", "min_leistung_kw": 1.40, "max_leistung_kw": 7.41,
                                "ziel_kwh": None, "zeitplan_beginn": "08:00"}):
        antwort = einstellen(demo, gleich)
        assert antwort.status_code == 200 and antwort.json()["geaendert"] is False
        assert antwort.json()["status"]["kontingent"]["verbraucht"] == 1
    # viele Werte auf einmal: ein Befehl
    antwort = einstellen(demo, ZEITPLAN | {"max_leistung_kw": 9.0, "zeitplan_beginn": "22:00",
                                           "zeitplan_ende": "06:00", "ziel_kwh": 30})
    assert antwort.json()["geaendert"] is True and antwort.json()["status"]["kontingent"]["verbraucht"] == 2
    assert einstellen(demo, STANDARD).json()["status"]["kontingent"]["verbraucht"] == 3
    assert demo.get(STATUS).json()["einstellungen"] == STANDARD
    assert verbraucht() == 3


def test_erschoepft_429_bis_zum_neuen_tag(demo, zeit, monkeypatch):
    monkeypatch.setattr(config, "KONTINGENT_STEUERUNG_TAG", 12)        # 12 − 10 Reserve = 2 für die App
    assert einstellen(demo, SONNE_NETZ).status_code == 200
    zweite = SONNE_NETZ | {"max_leistung_kw": 5.0}
    assert einstellen(demo, zweite).json()["status"]["kontingent"]["rest"] == 0
    antwort = einstellen(demo, STANDARD)
    assert (antwort.status_code, antwort.json()) == (429, {"detail": "Heute sind keine Änderungen mehr möglich. "
                                                                     "Ab 1:00 Uhr wieder."})
    assert antwort.headers["retry-after"] == str(11 * 3600 + 57 * 60 + 49)    # bis 22.12. 1:00 (UTC-Mitternacht)
    assert demo.get(STATUS).json()["einstellungen"] == zweite                   # nichts übernommen
    assert einstellen(demo, zweite).json()["geaendert"] is False                # Gleiches geht immer
    assert verbraucht() == 2
    # neuer Wiener Tag (nach 1:00): Standard-Einstellungen, neues Kontingent
    zeit.vor(hours=12)
    status = demo.get(STATUS).json()
    assert status["einstellungen"] == STANDARD
    assert (status["kontingent"]["verbraucht"], status["kontingent"]["neu_ab"]) == (0, "2026-12-23T01:00:00+01:00")
    assert einstellen(demo, SONNE_NETZ).status_code == 200


def test_erschoepft_im_sommer_ab_2_uhr(feste_zeit, monkeypatch):
    feste_zeit(datetime(2026, 7, 1, 23, 30, tzinfo=WIEN))
    monkeypatch.setattr(config, "KONTINGENT_STEUERUNG_TAG", 11)
    demo = angemeldet(erstelle_app())
    assert einstellen(demo, SONNE_NETZ).status_code == 200
    antwort = einstellen(demo, STANDARD)
    assert antwort.json() == {"detail": "Heute sind keine Änderungen mehr möglich. Ab 2:00 Uhr wieder."}
    assert antwort.headers["retry-after"] == str(150 * 60)


def test_befehl_nicht_gesendet_wird_zurueckgebucht(demo, monkeypatch, caplog):
    async def nicht_gesendet(self, anlage, neu):
        raise wallbox.BefehlNichtGesendet()

    monkeypatch.setattr(wallbox.DemoWallbox, "anwenden", nicht_gesendet)
    antwort = einstellen(demo, SONNE_NETZ)
    assert (antwort.status_code, antwort.json()) == (503, {"detail": NICHT_ABRUFBAR})
    assert verbraucht() == 0
    assert demo.get(STATUS).json()["einstellungen"] == STANDARD


def test_unklarer_fehler_zaehlt_den_befehl(demo, monkeypatch, caplog):
    async def kaputt(self, anlage, neu):
        raise TimeoutError("Wallbox antwortet nicht")

    monkeypatch.setattr(wallbox.DemoWallbox, "anwenden", kaputt)
    with caplog.at_level(logging.ERROR):
        antwort = einstellen(demo, SONNE_NETZ)
    assert (antwort.status_code, antwort.json()) == (503, {"detail": NICHT_ABRUFBAR})
    assert verbraucht() == 1                         # vielleicht hinausgegangen: zählt
    assert "Wallbox antwortet nicht" not in antwort.text


def test_kontingent_nicht_lesbar_kein_befehl(demo, monkeypatch):
    from energie.huawei import kontingent as kontingent_modul

    def kaputt(self, *args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(kontingent_modul.Kontingent, "verbrauchen", kaputt)
    antwort = einstellen(demo, SONNE_NETZ)
    assert (antwort.status_code, antwort.json()) == (503, {"detail": NICHT_ABRUFBAR})
    assert demo.get(STATUS).json()["einstellungen"] == STANDARD


def test_anwenden_nicht_unterstuetzt_409_und_zurueckgebucht(demo, monkeypatch):
    async def nein(self, anlage, neu):
        raise wallbox.NichtUnterstuetzt()

    monkeypatch.setattr(wallbox.DemoWallbox, "anwenden", nein)
    antwort = einstellen(demo, SONNE_NETZ)
    assert (antwort.status_code, antwort.json()) == (409, {"detail": NICHT_STEUERBAR})
    assert verbraucht() == 0


def test_datenquelle_gestoert_503(demo, monkeypatch):
    from energie.demo import DemoDatenquelle

    async def gestoert(self, anlage_id):
        raise ConnectionError("weg")

    monkeypatch.setattr(DemoDatenquelle, "live", gestoert)
    for antwort in (demo.get(STATUS), einstellen(demo, SONNE_NETZ)):
        assert (antwort.status_code, antwort.json()) == (503, {"detail": NICHT_ABRUFBAR})
    assert verbraucht() == 0


async def test_gleichzeitige_aenderungen_nacheinander(zeit, monkeypatch):
    original = wallbox.DemoWallbox.anwenden

    async def langsam(self, anlage, neu):           # wie ein echter Befehl: dauert
        await asyncio.sleep(0.01)
        await original(self, anlage, neu)

    monkeypatch.setattr(wallbox.DemoWallbox, "anwenden", langsam)
    app = erstelle_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://testserver",
                                 cookies={auth.COOKIE_NAME: auth.sitzung_erzeugen("demo")}) as client:
        antworten = await asyncio.gather(*(client.put(EINSTELLEN, json=SONNE_NETZ) for _ in range(5)))
    assert [a.status_code for a in antworten] == [200] * 5
    assert sorted(a.json()["geaendert"] for a in antworten) == [False] * 4 + [True]
    assert verbraucht() == 1


def test_einstellungen_je_anlage_und_app(zeit):
    app = erstelle_app()
    demo = angemeldet(app)
    einstellen(demo, SONNE_NETZ)
    assert angemeldet(app).get(STATUS).json()["einstellungen"] == SONNE_NETZ     # gleiche App, andere Sitzung
    assert angemeldet(erstelle_app()).get(STATUS).json()["einstellungen"] == STANDARD   # Neustart: Standard
    assert verbraucht() == 1                         # das Kontingent bleibt (Datenbank)


# ------------------------------------------------------------------ Rechnung im Demo-Status

def _punkt(minute: int, wallbox_kw, bezug_kw) -> Zeitpunkt:
    return Zeitpunkt(zeit=JETZT.replace(hour=12, minute=minute, second=0), pv_kw=5.0, haus_kw=0.5,
                     netz_bezug_kw=bezug_kw, netz_einspeisung_kw=0.0, speicher_soc=None, wallbox_kw=wallbox_kw)


def _verlauf(punkte, wallbox_kwh=None, wallbox_sonne_kwh=None) -> Tagesverlauf:
    bilanz = Tagesbilanz(datum=JETZT.date(), pv_kwh=10.0, verbrauch_kwh=8.0, netz_bezug_kwh=2.0, einspeisung_kwh=4.0,
                         eigenverbrauch_kwh=6.0, autarkie_prozent=75.0, eigenverbrauch_prozent=60.0,
                         wallbox_kwh=wallbox_kwh, wallbox_sonne_kwh=wallbox_sonne_kwh)
    return Tagesverlauf(datum=JETZT.date(), punkte=punkte, bilanz=bilanz)


class FesteQuelle:
    """Für DemoWallbox: feste Live-Werte und ein fester Tagesverlauf."""

    def __init__(self, live: LiveWerte, verlauf: Tagesverlauf) -> None:
        self._live, self._verlauf = live, verlauf

    def jetzt(self) -> datetime:
        return config.jetzt()

    async def live(self, anlage_id):
        return self._live

    async def tag(self, anlage_id, datum):
        assert datum == JETZT.date()
        return self._verlauf


def _live(wallbox_kw, *, veraltet=False) -> LiveWerte:
    return LiveWerte(zeitpunkt=JETZT - timedelta(minutes=2, seconds=11), pv_kw=5.0, haus_kw=0.5, netz_bezug_kw=0.0,
                     netz_einspeisung_kw=1.0, speicher_laden_kw=0.0, speicher_entladen_kw=0.0, speicher_soc=None,
                     wallbox_kw=wallbox_kw, veraltet=veraltet)


ANLAGE = Anlage(id="demo-1", name="Test", ort="Rankweil", leistung_kwp=10.0, speicher_kwh=None, hat_wallbox=True,
                inbetriebnahme=date(2024, 4, 1), hat_ladestation=True)


async def test_energie_aus_bilanz_sonst_aus_punkten_netz_zaehlt_zuerst(zeit):
    punkte = [_punkt(0, 6.0, 2.0), _punkt(5, 3.0, 5.0), _punkt(10, None, 1.0), _punkt(15, 0.0, 0.0)]
    geladen, sonne = wallbox.DemoWallbox._energie(_verlauf(punkte))
    assert geladen == pytest.approx(9.0 * 5 / 60) and sonne == pytest.approx(4.0 * 5 / 60)
    assert wallbox.DemoWallbox._energie(_verlauf(punkte, 12.0, 3.0)) == (12.0, 3.0)
    status = await wallbox.DemoWallbox(FesteQuelle(_live(3.04), _verlauf(punkte)), {}).status(ANLAGE, "demo")
    assert (status.zustand, status.leistung_kw, status.energie_heute_kwh, status.sonnenanteil_heute_prozent) == (
        "laedt", 3.0, 0.8, 44)
    assert status.zeitpunkt == JETZT - timedelta(minutes=2, seconds=11)


@pytest.mark.parametrize("wallbox_kw,veraltet,zustand", [(0.0, False, "bereit"), (None, False, "unbekannt"),
                                                         (0.04, True, "bereit")])
async def test_ohne_ladung_kein_sonnenanteil(zeit, wallbox_kw, veraltet, zustand):
    punkte = [_punkt(0, 0.5, 0.0)]                   # 0,04 kWh: unter 0,05
    status = await wallbox.DemoWallbox(FesteQuelle(_live(wallbox_kw, veraltet=veraltet), _verlauf(punkte)),
                                       {}).status(ANLAGE, "demo")
    assert (status.zustand, status.sonnenanteil_heute_prozent, status.energie_heute_kwh) == (zustand, None, 0.0)
    assert status.zeitpunkt == (JETZT if veraltet else JETZT - timedelta(minutes=2, seconds=11))


# ------------------------------------------------------------------ Huawei: nicht unterstützt

class HuaweiQuelle:
    """Wie HuaweiDatenquelle nach außen; jeder Abruf außer der Anlagenliste wäre ein Fehler."""

    def __init__(self) -> None:
        self.aufrufe: list[str] = []

    async def anlagen(self):
        self.aufrufe.append("anlagen")
        return [ANLAGE.model_copy(update={"id": "NE=1"}),
                ANLAGE.model_copy(update={"id": "NE=2", "hat_ladestation": None})]

    async def live(self, anlage_id):
        raise AssertionError("kein Live-Abruf für die Wallbox")

    async def tag(self, anlage_id, datum):
        raise AssertionError("kein Tages-Abruf für die Wallbox")

    async def monat(self, anlage_id, jahr, monat):
        raise AssertionError

    async def meldungen(self, anlage_id):
        raise AssertionError


def test_huawei_nicht_unterstuetzt_409_ohne_kontingent(zeit, monkeypatch):
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    monkeypatch.setattr(config, "KUNDEN_JSON", json.dumps(
        {"anna": {"name": "Familie Anna", "passwort_hash": "nur-fuer-tests", "anlagen": ["NE=1", "NE=2"]}}))
    quelle = HuaweiQuelle()
    anna = angemeldet(erstelle_app(datenquelle=quelle), "anna")
    antwort = anna.get("/api/anlagen/NE=1/wallbox")
    assert antwort.status_code == 200
    assert antwort.json() == {"anlage_id": "NE=1", "unterstuetzt": False, "hinweis": HINWEIS, "demo": False,
                              "zustand": "unbekannt", "leistung_kw": None, "energie_heute_kwh": None,
                              "sonnenanteil_heute_prozent": None, "nennleistung_kw": None,
                              "mindestleistung_kw": None, "einstellungen": None, "kontingent": None,
                              "zeitpunkt": "2026-12-21T13:02:11+01:00"}
    for werte in (SONNE_NETZ, {"modus": "turbo"}):
        antwort = anna.put("/api/anlagen/NE=1/wallbox/einstellungen", json=werte)
        assert (antwort.status_code, antwort.json()) == (409, {"detail": NICHT_STEUERBAR})
    assert verbraucht("anna") == 0
    antwort = anna.get("/api/anlagen/NE=2/wallbox")
    assert (antwort.status_code, antwort.json()) == (404, {"detail": "Diese Anlage hat keine Wallbox."})
    antwort = anna.get("/api/anlagen/NE=3/wallbox")
    assert (antwort.status_code, antwort.json()) == (404, {"detail": "Diese Anlage wurde nicht gefunden."})
    assert quelle.aufrufe == ["anlagen"]             # nur die (gespeicherte) Anlagenliste


def test_huawei_wallbox_wirft_nicht_unterstuetzt():
    with pytest.raises(wallbox.NichtUnterstuetzt):
        asyncio.run(wallbox.HuaweiWallbox().anwenden(ANLAGE, wallbox.STANDARD_DEMO))
