"""Einstellungen und Freunde (energie/einstellungen.py, energie/freunde.py), VERTRAG-GEMEINSCHAFT 4.5, 6.2, 7.7, 9.2.

Kunden kommen wie im Betrieb aus ENERGIE_KUNDEN (hier mit Platzhalter-Hash); angemeldet wird mit einem
signierten Sitzungs-Cookie statt über /api/login (spart die PBKDF2-Rechenzeit). Jede App hat eigene
Bremsen; die Datenbank liegt je Test im tmp_path.
"""
import hashlib
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest
import vertrag
from fastapi.testclient import TestClient

from energie import auth, config, datenbank, einstellungen, freunde
from energie.main import FREMDE_SEITE, erstelle_app
from energie.modelle import Kategorie, Stufen

APP_ORDNER = Path(__file__).resolve().parents[1]
WIEN = vertrag.WIEN
JETZT = datetime(2026, 12, 21, 13, 2, 11, tzinfo=WIEN)
EINSTELLUNGEN = "/api/einstellungen"
FREUNDE = "/api/freunde"
EINLADUNGEN = "/api/freunde/einladungen"
PRUEFEN = "/api/freunde/einladung/pruefen"
ANNEHMEN = "/api/freunde/einladung/annehmen"

KUNDEN = {
    "anna": ("Familie Anna", ["NE=1", "NE=2"]),
    "bert": ("Familie Bert", ["NE=3"]),
    "carla": ("Familie Carla", ["NE=4"]),
    "intern": ("FIX PV intern", ["*"]),
}


def kundenliste(eintraege: dict) -> str:
    return json.dumps({b: {"name": n, "passwort_hash": "nur-fuer-tests", "anlagen": a} for b, (n, a) in eintraege.items()})


@pytest.fixture
def konten(monkeypatch):
    """ENERGIE_KUNDEN setzen (Standard KUNDEN); liefert die Funktion zum Ändern."""
    def setzen(eintraege=KUNDEN):
        monkeypatch.setattr(config, "KUNDEN_JSON", kundenliste(eintraege))
    setzen()
    return setzen


@pytest.fixture
def als(konten, feste_zeit):
    """als("anna") → TestClient mit gültiger Sitzung für anna (eine App für den ganzen Test)."""
    zeit = feste_zeit(JETZT)
    app = erstelle_app()
    clients: dict[str, TestClient] = {}

    def client(benutzer: str) -> TestClient:
        if benutzer not in clients:
            neu = TestClient(app, base_url="https://testserver")
            neu.cookies.set(auth.COOKIE_NAME, auth.sitzung_erzeugen(benutzer))
            clients[benutzer] = neu
        return clients[benutzer]

    client.zeit = zeit
    client.app = app
    return client


def einladen(client: TestClient) -> dict:
    antwort = client.post(EINLADUNGEN)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def befreunden(als, wer: str, mit: str) -> dict:
    """wer lädt ein, mit nimmt an; liefert den Freund aus Sicht von `mit`."""
    code = einladen(als(wer))["code"]
    antwort = als(mit).post(ANNEHMEN, json={"code": code})
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def uebersicht(client: TestClient) -> dict:
    antwort = client.get(FREUNDE)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def freund(client: TestClient, anzeigename: str) -> dict | None:
    return next((f for f in uebersicht(client)["freunde"] if f["anzeigename"] == anzeigename), None)


def einstellungen_von(benutzer: str, **aenderung) -> dict:
    name, anlagen = KUNDEN[benutzer]
    return {"anzeigename": name, "vergleich": True, "angebote": True, "freunde_werte": False,
            "freunde_anlagen": list(anlagen)} | aenderung


def kategorie(schluessel: str, stufe: str | None, nummer: int, wert_text: str | None, *, vorlaeufig=False) -> Kategorie:
    return Kategorie(schluessel=schluessel, name=schluessel.capitalize(), untertitel="Unterzeile",
                     erklaerung="Erklärung", zeitraum="laufend", zeitraum_text="Letzte 12 Monate",
                     einheit="Sonnenjahre" if schluessel == "lebensleistung" else "%",
                     wert=1.0, wert_text=wert_text, stufe=stufe, stufe_nummer=nummer, vorlaeufig=vorlaeufig)


def beispiel_stufen(stand: date = date(2026, 12, 20)) -> Stufen:
    return Stufen(stand=stand, kategorien=[
        kategorie("unabhaengigkeit", "gold", 3, "62,6 %"),
        kategorie("direktnutzung", "bronze", 1, "38,9 %"),
        kategorie("winter", "gold", 3, "42,9 %", vorlaeufig=True),
        kategorie("gemeinschaft", "silber", 2, "31,0 %"),
        kategorie("lebensleistung", "bronze", 1, "1,8 Sonnenjahre"),
        kategorie("solar_laden", None, 0, "1,5 %"),
    ])


def stand(anlage_id: str) -> tuple[str, list] | None:
    with freunde._db().transaktion() as verbindung:
        zeile = verbindung.execute("SELECT stand, daten FROM stufen_stand WHERE anlage_id = ?", (anlage_id,)).fetchone()
    return None if zeile is None else (zeile[0], json.loads(zeile[1]))


