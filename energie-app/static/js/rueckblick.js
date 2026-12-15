/* FIX PV Energie-App – „Ihr Solarjahr" als Story (WOW-Runde, Modul Rückblick)

   Idee: Ein Jahr wie ein Sonnentag über Vorarlberg. Die Sonne wandert mit den Folien über den
   Himmel – Morgengrauen beim Intro, Mittag beim stärksten Tag, Goldene Stunde beim Vorteil (dort
   wird sie zur Münze), Abendrot beim Klima, Nacht beim Dank. Berge und Himmel färben sich mit.
   Jede Folie stellt ihre eigene Illustration auf dieselbe Landschaft: Haus, Straße mit E-Auto,
   Monatssäulen, Wald, Sternenhimmel mit Polarlicht in Markengrün.

   Schnittstelle (VERTRAG-WOW.md):
     rueckblickAnbieten(heute, { demo, anlage }) → true vom 1.12. bis 31.1. (Wiener Zeit) oder im Demo-Modus;
                                                  mit `anlage` zusätzlich false, wenn sie erst danach in Betrieb ging
     oeffneRueckblick({ anlage, jahr, holeJson, kontakt, beimSchliessen }) → Promise<{ schliessen() }>
   Zusätzlich: rueckblickJahr(heute) → das passende Jahr (im Jänner das Vorjahr).

   CSP: kein innerHTML, keine <style>-Elemente, Bilder nur von 'self' (Logo). Das Teilbild wird per
   Canvas gezeichnet und als Datei geteilt bzw. über <a download> mit Blob-URL gespeichert (kein
   <img src="blob:…"> nötig). static/css/rueckblick.css lädt das Modul selbst, falls die Seite es
   nicht schon verlinkt. Zahlen: alles Geschätzte mit „ca.“ und genannter Annahme. */

import { h, s, zahl, euro, monatName, datumLang, hochzaehlen, reduzierteBewegung, tippen, TZ } from './format.js';

const CSS_URL = new URL('../css/rueckblick.css', import.meta.url).href;
const LOGO_URL = new URL('../logo.png', import.meta.url).href;                 // schwarze Schrift (Teilbild, auf Weiß)
const LOGO_HELL_URL = new URL('../icons/logo-dunkel.png', import.meta.url).href; // helle Schrift für dunklen Grund

const DAUER_MS = 6000;                 // automatisches Weiterblättern je Folie
const AUTO_KWH_JE_100KM = 18;          // Annahme E-Auto, wird auf der Folie genannt
const ERDUMFANG_KM = 40075;            // Äquator
const WOCHENTAGE = ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag'];
const MONATSKUERZEL = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];
const SCHRIFT = 'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
const FOKUSSIERBAR = 'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';

// ====================================================================== Öffentliche Schnittstelle

/** Jahr, das der Rückblick zeigt: im Jänner das Vorjahr, sonst das laufende Jahr (Wiener Zeit). */
export function rueckblickJahr(heute = new Date()) {
  const { jahr, monat } = wienerDatum(gueltig(heute));
  return monat === 1 ? jahr - 1 : jahr;
}

/** true vom 1. Dezember bis 31. Jänner oder im Demo-Modus. */
export function rueckblickAnbieten(heute = new Date(), { demo = false, anlage = null } = {}) {
  const datum = gueltig(heute);
  const { monat } = wienerDatum(datum);
  if (!demo && monat !== 12 && monat !== 1) return false;
  const seit = Number(String(anlage?.inbetriebnahme || '').slice(0, 4));
  return !(seit && seit > rueckblickJahr(datum));
}

let offen = null;

/** Öffnet die Story als Vollbild-Dialog. Löst auf, sobald der Dialog offen ist; Laden und Fehler zeigt er selbst. */
export async function oeffneRueckblick({ anlage, jahr, holeJson, kontakt = null, beimSchliessen = null } = {}) {
  if (offen) return offen.steuerung;
  const story = new Story({ anlage, jahr: Number(jahr) || rueckblickJahr(), holeJson, kontakt, beimSchliessen });
  offen = story;
  try {
    await story.oeffnen();
  } catch (fehler) {
    story.schliessen();
    throw fehler;
  }
  return story.steuerung;
}

// ====================================================================== Hilfen

const fWien = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, year: 'numeric', month: 'numeric', day: 'numeric' });
function wienerDatum(datum) {
  const t = {};
  for (const { type, value } of fWien.formatToParts(datum)) t[type] = Number(value);
  return { jahr: t.year, monat: t.month, tag: t.day };
}
function gueltig(datum) {
  return datum instanceof Date && !Number.isNaN(datum.getTime()) ? datum : new Date();
}
const istZahl = Number.isFinite;
const fFaktor = new Intl.NumberFormat('de-AT', { maximumFractionDigits: 3 });
/** CO₂-Faktor je kWh: 0,123 kg → „123 g“, 1,25 kg → „1,25 kg“. */
const co2Faktor = (kg) => (kg < 1 ? `${fFaktor.format(Math.round(kg * 1000))}\u00A0g` : `${fFaktor.format(kg)}\u00A0kg`);
const mitCo2Zeichen = (text) => String(text || '').replace(/CO2/g, 'CO₂');
const isoMonat = (iso) => Number(String(iso || '').slice(5, 7));
function wochentag(iso) {
  const [j, m, t] = String(iso || '').slice(0, 10).split('-').map(Number);
  return WOCHENTAGE[new Date(Date.UTC(j, m - 1, t)).getUTCDay()] || '';
}
const warte = (ms) => new Promise((fertig) => setTimeout(fertig, ms));
const ganzOderKomma = (x) => zahl(x, Number.isInteger(Math.round(x * 10) / 10) ? 0 : 1);

