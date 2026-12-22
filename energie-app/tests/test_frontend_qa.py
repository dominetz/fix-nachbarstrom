"""Randfälle der WOW-Runde im echten Browser (Chromium über Node-Playwright, tests/browser_qa.js).

Ein Browserlauf gegen uvicorn im Demo-Modus (Fixture `server` aus test_frontend_browser.py), danach
mehrere Prüfungen: schneller Anlagenwechsel, abgelaufene Sitzung (Hinweis bleibt, Story schließt sauber),
Live-Szene ohne/mit veralteten Werten (Speicher und Wallbox aus den Live-Werten erkannt),
Text der Rekord-Feier passend zum Zeitraum des Servers, Rückblick-Zeitraum in Wiener Zeit, Story bei 503,
offline/online, Abmelden, Jänner zeigt das Vorjahr (Uhr per Playwright clock, Gerät in New York) und
Einblicke werden nach 10 Minuten neu geholt.
Neues Design: Szene mit Sonnenbahn und Werte-Chips wie die Live-Antwort, ihre Bildschleife ruht außer Sicht,
im Hintergrund und unter der Story; Story-Ring mit `tage` und Rückfall auf Monate; „Meilensteine“ statt
„Abzeichen“, Meilenstein-Blatt per Tastatur; deckende Tab-Leiste; Monat zeigt für heute dieselben Werte wie
Heute; reduzierte Bewegung ohne laufende Animationen; Tastaturfokus sichtbar und nie unter Kopfzeile oder
Tab-Leiste (auch bei 150 % Schrift); gesperrter Blätterknopf, Anmeldung und Passwort-Umschalter.
Nur der Node-Weg (require('playwright')); fehlt er oder startet Chromium nicht, wird übersprungen.
Nur die Browser-Tests:  pytest -m browser
"""
import json
import math
import shutil
import subprocess
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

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


def test_abmelden_und_abgelaufene_sitzung_raeumen_die_merker_auf(ergebnis):
    """Gemeinsam genutztes Gerät: Abmelden und abgelaufene Sitzung löschen die eigenen Merker („fixpv.*“:
    gewählte Anlage, gezeigte Feier, Meilensteine, weggeklickte Tipps). Nur der einmalige iOS-Hinweis bleibt,
    fremde Schlüssel bleiben unberührt (Kontext E)."""
    m = ergebnis["merker"]
    assert m["abmelden"] == ["andere.app", "fixpv.ios-hinweis"], m
    assert m["abgelaufen"] == ["andere.app", "fixpv.ios-hinweis"], m


def test_nach_dem_abmelden_beginnt_die_app_wieder_bei_live(ergebnis):
    """Abmelden unter „Meldungen“ und gleich wieder anmelden (ohne Neuladen): Die Adresse verliert „#meldungen“,
    die App startet bei „Live“ (Kontext E)."""
    m = ergebnis["merker"]
    assert m["adresse_nach_abmelden"] == "", m
    assert m["ansicht_nach_anmelden"] == "live", m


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


# ---------------------------------------------------------------------------------------- Neues Design

def _zahl(wert: float, stellen: int) -> str:
    """Wie Intl.NumberFormat('de-AT') für Werte unter 1000: kaufmännisch gerundet, Dezimalkomma."""
    return str(Decimal(wert).quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_HALF_UP)).replace(".", ",")


def _kw(wert: float | None) -> str:
    """Wert-Chip der Szene: unter 10 kW eine Nachkommastelle, unter 0,05 kW „0“ (wie szene.js)."""
    wert = max(0.0, wert or 0.0)
    return "0 kW" if wert < 0.05 else f"{_zahl(wert, 1 if wert < 9.95 else 0)} kW"


def _deckkraft(farbe: str) -> float:
    """Alpha einer berechneten CSS-Farbe: rgb(…) = 1, rgba(…, a) bzw. color(… / a) = a."""
    if "/" in farbe:
        return float(farbe.rsplit("/", 1)[1].strip(" )"))
    if farbe.startswith("rgba("):
        return float(farbe[5:-1].split(",")[3])
    return 1.0


