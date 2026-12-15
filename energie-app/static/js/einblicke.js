/* FIX PV Energie-App – Einblicke (WOW-Runde, Modul „Einblicke-UI“)
   Vorteil heute, CO₂, Rekordtag, Serie, Abzeichen, Speicher-Potenzial und Tipps.

   Schnittstelle (VERTRAG-WOW.md):
     zeichneEinblicke(container, einblicke, { anlage, kontakt })   ohne Tipps
     zeichneTipps(container, tipps, { anlage, kontakt })           Tipps (z. B. einblicke.tipps)

   Beide Funktionen dürfen beliebig oft aufgerufen werden (z. B. nach jeder Aktualisierung):
   Beobachter des vorigen Aufrufs werden aufgeräumt, Beträge zählen nur bei geänderten Werten
   vom zuletzt gezeigten zum neuen Stand. Animationen starten erst, wenn die Karte sichtbar ist
   (IntersectionObserver, document.visibilityState); bei reduzierter Bewegung gibt es keine.

   Kein innerHTML: alle Texte als Textknoten (h()/s() aus format.js). Stil-Attribute nur für
   CSS-Variablen (--wert, --rest …), das erlaubt die CSP (style-src-attr).

   localStorage nur für harmlose Merker, nie für Kundendaten:
     fixpv.feier.<anlage>.<datum>   Rekordfeier an diesem Tag schon gezeigt
     fixpv.abzeichen.<anlage>       JSON-Liste der IDs erreichter Abzeichen, die schon gezeigt wurden
     fixpv.tipp.<id>.<datum>        Tipp an diesem Tag ausgeblendet
   Merker mit Datum von gestern oder früher werden beim ersten Aufruf entfernt. */

import {
  TZ, zahl, euro, kwh, datumLang, monatName, h, s, hochzaehlen, reduzierteBewegung, tippen,
} from './format.js';

// ======================================================================= Grundlagen

const NBSP = '\u00A0';
const istZahl = (w) => typeof w === 'number' && Number.isFinite(w);
const klemme = (w, min, max) => Math.min(max, Math.max(min, w));
let idZaehler = 0;
const neueId = (teil) => `eb-${teil}-${++idZaehler}`;

/** Leerzeichen vor Einheiten fest machen, damit „3,42 €“ nie umbricht. */
const fest = (text) => String(text).replace(/ (€|kWh|kW|%|kg|t|ct)(?![\p{L}\d])/gu, `${NBSP}$1`);

/** Euro: ab 100 € ohne Cent (eine Schätzung braucht dort keine Cent-Genauigkeit). */
const centStellen = (eur) => (Math.abs(eur) >= 100 ? 0 : 2);
const betrag = (eur) => (istZahl(eur) ? fest(euro(eur, centStellen(eur))) : '–');
const energie = (wert) => fest(kwh(wert));
const prozentText = (wert) => (istZahl(wert) ? `${zahl(wert, 0)}${NBSP}%` : '–');
const kurz = (w) => (Number.isInteger(w) ? zahl(w, 0) : zahl(w, 1));
/** Fortschritt 0..1 → ganze Prozent, abgerundet (nie „100 %“ vor dem Ziel), ohne Gleitkomma-Fehler. */
const ganzProzent = (p) => Math.min(Math.floor(klemme(p, 0, 1) * 100 + 1e-6), 100);

/** Kleinste Zahl an Nachkommastellen (bis max), mit der ein Wert exakt dargestellt wird. */
function stellen(w, max = 3) {
  for (let d = 0; d < max; d += 1) {
    if (Math.abs(Math.round(w * 10 ** d) - w * 10 ** d) < 1e-6) return d;
  }
  return max;
}
const cent = (eurJeKwh) => `${zahl(eurJeKwh * 100, stellen(eurJeKwh * 100, 1))}${NBSP}ct`;

function co2Text(kg) {
  if (!istZahl(kg)) return '–';
  if (Math.abs(kg) < 0.05) return `0${NBSP}kg`;
  if (Math.abs(kg) >= 1000) {
    const t = kg / 1000;
    return `${zahl(t, Math.abs(t) >= 100 ? 0 : 1)}${NBSP}t`;
  }
  return `${zahl(kg, Math.abs(kg) < 10 ? 1 : 0)}${NBSP}kg`;
}

/** Heutiges Datum in Wiener Zeit als "YYYY-MM-DD". */
const fIso = new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' });
function heuteWien() {
  const t = {};
  for (const teil of fIso.formatToParts(new Date())) t[teil.type] = teil.value;
  return `${t.year}-${t.month}-${t.day}`;
}
const istIsoDatum = (w) => typeof w === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(w);

// ======================================================================= Merker (localStorage)

const fluechtig = new Map();   // Ersatz für diese Sitzung, wenn localStorage fehlt oder voll ist

function merkerLesen(schluessel) {
  try {
    const wert = window.localStorage.getItem(schluessel);
    if (wert !== null) return wert;
  } catch { /* privater Modus */ }
  return fluechtig.has(schluessel) ? fluechtig.get(schluessel) : null;
}
function merkerSchreiben(schluessel, wert) {
  fluechtig.set(schluessel, wert);
  try { window.localStorage.setItem(schluessel, wert); } catch { /* dann nur für diese Sitzung */ }
}

let alteGeprueft = false;
function alteMerkerEntfernen() {
  if (alteGeprueft) return;
  alteGeprueft = true;
  const heute = heuteWien();
  try {
    const weg = [];
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const k = window.localStorage.key(i) || '';
      const m = /^fixpv\.(?:tipp|feier)\..+\.(\d{4}-\d{2}-\d{2})$/.exec(k);
      if (m && m[1] < heute) weg.push(k);
    }
    for (const k of weg) window.localStorage.removeItem(k);
  } catch { /* egal */ }
}

// ======================================================================= Lebenszyklus, Sichtbarkeit

const zyklen = new WeakMap();   // container → Aufräum-Funktionen des letzten Aufrufs

function neuerZyklus(container) {
  for (const f of zyklen.get(container) || []) {
    try { f(); } catch { /* weiter aufräumen */ }
  }
  const liste = [];
  zyklen.set(container, liste);
  return (f) => { liste.push(f); };
}

const SCHWELLEN = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1];
function genugSichtbar(eintrag, anteil) {
  if (!eintrag.isIntersecting) return false;
  if (eintrag.intersectionRatio >= anteil - 0.001) return true;
  const hoehe = eintrag.rootBounds?.height || window.innerHeight || 1;
  return eintrag.intersectionRect.height >= hoehe * 0.45;   // große Karten: halber Bildschirm reicht
}

/** Ruft fn einmal auf, sobald el zu `anteil` sichtbar ist und die Seite im Vordergrund liegt. */
function wennSichtbar(el, anteil, fn, aufraeumen) {
  if (typeof IntersectionObserver !== 'function') { fn(); return; }
  let sichtbar = false;
  let fertig = false;
  const io = new IntersectionObserver((eintraege) => {
    if (!el.isConnected) { stopp(); return; }   // Container ohne Neuzeichnen entfernt
    sichtbar = genugSichtbar(eintraege[eintraege.length - 1], anteil);
    versuche();
  }, { threshold: SCHWELLEN });
  function stopp() {
    fertig = true;
    io.disconnect();
    document.removeEventListener('visibilitychange', versuche);
  }
  function versuche() {
    if (!fertig && !el.isConnected) { stopp(); return; }
    if (fertig || !sichtbar || document.visibilityState !== 'visible') return;
    stopp();
    fn();
  }
  io.observe(el);
  document.addEventListener('visibilitychange', versuche);
  aufraeumen(stopp);
}

