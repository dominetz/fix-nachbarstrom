"""Wallbox-Ansicht und Navigation im echten Browser (VERTRAG-GEMEINSCHAFT.md 8.1, 8.5, 10 – F3).

Startet uvicorn im Demo-Modus auf einem freien Port (DATEN_ORDNER im Temp-Ordner, nichts im Repo), öffnet die App
mit `#einladung/<code>` noch vor der Anmeldung, meldet sich mit demo/demo an und prüft:
- der Einladungs-Anker wird gemerkt, durch `#live` ersetzt und nach der Anmeldung an freunde.js übergeben
  (genau eine Prüfung mit dem Code); angemeldet geht ein neuer Anker sofort weiter,
- der Tab „Wallbox“ erscheint nur bei demo-1 (Ladestation), nicht bei demo-2 und demo-3,
- die Markierung sitzt mit 5 und mit 4 Tabs unter dem aktiven Tab (--tab-anzahl, --tab-index); auf 320 px mit
  5 Tabs sitzt sie am Tab selbst,
- mehrere Änderungen gehen erst mit „Übernehmen“ als genau ein PUT hinaus, das Kontingent sinkt um 1; ohne
  „Übernehmen“ (Ansicht oder Anlage gewechselt) geht kein PUT hinaus, der Entwurf verfällt,
- `#wallbox` bei einer Anlage ohne Ladestation führt zu `#live`,
- keine Konsolenfehler, keine CSP-Verstöße, keine Antworten >= 400 (außer der 401 von /api/ich beim Start).
Die Prüfung des Einladungscodes beantwortet der Test selbst (es gibt nur einen Demo-Zugang); alles andere
kommt vom Demo-Server.

Playwright: nur der Node-Weg (require('playwright')); das Skript entsteht zur Laufzeit im Temp-Ordner. Fehlt Node
oder das Modul oder startet Chromium nicht, wird übersprungen.  Nur die Browser-Tests:  pytest -m browser
"""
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

APP = Path(__file__).resolve().parent.parent
CODE_VOR = "AbCdEfGhIjKlMnOpQrStUv_-"     # Muster ^[A-Za-z0-9_-]{24}$ (8.1)
CODE_NACH = "ZyXwVuTsRqPoNmLkJiHgFe-_"
EINLADUNG = "fixpv.einladung"
AENDERUNG = {"modus": "sonne_netz", "min_leistung_kw": 2.0, "max_leistung_kw": 7.4, "zeitplan_beginn": None,
             "zeitplan_ende": None, "ziel_kwh": 30}