let cssVersprechen = null;
/** Lädt rueckblick.css einmal nach (CSP style-src-elem 'self' erlaubt <link>). */
function ladeCss() {
  if (cssVersprechen) return cssVersprechen;
  const vorhanden = [...document.querySelectorAll('link[rel="stylesheet"]')]
    .find((l) => l.href.split(/[?#]/)[0] === CSS_URL);
  const link = vorhanden || h('link', { rel: 'stylesheet', href: CSS_URL });
  cssVersprechen = (vorhanden && vorhanden.sheet) ? Promise.resolve() : new Promise((fertig) => {
    link.addEventListener('load', fertig, { once: true });
    link.addEventListener('error', fertig, { once: true });
    setTimeout(fertig, 4000);
  });
  if (!vorhanden) document.head.append(link);
  return cssVersprechen;
}

function ladeBild(url) {
  return new Promise((fertig, fehler) => {
    const bild = new Image();
    bild.onload = () => fertig(bild);
    bild.onerror = () => fehler(new Error(`Bild nicht geladen: ${url}`));
    bild.src = url;
  });
}

const IKONEN = {
  zu: ['M6 6l12 12M18 6 6 18'],
  pause: ['M9 5.5v13M15 5.5v13'],
  abspielen: ['M8 5.5v13l10-6.5z'],
  teilen: ['M12 3.5v11', 'M7.5 8 12 3.5 16.5 8', 'M5.5 12.5v6a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-6'],
  nochmal: ['M4.5 12a7.5 7.5 0 1 0 2.2-5.3', 'M4.5 4.5v4h4'],
  weiter: ['M9.5 6l6 6-6 6'],
  warnung: ['M12 4 2.8 19.5h18.4z', 'M12 10v4.5', 'M12 17.2v.1'],
};
function ikon(name) {
  return s('svg', { class: `rb-ikon rb-ikon--${name}`, viewBox: '0 0 24 24', 'aria-hidden': 'true', focusable: 'false' },
    ...IKONEN[name].map((d) => s('path', { d })));
}

/** Zahl, die hochzählt, ohne dass das Layout springt: Platzhalter mit Endwert, sichtbar die laufende Zahl. */
function zaehler(ziel, formatieren, { dauer = 1500, klasse = '' } = {}) {
  // Bei reduzierter Bewegung steht sofort der Endwert da (kein Aufblitzen der 0).
  const sofort = reduzierteBewegung();
  const lauf = h('span', { class: 'rb-lauf', text: formatieren(sofort ? ziel : 0) });
  const el = h('span', { class: `rb-zaehler ${klasse}`.trim(), 'aria-hidden': 'true' },
    h('span', { class: 'rb-geist', text: formatieren(ziel) }), lauf);
  return {
    el,
    start: (verzoegerung = 0) => (sofort ? Promise.resolve() : warte(verzoegerung).then(() => hochzaehlen(lauf, ziel, { dauer, formatieren }))),
  };
}

/** Verkleinert eine einzeilige Zeile, bis sie in ihren Container passt. */
function passeEin(el) {
  if (!el?.isConnected) return;
  el.style.removeProperty('font-size');
  const platz = el.parentElement.clientWidth;
  const breite = el.scrollWidth;
  if (breite > platz && platz > 0) {
    const groesse = parseFloat(getComputedStyle(el).fontSize);
    el.style.fontSize = `${Math.floor(groesse * (platz / breite) * 0.97)}px`;
  }
}

const ein = (i, extra = '') => ({ class: `rb-ein ${extra}`.trim(), style: `--i:${i}` });

// ====================================================================== Kennzahlen (eine Quelle für Folien und Teilbild)

function kennzahlen(d, anlage, jahr) {
  const summe = d.summe || {};
  const pv = summe.pv_kwh;
  const tage = d.tage_mit_daten > 0 ? d.tage_mit_daten : null;
  const kmRoh = istZahl(pv) ? (pv / AUTO_KWH_JE_100KM) * 100 : NaN;
  const km = kmRoh >= 1000 ? Math.round(kmRoh / 100) * 100 : Math.round(kmRoh / 10) * 10;
  const monate = new Array(12).fill(null);
  for (const m of d.monate || []) {
    const i = isoMonat(m.datum) - 1;
    if (i >= 0 && i < 12 && istZahl(m.pv_kwh)) monate[i] = m.pv_kwh;
  }
  const besterMonat = d.bester_monat && istZahl(d.bester_monat.pv_kwh) ? d.bester_monat : null;
  const co2 = istZahl(d.co2_kg) && d.co2_kg > 0 ? d.co2_kg : null;
  const ganzesJahr = String(d.bis || '') >= `${jahr}-12-31`;
  const ib = String(anlage?.inbetriebnahme || '');
  const von = ib.startsWith(String(jahr)) ? ib : `${jahr}-01-01`;
  return {
    pv,
    pvText: zahl(pv, pv < 100 ? 1 : 0),
    km,
    tage,
    schnitt: tage && istZahl(pv) ? pv / tage : null,
    monate,
    besterMonat,
    besterMonatIndex: besterMonat ? isoMonat(besterMonat.datum) - 1 : -1,
    hatVerbrauch: summe.verbrauch_kwh > 0 && istZahl(summe.autarkie_prozent),
    autarkie: summe.autarkie_prozent,
    eigenverbrauch: summe.eigenverbrauch_prozent,
    vorteil: istZahl(d.vorteil_eur) && d.vorteil_eur > 0 ? d.vorteil_eur : null,
    co2,
    co2Text: co2 === null ? '' : co2 >= 1000 ? `${zahl(co2 / 1000, 1)}\u00A0t` : `${zahl(co2, 0)}\u00A0kg`,
    vorjahr: istZahl(d.vorjahr_pv_kwh) && d.vorjahr_pv_kwh > 0 ? d.vorjahr_pv_kwh : null,
    ganzesJahr,
    zeitraum: ganzesJahr && von.endsWith('-01-01')
      ? `Das ganze Jahr ${jahr}`
      : `${datumLang(von, { jahr: false })} bis ${datumLang(d.bis)}`,
    annahmen: d.annahmen || {},
  };
}

function vorjahrVergleich(k, jahr) {
  if (!k.vorjahr || !istZahl(k.pv)) return null;
  const diff = (k.pv / k.vorjahr - 1) * 100;
  const p = Math.round(Math.abs(diff));
  const vj = jahr - 1;
  if (p < 1) return { text: `Etwa gleich viel wie ${vj}.`, plus: true };
  if (diff > 0) return { text: k.ganzesJahr ? `${p}\u00A0% mehr als ${vj}.` : `Schon jetzt ${p}\u00A0% mehr als im ganzen Jahr ${vj}.`, plus: true };
  return { text: k.ganzesJahr ? `${p}\u00A0% weniger als ${vj}.` : `Zum Vergleich: ${zahl(k.vorjahr)}\u00A0kWh im ganzen Jahr ${vj}.`, plus: false };
}

// ====================================================================== Landschaft (gemeinsame Bühne)

// Koordinaten: viewBox 0 0 400 400, unten bündig (xMidYMax slice); Folien-Requisiten nutzen dasselbe System.
const BERG_FERN = 'M0 250 L18 236 L34 241 L58 214 L72 222 L96 188 L108 196 L122 178 L140 205 L156 198 L172 214 '
  + 'L196 206 L214 220 L232 202 L250 172 L258 180 L266 160 L276 174 L286 152 L298 176 L312 190 L334 184 '
  + 'L352 204 L376 196 L400 212 V400 H0 Z';
const SCHNEELINIE = 'M0 0 H400 V190 L384 194 L370 188 L352 195 L336 189 L318 196 L300 186 L290 191 L276 182 '
  + 'L262 189 L248 183 L232 191 L214 185 L196 193 L176 187 L158 194 L140 187 L124 195 L108 189 L92 196 L74 190 '
  + 'L56 197 L36 191 L18 197 L0 192 Z';
const BERG_MITTE = 'M0 286 C28 270 52 262 84 268 C116 274 132 252 166 250 C200 248 214 268 246 270 '
  + 'C278 272 300 250 336 252 C366 254 384 266 400 262 V400 H0 Z';
const HUEGEL = 'M0 330 C40 318 86 312 132 320 C178 328 206 336 252 330 C298 324 340 306 400 312 V400 H0 Z';
const MODULE = 'M126 262 L150 214 H250 L274 262 Z';
const STRASSE = 'M-40 366 C20 350 84 338 146 344 C208 350 248 360 300 352 C350 344 384 332 450 336';

let idZaehler = 0;

function sternenfeld(anzahl = 54) {
  let x = 20261;
  const zufall = () => ((x = (x * 16807) % 2147483647) / 2147483647);
  return Array.from({ length: anzahl }, (_, i) => s('circle', {
    cx: (zufall() * 100).toFixed(1), cy: (zufall() * 118).toFixed(1),
    r: (0.16 + zufall() * zufall() * 0.62).toFixed(2), style: `--i:${i % 7}`,
  }));
}

function baueBuehne() {
  const id = `rb-${++idZaehler}`;
  const sonne = h('div', { class: 'rb-sonne' },
    h('span', { class: 'rb-sonne-glanz' }),
    h('span', { class: 'rb-sonne-koerper' },
      h('span', { class: 'rb-sonne-scheibe' }),
      h('span', { class: 'rb-muenze' }, h('span', { class: 'rb-muenze-zeichen', text: '€' }))));
  return h('div', { class: 'rb-buehne', 'aria-hidden': 'true' },
    s('svg', { class: 'rb-sterne', viewBox: '0 0 100 200', preserveAspectRatio: 'xMidYMin slice' }, ...sternenfeld()),
    s('svg', { class: 'rb-polarlicht', viewBox: '0 0 100 60', preserveAspectRatio: 'none' },
      s('defs', {},
        s('linearGradient', { id: `${id}-pl1`, x1: 0, y1: 1, x2: 0, y2: 0 },
          s('stop', { offset: 0, 'stop-color': '#B6F59A', 'stop-opacity': 0.62 }),
          s('stop', { offset: 0.18, 'stop-color': '#57B33E', 'stop-opacity': 0.5 }),
          s('stop', { offset: 1, 'stop-color': '#1FA88C', 'stop-opacity': 0 })),
        s('linearGradient', { id: `${id}-pl2`, x1: 0, y1: 1, x2: 0, y2: 0 },
          s('stop', { offset: 0, 'stop-color': '#8BE8C8', 'stop-opacity': 0.5 }),
          s('stop', { offset: 0.3, 'stop-color': '#2BB59A', 'stop-opacity': 0.28 }),
          s('stop', { offset: 1, 'stop-color': '#2BB59A', 'stop-opacity': 0 }))),
      s('path', { class: 'rb-pl-band rb-pl-band--1', fill: `url(#${id}-pl1)`, d: 'M-12 40 C8 32 24 44 46 36 S82 28 112 33 L112 2 C86 -2 62 10 40 4 S2 0 -12 8 Z' }),
      s('path', { class: 'rb-pl-band rb-pl-band--2', fill: `url(#${id}-pl2)`, d: 'M-12 22 C14 15 34 26 56 18 S88 9 112 15 L112 -4 C84 -6 60 4 38 -1 S4 -6 -12 -2 Z' })),
    h('div', { class: 'rb-sternschnuppe' }),
    h('div', { class: 'rb-mond' }),
    h('div', { class: 'rb-sonnenbahn' }, h('div', { class: 'rb-sonne-y' }, sonne)),
    s('svg', { class: 'rb-land rb-berge', viewBox: '0 0 400 400', preserveAspectRatio: 'xMidYMax slice' },
      s('defs', {}, s('clipPath', { id: `${id}-schnee` }, s('path', { d: SCHNEELINIE }))),
      s('path', { class: 'rb-berg rb-berg--fern', d: BERG_FERN }),
      s('path', { class: 'rb-schnee', d: BERG_FERN, 'clip-path': `url(#${id}-schnee)` }),
      s('path', { class: 'rb-berg rb-berg--mitte', d: BERG_MITTE }),
      s('path', { class: 'rb-berg rb-berg--nah', d: HUEGEL })));
}

function landSvg(klasse, ...kinder) {
  return s('svg', { class: `rb-land ${klasse}`, viewBox: '0 0 400 400', preserveAspectRatio: 'xMidYMax slice', 'aria-hidden': 'true', focusable: 'false' }, ...kinder);
}

/** Haus mit PV-Dach. Wände 120–280 × 268–350; `fuellung` 0..1 = goldenes Licht (Autarkie), sonst Fensterlicht. */
function haus({ fuellung = null, id = `rb-haus-${++idZaehler}`, licht = false } = {}) {
  const wand = { x: 122, y: 268, b: 156, h: 82 };
  const teile = [
    s('path', { class: 'rb-haus-boden', d: 'M40 362 C110 342 290 342 360 362 V400 H40 Z' }),
    s('rect', { class: 'rb-haus-wand', x: wand.x, y: wand.y, width: wand.b, height: wand.h, rx: 2 }),
  ];
  if (fuellung !== null) {
    const wellen = 'M0 6 C10 0 20 0 30 6 S50 12 60 6 S80 0 90 6 S110 12 120 6 S140 0 150 6 S170 12 180 6 S200 0 210 6 S230 12 240 6 S260 0 270 6 S290 12 300 6 S320 0 330 6 V200 H0 Z';
    teile.push(
      s('defs', {}, s('clipPath', { id: `${id}-innen` }, s('rect', { x: wand.x + 2, y: wand.y + 2, width: wand.b - 4, height: wand.h - 3 }))),
      s('g', { 'clip-path': `url(#${id}-innen)` },
        s('g', { class: 'rb-haus-pegel', style: `--pegel:${(1 - fuellung).toFixed(3)}` },
          s('g', { transform: `translate(${wand.x - 30} ${wand.y - 6})` },
            s('path', { class: 'rb-haus-licht', d: wellen })))));
  }
  teile.push(
    s('rect', { class: 'rb-haus-rahmen', x: wand.x, y: wand.y, width: wand.b, height: wand.h, rx: 2 }),
    // Fenster und Tür
    ...[[140, 288], [226, 288]].map(([x, y]) => s('rect', { class: `rb-haus-fenster${licht ? ' rb-haus-fenster--an' : ''}`, x, y, width: 34, height: 26, rx: 2 })),
    s('rect', { class: 'rb-haus-tuer', x: 186, y: 306, width: 28, height: 44, rx: 2 }),
    // Dach (Vorderansicht der Dachfläche) mit Modulen
    s('path', { class: 'rb-haus-dach', d: 'M106 272 L140 204 H260 L294 272 Z' }),
    s('defs', {}, s('clipPath', { id: `${id}-module` }, s('path', { d: MODULE }))),
    s('path', { class: 'rb-haus-module', d: MODULE }),
    s('path', { class: 'rb-haus-fugen', d: 'M138 238 H262 M175 214 L168 262 M200 214 V262 M225 214 L232 262' }),
    s('g', { 'clip-path': `url(#${id}-module)` }, s('path', { class: 'rb-haus-glanz', d: 'M156 214 H178 L150 262 H128 Z' })));
  return s('g', { class: 'rb-haus' }, ...teile);
}

function autoTeile() {
  return [
    s('path', { class: 'rb-auto-karosserie', d: 'M3 19.5C3 15 6 13 12 12.2L20.5 5.5C22.5 4 25 3.2 28 3.2H39C43 3.2 45.5 4.4 48.2 7L53 11.6C58 12.2 61 13.8 61 17.5V20C61 21.2 60.2 22 59 22H5C3.8 22 3 21.2 3 20Z' }),
    s('path', { class: 'rb-auto-fenster', d: 'M22.5 6.6C24 5.6 25.6 5.2 27.5 5.2H29.5V11.6H16.6Z' }),
    s('path', { class: 'rb-auto-fenster', d: 'M32 5.2H38.6C41.4 5.2 43.2 6 45 7.8L48.6 11.6H32Z' }),
    s('path', { class: 'rb-auto-blitz', d: 'M37.6 13 33.6 17.6H36.2L34.6 21 39.2 15.8H36.6Z' }),
    s('circle', { class: 'rb-auto-licht', cx: 59.4, cy: 15.6, r: 1.5 }),
    ...[16, 48].map((x) => s('g', {}, s('circle', { class: 'rb-auto-rad', cx: x, cy: 22, r: 5.2 }), s('circle', { class: 'rb-auto-felge', cx: x, cy: 22, r: 2 }))),
  ];
}

function strasseMitAuto(reduziert) {
  const weg = s('path', { class: 'rb-strasse', d: STRASSE });
  const auto = s('g', { class: 'rb-auto' }, s('g', { transform: 'scale(1.3) translate(-32 -24.5)' }, ...autoTeile()));
  const ziel = 0.62;
  let bewegung = null;
  if (!reduziert) {
    bewegung = s('animateMotion', {
      dur: '2.6s', begin: 'indefinite', fill: 'freeze', rotate: 'auto', path: STRASSE,
      keyPoints: `0;${ziel}`, keyTimes: '0;1', calcMode: 'spline', keySplines: '0.33 0 0.2 1',
    });
    auto.append(bewegung);
  }
  const el = s('g', { class: 'rb-strassen-gruppe' }, weg, s('path', { class: 'rb-strasse-linie', d: STRASSE }), auto);
  return {
    el,
    start() {
      if (bewegung?.beginElement) { bewegung.beginElement(); return; }
      try { // ohne Bewegung: Auto steht am Ziel
        const laenge = weg.getTotalLength();
        const p = weg.getPointAtLength(laenge * ziel);
        const q = weg.getPointAtLength(laenge * ziel + 1);
        const winkel = (Math.atan2(q.y - p.y, q.x - p.x) * 180) / Math.PI;
        auto.setAttribute('transform', `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)}) rotate(${winkel.toFixed(1)})`);
      } catch { /* SVG noch nicht gerendert – Auto bleibt unsichtbar am Anfang */ }
    },
  };
}

/** Tanne, Fuß bei (x, y), Höhe hoehe. Licht von rechts (Abendsonne). */
function tanne(x, y, hoehe, i) {
  const b = hoehe * 0.56;
  const stufen = [[0, 1], [0.3, 0.8], [0.56, 0.58]];
  const links = [];
  const rechts = [];
  for (const [ab, breite] of stufen) {
    const unten = y - hoehe * 0.12 - ab * hoehe * 0.88;
    const oben = unten - hoehe * 0.52;
    links.push(`M${x} ${oben.toFixed(1)}L${(x - (b * breite) / 2).toFixed(1)} ${unten.toFixed(1)}H${x}Z`);
    rechts.push(`M${x} ${oben.toFixed(1)}L${(x + (b * breite) / 2).toFixed(1)} ${unten.toFixed(1)}H${x}Z`);
  }
  return s('g', { class: 'rb-tanne', style: `--i:${i}` },
    s('rect', { class: 'rb-tanne-stamm', x: x - hoehe * 0.04, y: y - hoehe * 0.14, width: hoehe * 0.08, height: hoehe * 0.14 }),
    s('path', { class: 'rb-tanne-schatten', d: links.join('') }),
    s('path', { class: 'rb-tanne-licht', d: rechts.join('') }));
}

const TANNEN = [[14, 340, 58], [38, 332, 86], [64, 328, 64], [90, 328, 98], [116, 332, 56], [138, 336, 38],
  [262, 340, 44], [286, 334, 70], [312, 326, 102], [338, 322, 66], [364, 320, 90], [390, 320, 60]];

// ====================================================================== Folien

function folie(typ, meta, ...kinder) {
  return h('section', {
    class: `rb-folie rb-folie--${typ}`, role: 'group', 'aria-roledescription': 'Folie',
    'aria-label': `${meta.index + 1} von ${meta.anzahl}`,
  }, ...kinder);
}

function folieIntro(ctx, meta) {
  const { anlage, jahr, k } = ctx;
  const text = String(jahr);
  const pos = text.indexOf('0');
  const jahrSichtbar = h('span', { class: 'rb-jahr', 'aria-hidden': 'true' });
  if (pos < 0) jahrSichtbar.append(text);
  else {
    jahrSichtbar.append(h('span', { class: 'rb-ziffern', text: text.slice(0, pos) }),
      h('span', { class: 'rb-jahr-sonne' }, h('span', { class: 'rb-jahr-strahlen' })),
      h('span', { class: 'rb-ziffern', text: text.slice(pos + 1) }));
  }
  const kwp = istZahl(anlage?.leistung_kwp) ? `${ganzOderKomma(anlage.leistung_kwp)} kWp` : '';
  const zeiger = window.matchMedia?.('(hover: hover) and (pointer: fine)').matches;
  const el = folie('intro', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { class: 'rb-intro-titel' },
        h('span', { ...ein(0, 'rb-intro-zeile'), text: 'Ihr Solarjahr' }),
        h('span', ein(1, 'rb-jahr-zeile'), jahrSichtbar),
        h('span', { class: 'rb-sr', text: ` ${text}` })),
      anlage?.name ? h('p', { ...ein(3, 'rb-intro-name'), text: anlage.name }) : null,
      h('p', { ...ein(4, 'rb-intro-meta'), text: [kwp, k.zeitraum].filter(Boolean).join(' · ') })),
    landSvg('rb-requisite rb-requisite--intro', s('g', { transform: 'translate(212 170) scale(.5)' }, haus({ licht: true }))),
    h('p', { ...ein(7, 'rb-hinweis') },
      h('span', { text: zeiger ? 'Klicken Sie rechts, um weiterzublättern' : 'Tippen Sie rechts, um weiterzublättern' }),
      ikon('weiter')));
  return { el, ansage: `Ihr Solarjahr ${jahr}. ${anlage?.name ? `${anlage.name}. ` : ''}${k.zeitraum}.` };
}

function folieGesamt(ctx, meta) {
  const { k, jahr } = ctx;
  const z = zaehler(k.pv, (x) => zahl(x, k.pv < 100 ? 1 : 0), { dauer: 1700 });
  const held = h('p', ein(1, 'rb-held'), z.el, h('span', { class: 'rb-einheit', text: 'kWh' }));
  const vj = vorjahrVergleich(k, jahr);
  let vjBlock = null;
  if (vj) {
    const max = Math.max(k.pv, k.vorjahr) * 1.06;
    vjBlock = h('div', ein(3, 'rb-vorjahr'),
      h('div', { class: 'rb-vorjahr-spur', 'aria-hidden': 'true' },
        h('span', { class: 'rb-vorjahr-fuell', style: `--w:${(k.pv / max).toFixed(3)}` }),
        h('span', { class: 'rb-vorjahr-marke', style: `--x:${(k.vorjahr / max).toFixed(3)}` },
          h('span', { text: String(jahr - 1) }))),
      h('p', { class: `rb-vorjahr-text${vj.plus ? ' rb-vorjahr-text--plus' : ''}`, text: vj.text }));
  }
  const km = zaehler(k.km, (x) => zahl(x, 0), { dauer: 2400, klasse: 'rb-km' });
  const strasse = strasseMitAuto(ctx.reduziert);
  const erde = k.km >= ERDUMFANG_KM;
  const el = folie('gesamt', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Ihr Sonnenstrom' }),
      held,
      h('p', { ...ein(2, 'rb-unter'), text: `hat Ihre Anlage ${jahr} erzeugt.` }),
      vjBlock),
    landSvg('rb-requisite', strasse.el),
    h('div', ein(5, 'rb-vergleich'),
      h('p', { class: 'rb-vergleich-haupt' }, 'Das reicht für ', h('strong', {}, 'ca. ', km.el, ' km'),
        h('span', { class: 'rb-sr', text: `ca.\u00A0${zahl(k.km)}\u00A0km` }), ' im E-Auto.'),
      erde ? h('p', { class: 'rb-vergleich-extra', text: 'Weiter als einmal um die Erde!' }) : null,
      h('p', { class: 'rb-annahme', text: `Annahme: ${AUTO_KWH_JE_100KM}\u00A0kWh je 100 km` })));
  return {
    el,
    ansage: `${k.pvText}\u00A0kWh Sonnenstrom erzeugt. ${vj ? `${vj.text} ` : ''}Das reicht für ca.\u00A0${zahl(k.km)}\u00A0km im E-Auto, `
      + `Annahme ${AUTO_KWH_JE_100KM}\u00A0kWh je 100 km.${erde ? ' Weiter als einmal um die Erde.' : ''}`,
    start() { passeEin(held); z.start(250); km.start(900); strasse.start(); },
  };
}

