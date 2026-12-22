"""SQLite-Speicher (energie/datenbank.py) und Bremse (energie/bremse.py), VERTRAG-GEMEINSCHAFT 3.

Jeder Test hat seinen eigenen DATEN_ORDNER im tmp_path (Fixture `_daten_ordner` in conftest.py);
nichts landet im Repo.
"""
import logging
import os
import sqlite3
import stat
import threading

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from energie import config, datenbank
from energie.bremse import Bremse, bremsen
from energie.main import erstelle_app

SCHEMA = "CREATE TABLE IF NOT EXISTS probe (schluessel TEXT PRIMARY KEY, wert TEXT);"


def rechte(pfad) -> int:
    return stat.S_IMODE(os.stat(pfad).st_mode)


def test_ordner_0700_datei_0600_auch_wal(_daten_ordner):
    assert not _daten_ordner.exists()
    db = datenbank.datenbank()
    db.schema(SCHEMA)
    with db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO probe VALUES ('a', '1')")
    assert db.pfad == _daten_ordner / "energie.db"
    assert rechte(_daten_ordner) == 0o700
    dateien = sorted(p.name for p in _daten_ordner.iterdir())
    assert "energie.db" in dateien
    for name in dateien:                      # energie.db, -wal, -shm: alle nur für den App-Nutzer
        assert rechte(_daten_ordner / name) == 0o600, name
    with db.transaktion() as verbindung:
        assert verbindung.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert verbindung.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_vorhandener_ordner_bleibt_unveraendert_mit_warnung(_daten_ordner, caplog):
    _daten_ordner.mkdir(mode=0o755)
    os.chmod(_daten_ordner, 0o755)
    with caplog.at_level(logging.WARNING, logger="energie.datenbank"):
        db = datenbank.datenbank()
    assert rechte(_daten_ordner) == 0o755           # fremde Ordner (z. B. /tmp) nie umstellen
    assert rechte(db.pfad) == 0o600
    assert any("chmod 700" in r.getMessage() for r in caplog.records)


def test_vorhandene_datei_wird_auf_0600_gesetzt(_daten_ordner):
    _daten_ordner.mkdir(mode=0o700)
    (_daten_ordner / "energie.db").touch(mode=0o644)
    os.chmod(_daten_ordner / "energie.db", 0o644)
    datenbank.datenbank()
    assert rechte(_daten_ordner / "energie.db") == 0o600


def test_schema_idempotent_auch_nach_neustart(_daten_ordner):
    db = datenbank.datenbank()
    db.schema(SCHEMA)
    db.schema(SCHEMA)                         # gleiche Instanz: nur einmal ausgeführt
    with db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO probe VALUES ('bleibt', 'x')")
    datenbank.zuruecksetzen()                 # wie ein Neustart
    neu = datenbank.datenbank()
    assert neu is not db and not db.offen
    neu.schema(SCHEMA)                        # CREATE TABLE IF NOT EXISTS: Daten bleiben
    with neu.transaktion() as verbindung:
        assert verbindung.execute("SELECT wert FROM probe WHERE schluessel = 'bleibt'").fetchone() == ("x",)


def test_mehrere_anweisungen_mit_semikolon_im_text(_daten_ordner):
    db = datenbank.datenbank()
    db.schema("CREATE TABLE IF NOT EXISTS a (x TEXT DEFAULT 'a;b'); CREATE TABLE IF NOT EXISTS b (y INTEGER);\n")
    with db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO a DEFAULT VALUES")
        assert verbindung.execute("SELECT x FROM a").fetchone() == ("a;b",)
        assert verbindung.execute("SELECT count(*) FROM b").fetchone() == (0,)


def test_lazy_ohne_lebenszyklus_und_neuer_ordner_neue_instanz(_daten_ordner, monkeypatch, tmp_path):
    erstelle_app()                            # eine App anzulegen öffnet noch nichts
    assert not _daten_ordner.exists()
    client = TestClient(erstelle_app(), base_url="https://testserver")   # ohne with: kein Lebenszyklus
    assert client.post("/api/login", json={"benutzer": "demo", "passwort": "demo"}).status_code == 200
    assert client.get("/api/einstellungen").status_code == 200
    assert (_daten_ordner / "energie.db").is_file()
    erste = datenbank.datenbank()
    assert datenbank.datenbank() is erste
    monkeypatch.setattr(config, "DATEN_ORDNER", tmp_path / "anders")
    zweite = datenbank.datenbank()
    assert zweite is not erste and not erste.offen
    assert zweite.pfad == tmp_path / "anders" / "energie.db"


def test_lebenszyklus_oeffnet_die_datenbank_beim_start(_daten_ordner, starten):
    starten()
    assert (_daten_ordner / "energie.db").is_file()


