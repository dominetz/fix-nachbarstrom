"""energie/huawei/kontingent.py: Zähler je Eigentümer, Art und UTC-Tag in SQLite (VERTRAG-GEMEINSCHAFT 5.6),
Reserve und Vorrang, Atomarität unter Threads, Kapazität aus drossel.Abrufgrenzen, Kommandozeile.

Die Erwartungswerte der Kapazität sind von Hand aus [H26 4.1] und [H26 4.2] gerechnet (Roundup je
angefangene 100), nicht aus dem Code abgeleitet.
"""
import math
import os
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from energie import config, datenbank
from energie.huawei import kontingent as kontingent_modul
from energie.huawei.kontingent import (Kontingent, KontingentStand, TagesgrenzeErreicht, kapazitaet_api_konto,
                                       kapazitaet_oauth, kontingent)

APP_ORDNER = Path(__file__).resolve().parent.parent
WIEN = ZoneInfo("Europe/Vienna")


@pytest.fixture
def zeit(feste_zeit):
    """Wiener Zeit 21.12.2026, 19:30 (UTC-Tag 21.12.)."""
    return feste_zeit(datetime(2026, 12, 21, 19, 30, tzinfo=WIEN))


def zeilen(liste):
    return {z.schnittstelle: z for z in liste}


# ------------------------------------------------------------------ Zähler

def test_stand_ohne_aufrufe_und_neu_ab(zeit):
    stand = kontingent().stand("demo", "steuerung")
    assert stand == KontingentStand(art="steuerung", grenze=100, reserve=10, verbraucht=0, rest=90,
                                    neu_ab=datetime(2026, 12, 22, 1, 0, tzinfo=WIEN))
    assert stand.model_dump(mode="json")["neu_ab"] == "2026-12-22T01:00:00+01:00"   # Beispiel Vertrag 6.5
    basis = kontingent().stand("demo", "basis")
    assert (basis.grenze, basis.reserve, basis.rest) == (1000, 100, 900)


def test_neu_ab_im_sommer(feste_zeit):
    feste_zeit(datetime(2026, 7, 1, 12, 0, tzinfo=WIEN))
    assert kontingent().stand("demo", "basis").neu_ab == datetime(2026, 7, 2, 2, 0, tzinfo=WIEN)


def test_getrennt_je_eigentuemer_art_und_utc_tag(zeit):
    k = kontingent()
    k.verbrauchen("anna", "steuerung")
    k.verbrauchen("anna", "steuerung", 2)
    k.verbrauchen("anna", "basis", 5)
    k.verbrauchen("bert", "steuerung")
    assert k.stand("anna", "steuerung").verbraucht == 3
    assert k.stand("anna", "basis").verbraucht == 5
    assert k.stand("bert", "steuerung").verbraucht == 1
    assert k.stand("bert", "basis").verbraucht == 0

    zeit.jetzt = datetime(2026, 12, 22, 0, 59, tzinfo=WIEN)    # 23:59 UTC: noch derselbe Zähltag
    assert k.stand("anna", "steuerung").verbraucht == 3
    zeit.jetzt = datetime(2026, 12, 22, 1, 0, tzinfo=WIEN)     # 00:00 UTC: neuer Tag
    neu = k.stand("anna", "steuerung")
    assert (neu.verbraucht, neu.rest) == (0, 90)
    assert neu.neu_ab == datetime(2026, 12, 23, 1, 0, tzinfo=WIEN)
    assert k.verbrauchen("anna", "steuerung").verbraucht == 1


def test_dauerhaft_ueber_neue_instanzen(zeit, _daten_ordner):
    Kontingent().verbrauchen("anna", "steuerung", 4)
    datenbank.zuruecksetzen()            # wie ein Neustart: Verbindung zu, neue Instanz
    assert Kontingent().stand("anna", "steuerung").verbraucht == 4
    datei = _daten_ordner / datenbank.DATEI
    with sqlite3.connect(datei) as roh:  # wirklich in der SQLite-Datei, mit UTC-Datum
        assert roh.execute("SELECT eigentuemer, art, tag, verbraucht FROM kontingent").fetchall() == [
            ("anna", "steuerung", "2026-12-21", 4)]