def direkt_befreunden(benutzer: str, mit: str) -> None:
    """Freundschaft ohne Einladung (für die 50er-Grenze)."""
    kunden = auth.kunden_aus_config()
    with freunde._db().transaktion() as verbindung:
        for name in (benutzer, mit):
            einstellungen.zeile_sichern(verbindung, kunden[name])
        a, b = sorted((benutzer, mit))
        verbindung.execute("INSERT INTO freundschaften (a, b, seit) VALUES (?, ?, ?)", (a, b, JETZT.isoformat()))


# ------------------------------------------------------------------ Einstellungen

def test_einstellungen_standardwerte(als):
    assert als("anna").get(EINSTELLUNGEN).json() == {
        "anzeigename": "Familie Anna", "vergleich": True, "angebote": True, "freunde_werte": False,
        "freunde_anlagen": ["NE=1", "NE=2"]}
    assert als("anna").get(EINSTELLUNGEN).headers["cache-control"] == "no-store"


def test_einstellungen_speichern_normalisiert_und_liest_zurueck(als):
    antwort = als("anna").put(EINSTELLUNGEN, json={
        "anzeigename": "  Anna\u200b  und\tBert \x07", "vergleich": False, "angebote": False, "freunde_werte": True,
        "freunde_anlagen": ["NE=2", "NE=2"]})
    erwartet = {"anzeigename": "Anna und Bert", "vergleich": False, "angebote": False, "freunde_werte": True,
                "freunde_anlagen": ["NE=2"]}
    assert antwort.status_code == 200 and antwort.json() == erwartet
    assert als("anna").get(EINSTELLUNGEN).json() == erwartet
    assert als("bert").get(EINSTELLUNGEN).json()["anzeigename"] == "Familie Bert"   # je Kunde getrennt


def test_alle_eigenen_anlagen_gespeichert_als_null_neue_kommen_dazu(als, konten):
    assert als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", freunde_anlagen=["NE=2", "NE=1"])).status_code == 200
    with freunde._db().transaktion() as verbindung:
        assert verbindung.execute("SELECT freunde_anlagen, anzeigename FROM kunden WHERE benutzer = 'anna'").fetchone() \
            == (None, None)              # Standardname und alle Anlagen: folgt der Kundenliste
    konten(KUNDEN | {"anna": ("Familie Anna", ["NE=1", "NE=2", "NE=5"])})
    assert als("anna").get(EINSTELLUNGEN).json()["freunde_anlagen"] == ["NE=1", "NE=2", "NE=5"]


@pytest.mark.parametrize("name", ["A", "x" * 41, " \x00\x01 \u200b ", ""])
def test_anzeigename_2_bis_40_zeichen(als, name):
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename=name))
    assert (antwort.status_code, antwort.json()) == (422, {"detail": "Der Anzeigename muss 2 bis 40 Zeichen lang sein."})
    assert als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename="x" * 40)).status_code == 200


def test_fremde_anlage_422_und_pflichtfelder(als):
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", freunde_anlagen=["NE=1", "NE=3"]))
    assert (antwort.status_code, antwort.json()) == (422, {"detail": "Diese Anlage gehört nicht zu Ihrem Konto."})
    ohne = einstellungen_von("anna")
    del ohne["angebote"]
    antwort = als("anna").put(EINSTELLUNGEN, json=ohne)
    assert antwort.status_code == 422 and isinstance(antwort.json()["detail"], list)   # Pydantic-Liste
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", vergleich="ja"))
    assert antwort.status_code == 422 and "ja" not in antwort.text                    # kein Echo der Eingabe
    assert als("anna").get(EINSTELLUNGEN).json() == einstellungen_von("anna")            # nichts gespeichert


def test_vergleich_standard_aus_und_widerspruch(als, monkeypatch):
    kunden = {k: v for k, v in auth.kunden_aus_config().items() if k in KUNDEN}
    assert einstellungen.vergleich_ausgeschlossen(kunden) == set()
    # Widerspruch bei Standard an
    assert als("carla").put(EINSTELLUNGEN, json=einstellungen_von("carla", vergleich=False)).status_code == 200
    assert einstellungen.vergleich_ausgeschlossen(kunden) == {"NE=4"}
    assert einstellungen.lesen(kunden["carla"]).vergleich is False
    # Wer nur den Standard bestätigt, hat keine eigene Wahl (NULL): ein Wechsel des Standards gilt auch für ihn
    assert als("bert").put(EINSTELLUNGEN, json=einstellungen_von("bert", anzeigename="Bert")).status_code == 200
    assert als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna")).status_code == 200
    monkeypatch.setattr(config, "VERGLEICH_STANDARD", False)
    assert als("bert").get(EINSTELLUNGEN).json()["vergleich"] is False
    assert einstellungen.vergleich_ausgeschlossen(kunden) == {"NE=1", "NE=2", "NE=3", "NE=4"}
    # ausdrückliche Zustimmung bleibt
    assert als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", vergleich=True)).json()["vergleich"] is True
    assert einstellungen.vergleich_ausgeschlossen(kunden) == {"NE=3", "NE=4"}
    monkeypatch.setattr(config, "VERGLEICH_STANDARD", True)
    assert einstellungen.vergleich_ausgeschlossen(kunden) == {"NE=4"}
    # "*"-Konten schließen nichts aus, auch mit Widerspruch
    assert als("intern").put(EINSTELLUNGEN, json={"anzeigename": "Intern", "vergleich": False, "angebote": True,
                                                  "freunde_werte": False, "freunde_anlagen": []}).status_code == 200
    assert einstellungen.vergleich_ausgeschlossen(kunden) == {"NE=4"}