function folieTag(ctx, meta) {
  const { d, k, jahr } = ctx;
  const t = d.bester_tag;
  const z = zaehler(t.pv_kwh, (x) => zahl(x, 1), { dauer: 1500 });
  const held = h('p', ein(2, 'rb-held'), z.el, h('span', { class: 'rb-einheit', text: 'kWh' }));
  const faktor = k.schnitt ? t.pv_kwh / k.schnitt : 0;
  const ganz = Math.abs(faktor - Math.round(faktor)) < 0.05 || faktor >= 10;
  const faktorText = faktor >= 1.3 ? `${zahl(faktor, ganz ? 0 : 1)}-mal so viel wie an einem Durchschnittstag.` : '';
  const datum = `${wochentag(t.datum)}, ${datumLang(t.datum, { jahr: false })}`;
  const el = folie('tag', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Ihr stärkster Tag' }),
      h('p', { ...ein(1, 'rb-datum'), text: datum }),
      held,
      h('p', { ...ein(3, 'rb-unter'), text: 'an einem einzigen Tag.' }),
      faktorText ? h('p', { ...ein(4, 'rb-zusatz'), text: faktorText }) : null),
    s('svg', { class: 'rb-strahlenkranz', viewBox: '-50 -50 100 100', 'aria-hidden': 'true' },
      ...Array.from({ length: 12 }, (_, i) => s('g', { transform: `rotate(${i * 30})` }, s('path', { d: i % 2 ? 'M0 -31 L2 -37.5 L0 -41 L-2 -37.5 Z' : 'M0 -31 L2.4 -40 L0 -47 L-2.4 -40 Z', style: `--i:${i}` })))));
  return {
    el,
    ansage: `Ihr stärkster Tag: ${datum} mit ${zahl(t.pv_kwh, 1)}\u00A0kWh. ${faktorText}`,
    start() { passeEin(held); z.start(300); },
  };
}