/** Dauer-Animationen (Puls, Flackern) nur, solange el sichtbar ist: setzt die Klasse eb-laeuft. */
function laeuftNurSichtbar(el, aufraeumen) {
  if (typeof IntersectionObserver !== 'function') { el.classList.add('eb-laeuft'); return; }
  let sichtbar = false;
  const stopp = () => { io.disconnect(); document.removeEventListener('visibilitychange', setze); };
  const setze = () => {
    if (!el.isConnected) { stopp(); return; }
    el.classList.toggle('eb-laeuft', sichtbar && document.visibilityState === 'visible');
  };
  const io = new IntersectionObserver((e) => { sichtbar = e[e.length - 1].isIntersecting; setze(); });
  io.observe(el);
  document.addEventListener('visibilitychange', setze);
  aufraeumen(stopp);
}

/** Zuletzt gezeigte Zahlen je Anlage und Wert: beim Neuzeichnen nur von alt nach neu zählen. */
const gezeigt = new Map();

function zaehle(el, ziel, { schluessel, formatieren, anker, aufraeumen, dauer = 1200, anteil = 0.4, danach = null }) {
  if (!istZahl(ziel)) { el.textContent = '–'; return; }
  const von = gezeigt.has(schluessel) ? gezeigt.get(schluessel) : 0;
  if (von === ziel || reduzierteBewegung()) {
    el.textContent = formatieren(ziel);
    gezeigt.set(schluessel, ziel);
    return;
  }
  el.textContent = formatieren(von);
  wennSichtbar(anker || el, anteil, () => {
    gezeigt.set(schluessel, ziel);
    hochzaehlen(el, ziel, { von, dauer, formatieren }).then(() => { if (danach && el.isConnected) danach(); });
  }, aufraeumen);
}

/** Einstiegs-Animation einer Karte (Klasse eb-los) einmal je Sitzung; beim Neuzeichnen still. */
const einstiegGezeigt = new Set();
function einstieg(karte, schluessel, anker, anteil, aufraeumen) {
  if (reduzierteBewegung() || einstiegGezeigt.has(schluessel)) {
    karte.classList.add('eb-los', 'eb-still');
    return;
  }
  wennSichtbar(anker, anteil, () => {
    einstiegGezeigt.add(schluessel);
    karte.classList.add('eb-los');
  }, aufraeumen);
}

// ======================================================================= Ansage für Bildschirmleser

let ansageEl = null;
function ansagen(text) {
  if (!ansageEl || !ansageEl.isConnected) {
    ansageEl = h('div', { class: 'eb-sr', 'aria-live': 'polite', 'aria-atomic': 'true' });
    document.body.append(ansageEl);
  }
  ansageEl.textContent = '';
  setTimeout(() => { ansageEl.textContent = text; }, 60);
}

// ======================================================================= Symbole (eigene Zeichnungen, 24 × 24)

const FLAMME_AUSSEN = 'M12 21.5c-4 0-6.8-2.7-6.8-6.4 0-2.5 1.2-4.4 2.6-6.1.3 1.5 1 2.6 2.1 3.2-.2-3.6 1.6-6.9 4.6-9.2.2 2.9 1.5 4.8 2.9 6.7 1.1 1.6 1.9 3.2 1.9 5.3 0 3.9-3.1 6.5-7.3 6.5z';
const FLAMME_INNEN = 'M12 21.5c-1.8 0-3.1-1.3-3.1-3.1 0-1.5.8-2.5 1.7-3.6.2.9.7 1.5 1.3 1.8.1-1.6.8-2.9 2-3.9.4 1.4 1.2 2.4 1.7 3.4.4.7.6 1.4.6 2.2 0 1.9-1.4 3.2-3.2 3.2z';
const AKKU = ['rect', { x: 2.8, y: 7.2, width: 16, height: 9.6, rx: 2.2 }];

const IKONEN = {
  // Abzeichen (Literal aus dem Vertrag)
  sonne: [['circle', { cx: 12, cy: 12, r: 4.4 }], ['path', { d: 'M12 2.6v2.3M12 19.1v2.3M2.6 12h2.3M19.1 12h2.3M5.35 5.35 7 7M17 17l1.65 1.65M5.35 18.65 7 17M17 7l1.65-1.65' }]],
  blitz: [['path', { d: 'M13.2 2.5 4.8 13.6h6.4l-1 7.9 8.4-11.1h-6.4z' }]],
  haus: [['path', { d: 'M3.5 11.2 12 4.2l8.5 7' }], ['path', { d: 'M5.8 9.6V20h12.4V9.6' }], ['path', { d: 'M10.2 20v-5.2h3.6V20' }]],
  batterie: [AKKU, ['path', { d: 'M21.2 10.4v3.2M6.8 10.4v3.2M10.2 10.4v3.2M13.6 10.4v3.2' }]],
  auto: [['path', { d: 'M4 16.5v-3.6l1.9-4.3A2 2 0 0 1 7.7 7.4h8.6a2 2 0 0 1 1.8 1.2L20 12.9v3.6' }], ['path', { d: 'M3.5 12.9h17' }], ['circle', { cx: 7.6, cy: 17, r: 1.9 }], ['circle', { cx: 16.4, cy: 17, r: 1.9 }], ['path', { d: 'M9.5 17h5' }]],
  krone: [['path', { d: 'M3.6 8.2l3.9 3.6L12 5.2l4.5 6.6 3.9-3.6-1.5 10.3H5.1z' }], ['path', { d: 'M5.4 21h13.2' }]],
  flamme: [['path', { d: FLAMME_AUSSEN }], ['path', { d: FLAMME_INNEN }]],
  blatt: [['path', { d: 'M19.8 4.2C10.5 4.2 4.6 8.9 4.6 15c0 2.9 2.1 5 5 5 6.1 0 10.2-6.3 10.2-15.8z' }], ['path', { d: 'M4.2 21c2.8-4.9 6.6-8.6 11-11' }]],
  stern: [['path', { d: 'M12 3.3l2.47 5.8 6.28.56-4.76 4.14 1.42 6.14L12 16.7l-5.41 3.24 1.42-6.14-4.76-4.14 6.28-.56z' }]],
  schneeflocke: [0, 60, 120].map((w) => ['g', { transform: `rotate(${w} 12 12)` }, [
    ['path', { d: 'M12 2.8v18.4' }], ['path', { d: 'M9.5 4.6 12 7l2.5-2.4M9.5 19.4 12 17l2.5 2.4' }]]]),
  // Tipps
  stecker: [['path', { d: 'M9 2.8v4.4M15 2.8v4.4' }], ['path', { d: 'M6.4 7.2h11.2v3.4a5.6 5.6 0 0 1-11.2 0z' }], ['path', { d: 'M12 16.2v5' }]],
  akkuVoll: [AKKU, ['path', { d: 'M21.2 10.4v3.2' }], ['rect', { x: 5.6, y: 10, width: 10.4, height: 4, rx: 0.8, class: 'eb-ikon-fuellung' }]],
  mond: [['path', { d: 'M19.6 14.6A8 8 0 1 1 9.4 4.4a6.4 6.4 0 0 0 10.2 10.2z' }], ['path', { d: 'M17.2 3.2v3M15.7 4.7h3' }]],
  akkuPlus: [AKKU, ['path', { d: 'M21.2 10.4v3.2M10.8 9.7v4.6M8.5 12h4.6' }]],
  nachbarn: [['path', { d: 'M2.6 13.6 6.6 10l4 3.6M3.9 12.5V20h5.4v-7.5' }], ['path', { d: 'M13.4 13.6l4-3.6 4 3.6M14.7 12.5V20h5.4v-7.5' }], ['path', { d: 'M7.4 6.4c2.6-2.3 6.6-2.3 9.2 0' }], ['path', { d: 'm14.6 4.9 2.1 1.5-1.3 2.2' }]],
  birne: [['path', { d: 'M9.3 17.6h5.4M10.2 20.8h3.6' }], ['path', { d: 'M12 3.2a5.8 5.8 0 0 0-3.5 10.4c.6.5 1 1.2 1 2v.4h5v-.4c0-.8.4-1.5 1-2A5.8 5.8 0 0 0 12 3.2z' }]],
  // Bedienung
  info: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', { d: 'M12 11v5.6' }], ['path', { d: 'M12 7.6h.01' }]],
  schliessen: [['path', { d: 'm6.6 6.6 10.8 10.8M17.4 6.6 6.6 17.4' }]],
  pfeil: [['path', { d: 'M4.5 12h14.5M13.5 6.5 19 12l-5.5 5.5' }]],
  haken: [['path', { d: 'm5.2 12.6 4.4 4.4 9.2-9.8' }]],
  mail: [['rect', { x: 3, y: 5.5, width: 18, height: 13, rx: 2.2 }], ['path', { d: 'm3.6 7.2 8.4 6.3 8.4-6.3' }]],
  telefon: [['path', { d: 'M8.6 3.5H5.7a2 2 0 0 0-2 2.2c.9 7.9 6.6 13.6 14.4 14.5a2 2 0 0 0 2.2-2v-2.9l-4.3-1.8-2.1 2.1a12.4 12.4 0 0 1-6.2-6.2l2.1-2.1z' }]],
  web: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', { d: 'M3 12h18M12 3c2.4 2.6 3.6 5.6 3.6 9s-1.2 6.4-3.6 9c-2.4-2.6-3.6-5.6-3.6-9S9.6 5.6 12 3z' }]],
  teilen: [['path', { d: 'M12 14.5v-11M7.8 7.4 12 3.2l4.2 4.2' }], ['path', { d: 'M8.2 10.5H6.6A1.6 1.6 0 0 0 5 12.1v6.8a1.6 1.6 0 0 0 1.6 1.6h10.8a1.6 1.6 0 0 0 1.6-1.6v-6.8a1.6 1.6 0 0 0-1.6-1.6h-1.6' }]],
  messung: [['path', { d: 'M3.5 19.5h17' }], ['path', { d: 'm4.5 15.5 4-4.5 3.5 3 6.5-7.5' }], ['path', { d: 'M15.6 6.2h3.2v3.2' }]],
};
const ABZEICHEN_IKONEN = new Set(['sonne', 'blitz', 'haus', 'batterie', 'auto', 'krone', 'flamme', 'blatt', 'stern', 'schneeflocke']);

