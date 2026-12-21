"""Klickbare Demo (werkzeuge/demo_seite.py): Umbauten der App und Verdichtung der Aufnahmen.

Der Bau nimmt rund 40 s lang Antworten auf und prüft dabei jede verdichtete Aufnahme gegen das
Original. Hier nur das Schnelle: Passen die Umbauten noch zur App (sonst bricht der Bau ab), und
kommen verdichtete Tage auch an den Tagen der Zeitumstellung unverändert zurück?
"""
import importlib.util
import re
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from energie import config
from energie.demo import DemoDatenquelle

WIEN = ZoneInfo("Europe/Vienna")
_PFAD = Path(__file__).resolve().parent.parent / "werkzeuge" / "demo_seite.py"
_SPEC = importlib.util.spec_from_file_location("demo_seite", _PFAD)
demo_seite = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(demo_seite)


def test_umbauten_passen_zur_app():
    """Jede Ersetzung trifft genau eine Stelle; app.html lädt demo-api.js vor der App, alles relativ."""
    html = demo_seite.app_html()
    assert html.index('src="demo/demo-api.js"') < html.index('src="app.js"')
    assert "manifest" not in html
    assert not re.search(r'(?:href|src|srcset)="/', html)
    js = demo_seite.app_js()
    assert "return;   // Demo ohne Service Worker" in js
    assert "return false;   // Demo" in js
    assert 'url("fonts/inter-variabel.woff2")' in demo_seite.app_css()
    rueckblick = demo_seite.rueckblick_js()
    assert "bild.crossOrigin = 'anonymous';" in rueckblick
    assert "melde('Bild geöffnet.');" in rueckblick


def test_vorlagen_und_bilder_sind_da():
    vorlagen = demo_seite.VORLAGEN
    assert (vorlagen / "demo-api.js").read_text(encoding="utf-8").count("/*@@META@@*/ null") == 1
    assert (vorlagen / "index.html").read_text(encoding="utf-8").count("{{DATUM}}") == 1
    for name in demo_seite.ICONS:
        assert (demo_seite.STATIC / "icons" / name).is_file()


def test_datum_lang_auf_oesterreichisch():
    assert demo_seite.datum_lang(date(2026, 12, 21)) == "Montag, 21. Dezember 2026"
    assert demo_seite.datum_lang(date(2027, 1, 4)) == "Montag, 4. Jänner 2027"


def test_verdichten_und_entpacken():
    daten = {"liste": [{"a": 1, "b": None}, {"a": 2.5, "b": "x"}, {"a": 3, "b": [1, 2]}],
             "kurz": [{"a": 1}, {"a": 2}],                       # unter drei Einträgen: bleibt, wie es ist
             "gemischt": [{"a": 1}, {"b": 2}, {"a": 3}],         # verschiedene Schlüssel: bleibt, wie es ist
             "zahl": 4}
    kompakt = demo_seite.verdichten(daten)
    assert kompakt["liste"] == {"§k": ["a", "b"], "§z": [[1, None], [2.5, "x"], [3, [1, 2]]]}
    assert kompakt["kurz"] == daten["kurz"]
    assert kompakt["gemischt"] == daten["gemischt"]
    assert demo_seite.entpacken(kompakt) == daten


@pytest.mark.parametrize("tag", [date(2026, 3, 29), date(2026, 6, 10), date(2026, 10, 25)],
                         ids=["Sommerzeit-Beginn", "Sommertag", "Sommerzeit-Ende"])