/**
 * Lage eines Elements im Rahmen in Prozent (x in cqw, y in cqh). Rechnet mit offsetLeft/offsetTop,
 * damit laufende Eintritts-Animationen (transform) das Ergebnis nicht verfälschen.
 */
function lageImRahmen(el, rahmen) {
  if (!el || !rahmen) return null;
  let x = 0;
  let y = 0;
  let e = el;
  while (e && e !== rahmen) { x += e.offsetLeft; y += e.offsetTop; e = e.offsetParent; }
  const w = rahmen.clientWidth;
  const hh = rahmen.clientHeight;
  if (e !== rahmen || !w || !hh) return null;
  const pw = (v) => (v / w) * 100;
  const ph = (v) => (v / hh) * 100;
  return {
    links: pw(x), rechts: pw(x + el.offsetWidth), mitteX: pw(x + el.offsetWidth / 2),
    oben: ph(y), unten: ph(y + el.offsetHeight), mitteY: ph(y + el.offsetHeight / 2),
  };
}

function folieMonat(ctx, meta) {
  const { k } = ctx;
  const bm = k.besterMonat;
  const bi = k.besterMonatIndex;
  const max = Math.max(1, ...k.monate.filter(istZahl));
  const anteil = bm && k.pv > 0 ? Math.round((bm.pv_kwh / k.pv) * 100) : null;
  const liste = h('ol', { class: 'rb-saeulen', 'aria-label': 'Sonnenstrom je Monat' },
    ...k.monate.map((wert, i) => {
      const hat = istZahl(wert);
      return h('li', { class: `rb-saeule${i === bi ? ' rb-saeule--beste' : ''}${hat ? '' : ' rb-saeule--leer'}`, style: `--i:${i}` },
        h('span', { class: 'rb-saeule-spur', 'aria-hidden': 'true' },
          hat ? h('span', { class: 'rb-saeule-balken', style: `--h:${Math.max(0.025, wert / max).toFixed(3)}` }) : null),
        h('span', { class: 'rb-saeule-name', 'aria-hidden': 'true', text: MONATSKUERZEL[i] }),
        h('span', { class: 'rb-sr', text: `${monatName(i + 1)}: ${hat ? `${zahl(wert)}\u00A0kWh` : 'keine Daten'}` }));
    }));
  const name = bm ? monatName(bi + 1) : '';
  const el = folie('monat', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Ihr Sonnenmonat' }),
      h('p', { ...ein(1, 'rb-held rb-held--wort'), text: name }),
      h('p', { ...ein(2, 'rb-unter') }, h('strong', { text: `${zahl(bm.pv_kwh)}\u00A0kWh` }),
        anteil ? ` – ${anteil}\u00A0% Ihres Jahresertrags.` : '.')),
    h('div', { class: 'rb-diagramm' }, liste));
  return {
    el,
    ansage: `Ihr Sonnenmonat: ${name} mit ${zahl(bm.pv_kwh)}\u00A0kWh${anteil ? `, ${anteil}\u00A0% Ihres Jahresertrags` : ''}.`,
    start() { passeEin(el.querySelector('.rb-held')); },
    // Die Sonne setzt sich als Krone auf die Säule des besten Monats.
    sonne(rahmen) {
      const b = lageImRahmen(liste.children[bi]?.querySelector('.rb-saeule-spur'), rahmen);
      return b && { x: b.mitteX, y: b.oben - 3.2, s: 0.42 };
    },
  };
}

function folieAutarkie(ctx, meta) {
  const { d, k } = ctx;
  const autarkie = Math.max(0, Math.min(100, k.autarkie));
  const ev = istZahl(k.eigenverbrauch) ? Math.max(0, Math.min(100, k.eigenverbrauch)) : null;
  const z = zaehler(autarkie, (x) => zahl(x, 0), { dauer: 1600 });
  const held = h('p', ein(1, 'rb-held'), z.el, h('span', { class: 'rb-einheit', text: '%' }));
  const at = d.autarkster_tag;
  const el = folie('autarkie', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Selbst versorgt' }),
      held,
      h('p', { ...ein(2, 'rb-unter'), text: 'Ihres Strombedarfs hat die Sonne gedeckt.' }),
      ev !== null ? h('div', ein(4, 'rb-anteil'),
        h('p', { class: 'rb-anteil-text' }, h('strong', { text: `${zahl(ev, 0)}\u00A0%` }), ' Ihres Sonnenstroms haben Sie selbst genutzt.'),
        h('div', { class: 'rb-anteil-balken', 'aria-hidden': 'true' },
          h('span', { class: 'rb-anteil-selbst', style: `--w:${(ev / 100).toFixed(3)}` }),
          h('span', { class: 'rb-anteil-netz' })),
        h('p', { class: 'rb-anteil-legende', 'aria-hidden': 'true' },
          h('span', { class: 'rb-legende-selbst', text: 'selbst genutzt' }), h('span', { class: 'rb-legende-netz', text: 'ins Netz' }))) : null,
      at && istZahl(at.autarkie_prozent) && at.autarkie_prozent >= 90
        ? h('p', { ...ein(5, 'rb-chip'), text: `Unabhängigster Tag: ${datumLang(at.datum, { jahr: false })} mit ${zahl(at.autarkie_prozent, 0)}\u00A0%` })
        : null),
    landSvg('rb-requisite rb-requisite--haus', haus({ fuellung: autarkie / 100 })));
  return {
    el,
    ansage: `${zahl(autarkie, 0)}\u00A0% Ihres Strombedarfs hat die Sonne gedeckt.${ev !== null ? ` ${zahl(ev, 0)}\u00A0% Ihres Sonnenstroms haben Sie selbst genutzt.` : ''}`,
    start() { passeEin(held); z.start(250); },
    // Die Sonne steht rechts neben der Zahl, egal wie hoch der Bildschirm ist.
    sonne(rahmen) {
      const zahlLage = lageImRahmen(z.el, rahmen);
      const einheit = lageImRahmen(held.querySelector('.rb-einheit'), rahmen);
      return zahlLage && einheit && { x: Math.min(84, einheit.rechts + 13), y: zahlLage.mitteY, s: 0.85 };
    },
  };
}

function folieVorteil(ctx, meta) {
  const { k, jahr } = ctx;
  const z = zaehler(k.vorteil, (x) => zahl(x, 0), { dauer: 1700 });
  const held = h('p', ein(1, 'rb-held'), h('span', { class: 'rb-ca', text: 'ca.' }), z.el, h('span', { class: 'rb-einheit', text: '€' }));
  const proTag = k.tage ? k.vorteil / k.tage : null;
  const hinweis = mitCo2Zeichen(k.annahmen.hinweis) || 'Geschätzt aus Eigenverbrauch und Einspeisung.';
  const el = folie('vorteil', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: `Ihr Vorteil ${jahr}` }),
      held,
      h('p', { ...ein(2, 'rb-unter'), text: proTag ? `Geschätzt – das sind ca.\u00A0${euro(proTag)} an jedem Tag.` : 'Geschätzt aus Eigenverbrauch und Einspeisung.' }),
      h('p', { ...ein(3, 'rb-annahme'), text: hinweis })),
    h('div', { class: 'rb-funkeln', 'aria-hidden': 'true' },
      ...[[-21, -9, 1], [19, -13, 0.8], [25, 5, 0.6], [-25, 8, 0.7], [0, -21, 0.9], [-9, 15, 0.5]]
        .map(([x, y, g], i) => h('span', { style: `--x:${x};--y:${y};--g:${g};--i:${i}` }))));
  return {
    el,
    ansage: `Ihr geschätzter Vorteil ${jahr}: ca.\u00A0${zahl(k.vorteil, 0)}\u00A0€.${proTag ? ` Das sind ca.\u00A0${euro(proTag)} an jedem Tag.` : ''} ${hinweis}`,
    start() { passeEin(held); z.start(500); },
    // Die Münze steht unter dem Hinweistext – auch wenn der Hinweis der App lang ist.
    sonne(rahmen) {
      const text = lageImRahmen(el.querySelector('.rb-annahme'), rahmen);
      if (!text) return null;
      const verhaeltnis = rahmen.clientWidth / rahmen.clientHeight;   // Radius 8 cqw × Größe, in cqh
      let s = 2.1;
      let y = Math.max(61, text.unten + 8 * s * verhaeltnis + 3);
      if (y > 68) { s = 1.75; y = Math.max(61, text.unten + 8 * s * verhaeltnis + 3); }
      return { x: 50, y, s };
    },
  };
}