def test_lesen_ohne_zeile_und_bei_datenbankfehler_zurueckhaltend(als, monkeypatch):
    anna = auth.kunden_aus_config()["anna"]
    assert einstellungen.lesen(anna).model_dump() == einstellungen_von("anna")
    with freunde._db().transaktion() as verbindung:
        assert verbindung.execute("SELECT count(*) FROM kunden WHERE benutzer = 'anna'").fetchone() == (0,)

    def kaputt():
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(einstellungen, "db", kaputt)
    gelesen = einstellungen.lesen(anna)
    assert (gelesen.vergleich, gelesen.angebote) == (False, False)


# ------------------------------------------------------------------ Einladen, prüfen, annehmen

def test_einladung_pruefen_annehmen_einmal(als):
    neu = einladen(als("anna"))
    assert re.fullmatch(r"[A-Za-z0-9_-]{24}", neu["code"]) and re.fullmatch(r"[0-9a-f]{12}", neu["id"])
    assert neu["erstellt"] == "2026-12-21T13:02:11+01:00" and neu["ablauf"] == "2026-12-28T13:02:11+01:00"
    assert [e["id"] for e in uebersicht(als("anna"))["einladungen"]] == [neu["id"]]
    assert "code" not in uebersicht(als("anna"))["einladungen"][0]
    vorschau = als("bert").post(PRUEFEN, json={"code": neu["code"]})
    assert vorschau.status_code == 200
    assert vorschau.json() == {"von_anzeigename": "Familie Anna", "ablauf": neu["ablauf"]}
    angenommen = als("bert").post(ANNEHMEN, json={"code": neu["code"]})
    assert angenommen.status_code == 200
    anna = angenommen.json()
    assert anna["kennung"] == uebersicht(als("anna"))["ich"]["kennung"]
    assert (anna["anzeigename"], anna["seit"], anna["fiktiv"], anna["werte_sichtbar"]) == ("Familie Anna", "2026-12-21",
                                                                                         False, False)
    assert anna["anlagen"] == [{"bezeichnung": "Anlage 1", "stand": None, "stufen": []},
                               {"bezeichnung": "Anlage 2", "stand": None, "stufen": []}]
    # Einmal-Code: verbraucht, auch für andere, mit demselben Text
    for wer in ("bert", "carla"):
        for pfad in (PRUEFEN, ANNEHMEN):
            antwort = als(wer).post(pfad, json={"code": neu["code"]})
            assert (antwort.status_code, antwort.json()) == (404, {"detail": freunde.EINLADUNG_UNGUELTIG})
    # beide Seiten sehen sich, die Einladung ist nicht mehr offen
    assert [f["anzeigename"] for f in uebersicht(als("anna"))["freunde"]] == ["Familie Bert"]
    assert [f["anzeigename"] for f in uebersicht(als("bert"))["freunde"]] == ["Familie Anna"]
    assert uebersicht(als("anna"))["einladungen"] == []
    assert uebersicht(als("bert"))["grenzen"] == {"einladungen": 10, "freunde": 50}


def test_einladung_gilt_7_tage(als):
    neu = einladen(als("anna"))
    als.zeit.vor(days=7, seconds=-1)
    assert als("bert").post(PRUEFEN, json={"code": neu["code"]}).status_code == 200
    als.zeit.vor(seconds=1)
    for pfad in (PRUEFEN, ANNEHMEN):
        antwort = als("bert").post(pfad, json={"code": neu["code"]})
        assert (antwort.status_code, antwort.json()) == (404, {"detail": freunde.EINLADUNG_UNGUELTIG})
    assert uebersicht(als("anna"))["einladungen"] == []      # abgelaufen ist nicht mehr offen


def test_eigene_einladung_422(als):
    neu = einladen(als("anna"))
    for pfad in (PRUEFEN, ANNEHMEN):
        antwort = als("anna").post(pfad, json={"code": neu["code"]})
        assert (antwort.status_code, antwort.json()) == (422, {"detail": "Das ist Ihre eigene Einladung."})
    assert als("bert").post(ANNEHMEN, json={"code": neu["code"]}).status_code == 200   # nicht verbraucht


