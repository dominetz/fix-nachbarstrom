"""Einblicke mit Stufen, Freunden, SmartAssistant und GEA im echten Browser (VERTRAG-GEMEINSCHAFT.md 8.3, 10).

Startet uvicorn im Demo-Modus auf einem freien Port (DATEN_ORDNER im Temp-Ordner, nichts im Repo) mit der
Uhr auf dem 21.12.2026, 14:30 (Erwartungen aus 9.1), meldet sich mit demo/demo an und prüft in einem Lauf:
- Stufen-Karte: demo-1 mit 6, demo-2 mit 5 Zeilen; aria-label der Marke („Stufe Gold, 3 von 5“);
- Detail per Tastatur: Tab auf die erste Zeile, Enter öffnet das Blatt, Escape schließt, Fokus zurück;
- Freunde: 4 Beispiel-Freunde, Marken im Raster mit role="img" und aria-label;
- Einladen ohne navigator.share: genau ein POST, Link-Feld mit #einladung/<code>, danach 1 offene Einladung;
- Einstellungen speichern (Doppelklick auf „Speichern“): genau ein PUT, der Server hat den neuen Namen;
- SmartAssistant demo-2: Frage mit drei Antworten, „Mit Strom“ zeigt Euro und bleibt nach dem Neuladen
  gemerkt; „Nicht mehr zeigen“ blendet die Karte aus, auch nach dem Neuladen;
- GEA-Karte demo-3 mit „Werte des Netzbetreibers“ und „Daten bis“;
- 320 px ohne waagrechtes Scrollen (demo-1, demo-2, demo-3);
- keine Konsolenfehler, keine CSP-Verstöße, keine Antworten >= 400 (außer der 401 von /api/ich beim Start),
  keine Anfragen an fremde Adressen.

Playwright über Node (require('playwright')); Startskript und Browser-Skript entstehen zur Laufzeit im
Temp-Ordner. Fehlen Node oder das Modul oder startet Chromium nicht, wird übersprungen.
"""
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
ZEIT = "2026-12-21T14:30:00"          # Erwartungen am 21.12.2026 (VERTRAG-GEMEINSCHAFT.md 9.1)
KATEGORIEN = ("unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft", "lebensleistung", "solar_laden")
MARKE_LABEL = re.compile(r"^(Stufe (Bronze|Silber|Gold|Platin|Diamant)(, vorläufig)?, [1-5] von 5|Noch keine Stufe)$")

# Startet uvicorn mit verschobener Uhr (config.jetzt vor dem Import der App ersetzen)
START = r"""
import sys
from datetime import datetime
sys.path.insert(0, __APP__)
import energie.config as config
ziel = datetime.fromisoformat(__ZEIT__).replace(tzinfo=config.ZEITZONE)
versatz = ziel - datetime.now(config.ZEITZONE)
config.jetzt = lambda: datetime.now(config.ZEITZONE) + versatz
import uvicorn
uvicorn.run("energie.main:app", host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
"""