function folieCo2(ctx, meta) {
  const { k, jahr } = ctx;
  const tonnen = k.co2 >= 1000;
  const wert = tonnen ? k.co2 / 1000 : k.co2;
  const z = zaehler(wert, (x) => zahl(x, tonnen ? 1 : 0), { dauer: 1600 });
  const held = h('p', ein(1, 'rb-held'), h('span', { class: 'rb-ca', text: 'ca.' }), z.el, h('span', { class: 'rb-einheit', text: tonnen ? 'Tonnen' : 'kg' }));
  const a = k.annahmen;
  const quelle = [
    istZahl(a.co2_kg_kwh) && a.co2_kg_kwh > 0 ? `Geschätzt mit ${co2Faktor(a.co2_kg_kwh)} CO₂ je kWh Netzstrom.` : 'Geschätzt.',
    a.co2_quelle ? `Quelle: ${a.co2_quelle}` : '',
  ].filter(Boolean).join(' ');
  const el = folie('co2', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Gut fürs Klima' }),
      held,
      h('p', { ...ein(2, 'rb-unter') }, 'CO', h('sub', { text: '2' }), ` hat Ihr Sonnenstrom ${jahr} eingespart.`),
      h('p', { ...ein(3, 'rb-annahme'), text: quelle })),
    landSvg('rb-requisite rb-requisite--wald', ...TANNEN.map(([x, y, hh], i) => tanne(x, y, hh, i))));
  return {
    el,
    ansage: `Ca. ${zahl(wert, tonnen ? 1 : 0)} ${tonnen ? 'Tonnen' : 'Kilogramm'} CO2 hat Ihr Sonnenstrom ${jahr} eingespart. ${quelle}`,
    start() { passeEin(held); z.start(300); },
  };
}

function folieDanke(ctx, meta) {
  const { k, jahr, kontakt, story } = ctx;
  const kacheln = [
    ['Sonnenstrom', `${k.pvText}\u00A0kWh`],
    k.hatVerbrauch ? ['selbst versorgt', `${zahl(k.autarkie, 0)}\u00A0%`] : null,
    k.vorteil ? ['Vorteil (geschätzt)', `ca.\u00A0${zahl(k.vorteil, 0)}\u00A0€`] : null,
    k.co2 ? ['CO₂ eingespart', `ca.\u00A0${k.co2Text}`] : k.besterMonat ? ['Sonnenmonat', monatName(k.besterMonatIndex + 1)] : null,
  ].filter(Boolean);
  const status = h('p', { class: 'rb-teilen-status', role: 'status' });
  const teilen = h('button', { type: 'button', class: 'rb-knopf rb-knopf--primaer' }, ikon('teilen'), h('span', { text: 'Bild teilen' }));
  teilen.addEventListener('click', () => story.teilen(teilen, status));
  const web = kontakt?.web ? String(kontakt.web).replace(/^https?:\/\//, '').replace(/^www\./, '').replace(/\/$/, '') : '';
  const el = folie('danke', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-held rb-held--wort'), text: 'Danke!' }),
      h('p', { ...ein(1, 'rb-unter'), text: `Für Ihr Vertrauen und ein sonniges ${jahr}.` }),
      h('ul', { ...ein(2, 'rb-kacheln'), 'aria-label': `Ihr Jahr ${jahr} in Zahlen` },
        ...kacheln.map(([name, wert]) => h('li', { class: 'rb-kachel' },
          h('span', { class: 'rb-kachel-wert', text: wert }), h('span', { class: 'rb-kachel-name', text: name })))),
      h('div', ein(3, 'rb-signatur'),
        h('span', { class: 'rb-plakette' }, h('img', { src: LOGO_URL, alt: 'FIX PV', width: 600, height: 172 })),
        h('span', { class: 'rb-signatur-text' }, h('span', { text: `Auf ein strahlendes ${jahr + 1}!` }), web ? h('span', { class: 'rb-web', text: web }) : null))),
    h('div', ein(5, 'rb-aktionen'),
      teilen,
      h('button', { type: 'button', class: 'rb-knopf rb-knopf--zweit', onclick: () => story.vonVorn() }, ikon('nochmal'), h('span', { text: 'Nochmals ansehen' })),
      status));
  return {
    el,
    ansage: `Danke für Ihr Vertrauen und ein sonniges ${jahr}. Ihr Jahr in Zahlen: ${kacheln.map(([n, w]) => `${n} ${w}`).join(', ')}. Mit „Bild teilen“ können Sie Ihr Solarjahr als Bild teilen.`,
    start() { story.bereiteTeilbildVor().catch(() => {}); },
  };
}

function folienFuer(ctx) {
  const { d, k } = ctx;
  const liste = [{ id: 'intro', zeit: 'morgen', sonne: { x: 24, y: 74, s: 1.6 }, baue: folieIntro }];
  liste.push({ id: 'gesamt', zeit: 'vormittag', sonne: { x: 83, y: 57, s: 0.8 }, baue: folieGesamt, dauer: 6500 });
  if (d.bester_tag && d.bester_tag.pv_kwh > 0) liste.push({ id: 'tag', zeit: 'mittag', sonne: { x: 50, y: 21, s: 1.7 }, baue: folieTag });
  if (k.besterMonat && k.monate.some(istZahl)) liste.push({ id: 'monat', zeit: 'nachmittag', sonne: { x: 50, y: 30, s: 0.42 }, baue: folieMonat });
  if (k.hatVerbrauch) liste.push({ id: 'autarkie', zeit: 'spaet', sonne: { x: 80, y: 24, s: 0.85 }, baue: folieAutarkie });
  if (k.vorteil) liste.push({ id: 'vorteil', zeit: 'gold', sonne: { x: 50, y: 61, s: 2.1 }, baue: folieVorteil, dauer: 7000 });
  if (k.co2) liste.push({ id: 'co2', zeit: 'abend', sonne: { x: 66, y: 71, s: 1.45 }, baue: folieCo2, dauer: 6500 });
  liste.push({ id: 'danke', zeit: 'nacht', sonne: { x: 50, y: 118, s: 1 }, baue: folieDanke });
  return liste;
}

// ====================================================================== Story (Dialog, Bedienung)

class Story {
  constructor({ anlage, jahr, holeJson, kontakt, beimSchliessen }) {
    Object.assign(this, { anlage, jahr, holeJson, kontakt, beimSchliessen });
    this.reduziert = reduzierteBewegung();
    this.auto = !this.reduziert;            // reduzierte Bewegung: kein automatisches Weiterblättern
    this.pausen = new Set();
    this.folien = [];
    this.index = -1;
    this.aktuell = null;
    this.uhr = null;
    this.rest = DAUER_MS;
    this.geschlossen = false;
    this.abbau = [];
    this.klickSperre = 0;
    this.steuerung = { schliessen: () => this.schliessen() };
  }

  an(ziel, typ, fn, optionen) {
    ziel.addEventListener(typ, fn, optionen);
    this.abbau.push(() => ziel.removeEventListener(typ, fn, optionen));
  }

  async oeffnen() {
    this.vorherFokus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    await ladeCss();
    if (this.geschlossen) return;
    this.baueGeruest();
    document.body.append(this.wurzel);
    this.sperreHintergrund();
    this.bindeEreignisse();
    this.wurzel.focus({ preventScroll: true });
    // Nicht auf die Daten warten: Der Dialog zeigt Laden und Fehler selbst, der Aufrufer bekommt sofort die Steuerung.
    this.lade().catch((fehler) => console.error('Rückblick:', fehler));
  }

  baueGeruest() {
    this.live = h('p', { class: 'rb-sr', 'aria-live': 'polite', 'aria-atomic': 'true' });
    this.balken = h('div', { class: 'rb-fortschritt', 'aria-hidden': 'true' });
    this.knopfPause = h('button', { type: 'button', class: 'rb-rund rb-pause', onclick: () => this.umschaltenAuto() });
    this.knopfZu = h('button', { type: 'button', class: 'rb-rund', 'aria-label': 'Rückblick schließen', title: 'Schließen', onclick: () => this.schliessen() }, ikon('zu'));
    this.zoneZurueck = h('button', { type: 'button', class: 'rb-zone rb-zone--zurueck', 'aria-label': 'Vorherige Folie', onclick: () => this.tippZone(-1) });
    this.zoneWeiter = h('button', { type: 'button', class: 'rb-zone rb-zone--weiter', 'aria-label': 'Nächste Folie', onclick: () => this.tippZone(1) });
    this.ebene = h('div', { class: 'rb-folien' });
    this.rahmen = h('div', { class: 'rb-rahmen ist-laden', 'data-zeit': 'morgen' },
      baueBuehne(),
      h('div', { class: 'rb-kopf' },
        this.balken,
        h('div', { class: 'rb-kopfzeile' },
          h('img', { class: 'rb-kopf-logo', src: LOGO_HELL_URL, alt: 'FIX PV', width: 600, height: 172 }),
          this.knopfPause, this.knopfZu)),
      this.ebene, this.zoneZurueck, this.zoneWeiter, this.live);
    this.wurzel = h('div', { class: 'rb', role: 'dialog', 'aria-modal': 'true', 'aria-label': `Ihr Solarjahr ${this.jahr}`, tabindex: '-1' }, this.rahmen);
    this.setzeSonne({ x: 24, y: 80, s: 1.6 });
    this.zeigeAutoZustand();
  }

  sperreHintergrund() {
    this.inertGesetzt = [];
    for (const el of document.body.children) {
      if (el === this.wurzel || el.inert || el.tagName === 'SCRIPT') continue;
      el.inert = true;
      this.inertGesetzt.push(el);
    }
    document.documentElement.classList.add('rb-offen');
  }

  bindeEreignisse() {
    this.an(document, 'keydown', (e) => this.beiTaste(e), true);
    this.an(document, 'visibilitychange', () => (document.visibilityState === 'hidden' ? this.pause('sichtbar') : this.fortsetzen('sichtbar')));
    this.an(window, 'resize', () => { this.richteSonneAus(); this.raeumeSterne(); });
    const r = this.rahmen;
    this.an(r, 'pointerdown', (e) => this.beiDruck(e));
    this.an(r, 'pointermove', (e) => this.beiZug(e));
    this.an(r, 'pointerup', (e) => this.beiLoslassen(e, false));
    this.an(r, 'pointercancel', (e) => this.beiLoslassen(e, true));
    this.an(r, 'contextmenu', (e) => { if (!e.target.closest('a')) e.preventDefault(); });
  }

  // ------------------------------------------------------------------ Laden und Zustände

