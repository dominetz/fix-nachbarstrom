"""Story „Ihr Solarjahr“ mit den Gemeinschafts-Folien im echten Browser (VERTRAG-GEMEINSCHAFT.md 8.4, 10).

Startet uvicorn im Demo-Modus auf einem freien Port (DATEN_ORDNER im Temp-Ordner, nichts im Repo), meldet
sich mit demo/demo an und blättert für demo-1, demo-2 und demo-3 durch die ganze Story:
- demo-3 (Mehrparteienhaus mit GEA) zeigt die Folie „Gemeinsam im Haus“ mit den Werten des Netzbetreibers;
  sein geteiltes Bild (mit „Stufe im Bild zeigen“) enthält keinen Text zur GEA,
- demo-1 zeigt die Stufen und die Vergleichsfolie mit „Top 20 %“,
- demo-2 hat keine GEA-Folie,
- die Reihenfolge folgt 8.4: … co2 · gea · stufen · vergleich · danke,
- bei reduzierter Bewegung läuft auf den neuen Folien keine Animation,
- keine Konsolenfehler, keine CSP-Verstöße, keine Antworten >= 400 (außer der 401 von /api/ich beim Start).
Statisch: zeichneTeilbild() nutzt kein `gea` und filtert die GEA-Sätze der Annahmen (GEA nie im geteilten Bild).

Playwright: das Python-Paket, falls importierbar, sonst Node mit require('playwright'); das Node-Skript
entsteht zur Laufzeit im Temp-Ordner. Fehlt beides oder startet Chromium nicht, wird übersprungen.
"""
import importlib.util
import json
import os
import re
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

APP = Path(__file__).resolve().parent.parent
RUECKBLICK_JS = APP / "static" / "js" / "rueckblick.js"
ANLAGEN = ("demo-1", "demo-2", "demo-3")
REIHENFOLGE = ("intro", "gesamt", "tag", "monat", "autarkie", "vorteil", "co2", "gea", "stufen", "vergleich", "danke")
NEU = ("gea", "stufen", "vergleich")

# Im Browser ausgewertet (Python und Node nutzen denselben Quelltext)
FOLIE_INFO = """() => {
  const rahmen = document.querySelector('.rb-rahmen');
  const folie = document.querySelector('.rb-folie:last-child');
  return {
    id: rahmen?.dataset.folie || '',
    text: (folie?.textContent || '').replace(/\\s+/g, ' ').trim(),
    live: (document.querySelector('.rb-rahmen > [aria-live]')?.textContent || '').replace(/\\s+/g, ' ').trim(),
  };
}"""
FOLIE_GEWECHSELT = "(v) => document.querySelector('.rb-rahmen')?.dataset.folie !== v"
# Laufende Animationen und Übergänge in der Story (bei reduzierter Bewegung erwartet: keine)
BEWEGUNG = """() => {
  const story = document.querySelector('.rb');
  const laufend = document.getAnimations().filter((a) => {
    const ziel = a.effect && a.effect.target;
    return ziel && story && story.contains(ziel) && a.playState === 'running';
  });
  const zeilen = [...document.querySelectorAll('.rb-folie:last-child .rb-stufe-zeile')];
  return {
    folie: document.querySelector('.rb-rahmen')?.dataset.folie || '',
    animationen: laufend.map((a) => a.animationName || a.transitionProperty || a.constructor.name),
    zeilen: zeilen.length,
    unsichtbar: zeilen.filter((z) => getComputedStyle(z).opacity !== '1').length,
  };
}"""
CSP_MELDEN = ("document.addEventListener('securitypolicyviolation', "
              "(e) => console.error(`CSP-Verstoß: ${e.violatedDirective} ${e.blockedURI}`));")
# Merkt sich jeden Text, der auf eine Leinwand geschrieben wird (nur die Story zeichnet Text, vor allem das Teilbild)
BILD_TEXTE = ("window.__bildTexte = []; (() => { const zeichne = CanvasRenderingContext2D.prototype.fillText; "
              "CanvasRenderingContext2D.prototype.fillText = function (text, ...rest) { "
              "window.__bildTexte.push(String(text)); return zeichne.call(this, text, ...rest); }; })();")