def test_schon_befreundet_409_ohne_den_code_zu_verbrauchen(als):
    befreunden(als, "anna", "bert")
    zweite = einladen(als("bert"))
    antwort = als("anna").post(ANNEHMEN, json={"code": zweite["code"]})
    assert (antwort.status_code, antwort.json()) == (409, {"detail": "Sie sind bereits befreundet."})
    assert als("carla").post(ANNEHMEN, json={"code": zweite["code"]}).status_code == 200


def test_hoechstens_10_offene_einladungen(als):
    ids = [einladen(als("anna"))["id"] for _ in range(10)]
    antwort = als("anna").post(EINLADUNGEN)
    assert (antwort.status_code, antwort.json()) == (409, {"detail": freunde.EINLADUNGEN_VOLL})
    assert als("anna").delete(f"{EINLADUNGEN}/{ids[0]}").status_code == 204
    einladen(als("anna"))
    als.zeit.vor(days=8)                                     # abgelaufene zählen nicht mehr
    als.app.state.bremsen.clear()                            # die Bremse läuft mit der echten Uhr
    assert len([einladen(als("anna")) for _ in range(10)]) == 10


def test_hoechstens_50_freunde_beidseitig(als, konten):
    viele = {f"f{i:02d}": (f"Freund {i:02d}", [f"NE=F{i}"]) for i in range(50)}
    konten(KUNDEN | viele)
    offen = einladen(als("anna"))                            # vor der Grenze erstellt
    for name in viele:
        direkt_befreunden("anna", name)
    antwort = als("anna").post(EINLADUNGEN)
    assert (antwort.status_code, antwort.json()) == (409, {"detail": "Sie haben bereits 50 Freunde."})
    antwort = als("bert").post(ANNEHMEN, json={"code": offen["code"]})
    assert (antwort.status_code, antwort.json()) == (409, {"detail": freunde.EINLADER_VOLL})
    # die andere Seite: carla hat 50 Freunde und will annehmen
    von_bert = einladen(als("bert"))
    for name in viele:
        direkt_befreunden("carla", name)
    antwort = als("carla").post(ANNEHMEN, json={"code": von_bert["code"]})
    assert (antwort.status_code, antwort.json()) == (409, {"detail": "Sie haben bereits 50 Freunde."})
    # Freunde, deren Konto es nicht mehr gibt, zählen nicht
    konten(KUNDEN | {k: v for k, v in viele.items() if k != "f00"})
    assert als("carla").post(ANNEHMEN, json={"code": von_bert["code"]}).status_code == 200


@pytest.mark.parametrize("code", ["", "kurz", "A" * 23, "A" * 25, "A" * 23 + "!", "A" * 23 + "=", "Ä" * 24,
                                  "A" * 24, "../../" + "A" * 18])
def test_ungueltige_und_unbekannte_codes_gleicher_404_text(als, code):
    for pfad in (PRUEFEN, ANNEHMEN):
        antwort = als("bert").post(pfad, json={"code": code})
        assert (antwort.status_code, antwort.json()) == (404, {"detail": "Diese Einladung ist ungültig oder abgelaufen."})


def test_code_fehlt_oder_kein_text_422(als):
    for koerper in ({}, {"code": 123456}, {"code": None}):
        antwort = als("bert").post(ANNEHMEN, json=koerper)
        assert antwort.status_code == 422 and isinstance(antwort.json()["detail"], list)


def test_einladung_loeschen_nur_eigene(als):
    neu = einladen(als("anna"))
    pfad = f"{EINLADUNGEN}/{neu['id']}"
    antwort = als("bert").delete(pfad)                     # fremde Einladung: wie unbekannt
    assert (antwort.status_code, antwort.json()) == (404, {"detail": "Diese Einladung gibt es nicht mehr."})
    antwort = als("anna").delete(pfad)
    assert antwort.status_code == 204 and antwort.content == b""
    assert als("anna").delete(pfad).status_code == 404
    assert als("bert").post(PRUEFEN, json={"code": neu["code"]}).status_code == 404
    for falsch in ("ABCDEF012345", "123", "0123456789abc", "%2e%2e"):
        assert als("anna").delete(f"{EINLADUNGEN}/{falsch}").status_code == 404
    angenommen = einladen(als("anna"))
    als("bert").post(ANNEHMEN, json={"code": angenommen["code"]})
    assert als("anna").delete(f"{EINLADUNGEN}/{angenommen['id']}").status_code == 404   # angenommen: nicht mehr offen


def test_freundschaft_beenden_von_beiden_seiten(als):
    befreunden(als, "anna", "bert")
    offen = einladen(als("anna"))
    kennung_bert = uebersicht(als("bert"))["ich"]["kennung"]
    kennung_anna = uebersicht(als("anna"))["ich"]["kennung"]
    assert als("carla").delete(f"{FREUNDE}/{kennung_bert}").status_code == 404   # carla ist nicht befreundet
    antwort = als("anna").delete(f"{FREUNDE}/{kennung_bert}")
    assert antwort.status_code == 204 and antwort.content == b""
    assert uebersicht(als("anna"))["freunde"] == [] and uebersicht(als("bert"))["freunde"] == []
    antwort = als("anna").delete(f"{FREUNDE}/{kennung_bert}")
    assert (antwort.status_code, antwort.json()) == (404, {"detail": "Diese Freundschaft gibt es nicht mehr."})
    assert [e["id"] for e in uebersicht(als("anna"))["einladungen"]] == [offen["id"]]   # offene bleiben
    befreunden(als, "bert", "anna")
    assert als("bert").delete(f"{FREUNDE}/{kennung_anna}").status_code == 204          # die andere Seite
    assert uebersicht(als("anna"))["freunde"] == []
    for falsch in (kennung_anna, "kurz", "x" * 13, "beispiel0001"):
        assert als("anna").delete(f"{FREUNDE}/{falsch}").status_code == 404