def test_szene_sonnenbahn_und_werte_chips_wie_die_live_antwort(ergebnis):
    """Uhr fest auf 15.12.2026, 13:30 in Wien: Sonnenbahn mit Auf- und Untergang (Rankweil im Dezember etwa
    8:00 und 16:30), die Sonne steht darauf. demo-1 hat Speicher und Wallbox: alle fünf Chips, Werte wie in
    der Live-Antwort (Netz zeigt Einspeisung oder Bezug)."""
    sz, live = ergebnis["design"]["szene"], ergebnis["design"]["live"]
    assert sz["rolle"] == "img" and sz["label"].startswith("Ihre Anlage erzeugt"), sz
    assert sz["bahn"] >= 10 and sz["bahn_gelaufen"] >= 2 and sz["bahn_sichtbar"] == "visible", sz
    assert sz["sonne"] == "visible", sz
    assert "07:45" <= sz["aufgang"] <= "08:15" and "16:15" <= sz["untergang"] <= "16:45", sz
    assert live is not None, "keine Live-Antwort mitgeschnitten"
    einspeisung, bezug = live["netz_einspeisung_kw"] or 0, live["netz_bezug_kw"] or 0
    soc = live["speicher_soc"]
    assert sz["chips"] == {
        "solar": _kw(live["pv_kw"]),
        "netz": _kw(einspeisung if einspeisung >= 0.05 else bezug if bezug >= 0.05 else 0),
        "wallbox": _kw(live["wallbox_kw"]),
        "haus": _kw(live["haus_kw"]),
        "speicher": "– %" if soc is None else f"{math.floor(min(max(soc, 0), 100) + 0.5)} %",
    }, (sz, live)


def test_bildschleife_der_szene_ruht_ausser_sicht_im_hintergrund_und_unter_der_story(ergebnis):
    """Aufrufe von requestAnimationFrame aus szene.js je Sekunde: im Bild rund 60, sonst keine. Unter der Story
    (Hintergrund inert) zeichnet nur die Story; danach läuft die Szene wieder."""
    s = ergebnis["design"]["schleife"]
    szene = {name: fenster["raf"].get("szene.js", 0) for name, fenster in s.items()}
    assert szene["sichtbar"] >= 20 and szene["danach"] >= 20, szene
    assert szene["ausser_sicht"] == szene["verborgen"] == szene["unter_story"] == 0, szene
    assert s["unter_story"]["raf"].get("rueckblick.js", 0) > 0, s["unter_story"]


def test_story_ring_mit_tageswerten_und_rueckfall_auf_monate(ergebnis):
    ring = ergebnis["design"]["ring"]
    assert ring["tage"] > 0, ring                          # der Server liefert die Tagesreihe
    mit, ohne = ring["mit_tagen"], ring["ohne_tage"]
    assert mit["legende"] in (["Ein Lichtstrahl je Tag"], ["Ein Strahl je Tag"]), mit
    assert "ein Lichtstrahl je Tag" in mit["beschreibung"], mit
    assert ohne["legende"] == ["Ein Bogen je Monat"] and "je Monat ein Bogen" in ohne["beschreibung"], ohne
    for zustand in (mit, ohne):
        assert zustand["ring_an"] and zustand["gemalt"] > 500, zustand


def test_meilensteine_statt_abzeichen_und_blatt_per_tastatur(ergebnis):
    """IDs und API heißen weiter „abzeichen“, sichtbar und vorgelesen nur „Meilensteine“ (VERTRAG-DESIGN.md)."""
    assert "Meilensteine" in ergebnis["design"]["woerter"]["ueberschriften"]
    for ansicht in ("live", "heute", "monat", "meldungen"):
        w = ergebnis["ruhig"][ansicht]["woerter"]
        assert not w["abzeichen_text"] and w["abzeichen_namen"] == [], (ansicht, w)
    blatt = ergebnis["design"]["meilenstein_blatt"]
    assert blatt["fokus_drin"] and blatt["titel"] and not blatt["abzeichen"], blatt
    assert blatt["fokus_zurueck"], blatt                   # Esc schließt, Fokus wieder auf dem Meilenstein


