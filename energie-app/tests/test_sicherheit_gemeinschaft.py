"""Sicherheits- und Datenschutzprüfung der Gemeinschafts-Runde: je Befund ein Regressionstest.

1. Anzeigename gibt sich als „FIX PV“ aus (auch mit ähnlichen Zeichen) → 422 (einstellungen.py).
2. Unsichtbare Anzeigenamen (Füllzeichen, leeres Braille-Muster, nur Akzente) und gestapelte Akzente
   (einstellungen.py).
3. Gelöschtes blieb in freien Seiten und im WAL der SQLite-Datei (datenbank.py secure_delete und
   wal_leeren; freunde.kunde_loeschen, tägliches Aufräumen, oauth.trennen).
4. GEA über HTTP ohne Gesamtfrist: eine tröpfelnde Antwort hielt die Einblicke beliebig lange auf (gea.py).
5. Startfehler einer Adresse zeigte Zugangsdaten aus der Adresse im Protokoll (config._https_adresse).
6. GEA_QUELLE=demo lieferte im Huawei-Betrieb erfundene GEA-Werte (gea.quelle_aus_config).
7. DATENSCHUTZ.md nannte nicht alle neuen Merker auf dem Gerät (statischer Abgleich mit static/).

Anmeldung wie in test_freunde.py mit signiertem Cookie statt /api/login; die Datenbank liegt je Test im tmp_path.
"""
import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

import httpx
import pytest
import vertrag
from fastapi.testclient import TestClient

from energie import auth, config, datenbank, einstellungen, freunde, gea
from energie.gea import GeaDemo, GeaFehler, GeaHttp
from energie.huawei import oauth
from energie.main import erstelle_app

APP_ORDNER = Path(__file__).resolve().parents[1]
JETZT = datetime(2026, 12, 21, 13, 2, 11, tzinfo=vertrag.WIEN)
EINSTELLUNGEN = "/api/einstellungen"
FREUNDE = "/api/freunde"
EINLADUNGEN = "/api/freunde/einladungen"
PRUEFEN = "/api/freunde/einladung/pruefen"
ANNEHMEN = "/api/freunde/einladung/annehmen"

KUNDEN = {
    "anna": ("Familie Anna", ["NE=1"]),
    "bert": ("Familie Bert", ["NE=3"]),
    "intern": ("FIX PV intern", ["*"]),
}


@pytest.fixture
def als(monkeypatch, feste_zeit):
    """als("anna") → TestClient mit gültiger Sitzung (eine App je Test)."""
    monkeypatch.setattr(config, "KUNDEN_JSON", json.dumps(
        {b: {"name": n, "passwort_hash": "nur-fuer-tests", "anlagen": a} for b, (n, a) in KUNDEN.items()}))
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
    return client


def einstellungen_von(benutzer: str, **aenderung) -> dict:
    name, anlagen = KUNDEN[benutzer]
    return {"anzeigename": name, "vergleich": True, "angebote": True, "freunde_werte": False,
            "freunde_anlagen": [a for a in anlagen if a != "*"]} | aenderung


def einladen(client: TestClient) -> dict:
    antwort = client.post(EINLADUNGEN)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def befreunden(als, wer: str, mit: str) -> None:
    antwort = als(mit).post(ANNEHMEN, json={"code": einladen(als(wer))["code"]})
    assert antwort.status_code == 200, antwort.text


def dateien_mit(ordner: Path, spur: bytes) -> list[str]:
    """Dateien im Datenordner (auch -wal und -shm), in denen `spur` noch steht."""
    return sorted(d.name for d in ordner.iterdir() if d.is_file() and spur in d.read_bytes())


# ------------------------------------------------------------------ 1. Anzeigename wie „FIX PV“

@pytest.mark.parametrize("name", [
    "FIX PV", "fix pv", "FIXPV", "Fix-PV Team", "F.I.X. P.V.", "Familie Huber (FIX PV)", "fixpv.com",
    "F1X PV", "FlX PV", "F|X PV", "F!X PV", "Fíx Pv", "FIX\u200bPV", "FIX\u202ePV",
    "F\u0399X PV",            # griechisches Iota
    "F\u0406X \u0420V",       # kyrillisches I und Er
    "FIX \u03a1V",            # griechisches Rho
    "\ua730\u026ax \u1d18\u1d20",               # Kapitälchen ꜰɪx ᴘᴠ
    "\uff26\uff29\uff38 \uff30\uff36",          # Vollbreite ＦＩＸ ＰＶ
    "\U0001d405\U0001d408\U0001d417 \U0001d40f\U0001d415",   # mathematisch fett
    "\u24bb\u24d8\u24e7 \u24df\u24e5",          # eingekreist
    "\U0001f175\U0001f178\U0001f187 \U0001f17f\U0001f185",   # negativ im Quadrat 🅵🅸🆇 🅿🆅
    "\ua4dd\ua4f2\ua4eb \ua4d1\ua4e6",          # Lisu
])
def test_anzeigename_darf_nicht_wie_fix_pv_aussehen(als, name):
    befreunden(als, "anna", "bert")
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename=name))
    assert (antwort.status_code, antwort.json()) == (422, {"detail": einstellungen.NAME_FIX_PV})
    assert "Anzeigename" in einstellungen.NAME_FIX_PV        # freunde.js markiert dann das Feld
    assert als("anna").get(EINSTELLUNGEN).json()["anzeigename"] == "Familie Anna"
    neu = einladen(als("anna"))
    assert als("bert").post(PRUEFEN, json={"code": neu["code"]}).json()["von_anzeigename"] == "Familie Anna"
    assert [f["anzeigename"] for f in als("bert").get(FREUNDE).json()["freunde"]] == ["Familie Anna"]


