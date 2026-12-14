"""Rauchtest der PWA im echten Browser (Chromium über Playwright).

Startet uvicorn im Demo-Modus (DATENQUELLE=demo, COOKIE_SECURE=0, also http) auf einem freien Port,
meldet sich mit demo/demo an, öffnet alle vier Ansichten (Live, Heute, Monat, Meldungen) und meldet
sich ab. Erwartet: keine Konsolenfehler, keine Skriptfehler, keine Antworten >= 400, außer der 401
von GET /api/ich beim Start (so prüft die App, ob schon eine Sitzung besteht).

Playwright: das Python-Paket, falls importierbar, sonst Node mit require('playwright') und
browser_rauchtest.js. Fehlt beides oder startet Chromium nicht, wird der Test übersprungen; die CI
ohne Browser bleibt so grün. Nur dieser Test:  pytest -m browser   alle anderen:  pytest -m "not browser"
"""
import importlib.util
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.browser

TESTS = Path(__file__).resolve().parent
APP = TESTS.parent
SKRIPT = TESTS / "browser_rauchtest.js"
ANSICHTEN = ("live", "heute", "monat", "meldungen")
FEHLER_BANNER = ("#live-fehler", "#tag-fehler", "#monat-fehler", "#meldungen-fehler")

# Ansicht fertig geladen? (gleiche Prüfung wie bereit() in browser_rauchtest.js)
BEREIT = """(ansicht) => {
  const text = (sel) => (document.querySelector(sel)?.textContent || '').trim();
  const sichtbar = (sel) => { const e = document.querySelector(sel); return !!e && !e.hidden; };
  const grafik = (name) => document.querySelectorAll(`#${name}-kpis .kpi`).length > 0
    && (!!document.querySelector(`#${name}-diagramm svg`) || sichtbar(`#${name}-leer`) || sichtbar(`#${name}-fehler`));
  if (ansicht === 'live') return !/werden geladen/.test(text('#live-titel'));
  if (ansicht === 'heute') return grafik('tag');
  if (ansicht === 'monat') return grafik('monat');
  return !/geladen/.test(text('#meldungen-status')) || sichtbar('#meldungen-fehler');
}"""