NODE_SKRIPT = r"""'use strict';
// Erzeugt von tests/test_einblicke_gemeinschaft_browser.py (Temp-Ordner)
const { chromium } = require(require.resolve('playwright', { paths: [process.cwd(), __dirname] }));
const basis = process.argv[2];

const ergebnis = { ereignisse: [], fremd: [], anfragen: { put: 0, post: 0 }, schritte: {}, fehler: {} };
const phase = { name: 'start' };
const merke = (art, text, url = '', status = null) => ergebnis.ereignisse.push({ art, phase: phase.name, text, url, status });

// Erst kommen die Einblicke, die Freunde laden nach; danach ist die Karte ruhig
async function anlage(seite, id) {
  const chip = `.anlage-chip[data-anlage="${id}"]`;
  await seite.waitForSelector(chip, { timeout: 60000 });
  if ((await seite.getAttribute(chip, 'aria-checked')) !== 'true') {
    await seite.evaluate(() => document.querySelector('#einblicke .eb')?.setAttribute('data-test-alt', ''));
    await seite.click(chip);
    await seite.waitForSelector(`${chip}[aria-checked="true"]`);
  }
  await seite.waitForSelector('#einblicke .eb:not([data-test-alt])', { timeout: 120000 });
  await seite.waitForSelector('#einblicke .fr .fr-knoepfe', { timeout: 60000 });
  await seite.waitForTimeout(300);
}

const stufen = (seite) => seite.evaluate(() => [...document.querySelectorAll('#einblicke .eb-stufen-karte .eb-stufe')]
  .map((z) => ({
    kategorie: z.dataset.kategorie || '',
    text: z.textContent.replace(/\s+/g, ' ').trim(),
    label: z.querySelector('.stufenmarke')?.getAttribute('aria-label') || '',
    rolle: z.querySelector('.stufenmarke')?.getAttribute('role') || '',
  })));

const fokus = (seite) => seite.evaluate(() => {
  const a = document.activeElement;
  return { klasse: String(a?.className || ''), kategorie: a?.dataset?.kategorie || '', imBlatt: !!a?.closest('dialog') };
});

const quer = (seite) => seite.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// Jeder Schritt für sich: ein Fehler wird gemerkt, die folgenden Schritte laufen trotzdem
async function schritt(seite, name, fn) {
  phase.name = name;
  try {
    ergebnis.schritte[name] = await fn();
  } catch (e) {
    ergebnis.fehler[name] = String((e && e.message) || e).split('\n').slice(0, 6).join('\n');
    // offene Blätter schließen, damit der nächste Schritt frei beginnt
    await seite.keyboard.press('Escape').catch(() => {});
    await seite.waitForTimeout(300).catch(() => {});
  }
}

(async () => {
  let browser;
  try { browser = await chromium.launch(); } catch (e) {
    process.stdout.write(JSON.stringify({ start_fehler: String(e) }));
    return;
  }
  try {
    const kontext = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce' });
    await kontext.addInitScript({ content: "document.addEventListener('securitypolicyviolation', (e) => console.error(`CSP-Verstoß: ${e.violatedDirective} ${e.blockedURI}`));" });
    // Wie ein Gerät ohne Teilen-Menü: das Link-Feld muss erscheinen
    await kontext.addInitScript({ content: "try { delete Navigator.prototype.share; } catch (e) {} try { Object.defineProperty(navigator, 'share', { value: undefined, configurable: true }); } catch (e) {}" });
    const seite = await kontext.newPage();
    const herkunft = new URL(basis).origin;
    seite.on('console', (m) => { if (m.type() === 'error') merke('konsole', m.text(), m.location().url || ''); });
    seite.on('pageerror', (e) => merke('seitenfehler', String(e)));
    seite.on('response', (r) => { if (r.status() >= 400) merke('http', `${r.request().method()} ${r.status()}`, r.url(), r.status()); });
    seite.on('request', (r) => {
      const url = r.url();
      if (/^https?:/.test(url) && new URL(url).origin !== herkunft) ergebnis.fremd.push(url);
      const pfad = /^https?:/.test(url) ? new URL(url).pathname : '';
      if (r.method() === 'PUT' && pfad === '/api/einstellungen') ergebnis.anfragen.put += 1;
      if (r.method() === 'POST' && pfad === '/api/freunde/einladungen') ergebnis.anfragen.post += 1;
    });

    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    await seite.fill('#login-benutzer', 'demo');
    await seite.fill('#login-passwort', 'demo');
    phase.name = 'angemeldet';
    await seite.click('#login-knopf');
    await seite.waitForSelector('#app:not([hidden])');

    // ------------------------------------------------------------------ demo-1: Stufen, Tastatur, Freunde
    await schritt(seite, 'stufen1', async () => {
      await anlage(seite, 'demo-1');
      await seite.waitForSelector('#einblicke .eb-stufen-karte .eb-stufe', { timeout: 60000 });
      return stufen(seite);
    });

    await schritt(seite, 'tastatur', async () => {
      // Startpunkt der Tab-Reihenfolge: die Augenbraue der Karte (nicht fokussierbar), dann Tab auf die erste Zeile
      await seite.click('#einblicke .eb-stufen-karte .eb-augenbraue', { timeout: 10000 });
      await seite.keyboard.press('Tab');
      const vorher = await fokus(seite);
      await seite.keyboard.press('Enter');
      await seite.waitForSelector('dialog.eb-stufen-blatt[open]', { timeout: 10000 });
      await seite.waitForTimeout(200);
      const blatt = await seite.evaluate(() => {
        const d = document.querySelector('dialog.eb-stufen-blatt[open]');
        return {
          titel: d?.querySelector('.eb-blatt-titel')?.textContent.trim() || '',
          modal: d?.matches(':modal') || false,
          abschnitte: [...(d?.querySelectorAll('.eb-sd-titel') || [])].map((x) => x.textContent.trim()),
          fokusDrin: !!d && d.contains(document.activeElement),
        };
      });
      await seite.keyboard.press('Escape');
      await seite.waitForFunction(() => !document.querySelector('dialog.eb-stufen-blatt[open]'), null, { timeout: 10000 });
      await seite.waitForTimeout(250);
      return { vorher, blatt, nachher: await fokus(seite) };
    });

    await schritt(seite, 'freunde', async () => {
      await anlage(seite, 'demo-1');
      return seite.evaluate(() => {
        const karte = document.querySelector('#einblicke .fr');
        return {
          namen: [...karte.querySelectorAll('.fr-freund .fr-name')].map((x) => x.textContent.trim()),
          beispiel: karte.querySelectorAll('.fr-freund .fr-beispiel').length,
          marken: [...karte.querySelectorAll('.fr-raster .stufenmarke')].map((m) => ({
            rolle: m.getAttribute('role') || '', label: m.getAttribute('aria-label') || '', versteckt: m.getAttribute('aria-hidden') || '',
          })),
        };
      });
    });

    await schritt(seite, 'einladen', async () => {
      const postVorher = ergebnis.anfragen.post;
      await seite.click('#einblicke .fr [data-fr-fokus="einladen"]');
      await seite.waitForSelector('dialog.fr-blatt-einladen[open]');
      await seite.waitForFunction(() => /#einladung\//.test(document.querySelector('dialog.fr-blatt-einladen .fr-link-feld')?.value || ''), null, { timeout: 30000 });
      const einladen = await seite.evaluate(() => {
        const d = document.querySelector('dialog.fr-blatt-einladen[open]');
        const feld = d.querySelector('.fr-link-feld');
        return {
          teilenDa: typeof navigator.share === 'function',
          teilenKnopf: !!d.querySelector('.fr-teilen'),
          link: feld.value,
          feldSichtbar: !!feld.offsetParent,
          kopierenAktiv: !d.querySelector('.fr-kopieren')?.disabled,
          text: d.textContent.replace(/\s+/g, ' ').trim(),
        };
      });
      await seite.keyboard.press('Escape');
      await seite.waitForFunction(() => !document.querySelector('dialog.fr-blatt-einladen[open]'));
      await seite.waitForTimeout(250);
      einladen.posts = ergebnis.anfragen.post - postVorher;
      einladen.offen = await seite.evaluate(() => document.querySelectorAll('#einblicke .fr .fr-einladung').length);
      einladen.fokus = await seite.evaluate(() => document.activeElement?.dataset?.frFokus || '');
      return einladen;
    });

    await schritt(seite, 'einstellungen', async () => {
      await seite.click('#einblicke .fr [data-fr-fokus="einstellungen"]');
      await seite.waitForSelector('dialog.fr-blatt-einstellungen[open] .fr-formular:not([aria-busy])');
      await seite.fill('dialog.fr-blatt-einstellungen input[name="anzeigename"]', 'Familie Testlauf');
      const putVorher = ergebnis.anfragen.put;
      // Doppelklick: trotzdem genau ein PUT
      await seite.click('dialog.fr-blatt-einstellungen button[type="submit"]', { clickCount: 2 });
      await seite.waitForFunction(() => !document.querySelector('dialog.fr-blatt-einstellungen[open]'), null, { timeout: 30000 });
      await seite.waitForTimeout(600);
      return {
        puts: ergebnis.anfragen.put - putVorher,
        server: await seite.evaluate(async () => (await fetch('/api/einstellungen', { credentials: 'same-origin' })).json()),
      };
    });

    // ------------------------------------------------------------------ demo-2: Stufen, SmartAssistant mit Merker
    await schritt(seite, 'stufen2', async () => {
      await anlage(seite, 'demo-2');
      await seite.waitForSelector('#einblicke .eb-stufen-karte .eb-stufe', { timeout: 60000 });
      return stufen(seite);
    });

    await schritt(seite, 'smartassistant', async () => {
      await anlage(seite, 'demo-2');
      await seite.waitForSelector('#einblicke .eb-sa', { timeout: 10000 });
      const sa = {};
      sa.frage = await seite.evaluate(() => {
        const f = document.querySelector('#einblicke .eb-sa fieldset.eb-frage');
        return {
          legende: f?.querySelector('legend')?.textContent.trim() || '',
          antworten: [...(f?.querySelectorAll('input[type="radio"]') || [])].map((r) => r.value),
          euro: document.querySelector('#einblicke .eb-sa .eb-sa-euro')?.textContent.trim() || '',
        };
      });
      await seite.click('#einblicke .eb-sa label.eb-chip:has(input[value="strom"])');
      await seite.waitForTimeout(200);
      sa.nachStrom = await seite.evaluate(() => ({
        euro: document.querySelector('#einblicke .eb-sa .eb-sa-euro')?.textContent.trim() || '',
        merker: localStorage.getItem('fixpv.warmwasser.demo-2'),
      }));
      phase.name = 'smartassistant neu geladen';
      await seite.reload();
      await seite.waitForSelector('#app:not([hidden])');
      await anlage(seite, 'demo-2');
      await seite.waitForSelector('#einblicke .eb-sa', { timeout: 10000 });
      sa.nachNeuladen = await seite.evaluate(() => ({
        gewaehlt: document.querySelector('#einblicke .eb-sa input[type="radio"]:checked')?.value || '',
        euro: document.querySelector('#einblicke .eb-sa .eb-sa-euro')?.textContent.trim() || '',
      }));
      await seite.click('#einblicke .eb-sa .eb-nicht-mehr');
      await seite.waitForSelector('#einblicke .eb-sa', { state: 'detached', timeout: 10000 });
      sa.ausgeblendet = await seite.evaluate(() => localStorage.getItem('fixpv.angebot.smartassistant.demo-2'));
      phase.name = 'smartassistant ausgeblendet';
      await seite.reload();
      await seite.waitForSelector('#app:not([hidden])');
      await anlage(seite, 'demo-2');
      sa.nachAusblenden = await seite.evaluate(() => ({
        karte: !!document.querySelector('#einblicke .eb-sa'),
        stufen: document.querySelectorAll('#einblicke .eb-stufe').length,
      }));
      return sa;
    });

    // ------------------------------------------------------------------ demo-3: GEA und Reihenfolge
    await schritt(seite, 'gea', async () => {
      await anlage(seite, 'demo-3');
      return seite.evaluate(() => {
        const k = document.querySelector('#einblicke .eb-gea');
        return k ? {
          text: k.textContent.replace(/\s+/g, ' ').trim(),
          knoepfe: k.querySelectorAll('button, a.knopf').length,
          details: !!k.querySelector('details.eb-gea-details > summary'),
          links: [...k.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')),
        } : null;
      });
    });

    await schritt(seite, 'reihenfolge', async () => seite.evaluate(() => [...document.querySelectorAll('#einblicke .eb > *')]
      .map((k) => (k.matches('.eb-freunde-platz') ? 'freunde'
        : (String(k.className).match(/\beb-(vorteil|feier|kacheln|stufen-karte|gea|speicher|sa|abzeichen)\b/) || [])[1] || '?'))));

    // ------------------------------------------------------------------ 320 px
    await schritt(seite, 'schmal', async () => {
      await seite.setViewportSize({ width: 320, height: 720 });
      const schmal = {};
      for (const id of ['demo-3', 'demo-1', 'demo-2']) {
        await anlage(seite, id);
        await seite.evaluate(() => document.querySelector('#einblicke-bereich')?.scrollIntoView());
        await seite.waitForTimeout(200);
        schmal[id] = await quer(seite);
      }
      return schmal;
    });
  } catch (e) {
    ergebnis.ablauf_fehler = `${phase.name}: ${String((e && e.stack) || e)}`;
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(ergebnis));
})();
"""