@pytest.mark.parametrize("name", ["Familie Fix", "Felix P. Vogel", "Fix Peter Vogel", "PV-Fan", "Ötzi Huber",
                                  "Oma Erna", "Fixstern Pvx", "Familie Morgenrot", "Ñandú Π", "李小龍", "Ἀλέξανδρος"])
def test_gewoehnliche_namen_bleiben_erlaubt(als, name):
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename=name))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["anzeigename"] == name


def test_eigener_name_aus_der_kundenliste_bleibt_moeglich(als):
    """Den Namen aus ENERGIE_KUNDEN legt FIX PV selbst fest; er gilt weiter, auch wenn er „FIX PV“ enthält."""
    antwort = als("intern").put(EINSTELLUNGEN, json=einstellungen_von("intern"))
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["anzeigename"] == "FIX PV intern"
    with einstellungen.db().transaktion() as verbindung:
        assert verbindung.execute("SELECT anzeigename FROM kunden WHERE benutzer = 'intern'").fetchone() == (None,)


# ------------------------------------------------------------------ 2. Unsichtbare und gestapelte Namen

@pytest.mark.parametrize("name", [
    "\u3164\u3164", "\u115f\u1160", "\uffa0\uffa0\uffa0",        # Hangul-Füllzeichen (zählen als Buchstaben)
    "\u2800\u2800",                                            # leeres Braille-Muster
    "\u0301\u0301\u0301", " \u0336\u0336 ",                     # nur Zeichen zum Kombinieren
    "\u0378\u0379",                                            # nicht vergebene Zeichen
    "A\u3164", "A\u0301\u0302",                                 # ein sichtbares Zeichen
])
def test_unsichtbare_anzeigenamen_422(als, name):
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename=name))
    assert (antwort.status_code, antwort.json()) == (422, {"detail": einstellungen.NAME_LAENGE})


def test_gestapelte_akzente_und_unsichtbares_fallen_weg(als):
    name = "Bo" + "\u0336" * 30 + "b\u3164 \u2800Kurz\u0378"
    antwort = als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename=name))
    assert antwort.status_code == 200, antwort.text
    erwartet = "Bo" + "\u0336" * einstellungen.MARKEN_HOECHSTENS + "b Kurz"
    assert antwort.json()["anzeigename"] == erwartet
    assert als("anna").get(EINSTELLUNGEN).json()["anzeigename"] == erwartet


# ------------------------------------------------------------------ 3. Gelöschtes bleibt nicht in der Datei

def test_datenbank_ueberschreibt_geloeschtes(_daten_ordner):
    db = datenbank.datenbank()
    with db.transaktion() as verbindung:
        assert verbindung.execute("PRAGMA secure_delete").fetchone() == (1,)
        verbindung.execute("CREATE TABLE probe (text TEXT)")
        verbindung.execute("INSERT INTO probe VALUES ('Spur-7Qx2-geloescht')")
    with db.transaktion() as verbindung:
        verbindung.execute("DELETE FROM probe")
        db.wal_leeren()                                      # in einer Transaktion: tut nichts, kein Fehler
    assert dateien_mit(_daten_ordner, b"Spur-7Qx2") != []    # liegt noch in der Hauptdatei
    db.wal_leeren()
    assert dateien_mit(_daten_ordner, b"Spur-7Qx2") == []
    assert (_daten_ordner / "energie.db-wal").stat().st_size == 0


def test_kunde_loeschen_auch_aus_freien_seiten_und_wal(als, _daten_ordner):
    spur = "Verschwindibus Quast".encode()
    als("anna").put(EINSTELLUNGEN, json=einstellungen_von("anna", anzeigename="Verschwindibus Quast"))
    befreunden(als, "anna", "bert")
    assert dateien_mit(_daten_ordner, spur) != []
    freunde.kunde_loeschen("anna")
    assert dateien_mit(_daten_ordner, spur) == []            # ohne die App zu schließen


def test_alte_einladungen_auch_aus_den_dateien(als, _daten_ordner):
    neu = einladen(als("anna"))
    spur = hashlib.sha256(neu["code"].encode()).hexdigest().encode()
    assert dateien_mit(_daten_ordner, spur) != []
    als.zeit.vor(days=38)                                     # Ablauf vor 31 Tagen
    assert als("anna").get(FREUNDE).status_code == 200        # Aufräumen am neuen Tag
    assert dateien_mit(_daten_ordner, spur) == []