# ------------------------------------------------------------------ Was Freunde sehen

def test_freunde_sehen_nur_freigegebene_stufen_ohne_gemeinschaft_werte_nur_mit_freigabe(als):
    befreunden(als, "anna", "bert")
    freunde.stufen_merken("NE=1", beispiel_stufen())
    freunde.stufen_merken("NE=2", beispiel_stufen(date(2026, 12, 19)))
    anna = freund(als("bert"), "Familie Anna")
    assert [(a["bezeichnung"], a["stand"]) for a in anna["anlagen"]] == [("Anlage 1", "2026-12-20"),
                                                                          ("Anlage 2", "2026-12-19")]
    stufen = anna["anlagen"][0]["stufen"]
    assert [s["kategorie"] for s in stufen] == ["unabhaengigkeit", "direktnutzung", "winter", "lebensleistung",
                                                "solar_laden"]
    assert all(s["wert_text"] is None for s in stufen) and anna["werte_sichtbar"] is False
    assert stufen[2] == {"kategorie": "winter", "name": "Winter", "stufe": "gold", "stufe_nummer": 3,
                         "vorlaeufig": True, "wert_text": None}
    # Werte und nur noch Anlage NE=2 freigeben
    assert als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", freunde_werte=True,
                                                                 freunde_anlagen=["NE=2"])).status_code == 200
    anna = freund(als("bert"), "Familie Anna")
    assert [a["bezeichnung"] for a in anna["anlagen"]] == ["Anlage"]
    assert [s["wert_text"] for s in anna["anlagen"][0]["stufen"]] == ["62,6 %", "38,9 %", "42,9 %", "1,8 Sonnenjahre",
                                                                      "1,5 %"]
    assert stand("NE=1") is None             # nicht mehr geteilt: Stand gelöscht
    text = als("bert").get(FREUNDE).text
    assert "NE=" not in text and "gemeinschaft" not in text and "31,0" not in text
    # nichts freigeben
    als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", freunde_anlagen=[]))
    assert freund(als("bert"), "Familie Anna")["anlagen"] == []
    assert stand("NE=2") is None


def test_stufen_merken_nur_bei_geteilten_anlagen(als):
    freunde.stufen_merken("NE=1", beispiel_stufen())
    assert stand("NE=1") is None                             # anna hat keine Freunde
    befreunden(als, "anna", "bert")
    freunde.stufen_merken("NE=1", beispiel_stufen())
    gespeichert = stand("NE=1")
    assert gespeichert[0] == "2026-12-20"
    assert [s["kategorie"] for s in gespeichert[1]] == ["unabhaengigkeit", "direktnutzung", "winter",
                                                        "lebensleistung", "solar_laden"]
    assert gespeichert[1][0]["wert_text"] == "62,6 %"          # gespeichert mit Wert, gezeigt nur mit Freigabe
    freunde.stufen_merken("NE=1", None)                       # Einblicke vorläufig: alter Stand bleibt
    assert stand("NE=1") == gespeichert
    freunde.stufen_merken("NE=1", beispiel_stufen(date(2026, 12, 21)))
    assert stand("NE=1")[0] == "2026-12-21"
    freunde.stufen_merken("NE=9", beispiel_stufen())          # Anlage ohne Kunden
    assert stand("NE=9") is None
    kennung_bert = uebersicht(als("bert"))["ich"]["kennung"]
    assert als("anna").delete(f"{FREUNDE}/{kennung_bert}").status_code == 204
    assert stand("NE=1") is None                             # nicht mehr geteilt: gelöscht


def test_stufen_merken_protokolliert_fehler_nur(als, monkeypatch, caplog):
    def kaputt():
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(freunde, "_db", kaputt)
    with caplog.at_level(logging.ERROR):
        freunde.stufen_merken("NE=1", beispiel_stufen())       # wirft nicht
    assert "NE=1" in caplog.text


def test_stern_konten_haben_keine_freunde(als, konten):
    intern = als("intern")
    for methode, pfad, koerper in (("GET", FREUNDE, None), ("POST", EINLADUNGEN, None),
                                   ("POST", PRUEFEN, {"code": "A" * 24}), ("POST", ANNEHMEN, {"code": "A" * 24})):
        antwort = intern.request(methode, pfad, json=koerper)
        assert (antwort.status_code, antwort.json()) == (403, {"detail": "Für dieses Konto gibt es keine Freunde."})
    assert intern.get(EINSTELLUNGEN).json()["freunde_anlagen"] == []
    # wird ein Freund zum "*"-Konto, verschwindet er; seine Einladungen gelten nicht mehr
    befreunden(als, "anna", "bert")
    offen = einladen(als("bert"))
    konten(KUNDEN | {"bert": ("Familie Bert", ["*"])})
    assert uebersicht(als("anna"))["freunde"] == []
    assert als("carla").post(PRUEFEN, json={"code": offen["code"]}).status_code == 404


