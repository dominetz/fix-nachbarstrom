// Randfälle der WOW-Runde im Browser, aufgerufen von test_frontend_qa.py:
//   node tests/browser_qa.js http://127.0.0.1:<port>
// Kontext A (echte Uhr): schneller Anlagenwechsel (letzte Wahl gilt), Rekord-Zeitraum der Feier-Karte, Live-Szene
// ohne/mit veralteten Werten und Speicher/Wallbox aus den Live-Werten,
// Rückblick-Zeitraum in Wiener Zeit (1.12., Jahreswechsel, 1.2.), Story bei 503 und „Erneut versuchen“,
// offline/online, abgelaufene Sitzung beim Anlagenwechsel und beim Öffnen der Story, Abmelden.
// Kontext B (Uhr auf 15.1.2026, Gerät in New York): Jänner zeigt das Vorjahr (Knopf, Abruf, Zeitraum bei
// Inbetriebnahme mitten im Jahr), Einblicke werden nach 10 Minuten neu geholt.
// Kontext C (neues Design, Uhr fest auf 15.12.2026 13:30 in Wien): Passwort-Umschalter, Fokus nach der Anmeldung,
// Szene mit Sonnenbahn und Werte-Chips wie die Live-Antwort, ihre Bildschleife ruht außer Sicht, im Hintergrund
// und unter der Story, Story-Ring mit `tage` und Rückfall auf Monate, Meilenstein-Blatt per Tastatur, deckende
// Tab-Leiste (hell/dunkel).
// Kontext D (neues Design, echte Uhr, Bewegung reduziert): keine laufenden Animationen und Bildschleifen,
// „Meilensteine“ statt „Abzeichen“ in allen Ansichten, Monat zeigt für heute dieselben Werte wie Heute,
// gesperrter Blätterknopf gibt den Fokus weiter, Tastatur-Rundgang vor- und rückwärts (Fokus sichtbar, nie unter
// Kopfzeile oder Tab-Leiste; auch bei 150 % Schrift). C und D laufen gleichzeitig.
// Kontext E (Feinschliff): Abmelden und abgelaufene Sitzung räumen die eigenen Merker („fixpv.*“) aus localStorage,
// nur der einmalige iOS-Hinweis bleibt; fremde Schlüssel bleiben unberührt.
// Ausgabe JSON auf stdout: {ereignisse: [{art, phase, text, url, status}], <Szenario>: {...}, ...}
// Exit 0: durchgelaufen (bewertet wird in Python), 2: Chromium startet nicht (Test wird übersprungen).
'use strict';
const { chromium } = require('playwright');

const ANSICHT = { width: 390, height: 844 };

// Ansicht fertig geladen? (wie bereit() in browser_rauchtest.js)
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

// Gewählte Anlage, wie sie Kopf, Auswahl, Merker und Einblicke zeigen
function anlagenZustand() {
  const chip = document.querySelector('.anlage-chip[aria-checked="true"]');
  return {
    gewaehlt: chip?.dataset.anlage || '',
    gemerkt: localStorage.getItem('fixpv.anlage') || '',
    name: (document.querySelector('#anlage-name')?.textContent || '').trim(),
    speicher_potenzial: !!document.querySelector('#einblicke .eb-speicher'),
  };
}

// Login-Seite nach Ablauf der Sitzung
function loginZustand() {
  const fehler = document.querySelector('#login-fehler');
  return {
    login: !document.querySelector('#login').hidden,
    app: !document.querySelector('#app').hidden,
    hinweis_sichtbar: !!fehler && !fehler.hidden,
    hinweis: (fehler?.textContent || '').trim(),
    story: !!document.querySelector('.rb'),
    rb_offen: document.documentElement.classList.contains('rb-offen'),
    inert: [...document.body.children].filter((el) => el.inert).map((el) => el.id || el.tagName),
    verlauf_story: !!history.state?.fixpvRueckblick,
  };
}

// Feier-Karte „Neuer Rekord“ mit verschiedenen Inbetriebnahmen (Datum fest: 15.12.2026)
async function rekordTexte() {
  const m = await import('/static/js/einblicke.js');
  const antwort = await fetch('/api/anlagen/demo-1/einblicke', { credentials: 'same-origin' });
  const e = await antwort.json();
  const datum = '2026-12-15';
  const ergebnis = {};
  for (const seit of ['2025-01-20', '2025-01-01', '2024-12-31', '2024-12-01', '2023-06-01']) {
    const ziel = document.createElement('div');
    const anlage = { id: `qa-${seit}`, name: 'QA', inbetriebnahme: seit, leistung_kwp: 9.9 };
    m.zeichneEinblicke(ziel, { ...e, datum, heute_ist_rekord: true, rekord_tag: { ...(e.rekord_tag || {}), datum, pv_kwh: 40 } },
      { anlage, kontakt: null });
    ergebnis[seit] = (ziel.querySelector('.eb-feier-text')?.textContent || '').trim();
    m.zeichneEinblicke(ziel, null);
    localStorage.removeItem(`fixpv.feier.${anlage.id}.${datum}`);
  }
  return ergebnis;
}

