// Randfälle der WOW-Runde im Browser, aufgerufen von test_frontend_qa.py:
//   node tests/browser_qa.js http://127.0.0.1:<port>
// Kontext A (echte Uhr): schneller Anlagenwechsel (letzte Wahl gilt), Rekord-Zeitraum der Feier-Karte, Live-Szene
// ohne/mit veralteten Werten und Speicher/Wallbox aus den Live-Werten,
// Rückblick-Zeitraum in Wiener Zeit (1.12., Jahreswechsel, 1.2.), Story bei 503 und „Erneut versuchen“,
// offline/online, abgelaufene Sitzung beim Anlagenwechsel und beim Öffnen der Story, Abmelden.
// Kontext B (Uhr auf 15.1.2026, Gerät in New York): Jänner zeigt das Vorjahr (Knopf, Abruf, Zeitraum bei
// Inbetriebnahme mitten im Jahr), Einblicke werden nach 10 Minuten neu geholt.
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
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(ergebnis));
}

main(process.argv[2]).catch((fehler) => {
  process.stderr.write(String(fehler && fehler.stack || fehler));
  process.exit(1);
});