def _node() -> str:
    """Pfad zu node, wenn das Modul playwright auffindbar ist; sonst Test überspringen."""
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
    """uvicorn im Demo-Modus auf einem freien Port, Uhr am 21.12.2026, Daten im Temp-Ordner."""
    ordner = tmp_path_factory.mktemp("einblicke_gemeinschaft")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    start = ordner / "start_server.py"
    start.write_text(START.replace("__APP__", repr(str(APP))).replace("__ZEIT__", repr(ZEIT)), encoding="utf-8")
    umgebung = {k: v for k, v in os.environ.items()
                if k not in ("DATENQUELLE", "ENERGIE_SECRET", "COOKIE_SECURE", "SITZUNG_TAGE", "ENERGIE_KUNDEN",
                             "ZEITZONE", "DATEN_ORDNER", "VERGLEICH_STANDARD", "NACHBARSTROM_URL")
                and not k.startswith(("HUAWEI_", "KONTAKT_", "GEA_", "SMARTASSISTANT_", "KONTINGENT_", "TOKEN_"))}
    umgebung.update(DATENQUELLE="demo", COOKIE_SECURE="0", ENERGIE_SECRET=secrets.token_urlsafe(48),
                    DATEN_ORDNER=str(ordner / "daten"))
    basis = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as protokoll:
        prozess = subprocess.Popen([sys.executable, str(start), str(port)], cwd=APP, env=umgebung,
                                   stdout=protokoll, stderr=subprocess.STDOUT)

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
def lauf(node, server, tmp_path_factory) -> dict:
    """Ein Browser-Lauf für alle Prüfungen dieses Moduls; Ergebnis als dict."""
    skript = tmp_path_factory.mktemp("einblicke_skript") / "einblicke_gemeinschaft.js"
    skript.write_text(NODE_SKRIPT, encoding="utf-8")
    ablauf = subprocess.run([node, str(skript), server], cwd=APP, capture_output=True, text=True, timeout=600)
    if ablauf.returncode != 0:
        pytest.fail(f"Browser-Skript abgebrochen (Exit {ablauf.returncode}):\n{ablauf.stderr[-3000:]}")
    ergebnis = json.loads(ablauf.stdout)
    if "start_fehler" in ergebnis:
        pytest.skip(f"Chromium startet nicht: {ergebnis['start_fehler'][:500]}")
    return ergebnis