// Live-Szene ohne Werte, mit veralteten Werten, Speicher/Wallbox erst aus den Live-Werten erkannt
async function szeneZustaende() {
  const { LiveSzene } = await import('/static/js/szene.js');
  const ziel = document.createElement('div');
  ziel.style.width = '360px';
  document.body.append(ziel);
  const anlage = { id: 'qa', name: 'QA', leistung_kwp: 8, speicher_kwh: null, hat_wallbox: false, breitengrad: 47.27, laengengrad: 9.64 };
  const basis = { zeitpunkt: '2026-12-15T13:05:00+01:00', pv_kw: 3.2, haus_kw: 0.8, netz_bezug_kw: 0, netz_einspeisung_kw: 2.4,
    speicher_laden_kw: 0, speicher_entladen_kw: 0, speicher_soc: null, wallbox_kw: null, veraltet: false };
  const jetzt = new Date('2026-12-15T13:06:00+01:00');
  const szene = new LiveSzene(ziel, { anlage });
  const zustand = () => ({
    label: ziel.getAttribute('aria-label') || '',
    rolle: ziel.getAttribute('role') || '',
    ruhig: !!ziel.querySelector('.szene.ist-ruhig'),
  });
  const ergebnis = { ohne_werte: zustand() };
  szene.aktualisiere(basis, { jetzt });
  ergebnis.live = zustand();
  szene.aktualisiere({ ...basis, speicher_soc: 55, speicher_laden_kw: 1.2, netz_einspeisung_kw: 1.2 }, { jetzt });
  ergebnis.speicher_erkannt = zustand();
  szene.aktualisiere({ ...basis, speicher_soc: null }, { jetzt });
  ergebnis.speicher_bleibt = zustand();
  szene.aktualisiere({ ...basis, wallbox_kw: 3.7, netz_einspeisung_kw: 0, haus_kw: 4.5, netz_bezug_kw: 1.3 }, { jetzt });
  ergebnis.wallbox_erkannt = zustand();
  szene.aktualisiere({ ...basis, veraltet: true }, { jetzt });
  ergebnis.veraltet = zustand();
  szene.aktualisiere(null, { jetzt });
  ergebnis.wieder_ohne = zustand();
  szene.zerstoere();
  ergebnis.zerstoert = { ...zustand(), leer: ziel.childElementCount === 0 };
  ziel.remove();
  return ergebnis;
}

// rueckblickJahr / rueckblickAnbieten an den Grenzen (UTC-Zeitpunkte, gemeint ist Wiener Zeit)
async function rueckblickGrenzen() {
  const r = await import('/static/js/rueckblick.js');
  const ergebnis = {};
  for (const iso of ['2026-11-30T22:59:59Z', '2026-11-30T23:00:00Z', '2026-12-31T22:59:59Z', '2026-12-31T23:00:00Z',
    '2027-01-31T22:59:59Z', '2027-01-31T23:00:00Z']) {
    ergebnis[iso] = { jahr: r.rueckblickJahr(new Date(iso)), anbieten: r.rueckblickAnbieten(new Date(iso)) };
  }
  ergebnis.demo_im_juni = r.rueckblickAnbieten(new Date('2026-06-17T11:00:00Z'), { demo: true });
  ergebnis.neu_im_jaenner = r.rueckblickAnbieten(new Date('2027-01-20T10:00:00Z'), { anlage: { inbetriebnahme: '2027-01-10' } });
  ergebnis.neu_im_dezember = r.rueckblickAnbieten(new Date('2026-12-20T10:00:00Z'), { anlage: { inbetriebnahme: '2026-12-10' } });
  return ergebnis;
}

// ---------------------------------------------------------------------- Neues Design (Kontexte C und D)
const TITEL = { live: 'live-titel', heute: 'tag-titel', monat: 'monat-titel', meldungen: 'meldungen-titel' };

// Vor den Skripten der Seite: requestAnimationFrame je Modul zählen (szene.js, rueckblick.js, …) und die
// Sichtbarkeit der Seite steuerbar machen (wie der Wechsel in eine andere App)
function zaehlerEinbauen() {
  window.__raf = {};
  const original = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = (rueckruf) => {
    const aufrufer = (new Error().stack || '').split('\n')[2] || '';
    const modul = (aufrufer.match(/\/([\w.-]+\.js)(?:\?[^:]*)?:\d+:\d+/) || [])[1] || 'andere';
    window.__raf[modul] = (window.__raf[modul] || 0) + 1;
    return original(rueckruf);
  };
  let verborgen = false;
  Object.defineProperty(Document.prototype, 'visibilityState', { configurable: true, get: () => (verborgen ? 'hidden' : 'visible') });
  Object.defineProperty(Document.prototype, 'hidden', { configurable: true, get: () => verborgen });
  window.__verbergen = (wert) => { verborgen = wert; document.dispatchEvent(new Event('visibilitychange')); };
}

/** Bewegung in einem Zeitfenster: Aufrufe von requestAnimationFrame je Modul und laufende Animationen. */
async function bewegung(seite, ms = 1000) {
  await seite.evaluate(() => { window.__raf = {}; });
  await seite.waitForTimeout(ms);
  return seite.evaluate(() => ({
    raf: { ...window.__raf },
    animationen: document.getAnimations().filter((a) => a.playState === 'running').map((a) => {
      const ziel = a.effect?.target;
      return `${a.animationName || a.transitionProperty || 'Animation'} an ${ziel?.id || ziel?.getAttribute?.('class') || '?'}`;
    }),
  }));
}