  async lade() {
    this.zeigeStatus(null);
    this.rahmen.classList.add('ist-laden');
    let laderSeit = 0;
    const lader = setTimeout(() => { laderSeit = performance.now(); this.zeigeLaden(); }, 250);
    try {
      if (!this.anlage?.id || typeof this.holeJson !== 'function') throw Object.assign(new Error('Aufruf ohne Anlage oder holeJson'), { status: -2 });
      const pfad = `/api/anlagen/${encodeURIComponent(this.anlage.id)}/jahr?jahr=${encodeURIComponent(this.jahr)}`;
      const daten = await this.holeJson(pfad);
      clearTimeout(lader);
      if (laderSeit) await warte(Math.max(0, 650 - (performance.now() - laderSeit)));
      if (this.geschlossen) return;
      if (!daten || !daten.summe || !(daten.summe.pv_kwh > 0)) { this.zeigeFehler(null, { leer: true }); return; }
      this.starteStory(daten);
    } catch (fehler) {
      clearTimeout(lader);
      if (this.geschlossen) return;
      if (fehler?.status === 401) { this.schliessen(); return; }   // App zeigt die Anmeldung
      if (fehler?.status === -2) console.error('Rückblick:', fehler);
      this.zeigeFehler(fehler);
    }
  }

  zeigeStatus(el) {
    this.ebene.replaceChildren(...(el ? [el] : []));
    this.aktuell = null;
    this.index = -1;
    this.folien = [];
    this.balken.replaceChildren();
    this.zoneZurueck.hidden = true;
    this.zoneWeiter.hidden = true;
    this.knopfPause.hidden = true;
    this.stoppeUhr();
  }

  zeigeLaden() {
    if (this.geschlossen || this.folien.length) return;
    this.zeigeStatus(h('div', { class: 'rb-status rb-status--laden', role: 'status' },
      h('span', { class: 'rb-lader', 'aria-hidden': 'true' }, h('span'), h('span'), h('span')),
      h('p', { class: 'rb-status-titel', text: `Ihr Solarjahr ${this.jahr}` }),
      h('p', { class: 'rb-status-text', text: 'wird zusammengestellt …' })));
  }

  zeigeFehler(fehler, { leer = false } = {}) {
    const st = fehler?.status;
    let text = 'Ihr Rückblick konnte gerade nicht geladen werden.';
    if (leer) text = `Für ${this.jahr} liegen noch keine Ertragsdaten vor.`;
    else if (st === 0) text = 'Keine Verbindung. Bitte prüfen Sie Ihre Internetverbindung.';
    else if (st === 422 || st === 404) text = `Für ${this.jahr} gibt es noch keinen Rückblick.`;
    else if (st === 503) text = 'Die Anlagendaten sind gerade nicht erreichbar. Bitte versuchen Sie es später noch einmal.';
    const nochmal = h('button', { type: 'button', class: 'rb-knopf rb-knopf--primaer', onclick: () => this.lade() }, ikon('nochmal'), h('span', { text: 'Erneut versuchen' }));
    this.rahmen.classList.remove('ist-laden');
    this.rahmen.dataset.zeit = 'nacht';
    this.setzeSonne({ x: 50, y: 118, s: 1 });
    this.zeigeStatus(h('div', { class: 'rb-status rb-status--fehler', role: 'alert' },
      h('span', { class: 'rb-status-ikon' }, ikon('warnung')),
      h('p', { class: 'rb-status-titel', text: leer ? 'Noch kein Rückblick' : 'Das hat nicht geklappt' }),
      h('p', { class: 'rb-status-text', text }),
      h('div', { class: 'rb-status-knoepfe' },
        leer ? null : nochmal,
        h('button', { type: 'button', class: 'rb-knopf rb-knopf--zweit', onclick: () => this.schliessen() }, h('span', { text: 'Schließen' })))));
    (leer ? this.ebene.querySelector('.rb-knopf') : nochmal).focus({ preventScroll: true });
  }

  starteStory(daten) {
    this.ctx = { d: daten, k: kennzahlen(daten, this.anlage, this.jahr), anlage: this.anlage, jahr: this.jahr, kontakt: this.kontakt, reduziert: this.reduziert, story: this };
    this.teilbild = null;
    this.zeigeStatus(null);
    this.folien = folienFuer(this.ctx);
    this.rahmen.classList.remove('ist-laden');
    this.zoneZurueck.hidden = false;
    this.zoneWeiter.hidden = false;
    this.knopfPause.hidden = false;
    if (this.wurzel.contains(document.activeElement) === false || document.activeElement === document.body) this.wurzel.focus({ preventScroll: true });
    this.zeige(0, 1);
  }

  // ------------------------------------------------------------------ Folienwechsel

  zeige(index, richtung = 1) {
    const def = this.folien[index];
    if (!def || this.geschlossen) return;
    const alt = this.aktuell;
    const fokusDrin = alt?.el.contains(document.activeElement);
    if (alt) {
      try { alt.stopp?.(); } catch { /* egal */ }
      alt.el.classList.add(richtung < 0 ? 'rb-raus-rechts' : 'rb-raus-links');
      alt.el.setAttribute('aria-hidden', 'true');
      alt.el.inert = true;
      const weg = alt.el;
      setTimeout(() => weg.remove(), this.reduziert ? 0 : 520);
    }
    const neu = def.baue(this.ctx, { index, anzahl: this.folien.length });
    neu.el.classList.add(richtung < 0 ? 'rb-von-links' : 'rb-von-rechts');
    this.aktuell = neu;
    this.index = index;
    this.ebene.append(neu.el);
    this.rahmen.dataset.zeit = def.zeit;
    this.rahmen.dataset.folie = def.id;
    this.setzeSonne(def.sonne);
    this.zeichneFortschritt();
    this.live.textContent = `Folie ${index + 1} von ${this.folien.length}. ${neu.ansage}`;
    if (fokusDrin) this.wurzel.focus({ preventScroll: true });
    requestAnimationFrame(() => {
      if (this.aktuell !== neu || this.geschlossen) return;
      try { neu.start?.(); } catch (e) { console.error(e); }
      this.richteSonneAus();
      this.raeumeSterne();
    });
    clearTimeout(this.sternUhr);
    this.sternUhr = setTimeout(() => this.raeumeSterne(), 1300);   // nach den Eintritts-Animationen nochmals
    this.planeUhr(def.dauer || DAUER_MS);
  }

  richteSonneAus() {
    const lage = this.aktuell?.sonne?.(this.rahmen);
    if (lage) this.setzeSonne(lage);
  }

  /** Sterne direkt hinter Text ausblenden – zwischen Wörtern wirken sie sonst wie Satzzeichen. */
  raeumeSterne() {
    const folie = this.aktuell?.el;
    const sterne = this.rahmen?.querySelectorAll('.rb-sterne circle');
    if (!folie || this.geschlossen || !sterne?.length) return;
    const kaesten = [];
    const bereich = document.createRange();
    const gang = document.createTreeWalker(folie, NodeFilter.SHOW_TEXT);
    for (let n = gang.nextNode(); n; n = gang.nextNode()) {
      if (!n.textContent.trim() || n.parentElement?.closest('.rb-sr')) continue;
      bereich.selectNodeContents(n);
      kaesten.push(...bereich.getClientRects());
    }
    for (const el of folie.querySelectorAll('.rb-kachel, .rb-vergleich, .rb-chip, .rb-plakette, .rb-knopf')) kaesten.push(el.getBoundingClientRect());
    const rand = 8;
    for (const stern of sterne) {
      const r = stern.getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      stern.classList.toggle('ist-verdeckt', kaesten.some((k) => x > k.left - rand && x < k.right + rand && y > k.top - rand && y < k.bottom + rand));
    }
  }

  setzeSonne({ x, y, s: groesse = 1 }) {
    const st = this.rahmen.style;
    st.setProperty('--rb-sx', x.toFixed(2));
    st.setProperty('--rb-sy', y.toFixed(2));
    st.setProperty('--rb-ss', groesse.toFixed(2));
  }

  weiter({ auto = false } = {}) {
    if (this.index < this.folien.length - 1) this.zeige(this.index + 1, 1);
    else if (!auto) this.stupser();
  }

  zurueck() {
    this.zeige(Math.max(0, this.index - 1), -1);
  }

  vonVorn() {
    this.zeige(0, -1);
  }

  /** Kleiner Hinweis, dass es nicht weitergeht (letzte Folie). */
  stupser() {
    if (this.reduziert) return;
    this.rahmen.classList.remove('ist-ende');
    void this.rahmen.offsetWidth;
    this.rahmen.classList.add('ist-ende');
  }

  tippZone(richtung) {
    if (performance.now() - this.klickSperre < 300) return;   // Klick nach Wischen oder Halten
    if (!this.folien.length) return;
    tippen();
    if (richtung > 0) this.weiter(); else this.zurueck();
  }

  zeichneFortschritt() {
    const n = this.folien.length;
    if (this.balken.children.length !== n) {
      this.balken.replaceChildren(...Array.from({ length: n }, () => h('span', { class: 'rb-seg' }, h('span', { class: 'rb-seg-fuell' }))));
    }
    [...this.balken.children].forEach((seg, i) => {
      seg.classList.toggle('ist-fertig', i < this.index);
      seg.classList.toggle('ist-aktiv', i === this.index);
      if (i === this.index) seg.replaceChildren(h('span', { class: 'rb-seg-fuell' }));   // Animation neu starten
    });
  }

  // ------------------------------------------------------------------ Automatisch weiter

  planeUhr(dauer) {
    this.stoppeUhr();
    this.rest = dauer;
    this.rahmen.style.setProperty('--rb-dauer', `${dauer}ms`);
    this.starteUhr();
  }

  starteUhr() {
    if (this.uhr || !this.auto || this.pausen.size || this.geschlossen || this.index < 0 || this.index >= this.folien.length - 1) return;
    this.uhrSeit = performance.now();
    this.uhr = setTimeout(() => { this.uhr = null; this.weiter({ auto: true }); }, this.rest);
  }

  stoppeUhr() {
    if (!this.uhr) return;
    clearTimeout(this.uhr);
    this.uhr = null;
    this.rest = Math.max(0, this.rest - (performance.now() - this.uhrSeit));
  }

  pause(grund) {
    this.pausen.add(grund);
    this.stoppeUhr();
    this.rahmen.classList.add('ist-pausiert');
  }