def _schritt(lauf: dict, name: str):
    """Ergebnis eines Schritts; ist er gescheitert, steht der Fehler aus dem Browser in der Meldung."""
    if name not in lauf["schritte"]:
        grund = lauf["fehler"].get(name) or lauf.get("ablauf_fehler") or "nicht erreicht"
        pytest.fail(f"Schritt {name!r} gescheitert: {grund}")
    return lauf["schritte"][name]


def test_stufen_karte_mit_zeilen_und_marke(lauf):
    eins = _schritt(lauf, "stufen1")
    assert [z["kategorie"] for z in eins] == list(KATEGORIEN), eins
    zwei = _schritt(lauf, "stufen2")
    assert [z["kategorie"] for z in zwei] == [k for k in KATEGORIEN if k != "solar_laden"], zwei
    # aria-label der Marke nach 7.1, vorgelesen wird die Zeile (die Marke selbst ist dort versteckt)
    for zeile in eins + zwei:
        assert MARKE_LABEL.match(zeile["label"]), zeile
        assert zeile["rolle"] == "img", zeile
    unabhaengigkeit = eins[0]
    assert unabhaengigkeit["label"] == "Stufe Gold, 3 von 5", unabhaengigkeit
    assert "Gold" in unabhaengigkeit["text"] and "Noch 7,4 Prozentpunkte bis Platin" in unabhaengigkeit["text"], \
        unabhaengigkeit