// Live-Szene: Werte-Chips (Zahl und Einheit, verborgene als null), Sonnenbahn mit Auf- und Untergang, Sonne
function szeneLesen() {
  const c = document.querySelector('#live-szene');
  const chips = {};
  for (const art of ['solar', 'netz', 'wallbox', 'haus', 'speicher']) {
    const el = c.querySelector(`.sz-chip-${art}`);
    chips[art] = !el || el.hidden ? null : `${el.querySelector('.sz-zahl').textContent} ${el.querySelector('.sz-einheit').textContent}`;
  }
  const zeit = (art) => { const e = c.querySelector(`.sz-zeit-${art}`); return e && !e.hidden ? e.textContent.trim() : null; };
  const punkte = (sel) => ((c.querySelector(sel)?.getAttribute('d') || '').match(/[ML]/g) || []).length;
  return {
    rolle: c.getAttribute('role') || '',
    label: c.getAttribute('aria-label') || '',
    chips,
    bahn: punkte('.sz-bahn'),
    bahn_gelaufen: punkte('.sz-bahn-lauf'),
    bahn_sichtbar: c.querySelector('.sz-bahn-gruppe')?.getAttribute('visibility') || '',
    sonne: c.querySelector('.sz-sonne')?.getAttribute('visibility') || '',
    aufgang: zeit('auf'),
    untergang: zeit('unter'),
  };
}

// Story, erste Folie: sichtbare Legende des Sonnenjahr-Rings, Beschreibung für Bildschirmleser, gemalte Punkte
function ringLesen() {
  const rahmen = document.querySelector('.rb-rahmen[data-folie="intro"]');
  const legende = [...(rahmen?.querySelectorAll('.rb-legende-lang, .rb-legende-kurz') || [])]
    .filter((el) => getComputedStyle(el).display !== 'none').map((el) => el.textContent.trim());
  const leinwand = document.querySelector('.rb-ring-leinwand');
  let gemalt = 0;
  if (leinwand?.width && leinwand.height) {
    const daten = leinwand.getContext('2d').getImageData(0, 0, leinwand.width, leinwand.height).data;
    for (let i = 3; i < daten.length; i += 16) if (daten[i] > 0) gemalt += 1;
  }
  return {
    legende,
    beschreibung: [...(rahmen?.querySelectorAll('.rb-sr') || [])].map((el) => el.textContent.trim())
      .find((t) => t.startsWith('Grafik')) || '',
    ring_an: !!document.querySelector('.rb-ring:not(.ist-aus)'),
    gemalt,
  };
}

// „Meilensteine“ statt „Abzeichen“: sichtbarer Text (samt Text nur für Bildschirmleser) und Namen
function woerter() {
  const merkmale = ['aria-label', 'title', 'alt', 'aria-description', 'aria-roledescription'];
  const namen = [...document.querySelectorAll(merkmale.map((m) => `[${m}]`).join(', '))]
    .map((el) => merkmale.map((m) => el.getAttribute(m) || '').join(' '));
  return {
    abzeichen_text: /Abzeichen/i.test(document.body.innerText),
    abzeichen_namen: namen.filter((t) => /Abzeichen/i.test(t)),
    ueberschriften: [...document.querySelectorAll('#einblicke h2, #einblicke h3')].map((el) => el.textContent.trim()),
  };
}

function tabLeiste() {
  const stil = getComputedStyle(document.querySelector('nav.tabs'));
  return { hintergrund: stil.backgroundColor, weichzeichner: stil.backdropFilter || 'none', deckkraft: stil.opacity };
}

// Heute: Kacheln (Ertrag, Autarkie …) und Bilanz (Erzeugt, Verbraucht …) des angezeigten Tags
function heuteWerte() {
  const kpis = Object.fromEntries([...document.querySelectorAll('#tag-kpis .kpi')]
    .map((k) => [k.dataset.kpi.replace(/­/g, ''), k.querySelector('.zahl').textContent.trim()]));
  const bilanz = Object.fromEntries([...document.querySelectorAll('#tag-bilanz .bilanz-zeile')]
    .map((z) => [z.querySelector('dt').textContent.trim(), z.querySelector('dd').textContent.trim()]));
  return { iso: document.querySelector('#tag-inhalt')?.dataset.iso || '', kpis, bilanz };
}

// Monat: gewählter Tag (beim Öffnen heute), seine Werte unter dem Diagramm und seine Zeile in der Tabelle
function monatWerte() {
  const auswahl = document.querySelector('#monat-auswahl');
  const tag = document.querySelector('#monat-diagramm .d-balken.ist-auswahl')?.dataset.tag || '';
  const werte = Object.fromEntries([...auswahl.querySelectorAll('.tag-detail-werte > span')]
    .map((s) => [s.firstChild.textContent.trim(), s.querySelector('strong').textContent.trim()]));
  const zeile = [...document.querySelectorAll('#monat-tabelle tbody tr')]
    .find((z) => (z.querySelector('th').textContent.match(/(\d+)\./) || [])[1] === tag);
  return {
    titel: (auswahl.querySelector('.tag-detail-titel')?.textContent || '').trim(),
    tag,
    werte,
    tabelle: zeile ? [...zeile.children].map((c) => c.textContent.trim()) : [],
  };
}