STATUS_DA = "() => (document.querySelector('.rb-teilen-status')?.textContent || '').trim() !== ''"
STATUS_UND_TEXTE = ("() => ({ status: (document.querySelector('.rb-teilen-status')?.textContent || '').trim(), "
                    "texte: window.__bildTexte || [] })")
# Was nie ins geteilte Bild darf (VERTRAG-GEMEINSCHAFT.md 5.3 Nr. 4 und 8.4)
NICHT_IM_BILD = re.compile(r"GEA|Gemeinschaft|Erzeugungsanlage|Wohnung|Netzbetreiber|Sonnenhof", re.IGNORECASE)

NODE_SKRIPT = r"""'use strict';
// Erzeugt von tests/test_story_gemeinschaft_browser.py (Temp-Ordner)
const { chromium } = require(require.resolve('playwright', { paths: [process.cwd(), __dirname] }));
const basis = process.argv[2];
const ANLAGEN = __ANLAGEN__;
const FOLIE_INFO = __FOLIE_INFO__;
const FOLIE_GEWECHSELT = __FOLIE_GEWECHSELT__;
const BEWEGUNG = __BEWEGUNG__;
const STATUS_DA = __STATUS_DA__;
const STATUS_UND_TEXTE = __STATUS_UND_TEXTE__;

// Danke-Folie: „Stufe im Bild zeigen“ einschalten (zeichnet das Bild neu) und das Bild speichern
async function teilbild(seite) {
  await seite.evaluate(() => { window.__bildTexte = []; });
  const schalter = await seite.$('.rb-schalter');
  if (schalter) await schalter.click();
  await seite.click('.rb-knopf--primaer');
  await seite.waitForFunction(STATUS_DA, null, { timeout: 30000 });
  return { schalter: !!schalter, ...(await seite.evaluate(STATUS_UND_TEXTE)) };
}

async function story(seite, anlage, { bis = 'danke' } = {}) {
  const chip = `.anlage-chip[data-anlage="${anlage}"]`;
  await seite.click(chip);
  await seite.waitForSelector(`${chip}[aria-checked="true"]`);
  await seite.waitForSelector('#solarjahr:not([hidden])');
  await seite.click('#solarjahr');
  await seite.waitForSelector('.rb[role="dialog"] .rb-rahmen[data-folie="intro"]', { timeout: 30000 });
  // erst die Ansage der ersten Folie, dann das automatische Weiterblättern anhalten (die Live-Region meldet
  // das Anhalten); bei reduzierter Bewegung ist es schon aus
  const folien = [];
  const pause = await seite.$('.rb-rahmen:not(.ohne-auto) .rb-pause');
  for (let i = 0; i < 20; i += 1) {
    const info = await seite.evaluate(FOLIE_INFO);
    folien.push(info);
    if (i === 0 && pause) await pause.click();
    if (info.id === bis || info.id === 'danke') break;
    await seite.keyboard.press('ArrowRight');
    await seite.waitForFunction(FOLIE_GEWECHSELT, info.id);
  }
  return folien;
}

async function schliessen(seite) {
  await seite.keyboard.press('Escape');
  await seite.waitForSelector('.rb', { state: 'detached' });
}

(async () => {
  let browser;
  try { browser = await chromium.launch(); } catch (e) {
    process.stdout.write(JSON.stringify({ start_fehler: String(e) }));
    return;
  }
  const ergebnis = { ereignisse: [], anlagen: {}, ruhig: null };
  const phase = { name: 'start' };
  const merke = (art, text, url = '', status = null) => ergebnis.ereignisse.push({ art, phase: phase.name, text, url, status });
  try {
    const kontext = await browser.newContext({ viewport: { width: 390, height: 844 } });
    await kontext.addInitScript({ content: __CSP_MELDEN__ });
    await kontext.addInitScript({ content: __BILD_TEXTE__ });
    const seite = await kontext.newPage();
    seite.on('console', (m) => { if (m.type() === 'error') merke('konsole', m.text(), m.location().url || ''); });
    seite.on('pageerror', (e) => merke('seitenfehler', String(e)));
    seite.on('response', (r) => { if (r.status() >= 400) merke('http', `${r.request().method()} ${r.status()}`, r.url(), r.status()); });
    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    await seite.fill('#login-benutzer', 'demo');
    await seite.fill('#login-passwort', 'demo');
    phase.name = 'angemeldet';
    await seite.click('#login-knopf');
    await seite.waitForSelector('#app:not([hidden])');
    for (const anlage of ANLAGEN) {
      phase.name = `story ${anlage}`;
      ergebnis.anlagen[anlage] = await story(seite, anlage);
      if (anlage === 'demo-3') {
        phase.name = 'teilbild demo-3';
        ergebnis.teilbild = await teilbild(seite);
      }
      await schliessen(seite);
    }
    // Reduzierte Bewegung: Stufen-Folie von demo-1 (sonst die letzte neue Folie davor)
    phase.name = 'ruhig';
    await seite.emulateMedia({ reducedMotion: 'reduce' });
    const folien = await story(seite, 'demo-1', { bis: 'stufen' });
    await seite.waitForTimeout(150);
    ergebnis.ruhig = { folien: folien.map((f) => f.id), ...(await seite.evaluate(BEWEGUNG)) };
    await schliessen(seite);
  } catch (e) {
    ergebnis.ablauf_fehler = String((e && e.stack) || e);
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(ergebnis));
})();
"""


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
def server(playwright_art, tmp_path_factory):
    """uvicorn im Demo-Modus auf einem freien Port, Daten im Temp-Ordner; liefert die Basis-URL."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    umgebung = {k: v for k, v in os.environ.items()
                if k not in ("DATENQUELLE", "ENERGIE_SECRET", "COOKIE_SECURE", "SITZUNG_TAGE", "ENERGIE_KUNDEN",
                             "ZEITZONE", "DATEN_ORDNER") and not k.startswith(("HUAWEI_", "KONTAKT_", "GEA_"))}
    umgebung.update(DATENQUELLE="demo", COOKIE_SECURE="0", ENERGIE_SECRET=secrets.token_urlsafe(48),
                    DATEN_ORDNER=str(tmp_path_factory.mktemp("story") / "daten"))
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
        ergebnis: dict = {"ereignisse": [], "anlagen": {}, "ruhig": None}
        phase = {"name": "start"}

        def merke(art: str, text: str, url: str = "", status: int | None = None) -> None:
            ergebnis["ereignisse"].append({"art": art, "phase": phase["name"], "text": text, "url": url,
                                           "status": status})

        def story(seite, anlage: str, bis: str = "danke") -> list[dict]:
            chip = f'.anlage-chip[data-anlage="{anlage}"]'
            seite.click(chip)
            seite.wait_for_selector(f'{chip}[aria-checked="true"]')
            seite.wait_for_selector("#solarjahr:not([hidden])")
            seite.click("#solarjahr")
            seite.wait_for_selector('.rb[role="dialog"] .rb-rahmen[data-folie="intro"]', timeout=30000)
            # erst die Ansage der ersten Folie, dann das automatische Weiterblättern anhalten (die Live-Region
            # meldet das Anhalten); bei reduzierter Bewegung ist es schon aus
            pause = seite.query_selector(".rb-rahmen:not(.ohne-auto) .rb-pause")
            folien = []
            for i in range(20):
                info = seite.evaluate(FOLIE_INFO)
                folien.append(info)
                if i == 0 and pause:
                    pause.click()
                if info["id"] in (bis, "danke"):
                    break
                seite.keyboard.press("ArrowRight")
                seite.wait_for_function(FOLIE_GEWECHSELT, arg=info["id"])
            return folien

        def schliessen(seite) -> None:
            seite.keyboard.press("Escape")
            seite.wait_for_selector(".rb", state="detached")

        def teilbild(seite) -> dict:
            seite.evaluate("() => { window.__bildTexte = []; }")
            schalter = seite.query_selector(".rb-schalter")
            if schalter:
                schalter.click()
            seite.click(".rb-knopf--primaer")
            seite.wait_for_function(STATUS_DA, timeout=30000)
            return {"schalter": schalter is not None, **seite.evaluate(STATUS_UND_TEXTE)}

        try:
            kontext = browser.new_context(viewport={"width": 390, "height": 844})
            kontext.add_init_script(CSP_MELDEN)
            kontext.add_init_script(BILD_TEXTE)
            seite = kontext.new_page()
            seite.on("console", lambda m: m.type == "error" and merke("konsole", m.text, m.location.get("url", "")))
            seite.on("pageerror", lambda e: merke("seitenfehler", str(e)))
            seite.on("response", lambda r: r.status >= 400 and merke(
                "http", f"{r.request.method} {r.status}", r.url, r.status))
            seite.goto(f"{basis}/")
            seite.wait_for_selector("#login:not([hidden])")
            seite.fill("#login-benutzer", "demo")
            seite.fill("#login-passwort", "demo")
            phase["name"] = "angemeldet"
            seite.click("#login-knopf")
            seite.wait_for_selector("#app:not([hidden])")
            for anlage in ANLAGEN:
                phase["name"] = f"story {anlage}"
                ergebnis["anlagen"][anlage] = story(seite, anlage)
                if anlage == "demo-3":
                    phase["name"] = "teilbild demo-3"
                    ergebnis["teilbild"] = teilbild(seite)
                schliessen(seite)
            phase["name"] = "ruhig"
            seite.emulate_media(reduced_motion="reduce")
            folien = story(seite, "demo-1", bis="stufen")
            seite.wait_for_timeout(150)
            ergebnis["ruhig"] = {"folien": [f["id"] for f in folien], **seite.evaluate(BEWEGUNG)}
            schliessen(seite)
        except Error as fehler:
            ergebnis["ablauf_fehler"] = str(fehler)
        finally:
            browser.close()
        return ergebnis


def _ablauf_node(node: str, basis: str, ordner: Path) -> dict:
    skript = ordner / "story_gemeinschaft.js"
    ersatz = {
        "__ANLAGEN__": json.dumps(list(ANLAGEN)),
        "__FOLIE_INFO__": FOLIE_INFO,
        "__FOLIE_GEWECHSELT__": FOLIE_GEWECHSELT,
        "__BEWEGUNG__": BEWEGUNG,
        "__STATUS_DA__": STATUS_DA,
        "__STATUS_UND_TEXTE__": STATUS_UND_TEXTE,
        "__CSP_MELDEN__": json.dumps(CSP_MELDEN),
        "__BILD_TEXTE__": json.dumps(BILD_TEXTE),
    }
    text = NODE_SKRIPT
    for marke, wert in ersatz.items():
        text = text.replace(marke, wert)
    skript.write_text(text, encoding="utf-8")
    lauf = subprocess.run([node, str(skript), basis], cwd=APP, capture_output=True, text=True, timeout=420)
    if lauf.returncode != 0:
        pytest.fail(f"Story-Skript abgebrochen (Exit {lauf.returncode}):\n{lauf.stderr[-3000:]}")
    return json.loads(lauf.stdout)


def _erwartet(ereignis: dict) -> bool:
    """Einzig erlaubt: 401 von GET /api/ich beim Start, bevor jemand angemeldet ist (samt Konsolenzeile)."""
    if ereignis["phase"] != "start" or not ereignis["url"].endswith("/api/ich"):
        return False
    return ereignis.get("status") == 401 or (ereignis["art"] == "konsole" and "401" in ereignis["text"])


def _ids(folien: list[dict]) -> list[str]:
    return [f["id"] for f in folien]


def _text(folien: list[dict], folie: str) -> str:
    return next((f["text"] for f in folien if f["id"] == folie), "")


def test_story_zeigt_gea_stufen_und_vergleich_ohne_fehler(playwright_art, server, tmp_path):
    art, node = playwright_art
    ergebnis = _ablauf_python(server) if art == "python" else _ablauf_node(node, server, tmp_path)
    if "start_fehler" in ergebnis:
        pytest.skip(f"Chromium startet nicht: {ergebnis['start_fehler'][:500]}")
    assert "ablauf_fehler" not in ergebnis, ergebnis["ablauf_fehler"]
    folien = ergebnis["anlagen"]
    assert set(folien) == set(ANLAGEN), folien.keys()

    for anlage, liste in folien.items():
        ids = _ids(liste)
        # Reihenfolge nach 8.4, jede Folie höchstens einmal, Schluss mit „danke“
        assert ids[0] == "intro" and ids[-1] == "danke", (anlage, ids)
        assert len(ids) == len(set(ids)) and all(i in REIHENFOLGE for i in ids), (anlage, ids)
        assert ids == sorted(ids, key=REIHENFOLGE.index), (anlage, ids)
        # Die Live-Region sagt jede Folie an
        assert all(f["live"].startswith(f"Folie {n} von {len(ids)}.") for n, f in enumerate(liste, 1)), (anlage, liste)

    # demo-3: Mehrparteienhaus mit GEA, Werte des Netzbetreibers
    drei = folien["demo-3"]
    assert "gea" in _ids(drei), _ids(drei)
    gea = _text(drei, "gea")
    assert "Gemeinsam im Haus" in gea and "Werte des Netzbetreibers" in gea, gea
    assert re.search(r"Sonnenstrom gingen \d{4} an \d+ Wohnung(en)? im Haus\.", gea), gea

    # demo-3: Das geteilte Bild (mit „Stufe im Bild zeigen“) enthält weder GEA-Zahlen noch -Hinweise
    bild = ergebnis.get("teilbild") or {}
    assert bild.get("status") == "Bild gespeichert.", bild.get("status")
    bildtext = "\n".join(bild.get("texte", []))
    assert "geschätzt" in bildtext.lower() and "fix-pv.com" in bildtext, bildtext[:2000]
    if bild.get("schalter"):
        assert re.search(r"Bronze|Silber|Gold|Platin|Diamant", bildtext), bildtext[:2000]
    assert not NICHT_IM_BILD.search(bildtext), NICHT_IM_BILD.findall(bildtext)

    # demo-1: Stufen und das Band „Top 20 %“
    eins = folien["demo-1"]
    assert "stufen" in _ids(eins) and "vergleich" in _ids(eins), _ids(eins)
    stufen = _text(eins, "stufen")
    assert "Ihre Stufen" in stufen and re.search(r"(Bronze|Silber|Gold|Platin|Diamant)", stufen), stufen
    assert "Top 20 %" in _text(eins, "vergleich"), _text(eins, "vergleich")
    assert "gea" not in _ids(eins), _ids(eins)

    # demo-2: ohne GEA-Folie
    assert "gea" not in _ids(folien["demo-2"]), _ids(folien["demo-2"])

    # Reduzierte Bewegung: auf der Stufen-Folie läuft nichts, alle Zeilen sind sofort sichtbar
    ruhig = ergebnis["ruhig"]
    assert ruhig and ruhig["folie"] == "stufen", ruhig
    assert ruhig["animationen"] == [], ruhig
    assert ruhig["zeilen"] >= 1 and ruhig["unsichtbar"] == 0, ruhig

    unerwartet = [e for e in ergebnis["ereignisse"] if not _erwartet(e)]
    assert unerwartet == [], json.dumps(unerwartet, ensure_ascii=False, indent=1)


def _funktion(text: str, kopf: str) -> str:
    """Quelltext einer JS-Funktion ab `kopf` bis zur passenden schließenden Klammer."""
    beginn = text.index(kopf)
    tiefe, i = 0, text.index("{", beginn)
    while True:
        if text[i] == "{":
            tiefe += 1
        elif text[i] == "}":
            tiefe -= 1
            if tiefe == 0:
                return text[beginn:i + 1]
        i += 1


def test_teilbild_nutzt_kein_gea():
    """GEA-Zahlen kommen nie ins geteilte Bild (VERTRAG-GEMEINSCHAFT.md 8.4, recherche-gea 5)."""
    text = RUECKBLICK_JS.read_text(encoding="utf-8")
    teilbild = _funktion(text, "async function zeichneTeilbild(")
    assert teilbild.count("\n") > 50, "zeichneTeilbild nicht vollständig gefunden"
    assert not re.search(r"gea", teilbild, re.IGNORECASE), "zeichneTeilbild nutzt gea"
    # Die Sätze der Annahmen zur GEA (Preis, Rechenweg) bleiben in der App
    assert "ohneHausSatz(" in teilbild, "Annahmen im Teilbild ohne Filter für die GEA-Sätze"
    # Auch die Stufen-Zeile des Bilds kommt ohne GEA und Gemeinschaft aus
    for name in ("function zeichneStufenZeile(", "function stufeFuersBild("):
        teil = _funktion(text, name)
        assert not re.search(r"\bgea\b|\.gea\b", teil), name