def test_datenordner_ist_eine_datei_fehler_beim_start(_daten_ordner):
    _daten_ordner.write_text("kein Ordner")
    with pytest.raises(RuntimeError, match="kein Ordner"):
        datenbank.datenbank()


def test_transaktion_rollt_zurueck_und_verschachtelt_mit_savepoint(_daten_ordner):
    db = datenbank.datenbank()
    db.schema(SCHEMA)
    with pytest.raises(ValueError), db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO probe VALUES ('weg', '1')")
        raise ValueError("abbrechen")
    with db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO probe VALUES ('aussen', '1')")
        with pytest.raises(KeyError), db.transaktion() as innen:
            innen.execute("INSERT INTO probe VALUES ('innen', '1')")
            raise KeyError("nur innen zurück")
        with db.transaktion() as innen:
            innen.execute("INSERT INTO probe VALUES ('innen2', '1')")
    with db.transaktion() as verbindung:
        assert [z[0] for z in verbindung.execute("SELECT schluessel FROM probe ORDER BY 1")] == ["aussen", "innen2"]


def test_threads_zaehlen_atomar(_daten_ordner):
    db = datenbank.datenbank()
    db.schema("CREATE TABLE IF NOT EXISTS zaehler (n INTEGER NOT NULL); ")
    with db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO zaehler VALUES (0)")

    def hochzaehlen():
        for _ in range(50):
            with db.transaktion() as verbindung:
                (n,) = verbindung.execute("SELECT n FROM zaehler").fetchone()
                verbindung.execute("UPDATE zaehler SET n = ?", (n + 1,))

    faeden = [threading.Thread(target=hochzaehlen) for _ in range(8)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join()
    with db.transaktion() as verbindung:
        assert verbindung.execute("SELECT n FROM zaehler").fetchone() == (400,)


def test_geschlossen_fehler_und_neu_geoeffnet(_daten_ordner):
    db = datenbank.datenbank()
    db.schliessen()
    with pytest.raises(RuntimeError), db.transaktion():
        pass
    assert datenbank.datenbank() is not db    # geschlossene Instanz wird ersetzt


def test_zweiter_prozess_liest_waehrend_der_app(_daten_ordner):
    db = datenbank.datenbank()
    db.schema(SCHEMA)
    with db.transaktion() as verbindung:
        verbindung.execute("INSERT INTO probe VALUES ('x', 'y')")
    with sqlite3.connect(db.pfad) as fremd:   # z. B. python -m energie.huawei.kontingent daneben
        assert fremd.execute("SELECT wert FROM probe").fetchone() == ("y",)


# ------------------------------------------------------------------ Bremse

def test_bremse_fenster_und_wartezeit(uhr):
    bremse = Bremse(60, 3, uhr=uhr)
    assert [bremse.pruefen("anna") for _ in range(3)] == [None, None, None]
    assert bremse.pruefen("anna") == pytest.approx(60)
    assert bremse.pruefen("bert") is None     # je Schlüssel getrennt
    uhr.vor(30)
    assert bremse.pruefen("anna") == pytest.approx(30)   # abgelehnte Versuche verlängern nichts
    uhr.vor(30.5)
    assert bremse.pruefen("anna") is None
    assert bremse.pruefen("anna") is None
    assert bremse.pruefen("anna") is None
    assert bremse.pruefen("anna") is not None


def test_bremse_hoechstens_10000_schluessel_aelteste_fallen_weg(uhr):
    bremse = Bremse(3600, 1, uhr=uhr, max_schluessel=3)
    for name in ("a", "b", "c", "d"):
        assert bremse.pruefen(name) is None
        uhr.vor(1)
    assert len(bremse) == 3
    assert bremse.pruefen("a") is None        # "a" ist herausgefallen
    assert bremse.pruefen("d") is not None
    assert Bremse(1, 1).__class__ is Bremse and len(Bremse(1, 1)) == 0
    with pytest.raises(ValueError):
        Bremse(0, 1)


def test_bremse_raeumt_abgelaufene_schluessel_weg(uhr):
    bremse = Bremse(10, 2, uhr=uhr)
    bremse.pruefen("a")
    bremse.pruefen("b")
    uhr.vor(11)
    bremse.pruefen("c")
    assert len(bremse) == 1


def test_bremsen_wirft_429_mit_retry_after(uhr):
    bremse = Bremse(90, 1, uhr=uhr)
    bremsen(bremse, "anna")
    uhr.vor(0.5)
    with pytest.raises(HTTPException) as fehler:
        bremsen(bremse, "anna", "Zu viele.")
    assert fehler.value.status_code == 429
    assert fehler.value.detail == "Zu viele."
    assert fehler.value.headers == {"Retry-After": "90"}