  fortsetzen(grund) {
    this.pausen.delete(grund);
    if (this.pausen.size) return;
    this.rahmen.classList.remove('ist-pausiert');
    this.starteUhr();
  }

  umschaltenAuto() {
    this.auto = !this.auto;
    this.zeigeAutoZustand();
    if (this.auto) {
      this.zeichneFortschritt();
      this.planeUhr(this.folien[this.index]?.dauer || DAUER_MS);
      this.live.textContent = 'Automatisches Weiterblättern ist an.';
    } else {
      this.stoppeUhr();
      this.live.textContent = 'Automatisches Weiterblättern ist angehalten.';
    }
  }

  zeigeAutoZustand() {
    this.rahmen.classList.toggle('ohne-auto', !this.auto);
    const text = this.auto ? 'Automatisches Weiterblättern anhalten' : 'Automatisch weiterblättern';
    this.knopfPause.replaceChildren(ikon(this.auto ? 'pause' : 'abspielen'));
    this.knopfPause.setAttribute('aria-label', text);
    this.knopfPause.title = text;
  }

  // ------------------------------------------------------------------ Gesten und Tasten

  beiDruck(e) {
    if ((e.pointerType === 'mouse' && e.button !== 0) || !this.folien.length) return;
    if (e.target.closest('button:not(.rb-zone), a, .rb-kopf')) return;
    this.geste = { id: e.pointerId, x: e.clientX, y: e.clientY, bewegt: false, gehalten: false };
    clearTimeout(this.haltUhr);
    this.haltUhr = setTimeout(() => {
      if (!this.geste || this.geste.bewegt) return;
      this.geste.gehalten = true;
      this.pause('halten');
      this.rahmen.classList.add('ist-gehalten');
    }, 220);
  }

  beiZug(e) {
    const g = this.geste;
    if (!g || e.pointerId !== g.id) return;
    if (Math.hypot(e.clientX - g.x, e.clientY - g.y) > 12) {
      g.bewegt = true;
      if (!g.gehalten) clearTimeout(this.haltUhr);
    }
  }

  beiLoslassen(e, abgebrochen) {
    const g = this.geste;
    if (!g || e.pointerId !== g.id) return;
    this.geste = null;
    clearTimeout(this.haltUhr);
    if (g.gehalten) {
      this.rahmen.classList.remove('ist-gehalten');
      this.fortsetzen('halten');
      this.klickSperre = performance.now();
      return;
    }
    if (!g.bewegt || abgebrochen) return;
    this.klickSperre = performance.now();
    const dx = e.clientX - g.x;
    const dy = e.clientY - g.y;
    if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.2) {
      if (dx < 0) this.weiter(); else this.zurueck();
    } else if (dy > 90 && dy > Math.abs(dx) * 1.2) {
      this.schliessen();
    }
  }

  beiTaste(e) {
    if (this.geschlossen) return;
    // Modal: behandelte Tasten erreichen die App darunter nicht.
    const erledigt = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === 'Escape') { erledigt(); this.schliessen(); return; }
    if (e.key === 'Tab') { this.fokusFalle(e); return; }
    if (!this.folien.length || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'ArrowRight' || e.key === 'PageDown') { erledigt(); this.weiter(); }
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { erledigt(); this.zurueck(); }
    else if (e.key === 'Home') { erledigt(); this.zeige(0, -1); }
    else if (e.key === 'End') { erledigt(); this.zeige(this.folien.length - 1, 1); }
  }

  fokusFalle(e) {
    const liste = [...this.wurzel.querySelectorAll(FOKUSSIERBAR)]
      .filter((el) => !el.closest('[inert], [hidden], [aria-hidden="true"]') && el.getClientRects().length > 0);
    if (!liste.length) { e.preventDefault(); this.wurzel.focus(); return; }
    const erstes = liste[0];
    const letztes = liste[liste.length - 1];
    const aktiv = document.activeElement;
    if (e.shiftKey && (aktiv === erstes || aktiv === this.wurzel || !this.wurzel.contains(aktiv))) { e.preventDefault(); letztes.focus(); }
    else if (!e.shiftKey && (aktiv === letztes || !this.wurzel.contains(aktiv))) { e.preventDefault(); erstes.focus(); }
  }

  // ------------------------------------------------------------------ Teilen

  bereiteTeilbildVor() {
    if (!this.teilbild) {
      this.teilbild = zeichneTeilbild(this.ctx)
        .then((leinwand) => new Promise((fertig, fehler) => leinwand.toBlob((b) => (b ? fertig(b) : fehler(new Error('toBlob leer'))), 'image/png')))
        .catch((fehler) => { this.teilbild = null; throw fehler; });
    }
    return this.teilbild;
  }

  async teilen(knopf, status) {
    if (knopf.getAttribute('aria-busy') === 'true') return;
    knopf.setAttribute('aria-busy', 'true');
    const melde = (text) => { status.textContent = text; };
    melde('');
    try {
      const blob = await this.bereiteTeilbildVor();
      const name = `mein-solarjahr-${this.jahr}.png`;
      const datei = new File([blob], name, { type: 'image/png' });
      const daten = { files: [datei], title: `Mein Solarjahr ${this.jahr}`, text: `Mein Solarjahr ${this.jahr} mit FIX PV` };
      let geteilt = false;
      if (navigator.canShare?.(daten) && navigator.share) {
        try {
          await navigator.share(daten);
          geteilt = true;
          melde('Danke fürs Teilen!');
        } catch (fehler) {
          if (fehler?.name === 'AbortError') return;     // selbst abgebrochen
        }
      }
      if (!geteilt) {
        const url = URL.createObjectURL(blob);
        const a = h('a', { href: url, download: name, class: 'rb-sr', tabindex: '-1' });
        this.wurzel.append(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
        melde('Bild gespeichert.');
      }
    } catch (fehler) {
      console.error('Teilbild:', fehler);
      melde('Das Bild konnte nicht erstellt werden.');
    } finally {
      knopf.removeAttribute('aria-busy');
    }
  }

  // ------------------------------------------------------------------ Schließen

  schliessen() {
    if (this.geschlossen) return;
    this.geschlossen = true;
    this.stoppeUhr();
    clearTimeout(this.haltUhr);
    clearTimeout(this.sternUhr);
    for (const weg of this.abbau.splice(0)) weg();
    try { this.aktuell?.stopp?.(); } catch { /* egal */ }
    const wurzel = this.wurzel;
    if (wurzel) {
      wurzel.classList.add('rb--zu');
      wurzel.setAttribute('aria-hidden', 'true');
      wurzel.inert = true;
      setTimeout(() => wurzel.remove(), this.reduziert ? 0 : 260);
    }
    for (const el of this.inertGesetzt || []) el.inert = false;
    document.documentElement.classList.remove('rb-offen');
    if (this.vorherFokus?.isConnected) this.vorherFokus.focus({ preventScroll: true });
    if (offen === this) offen = null;
    try { this.beimSchliessen?.(); } catch (fehler) { console.error(fehler); }
  }
}

// ====================================================================== Teilbild (Canvas, 1080 × 1920)

function rundesRechteck(g, x, y, b, hh, r) {
  g.beginPath();
  g.moveTo(x + r, y);
  g.arcTo(x + b, y, x + b, y + hh, r);
  g.arcTo(x + b, y + hh, x, y + hh, r);
  g.arcTo(x, y + hh, x, y, r);
  g.arcTo(x, y, x + b, y, r);
  g.closePath();
}

function schrift(g, gewicht, groesse) {
  g.font = `${gewicht} ${groesse}px ${SCHRIFT}`;
}

/** Schriftgröße so wählen, dass `text` höchstens `breite` breit ist. */
function passendeGroesse(g, text, gewicht, groesse, breite) {
  schrift(g, gewicht, groesse);
  const w = g.measureText(text).width;
  const neu = w > breite ? Math.floor(groesse * (breite / w)) : groesse;
  schrift(g, gewicht, neu);
  return neu;
}

function sonneMalen(g, x, y, r, { glanz = 3.2 } = {}) {
  const schein = g.createRadialGradient(x, y, r * 0.4, x, y, r * glanz);
  schein.addColorStop(0, 'rgba(255, 206, 102, 0.62)');
  schein.addColorStop(0.45, 'rgba(255, 170, 70, 0.2)');
  schein.addColorStop(1, 'rgba(255, 170, 70, 0)');
  g.fillStyle = schein;
  g.beginPath(); g.arc(x, y, r * glanz, 0, Math.PI * 2); g.fill();
  const scheibe = g.createRadialGradient(x - r * 0.25, y - r * 0.3, r * 0.05, x, y, r);
  scheibe.addColorStop(0, '#FFFBEA');
  scheibe.addColorStop(0.5, '#FFDE73');
  scheibe.addColorStop(1, '#FFB12B');
  g.fillStyle = scheibe;
  g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
}

/** Strahlenkranz hinter der Sonnen-Null (wie im Intro der Story). */
function strahlenMalen(g, x, y, r, { anzahl = 28, laenge = 2.4 } = {}) {
  g.save();
  g.translate(x, y);
  const verlauf = g.createRadialGradient(0, 0, r * 0.95, 0, 0, r * laenge);
  verlauf.addColorStop(0, 'rgba(255, 214, 110, 0.6)');
  verlauf.addColorStop(1, 'rgba(255, 214, 110, 0)');
  g.fillStyle = verlauf;
  for (let i = 0; i < anzahl; i += 1) {
    const w = (i / anzahl) * Math.PI * 2 - Math.PI / 2;
    const kurz = i % 2 === 1;
    const halb = kurz ? 0.03 : 0.052;
    const l = r * laenge * (kurz ? 0.78 : 1);
    g.beginPath();
    g.moveTo(Math.cos(w - halb) * r * 0.95, Math.sin(w - halb) * r * 0.95);
    g.lineTo(Math.cos(w) * l, Math.sin(w) * l);
    g.lineTo(Math.cos(w + halb) * r * 0.95, Math.sin(w + halb) * r * 0.95);
    g.closePath();
    g.fill();
  }
  g.restore();
}