def test_tab_leiste_deckend_ohne_weichzeichner(ergebnis):
    for schema, leiste in ergebnis["design"]["tab_leiste"].items():
        assert _deckkraft(leiste["hintergrund"]) == 1, (schema, leiste)
        assert leiste["weichzeichner"] == "none" and leiste["deckkraft"] == "1", (schema, leiste)


def test_monat_zeigt_fuer_heute_dieselben_werte_wie_heute(ergebnis):
    """Echte Uhr: erst Heute, dann Monat öffnen. Der Monat wählt heute vor; Werte unter dem Diagramm und in der
    Tabelle wie Kacheln und Bilanz der Tagesansicht."""
    heute, monat = ergebnis["ruhig"]["heute"]["werte"], ergebnis["ruhig"]["monat"]["werte"]

    def zahl(text: str) -> str:
        return text.split()[0]                             # "7,9 kWh" → "7,9", "58 %" → "58"

    assert monat["titel"] == "Heute" and monat["tag"] == str(int(heute["iso"][8:])), (heute, monat)
    assert monat["werte"]["Erzeugt"] == heute["bilanz"]["Erzeugt"], (heute, monat)
    assert monat["werte"]["Verbraucht"] == heute["bilanz"]["Verbraucht"], (heute, monat)
    assert zahl(monat["werte"]["Autarkie"]) == heute["kpis"]["Autarkie"], (heute, monat)
    assert heute["kpis"]["Ertrag"] == zahl(heute["bilanz"]["Erzeugt"]), heute
    assert monat["tabelle"][1:] == [zahl(heute["bilanz"]["Erzeugt"]), zahl(heute["bilanz"]["Verbraucht"]),
                                    zahl(heute["bilanz"]["davon aus dem Netz"]), monat["werte"]["Autarkie"]], (heute, monat)


def test_reduzierte_bewegung_ohne_laufende_animationen(ergebnis):
    r = ergebnis["ruhig"]
    for name in ("live", "heute", "monat", "meldungen", "story"):
        b = r[name]["bewegung"]
        assert b["animationen"] == [] and sum(b["raf"].values()) <= 2, (name, b)


def test_tastaturfokus_sichtbar_und_nie_unter_kopfzeile_oder_tab_leiste(ergebnis):
    """Vorwärts ab dem Titel jeder Ansicht und rückwärts ab der Tab-Leiste: jeder Halt sichtbar fokussiert und
    ganz zwischen klebender Kopfzeile und schwebender Tab-Leiste (WCAG 2.4.7, 2.4.11). Bei 150 % Schrift
    wachsen beide Leisten mit, der Fokus bleibt dennoch nie ganz verdeckt."""
    fokus = ergebnis["ruhig"]["fokus"]
    assert len(fokus["normal"]) == 8 and len(fokus["gross"]) == 4, fokus
    for name, stopps in fokus["normal"].items():
        assert stopps, name
        schlecht = [s for s in stopps if not s["fokus_sichtbar"] or s["frei"] < 100]
        assert schlecht == [], (name, schlecht)
    for name, stopps in fokus["gross"].items():
        assert stopps and all(s["frei"] > 0 for s in stopps), (name, stopps)


def test_gesperrter_blaetterknopf_gibt_den_fokus_weiter(ergebnis):
    """Zurück und wieder vor bis heute bzw. zum laufenden Monat: „Nächster …“ wird gesperrt, der Fokus wandert
    zum Gegenknopf statt verloren zu gehen."""
    assert ergebnis["ruhig"]["blaettern"] == {
        "heute": {"vor_gesperrt": True, "fokus": "tag-zurueck"},
        "monat": {"vor_gesperrt": True, "fokus": "monat-zurueck"},
    }


def test_anmeldung_fokus_auf_den_titel_und_passwort_umschalter(ergebnis):
    d = ergebnis["design"]
    assert d["fokus_nach_login"] == "live-titel"           # nicht ins Leere (<body>)
    name = "Passwort anzeigen"                             # fester Name, Zustand in aria-pressed
    assert d["passwort"] == [
        {"typ": "password", "gedrueckt": "false", "name": name},
        {"typ": "text", "gedrueckt": "true", "name": name},
        {"typ": "password", "gedrueckt": "false", "name": name},
    ]