// Ein Halt des Tastatur-Rundgangs: sichtbar fokussiert? Anteil zwischen Kopfzeile und Tab-Leiste in Prozent
function fokusHalt() {
  const a = document.activeElement;
  const kopf = document.querySelector('.kopf');
  const tabs = document.querySelector('nav.tabs');
  if (!a || a === document.body || kopf.contains(a) || tabs.contains(a)) return { rand: true };
  const b = a.getBoundingClientRect();
  const frei = Math.min(b.bottom, tabs.getBoundingClientRect().top) - Math.max(b.top, kopf.getBoundingClientRect().bottom);
  const stil = getComputedStyle(a);
  const ring = (stil.outlineStyle !== 'none' && parseFloat(stil.outlineWidth) > 0) || stil.boxShadow !== 'none';
  return {
    el: `${a.tagName.toLowerCase()}${a.id ? `#${a.id}` : ''}.${String(a.className?.baseVal ?? a.className ?? '').split(' ')[0]}`,
    fokus_sichtbar: a.matches(':focus-visible') && ring,
    frei: b.height ? Math.round((Math.max(0, frei) / b.height) * 100) : 0,
  };
}

async function anmelden(seite) {
  await seite.fill('#login-benutzer', 'demo');
  await seite.fill('#login-passwort', 'demo');
  await seite.click('#login-knopf');
  await seite.waitForSelector('#app:not([hidden])');
  await seite.waitForFunction(bereit, 'live');
  await seite.waitForSelector('#einblicke-bereich:not([hidden]) .eb-karte');
}

/** Nach Klicks: warten, bis kein Übergang mehr läuft und die Live-Ansicht samt Einblicken steht. */
async function ruhig(seite) {
  await seite.waitForFunction(() => !document.documentElement.dataset.richtung);
  await seite.waitForFunction(bereit, 'live');
  await seite.waitForSelector('#einblicke-bereich:not([hidden]):not([aria-busy]) .eb-karte');
}

async function storyIntro(seite) {
  await seite.click('#solarjahr');
  await seite.waitForSelector('.rb[role="dialog"] .rb-rahmen[data-folie="intro"]');
  return {
    titel: await seite.getAttribute('.rb[role="dialog"]', 'aria-label'),
    meta: ((await seite.textContent('.rb-intro-meta')) || '').trim(),
  };
}

async function storyZu(seite) {
  await seite.keyboard.press('Escape');
  await seite.waitForSelector('.rb', { state: 'detached' });
}

/** Story per Skript öffnen (ohne Scrollen: die Szene bleibt im Bild) und auf die erste Folie warten. */
async function storyAuf(seite) {
  await seite.evaluate(() => document.querySelector('#solarjahr').click());
  await seite.waitForSelector('.rb[role="dialog"] .rb-rahmen[data-folie="intro"]');
}

async function ansicht(seite, name) {
  await seite.click(`.tab[data-ansicht="${name}"]`);
  await seite.waitForSelector(`#ansicht-${name}:not([hidden])`);
  if (name === 'live') await ruhig(seite);
  else {
    await seite.waitForFunction(() => !document.documentElement.dataset.richtung);
    await seite.waitForFunction(bereit, name);
  }
}

/** Tastatur-Rundgang durch eine Ansicht: vorwärts ab ihrem Titel bzw. rückwärts ab der Tab-Leiste. */
async function fokusRundgang(seite, name, richtung) {
  if (richtung === 'Tab') {
    await seite.evaluate(() => window.scrollTo(0, 0));
    await seite.focus(`#${TITEL[name]}`);
  } else {
    await seite.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await seite.focus('nav.tabs .tab');
  }
  const stopps = [];
  for (let i = 0; i < 80; i += 1) {
    await seite.keyboard.press(richtung);
    const halt = await seite.evaluate(fokusHalt);
    if (halt.rand) break;
    stopps.push(halt);
  }
  return stopps;
}

/** Heute/Monat per Tastatur zurück und wieder vor: Der dabei gesperrte Knopf gibt den Fokus an den Gegenknopf. */
async function blaettern(seite, name, kurz) {
  await ansicht(seite, name);
  const merkmal = name === 'heute' ? ['#tag-inhalt', 'iso'] : ['#monat-inhalt', 'monat'];
  const start = await seite.evaluate(([sel, k]) => document.querySelector(sel).dataset[k] || '', merkmal);
  const warte = (gleich) => seite.waitForFunction(([[sel, k], wert, soll]) => {
    const jetzt = document.querySelector(sel).dataset[k] || '';
    return soll ? jetzt === wert : jetzt !== '' && jetzt !== wert;
  }, [merkmal, start, gleich]);
  await seite.focus(`#${kurz}-zurueck`);
  await seite.keyboard.press('Enter');
  await warte(false);
  await seite.focus(`#${kurz}-vor`);
  await seite.keyboard.press('Enter');
  await warte(true);
  return seite.evaluate((k) => ({
    vor_gesperrt: document.querySelector(`#${k}-vor`).disabled,
    fokus: document.activeElement?.id || document.activeElement?.tagName || '',
  }), kurz);
}