function textZeile(g, text, x, y, { gewicht = 700, groesse = 40, farbe = '#fff', ausrichtung = 'left', abstand = 0, breite = 0 } = {}) {
  if (breite) passendeGroesse(g, text, gewicht, groesse, breite); else schrift(g, gewicht, groesse);
  if ('letterSpacing' in g) g.letterSpacing = `${abstand}px`;
  g.fillStyle = farbe;
  g.textAlign = ausrichtung;
  g.textBaseline = 'alphabetic';
  g.fillText(text, x, y);
  if ('letterSpacing' in g) g.letterSpacing = '0px';
}

/** Zerlegt einen Satz in Zeilen bis `breite`. */
function umbrechen(g, text, breite) {
  const zeilen = [];
  let zeile = '';
  for (const wort of String(text).split(/[ \t\n]+/)) {
    const probe = zeile ? `${zeile} ${wort}` : wort;
    if (g.measureText(probe).width > breite && zeile) { zeilen.push(zeile); zeile = wort; } else zeile = probe;
  }
  if (zeile) zeilen.push(zeile);
  return zeilen;
}

async function zeichneTeilbild(ctx) {
  const { k, jahr, kontakt } = ctx;
  const B = 1080;
  const H = 1920;
  const leinwand = document.createElement('canvas');
  leinwand.width = B;
  leinwand.height = H;
  const g = leinwand.getContext('2d');
  if (!g) throw new Error('Canvas nicht verfügbar');
  const logo = ladeBild(LOGO_URL).catch(() => null);

  // Himmel: Tannengrün oben, warmes Licht erst hinter den Bergen (Kacheln bleiben gut lesbar)
  const himmel = g.createLinearGradient(0, 0, 0, H);
  [[0, '#03110C'], [0.3, '#0A3127'], [0.55, '#154B3D'], [0.7, '#2A6650'], [0.79, '#C99A55'], [0.86, '#FFD27A']]
    .forEach(([o, f]) => himmel.addColorStop(o, f));
  g.fillStyle = himmel;
  g.fillRect(0, 0, B, H);

  // Sterne oben, dezent
  let zz = 7;
  const zufall = () => ((zz = (zz * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < 70; i += 1) {
    g.fillStyle = `rgba(255,255,255,${(0.25 + zufall() * 0.55).toFixed(2)})`;
    g.beginPath(); g.arc(zufall() * B, zufall() * 620, 1 + zufall() * zufall() * 3.2, 0, Math.PI * 2); g.fill();
  }

  // Glühen am Horizont: die Sonne ist gerade hinter den Bergen
  g.save();
  g.translate(B / 2, 1500);
  g.scale(1.7, 0.5);
  const gluehen = g.createRadialGradient(0, 0, 0, 0, 0, 560);
  gluehen.addColorStop(0, 'rgba(255, 214, 120, 0.95)');
  gluehen.addColorStop(0.35, 'rgba(255, 176, 80, 0.55)');
  gluehen.addColorStop(1, 'rgba(255, 150, 60, 0)');
  g.fillStyle = gluehen;
  g.beginPath(); g.arc(0, 0, 560, 0, Math.PI * 2); g.fill();
  g.restore();

  // Berge (gleiche Formen wie in der Story), Breite 400 → 1080
  const m = 2.7;
  const oben = 1000;
  g.save();
  g.setTransform(m, 0, 0, m, 0, oben);
  const fern = new Path2D(BERG_FERN);
  g.fillStyle = '#2C4E4A'; g.fill(fern);
  g.save(); g.clip(new Path2D(SCHNEELINIE)); g.fillStyle = '#F3E4D2'; g.fill(fern); g.restore();
  g.fillStyle = '#163A2B'; g.fill(new Path2D(BERG_MITTE));
  g.fillStyle = '#0C2A1D'; g.fill(new Path2D(HUEGEL));
  g.restore();

  // Kopf: „Mein Solarjahr" + Jahr mit Sonnen-Null
  const mitte = B / 2;
  textZeile(g, 'MEIN SOLARJAHR', mitte, 250, { gewicht: 750, groesse: 50, farbe: '#B9F2A1', ausrichtung: 'center', abstand: 9 });
  const jahrText = String(jahr);
  const gross = 300;
  schrift(g, 850, gross);
  if ('letterSpacing' in g) g.letterSpacing = '-6px';
  const pos = jahrText.indexOf('0');
  const basis = 540;
  g.fillStyle = '#FFFFFF';
  g.textBaseline = 'alphabetic';
  if (pos < 0) {
    g.textAlign = 'center';
    g.fillText(jahrText, mitte, basis);
  } else {
    const vor = jahrText.slice(0, pos);
    const nach = jahrText.slice(pos + 1);
    const d = gross * 0.64;
    const luft = gross * 0.035;
    const wVor = g.measureText(vor).width;
    const wNach = g.measureText(nach).width;
    const x0 = mitte - (wVor + luft + d + luft + wNach) / 2;
    const sx = x0 + wVor + luft + d / 2;
    const sy = basis - gross * 0.36;
    strahlenMalen(g, sx, sy, d / 2);
    schrift(g, 850, gross);
    if ('letterSpacing' in g) g.letterSpacing = '-6px';
    g.fillStyle = '#FFFFFF';
    g.textAlign = 'left';
    g.fillText(vor, x0, basis);
    g.fillText(nach, x0 + wVor + luft + d + luft, basis);
    sonneMalen(g, sx, sy, d / 2, { glanz: 2.1 });
  }
  if ('letterSpacing' in g) g.letterSpacing = '0px';

  // Held: Sonnenstrom
  const heldText = `${k.pvText}\u00A0kWh`;
  textZeile(g, heldText, mitte, 772, { gewicht: 850, groesse: 168, farbe: '#FFFFFF', ausrichtung: 'center', abstand: -3, breite: 940 });
  textZeile(g, 'Sonnenstrom erzeugt', mitte, 848, { gewicht: 600, groesse: 50, farbe: 'rgba(255,255,255,0.88)', ausrichtung: 'center' });

  // Kacheln 2 × 2
  const kacheln = [
    k.hatVerbrauch ? [`${zahl(k.autarkie, 0)}\u00A0%`, 'selbst versorgt'] : null,
    k.vorteil ? [`ca.\u00A0${zahl(k.vorteil, 0)}\u00A0€`, 'Vorteil (geschätzt)'] : null,
    k.besterMonat ? [monatName(k.besterMonatIndex + 1), 'Sonnenmonat'] : null,
    k.co2 ? [`ca.\u00A0${k.co2Text} CO₂`, 'eingespart'] : [`ca.\u00A0${zahl(k.km)}\u00A0km`, 'im E-Auto'],
  ].filter(Boolean).slice(0, 4);
  const kb = 450;
  const kh = 176;
  const luecke = 28;
  const startY = 910;
  kacheln.forEach(([wert, name], i) => {
    const x = mitte - kb - luecke / 2 + (i % 2) * (kb + luecke);
    const y = startY + Math.floor(i / 2) * (kh + luecke);
    rundesRechteck(g, x, y, kb, kh, 34);
    g.fillStyle = 'rgba(2, 18, 12, 0.46)';
    g.fill();
    g.strokeStyle = 'rgba(255, 255, 255, 0.16)';
    g.lineWidth = 2;
    g.stroke();
    textZeile(g, wert, x + 36, y + 92, { gewicht: 800, groesse: 66, farbe: '#FFFFFF', breite: kb - 72 });
    textZeile(g, name, x + 36, y + 142, { gewicht: 600, groesse: 36, farbe: '#C8F5B4' });
  });

  // Fußnote mit Annahmen (ehrlich, auch im geteilten Bild)
  const a = k.annahmen;
  const hinweis = mitCo2Zeichen(a.hinweis).trim();
  const notiz = ['Geschätzte Werte („ca.“).', hinweis,
    k.co2 && istZahl(a.co2_kg_kwh) && !/CO₂/.test(hinweis) ? `CO₂: ${co2Faktor(a.co2_kg_kwh)} je kWh${a.co2_quelle ? ` (${a.co2_quelle})` : ''}.` : '',
    !k.co2 ? `E-Auto: ${AUTO_KWH_JE_100KM}\u00A0kWh je 100\u00A0km.` : ''].filter(Boolean).join(' ');
  // Ganze Fußnote zeigen: bei langem Hinweis kleinere Schrift statt Abschneiden
  let notizGroesse = 27;
  let zeilen;
  for (;;) {
    schrift(g, 500, notizGroesse);
    zeilen = umbrechen(g, notiz, 960);
    if (zeilen.length <= 3 || notizGroesse <= 21) break;
    notizGroesse -= 2;
  }
  zeilen = zeilen.slice(0, 4);
  const zeilenAbstand = Math.round(notizGroesse * 1.34);
  const notizY = H - 34 - (zeilen.length - 1) * zeilenAbstand;
  zeilen.forEach((z, i) => textZeile(g, z, mitte, notizY + i * zeilenAbstand, { gewicht: 500, groesse: notizGroesse, farbe: 'rgba(255,255,255,0.8)', ausrichtung: 'center' }));

  // Logo-Plakette (Originallogo auf Weiß) mit Webadresse, auf den dunklen Bergen
  const bild = await logo;
  const web = kontakt?.web ? String(kontakt.web).replace(/^https?:\/\//, '').replace(/^www\./, '').replace(/\/$/, '') : '';
  const pb = 440;
  const ph = web ? 196 : 150;
  const py = notizY - 64 - ph;
  g.save();
  g.shadowColor = 'rgba(0, 0, 0, 0.35)';
  g.shadowBlur = 40;
  g.shadowOffsetY = 12;
  rundesRechteck(g, mitte - pb / 2, py, pb, ph, 32);
  g.fillStyle = '#FFFFFF';
  g.fill();
  g.restore();
  const lb = 330;
  const lh = bild ? (lb * bild.naturalHeight) / bild.naturalWidth : 95;
  const ly = py + (web ? 30 : (ph - lh) / 2);
  if (bild) g.drawImage(bild, mitte - lb / 2, ly, lb, lh);
  else textZeile(g, 'FIX PV', mitte, ly + 76, { gewicht: 800, groesse: 72, farbe: '#17211B', ausrichtung: 'center' });
  if (web) textZeile(g, web, mitte, py + ph - 26, { gewicht: 650, groesse: 30, farbe: '#3B4A42', ausrichtung: 'center' });
  return leinwand;
}