def test_tag_kommt_unveraendert_zurueck(feste_zeit, starten, angemeldet, tag):
    """Wie der Server den Tag liefert, so kommt er aus der Verdichtung zurück, samt Versatz der Uhrzeit."""
    feste_zeit(datetime(2026, 12, 21, 13, 30, tzinfo=WIEN))
    app = starten(DemoDatenquelle())
    angemeldet(app)
    original = app.get("/api/anlagen/demo-1/tag", params={"datum": tag.isoformat()}).json()
    assert len(original["punkte"]) > 10
    kompakt = demo_seite.tag_verdichten(original)
    ganz = demo_seite.tag_entpacken(kompakt)
    assert demo_seite.gleich(ganz, original)
    # „Heute bis jetzt“: nur die ersten Punkte desselben Tages
    assert demo_seite.tag_entpacken(kompakt, anzahl=10)["punkte"] == ganz["punkte"][:10]


# ------------------------------------------------------------------ Gemeinschaft (B2): VERTRAG-GEMEINSCHAFT 9.3

def test_einstellungen_aus_der_shell_wie_in_den_tests():
    """Was die Tests aus der Umgebung entfernen, entfernt auch der Bau (z. B. DATEN_ORDNER, GEA_TOKEN)."""
    import conftest

    assert set(conftest._EINSTELLUNGEN) <= set(demo_seite._EINSTELLUNGEN)


def test_einstellen_legt_die_datenbank_in_einen_temp_ordner(monkeypatch):
    demo_seite.einstellen()
    ordner = Path(config.DATEN_ORDNER)
    assert Path(tempfile.gettempdir()).resolve() in ordner.resolve().parents
    assert demo_seite.APP not in ordner.resolve().parents


def test_demo_api_kennt_die_neuen_pfade():
    js = (demo_seite.VORLAGEN / "demo-api.js").read_text(encoding="utf-8")
    for pfad in ("'/api/einstellungen'", "'/api/freunde'", "'/api/freunde/einladungen'",
                 "'/api/freunde/einladung/pruefen'", "'/api/freunde/einladung/annehmen'", "'/api/huawei/verbindung'",
                 "'/api/huawei/verbindung/start'", r"\/wallbox\/einstellungen$/", "|jahr|wallbox)$/"):
        assert pfad in js, pfad
    assert js.index("GEMEINSCHAFT.test(pfad)") < js.index("if (methode !== 'GET') return json(405")
    assert "sz.leisten[`${id}/wallbox`]" in js
    assert "/api/freunde" in demo_seite.FEST and "/api/huawei/verbindung" in demo_seite.FEST


def test_fehlertexte_gemessen_und_alle_in_demo_api_bekannt(monkeypatch):
    """Die Texte aus 7.7 kommen vom Server; demo-api.js nutzt nur Texte, die der Bau aufnimmt."""
    monkeypatch.setattr(config, "jetzt", config.jetzt)   # server() stellt die Uhr um, danach zurück
    texte = demo_seite.nimm_festes_auf(date(2026, 12, 21))["texte"]
    assert texte["einladungUngueltig"] == "Diese Einladung ist ungültig oder abgelaufen."
    assert texte["einladungenVoll"] == "Sie haben bereits 10 offene Einladungen. Bitte löschen Sie zuerst eine."
    assert texte["eigeneEinladung"] == "Das ist Ihre eigene Einladung."
    assert texte["anzeigename"] == "Der Anzeigename muss 2 bis 40 Zeichen lang sein."
    assert texte["keineWallbox"] == "Diese Anlage hat keine Wallbox."
    assert texte["wallboxHoechstleistung"] == "Bitte wählen Sie eine Höchstleistung zwischen 1,4 und 11,0 kW."
    assert texte["wallboxKeineAenderung"] == "Heute sind keine Änderungen mehr möglich. Ab 1:00 Uhr wieder."
    assert texte["huaweiNichtEingerichtet"] == "Die Verbindung mit FusionSolar ist hier nicht eingerichtet."
    js = (demo_seite.VORLAGEN / "demo-api.js").read_text(encoding="utf-8")
    benutzt = set(re.findall(r"(?:detail: |fehler\()t\.(\w+)", js))
    assert {"einladungUngueltig", "wallboxKeineAenderung", "keineWallbox"} <= benutzt <= set(texte)