/** Meilenstein-Details per Tastatur: Enter öffnet das Blatt, Fokus darin, Esc schließt, Fokus zurück. */
async function meilensteinBlatt(seite) {
  const knopf = seite.locator('#einblicke .eb-abz').first();
  await knopf.scrollIntoViewIfNeeded();
  await knopf.focus();
  await seite.evaluate(() => { document.activeElement.dataset.qaAusloeser = 'ja'; });
  await seite.keyboard.press('Enter');
  await seite.waitForSelector('dialog.eb-blatt[open]');
  await seite.waitForTimeout(400);   // Einblenden
  const blatt = await seite.evaluate(() => {
    const d = document.querySelector('dialog.eb-blatt[open]');
    return {
      fokus_drin: d.contains(document.activeElement),
      titel: (document.getElementById(d.getAttribute('aria-labelledby'))?.textContent || '').trim(),
      abzeichen: /Abzeichen/i.test(d.innerText),
    };
  });
  await seite.keyboard.press('Escape');
  await seite.waitForSelector('dialog.eb-blatt[open]', { state: 'detached' });
  blatt.fokus_zurueck = await seite.evaluate(() => document.activeElement?.dataset.qaAusloeser === 'ja');
  return blatt;
}

function beobachte(seite, ergebnis, zustand, kontext) {
  seite.on('console', (m) => {
    if (m.type() === 'error') {
      ergebnis.ereignisse.push({ art: 'konsole', kontext, phase: zustand.phase, text: m.text(), url: m.location().url || '' });
    }
  });
  seite.on('pageerror', (e) => ergebnis.ereignisse.push({ art: 'seitenfehler', kontext, phase: zustand.phase, text: String(e), url: '' }));
  seite.on('response', (r) => {
    if (r.status() >= 400) {
      ergebnis.ereignisse.push({ art: 'http', kontext, phase: zustand.phase, text: `${r.request().method()} ${r.status()}`, url: r.url(), status: r.status() });
    }
  });
}

async function kontextA(browser, basis, ergebnis) {
  const zustand = { phase: 'start' };
  const kontext = await browser.newContext({ viewport: ANSICHT });
  const seite = await kontext.newPage();
  beobachte(seite, ergebnis, zustand, 'A');
  const kontaktAbrufe = [];
  seite.on('request', (r) => { if (new URL(r.url()).pathname === '/api/kontakt') kontaktAbrufe.push(zustand.phase); });
  try {
    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    zustand.phase = 'angemeldet';
    await anmelden(seite);

    // Schneller Wechsel im selben Augenblick (Doppeltipp, Tastatur-Wiederholung): die letzte Wahl gilt
    const klicke = (ids) => seite.evaluate((liste) => {
      for (const id of liste) document.querySelector(`.anlage-chip[data-anlage="${id}"]`).click();
    }, ids);
    ergebnis.schnellwechsel = {};
    await klicke(['demo-2', 'demo-1']);
    await ruhig(seite);
    ergebnis.schnellwechsel.hin_und_zurueck = await seite.evaluate(anlagenZustand);
    await klicke(['demo-2', 'demo-1', 'demo-2']);
    await ruhig(seite);
    ergebnis.schnellwechsel.dreimal = await seite.evaluate(anlagenZustand);
    await seite.click('.anlage-chip[data-anlage="demo-1"]');
    await seite.waitForSelector('.anlage-chip[data-anlage="demo-1"][aria-checked="true"]');
    await ruhig(seite);

    ergebnis.rekord_zeitraum = await seite.evaluate(rekordTexte);
    ergebnis.rueckblick_grenzen = await seite.evaluate(rueckblickGrenzen);
    ergebnis.szene = await seite.evaluate(szeneZustaende);

    // Story: Server meldet 503 (Verlauf wird noch geladen) → Hinweis, „Erneut versuchen“ klappt danach
    const jahrPfad = /\/api\/anlagen\/[^/]+\/jahr(\?|$)/;
    await seite.route(jahrPfad, (route) => route.fulfill({
      status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Datenquelle nicht erreichbar' }),
    }));
    zustand.phase = 'rueckblick_503';
    await seite.click('#solarjahr');
    await seite.waitForSelector('.rb .rb-status--fehler');
    const r503 = { text: ((await seite.textContent('.rb .rb-status--fehler .rb-status-text')) || '').trim() };
    await seite.unroute(jahrPfad);
    zustand.phase = 'angemeldet';
    await seite.click('.rb .rb-status--fehler .rb-knopf--primaer');
    await seite.waitForSelector('.rb .rb-rahmen[data-folie="intro"]');
    r503.danach = await seite.getAttribute('.rb-rahmen', 'data-folie');
    await storyZu(seite);
    await seite.waitForTimeout(300);
    r503.verlauf_story = await seite.evaluate(() => !!history.state?.fixpvRueckblick);
    ergebnis.rueckblick_503 = r503;

    // Offline und wieder online
    zustand.phase = 'offline';
    await kontext.setOffline(true);
    await seite.waitForSelector('#offline-banner:not([hidden])');
    const offline = { banner: true };
    await seite.click('.tab[data-ansicht="heute"]');
    await seite.waitForSelector('#ansicht-heute:not([hidden])');
    await seite.click('.tab[data-ansicht="live"]');
    await seite.waitForSelector('#ansicht-live:not([hidden])');
    await kontext.setOffline(false);
    zustand.phase = 'angemeldet';
    await seite.waitForSelector('#offline-banner', { state: 'hidden' });
    await seite.waitForFunction(bereit, 'live');
    offline.wieder_online = true;
    ergebnis.offline = offline;

    // Sitzung läuft ab, dann Anlagenwechsel: mehrere Abrufe bekommen 401 – der Hinweis muss bleiben
    await kontext.clearCookies();
    zustand.phase = 'sitzung_weg';
    await seite.click('.anlage-chip[data-anlage="demo-2"]');
    await seite.waitForSelector('#login:not([hidden])');
    await seite.waitForTimeout(1000);   // alle übrigen Abrufe des Wechsels laufen in die 401
    ergebnis.sitzung_wechsel = await seite.evaluate(loginZustand);
    ergebnis.sitzung_wechsel.kontakt_abrufe = kontaktAbrufe.filter((p) => p === 'sitzung_weg').length;
    zustand.phase = 'angemeldet';
    await anmelden(seite);
    ergebnis.sitzung_wechsel.danach = await seite.evaluate(anlagenZustand);

    // Sitzung läuft ab, dann Story öffnen: Story schließt, Hintergrund wieder bedienbar, Hinweis sichtbar
    await kontext.clearCookies();
    zustand.phase = 'sitzung_weg';
    await seite.click('#solarjahr');
    await seite.waitForSelector('#login:not([hidden])');
    await seite.waitForSelector('.rb', { state: 'detached' });
    await seite.waitForTimeout(500);
    ergebnis.sitzung_story = await seite.evaluate(loginZustand);
    zustand.phase = 'angemeldet';
    await anmelden(seite);

    await seite.click('.tab[data-ansicht="meldungen"]');   // „Abmelden“ steht unter den Meldungen
    await seite.waitForSelector('#ansicht-meldungen:not([hidden])');
    zustand.phase = 'abgemeldet';
    await seite.click('#abmelden');
    await seite.waitForSelector('#login:not([hidden])');
    await seite.waitForTimeout(300);
    ergebnis.abgemeldet = await seite.evaluate(loginZustand);
  } catch (fehler) {
    ergebnis.ablauf_fehler = `A/${zustand.phase}: ${fehler}`;
  } finally {
    await kontext.close();
  }
}