def test_eigene_datenbank_und_uhr(tmp_path):
    db = datenbank.Datenbank(tmp_path / "eigene")
    try:
        zeit = datetime(2026, 3, 1, 12, 0, tzinfo=WIEN)
        k = Kontingent(db, jetzt=lambda: zeit)
        assert k.verbrauchen("x", "basis").verbraucht == 1
        assert Kontingent(db, jetzt=lambda: zeit).stand("x", "basis").verbraucht == 1
        assert kontingent().stand("x", "basis").verbraucht == 0   # die App-Datenbank ist eine andere
    finally:
        db.schliessen()


def test_reserve_und_vorrang(zeit):
    k = kontingent()
    for _ in range(9):
        k.verbrauchen("anna", "steuerung", 10)
    assert k.stand("anna", "steuerung").rest == 0
    with pytest.raises(TagesgrenzeErreicht) as fehler:
        k.verbrauchen("anna", "steuerung")
    assert fehler.value.stand.verbraucht == 90           # nichts gezählt
    assert fehler.value.stand.rest == 0
    assert fehler.value.stand.neu_ab == datetime(2026, 12, 22, 1, 0, tzinfo=WIEN)
    # Sicherheitsbefehle dürfen in die Reserve, bis zur Grenze
    stand = k.verbrauchen("anna", "steuerung", 10, vorrang=True)
    assert (stand.verbraucht, stand.rest) == (100, 0)
    with pytest.raises(TagesgrenzeErreicht):
        k.verbrauchen("anna", "steuerung", vorrang=True)
    assert k.stand("anna", "steuerung").verbraucht == 100


def test_mehrere_auf_einmal_nur_ganz_oder_gar_nicht(zeit):
    k = kontingent()
    k.verbrauchen("anna", "steuerung", 88)
    with pytest.raises(TagesgrenzeErreicht):
        k.verbrauchen("anna", "steuerung", 3)
    assert k.stand("anna", "steuerung").verbraucht == 88
    assert k.verbrauchen("anna", "steuerung", 2).rest == 0


def test_grenzen_aus_config_zur_laufzeit(zeit, monkeypatch):
    monkeypatch.setattr(config, "KONTINGENT_BASIS_TAG", 5)
    monkeypatch.setattr(config, "KONTINGENT_BASIS_RESERVE", 2)
    k = kontingent()
    assert k.verbrauchen("anna", "basis", 3).rest == 0
    with pytest.raises(TagesgrenzeErreicht):
        k.verbrauchen("anna", "basis")
    assert k.verbrauchen("anna", "basis", 2, vorrang=True).verbraucht == 5
    monkeypatch.setattr(config, "KONTINGENT_BASIS_RESERVE", 50)   # Reserve über der Grenze: höchstens die Grenze
    assert k.stand("anna", "basis").reserve == 5


def test_erstatten(zeit):
    k = kontingent()
    k.verbrauchen("anna", "steuerung", 3)
    assert k.erstatten("anna", "steuerung").verbraucht == 2
    assert k.erstatten("anna", "steuerung", 5).verbraucht == 0       # nie unter 0
    assert k.erstatten("bert", "steuerung").verbraucht == 0          # ohne Zeile: nichts
    k.verbrauchen("anna", "steuerung", 90)
    k.erstatten("anna", "steuerung")
    assert k.verbrauchen("anna", "steuerung").rest == 0               # die erstattete Stelle ist wieder frei


def test_null_und_ungueltige_eingaben(zeit):
    k = kontingent()
    assert k.verbrauchen("anna", "basis", 0).verbraucht == 0
    with pytest.raises(ValueError):
        k.verbrauchen("anna", "basis", -1)
    with pytest.raises(ValueError):
        k.verbrauchen("anna", "wallbox")
    with pytest.raises(ValueError):
        k.stand("", "basis")
    with pytest.raises(ValueError):
        k.erstatten("anna", "basis", True)


def test_atomar_unter_threads(zeit, monkeypatch):
    """16 Threads mit je 25 Versuchen gegen 90 freie Steuerbefehle: genau 90 gehen durch."""
    k = kontingent()
    k.stand("anna", "steuerung")    # Schema anlegen, bevor die Threads starten
    start = threading.Barrier(16)

    def versuche() -> int:
        start.wait()
        erlaubt = 0
        for _ in range(25):
            try:
                k.verbrauchen("anna", "steuerung")
                erlaubt += 1
            except TagesgrenzeErreicht:
                pass
        return erlaubt

    with ThreadPoolExecutor(16) as pool:
        ergebnisse = list(pool.map(lambda _: versuche(), range(16)))
    assert sum(ergebnisse) == 90
    assert k.stand("anna", "steuerung").verbraucht == 90