NODE_SKRIPT = r"""
const { createRequire } = require('module');
let playwright;
try { playwright = createRequire(`${process.cwd()}/`)('playwright'); } catch { playwright = require('playwright'); }
const BASIS = process.argv[2];
const CODE_VOR = __CODE_VOR__;
const CODE_NACH = __CODE_NACH__;
const EINLADUNG = __EINLADUNG__;
const PFAD = '/api/anlagen/demo-1/wallbox';

// Tab-Leiste: sichtbare Tabs, Custom Properties und Lage der Markierung zum aktiven Tab
const TABS_INFO = () => {
  const innen = document.querySelector('.tabs-innen');
  const stil = getComputedStyle(innen);
  const sichtbar = [...innen.querySelectorAll('.tab')].filter((t) => !t.hidden);
  const aktiv = innen.querySelector('.tab[aria-current="page"]');
  const ind = innen.querySelector('.tab-indikator');
  const strich = ind && ind.firstElementChild;
  const mitte = (r) => r.left + r.width / 2;
  const zeigt = !!ind && getComputedStyle(ind).display !== 'none';
  const marke = aktiv ? getComputedStyle(aktiv, '::before') : null;
  return {
    tabs: sichtbar.map((t) => t.dataset.ansicht),
    wallbox_tab: !document.querySelector('#tab-wallbox').hidden,
    anzahl: stil.getPropertyValue('--tab-anzahl').trim(),
    data_tabs: innen.dataset.tabs || '',
    index: stil.getPropertyValue('--tab-index').trim(),
    aktiv: aktiv ? aktiv.dataset.ansicht : '',
    stelle: sichtbar.indexOf(aktiv),
    indikator: zeigt,
    versatz: zeigt && aktiv && strich ? Math.round(Math.abs(mitte(aktiv.getBoundingClientRect()) - mitte(strich.getBoundingClientRect())) * 10) / 10 : null,
    indikator_breite: zeigt ? Math.round(ind.getBoundingClientRect().width) : 0,
    tab_breite: aktiv ? Math.round(aktiv.getBoundingClientRect().width) : 0,
    marke: marke && marke.content !== 'none' && marke.content !== 'normal' ? Math.round(parseFloat(marke.width) || 0) : 0,
    hash: location.hash,
  };
};

(async () => {
  let browser;
  try {
    browser = await playwright.chromium.launch();
  } catch (e) {
    console.log(JSON.stringify({ start_fehler: String(e) }));
    return;
  }
  const r = { ereignisse: [], csp: [], einladung: {}, tabs: {}, wallbox: {}, ohne_ladestation: {} };
  const phase = { name: 'start' };
  const merke = (art, text, url = '', status = null) => r.ereignisse.push({ art, phase: phase.name, text, url, status });
  try {
    const kontext = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'de-AT',
      timezoneId: 'Europe/Vienna', reducedMotion: 'reduce' });
    await kontext.exposeBinding('__cspMelden', (_quelle, text) => { r.csp.push(`${phase.name}: ${text}`); });
    await kontext.addInitScript(() => {
      document.addEventListener('securitypolicyviolation', (e) => window.__cspMelden(`${e.violatedDirective} ${e.blockedURI}`));
    });
    const seite = await kontext.newPage();
    seite.on('console', (m) => { if (m.type() === 'error') merke('konsole', m.text(), (m.location() || {}).url || ''); });
    seite.on('pageerror', (e) => merke('seitenfehler', String(e)));
    seite.on('response', (a) => { if (a.status() >= 400) merke('http', `${a.request().method()} ${a.status()}`, a.url(), a.status()); });
    const befehle = [];
    seite.on('request', (q) => {
      const pfad = new URL(q.url()).pathname;
      if (q.method() !== 'GET' && pfad.startsWith(PFAD)) befehle.push({ methode: q.method(), pfad, phase: phase.name, body: q.postData() || '' });
    });
    // Einladungscode prüfen: Antwort vom Test (Vorschau wie 4.x), Anfragen mitschreiben
    const pruefungen = [];
    await seite.route((u) => u.pathname === '/api/freunde/einladung/pruefen', async (route) => {
      let code = null;
      try { code = (route.request().postDataJSON() || {}).code ?? null; } catch { code = null; }
      pruefungen.push({ code, phase: phase.name });
      await route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ von_anzeigename: 'Familie Berger', ablauf: new Date(Date.now() + 6 * 864e5).toISOString() }) });
    });

    const zustand = () => seite.evaluate((k) => ({ hash: location.hash, gemerkt: sessionStorage.getItem(k) }), EINLADUNG);
    // Blatt „Einladung von …“ aus freunde.js: warten, bis es offen ist, und seinen Text liefern
    const blattText = async () => {
      const offen = await seite.waitForFunction(() => {
        const d = [...document.querySelectorAll('dialog[open]')].find((x) => /Einladung/.test(x.textContent));
        return d ? d.textContent.replace(/\s+/g, ' ').trim() : false;
      }, null, { timeout: 15000 });
      return offen.jsonValue();
    };
    const blattZu = async () => {
      await seite.keyboard.press('Escape');
      await seite.waitForFunction(() => !document.querySelector('dialog[open]'), null, { timeout: 10000 });
    };
    const zurAnlage = async (id) => {
      const chip = `.anlage-chip[data-anlage="${id}"]`;
      if ((await seite.getAttribute(chip, 'aria-checked')) !== 'true') {
        await seite.click(chip);
        await seite.waitForSelector(`${chip}[aria-checked="true"]`);
      }
    };
    const ansicht = async (name) => {
      await seite.click(`.tab[data-ansicht="${name}"]`);
      await seite.waitForSelector(`#ansicht-${name}:not([hidden])`);
    };
    const wallboxAuf = async () => {
      const [antwort] = await Promise.all([
        seite.waitForResponse((a) => a.request().method() === 'GET' && new URL(a.url()).pathname === PFAD),
        ansicht('wallbox'),
      ]);
      await seite.waitForSelector('#wallbox-inhalt .wb-laden .wb-uebernehmen');
      return antwort.json();
    };
    const aendern = async () => {
      await seite.getByRole('radio', { name: 'Sonne und Netz' }).check();
      await seite.getByLabel('Mindestleistung', { exact: true }).selectOption('2.0');
      await seite.getByLabel('Höchstleistung', { exact: true }).selectOption('7.4');
      await seite.getByRole('switch', { name: 'Ladeenergie begrenzen' }).check();
      await seite.getByLabel('Zielenergie', { exact: true }).selectOption('30');
    };
    const gewaehlt = () => seite.evaluate(() => (document.querySelector('.wb-modus input:checked') || {}).value || '');

    // 1. Einladung vor der Anmeldung
    phase.name = 'start';
    await seite.goto(`${BASIS}/#einladung/${CODE_VOR}`);
    await seite.waitForSelector('#login:not([hidden])');
    r.einladung.vor_anmeldung = await zustand();
    await seite.fill('#login-benutzer', 'demo');
    await seite.fill('#login-passwort', 'demo');
    phase.name = 'angemeldet';
    await seite.click('#login-knopf');
    await seite.waitForSelector('#app:not([hidden])');
    const blattNach = await blattText();   // erst das Blatt, dann der Stand
    r.einladung.nach_anmeldung = { ...(await zustand()), pruefungen: pruefungen.slice(), blatt: blattNach };
    await blattZu();

    // 2. Einladung, schon angemeldet
    phase.name = 'einladung';
    await seite.evaluate((c) => { location.hash = `#einladung/${c}`; }, CODE_NACH);
    const blattAnge = await blattText();   // erst das Blatt, dann der Stand
    r.einladung.angemeldet = { ...(await zustand()), pruefungen: pruefungen.slice(), blatt: blattAnge };
    await blattZu();

    // 3. Tab-Leiste mit 5 Tabs (demo-1)
    phase.name = 'tabs';
    await zurAnlage('demo-1');
    r.tabs.fuenf = {};
    for (const name of ['live', 'wallbox', 'meldungen']) {
      if (name === 'wallbox') await wallboxAuf(); else await ansicht(name);
      r.tabs.fuenf[name] = await seite.evaluate(TABS_INFO);
    }
    await seite.setViewportSize({ width: 320, height: 700 });
    r.tabs.fuenf_schmal = await seite.evaluate(TABS_INFO);
    await seite.setViewportSize({ width: 390, height: 844 });

    // 4. Wallbox: Änderungen ohne „Übernehmen“, dann mit „Übernehmen“
    phase.name = 'wallbox';
    const vorher = await wallboxAuf();
    await aendern();
    await seite.waitForTimeout(800);
    r.wallbox.vorher = { modus: vorher.einstellungen?.modus, rest: vorher.kontingent?.rest };
    r.wallbox.befehle_nach_aenderungen = befehle.length;
    r.wallbox.knopf_bereit = await seite.getAttribute('.wb-uebernehmen', 'aria-disabled');
    await ansicht('live');
    await seite.waitForTimeout(300);
    const zurueck = await wallboxAuf();
    r.wallbox.nach_verlassen = { befehle: befehle.length, server_modus: zurueck.einstellungen?.modus, gewaehlt: await gewaehlt() };

    await aendern();
    const antwortPut = seite.waitForResponse((a) => a.request().method() === 'PUT' && new URL(a.url()).pathname === `${PFAD}/einstellungen`);
    await seite.dblclick('.wb-uebernehmen');
    const put = await antwortPut;
    const putJson = await put.json();
    await seite.waitForSelector('.wb-meldung[data-art="ok"]');
    await seite.waitForTimeout(800);
    await seite.click('.wb-uebernehmen', { force: true });   // nichts geändert: sendet nicht
    await seite.waitForTimeout(500);
    r.wallbox.put = {
      status: put.status(),
      geaendert: putJson.geaendert,
      rest: putJson.status?.kontingent?.rest,
      modus: putJson.status?.einstellungen?.modus,
      meldung: ((await seite.textContent('.wb-meldung')) || '').trim(),
      kontingent: ((await seite.textContent('.wb-kontingent-zeile')) || '').replace(/\s+/g, ' ').trim(),
      knopf: await seite.getAttribute('.wb-uebernehmen', 'aria-disabled'),
    };
    r.wallbox.befehle = befehle.slice();

    // 5. Anlage ohne Ladestation: Entwurf verfällt, #live, 4 Tabs
    phase.name = 'ohne_ladestation';
    await seite.getByRole('radio', { name: 'Sonnenstrom' }).check();
    await zurAnlage('demo-2');
    await seite.waitForFunction(() => location.hash === '#live' && !document.querySelector('#ansicht-live').hidden);
    r.ohne_ladestation.wechsel = { hash: await seite.evaluate(() => location.hash), befehle: befehle.length };
    r.tabs.vier = { live: await seite.evaluate(TABS_INFO) };
    await ansicht('meldungen');
    r.tabs.vier.meldungen = await seite.evaluate(TABS_INFO);
    await seite.setViewportSize({ width: 320, height: 700 });
    r.tabs.vier_schmal = await seite.evaluate(TABS_INFO);
    await seite.setViewportSize({ width: 390, height: 844 });

    await seite.evaluate(() => { location.hash = '#wallbox'; });
    await seite.waitForFunction(() => location.hash === '#live' && !document.querySelector('#ansicht-live').hidden);
    r.ohne_ladestation.anker = await seite.evaluate(() => ({ hash: location.hash, wallbox: !document.querySelector('#ansicht-wallbox').hidden }));
    await seite.goto(`${BASIS}/#wallbox`);
    await seite.waitForSelector('#app:not([hidden])');
    await seite.waitForFunction(() => location.hash === '#live' && !document.querySelector('#ansicht-live').hidden);
    r.ohne_ladestation.neu_geladen = await seite.evaluate(() => ({ hash: location.hash, wallbox: !document.querySelector('#ansicht-wallbox').hidden,
      anlage: document.querySelector('.anlage-chip[aria-checked="true"]')?.dataset.anlage || '' }));
    await zurAnlage('demo-3');
    await seite.waitForTimeout(300);
    r.tabs.demo3 = await seite.evaluate(TABS_INFO);
    r.wallbox.befehle_ende = befehle.length;
  } catch (e) {
    r.ablauf_fehler = `${phase.name}: ${e && e.stack ? e.stack : e}`;
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify(r));
})();
"""