async function kontextB(browser, basis, ergebnis) {
  const zustand = { phase: 'start' };
  const kontext = await browser.newContext({ viewport: ANSICHT, timezoneId: 'America/New_York' });
  await kontext.clock.setSystemTime(new Date('2026-01-15T10:00:00+01:00'));   // Wien: Donnerstag, 15. Jänner, 10 Uhr
  const seite = await kontext.newPage();
  beobachte(seite, ergebnis, zustand, 'B');
  const jahrAbrufe = [];
  const einblickeAbrufe = [];
  seite.on('request', (r) => {
    const url = new URL(r.url());
    if (url.pathname.endsWith('/jahr')) jahrAbrufe.push(`${url.pathname}${url.search}`);
    if (url.pathname.endsWith('/einblicke')) einblickeAbrufe.push(url.pathname);
  });
  const jaenner = {};
  ergebnis.jaenner = jaenner;
  try {
    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    zustand.phase = 'angemeldet';
    await anmelden(seite);
    jaenner.knopf = !(await seite.evaluate(() => document.querySelector('#solarjahr').hidden));
    jaenner.knopf_jahr = ((await seite.textContent('#solarjahr-jahr')) || '').trim();
    jaenner.demo1 = await storyIntro(seite);
    await storyZu(seite);

    await seite.click('.anlage-chip[data-anlage="demo-2"]');
    await seite.waitForSelector('.anlage-chip[data-anlage="demo-2"][aria-checked="true"]');
    await ruhig(seite);
    jaenner.demo2 = await storyIntro(seite);
    await storyZu(seite);
    jaenner.abrufe = jahrAbrufe.slice();

    // Einblicke-Timer: nach 10 Minuten in der Live-Ansicht neu holen
    const vorher = einblickeAbrufe.length;
    const neu = seite.waitForRequest((r) => new URL(r.url()).pathname.endsWith('/einblicke'), { timeout: 15000 })
      .catch(() => null);
    await seite.clock.fastForward('10:30');
    await neu;
    jaenner.einblicke_neu_geholt = einblickeAbrufe.length > vorher;
    await seite.waitForFunction(bereit, 'live');
  } catch (fehler) {
    ergebnis.ablauf_fehler = `B/${zustand.phase}: ${fehler}`;
  } finally {
    await kontext.close();
  }
}