function baueTeil([tag, eig, kinder = []]) {
  return s(tag, eig, kinder.map(baueTeil));
}
function ikon(name, klasse = '') {
  const teile = IKONEN[name] || IKONEN.stern;
  return s('svg', {
    viewBox: '0 0 24 24', class: klasse ? `eb-ikon ${klasse}` : 'eb-ikon', 'aria-hidden': 'true', focusable: 'false',
  }, teile.map(baueTeil));
}

/** Gefüllte Flamme mit hellem Kern (Serie). */
function flammeVoll() {
  return s('svg', { viewBox: '0 0 24 24', class: 'eb-flamme', 'aria-hidden': 'true', focusable: 'false' },
    s('path', { class: 'eb-flamme-aussen', d: FLAMME_AUSSEN }),
    s('path', { class: 'eb-flamme-kern', d: FLAMME_INNEN }));
}

// ======================================================================= Medaille (Abzeichen, Rekord)

const RING_R = 30;
const RING_UMFANG = 2 * Math.PI * RING_R;

/** Runde Medaille: Ring (Fortschritt), Scheibe (Farbverlauf je Symbol), Symbol und Funken.
    Gestaltung und Farben in einblicke.css (.eb-med[data-farbe=…]). */
function medaille(icon, { erreicht = true, fortschritt = 1, klasse = '' } = {}) {
  const name = ABZEICHEN_IKONEN.has(icon) ? icon : 'stern';
  const p = erreicht ? 1 : klemme(fortschritt, 0, 1);
  const wert = s('circle', {
    class: 'eb-med-wert', cx: 32, cy: 32, r: RING_R, transform: 'rotate(-90 32 32)',
    'stroke-dasharray': RING_UMFANG.toFixed(2),
  });
  wert.setAttribute('style', `--rest: ${(RING_UMFANG * (1 - p)).toFixed(2)}px; --voll: ${RING_UMFANG.toFixed(2)}px`);
  if (!erreicht && p <= 0) wert.setAttribute('visibility', 'hidden');   // sonst bleibt ein Punkt vom runden Linienende
  const funken = s('g', { class: 'eb-funken' },
    Array.from({ length: 8 }, (_, i) => s('path', { d: 'M32 -1.5v-6', transform: `rotate(${i * 45 + 22.5} 32 32)` })));
  return h('span', { class: `eb-med ${erreicht ? 'eb-med-erreicht' : 'eb-med-offen'} ${klasse}`.trim(), 'data-farbe': name, 'aria-hidden': 'true' },
    s('svg', { class: 'eb-med-ring', viewBox: '0 0 64 64', focusable: 'false' },
      s('circle', { class: 'eb-med-spur', cx: 32, cy: 32, r: RING_R }), wert, funken),
    h('span', { class: 'eb-med-grund' }),
    h('span', { class: 'eb-med-scheibe' }),
    ikon(name, 'eb-med-ikon'));
}

// ======================================================================= Kontakt, Links, Teilen