def _node() -> str:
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
    return node


@pytest.fixture(scope="module")
def node() -> str:
    return _node()


@pytest.fixture(scope="module")
def server(node, tmp_path_factory):
    """uvicorn im Demo-Modus auf einem freien Port, Daten im Temp-Ordner; liefert die Basis-URL."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    umgebung = {k: v for k, v in os.environ.items()
                if k not in ("DATENQUELLE", "ENERGIE_SECRET", "COOKIE_SECURE", "SITZUNG_TAGE", "ENERGIE_KUNDEN",
                             "ZEITZONE", "DATEN_ORDNER") and not k.startswith(("HUAWEI_", "KONTAKT_", "GEA_"))}
    umgebung.update(DATENQUELLE="demo", COOKIE_SECURE="0", ENERGIE_SECRET=secrets.token_urlsafe(48),
                    DATEN_ORDNER=str(tmp_path_factory.mktemp("wallbox") / "daten"))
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


@pytest.fixture(scope="module")
def ergebnis(node, server, tmp_path_factory) -> dict:
    skript = tmp_path_factory.mktemp("wallbox_skript") / "wallbox_browser.js"
    text = NODE_SKRIPT
    for marke, wert in {"__CODE_VOR__": CODE_VOR, "__CODE_NACH__": CODE_NACH, "__EINLADUNG__": EINLADUNG}.items():
        text = text.replace(marke, json.dumps(wert))
    skript.write_text(text, encoding="utf-8")
    lauf = subprocess.run([node, str(skript), server], cwd=APP, capture_output=True, text=True, timeout=300)
    if lauf.returncode != 0:
        pytest.fail(f"Wallbox-Skript abgebrochen (Exit {lauf.returncode}):\n{lauf.stderr[-3000:]}")
    daten = json.loads(lauf.stdout)
    if "start_fehler" in daten:
        pytest.skip(f"Chromium startet nicht: {daten['start_fehler'][:500]}")
    assert "ablauf_fehler" not in daten, daten["ablauf_fehler"]
    return daten


def _erwartet(ereignis: dict) -> bool:
    """Einzig erlaubt: 401 von GET /api/ich beim Start, bevor jemand angemeldet ist (samt Konsolenzeile)."""
    if ereignis["phase"] != "start" or not ereignis["url"].endswith("/api/ich"):
        return False
    return ereignis.get("status") == 401 or (ereignis["art"] == "konsole" and "401" in ereignis["text"])


def test_ohne_konsolenfehler_csp_verstoesse_und_fehlerantworten(ergebnis):
    unerwartet = [e for e in ergebnis["ereignisse"] if not _erwartet(e)]
    assert unerwartet == [], unerwartet
    assert ergebnis["csp"] == []


def test_einladung_vor_der_anmeldung_gemerkt_und_danach_an_freunde_uebergeben(ergebnis):
    vor = ergebnis["einladung"]["vor_anmeldung"]
    assert vor == {"hash": "#live", "gemerkt": CODE_VOR}          # Anker ersetzt, Code nur in sessionStorage
    nach = ergebnis["einladung"]["nach_anmeldung"]
    assert nach["pruefungen"] == [{"code": CODE_VOR, "phase": "angemeldet"}]
    assert nach["hash"] == "#live" and nach["gemerkt"] is None
    assert "Einladung von Familie Berger" in nach["blatt"]


def test_einladung_nach_der_anmeldung_sofort_an_freunde(ergebnis):
    angemeldet = ergebnis["einladung"]["angemeldet"]
    assert angemeldet["pruefungen"][1:] == [{"code": CODE_NACH, "phase": "einladung"}]
    assert angemeldet["hash"] == "#live" and angemeldet["gemerkt"] is None
    assert "Einladung von Familie Berger" in angemeldet["blatt"]


def test_wallbox_tab_nur_bei_ladestation(ergebnis):
    tabs = ergebnis["tabs"]
    assert tabs["fuenf"]["live"]["tabs"] == ["live", "heute", "monat", "wallbox", "meldungen"]
    assert tabs["fuenf"]["live"]["wallbox_tab"] is True
    for ohne in (tabs["vier"]["live"], tabs["demo3"]):
        assert ohne["tabs"] == ["live", "heute", "monat", "meldungen"] and ohne["wallbox_tab"] is False, ohne


def test_indikator_mit_fuenf_und_vier_tabs(ergebnis):
    tabs = ergebnis["tabs"]
    faelle = [(tabs["fuenf"][name], "5", stelle) for name, stelle in (("live", 0), ("wallbox", 3), ("meldungen", 4))]
    faelle += [(tabs["vier"]["live"], "4", 0), (tabs["vier"]["meldungen"], "4", 3), (tabs["vier_schmal"], "4", 3)]
    for info, anzahl, stelle in faelle:
        assert (info["anzahl"], info["data_tabs"], info["index"], info["stelle"]) == (anzahl, anzahl, str(stelle), stelle), info
        assert info["indikator"] is True and info["versatz"] is not None and info["versatz"] <= 1.5, info
    for name in ("live", "wallbox", "meldungen"):
        info = tabs["fuenf"][name]
        assert abs(info["indikator_breite"] - info["tab_breite"]) <= 2, info   # gleich breite Spalten bei 390 px
    # 320 px mit 5 Tabs: Spalten nach Wortbreite, die Markierung sitzt am aktiven Tab selbst
    schmal = tabs["fuenf_schmal"]
    assert schmal["anzahl"] == "5" and schmal["aktiv"] == "meldungen", schmal
    assert schmal["indikator"] is False and schmal["marke"] == 24, schmal


def test_wallbox_anker_ohne_ladestation_fuehrt_zu_live(ergebnis):
    ohne = ergebnis["ohne_ladestation"]
    assert ohne["wechsel"]["hash"] == "#live"                     # aus der Wallbox-Ansicht zu demo-2
    assert ohne["anker"] == {"hash": "#live", "wallbox": False}
    assert ohne["neu_geladen"] == {"hash": "#live", "wallbox": False, "anlage": "demo-2"}


def test_kein_put_ohne_uebernehmen(ergebnis):
    wallbox = ergebnis["wallbox"]
    assert wallbox["befehle_nach_aenderungen"] == 0
    assert wallbox["knopf_bereit"] == "false"                    # Entwurf liegt vor, nichts gesendet
    verlassen = wallbox["nach_verlassen"]
    assert verlassen["befehle"] == 0
    assert verlassen["gewaehlt"] == verlassen["server_modus"] == wallbox["vorher"]["modus"]   # Entwurf verworfen
    assert ergebnis["ohne_ladestation"]["wechsel"]["befehle"] == 1    # Anlagenwechsel mit Entwurf: kein weiterer
    assert wallbox["befehle_ende"] == 1


def test_mehrere_aenderungen_ein_put_kontingent_minus_eins(ergebnis):
    wallbox = ergebnis["wallbox"]
    assert [(b["methode"], b["pfad"]) for b in wallbox["befehle"]] == [("PUT", "/api/anlagen/demo-1/wallbox/einstellungen")]
    assert json.loads(wallbox["befehle"][0]["body"]) == AENDERUNG
    put = wallbox["put"]
    assert (put["status"], put["geaendert"], put["modus"]) == (200, True, "sonne_netz"), put
    vorher = wallbox["vorher"]["rest"]
    assert isinstance(vorher, int) and vorher > 1 and put["rest"] == vorher - 1, (vorher, put)
    assert put["meldung"] == "Übernommen."
    assert put["kontingent"] == f"Heute noch {vorher - 1} Änderungen möglich."
    assert put["knopf"] == "true"                                 # nichts mehr offen
