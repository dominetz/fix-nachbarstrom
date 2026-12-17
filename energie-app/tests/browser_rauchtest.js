// Rauchtest der PWA im Browser, aufgerufen von test_frontend_browser.py (Node-Weg, wenn das Python-Paket
// playwright fehlt):  node tests/browser_rauchtest.js http://127.0.0.1:<port>
// Ablauf wie dort: Login demo/demo, Live-Szene und Einblicke, Jahresrückblick (weiterblättern, schließen,
// Zurück-Taste), Wechsel zur Anlage demo-2 (Speicher-Potenzial) und zurück, alle vier Ansichten, Abmelden.
// Ausgabe JSON auf stdout:
//   {ereignisse: [{art, phase, text, url, status}], ansichten: {name: Überschrift}, sichtbare_fehler: [...],
//    szene: {...}, einblicke: {...}, rueckblick: {...}, anlagenwechsel: {...}}
// Exit 0: durchgelaufen (bewertet wird in Python), 2: Chromium startet nicht (Test wird übersprungen).
'use strict';
const { chromium } = require('playwright');

const ANSICHTEN = ['live', 'heute', 'monat', 'meldungen'];
const FEHLER_BANNER = ['#live-fehler', '#tag-fehler', '#monat-fehler', '#meldungen-fehler'];

// Ansicht fertig geladen? (gleiche Prüfung wie BEREIT in test_frontend_browser.py)
function bereit(ansicht) {
  const text = (sel) => (document.querySelector(sel)?.textContent || '').trim();
  const sichtbar = (sel) => { const e = document.querySelector(sel); return !!e && !e.hidden; };
  const grafik = (name) => document.querySelectorAll(`#${name}-kpis .kpi:not(.skelett-kachel)`).length > 0
    && (!!document.querySelector(`#${name}-diagramm svg`) || sichtbar(`#${name}-leer`) || sichtbar(`#${name}-fehler`));
  if (ansicht === 'live') return !/werden geladen/.test(text('#live-titel')) && !document.querySelector('#live-szene.laedt');
  if (ansicht === 'heute') return grafik('tag');
  if (ansicht === 'monat') return grafik('monat');
  return !/geladen/.test(text('#meldungen-status')) || sichtbar('#meldungen-fehler');
}

// Szene und Einblicke der Live-Ansicht (gleiche Abfrage wie LIVE_INFO in test_frontend_browser.py)
function liveInfo() {
  const c = document.querySelector('#live-szene');
  const bereich = document.querySelector('#einblicke-bereich');
  return {
    szene: {
      role: c?.getAttribute('role') || '',
      label: c?.getAttribute('aria-label') || '',
      gebaut: !!c?.querySelector('.szene'),
      hoehe: Math.round(c?.getBoundingClientRect().height || 0),
    },
    einblicke: {
      sichtbar: !!bereich && !bereich.hidden,
      titel: (document.querySelector('#einblicke-titel')?.textContent || '').trim(),
      karten: document.querySelectorAll('#einblicke .eb-karte, #einblicke .eb-kachel').length,
      speicher_potenzial: !!document.querySelector('#einblicke .eb-speicher'),
    },
    anlage: (document.querySelector('#anlage-name')?.textContent || '').trim(),
    solarjahr: !!document.querySelector('#solarjahr') && !document.querySelector('#solarjahr').hidden,
  };
}

const folie = (seite) => seite.getAttribute('.rb-rahmen', 'data-folie');