async function kontextC(browser, basis, ergebnis) {
  const zustand = { phase: 'start' };
  const kontext = await browser.newContext({ viewport: ANSICHT });
  await kontext.clock.setFixedTime(new Date('2026-12-15T13:30:00+01:00'));   // Wien: Dienstag, 15. Dezember, 13:30
  await kontext.addInitScript(zaehlerEinbauen);
  const seite = await kontext.newPage();
  beobachte(seite, ergebnis, zustand, 'C');
  const antworten = {};
  seite.on('response', async (r) => {
    const pfad = new URL(r.url()).pathname;
    if (r.status() !== 200 || !/^\/api\/anlagen\/[^/]+\/(live|jahr)$/.test(pfad)) return;
    try { antworten[pfad] = await r.json(); } catch { /* Seite schon weiter */ }
  });
  const d = {};
  ergebnis.design = d;
  try {
    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    // Passwort-Umschalter: fester Name, der Zustand steckt in aria-pressed
    const umschalter = () => seite.evaluate(() => {
      const k = document.querySelector('#passwort-zeigen');
      return { typ: document.querySelector('#login-passwort').type, gedrueckt: k.getAttribute('aria-pressed'), name: k.getAttribute('aria-label') };
    });
    d.passwort = [await umschalter()];
    for (let i = 0; i < 2; i += 1) {
      await seite.click('#passwort-zeigen');
      d.passwort.push(await umschalter());
    }
    zustand.phase = 'angemeldet';
    await anmelden(seite);
    d.fokus_nach_login = await seite.evaluate(() => document.activeElement?.id || document.activeElement?.tagName || '');

    // Szene: Sonnenbahn und Werte-Chips (neue Werte zählen 0,9 s hoch)
    await seite.waitForTimeout(1500);
    d.szene = await seite.evaluate(szeneLesen);
    d.live = antworten['/api/anlagen/demo-1/live'] || null;

    // Bildschleife der Szene: läuft im Bild, ruht außer Sicht, im Hintergrund und unter der Story
    const schleife = {};
    d.schleife = schleife;
    schleife.sichtbar = await bewegung(seite);
    await seite.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await seite.waitForTimeout(500);
    schleife.ausser_sicht = await bewegung(seite);
    await seite.evaluate(() => window.scrollTo(0, 0));
    await seite.waitForTimeout(500);
    await seite.evaluate(() => window.__verbergen(true));
    schleife.verborgen = await bewegung(seite);
    await seite.evaluate(() => window.__verbergen(false));
    await seite.waitForTimeout(300);

    // Story: Sonnenjahr-Ring aus `tage` (ein Strahl je Tag), die Szene darunter ruht
    await storyAuf(seite);
    schleife.unter_story = await bewegung(seite, 1500);
    d.ring = { tage: (antworten['/api/anlagen/demo-1/jahr']?.tage || []).length, mit_tagen: await seite.evaluate(ringLesen) };
    await storyZu(seite);
    await seite.evaluate(() => window.scrollTo(0, 0));
    await seite.waitForTimeout(500);
    schleife.danach = await bewegung(seite);

    // Rückfall ohne `tage` (z. B. älterer Server): je Monat ein Bogen
    const jahrPfad = /\/api\/anlagen\/[^/]+\/jahr(\?|$)/;
    await seite.route(jahrPfad, async (route) => {
      const antwort = await route.fetch();
      const daten = await antwort.json();
      delete daten.tage;
      await route.fulfill({ response: antwort, json: daten });
    });
    await storyAuf(seite);
    await seite.waitForTimeout(1500);
    d.ring.ohne_tage = await seite.evaluate(ringLesen);
    await storyZu(seite);
    await seite.unroute(jahrPfad);

    // Meilensteine: Überschrift, Details als Blatt per Tastatur
    d.woerter = await seite.evaluate(woerter);
    d.meilenstein_blatt = await meilensteinBlatt(seite);

    // Tab-Leiste deckend (nichts Lesbares hängt an backdrop-filter), hell und dunkel
    d.tab_leiste = { hell: await seite.evaluate(tabLeiste) };
    await seite.emulateMedia({ colorScheme: 'dark' });
    d.tab_leiste.dunkel = await seite.evaluate(tabLeiste);
  } catch (fehler) {
    ergebnis.ablauf_fehler ||= `C/${zustand.phase}: ${fehler}`;
  } finally {
    await kontext.close();
  }
}