def test_aufraeumen_nach_30_tagen(zeit, _daten_ordner):
    k = kontingent()
    k.stand("anna", "basis")
    with datenbank.datenbank().transaktion() as verbindung:
        verbindung.executemany("INSERT INTO kontingent (eigentuemer, art, tag, verbraucht) VALUES (?, ?, ?, ?)",
                               [("alt", "basis", "2026-11-20", 7), ("grenze", "basis", "2026-11-21", 3)])
    k.verbrauchen("anna", "basis")       # erster Schreibzugriff des Tages räumt auf
    with datenbank.datenbank().transaktion() as verbindung:
        tage = {e: t for e, t in verbindung.execute("SELECT eigentuemer, tag FROM kontingent")}
    assert tage == {"grenze": "2026-11-21", "anna": "2026-12-21"}


def test_kein_geheimnis_im_repr():
    assert "Kontingent(" in repr(Kontingent())


# ------------------------------------------------------------------ Kapazität API-Konto [H26 4.2]

def test_kapazitaet_100_anlagen():
    z = zeilen(kapazitaet_api_konto(100, monate_je_tag=10))
    # stations: Roundup(100/100) × 10 + 24 = 34 am Tag; Bedarf: 1 Seite einmal am Tag
    assert (z["stations"].fenster, z["stations"].grenze, z["stations"].bedarf, z["stations"].passt) == ("Tag", 34, 1, True)
    assert z["stations"].auslastung == 2.9
    # getDevList: 1 + 24 = 25 am Tag
    assert (z["getDevList"].grenze, z["getDevList"].bedarf) == (25, 1)
    # getDevRealKpi je Typ: Roundup(100/100) = 1 in 5 min, die App fragt jeden Typ alle 5 min einmal
    assert (z["getDevRealKpi"].fenster, z["getDevRealKpi"].grenze, z["getDevRealKpi"].bedarf) == ("5 min", 1, 1)
    assert (z["getDevRealKpi"].auslastung, z["getDevRealKpi"].passt) == (100.0, True)
    assert z["getDevRealKpi"].kuerzestes_intervall_s == 300
    # Verlauf: 300 Geräte → einer je 600/300 s = 300 in 10 min; Obergrenze des Bedarfs: jedes Gerät alle 10 min
    assert (z["device/history"].fenster, z["device/history"].grenze, z["device/history"].bedarf) == ("10 min", 300, 300)
    assert z["device/history"].passt is True
    # getKpiStationDay: 1 + 24 = 25 am Tag; Bedarf 12 (laufender Monat alle 2 h) + 10 Vormonate = 22
    tage = z["getKpiStationDay"]
    assert (tage.grenze, tage.bedarf, tage.auslastung, tage.passt, tage.hoechstens_anlagen) == (25, 22, 88.0, True, 100)
    # getAlarmList: MAX(1, 1 + 1 + 1) = 3 in 30 min; Bedarf alle 10 min = 3
    assert (z["getAlarmList"].fenster, z["getAlarmList"].grenze, z["getAlarmList"].bedarf) == ("30 min", 3, 3)
    assert all(zeile.hoechstens_anlagen is None for name, zeile in z.items() if name != "getKpiStationDay")


def test_kapazitaet_250_anlagen():
    z = zeilen(kapazitaet_api_konto(250, monate_je_tag=1))
    assert (z["stations"].grenze, z["stations"].bedarf) == (54, 3)          # 3 × 10 + 24; 3 Seiten
    assert (z["getDevList"].grenze, z["getDevList"].bedarf) == (27, 3)      # 3 + 24
    assert (z["getDevRealKpi"].grenze, z["getDevRealKpi"].bedarf) == (3, 3)
    assert (z["device/history"].grenze, z["device/history"].bedarf) == (750, 750)
    assert (z["getAlarmList"].grenze, z["getAlarmList"].bedarf) == (9, 9)
    tage = z["getKpiStationDay"]
    # 3 Aufrufe je Monat × (12 + 1) = 39 gegen 3 + 24 = 27: passt nicht
    assert (tage.grenze, tage.bedarf, tage.auslastung, tage.passt) == (27, 39, 144.4, False)
    # kürzester Abstand für den laufenden Monat: 3 / ((27 − 3) / Tag) = 3 Stunden
    assert tage.kuerzestes_intervall_s == pytest.approx(3 * 3600)
    assert tage.hoechstens_anlagen == 200          # 2 × 13 = 26 ≤ 26, 3 × 13 = 39 > 27
    assert all(zeile.passt for name, zeile in z.items() if name != "getKpiStationDay")