function webAdresse(roh) {
  let a = String(roh || '').trim();
  if (!a) return null;
  if (!/^https?:\/\//i.test(a)) a = `https://${a}`;
  try {
    const u = new URL(a);
    return ['http:', 'https:'].includes(u.protocol) ? u.href : null;
  } catch { return null; }
}

/** "https://www.fix-pv.com/" → "fix-pv.com" (für Beschriftungen). */
function webName(adresse) {
  try { return new URL(adresse).hostname.replace(/^www\./, ''); } catch { return 'Website'; }
}

/** Link aus Daten (Tipp): nur http(s), mailto und tel; extern → neues Fenster. */
function sichererLink(roh) {
  if (!roh) return null;
  try {
    const u = new URL(String(roh), window.location.href);
    if (!['http:', 'https:', 'mailto:', 'tel:'].includes(u.protocol)) return null;
    return { href: u.href, extern: /^https?:$/.test(u.protocol) && u.origin !== window.location.origin };
  } catch { return null; }
}

function teilenDaten(text, kontakt) {
  const url = webAdresse(kontakt?.web);
  return url ? { title: 'FIX PV', text, url } : { title: 'FIX PV', text };
}

function teilenKnopf(daten, klasse) {
  if (typeof navigator.share !== 'function') return null;
  const knopf = h('button', { type: 'button', class: klasse }, ikon('teilen'), 'Teilen');
  knopf.addEventListener('click', async () => {
    tippen();
    try { await navigator.share(daten); } catch { /* abgebrochen */ }
  });
  return knopf;
}

/** Ziel des Knopfs „Unverbindlich beraten lassen“: E-Mail, sonst Telefon, sonst Website. */
function beratungsZiel(kontakt, anlage, sp) {
  const k = kontakt || {};
  const email = String(k.email || '').trim();
  const nummer = String(k.telefon || '').replace(/[^\d+]/g, '');
  const telefon = nummer ? { href: `tel:${nummer}`, text: String(k.telefon).trim() } : null;
  if (/^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[^\s@<>(),;:"]+$/.test(email)) {
    const name = String(anlage?.name || '').trim();
    const betreff = name ? `Speicher-Beratung – ${name}` : 'Speicher-Beratung';
    const zeilen = [
      'Guten Tag,', '',
      'ich interessiere mich für einen Stromspeicher und bitte um eine unverbindliche Beratung.', '',
      'Mit freundlichen Grüßen', '', '', '---',
      name ? `Anlage: ${name}` : null,
      anlage?.id ? `Anlagen-Nr.: ${anlage.id}` : null,
      sp ? `Schätzung in der App: ${kurz(sp.groesse_kwh)}-kWh-Speicher, ca. ${energie(sp.mehr_eigenverbrauch_kwh_jahr)} mehr Eigenverbrauch, ca. ${betrag(sp.ersparnis_eur_jahr)} im Jahr` : null,
    ].filter((z) => typeof z === 'string');
    const href = `mailto:${encodeURIComponent(email).replace('%40', '@')}?subject=${encodeURIComponent(betreff)}&body=${encodeURIComponent(zeilen.join('\r\n'))}`;
    return { art: 'mail', href, telefon };
  }
  if (telefon) return { art: 'tel', href: telefon.href, telefon: null, nummer: telefon.text };
  const web = webAdresse(k.web);
  return web ? { art: 'web', href: web, telefon: null } : null;
}

// ======================================================================= Einblicke

/**
 * Zeichnet die Einblicke-Karten in `container` (ersetzt dessen Inhalt). Tipps zeichnet zeichneTipps().
 * @param {HTMLElement} container
 * @param {object} einblicke  Einblicke laut VERTRAG-WOW.md
 * @param {{anlage?: object, kontakt?: object}} optionen
 */
export function zeichneEinblicke(container, einblicke, { anlage = null, kontakt = null } = {}) {
  const aufraeumen = neuerZyklus(container);
  alteMerkerEntfernen();
  const e = einblicke;
  if (!e || typeof e !== 'object') { container.replaceChildren(); return; }

  const kx = { anlage, kontakt, aufraeumen, anlageId: String(anlage?.id ?? 'anlage') };
  const wurzel = h('div', { class: 'eb' });
  const feier = e.heute_ist_rekord && e.rekord_tag ? karteFeier(e, kx) : null;

  const kacheln = [];
  const hatCo2 = istZahl(e.co2_heute_kg) || istZahl(e.co2_jahr_kg);
  if (hatCo2) kacheln.push((breit) => kachelCo2(e, breit));
  if (istZahl(e.serie_tage) && e.serie_tage >= 1) kacheln.push(() => kachelSerie(e, kx));
  if (e.rekord_tag && !feier) kacheln.push(() => kachelRekord(e));

  wurzel.append(karteVorteil(e, kx));
  if (feier) wurzel.append(feier);
  if (kacheln.length) {
    // ungerade Anzahl: die erste Kachel (CO₂ hat zwei Werte) geht über die ganze Breite
    const ungerade = kacheln.length % 2 === 1;
    wurzel.append(h('div', { class: 'eb-kacheln' }, kacheln.map((baue, i) => baue(ungerade && i === 0))));
  }
  if (e.speicher_potenzial) wurzel.append(karteSpeicher(e.speicher_potenzial, e, kx));
  const abzeichen = bereichAbzeichen(e, kx);
  if (abzeichen) wurzel.append(abzeichen);

  container.replaceChildren(wurzel);
}

// ----------------------------------------------------------------------- Vorteil heute

function karteVorteil(e, kx) {
  const titelId = neueId('vorteil');
  const panelId = neueId('annahmen');
  const [jahr, monat] = String(e.datum || '').split('-').map(Number);

  const heuteZahl = h('span', { class: 'eb-held-zahl' });
  const monatZahl = h('span');
  const jahrZahl = h('span');

  const panel = annahmenPanel(e, panelId);
  panel.hidden = true;
  const iKnopf = h('button', {
    type: 'button', class: 'eb-i', 'aria-expanded': 'false', 'aria-controls': panelId,
  }, ikon('info'), h('span', { class: 'eb-sr', text: 'So rechnen wir' }));
  iKnopf.addEventListener('click', () => {
    const offen = iKnopf.getAttribute('aria-expanded') !== 'true';
    iKnopf.setAttribute('aria-expanded', String(offen));
    panel.hidden = !offen;
    tippen();
  });

  const zeitraum = (label, zahlEl, wert) => h('div', { class: 'eb-zeitraum' },
    h('dt', { text: label }),
    h('dd', {},
      h('span', { 'aria-hidden': 'true' }, h('span', { class: 'eb-ca-klein', text: 'ca.' }), ' ', zahlEl, `${NBSP}€`),
      h('span', { class: 'eb-sr', text: `ca. ${betrag(wert)}` })));

  const karte = h('section', { class: 'eb-karte eb-vorteil', 'aria-labelledby': titelId },
    sonnenDeko(),
    h('div', { class: 'eb-kopfzeile' },
      h('h3', { id: titelId, class: 'eb-label', text: 'Ihr Vorteil heute' }),
      iKnopf),
    h('p', { class: 'eb-held' },
      h('span', { class: 'eb-held-sicht', 'aria-hidden': 'true' },
        h('span', { class: 'eb-ca', text: 'ca.' }),
        heuteZahl,
        h('span', { class: 'eb-held-einheit', text: '€' })),
      h('span', { class: 'eb-sr', text: `ca. ${betrag(e.vorteil_heute_eur)}` })),
    h('p', { class: 'eb-held-unter', text: 'Ersparnis und Einspeisevergütung' }),
    h('dl', { class: 'eb-zeitraeume' },
      zeitraum(monat ? `Im ${monatName(monat)}` : 'Diesen Monat', monatZahl, e.vorteil_monat_eur),
      zeitraum(jahr ? `Im Jahr ${jahr}` : 'Dieses Jahr', jahrZahl, e.vorteil_jahr_eur)),
    panel);

  const geld = (ziel) => (x) => zahl(x, centStellen(ziel));
  const gemeinsam = { anker: karte, aufraeumen: kx.aufraeumen, anteil: 0.45 };
  const glanz = () => {
    karte.classList.remove('eb-glanz');
    void karte.offsetWidth;   // Animation neu starten
    karte.classList.add('eb-glanz');
  };
  zaehle(heuteZahl, e.vorteil_heute_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|heute`, formatieren: geld(e.vorteil_heute_eur), dauer: 1400, danach: glanz });
  zaehle(monatZahl, e.vorteil_monat_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|monat`, formatieren: geld(e.vorteil_monat_eur), dauer: 1400 });
  zaehle(jahrZahl, e.vorteil_jahr_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|jahr`, formatieren: geld(e.vorteil_jahr_eur), dauer: 1400 });
  einstieg(karte, `${kx.anlageId}|vorteil`, karte, 0.3, kx.aufraeumen);
  return karte;
}

/** Sonne in der Ecke mit Lichtbögen (nur Schmuck). Mittelpunkt knapp außerhalb der Kartenecke;
    gezeichnet wird je Bogen nur das sichtbare Viertel (vom rechten Rand zum oberen Rand). */
function sonnenDeko() {
  const M = 150;   // Mittelpunkt im 300er-Raster
  return h('span', { class: 'eb-deko', 'aria-hidden': 'true' },
    h('span', { class: 'eb-deko-glut' }),
    s('svg', { class: 'eb-deko-boegen', viewBox: '0 0 300 300', focusable: 'false' },
      [62, 92, 122, 152].map((r, i) => {
        const laenge = ((Math.PI * r) / 2).toFixed(1);
        const bogen = s('path', { class: `eb-bogen eb-bogen-${i + 1}`, d: `M${M} ${M + r}A${r} ${r} 0 0 1 ${M - r} ${M}` });
        bogen.setAttribute('stroke-dasharray', laenge);
        bogen.setAttribute('style', `--umfang: ${laenge}px`);
        return bogen;
      })));
}

function annahmenPanel(e, id) {
  const a = e.annahmen || {};
  const zeilen = [];
  if (istZahl(a.bezugspreis_eur_kwh)) zeilen.push(['Strompreis', `${cent(a.bezugspreis_eur_kwh)} je kWh`]);
  if (istZahl(a.einspeiseverguetung_eur_kwh)) zeilen.push(['Einspeisevergütung', `${cent(a.einspeiseverguetung_eur_kwh)} je kWh`]);
  const co2Gezeigt = istZahl(e.co2_heute_kg) || istZahl(e.co2_jahr_kg);
  if (co2Gezeigt && istZahl(a.co2_kg_kwh)) {
    zeilen.push(['CO₂-Faktor', `${zahl(a.co2_kg_kwh, stellen(a.co2_kg_kwh))}${NBSP}kg je kWh`]);
  }
  if (co2Gezeigt && a.co2_quelle) zeilen.push(['CO₂-Quelle', String(a.co2_quelle)]);
  return h('div', { id, class: 'eb-annahmen' },
    h('p', { class: 'eb-annahmen-titel', text: 'So rechnen wir' }),
    a.hinweis ? h('p', { class: 'eb-annahmen-text', text: a.hinweis }) : null,
    zeilen.length ? h('dl', { class: 'eb-annahmen-liste' },
      zeilen.map(([name, wert]) => h('div', {}, h('dt', { text: name }), h('dd', { text: wert })))) : null,
    h('p', { class: 'eb-annahmen-fuss', text: 'Alle Beträge sind Schätzungen, keine Abrechnung.' }));
}

// ----------------------------------------------------------------------- Kacheln

function kachel({ art, symbol, label, kinder, breit = false }) {
  const id = neueId(art);
  return h('section', { class: `eb-kachel eb-kachel-${art}${breit ? ' eb-breit' : ''}`, 'aria-labelledby': id },
    h('span', { class: 'eb-kachel-symbol', 'aria-hidden': 'true' }, symbol),
    h('h3', { id, class: 'eb-kachel-label', text: label }),
    kinder);
}

function kachelCo2(e, breit) {
  const [jahr] = String(e.datum || '').split('-').map(Number);
  const teile = [];
  if (istZahl(e.co2_heute_kg)) {
    teile.push(h('p', { class: 'eb-kachel-wert' }, h('span', { class: 'eb-ca-klein', text: 'ca. ' }), co2Text(e.co2_heute_kg)),
      h('p', { class: 'eb-kachel-unter', text: 'heute' }));
  }
  if (istZahl(e.co2_jahr_kg)) {
    const jahrText = jahr ? `im Jahr ${jahr}` : 'dieses Jahr';
    teile.push(teile.length
      ? h('p', { class: 'eb-kachel-neben' }, h('strong', { text: `ca. ${co2Text(e.co2_jahr_kg)}` }), ` ${jahrText}`)
      : h('p', { class: 'eb-kachel-wert' }, h('span', { class: 'eb-ca-klein', text: 'ca. ' }), co2Text(e.co2_jahr_kg)),
    teile.length === 0 ? h('p', { class: 'eb-kachel-unter', text: jahrText }) : null);
  }
  return kachel({ art: 'co2', symbol: ikon('blatt'), label: 'CO₂ vermieden', breit, kinder: h('div', { class: 'eb-kachel-inhalt' }, teile) });
}

function kachelSerie(e, kx) {
  const n = Math.floor(e.serie_tage);
  // Kette: ein Glied je Tag der Serie (höchstens 7, dann „+n“); bewusst ohne leere Plätze,
  // weil die Daten kein Ziel nennen
  const glieder = Array.from({ length: Math.min(n, 7) }, (_, i) => {
    const glied = h('span', { class: 'eb-kette-glied' });
    glied.setAttribute('style', `--i: ${i}`);
    return glied;
  });
  const kette = h('span', { class: 'eb-kette', 'aria-hidden': 'true' }, glieder,
    n > 7 ? h('span', { class: 'eb-kette-mehr', text: `+${zahl(n - 7)}` }) : null);
  const kinder = n === 1
    ? [h('p', { class: 'eb-kachel-wert' }, '1', h('span', { class: 'eb-kachel-einheit', text: `${NBSP}Tag` })),
      h('p', { class: 'eb-kachel-unter', text: fest('Gestern mindestens 50 % selbst versorgt. Der Anfang einer Serie!') })]
    : [h('p', { class: 'eb-kachel-wert' }, zahl(n), h('span', { class: 'eb-kachel-einheit', text: `${NBSP}Tage in Folge` })),
      h('p', { class: 'eb-kachel-unter', text: fest('mindestens 50 % selbst versorgt') })];
  const k = kachel({ art: 'serie', symbol: flammeVoll(), label: 'Ihre Serie', kinder: h('div', { class: 'eb-kachel-inhalt' }, kinder, kette) });
  laeuftNurSichtbar(k, kx.aufraeumen);
  einstieg(k, `${kx.anlageId}|serie|${n}`, k, 0.6, kx.aufraeumen);
  return k;
}

function kachelRekord(e) {
  const r = e.rekord_tag;
  return kachel({
    art: 'rekord', symbol: ikon('krone'), label: 'Ihr Rekordtag',
    kinder: h('div', { class: 'eb-kachel-inhalt' },
      h('p', { class: 'eb-kachel-wert', text: energie(r.pv_kwh) }),
      h('p', { class: 'eb-kachel-unter', text: istIsoDatum(r.datum) ? `am ${datumLang(r.datum)}` : '' })),
  });
}

// ----------------------------------------------------------------------- Rekord heute: Feier

/** „seit Inbetriebnahme“, wenn der Rekord-Zeitraum des Servers bis zur Inbetriebnahme reicht: laufender
 *  Monat und die 23 Monate davor (VERTRAG-WOW: 24 Kalendermonate). Inbetriebnahme im Dezember 2024 und
 *  heute Dezember 2026 sind 24 Monate Abstand – der Zeitraum beginnt aber erst am 1. Jänner 2025. */
function rekordZeitraum(datum, anlage) {
  const seit = anlage?.inbetriebnahme;
  if (istIsoDatum(seit) && istIsoDatum(datum)) {
    const [j1, m1] = seit.split('-').map(Number);
    const [j2, m2] = datum.split('-').map(Number);
    if ((j2 - j1) * 12 + (m2 - m1) <= 23) return 'seit Inbetriebnahme';
  }
  return 'in den letzten zwei Jahren';
}

function karteFeier(e, kx) {
  const r = e.rekord_tag;
  const titelId = neueId('feier');
  const schluessel = `fixpv.feier.${kx.anlageId}.${istIsoDatum(e.datum) ? e.datum : heuteWien()}`;
  const wertEl = h('span', { class: 'eb-feier-zahl' });
  const teilen = teilenKnopf(teilenDaten(
    `Neuer Rekord: Meine PV-Anlage hat heute ${energie(r.pv_kwh)} Sonnenstrom erzeugt – so viel wie noch an keinem Tag ${rekordZeitraum(e.datum, kx.anlage)}.`,
    kx.kontakt), 'eb-knopf-leise');

  const karte = h('section', { class: 'eb-karte eb-feier', 'aria-labelledby': titelId },
    h('span', { class: 'eb-feier-strahlen', 'aria-hidden': 'true' }),
    h('span', { class: 'eb-feier-glanz', 'aria-hidden': 'true' }),
    medaille('krone', { klasse: 'eb-med-feier' }),
    h('p', { class: 'eb-chip eb-chip-gold', text: 'Neuer Rekord' }),
    h('h3', { id: titelId, class: 'eb-feier-titel', text: 'Ihr bester Sonnentag' }),
    h('p', { class: 'eb-feier-wert' },
      h('span', { 'aria-hidden': 'true' }, wertEl, h('span', { class: 'eb-feier-einheit', text: `${NBSP}kWh` })),
      h('span', { class: 'eb-sr', text: energie(r.pv_kwh) })),
    h('p', { class: 'eb-feier-text', text: `Heute schon erzeugt – mehr als an jedem anderen Tag ${rekordZeitraum(e.datum, kx.anlage)}.` }),
    teilen);

  const stellenKwh = Math.abs(r.pv_kwh) < 100 ? 1 : 0;
  const gefeiert = merkerLesen(schluessel) === '1';
  if (gefeiert || reduzierteBewegung()) {
    karte.classList.add('eb-gefeiert');
    wertEl.textContent = zahl(r.pv_kwh, stellenKwh);
    if (!gefeiert) merkerSchreiben(schluessel, '1');
  } else {
    wertEl.textContent = zahl(0, stellenKwh);
    wennSichtbar(karte, 0.5, () => {
      merkerSchreiben(schluessel, '1');
      karte.classList.add('eb-feiert');
      tippen(14);
      hochzaehlen(wertEl, r.pv_kwh, { dauer: 1600, formatieren: (x) => zahl(x, stellenKwh) });
      ansagen(`Neuer Rekord: heute schon ${energie(r.pv_kwh)} erzeugt.`);
    }, kx.aufraeumen);
  }
  return karte;
}

// ----------------------------------------------------------------------- Speicher-Potenzial

function karteSpeicher(sp, e, kx) {
  const titelId = neueId('speicher');
  const vorher = klemme(Number(sp.autarkie_vorher_prozent) || 0, 0, 100);
  const nachher = klemme(Number(sp.autarkie_nachher_prozent) || 0, vorher, 100);
  const a = e.annahmen || {};
  const tage = Math.round(Number(sp.zeitraum_tage) || 0);

  const balken = (stil, ...teile) => h('span', { class: `eb-balken ${stil}`, 'aria-hidden': 'true' }, ...teile);
  const fuellung = (klasse, von, breite) => {
    const el = h('span', { class: klasse });
    el.setAttribute('style', `--von: ${von.toFixed(1)}; --wert: ${breite.toFixed(1)}`);
    return el;
  };

  const ziel = beratungsZiel(kx.kontakt, kx.anlage, sp);
  let cta = null;
  if (ziel) {
    const symbol = ziel.art === 'mail' ? 'mail' : ziel.art === 'tel' ? 'telefon' : 'web';
    const wie = { mail: 'per E-Mail', tel: `Anruf: ${ziel.nummer}` }[ziel.art] || webName(ziel.href);
    cta = h('a', {
      class: 'eb-cta', href: ziel.href,
      target: ziel.art === 'web' ? '_blank' : null, rel: ziel.art === 'web' ? 'noopener' : null,
    },
    h('span', { class: 'eb-cta-text' }, 'Unverbindlich beraten lassen',
      h('span', { class: 'eb-cta-unter' }, ikon(symbol), wie),
      ziel.art === 'web' ? h('span', { class: 'eb-sr', text: ' (öffnet eine neue Seite)' }) : null),
    h('span', { class: 'eb-cta-los', 'aria-hidden': 'true' }, ikon('pfeil')));
    cta.addEventListener('click', () => tippen());
  }

  const rechnung = [
    tage >= 360 ? 'Schätzung aus Ihren Messwerten der letzten 365 Tage.'
      : tage > 0 ? `Schätzung aus ${zahl(tage)} Tagen Messwerten, auf ein Jahr hochgerechnet.` : 'Schätzung aus Ihren Messwerten.',
    istZahl(a.bezugspreis_eur_kwh) && istZahl(a.einspeiseverguetung_eur_kwh)
      ? `Gerechnet mit ${cent(a.bezugspreis_eur_kwh)} Bezugspreis abzüglich ${cent(a.einspeiseverguetung_eur_kwh)} Einspeisevergütung je kWh.` : '',
    'Wie viel es wirklich ist, hängt von Verbrauch und Wetter ab.',
  ].filter(Boolean).join(' ');

  const vergleich = h('div', { class: 'eb-vergleich' },
    h('p', { class: 'eb-vergleich-titel', text: 'Selbst versorgt' }),
    h('div', { class: 'eb-balken-zeile' },
      h('span', { class: 'eb-balken-name', text: 'Bisher' }),
      h('span', { class: 'eb-balken-wert', text: prozentText(vorher) }),
      balken('eb-balken-vorher', fuellung('eb-balken-basis', 0, vorher))),
    h('div', { class: 'eb-balken-zeile eb-balken-nachher' },
      h('span', { class: 'eb-balken-name', text: `Mit ${kurz(sp.groesse_kwh)}-kWh-Speicher` }),
      h('span', { class: 'eb-balken-wert' }, h('span', { class: 'eb-ca-klein', text: 'ca. ' }), prozentText(nachher)),
      balken('eb-balken-mit', fuellung('eb-balken-basis', 0, vorher), fuellung('eb-balken-plus', vorher, nachher - vorher))));

  const karte = h('section', { class: 'eb-karte eb-speicher', 'aria-labelledby': titelId },
    h('span', { class: 'eb-speicher-licht', 'aria-hidden': 'true' }),
    h('p', { class: 'eb-chip eb-chip-hell' }, ikon('messung'), 'Schätzung aus Ihren Messwerten'),
    h('div', { class: 'eb-speicher-kopf' },
      h('h3', { id: titelId, class: 'eb-speicher-titel' },
        `Mit einem ${kurz(sp.groesse_kwh)}-kWh-Speicher hätten Sie ca.${NBSP}${energie(sp.mehr_eigenverbrauch_kwh_jahr)} im Jahr mehr selbst genutzt.`),
      akkuGrafik()),
    h('p', { class: 'eb-speicher-betrag' },
      h('span', { class: 'eb-speicher-ca', text: 'ca.' }),
      h('span', { class: 'eb-speicher-zahl', text: betrag(sp.ersparnis_eur_jahr) }),
      h('span', { class: 'eb-speicher-pro', text: 'Ersparnis im Jahr' })),
    vergleich,
    cta,
    ziel?.telefon ? h('p', { class: 'eb-cta-alt' }, 'Lieber anrufen? ', h('a', { href: ziel.telefon.href, text: ziel.telefon.text })) : null,
    h('p', { class: 'eb-fussnote', text: rechnung }));

  einstieg(karte, `${kx.anlageId}|speicher`, vergleich, 0.6, kx.aufraeumen);
  return karte;
}

/** Speicher-Grafik: Akku, der sich mit Sonnenstrom füllt. */
function akkuGrafik() {
  return s('svg', { class: 'eb-akku', viewBox: '0 0 56 84', 'aria-hidden': 'true', focusable: 'false' },
    s('rect', { class: 'eb-akku-pol', x: 20, y: 2, width: 16, height: 7, rx: 2.5 }),
    s('rect', { class: 'eb-akku-huelle', x: 4, y: 8, width: 48, height: 72, rx: 11 }),
    s('rect', { class: 'eb-akku-ladung', x: 10, y: 14, width: 36, height: 60, rx: 6 }),
    s('path', { class: 'eb-akku-blitz', d: 'M30.5 26 21 45h8l-2.5 14L36 39.5h-8z' }));
}

// ----------------------------------------------------------------------- Abzeichen

function jsonListe(text) {
  try {
    const wert = JSON.parse(text || '[]');
    return Array.isArray(wert) ? wert.map(String) : [];
  } catch { return []; }
}

/** ISO-Datum `tage` Tage vor `iso` ("YYYY-MM-DD"), oder null bei ungültigem Datum. */
function vorTagen(iso, tage) {
  const [j, m, t] = String(iso || '').split('-').map(Number);
  if (!j || !m || !t) return null;
  const d = new Date(Date.UTC(j, m - 1, t - tage));
  return d.toISOString().slice(0, 10);
}

let naechsteEnthuellung = 0;   // Freischalt-Animationen nacheinander, nicht alle gleichzeitig

function bereichAbzeichen(e, kx) {
  const liste = (Array.isArray(e.abzeichen) ? e.abzeichen : []).filter((a) => a && a.id && a.titel);
  if (!liste.length) return null;
  const titelId = neueId('abzeichen');
  const schluessel = `fixpv.abzeichen.${kx.anlageId}`;
  const gespeichert = merkerLesen(schluessel);
  const gesehen = new Set(jsonListe(gespeichert));
  if (gespeichert === null) {
    // Erster Besuch: Nur kürzlich erreichte Abzeichen (letzte 14 Tage) als „Neu“ feiern.
    // Ältere bzw. ohne bekanntes Datum gelten als schon gesehen, sonst trägt jedes Abzeichen „Neu“.
    const grenze = vorTagen(e.datum, 14);
    for (const a of liste) {
      if (a.erreicht && (!a.erreicht_am || !grenze || String(a.erreicht_am) < grenze)) gesehen.add(String(a.id));
    }
    merkerSchreiben(schluessel, JSON.stringify([...gesehen]));
  }
  const anzahlErreicht = liste.filter((a) => a.erreicht).length;
  const blatt = abzeichenBlatt(kx);
  const neuAngesagt = [];
  let ansageTimer = null;

  const merke = (id) => {
    const aktuell = new Set(jsonListe(merkerLesen(schluessel)));
    aktuell.add(id);
    merkerSchreiben(schluessel, JSON.stringify([...aktuell]));
  };
  const sammleAnsage = (titel) => {
    neuAngesagt.push(titel);
    clearTimeout(ansageTimer);
    ansageTimer = setTimeout(() => {
      ansagen(neuAngesagt.length === 1
        ? `Neues Abzeichen erreicht: ${neuAngesagt[0]}`
        : `${neuAngesagt.length} neue Abzeichen erreicht: ${neuAngesagt.join(', ')}`);
      neuAngesagt.length = 0;
    }, 900);
  };
  kx.aufraeumen(() => clearTimeout(ansageTimer));

  const naechstes = liste.filter((a) => !a.erreicht && istZahl(a.fortschritt) && a.fortschritt > 0)
    .sort((x, y) => y.fortschritt - x.fortschritt)[0];

  // Erreichte zuerst (neueste vorne, damit Neues oben steht), dann offene nach Fortschritt.
  // sort() ist stabil: Gleichstand behält die Reihenfolge der Daten.
  const sortiert = [...liste].sort((x, y) => {
    if (!!x.erreicht !== !!y.erreicht) return x.erreicht ? -1 : 1;
    if (x.erreicht) return String(y.erreicht_am || '').localeCompare(String(x.erreicht_am || ''));
    return (Number(y.fortschritt) || 0) - (Number(x.fortschritt) || 0);
  });
  const raster = h('ul', { class: 'eb-abz-raster', role: 'list' });
  for (const a of sortiert) {
    const neu = !!a.erreicht && !gesehen.has(String(a.id));
    const knopf = abzeichenKnopf(a, neu, (ausloeser) => blatt.oeffne(a, ausloeser));
    raster.append(h('li', {}, knopf));
    if (!neu) continue;
    wennSichtbar(knopf, 0.7, () => {
      merke(String(a.id));
      sammleAnsage(a.titel);
      if (reduzierteBewegung()) { knopf.classList.add('eb-enthuellt'); return; }
      const jetzt = performance.now();
      const start = Math.max(jetzt, naechsteEnthuellung);
      naechsteEnthuellung = start + 260;
      const t = setTimeout(() => { knopf.classList.add('eb-enthuellt'); tippen(10); }, start - jetzt);
      kx.aufraeumen(() => clearTimeout(t));
    }, kx.aufraeumen);
  }

  return h('section', { class: 'eb-karte eb-abzeichen', 'aria-labelledby': titelId },
    h('div', { class: 'eb-abz-kopf' },
      h('h3', { id: titelId, class: 'eb-abz-titel-gross', text: 'Ihre Abzeichen' }),
      h('p', { class: 'eb-abz-stand' }, h('strong', { text: zahl(anzahlErreicht) }), ` von ${zahl(liste.length)}`)),
    naechstes ? h('p', { class: 'eb-abz-naechstes' },
      h('span', { class: 'eb-abz-naechstes-label', text: 'Als Nächstes:' }), ' ',
      h('strong', { text: naechstes.titel }), ` · ${prozentText(ganzProzent(naechstes.fortschritt))}`) : null,
    raster,
    blatt.element);
}

function abzeichenKnopf(a, neu, oeffne) {
  const erreicht = !!a.erreicht;
  const p = klemme(Number(a.fortschritt) || 0, 0, 1);
  const prozent = ganzProzent(p);
  const datum = istIsoDatum(a.erreicht_am) ? datumLang(a.erreicht_am) : '';
  const unter = erreicht ? (datum || 'erreicht') : prozentText(prozent);
  const vorlesen = erreicht
    ? (datum ? `, erreicht am ${datum}` : ', erreicht')
    : `, noch nicht erreicht, ${prozentText(prozent)} geschafft`;

  const knopf = h('button', {
    type: 'button', class: `eb-abz ${erreicht ? 'eb-erreicht' : 'eb-offen'}${neu ? ' eb-neu' : ''}`, 'aria-haspopup': 'dialog',
  },
  medaille(a.icon, { erreicht, fortschritt: p }),
  neu ? h('span', { class: 'eb-neu-chip', 'aria-hidden': 'true', text: 'Neu' }) : null,
  h('span', { class: 'eb-abz-titel', text: a.titel }),
  h('span', { class: 'eb-abz-unter', 'aria-hidden': 'true', text: unter }),
  h('span', { class: 'eb-sr', text: `${vorlesen}${neu ? ', neu' : ''}` }));
  knopf.addEventListener('click', () => { tippen(); oeffne(knopf); });
  return knopf;
}

/** Details zu einem Abzeichen als Blatt von unten (natives <dialog>: Esc schließt, Fokus zurück). */
function abzeichenBlatt(kx) {
  const titelId = neueId('blatt-titel');
  const textId = neueId('blatt-text');
  const zu = h('button', { type: 'button', class: 'eb-blatt-zu', 'aria-label': 'Schließen' }, ikon('schliessen'));
  const medPlatz = h('div', { class: 'eb-blatt-med' });
  const titel = h('h2', { id: titelId, class: 'eb-blatt-titel' });
  const status = h('p', { class: 'eb-blatt-status' });
  const text = h('p', { id: textId, class: 'eb-blatt-text' });
  const extra = h('div', { class: 'eb-blatt-extra' });
  const fertig = h('button', { type: 'button', class: 'eb-blatt-fertig', text: 'Schließen' });
  const griff = h('div', { class: 'eb-blatt-griff', 'aria-hidden': 'true' }, h('span'));
  const dlg = h('dialog', { class: 'eb-blatt', 'aria-labelledby': titelId, 'aria-describedby': textId },
    h('div', { class: 'eb-blatt-innen' }, griff, zu, medPlatz, titel, status, text, extra, fertig));

  let ausloeser = null;
  let schliessTimer = null;
  function schliessen() {
    if (!dlg.open || dlg.classList.contains('eb-schliesst')) return;
    if (reduzierteBewegung()) { dlg.close(); return; }
    dlg.classList.add('eb-schliesst');
    schliessTimer = setTimeout(() => dlg.close(), 190);
  }
  dlg.addEventListener('cancel', (ev) => { ev.preventDefault(); schliessen(); });
  dlg.addEventListener('close', () => {
    clearTimeout(schliessTimer);
    dlg.classList.remove('eb-schliesst', 'eb-zieht');
    dlg.style.removeProperty('transform');
    const ziel = ausloeser;
    ausloeser = null;
    if (ziel && ziel.isConnected) ziel.focus();
  });
  dlg.addEventListener('click', (ev) => { if (ev.target === dlg) schliessen(); });   // Klick auf den Hintergrund
  zu.addEventListener('click', schliessen);
  herunterziehen(griff, dlg, schliessen);
  fertig.addEventListener('click', schliessen);
  kx.aufraeumen(() => { clearTimeout(schliessTimer); if (dlg.open) dlg.close(); });

  function oeffne(a, knopf) {
    const erreicht = !!a.erreicht;
    const p = klemme(Number(a.fortschritt) || 0, 0, 1);
    const prozent = ganzProzent(p);
    medPlatz.replaceChildren(medaille(a.icon, { erreicht, fortschritt: p, klasse: 'eb-med-gross' }));
    titel.textContent = a.titel;
    text.textContent = a.text || '';
    status.className = `eb-blatt-status ${erreicht ? 'eb-status-erreicht' : 'eb-status-offen'}`;
    if (erreicht) {
      status.replaceChildren(ikon('haken'), istIsoDatum(a.erreicht_am) ? `Erreicht am ${datumLang(a.erreicht_am)}` : 'Erreicht');
      const teilen = teilenKnopf(teilenDaten(`Neues Abzeichen in meiner FIX PV Energie-App: „${a.titel}“. ${a.text || ''}`.trim(), kx.kontakt), 'eb-knopf-leise');
      extra.replaceChildren(...(teilen ? [teilen] : []));
    } else {
      status.replaceChildren('Noch nicht erreicht');
      const meter = h('span', { class: 'eb-meter', 'aria-hidden': 'true' }, h('span'));
      meter.firstChild.setAttribute('style', `--wert: ${prozent}`);
      extra.replaceChildren(h('div', { class: 'eb-blatt-fortschritt' },
        meter, h('p', { class: 'eb-blatt-prozent', text: `${prozentText(prozent)} geschafft` })));
    }
    ausloeser = knopf;
    if (!dlg.open) dlg.showModal();
    zu.focus();
  }

  return { element: dlg, oeffne };
}

/** Blatt am Griff nach unten ziehen: ab 80 px (oder schnellem Wisch) schließen, sonst zurückfedern.
    Nur die Griffzone fängt Berührungen ab (touch-action: none), der Inhalt bleibt scrollbar. */
function herunterziehen(griff, dlg, schliessen) {
  let start = null;
  griff.addEventListener('pointerdown', (ev) => {
    if (!ev.isPrimary || (ev.pointerType === 'mouse' && ev.button !== 0)) return;
    start = { y: ev.clientY, zeit: performance.now(), dy: 0 };
    griff.setPointerCapture(ev.pointerId);
    dlg.classList.add('eb-zieht');
  });
  griff.addEventListener('pointermove', (ev) => {
    if (!start) return;
    start.dy = Math.max(0, ev.clientY - start.y);
    dlg.style.transform = `translateY(${start.dy}px)`;
  });
  const loslassen = () => {
    if (!start) return;
    const { dy, zeit } = start;
    start = null;
    dlg.classList.remove('eb-zieht');
    const schnell = dy > 24 && dy / Math.max(performance.now() - zeit, 1) > 0.6;
    if (dy > 80 || schnell) { schliessen(); return; }
    dlg.style.removeProperty('transform');
  };
  griff.addEventListener('pointerup', loslassen);
  griff.addEventListener('pointercancel', loslassen);
}

// ======================================================================= Tipps

const TIPP_ARTEN = {
  jetzt_verbrauchen: 'stecker',
  speicher_voll: 'akkuVoll',
  speicher_abends: 'mond',
  speicher_nachruesten: 'akkuPlus',
  nachbarstrom: 'nachbarn',
  info: 'birne',
};

/**
 * Zeichnet Tipp-Karten in `container`. Ausgeblendete Tipps (heute) bleiben weg; ohne sichtbare
 * Tipps ist der Container leer und `hidden`.
 * @param {HTMLElement} container
 * @param {object[]} tipps  Tipp[] laut VERTRAG-WOW.md (wichtigster zuerst)
 * @param {{anlage?: object, kontakt?: object}} optionen
 */
export function zeichneTipps(container, tipps, { anlage = null, kontakt = null } = {}) {
  const aufraeumen = neuerZyklus(container);
  alteMerkerEntfernen();
  const heute = heuteWien();
  const sichtbar = (Array.isArray(tipps) ? tipps : [])
    .filter((t) => t && t.id && t.titel && merkerLesen(`fixpv.tipp.${t.id}.${heute}`) !== '1');
  if (!sichtbar.length) {
    container.replaceChildren();
    container.hidden = true;
    return;
  }
  const liste = h('ul', { class: 'eb-tipps', 'aria-label': 'Tipps' });
  for (const t of sichtbar) liste.append(tippElement(t, { heute, liste, container, aufraeumen, anlage, kontakt }));
  container.hidden = false;
  container.replaceChildren(liste);
}

/** Link eines Tipps: aus den Daten; sonst bei „Speicher nachrüsten“ die Beratung und bei
    „Nachbarstrom“ die Website aus dem Kontakt. */
function tippZiel(t, art, kx) {
  const link = sichererLink(t.link);
  if (link) return { ...link, text: t.link_text || 'Mehr erfahren' };
  if (art === 'speicher_nachruesten') {
    const ziel = beratungsZiel(kx.kontakt, kx.anlage, null);
    if (ziel) return { href: ziel.href, extern: ziel.art === 'web', text: 'Beratung anfragen' };
  }
  if (art === 'nachbarstrom') {
    const web = webAdresse(kx.kontakt?.web);
    if (web) return { href: web, extern: true, text: 'Mehr erfahren' };
  }
  return null;
}

function tippElement(t, kx) {
  const art = Object.hasOwn(TIPP_ARTEN, t.art) ? t.art : 'info';
  const titelId = neueId('tipp');
  const link = tippZiel(t, art, kx);
  const zu = h('button', { type: 'button', class: 'eb-tipp-zu', 'aria-label': `Tipp „${t.titel}“ für heute ausblenden` }, ikon('schliessen'));
  const jetzt = art === 'jetzt_verbrauchen';

  const li = h('li', { class: `eb-tipp eb-art-${art}`, 'aria-labelledby': titelId },
    h('span', { class: 'eb-tipp-symbol', 'aria-hidden': 'true' }, ikon(TIPP_ARTEN[art]), jetzt ? h('span', { class: 'eb-puls' }) : null),
    h('div', { class: 'eb-tipp-inhalt' },
      jetzt ? h('p', { class: 'eb-tipp-jetzt', text: 'Jetzt' }) : null,
      h('p', { id: titelId, class: 'eb-tipp-titel', text: t.titel }),
      t.text ? h('p', { class: 'eb-tipp-text', text: t.text }) : null,
      link ? h('a', {
        class: 'eb-tipp-link', href: link.href,
        target: link.extern ? '_blank' : null, rel: link.extern ? 'noopener' : null,
      }, link.text, ikon(link.symbol || 'pfeil'),
      link.extern ? h('span', { class: 'eb-sr', text: ' (öffnet eine neue Seite)' }) : null) : null),
    zu);

  if (jetzt) laeuftNurSichtbar(li, kx.aufraeumen);
  zu.addEventListener('click', () => tippAusblenden(li, t, kx));
  return li;
}

function tippAusblenden(li, t, kx) {
  merkerSchreiben(`fixpv.tipp.${t.id}.${kx.heute}`, '1');
  tippen();
  const nachbar = li.nextElementSibling || li.previousElementSibling;
  const hatteFokus = li.contains(document.activeElement);
  const entfernen = () => {
    li.remove();
    // nur, wenn die Liste noch angezeigt wird (nicht inzwischen neu gezeichnet)
    if (kx.liste.isConnected && !kx.liste.children.length) {
      kx.container.replaceChildren();
      kx.container.hidden = true;
    }
    if (hatteFokus) {
      const ziel = nachbar?.isConnected ? nachbar.querySelector('.eb-tipp-zu')
        : kx.container.closest('section')?.querySelector('[tabindex="-1"]');
      ziel?.focus();
    }
    ansagen(`Tipp „${t.titel}“ für heute ausgeblendet.`);
  };
  if (reduzierteBewegung() || typeof li.animate !== 'function') { entfernen(); return; }
  li.classList.add('eb-tipp-geht');
  const hoehe = li.offsetHeight;
  const ani = li.animate([
    { opacity: 1, transform: 'none', height: `${hoehe}px` },
    { opacity: 0, transform: 'translateX(24px)', height: `${hoehe}px`, offset: 0.45 },
    { opacity: 0, transform: 'translateX(24px)', height: '0px', marginTop: '-10px', paddingTop: '0px', paddingBottom: '0px' },
  ], { duration: 360, easing: 'cubic-bezier(.4,0,.2,1)' });
  ani.onfinish = entfernen;
  ani.oncancel = entfernen;
}