async function kontextD(browser, basis, ergebnis) {
  const zustand = { phase: 'start' };
  const kontext = await browser.newContext({ viewport: ANSICHT, reducedMotion: 'reduce' });
  await kontext.addInitScript(zaehlerEinbauen);
  const seite = await kontext.newPage();
  beobachte(seite, ergebnis, zustand, 'D');
  const r = { fokus: { normal: {}, gross: {} } };
  ergebnis.ruhig = r;
  try {
    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    zustand.phase = 'angemeldet';
    await anmelden(seite);
    for (const name of ['live', 'heute', 'monat', 'meldungen']) {
      if (name !== 'live') await ansicht(seite, name);   // erst Heute, dann Monat: wie beim Kunden
      await seite.waitForTimeout(500);
      r[name] = { bewegung: await bewegung(seite), woerter: await seite.evaluate(woerter) };
      if (name === 'heute') r.heute.werte = await seite.evaluate(heuteWerte);
      if (name === 'monat') r.monat.werte = await seite.evaluate(monatWerte);
      for (const richtung of ['Tab', 'Shift+Tab']) r.fokus.normal[`${name} ${richtung}`] = await fokusRundgang(seite, name, richtung);
    }
    r.blaettern = { heute: await blaettern(seite, 'heute', 'tag'), monat: await blaettern(seite, 'monat', 'monat') };

    await ansicht(seite, 'live');
    await storyAuf(seite);
    await seite.waitForTimeout(500);
    r.story = { bewegung: await bewegung(seite) };
    await storyZu(seite);

    // Große Schrift (Browser-Einstellung 150 %): Kopfzeile und Tab-Leiste wachsen mit
    const cdp = await kontext.newCDPSession(seite);
    await cdp.send('Page.setFontSizes', { fontSizes: { standard: 24, fixed: 20 } });
    for (const name of ['live', 'heute']) {
      if (name !== 'live') await ansicht(seite, name);
      await seite.waitForTimeout(300);
      for (const richtung of ['Tab', 'Shift+Tab']) r.fokus.gross[`${name} ${richtung}`] = await fokusRundgang(seite, name, richtung);
    }
  } catch (fehler) {
    ergebnis.ablauf_fehler ||= `D/${zustand.phase}: ${fehler}`;
  } finally {
    await kontext.close();
  }
}

// Merker, wie sie die App anlegt (Anlage, gezeigte Feier, Meilensteine, weggeklickter Tipp, iOS-Hinweis), und ein
// fremder Schlüssel derselben Herkunft
function merkerSetzen() {
  const werte = {
    'fixpv.ios-hinweis': 'weg', 'fixpv.anlage': 'demo-2', 'fixpv.feier.demo-1.2026-12-15': '1',
    'fixpv.abzeichen.demo-1': '["erste_mwh"]', 'fixpv.tipp.jetzt_verbrauchen.2026-12-15': 'weg', 'andere.app': '1',
  };
  for (const [schluessel, wert] of Object.entries(werte)) localStorage.setItem(schluessel, wert);
}
function merkerLesen() { return Object.keys(localStorage).sort(); }

async function kontextE(browser, basis, ergebnis) {
  const zustand = { phase: 'start' };
  const kontext = await browser.newContext({ viewport: ANSICHT });
  const seite = await kontext.newPage();
  beobachte(seite, ergebnis, zustand, 'E');
  const m = {};
  ergebnis.merker = m;
  try {
    await seite.goto(`${basis}/`);
    await seite.waitForSelector('#login:not([hidden])');
    zustand.phase = 'angemeldet';
    await anmelden(seite);

    // „Abmelden“ unter den Meldungen
    await seite.evaluate(merkerSetzen);
    await ansicht(seite, 'meldungen');
    zustand.phase = 'abgemeldet';
    await seite.click('#abmelden');
    await seite.waitForSelector('#login:not([hidden])');
    await seite.waitForTimeout(500);   // späte Abrufe dürften nichts mehr anlegen
    m.abmelden = await seite.evaluate(merkerLesen);
    m.adresse_nach_abmelden = await seite.evaluate(() => location.hash);

    // Gleich wieder anmelden, ohne neu zu laden: Wer sich bewusst abgemeldet hat, beginnt wieder bei „Live“
    // (anmelden() wartet auf die Live-Ansicht)
    zustand.phase = 'wieder_angemeldet';
    await anmelden(seite);
    m.ansicht_nach_anmelden = await seite.evaluate(() => location.hash || 'live');

    // Sitzung läuft ab, der nächste Abruf bekommt 401
    await seite.evaluate(merkerSetzen);
    await kontext.clearCookies();
    zustand.phase = 'sitzung_weg';
    await seite.click('.anlage-chip[data-anlage="demo-2"]');   // holt neue Werte (Heute liegt schon im Speicher)
    await seite.waitForSelector('#login:not([hidden])');
    await seite.waitForTimeout(500);
    m.abgelaufen = await seite.evaluate(merkerLesen);
  } catch (fehler) {
    ergebnis.ablauf_fehler ||= `E/${zustand.phase}: ${fehler}`;
  } finally {
    await kontext.close();
  }
}

async function main(basis) {
  let browser;
  try {
    browser = await chromium.launch();
  } catch (fehler) {
    process.stdout.write(JSON.stringify({ start_fehler: String(fehler) }));
    process.exit(2);
  }
  const ergebnis = { ereignisse: [] };
  try {
    await kontextA(browser, basis, ergebnis);
    if (!ergebnis.ablauf_fehler) await kontextB(browser, basis, ergebnis);
    if (!ergebnis.ablauf_fehler) await kontextE(browser, basis, ergebnis);
    // C und D sind unabhängig voneinander: gleichzeitig (spart rund 15 s)
    if (!ergebnis.ablauf_fehler) await Promise.all([kontextC(browser, basis, ergebnis), kontextD(browser, basis, ergebnis)]);
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(ergebnis));
}

main(process.argv[2]).catch((fehler) => {
  process.stderr.write(String(fehler && fehler.stack || fehler));
  process.exit(1);
});