def test_kapazitaet_1000_anlagen():
    z = zeilen(kapazitaet_api_konto(1000, monate_je_tag=1))
    assert (z["stations"].grenze, z["getDevList"].grenze, z["getAlarmList"].grenze) == (124, 34, 30)
    tage = z["getKpiStationDay"]
    assert (tage.grenze, tage.bedarf, tage.passt) == (34, 130, False)      # 10 × 13 gegen 10 + 24
    assert tage.kuerzestes_intervall_s == pytest.approx(10 * 3600)         # 10 / ((34 − 10) / Tag)
    # mit 10 Vormonaten am Tag reicht nicht einmal ein Abruf des laufenden Monats: 10 × 10 > 34 − 10
    assert zeilen(kapazitaet_api_konto(1000, monate_je_tag=10))["getKpiStationDay"].kuerzestes_intervall_s == math.inf


def test_kapazitaet_vormonate_aus_config(monkeypatch):
    monkeypatch.setattr(config, "VERLAUF_MONATE_JE_TAG", 10)
    assert zeilen(kapazitaet_api_konto(100))["getKpiStationDay"].bedarf == 22
    monkeypatch.setattr(config, "VERLAUF_MONATE_JE_TAG", None)     # Demo: Dauerbetrieb, 1 Vormonat
    assert zeilen(kapazitaet_api_konto(100))["getKpiStationDay"].bedarf == 13


def test_kapazitaet_live_kuerzer_als_5_minuten():
    z = zeilen(kapazitaet_api_konto(100, live_minuten=2))
    # alle 2 min: in 5 min 2,5 Aufrufe je Typ gegen 1 erlaubten
    assert (z["getDevRealKpi"].bedarf, z["getDevRealKpi"].auslastung, z["getDevRealKpi"].passt) == (2.5, 250.0, False)
    assert z["getDevRealKpi"].hoechstens_anlagen == 0


def test_kapazitaet_alte_regel():
    z = zeilen(kapazitaet_api_konto(100, alte_regel=True, monate_je_tag=1))
    # Verlauf höchstens 1 je Minute [H26 6.2]: 10 in 10 min gegen 300 Geräte
    verlauf = z["device/history"]
    assert (verlauf.grenze, verlauf.bedarf, verlauf.passt) == (10, 300, False)
    assert verlauf.hoechstens_anlagen == 3         # 3 Anlagen × 3 Geräte = 9 ≤ 10
    # getDevRealKpi aller Typen zusammen 10 je Minute: 3 Typen × u alle 5 min, also u ≤ 16
    assert z["getDevRealKpi"].passt is True
    assert z["getDevRealKpi"].hoechstens_anlagen == 1600


def test_kapazitaet_eigene_geraete_ohne_speicher():
    z = zeilen(kapazitaet_api_konto(120, {38: 120, 47: 120}, monate_je_tag=1))
    # getAlarmList: MAX(2, 2 + 2) = 4 in 30 min, Bedarf 2 alle 10 min = 6: passt nicht (Datenquelle nimmt dann
    # den letzten Stand, also effektiv alle 15 min)
    alarme = z["getAlarmList"]
    assert (alarme.grenze, alarme.bedarf, alarme.passt) == (4, 6, False)
    assert alarme.kuerzestes_intervall_s == pytest.approx(15 * 60)
    assert z["device/history"].grenze == 240


def test_kapazitaet_ungueltig():
    with pytest.raises(ValueError):
        kapazitaet_api_konto(0)
    with pytest.raises(ValueError):
        kapazitaet_api_konto(10, {38: -1})
    with pytest.raises(ValueError):
        kapazitaet_api_konto(10, live_minuten=0)


# ------------------------------------------------------------------ Kapazität OAuth [H26 4.1]

