"""Randfälle der WOW-Runde im echten Browser (Chromium über Node-Playwright, tests/browser_qa.js).

Ein Browserlauf gegen uvicorn im Demo-Modus (Fixture `server` aus test_frontend_browser.py), danach
mehrere Prüfungen: schneller Anlagenwechsel, abgelaufene Sitzung (Hinweis bleibt, Story schließt sauber),
Live-Szene ohne/mit veralteten Werten (Speicher und Wallbox aus den Live-Werten erkannt),
Text der Rekord-Feier passend zum Zeitraum des Servers, Rückblick-Zeitraum in Wiener Zeit, Story bei 503,
offline/online, Abmelden, Jänner zeigt das Vorjahr (Uhr per Playwright clock, Gerät in New York) und
Einblicke werden nach 10 Minuten neu geholt.
Nur der Node-Weg (require('playwright')); fehlt er oder startet Chromium nicht, wird übersprungen.
Nur die Browser-Tests:  pytest -m browser
"""
import json
import shutil
import subprocess
from datetime import date

import pytest

from energie import einblicke
from energie.modelle import Anlage
from test_frontend_browser import APP, TESTS, server  # noqa: F401  (Fixture: uvicorn im Demo-Modus)

pytestmark = pytest.mark.browser

SKRIPT = TESTS / "browser_qa.js"
HINWEIS = "Bitte melden Sie sich erneut an."
TEXT_503 = "Die Anlagendaten sind gerade nicht erreichbar. Bitte versuchen Sie es später noch einmal."


