"""Einblicke mit Stufen, Freunden, SmartAssistant und GEA im echten Browser (VERTRAG-GEMEINSCHAFT.md 8.3, 8.6, 10).

Startet uvicorn im Demo-Modus auf einem freien Port (DATEN_ORDNER im Temp-Ordner, nichts im Repo) mit der
Uhr auf dem 21.12.2026, 14:30 (Erwartungen aus 9.1), meldet sich mit demo/demo an und prüft in einem Lauf
die ruhige Live-Ansicht (8.6):
- Reihenfolge je Anlage: Vorteil · Feier · SmartAssistant · Kacheln · Stufen · GEA · Speicher · Meilensteine,
  keine Freunde im Feed; Seitenhöhe bei 390 × 844 je Anlage unter der Grenze;
- Stufen-Karte kurz: stärkste Kategorie mit Marke, „Alle Stufen“ und „Freunde“ mit Anzahl; das Blatt
  „Alle Stufen“ mit 6 (demo-1) bzw. 5 (demo-2) Zeilen; aria-label der Marke („Stufe Gold, 3 von 5“);
- Detail per Tastatur: Tab auf die Zeile der Karte, Enter öffnet das Blatt, Escape schließt, Fokus zurück;
  aus „Alle Stufen“ öffnet das Detail darüber, Escape führt zur Zeile im Blatt und dann zum Knopf zurück;
- Blatt „Freunde“: 4 Beispiel-Freunde, Marken im Raster mit role="img" und aria-label;
- Einladen ohne navigator.share: genau ein POST, Link-Feld mit #einladung/<code>, danach 1 offene Einladung;
- Einstellungen speichern (Doppelklick auf „Speichern“): genau ein PUT, der Server hat den neuen Namen;
- SmartAssistant demo-2: kurze Karte als zweite Karte (Spanne, „im Jahr, geschätzt“, nur „Mehr erfahren“);
  im Blatt die Frage mit drei Antworten, „Mit Strom“ zeigt Euro und bleibt nach dem Neuladen gemerkt;
  „Nicht mehr zeigen“ blendet die Karte aus, auch nach dem Neuladen; demo-1 (vorhanden): eine Zeile;
- GEA demo-3: kurze Karte mit „Werte des Netzbetreibers“, „Daten bis“ und nur „Details“; das Blatt mit
  „Gut zu wissen“ und nur https-Links;
- jedes Blatt: Fokus beim Öffnen im Blatt, Escape schließt, Fokus zurück auf den Knopf im Feed;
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
# Höhe der Live-Ansicht bei 390 × 844 (8.6). Ziel, gemessen am 22.12.2026 vormittags: etwa 2 300 / 3 000 /
# 2 700 px. Um 14:30 am 21.12. (Uhr dieses Tests) steht ein Tipp über dem Feed (+153 px) und demo-1 hat eine
# Kachel mehr (Serie, +139 px). Grenzen: hier gemessen plus etwa 50 px; der Feed allein (#einblicke-bereich).
SEITENHOEHE = {"demo-1": 2650, "demo-2": 3230, "demo-3": 2930}
FEEDHOEHE = {"demo-1": 1250, "demo-2": 1830, "demo-3": 1530}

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
const uhr = process.argv[3];   // Uhr des Servers (Wien), z. B. 2026-12-21T14:30:00+01:00

const ergebnis = { ereignisse: [], fremd: [], anfragen: { put: 0, post: 0 }, schritte: {}, fehler: {} };
const phase = { name: 'start' };
const merke = (art, text, url = '', status = null) => ergebnis.ereignisse.push({ art, phase: phase.name, text, url, status });

// Erst kommen die Einblicke, die Freunde laden nach (dann zeigt die Stufen-Karte „Freunde“); danach ist es ruhig
async function anlage(seite, id) {
  const chip = `.anlage-chip[data-anlage="${id}"]`;
  await seite.waitForSelector(chip, { timeout: 60000 });
  if ((await seite.getAttribute(chip, 'aria-checked')) !== 'true') {
    await seite.evaluate(() => document.querySelector('#einblicke .eb')?.setAttribute('data-test-alt', ''));
    await seite.click(chip);
    await seite.waitForSelector(`${chip}[aria-checked="true"]`);
  }
  await seite.waitForSelector('#einblicke .eb:not([data-test-alt])', { timeout: 120000 });
  await seite.waitForSelector('#einblicke [data-eb-blatt="freunde"]:not([hidden])', { timeout: 60000 });
  await seite.waitForTimeout(300);
}

const fokus = (seite) => seite.evaluate(() => {
  const a = document.activeElement;
  return {
    klasse: String(a?.className || ''), kategorie: a?.dataset?.kategorie || '', imBlatt: !!a?.closest('dialog'),
    blatt: a?.closest('#einblicke [data-eb-blatt]')?.dataset.ebBlatt || '', dialog: String(a?.closest('dialog')?.className || ''),
    frFokus: a?.dataset?.frFokus || '',
  };
});

// Blatt per Tastatur öffnen: Fokus auf den Knopf im Feed, Enter; danach steht der Fokus im Blatt
async function blattAuf(seite, art, dialog) {
  await seite.focus(`#einblicke [data-eb-blatt="${art}"]`);
  await seite.keyboard.press('Enter');
  await seite.waitForSelector(`${dialog}[open]`, { timeout: 10000 });
  await seite.waitForTimeout(200);
  return seite.evaluate((sel) => {
    const d = [...document.querySelectorAll(`${sel}[open]`)].pop();
    return { modal: d.matches(':modal'), fokusDrin: d.contains(document.activeElement), titel: d.querySelector('.eb-blatt-titel')?.textContent.trim() || '' };
  }, dialog);
}
// Escape schließt das oberste Blatt; Fokus danach
async function blattZu(seite, dialog) {
  await seite.keyboard.press('Escape');
  await seite.waitForFunction((sel) => !document.querySelector(`${sel}[open]`), dialog, { timeout: 10000 });
  await seite.waitForTimeout(250);
  return fokus(seite);
}

const zeilenLesen = (seite, sel) => seite.evaluate((s) => [...document.querySelectorAll(s)].map((z) => ({
  kategorie: z.dataset.kategorie || '',
  text: z.textContent.replace(/\s+/g, ' ').trim(),
  label: z.querySelector('.stufenmarke')?.getAttribute('aria-label') || '',
  rolle: z.querySelector('.stufenmarke')?.getAttribute('role') || '',
})), sel);

// Alle Zeilen aus dem Blatt „Alle Stufen“ (per Tastatur geöffnet und wieder geschlossen)
async function alleStufen(seite) {
  const auf = await blattAuf(seite, 'stufen', 'dialog.eb-stufen-alle');
  const zeilen = await zeilenLesen(seite, 'dialog.eb-stufen-alle[open] .eb-stufe');
  const zu = await blattZu(seite, 'dialog.eb-stufen-alle');
  return { auf, zeilen, zu };
}

// Blatt „Freunde“ offen halten (für Einladen und Einstellungen)
async function freundeBlatt(seite) {
  if (!(await seite.$('dialog.fr-blatt-freunde[open]'))) {
    await seite.click('#einblicke [data-eb-blatt="freunde"]');
  }
  await seite.waitForSelector('dialog.fr-blatt-freunde[open] .fr .fr-knoepfe', { timeout: 30000 });
}

const quer = (seite) => seite.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// Reihenfolge der Karten im Feed (Klassen der Kinder von .eb)
const reihenfolge = (seite) => seite.evaluate(() => [...document.querySelectorAll('#einblicke .eb > *')]
  .map((k) => (k.matches('.eb-freunde-platz, .fr') ? 'freunde'
    : (String(k.className).match(/\beb-(vorteil|feier|kacheln|stufen-karte|gea|speicher|sa|abzeichen)\b/) || [])[1] || '?')));

// Jeder Schritt für sich: ein Fehler wird gemerkt, die folgenden Schritte laufen trotzdem
async function schritt(seite, name, fn) {
  phase.name = name;
  try {
    ergebnis.schritte[name] = await fn();
  } catch (e) {
    ergebnis.fehler[name] = String((e && e.message) || e).split('\n').slice(0, 6).join('\n');
    // offene Blätter schließen, damit der nächste Schritt frei beginnt
    for (let i = 0; i < 3; i += 1) {
      await seite.keyboard.press('Escape').catch(() => {});
      await seite.waitForTimeout(250).catch(() => {});
    }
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
    // Browser-Uhr wie die des Servers: sonst fragt die App nach einem Tag, den der Server noch nicht kennt (422)
    if (uhr) await kontext.clock.setSystemTime(new Date(uhr));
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

    // ------------------------------------------------------------------ alle Anlagen: Reihenfolge und Seitenhöhe
    await schritt(seite, 'ansicht', async () => {
      const r = {};
      for (const id of ['demo-1', 'demo-2', 'demo-3']) {
        await anlage(seite, id);
        await seite.waitForFunction(() => !document.querySelector('#einblicke .skelett-einblicke'));
        r[id] = {
          reihenfolge: await reihenfolge(seite),
          hoehe: await seite.evaluate(() => document.scrollingElement.scrollHeight),
          feed: await seite.evaluate(() => Math.round(document.querySelector('#einblicke-bereich').getBoundingClientRect().height)),
          freunde: await seite.evaluate(() => document.querySelectorAll('#einblicke .fr, #einblicke .fr-freund, #einblicke .eb-freunde-platz').length),
          knoepfe: await seite.evaluate(() => [...document.querySelectorAll('#einblicke [data-eb-blatt]')]
            .filter((b) => !b.hidden).map((b) => b.dataset.ebBlatt)),
        };
      }
      return r;
    });

    // ------------------------------------------------------------------ demo-1: Stufen, Tastatur, Freunde
    await schritt(seite, 'kurz1', async () => {
      await anlage(seite, 'demo-1');
      return seite.evaluate(() => {
        const k = document.querySelector('#einblicke .eb-stufen-karte');
        const z = k.querySelector('.eb-stufe');
        return {
          hoehe: Math.round(k.getBoundingClientRect().height),
          augenbraue: k.querySelector('.eb-augenbraue')?.textContent.replace(/\s+/g, ' ').trim() || '',
          zeilen: k.querySelectorAll('.eb-stufe').length,
          kategorie: z?.dataset.kategorie || '',
          text: z?.textContent.replace(/\s+/g, ' ').trim() || '',
          label: z?.querySelector('.stufenmarke')?.getAttribute('aria-label') || '',
          knoepfe: [...k.querySelectorAll('[data-eb-blatt]')].filter((b) => !b.hidden)
            .map((b) => ({ art: b.dataset.ebBlatt, text: b.textContent.replace(/\s+/g, ' ').trim() })),
        };
      });
    });

    await schritt(seite, 'stufen1', async () => {
      await anlage(seite, 'demo-1');
      return alleStufen(seite);
    });

    await schritt(seite, 'tastatur', async () => {
      // Startpunkt der Tab-Reihenfolge: die Augenbraue der Karte (nicht fokussierbar), dann Tab auf die Zeile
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
      const nachher = await blattZu(seite, 'dialog.eb-stufen-blatt');
      return { vorher, blatt, nachher };
    });

    // „Alle Stufen“ → Zeile „Winter“ → Detail darüber; Escape: zurück zur Zeile, Escape: zurück zum Knopf
    await schritt(seite, 'stapel', async () => {
      const auf = await blattAuf(seite, 'stufen', 'dialog.eb-stufen-alle');
      await seite.focus('dialog.eb-stufen-alle[open] .eb-stufe[data-kategorie="winter"]');
      await seite.keyboard.press('Enter');
      await seite.waitForSelector('dialog.eb-stufen-blatt[open]', { timeout: 10000 });
      await seite.waitForTimeout(200);
      const detail = await seite.evaluate(() => ({
        offen: document.querySelectorAll('dialog[open]').length,
        titel: document.querySelector('dialog.eb-stufen-blatt[open] .eb-blatt-titel')?.textContent.trim() || '',
        fokusDrin: !!document.querySelector('dialog.eb-stufen-blatt[open]')?.contains(document.activeElement),
      }));
      const zurZeile = await blattZu(seite, 'dialog.eb-stufen-blatt');
      const zumKnopf = await blattZu(seite, 'dialog.eb-stufen-alle');
      return { auf, detail, zurZeile, zumKnopf };
    });

    await schritt(seite, 'freunde', async () => {
      await anlage(seite, 'demo-1');
      const knopf = await seite.evaluate(() => document.querySelector('#einblicke [data-eb-blatt="freunde"]')?.textContent.replace(/\s+/g, ' ').trim() || '');
      const auf = await blattAuf(seite, 'freunde', 'dialog.fr-blatt-freunde');
      await seite.waitForSelector('dialog.fr-blatt-freunde[open] .fr .fr-knoepfe', { timeout: 30000 });
      const inhalt = await seite.evaluate(() => {
        const karte = document.querySelector('dialog.fr-blatt-freunde[open] .fr');
        return {
          namen: [...karte.querySelectorAll('.fr-freund .fr-name')].map((x) => x.textContent.trim()),
          beispiel: karte.querySelectorAll('.fr-freund .fr-beispiel').length,
          marken: [...karte.querySelectorAll('.fr-raster .stufenmarke')].map((m) => ({
            rolle: m.getAttribute('role') || '', label: m.getAttribute('aria-label') || '', versteckt: m.getAttribute('aria-hidden') || '',
          })),
        };
      });
      return { knopf, auf, ...inhalt };
    });

    await schritt(seite, 'einladen', async () => {
      await freundeBlatt(seite);
      const postVorher = ergebnis.anfragen.post;
      await seite.click('dialog.fr-blatt-freunde [data-fr-fokus="einladen"]');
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
      const zu = await blattZu(seite, 'dialog.fr-blatt-einladen');
      einladen.posts = ergebnis.anfragen.post - postVorher;
      einladen.offen = await seite.evaluate(() => document.querySelectorAll('dialog.fr-blatt-freunde[open] .fr .fr-einladung').length);
      einladen.fokus = zu.frFokus;
      einladen.fokusImBlatt = zu.dialog.includes('fr-blatt-freunde');
      return einladen;
    });

    await schritt(seite, 'einstellungen', async () => {
      await freundeBlatt(seite);
      await seite.click('dialog.fr-blatt-freunde [data-fr-fokus="einstellungen"]');
      await seite.waitForSelector('dialog.fr-blatt-einstellungen[open] .fr-formular:not([aria-busy])');
      await seite.fill('dialog.fr-blatt-einstellungen input[name="anzeigename"]', 'Familie Testlauf');
      const putVorher = ergebnis.anfragen.put;
      // Doppelklick: trotzdem genau ein PUT
      await seite.click('dialog.fr-blatt-einstellungen button[type="submit"]', { clickCount: 2 });
      await seite.waitForFunction(() => !document.querySelector('dialog.fr-blatt-einstellungen[open]'), null, { timeout: 30000 });
      await seite.waitForTimeout(600);
      const puts = ergebnis.anfragen.put - putVorher;
      const freundeOffen = !!(await seite.$('dialog.fr-blatt-freunde[open]'));
      // Escape schließt das Blatt „Freunde“, der Fokus steht wieder auf dem Knopf der Stufen-Karte
      const zu = await blattZu(seite, 'dialog.fr-blatt-freunde');
      return {
        puts, freundeOffen, zu,
        server: await seite.evaluate(async () => (await fetch('/api/einstellungen', { credentials: 'same-origin' })).json()),
      };
    });

    // ------------------------------------------------------------------ demo-1: SmartAssistant vorhanden (eine Zeile)
    await schritt(seite, 'sa_aktiv', async () => {
      await anlage(seite, 'demo-1');
      const zeile = await seite.evaluate(() => {
        const k = document.querySelector('#einblicke .eb-sa');
        return k ? {
          platz: [...document.querySelectorAll('#einblicke .eb > *')].indexOf(k),
          hoehe: Math.round(k.getBoundingClientRect().height),
          text: k.textContent.replace(/\s+/g, ' ').trim(),
          knoepfe: k.querySelectorAll('button, a[href]').length,
        } : null;
      });
      const auf = await blattAuf(seite, 'smartassistant', 'dialog.eb-sa-blatt');
      const blatt = await seite.evaluate(() => {
        const d = document.querySelector('dialog.eb-sa-blatt[open]');
        return {
          zeilen: [...d.querySelectorAll('.eb-sa-zeile')].map((x) => x.textContent.trim()),
          frage: !!d.querySelector('fieldset'),
          beratung: [...d.querySelectorAll('a.knopf')].map((a) => a.textContent.replace(/\s+/g, ' ').trim()),
        };
      });
      const zu = await blattZu(seite, 'dialog.eb-sa-blatt');
      return { zeile, auf, blatt, zu };
    });

    // ------------------------------------------------------------------ demo-2: Stufen, SmartAssistant mit Merker
    await schritt(seite, 'stufen2', async () => {
      await anlage(seite, 'demo-2');
      return alleStufen(seite);
    });

    await schritt(seite, 'smartassistant', async () => {
      await anlage(seite, 'demo-2');
      await seite.waitForSelector('#einblicke .eb-sa', { timeout: 10000 });
      const sa = {};
      sa.karte = await seite.evaluate(() => {
        const k = document.querySelector('#einblicke .eb-sa');
        return {
          platz: [...document.querySelectorAll('#einblicke .eb > *')].indexOf(k),
          klasse: String(k.className),
          hoehe: Math.round(k.getBoundingClientRect().height),
          augenbraue: k.querySelector('.eb-augenbraue')?.textContent.trim() || '',
          titel: k.querySelector('.eb-karte-titel')?.textContent.trim() || '',
          spanne: k.querySelector('.eb-sa-spanne .eb-sr')?.textContent.trim() || '',
          bedeutung: k.querySelector('.eb-sa-bedeutung')?.textContent.trim() || '',
          knoepfe: [...k.querySelectorAll('button, a[href]')].map((b) => b.textContent.replace(/\s+/g, ' ').trim()),
          frage: !!k.querySelector('fieldset'),
          euro: /€/.test(k.textContent),
        };
      });
      sa.auf = await blattAuf(seite, 'smartassistant', 'dialog.eb-sa-blatt');
      sa.frage = await seite.evaluate(() => {
        const d = document.querySelector('dialog.eb-sa-blatt[open]');
        const f = d.querySelector('fieldset.eb-frage');
        return {
          legende: f?.querySelector('legend')?.textContent.trim() || '',
          antworten: [...(f?.querySelectorAll('input[type="radio"]') || [])].map((r) => r.value),
          euro: d.querySelector('.eb-sa-euro')?.textContent.trim() || '',
          zeilen: d.querySelectorAll('.eb-sa-zeile').length,
          beratung: [...d.querySelectorAll('a.knopf')].map((a) => a.textContent.replace(/\s+/g, ' ').trim()),
          annahmen: !!d.querySelector('.eb-sa-held button[aria-controls]'),
        };
      });
      await seite.click('dialog.eb-sa-blatt label.eb-chip:has(input[value="strom"])');
      await seite.waitForTimeout(200);
      sa.nachStrom = await seite.evaluate(() => ({
        euro: document.querySelector('dialog.eb-sa-blatt .eb-sa-euro')?.textContent.trim() || '',
        merker: localStorage.getItem('fixpv.warmwasser.demo-2'),
      }));
      sa.zu = await blattZu(seite, 'dialog.eb-sa-blatt');
      phase.name = 'smartassistant neu geladen';
      await seite.reload();
      await seite.waitForSelector('#app:not([hidden])');
      await anlage(seite, 'demo-2');
      await seite.waitForSelector('#einblicke .eb-sa', { timeout: 10000 });
      await seite.click('#einblicke [data-eb-blatt="smartassistant"]');
      await seite.waitForSelector('dialog.eb-sa-blatt[open]');
      sa.nachNeuladen = await seite.evaluate(() => ({
        gewaehlt: document.querySelector('dialog.eb-sa-blatt input[type="radio"]:checked')?.value || '',
        euro: document.querySelector('dialog.eb-sa-blatt .eb-sa-euro')?.textContent.trim() || '',
      }));
      await seite.click('dialog.eb-sa-blatt .eb-nicht-mehr');
      await seite.waitForSelector('#einblicke .eb-sa', { state: 'detached', timeout: 10000 });
      await seite.waitForFunction(() => !document.querySelector('dialog[open]'), null, { timeout: 10000 });
      sa.ausgeblendet = await seite.evaluate(() => localStorage.getItem('fixpv.angebot.smartassistant.demo-2'));
      phase.name = 'smartassistant ausgeblendet';
      await seite.reload();
      await seite.waitForSelector('#app:not([hidden])');
      await anlage(seite, 'demo-2');
      sa.nachAusblenden = await seite.evaluate(() => ({
        karte: !!document.querySelector('#einblicke .eb-sa'),
        stufen: !!document.querySelector('#einblicke .eb-stufen-karte .eb-stufe'),
      }));
      return sa;
    });

    // ------------------------------------------------------------------ demo-3: GEA kurz und im Blatt
    await schritt(seite, 'gea', async () => {
      await anlage(seite, 'demo-3');
      const karte = await seite.evaluate(() => {
        const k = document.querySelector('#einblicke .eb-gea');
        return k ? {
          text: k.textContent.replace(/\s+/g, ' ').trim(),
          hoehe: Math.round(k.getBoundingClientRect().height),
          knoepfe: [...k.querySelectorAll('button, a[href], summary')].map((b) => b.dataset.ebBlatt || b.textContent.trim()),
          details: !!k.querySelector('details'),
        } : null;
      });
      if (!karte) return null;
      const auf = await blattAuf(seite, 'gea', 'dialog.eb-gea-blatt');
      const blatt = await seite.evaluate(() => {
        const d = document.querySelector('dialog.eb-gea-blatt[open]');
        return {
          text: d.textContent.replace(/\s+/g, ' ').trim(),
          details: !!d.querySelector('details.eb-gea-details > summary'),
          links: [...d.querySelectorAll('a[href]')].map((a) => a.getAttribute('href')),
        };
      });
      const zu = await blattZu(seite, 'dialog.eb-gea-blatt');
      return { karte, auf, blatt, zu };
    });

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
    ablauf = subprocess.run([node, str(skript), server, f"{ZEIT}+01:00"], cwd=APP, capture_output=True, text=True,
                            timeout=600)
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


def test_ansicht_ruhig_reihenfolge_ohne_freunde(lauf):
    """8.6: Vorteil · Feier · SmartAssistant · Kacheln · Stufen · GEA · Speicher · Meilensteine; Freunde nur im Blatt."""
    ansicht = _schritt(lauf, "ansicht")
    erwartet = ["vorteil", "feier", "sa", "kacheln", "stufen-karte", "gea", "speicher", "abzeichen"]
    for anlage_id, a in ansicht.items():
        gefiltert = [k for k in a["reihenfolge"] if k != "?"]
        assert gefiltert == [k for k in erwartet if k in gefiltert], (anlage_id, a)
        assert "freunde" not in a["reihenfolge"] and a["freunde"] == 0, (anlage_id, a)
    assert [k for k in ansicht["demo-1"]["reihenfolge"] if k != "feier"] == \
        ["vorteil", "sa", "kacheln", "stufen-karte", "abzeichen"], ansicht["demo-1"]
    assert [k for k in ansicht["demo-2"]["reihenfolge"] if k != "feier"] == \
        ["vorteil", "sa", "kacheln", "stufen-karte", "speicher", "abzeichen"], ansicht["demo-2"]
    assert [k for k in ansicht["demo-3"]["reihenfolge"] if k != "feier"] == \
        ["vorteil", "sa", "kacheln", "stufen-karte", "gea", "abzeichen"], ansicht["demo-3"]
    assert ansicht["demo-1"]["knoepfe"] == ansicht["demo-2"]["knoepfe"] == ["smartassistant", "stufen", "freunde"]
    assert ansicht["demo-3"]["knoepfe"] == ["smartassistant", "stufen", "freunde", "gea"], ansicht["demo-3"]


def test_seitenhoehe_je_anlage(lauf):
    """Live-Ansicht bei 390 × 844 unter der Grenze (SEITENHOEHE, 8.6). Vor 8.6 waren es am 22.12.
    4 843 / 5 807 / 5 517 px: die Freunde im Feed allein waren fast 1 500 px hoch."""
    ansicht = _schritt(lauf, "ansicht")
    hoehen = {anlage_id: (a["hoehe"], a["feed"]) for anlage_id, a in ansicht.items()}
    for anlage_id, grenze in SEITENHOEHE.items():
        assert 0 < hoehen[anlage_id][0] <= grenze, hoehen
        assert 0 < hoehen[anlage_id][1] <= FEEDHOEHE[anlage_id], hoehen


def test_stufen_kurz_mit_staerkster_kategorie(lauf):
    k = _schritt(lauf, "kurz1")
    assert k["augenbraue"].startswith("Ihre Stufen"), k
    assert k["zeilen"] == 1 and k["kategorie"] == "unabhaengigkeit", k
    assert k["label"] == "Stufe Gold, 3 von 5", k
    assert "Gold" in k["text"] and "Noch 7,4 Prozentpunkte bis Platin" in k["text"], k
    assert k["knoepfe"] == [{"art": "stufen", "text": "Alle Stufen"}, {"art": "freunde", "text": "Freunde, 4"}], k
    assert k["hoehe"] <= 200, k


def test_stufen_karte_mit_zeilen_und_marke(lauf):
    eins = _schritt(lauf, "stufen1")
    zwei = _schritt(lauf, "stufen2")
    for blatt in (eins, zwei):
        assert blatt["auf"] == {"modal": True, "fokusDrin": True, "titel": "Alle Stufen"}, blatt
        assert blatt["zu"]["blatt"] == "stufen" and not blatt["zu"]["imBlatt"], blatt
    eins, zwei = eins["zeilen"], zwei["zeilen"]
    assert [z["kategorie"] for z in eins] == list(KATEGORIEN), eins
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


def test_stufen_detail_ueber_alle_stufen(lauf):
    s = _schritt(lauf, "stapel")
    assert s["auf"]["fokusDrin"], s
    assert s["detail"]["offen"] == 2 and s["detail"]["titel"] == "Winter" and s["detail"]["fokusDrin"], s
    # Escape: zurück zur Zeile im Blatt „Alle Stufen“, noch einmal Escape: zurück zum Knopf der Karte
    assert s["zurZeile"]["kategorie"] == "winter" and "eb-stufen-alle" in s["zurZeile"]["dialog"], s
    assert s["zumKnopf"]["blatt"] == "stufen" and not s["zumKnopf"]["imBlatt"], s


def test_freunde_mit_vier_beispielen(lauf):
    f = _schritt(lauf, "freunde")
    assert f["knopf"] == "Freunde, 4", f
    assert f["auf"] == {"modal": True, "fokusDrin": True, "titel": "Freunde"}, f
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
    assert e["fokus"] == "einladen" and e["fokusImBlatt"], e


def test_einstellungen_speichern_genau_ein_put(lauf):
    s = _schritt(lauf, "einstellungen")
    assert s["puts"] == 1, s
    assert s["server"]["anzeigename"] == "Familie Testlauf", s
    # Das Blatt „Freunde“ bleibt offen; Escape schließt es, der Fokus steht wieder auf „Freunde“
    assert s["freundeOffen"], s
    assert s["zu"]["blatt"] == "freunde" and not s["zu"]["imBlatt"], s


def test_smartassistant_vorhanden_als_zeile_demo1(lauf):
    a = _schritt(lauf, "sa_aktiv")
    assert a["zeile"] is not None, a
    assert a["zeile"]["platz"] == 1 and a["zeile"]["knoepfe"] == 1, a
    assert a["zeile"]["text"] == "Huawei SmartAssistant, Aktiv" and a["zeile"]["hoehe"] <= 64, a
    assert a["auf"]["modal"] and a["auf"]["fokusDrin"] and a["auf"]["titel"], a
    assert len(a["blatt"]["zeilen"]) == 2 and not a["blatt"]["frage"], a
    assert a["zu"]["blatt"] == "smartassistant" and not a["zu"]["imBlatt"], a


def test_smartassistant_demo2_kurz_als_zweite_karte(lauf):
    k = _schritt(lauf, "smartassistant")["karte"]
    assert k["platz"] == 1 and "eb-sa-teaser" in k["klasse"].split(), k     # gleich nach dem Vorteil
    assert k["augenbraue"] == "Huawei SmartAssistant" and k["titel"], k
    assert re.fullmatch(r"\d[\d\u00a0\u202f ]* bis \d[\d\u00a0\u202f ]* kWh", k["spanne"]), k
    assert k["bedeutung"] == "im Jahr, geschätzt", k
    assert k["knoepfe"] == ["Mehr erfahren"] and not k["frage"] and not k["euro"], k
    assert k["hoehe"] <= 200, k


def test_smartassistant_demo2_frage_und_merker(lauf):
    sa = _schritt(lauf, "smartassistant")
    assert sa["auf"]["modal"] and sa["auf"]["fokusDrin"], sa
    assert sa["frage"]["legende"] == "Wie wird Ihr Warmwasser heute erwärmt?", sa
    assert sa["frage"]["antworten"] == ["strom", "waermepumpe", "anders"], sa
    assert "€" not in sa["frage"]["euro"], sa                  # Euro erst nach der Antwort
    assert sa["frage"]["zeilen"] >= 1 and sa["frage"]["annahmen"], sa
    assert any(b.startswith("Beratung anfragen") for b in sa["frage"]["beratung"]), sa
    assert sa["nachStrom"]["merker"] == "strom" and "€" in sa["nachStrom"]["euro"], sa
    assert sa["zu"]["blatt"] == "smartassistant" and not sa["zu"]["imBlatt"], sa
    assert sa["nachNeuladen"]["gewaehlt"] == "strom" and "€" in sa["nachNeuladen"]["euro"], sa
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", sa["ausgeblendet"] or ""), sa
    assert sa["nachAusblenden"]["karte"] is False and sa["nachAusblenden"]["stufen"] is True, sa


def test_gea_karte_demo3(lauf):
    g = _schritt(lauf, "gea")
    assert g is not None, "GEA-Karte fehlt bei demo-3"
    k = g["karte"]
    assert "Gemeinsam im Haus" in k["text"] and "Werte des Netzbetreibers" in k["text"], g
    assert "Daten bis" in k["text"], g
    assert k["knoepfe"] == ["gea"] and not k["details"], g     # nur „Details“, alles Weitere im Blatt
    assert k["hoehe"] <= 220, g
    assert g["auf"]["modal"] and g["auf"]["fokusDrin"], g
    assert "Gut zu wissen" in g["blatt"]["text"] and g["blatt"]["details"], g
    assert "Werte des Netzbetreibers" in g["blatt"]["text"], g
    assert g["blatt"]["links"] and all(h.startswith("https://") for h in g["blatt"]["links"]), g
    assert g["zu"]["blatt"] == "gea" and not g["zu"]["imBlatt"], g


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