def test_freundschaft_mit_geloeschtem_konto_faellt_beim_lesen_weg(als, konten):
    befreunden(als, "anna", "bert")
    offen = einladen(als("bert"))
    konten({k: v for k, v in KUNDEN.items() if k != "bert"})
    assert uebersicht(als("anna"))["freunde"] == []
    assert als("carla").post(ANNEHMEN, json={"code": offen["code"]}).status_code == 404
    assert als("bert").get(FREUNDE).status_code == 401       # Sitzung gilt nicht mehr


def test_anzeigename_der_freunde_und_sortierung(als):
    befreunden(als, "anna", "bert")
    befreunden(als, "carla", "bert")
    als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename="Ötzi Huber"))
    als("carla").put(EINSTELLUNGEN, json=einstellungen_von("carla", anzeigename="Oma Erna"))
    assert [f["anzeigename"] for f in uebersicht(als("bert"))["freunde"]] == ["Oma Erna", "Ötzi Huber"]
    assert uebersicht(als("anna"))["ich"]["anzeigename"] == "Ötzi Huber"
    neu = einladen(als("anna"))
    assert als("bert").post(PRUEFEN, json={"code": neu["code"]}).json()["von_anzeigename"] == "Ötzi Huber"


# ------------------------------------------------------------------ Schutz

AENDERNDE = [
    ("PUT", EINSTELLUNGEN, einstellungen_von("anna")),
    ("POST", EINLADUNGEN, None),
    ("DELETE", f"{EINLADUNGEN}/0123456789ab", None),
    ("POST", PRUEFEN, {"code": "A" * 24}),
    ("POST", ANNEHMEN, {"code": "A" * 24}),
    ("DELETE", f"{FREUNDE}/abcdefghijkl", None),
    ("PUT", "/api/anlagen/NE=1/wallbox/einstellungen", {"modus": "sofort", "max_leistung_kw": 11.0}),
]


@pytest.mark.parametrize("methode,pfad,koerper", AENDERNDE, ids=[f"{m} {p}" for m, p, _ in AENDERNDE])
@pytest.mark.parametrize("herkunft", ["cross-site", "same-site"])
def test_csrf_fremde_seite_403_fuer_jede_aenderung(als, methode, pfad, koerper, herkunft):
    antwort = als("anna").request(methode, pfad, json=koerper, headers={"sec-fetch-site": herkunft})
    assert (antwort.status_code, antwort.json()) == (403, {"detail": FREMDE_SEITE})
    assert antwort.headers["cache-control"] == "no-store"
    assert uebersicht(als("anna"))["einladungen"] == []        # nichts geändert
    assert als("anna").get(EINSTELLUNGEN).json() == einstellungen_von("anna")


GESCHUETZT = [("GET", EINSTELLUNGEN, None), ("GET", FREUNDE, None), ("GET", "/api/anlagen/demo-1/wallbox", None)]


@pytest.mark.parametrize("methode,pfad,koerper", GESCHUETZT + AENDERNDE,
                         ids=[f"{m} {p}" for m, p, _ in GESCHUETZT + AENDERNDE])
def test_ohne_anmeldung_401(konten, methode, pfad, koerper):
    client = TestClient(erstelle_app(), base_url="https://testserver")
    antwort = client.request(methode, pfad, json=koerper)
    assert (antwort.status_code, antwort.json()) == (401, {"detail": "Bitte melden Sie sich an."})
    client.cookies.set(auth.COOKIE_NAME, auth.sitzung_erzeugen("anna")[:-2] + "xx")   # gefälscht
    assert client.request(methode, pfad, json=koerper).status_code == 401


def test_bremsen_429_mit_retry_after(als):
    anna = als("anna")
    for _ in range(60):
        assert anna.put(EINSTELLUNGEN, json=einstellungen_von("anna")).status_code == 200
    antwort = anna.put(EINSTELLUNGEN, json=einstellungen_von("anna"))
    assert (antwort.status_code, antwort.json()) == (429, {"detail": "Zu viele Versuche. Bitte warten Sie einige Minuten."})
    assert 0 < int(antwort.headers["retry-after"]) <= 3600
    assert als("bert").put(EINSTELLUNGEN, json=einstellungen_von("bert")).status_code == 200   # je Kunde
    # Einladungen: 20 Versuche am Tag (auch abgelehnte), dann eigener Text
    status = [als("bert").post(EINLADUNGEN).status_code for _ in range(21)]
    assert status == [201] * 10 + [409] * 10 + [429]
    antwort = als("bert").post(EINLADUNGEN)
    assert antwort.json() == {"detail": freunde.ZU_VIELE_EINLADUNGEN}
    assert 3600 < int(antwort.headers["retry-after"]) <= 86400
    # Prüfen und annehmen teilen sich 20 Versuche je Stunde
    status = [als("carla").post(PRUEFEN if i % 2 else ANNEHMEN, json={"code": "A" * 24}).status_code for i in range(21)]
    assert status == [404] * 20 + [429]
    assert "retry-after" in als("carla").post(PRUEFEN, json={"code": "A" * 24}).headers