def test_kapazitaet_oauth_standard():
    z = zeilen(kapazitaet_oauth(monate_je_tag=1))
    assert z["getDevRealKpi"].bedarf == 864                    # 288 Abrufe × 3 Gerätetypen (Vertrag 5.6)
    assert z["getDevRealKpi"].passt is None                    # Huawei zählt die Basis-Schnittstellen zusammen
    assert (z["stations"].bedarf, z["getDevList"].bedarf) == (1, 1)
    assert z["device/history"].bedarf == 6                     # 2 Tagesverläufe × 3 Geräte
    assert z["getKpiStationDay"].bedarf == 13                  # 12 + 1 Vormonat
    assert z["getAlarmList"].bedarf == 144                     # alle 10 min
    summe = z["Summe Basis"]
    assert (summe.grenze, summe.bedarf, summe.auslastung, summe.passt) == (1000, 1029, 102.9, False)
    assert z["getDevRealKpi"].kuerzestes_intervall_s == 6 * 60   # 3 × 240 + 165 = 885 ≤ 1000


def test_kapazitaet_oauth_live_alle_10_minuten(monkeypatch):
    z = zeilen(kapazitaet_oauth(live_minuten=10, geraetetypen=1, verlauf_je_tag=0, monate_je_tag=1))
    assert z["getDevRealKpi"].bedarf == 288                    # 144 × 2
    assert z["Summe Basis"].bedarf == 288 + 1 + 1 + 0 + 13 + 144
    assert z["Summe Basis"].passt is True
    monkeypatch.setattr(config, "KONTINGENT_BASIS_TAG", 400)
    assert zeilen(kapazitaet_oauth(live_minuten=10, geraetetypen=1, verlauf_je_tag=0,
                                   monate_je_tag=1))["Summe Basis"].passt is False


# ------------------------------------------------------------------ Kommandozeile

def test_kommandozeile_ohne_datenbank(capsys, _daten_ordner):
    assert kontingent_modul.main([]) == 0
    ausgabe = capsys.readouterr().out
    assert "noch keine Datenbank" in ausgabe
    assert not _daten_ordner.exists()                          # eine Übersicht legt nichts an
    for anlagen in ("100", "250", "1\u00a0000"):
        assert f"API-Konto mit {anlagen} Anlagen" in ausgabe
    assert "getKpiStationDay" in ausgabe and "Summe Basis" in ausgabe and "864" in ausgabe


def test_kommandozeile_mit_zaehlern_und_optionen(capsys, zeit):
    kontingent().verbrauchen("demo", "steuerung", 3)
    assert kontingent_modul.main(["--anlagen", "120", "--geraete", "38=120", "47=120", "--live-minuten", "10",
                                  "--alte-regel"]) == 0
    ausgabe = capsys.readouterr().out
    assert "UTC-Tag 2026-12-21" in ausgabe and "22.12.2026 1:00 Uhr" in ausgabe
    zeile = next(z for z in ausgabe.splitlines() if z.startswith("demo"))
    assert zeile.split() == ["demo", "steuerung", "3", "100", "10", "87"]
    assert "API-Konto mit 120 Anlagen (Geräte 38=120, 47=120; Live alle 10 min; alte und neue Regel" in ausgabe
    assert "API-Konto mit 250 Anlagen" not in ausgabe


def test_kommandozeile_fehler(capsys):
    with pytest.raises(SystemExit) as ende:
        kontingent_modul.main(["--geraete", "38=1"])
    assert ende.value.code == 2
    assert "--geraete braucht --anlagen" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        kontingent_modul.main(["--anlagen", "10", "--geraete", "38:1"])


def test_kommandozeile_als_modul(tmp_path):
    """Rauchtest wie im Betrieb: eigener Prozess, Daten-Ordner im tmp, keine fremden Adressen."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("HUAWEI_", "TOKEN_", "KONTINGENT_"))}
    umgebung |= {"DATEN_ORDNER": str(tmp_path / "daten"), "PYTHONPATH": str(APP_ORDNER)}
    lauf = subprocess.run([sys.executable, "-m", "energie.huawei.kontingent", "--anlagen", "250"], cwd=APP_ORDNER,
                          env=umgebung, capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0, lauf.stderr
    assert "API-Konto mit 250 Anlagen" in lauf.stdout and "OAuth je Eigentümer" in lauf.stdout
    assert not (tmp_path / "daten").exists()