def test_trennen_entfernt_tokens_auch_aus_den_dateien(_daten_ordner):
    spur = b"verschluesselt-Zx81-erfunden"
    with oauth._db().transaktion() as verbindung:
        verbindung.execute("INSERT INTO huawei_token (benutzer, zugang, erneuerung, zugang_ablauf, verbunden_seit) "
                           "VALUES ('anna', ?, ?, '2026-12-21T13:00:00+00:00', '2026-12-21T13:00:00+00:00')",
                           (spur + b"-z", spur + b"-e"))
    assert dateien_mit(_daten_ordner, spur) != []
    oauth.trennen("anna")
    assert dateien_mit(_daten_ordner, spur) == []


# ------------------------------------------------------------------ 4. Gesamtfrist für GEA über HTTP

class _Tropfen(httpx.AsyncBaseTransport):
    """Antwortet sofort mit 200 und schickt dann alle 20 ms ein Byte, ohne Ende (jedes Lesen ist schnell)."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        async def koerper():
            while True:
                await asyncio.sleep(0.02)
                yield b" "
        return httpx.Response(200, content=koerper())


def test_gea_http_hat_eine_gesamtfrist(monkeypatch):
    monkeypatch.setattr(gea, "ZEITLIMIT_S", 0.3)
    quelle = GeaHttp("https://plattform.test", "erfundenes-token", transport=_Tropfen())

    async def holen():
        return await asyncio.wait_for(quelle.jahr("gea-test", 2026), 5)   # ohne Gesamtfrist: TimeoutError

    beginn = time.monotonic()
    with pytest.raises(GeaFehler, match="^Zeitlimit$"):
        asyncio.run(holen())
    assert time.monotonic() - beginn < 2


# ------------------------------------------------------------------ 5. Keine Zugangsdaten im Startfehler

@pytest.mark.parametrize("wert, geheim", [
    ("https://kunde:Geheim-9Kd2@plattform.test/", "Geheim-9Kd2"),
    ("https://:Geheim-9Kd2@plattform.test/", "Geheim-9Kd2"),
    ("http://kunde:Geheim-9Kd2@plattform.test/", "Geheim-9Kd2"),
    ("http://plattform.test/api?token=Geheim-9Kd2", "Geheim-9Kd2"),
])
def test_adressfehler_zeigt_keine_zugangsdaten(monkeypatch, wert, geheim):
    monkeypatch.setenv("GEA_URL_PRUEFUNG", wert)
    with pytest.raises(RuntimeError) as fehler:
        config._https_adresse("GEA_URL_PRUEFUNG")
    assert geheim not in str(fehler.value) and "GEA_URL_PRUEFUNG" in str(fehler.value)


def test_adressfehler_ohne_geheimnis_nennt_den_wert(monkeypatch):
    monkeypatch.setenv("GEA_URL_PRUEFUNG", "http://plattform.test/api")
    with pytest.raises(RuntimeError, match="http://plattform.test/api"):
        config._https_adresse("GEA_URL_PRUEFUNG")


# ------------------------------------------------------------------ 6. Demo-GEA nur im Demo-Betrieb

def test_demo_gea_nicht_im_huawei_betrieb(monkeypatch, caplog):
    monkeypatch.setattr(config, "GEA_QUELLE", "demo")
    assert isinstance(gea.quelle_aus_config(None), GeaDemo)
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    with caplog.at_level(logging.WARNING, logger="energie.gea"):
        assert gea.quelle_aus_config(None) is None
    assert caplog.messages == ["GEA_QUELLE=demo geht nur mit DATENQUELLE=demo: keine GEA-Daten"]


# ------------------------------------------------------------------ 7. DATENSCHUTZ.md nennt alle Merker

def test_datenschutz_nennt_jeden_merker_der_app():
    """Jeder Schlüssel `fixpv.<name>` in localStorage oder sessionStorage steht in DATENSCHUTZ.md."""
    quellen = [APP_ORDNER / "static" / "app.js", *sorted((APP_ORDNER / "static" / "js").glob("*.js"))]
    namen = set()
    for datei in quellen:
        namen.update(re.findall(r"['`]fixpv\.([a-z][a-z-]*)", datei.read_text(encoding="utf-8")))
    assert {"anlage", "einladung", "stufe", "hebel", "angebot", "warmwasser"} <= namen
    text = (APP_ORDNER / "DATENSCHUTZ.md").read_text(encoding="utf-8")
    fehlend = sorted(n for n in namen if f"fixpv.{n}" not in text)
    assert fehlend == [], f"in DATENSCHUTZ.md fehlen: {fehlend}"
    for begriff in ("secure_delete", "Bremsen", "sessionStorage", "nicht wie „FIX PV“"):
        assert begriff in text