def test_code_und_anzeigename_nie_im_protokoll_nur_hash_in_der_datenbank(als, caplog, _daten_ordner):
    with caplog.at_level(logging.DEBUG):
        als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename="Geheimname Quast"))
        neu = einladen(als("anna"))
        als("bert").post(PRUEFEN, json={"code": neu["code"]})
        als("bert").post(ANNEHMEN, json={"code": neu["code"]})
        als("carla").post(ANNEHMEN, json={"code": neu["code"]})
        als("carla").delete(f"{FREUNDE}/{uebersicht(als('anna'))['ich']['kennung']}")
        freunde.stufen_merken("NE=1", beispiel_stufen())
        als.zeit.vor(days=40)
        uebersicht(als("bert"))                                # Aufräumen am neuen Tag
    protokoll = "\n".join(f"{r.getMessage()} {r.exc_text or ''}" for r in caplog.records)
    assert neu["code"] not in protokoll
    assert "Geheimname" not in protokoll and "Familie Anna" not in protokoll
    datenbank.zuruecksetzen()                                 # alles auf die Platte
    erwartet = hashlib.sha256(neu["code"].encode()).hexdigest()
    with sqlite3.connect(_daten_ordner / "energie.db") as verbindung:
        tabellen = [t for (t,) in verbindung.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        inhalt = {t: verbindung.execute(f"SELECT * FROM {t}").fetchall() for t in tabellen}
        assert verbindung.execute("SELECT count(*) FROM einladungen").fetchone() == (0,)   # nach 40 Tagen weg
    assert neu["code"] not in json.dumps(inhalt)
    for datei in _daten_ordner.iterdir():
        assert neu["code"].encode() not in datei.read_bytes()
    assert len(erwartet) == 64


def test_nur_der_hash_des_codes_gespeichert(als):
    neu = einladen(als("anna"))
    with freunde._db().transaktion() as verbindung:
        assert verbindung.execute("SELECT id, code_hash, von FROM einladungen").fetchall() == [
            (neu["id"], hashlib.sha256(neu["code"].encode()).hexdigest(), "anna")]


def test_alte_einladungen_nach_30_tagen_geloescht(als):
    abgelaufen = einladen(als("anna"))
    angenommen = einladen(als("anna"))
    als("bert").post(ANNEHMEN, json={"code": angenommen["code"]})

    def ids():
        with freunde._db().transaktion() as verbindung:
            return {e for (e,) in verbindung.execute("SELECT id FROM einladungen")}

    als.zeit.vor(days=31)                                      # Annahme vor 31 Tagen, Ablauf vor 24
    assert ids() == {abgelaufen["id"]}
    als.zeit.vor(days=7)                                       # Ablauf vor 31 Tagen
    assert ids() == set()
    assert [f["anzeigename"] for f in uebersicht(als("bert"))["freunde"]] == ["Familie Anna"]   # Freundschaft bleibt


def test_kunde_loeschen_entfernt_alles_zu_einem_benutzer(als):
    befreunden(als, "anna", "bert")
    einladen(als("anna"))
    freunde.stufen_merken("NE=1", beispiel_stufen())
    freunde.stufen_merken("NE=3", beispiel_stufen())
    assert stand("NE=1") is not None and stand("NE=3") is not None
    anzahl = freunde.kunde_loeschen("Anna ")
    assert anzahl == {"einladungen": 2, "freundschaften": 1, "kunden": 1, "stufen_stand": 2}
    assert uebersicht(als("bert"))["freunde"] == []
    assert stand("NE=1") is None and stand("NE=3") is None   # bert teilt mit niemandem mehr


# ------------------------------------------------------------------ Demo-Freunde (9.2)

def demo_client() -> TestClient:
    client = TestClient(erstelle_app(), base_url="https://testserver")
    assert client.post("/api/login", json={"benutzer": "demo", "passwort": "demo"}).status_code == 200
    return client


def test_demo_freunde_wie_im_vertrag(feste_zeit):
    feste_zeit(JETZT)
    daten = uebersicht(demo_client())
    assert [f["anzeigename"] for f in daten["freunde"]] == ["Familie Abendrot", "Familie Morgenrot", "Hof Sonnseite",
                                                            "WG Lichtblick"]
    nach_kennung = {f["kennung"]: f for f in daten["freunde"]}
    assert sorted(nach_kennung) == ["beispiel0001", "beispiel0002", "beispiel0003", "beispiel0004"]
    assert {k: f["seit"] for k, f in nach_kennung.items()} == {
        "beispiel0001": "2026-03-16", "beispiel0002": "2026-05-05", "beispiel0003": "2026-08-23",
        "beispiel0004": "2026-11-07"}
    assert all(f["fiktiv"] for f in daten["freunde"])
    morgenrot = nach_kennung["beispiel0001"]
    assert morgenrot["werte_sichtbar"] is True
    assert [a["bezeichnung"] for a in morgenrot["anlagen"]] == ["Anlage 1", "Anlage 2"]
    assert all(a["stand"] == "2026-12-21" for a in morgenrot["anlagen"])
    assert [(s["stufe"], s["wert_text"]) for s in morgenrot["anlagen"][0]["stufen"]] == [
        ("platin", "71,4 %"), ("silber", "52,8 %"), ("gold", "38,0 %"), ("silber", "3,4 Sonnenjahre")]
    assert [(s["stufe"], s["wert_text"]) for s in morgenrot["anlagen"][1]["stufen"]] == [
        ("gold", "58,0 %"), ("silber", "50,4 %"), ("silber", "27,9 %"), ("bronze", "1,1 Sonnenjahre")]
    assert morgenrot["anlagen"][0]["stufen"][0] == {"kategorie": "unabhaengigkeit", "name": "Unabhängigkeit",
                                                    "stufe": "platin", "stufe_nummer": 4, "vorlaeufig": False,
                                                    "wert_text": "71,4 %"}
    hof = nach_kennung["beispiel0002"]
    assert [a["bezeichnung"] for a in hof["anlagen"]] == ["Anlage"]
    assert [(s["stufe"], s["wert_text"]) for s in hof["anlagen"][0]["stufen"]] == [
        ("gold", None), ("bronze", None), ("silber", None), ("gold", None)]
    wg = nach_kennung["beispiel0003"]["anlagen"][0]["stufen"]
    assert [(s["stufe"], s["vorlaeufig"]) for s in wg] == [("bronze", False), ("gold", False), ("bronze", True),
                                                           ("bronze", False)]
    abendrot = nach_kennung["beispiel0004"]["anlagen"][0]["stufen"]
    assert [(s["stufe"], s["stufe_nummer"], s["wert_text"]) for s in abendrot] == [
        ("silber", 2, "45,2 %"), ("bronze", 1, "41,0 %"), (None, 0, "12,3 %"), ("bronze", 1, "1,2 Sonnenjahre")]


def test_demo_freunde_idempotent_entfernt_bis_zum_neustart(feste_zeit):
    feste_zeit(JETZT)
    client = demo_client()
    vorher = uebersicht(client)["freunde"]
    freunde.demo_freunde_anlegen()
    freunde.demo_freunde_anlegen()
    assert uebersicht(client)["freunde"] == vorher
    assert client.delete(f"{FREUNDE}/beispiel0002").status_code == 204
    freunde.demo_freunde_anlegen()                             # gleicher Prozess: bleibt entfernt
    assert len(uebersicht(client)["freunde"]) == 3
    datenbank.zuruecksetzen()                                  # Neustart
    assert uebersicht(client)["freunde"] == vorher
    with freunde._db().transaktion() as verbindung:
        assert verbindung.execute("SELECT count(*) FROM kunden WHERE fiktiv = 1").fetchone() == (4,)
        assert verbindung.execute("SELECT count(*) FROM freundschaften").fetchone() == (4,)


def test_demo_freunde_nicht_im_huawei_betrieb(feste_zeit, monkeypatch, konten):
    feste_zeit(JETZT)
    freunde.demo_freunde_anlegen()                             # Demo-Betrieb: angelegt
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    konten(KUNDEN | {"demo": ("Familie Muster", ["NE=1"])})
    client = TestClient(erstelle_app(), base_url="https://testserver")
    client.cookies.set(auth.COOKIE_NAME, auth.sitzung_erzeugen("demo"))
    assert uebersicht(client)["freunde"] == []
    datenbank.zuruecksetzen()
    freunde.demo_freunde_anlegen()
    with freunde._db().transaktion() as verbindung:            # Stände der Demo-Freunde räumt der Tag auf
        assert verbindung.execute("SELECT count(*) FROM stufen_stand").fetchone() == (0,)


def test_demo_freunde_beim_start_angelegt(feste_zeit, starten):
    feste_zeit(JETZT)
    starten()
    with freunde._db().transaktion() as verbindung:
        assert verbindung.execute("SELECT count(*) FROM freundschaften").fetchone() == (4,)


def test_kommandozeile_loeschen_im_temp_ordner(tmp_path):
    ordner = tmp_path / "kommandozeile"
    ergebnis = subprocess.run([sys.executable, "-m", "energie.freunde", "--loeschen", "Anna"], cwd=APP_ORDNER,
                              env=os.environ | {"DATEN_ORDNER": str(ordner)}, capture_output=True, text=True,
                              timeout=60, check=False)
    assert ergebnis.returncode == 0, ergebnis.stderr
    assert "einladungen 0, freundschaften 0, kunden 0, stufen_stand 0" in ergebnis.stdout
    assert (ordner / "energie.db").stat().st_mode & 0o777 == 0o600