@pytest.fixture(scope="module")
def playwright_art() -> tuple[str, str]:
    """Ersetzt die gleichnamige Fixture des Rauchtests für `server`: hier nur der Node-Weg."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Playwright fehlt: Node nicht vorhanden")
    try:
        gefunden = subprocess.run([node, "-e", "require.resolve('playwright')"], cwd=APP,
                                  capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        gefunden = False
    if not gefunden:
        pytest.skip("Playwright fehlt: Node-Modul playwright nicht gefunden")
    return "node", node


@pytest.fixture(scope="module")
def ergebnis(playwright_art, server) -> dict:  # noqa: F811
    _, node = playwright_art
    lauf = subprocess.run([node, str(SKRIPT), server], cwd=APP, capture_output=True, text=True, timeout=400)
    if lauf.returncode == 2:
        pytest.skip(f"Chromium startet nicht: {lauf.stdout[:500]}")
    if lauf.returncode != 0:
        pytest.fail(f"browser_qa.js abgebrochen (Exit {lauf.returncode}):\n{lauf.stderr[-3000:]}")
    return json.loads(lauf.stdout)


def _erwartet(e: dict) -> bool:
    """Erlaubt: 401 von /api/ich beim Start, 401 nach gelöschtem Cookie, die nachgestellte 503 der Story,
    Netzfehler im Offline-Abschnitt (jeweils samt der Konsolenzeile des Browsers)."""
    text, url, status, phase = e["text"], e["url"], e.get("status"), e["phase"]
    if phase == "start":
        return url.endswith("/api/ich") and (status == 401 or (e["art"] == "konsole" and "401" in text))
    if phase == "sitzung_weg":
        return "/api/" in url and (status == 401 or (e["art"] == "konsole" and "401" in text))
    if phase == "rueckblick_503":
        return "/jahr" in url and (status == 503 or (e["art"] == "konsole" and "503" in text))
    if phase == "offline":
        return e["art"] == "konsole" and "ERR_INTERNET_DISCONNECTED" in text
    return False


def test_ablauf_ohne_abbruch_und_ohne_unerwartete_fehler(ergebnis):
    assert "ablauf_fehler" not in ergebnis, ergebnis["ablauf_fehler"]
    unerwartet = [e for e in ergebnis["ereignisse"] if not _erwartet(e)]
    assert unerwartet == [], json.dumps(unerwartet, ensure_ascii=False, indent=1)


def test_schneller_anlagenwechsel_die_letzte_wahl_gilt(ergebnis):
    """Zwei bzw. drei Tipps im selben Augenblick (vor dem nächsten Frame der View Transition)."""
    hin_und_zurueck = ergebnis["schnellwechsel"]["hin_und_zurueck"]
    assert hin_und_zurueck["gewaehlt"] == "demo-1", hin_und_zurueck
    assert hin_und_zurueck["gemerkt"] in ("", "demo-1"), hin_und_zurueck          # nichts gemerkt = erste Anlage
    assert not hin_und_zurueck["speicher_potenzial"], hin_und_zurueck
    dreimal = ergebnis["schnellwechsel"]["dreimal"]
    assert dreimal["gewaehlt"] == dreimal["gemerkt"] == "demo-2", dreimal
    assert dreimal["speicher_potenzial"], dreimal                                 # Einblicke passen zur Anlage


def test_rekord_feier_nennt_den_zeitraum_wie_der_server(ergebnis):
    """„seit Inbetriebnahme“ nur, wenn der Rekord-Zeitraum des Servers wirklich dort beginnt."""
    texte = ergebnis["rekord_zeitraum"]
    assert len(texte) == 5
    for seit, text in texte.items():
        anlage = Anlage(id="qa", name="QA", ort="Rankweil", leistung_kwp=9.9, speicher_kwh=None, hat_wallbox=False,
                        inbetriebnahme=date.fromisoformat(seit))
        ab_inbetriebnahme = einblicke.zeitraum_beginn(anlage, date(2026, 12, 15)) == anlage.inbetriebnahme
        erwartet = "seit Inbetriebnahme." if ab_inbetriebnahme else "in den letzten zwei Jahren."
        assert text.endswith(erwartet), (seit, text)


def test_live_szene_ohne_und_mit_veralteten_werten_speicher_und_wallbox_aus_live_werten(ergebnis):
    """Anlage ohne hinterlegten Speicher und ohne Wallbox: beides erscheint, sobald die Live-Werte es zeigen,
    und bleibt (kein Flackern, wenn ein Wert einmal fehlt); veraltete Werte ruhig und mit Zeitpunkt."""
    sz = ergebnis["szene"]
    ohne = "Live-Bild Ihrer Anlage, gerade ohne aktuelle Werte."
    assert sz["ohne_werte"] == {"label": ohne, "rolle": "img", "ruhig": True}
    assert sz["live"]["label"] == "Ihre Anlage erzeugt 3,2 kW, Ihr Haus braucht 0,8 kW, 2,4 kW gehen ins Netz."
    assert not sz["live"]["ruhig"]
    assert "der Speicher ist zu 55 % voll und lädt mit 1,2 kW" in sz["speicher_erkannt"]["label"]
    assert "Ladestand des Speichers ist gerade unbekannt" in sz["speicher_bleibt"]["label"]
    assert sz["wallbox_erkannt"]["label"].endswith("das Auto lädt mit 3,7 kW.")
    assert sz["veraltet"]["label"].startswith("Letzter Stand 13:05: ") and sz["veraltet"]["ruhig"]
    assert sz["veraltet"]["label"].endswith("das Auto lädt gerade nicht.")
    assert sz["wieder_ohne"] == {"label": ohne, "rolle": "img", "ruhig": True}
    assert sz["zerstoert"] == {"label": "", "rolle": "", "ruhig": False, "leer": True}


def test_rueckblick_zeitraum_nach_wiener_zeit(ergebnis):
    assert ergebnis["rueckblick_grenzen"] == {
        "2026-11-30T22:59:59Z": {"jahr": 2026, "anbieten": False},     # 30.11. 23:59:59 in Wien
        "2026-11-30T23:00:00Z": {"jahr": 2026, "anbieten": True},      # 1.12. 00:00
        "2026-12-31T22:59:59Z": {"jahr": 2026, "anbieten": True},
        "2026-12-31T23:00:00Z": {"jahr": 2026, "anbieten": True},      # 1.1.2027: Rückblick aufs Vorjahr
        "2027-01-31T22:59:59Z": {"jahr": 2026, "anbieten": True},
        "2027-01-31T23:00:00Z": {"jahr": 2027, "anbieten": False},     # 1.2.: vorbei
        "demo_im_juni": True,
        "neu_im_jaenner": False,                                       # in Betrieb erst nach dem Rückblick-Jahr
        "neu_im_dezember": True,
    }


def test_abgelaufene_sitzung_beim_anlagenwechsel_hinweis_bleibt(ergebnis):
    """Mehrere Abrufe des Wechsels bekommen 401: der Hinweis muss bleiben, Kontakt nur einmal geholt."""
    s = ergebnis["sitzung_wechsel"]
    assert s["login"] and not s["app"], s
    assert s["hinweis_sichtbar"] and s["hinweis"] == HINWEIS, s
    assert s["kontakt_abrufe"] <= 1, s
    assert s["danach"]["gewaehlt"] == "demo-2", s                       # nach neuer Anmeldung die gewählte Anlage


def test_abgelaufene_sitzung_bei_offener_story(ergebnis):
    s = ergebnis["sitzung_story"]
    assert s["login"] and s["hinweis_sichtbar"] and s["hinweis"] == HINWEIS, s
    assert not s["story"] and not s["rb_offen"] and s["inert"] == [], s
    assert not s["verlauf_story"], s


def test_story_bei_503_und_erneut_versuchen(ergebnis):
    r = ergebnis["rueckblick_503"]
    assert r["text"] == TEXT_503, r
    assert r["danach"] == "intro" and not r["verlauf_story"], r


def test_offline_und_wieder_online(ergebnis):
    assert ergebnis["offline"] == {"banner": True, "wieder_online": True}


def test_abmelden_ohne_hinweis_und_ohne_reste(ergebnis):
    a = ergebnis["abgemeldet"]
    assert a["login"] and not a["app"] and not a["hinweis_sichtbar"], a
    assert not a["story"] and a["inert"] == [], a


def test_jaenner_zeigt_das_vorjahr(ergebnis):
    """15.1.2026 in Wien (Gerät in New York): Knopf, Abruf und Story gelten 2025. demo-1 ging am 23.4.2025
    in Betrieb (Zeitraum ab dann), demo-2 schon 2024 (ganzes Jahr)."""
    j = ergebnis["jaenner"]
    assert j["knopf"] and j["knopf_jahr"] == "2025", j
    assert j["abrufe"] == ["/api/anlagen/demo-1/jahr?jahr=2025", "/api/anlagen/demo-2/jahr?jahr=2025"], j
    assert j["demo1"]["titel"] == j["demo2"]["titel"] == "Ihr Solarjahr 2025", j
    assert j["demo1"]["meta"].endswith("23. April bis 31. Dezember 2025"), j
    assert j["demo2"]["meta"].endswith("Das ganze Jahr 2025"), j


def test_einblicke_nach_zehn_minuten_neu(ergebnis):
    assert ergebnis["jaenner"]["einblicke_neu_geholt"] is True