def test_stufen_detail_per_tastatur(lauf):
    t = _schritt(lauf, "tastatur")
    assert "eb-stufe" in t["vorher"]["klasse"].split() and t["vorher"]["kategorie"] == "unabhaengigkeit", t
    assert t["blatt"]["titel"] == "Unabhängigkeit" and t["blatt"]["modal"] and t["blatt"]["fokusDrin"], t
    assert "So wird gerechnet" in t["blatt"]["abschnitte"], t
    # Escape schließt, der Fokus steht wieder auf der Zeile
    assert t["nachher"]["kategorie"] == "unabhaengigkeit" and not t["nachher"]["imBlatt"], t


def test_freunde_mit_vier_beispielen(lauf):
    f = _schritt(lauf, "freunde")
    assert f["namen"] == ["Familie Abendrot", "Familie Morgenrot", "Hof Sonnseite", "WG Lichtblick"], f
    assert f["beispiel"] == 4, f
    assert f["marken"], f
    for marke in f["marken"]:
        assert marke["rolle"] == "img" and MARKE_LABEL.match(marke["label"]) and marke["versteckt"] != "true", marke


def test_einladen_ohne_teilen_zeigt_link_feld(lauf):
    e = _schritt(lauf, "einladen")
    assert e["teilenDa"] is False and e["teilenKnopf"] is False, e
    assert re.search(r"/#einladung/[A-Za-z0-9_-]{16,}$", e["link"]), e
    assert e["feldSichtbar"] and e["kopierenAktiv"], e
    assert "Er gilt 7 Tage." in e["text"], e
    assert e["posts"] == 1, e
    assert e["offen"] == 1, e
    assert e["fokus"] == "einladen", e