def _playwright() -> tuple[str, str]:
    """("python", "") oder ("node", Pfad zu node); sonst Test überspringen."""
    if importlib.util.find_spec("playwright") is not None:
        return "python", ""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Playwright fehlt: weder das Python-Paket noch Node vorhanden")
    try:
        gefunden = subprocess.run([node, "-e", "require.resolve('playwright')"], cwd=APP,
                                  capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        gefunden = False
    if not gefunden:
        pytest.skip("Playwright fehlt: weder das Python-Paket noch das Node-Modul playwright")
    return "node", node


@pytest.fixture(scope="module")
def playwright_art() -> tuple[str, str]:
    return _playwright()


@pytest.fixture(scope="module")
def server(playwright_art):
    """uvicorn im Demo-Modus auf einem freien Port; liefert die Basis-URL."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    umgebung = {k: v for k, v in os.environ.items()
                if k not in ("DATENQUELLE", "ENERGIE_SECRET", "COOKIE_SECURE", "SITZUNG_TAGE", "ENERGIE_KUNDEN",
                             "ZEITZONE") and not k.startswith(("HUAWEI_", "KONTAKT_"))}
    umgebung.update(DATENQUELLE="demo", COOKIE_SECURE="0", ENERGIE_SECRET=secrets.token_urlsafe(48))
    basis = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as protokoll:
        prozess = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "energie.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=APP, env=umgebung, stdout=protokoll, stderr=subprocess.STDOUT)

        def ausgabe() -> str:
            protokoll.seek(0)
            return protokoll.read().decode(errors="replace")[-3000:]

        try:
            frist = time.monotonic() + 60
            with httpx.Client(trust_env=False, timeout=2) as http:   # ohne Proxy aus der Umgebung
                while True:
                    if prozess.poll() is not None:
                        pytest.fail(f"uvicorn hat sich beendet:\n{ausgabe()}")
                    try:
                        if http.get(f"{basis}/api/gesundheit").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    if time.monotonic() > frist:
                        pytest.fail(f"uvicorn antwortet nicht:\n{ausgabe()}")
                    time.sleep(0.1)
            yield basis
        finally:
            prozess.terminate()
            try:
                prozess.wait(timeout=10)
            except subprocess.TimeoutExpired:
                prozess.kill()
                prozess.wait()


def _ablauf_python(basis: str) -> dict:
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Error as fehler:
            return {"start_fehler": str(fehler)}
        ergebnis: dict = {"ereignisse": [], "ansichten": {}, "sichtbare_fehler": []}
        zustand = {"phase": "start"}

        def merken(art: str, text: str, url: str = "", status: int | None = None) -> None:
            ergebnis["ereignisse"].append({"art": art, "phase": zustand["phase"], "text": text, "url": url,
                                           "status": status})

        try:
            seite = browser.new_page(viewport={"width": 390, "height": 844})
            seite.on("console", lambda m: m.type == "error" and merken("konsole", m.text, m.location.get("url", "")))
            seite.on("pageerror", lambda e: merken("seitenfehler", str(e)))
            seite.on("response", lambda r: r.status >= 400 and merken(
                "http", f"{r.request.method} {r.status}", r.url, r.status))
            seite.goto(f"{basis}/")
            seite.wait_for_selector("#login:not([hidden])")
            seite.fill("#login-benutzer", "demo")
            seite.fill("#login-passwort", "demo")
            zustand["phase"] = "angemeldet"
            seite.click("#login-knopf")
            seite.wait_for_selector("#app:not([hidden])")
            for ansicht in ANSICHTEN:
                seite.click(f'.tab[data-ansicht="{ansicht}"]')
                seite.wait_for_selector(f"#ansicht-{ansicht}:not([hidden])")
                seite.wait_for_function(BEREIT, arg=ansicht)
                ergebnis["ansichten"][ansicht] = seite.text_content(f"#ansicht-{ansicht} h2").strip()
                ergebnis["sichtbare_fehler"] += [f"{ansicht}: {b}" for b in FEHLER_BANNER if seite.is_visible(b)]
            zustand["phase"] = "abgemeldet"
            seite.click("#abmelden")
            seite.wait_for_selector("#login:not([hidden])")
        except Error as fehler:
            ergebnis["ablauf_fehler"] = str(fehler)
        finally:
            browser.close()
        return ergebnis


def _ablauf_node(node: str, basis: str) -> dict:
    lauf = subprocess.run([node, str(SKRIPT), basis], cwd=APP, capture_output=True, text=True, timeout=300)
    if lauf.returncode not in (0, 2):
        pytest.fail(f"browser_rauchtest.js abgebrochen (Exit {lauf.returncode}):\n{lauf.stderr[-3000:]}")
    return json.loads(lauf.stdout)


def _erwartet(ereignis: dict) -> bool:
    """Einzig erlaubt: 401 von GET /api/ich beim Start, bevor jemand angemeldet ist (samt Konsolenzeile)."""
    if ereignis["phase"] != "start" or not ereignis["url"].endswith("/api/ich"):
        return False
    return ereignis.get("status") == 401 or (ereignis["art"] == "konsole" and "401" in ereignis["text"])


def test_login_alle_ansichten_abmelden_ohne_konsolenfehler(playwright_art, server):
    art, node = playwright_art
    ergebnis = _ablauf_python(server) if art == "python" else _ablauf_node(node, server)
    if "start_fehler" in ergebnis:
        pytest.skip(f"Chromium startet nicht: {ergebnis['start_fehler'][:500]}")
    assert "ablauf_fehler" not in ergebnis, ergebnis["ablauf_fehler"]
    assert list(ergebnis["ansichten"]) == list(ANSICHTEN)
    assert "nicht verfügbar" not in ergebnis["ansichten"]["live"]
    assert ergebnis["sichtbare_fehler"] == []
    unerwartet = [e for e in ergebnis["ereignisse"] if not _erwartet(e)]
    assert unerwartet == [], json.dumps(unerwartet, ensure_ascii=False, indent=1)