async function main(basis) {
  let browser;
  try {
    browser = await chromium.launch();
  } catch (fehler) {
    process.stdout.write(JSON.stringify({ start_fehler: String(fehler) }));
    process.exit(2);
  }
  const ergebnis = { ereignisse: [], ansichten: {}, sichtbare_fehler: [] };
  let phase = 'start';
  try {
    const seite = await browser.newPage({ viewport: { width: 390, height: 844 } });
    seite.on('console', (m) => {
      if (m.type() === 'error') ergebnis.ereignisse.push({ art: 'konsole', phase, text: m.text(), url: m.location().url || '' });
    });
    seite.on('pageerror', (e) => ergebnis.ereignisse.push({ art: 'seitenfehler', phase, text: String(e), url: '' }));
    seite.on('response', (r) => {
      if (r.status() >= 400) {
        ergebnis.ereignisse.push({ art: 'http', phase, text: `${r.request().method()} ${r.status()}`, url: r.url(), status: r.status() });
      }
    });

    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    await seite.fill('#login-benutzer', 'demo');
    await seite.fill('#login-passwort', 'demo');
    phase = 'angemeldet';
    await seite.click('#login-knopf');
    await seite.waitForSelector('#app:not([hidden])');

    // Live: Szene als Held, Einblicke darunter
    await seite.waitForFunction(bereit, 'live');
    await seite.waitForSelector('#einblicke-bereich:not([hidden]) .eb-karte');
    const live = await seite.evaluate(liveInfo);
    ergebnis.szene = live.szene;
    ergebnis.einblicke = { ...live.einblicke, anlage: live.anlage };

    // Jahresrückblick: öffnen, weiterblättern, schließen; dann Zurück-Taste
    ergebnis.rueckblick = { angeboten: live.solarjahr, folien: [] };
    if (live.solarjahr) {
      phase = 'rueckblick';
      await seite.click('#solarjahr');
      await seite.waitForSelector('.rb[role="dialog"] .rb-rahmen[data-folie]');
      ergebnis.rueckblick.folien.push(await folie(seite));
      for (let i = 0; i < 3; i++) {
        const vorher = await folie(seite);
        await seite.click('.rb-zone--weiter');
        await seite.waitForFunction((v) => document.querySelector('.rb-rahmen')?.dataset.folie !== v, vorher);
        ergebnis.rueckblick.folien.push(await folie(seite));
      }
      await seite.click('button[aria-label="Rückblick schließen"]');
      await seite.waitForSelector('.rb', { state: 'detached' });
      ergebnis.rueckblick.geschlossen = true;
      ergebnis.rueckblick.fokus = await seite.evaluate(() => document.activeElement?.id || '');
      await seite.click('#solarjahr');
      await seite.waitForSelector('.rb[role="dialog"] .rb-rahmen[data-folie]');
      await seite.goBack();
      await seite.waitForSelector('.rb', { state: 'detached' });
      ergebnis.rueckblick.zurueck_schliesst = await seite.evaluate(() => !document.querySelector('#ansicht-live').hidden);
      phase = 'angemeldet';
    }

    // Anlagenwechsel: demo-2 hat weder Speicher noch Wallbox → Karte „Speicher-Potenzial“
    await seite.click('.anlage-chip[data-anlage="demo-2"]');
    await seite.waitForSelector('.anlage-chip[data-anlage="demo-2"][aria-checked="true"]');
    await seite.waitForFunction(bereit, 'live');
    await seite.waitForSelector('#einblicke .eb-speicher');
    const zwei = await seite.evaluate(liveInfo);
    await seite.click('.anlage-chip[data-anlage="demo-1"]');
    await seite.waitForSelector('.anlage-chip[data-anlage="demo-1"][aria-checked="true"]');
    await seite.waitForFunction(bereit, 'live');
    await seite.waitForSelector('#einblicke-bereich:not([hidden]) .eb-karte');
    const eins = await seite.evaluate(liveInfo);
    ergebnis.anlagenwechsel = {
      demo2: { anlage: zwei.anlage, speicher_potenzial: zwei.einblicke.speicher_potenzial, szene: zwei.szene.gebaut },
      demo1: { anlage: eins.anlage, speicher_potenzial: eins.einblicke.speicher_potenzial, szene: eins.szene.gebaut },
    };

    for (const ansicht of ANSICHTEN) {
      await seite.click(`.tab[data-ansicht="${ansicht}"]`);
      await seite.waitForSelector(`#ansicht-${ansicht}:not([hidden])`);
      await seite.waitForFunction(bereit, ansicht);
      ergebnis.ansichten[ansicht] = (await seite.textContent(`#ansicht-${ansicht} h2`)).trim();
      for (const banner of FEHLER_BANNER) {
        if (await seite.isVisible(banner)) ergebnis.sichtbare_fehler.push(`${ansicht}: ${banner}`);
      }
    }
    phase = 'abgemeldet';
    await seite.click('#abmelden');
    await seite.waitForSelector('#login:not([hidden])');
  } catch (fehler) {
    ergebnis.ablauf_fehler = String(fehler);
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(ergebnis));
}

main(process.argv[2]).catch((fehler) => {
  process.stderr.write(String(fehler && fehler.stack || fehler));
  process.exit(1);
});