def test_einstellungen_speichern_genau_ein_put(lauf):
    s = _schritt(lauf, "einstellungen")
    assert s["puts"] == 1, s
    assert s["server"]["anzeigename"] == "Familie Testlauf", s


def test_smartassistant_demo2_frage_und_merker(lauf):
    sa = _schritt(lauf, "smartassistant")
    assert sa["frage"]["legende"] == "Wie wird Ihr Warmwasser heute erwärmt?", sa
    assert sa["frage"]["antworten"] == ["strom", "waermepumpe", "anders"], sa
    assert "€" not in sa["frage"]["euro"], sa                  # Euro erst nach der Antwort
    assert sa["nachStrom"]["merker"] == "strom" and "€" in sa["nachStrom"]["euro"], sa
    assert sa["nachNeuladen"]["gewaehlt"] == "strom" and "€" in sa["nachNeuladen"]["euro"], sa
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", sa["ausgeblendet"] or ""), sa
    assert sa["nachAusblenden"]["karte"] is False and sa["nachAusblenden"]["stufen"] == 5, sa


def test_gea_karte_demo3(lauf):
    g = _schritt(lauf, "gea")
    assert g is not None, "GEA-Karte fehlt bei demo-3"
    assert "Gemeinsam im Haus" in g["text"] and "Werte des Netzbetreibers" in g["text"], g
    assert "Daten bis" in g["text"] and "Gut zu wissen" in g["text"], g
    assert g["knoepfe"] == 0 and g["details"], g                # ohne Knopf, „Gut zu wissen“ als <details>
    assert all(h.startswith("https://") for h in g["links"]), g
    reihenfolge = _schritt(lauf, "reihenfolge")
    erwartet = ["vorteil", "feier", "kacheln", "stufen-karte", "freunde", "gea", "speicher", "sa", "abzeichen"]
    gefiltert = [k for k in reihenfolge if k != "?"]
    assert gefiltert == [k for k in erwartet if k in gefiltert], reihenfolge


def test_schmal_ohne_waagrechtes_scrollen(lauf):
    assert _schritt(lauf, "schmal") == {"demo-1": 0, "demo-2": 0, "demo-3": 0}


def _erwartet(ereignis: dict) -> bool:
    """Einzig erlaubt: 401 von GET /api/ich beim Start, bevor jemand angemeldet ist (samt Konsolenzeile)."""
    if ereignis["phase"] != "start" or not ereignis["url"].endswith("/api/ich"):
        return False
    return ereignis.get("status") == 401 or (ereignis["art"] == "konsole" and "401" in ereignis["text"])


def test_ohne_konsolenfehler_und_fremde_adressen(lauf):
    assert "ablauf_fehler" not in lauf, lauf["ablauf_fehler"]
    unerwartet = [e for e in lauf["ereignisse"] if not _erwartet(e)]
    assert unerwartet == [], json.dumps(unerwartet, ensure_ascii=False, indent=1)
    assert lauf["fremd"] == [], lauf["fremd"]
