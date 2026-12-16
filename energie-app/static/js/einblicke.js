/* FIX PV Energie-App – Einblicke (Modul „Einblicke-UI“)
   Vorteil im Jahr, CO₂, Rekordtag, Serie, Meilensteine, Speicher-Potenzial und Tipps.

   Schnittstelle (VERTRAG-WOW.md, VERTRAG-DESIGN.md):
     zeichneEinblicke(container, einblicke, { anlage, kontakt })   ohne Tipps
     zeichneTipps(container, tipps, { anlage, kontakt })           Tipps (z. B. einblicke.tipps)

   Gestaltung (VERTRAG-DESIGN.md, Abschnitt „Feinschliff“): ruhig, sachlich, präzise.
   - Eine Heldenzahl: der Vorteil im laufenden Jahr; Monat und heute stehen klein darunter.
   - „geschätzt“ einmal in der Augenbraue einer Karte statt „ca.“ vor jeder Zahl derselben Karte.
   - Kacheln ohne Symbolscheiben, Speicher-Potenzial mit schlankem zweifarbigem Pegel und kompaktem Knopf,
     Fußnoten kurz (Details im „i“), Tipps als Zeilen mit Haarlinien statt Akzentstreifen.
   - Meilensteine als Chronik: erreichte als Liste mit Datum, neueste zuerst, drei sichtbar und
     „Alle anzeigen“; der nächste offene als eine Textzeile. Kein Zähler, keine Ringe.
   - Kein Glühen, keine Dauerbewegung. Beim ersten Sichtbarwerden zählen Zahlen ruhig hoch, der Pegel
     füllt sich, „Neu“ blendet ein, ein Rekord bekommt einen einzigen Lichtschweif.
   Farben, Maße und Bewegung stehen in css/einblicke.css (Token aus app.css: --fs-*, --fw-*, --abstand*).

   „Abzeichen“ heißen in der Oberfläche „Meilensteine“. IDs, API-Felder (einblicke.abzeichen, icon …),
   Klassen (eb-abz …) und localStorage-Schlüssel (fixpv.abzeichen.*) bleiben.

   Beide Funktionen dürfen beliebig oft aufgerufen werden (z. B. nach jeder Aktualisierung):
   Beobachter des vorigen Aufrufs werden aufgeräumt, Beträge zählen nur bei geänderten Werten
   vom zuletzt gezeigten zum neuen Stand. Animationen starten erst, wenn die Karte sichtbar ist
   (IntersectionObserver, document.visibilityState); bei reduzierter Bewegung gibt es keine.

   Kein innerHTML: alle Texte als Textknoten (h()/s() aus format.js). Stil-Attribute nur für
   CSS-Variablen (--wert, --von), das erlaubt die CSP (style-src-attr).

   localStorage nur für harmlose Merker, nie für Kundendaten:
     fixpv.feier.<anlage>.<datum>   Rekordfeier an diesem Tag schon gezeigt
     fixpv.abzeichen.<anlage>       JSON-Liste der IDs erreichter Meilensteine, die schon gezeigt wurden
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
/** Texte aus den Daten: kein Umbruch vor Einheiten und nach „ca.“. */
const satz = (text) => fest(text).replace(/\bca\. (?=\d)/g, `ca.${NBSP}`);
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

/** CO₂ als [Zahl, Einheit]: unter 1 t in kg, darüber in t. */
function co2Teile(kg) {
  if (!istZahl(kg)) return ['–', ''];
  if (Math.abs(kg) < 0.05) return ['0', 'kg'];
  if (Math.abs(kg) >= 1000) {
    const t = kg / 1000;
    return [zahl(t, Math.abs(t) >= 100 ? 0 : 1), 't'];
  }
  return [zahl(kg, Math.abs(kg) < 10 ? 1 : 0), 'kg'];
}
/** Energie als [Zahl, Einheit] wie kwh() aus format.js. */
const kwhTeile = (w) => (istZahl(w) ? [zahl(w, Math.abs(w) < 100 ? 1 : 0), 'kWh'] : ['–', '']);

/** Heutiges Datum in Wiener Zeit als "YYYY-MM-DD". */
const fIso = new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' });
function heuteWien() {
  const t = {};
  for (const teil of fIso.formatToParts(new Date())) t[teil.type] = teil.value;
  return `${t.year}-${t.month}-${t.day}`;
}
const istIsoDatum = (w) => typeof w === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(w);
/** "2026-04-23" → "23.04.2026": gleich breit für die Datumsspalte der Chronik (vorgelesen wird das lange Datum). */
function datumKurz(iso) {
  if (!istIsoDatum(iso)) return '';
  const [j, m, t] = iso.split('-');
  return `${t}.${m}.${j}`;
}

/** Messwert: Zahl mit kleiner Einheit in --text-2 (Gestaltung: .eb-messwert, .eb-zahl, .eb-einheit). */
function messwert(zahlText, einheit, { zahlEl = null, klasse = '' } = {}) {
  const zahlTeil = zahlEl || h('span', { text: zahlText });
  zahlTeil.classList.add('eb-zahl');
  return h('span', { class: `eb-messwert ${klasse}`.trim() },
    zahlTeil,
    einheit ? h('span', { class: 'eb-einheit', text: `${NBSP}${einheit}` }) : null);
}

/** Augenbraue einer Karte (h3, Großbuchstaben per CSS). Mit `geschaetzt` steht dahinter „· geschätzt“:
    einmal je Karte statt „ca.“ vor jeder Zahl (VERTRAG-DESIGN.md, Feinschliff 5). Vorgelesen wird statt
    des Punkts ein Komma; in schmalen Kacheln rückt „geschätzt“ in eine eigene Zeile (CSS). */
function augenbraue(id, text, { geschaetzt = false } = {}) {
  return h('h3', { id, class: 'eb-augenbraue' }, text,
    geschaetzt ? h('span', { class: 'eb-zusatz' },
      h('span', { class: 'eb-zusatz-punkt', 'aria-hidden': 'true', text: `${NBSP}· ` }),
      h('span', { class: 'eb-sr', text: ', ' }),
      'geschätzt') : null);
}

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

/** Zuletzt gezeigte Zahlen je Anlage und Wert: beim Neuzeichnen nur von alt nach neu zählen. */
const gezeigt = new Map();

function zaehle(el, ziel, { schluessel, formatieren, anker, aufraeumen, dauer = 1200, anteil = 0.4 }) {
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
    hochzaehlen(el, ziel, { von, dauer, formatieren });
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

// ======================================================================= Symbole (eigene Zeichnungen)
// 24er Raster, Strich 1,5 px (vector-effect: non-scaling-stroke in CSS, damit der Strich bei jeder
// Größe 1,5 px bleibt), runde Enden, einfarbig über currentColor. Nutzfläche etwa 3 … 21.

const AKKU_STEHEND = [['rect', { x: 7, y: 4.75, width: 10, height: 16.5, rx: 2.25 }], ['path', { d: 'M10 2.75h4' }]];

const IKONEN = {
  // Meilensteine (Zuordnung der API-Namen siehe MEILENSTEIN_SYMBOLE)
  blitz: [['path', { d: 'M13.25 2.75 4.75 13.25h6.75l-.75 8 8.5-10.5H12.5z' }]],
  stern: [['path', { d: 'M12 3.25Q13.4 10.6 20.75 12 13.4 13.4 12 20.75 10.6 13.4 3.25 12 10.6 10.6 12 3.25z' }]],
  spitze: [['path', { d: 'M3.75 19.75h16.5' }], ['path', { d: 'M4.75 16.25 8.5 12l3 2.5 2.93-4.95M16.72 9.46 19.25 13' }],
    ['circle', { cx: 15.5, cy: 7.75, r: 2.1 }]],
  kristall: [0, 60, 120].map((w) => ['g', { transform: `rotate(${w} 12 12)` }, [
    ['path', { d: 'M12 3v18' }], ['path', { d: 'M9.75 4.75 12 7l2.25-2.25M9.75 19.25 12 17l2.25 2.25' }]]]),
  haus: [['path', { d: 'M4.25 10.6 19.75 6.4' }], ['path', { d: 'M6 10.13v10.12M18 6.87v13.38' }],
    ['path', { d: 'M3.75 20.25h16.5' }], ['path', { d: 'M8.75 20.25v-4.5h2.75v4.5' }], ['path', { d: 'M13.75 12.5h2.5V15h-2.5z' }]],
  serie: [['rect', { x: 3.75, y: 5.25, width: 16.5, height: 15, rx: 2.25 }], ['path', { d: 'M3.75 9.75h16.5M8.25 3.25v3.5M15.75 3.25v3.5' }],
    ['path', { d: 'm8.75 14.75 2.25 2.25 4.5-4.5' }]],
  blatt: [['path', { d: 'M19.25 4.75c-8.4 0-13.75 4.7-13.75 10.9 0 2.15 1.6 3.6 3.75 3.6 6.4 0 10-6 10-14.5z' }],
    ['path', { d: 'M4.75 20.25c2.9-4.6 6.3-7.9 10.25-10' }]],
  umlauf: [['path', { d: 'M19.35 8.25A8.25 8.25 0 1 1 15.75 4.65' }], ['circle', { cx: 12, cy: 12, r: 2.75 }],
    ['circle', { cx: 17.83, cy: 6.17, r: 1.5, class: 'eb-ikon-fuellung' }]],
  batterie: [...AKKU_STEHEND, ['path', { d: 'M9.75 17.75h4.5M9.75 14.75h4.5' }]],
  auto: [['path', { d: 'M5.25 16.5H3.75v-3.25l2.5-1.25 2.5-3.75h7.25l3 3.75 1.25.5v4h-1.5' }], ['path', { d: 'M9.25 16.5h5.5M6.5 12h12' }],
    ['circle', { cx: 7.25, cy: 16.5, r: 2 }], ['circle', { cx: 16.75, cy: 16.5, r: 2 }]],
  // Tipps
  stecker: [['path', { d: 'M9 3v4.25M15 3v4.25' }], ['path', { d: 'M6.5 7.25h11v3.25a5.5 5.5 0 0 1-11 0z' }], ['path', { d: 'M12 16v5' }]],
  akkuVoll: [...AKKU_STEHEND, ['path', { d: 'M9.75 17.75h4.5M9.75 14.75h4.5M9.75 11.75h4.5M9.75 8.75h4.5' }]],
  mond: [['path', { d: 'M19.75 14.25A8.25 8.25 0 1 1 9.75 4.25a6.5 6.5 0 0 0 10 10z' }]],
  akkuPlus: [...AKKU_STEHEND, ['path', { d: 'M12 10.25v5.5M9.25 13h5.5' }]],
  nachbarn: [['path', { d: 'M3.75 20.25V14l5.5-1.75v8M14.75 20.25v-8l5.5 1.75v6.25' }], ['path', { d: 'M2.75 20.25h18.5' }],
    ['path', { d: 'M7.25 9c2.6-3.4 6.9-3.4 9.5 0' }], ['path', { d: 'm16.95 6.3-.2 2.7-2.65-.45' }]],
  birne: [['path', { d: 'M9.5 17.75h5M10.25 20.75h3.5' }],
    ['path', { d: 'M12 3.25a5.75 5.75 0 0 0-3.4 10.4c.6.45.9 1.1.9 1.85v.25h5v-.25c0-.75.3-1.4.9-1.85A5.75 5.75 0 0 0 12 3.25z' }]],
  // Bedienung
  info: [['circle', { cx: 12, cy: 12, r: 8.75 }], ['path', { d: 'M12 11v5.25' }], ['path', { d: 'M12 7.75h.01' }]],
  schliessen: [['path', { d: 'm6.75 6.75 10.5 10.5M17.25 6.75l-10.5 10.5' }]],
  pfeil: [['path', { d: 'M4.75 12h14.5M13.75 6.5 19.25 12l-5.5 5.5' }]],
  runter: [['path', { d: 'm6.75 9.5 5.25 5.25 5.25-5.25' }]],
  haken: [['path', { d: 'm5.25 12.5 4.25 4.25 9.25-9.5' }]],
  mail: [['rect', { x: 3.25, y: 5.75, width: 17.5, height: 12.5, rx: 2 }], ['path', { d: 'm3.75 7.25 8.25 6.25 8.25-6.25' }]],
  telefon: [['path', { d: 'M8.6 3.75H5.9a2 2 0 0 0-2 2.2c.9 7.75 6.45 13.3 14.2 14.2a2 2 0 0 0 2.15-2v-2.7l-4.2-1.75-2.05 2.05a12.2 12.2 0 0 1-6.1-6.1l2.05-2.05z' }]],
  web: [['circle', { cx: 12, cy: 12, r: 8.75 }], ['path', { d: 'M3.25 12h17.5M12 3.25c2.35 2.55 3.5 5.45 3.5 8.75s-1.15 6.2-3.5 8.75c-2.35-2.55-3.5-5.45-3.5-8.75S9.65 5.8 12 3.25z' }]],
  teilen: [['path', { d: 'M12 14.5V3.75M7.9 7.6 12 3.5l4.1 4.1' }], ['path', { d: 'M8.25 10.5H6.75a1.75 1.75 0 0 0-1.75 1.75v6.5c0 .97.78 1.75 1.75 1.75h10.5c.97 0 1.75-.78 1.75-1.75v-6.5c0-.97-.78-1.75-1.75-1.75h-1.5' }]],
};

/** API-Symbolnamen (Abzeichen.icon, fest im Vertrag) → Zeichnung. Sachlich statt verspielt:
    Krone → Spitze im Verlauf, Flamme → Kalender mit Haken, Sonne → Jahresumlauf, Schneeflocke → Kristall. */
const MEILENSTEIN_SYMBOLE = {
  sonne: 'umlauf', blitz: 'blitz', haus: 'haus', batterie: 'batterie', auto: 'auto',
  krone: 'spitze', flamme: 'serie', blatt: 'blatt', stern: 'stern', schneeflocke: 'kristall',
};
const meilensteinSymbol = (icon) => (Object.hasOwn(MEILENSTEIN_SYMBOLE, icon) ? MEILENSTEIN_SYMBOLE[icon] : 'stern');

function baueTeil([tag, eig, kinder = []]) {
  return s(tag, eig, kinder.map(baueTeil));
}
function ikon(name, klasse = '') {
  const teile = IKONEN[name] || IKONEN.stern;
  return s('svg', {
    viewBox: '0 0 24 24', class: klasse ? `eb-ikon ${klasse}` : 'eb-ikon', 'aria-hidden': 'true', focusable: 'false',
  }, teile.map(baueTeil));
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

/** Teilen (nur wo das System es anbietet): leiser Knopf mit Haarlinie, Symbol in Grün. */
function teilenKnopf(daten, klasse) {
  if (typeof navigator.share !== 'function') return null;
  const knopf = h('button', { type: 'button', class: klasse }, ikon('teilen'), 'Teilen');
  knopf.addEventListener('click', async () => {
    tippen();
    try { await navigator.share(daten); } catch { /* abgebrochen */ }
  });
  return knopf;
}

/** Ziel des Knopfs „Beratung anfragen“: E-Mail, sonst Telefon, sonst Website. */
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

// ======================================================================= „So rechnen wir“ (i)

/** Knopf „i“ und aufklappbare Erklärung; `name` ergänzt den vorgelesenen Namen („So rechnen wir: …“). */
function erklaerung(name, { text = '', zeilen = [], fuss = '' }) {
  const id = neueId('annahmen');
  const panel = h('div', { id, class: 'eb-annahmen', hidden: true },
    h('p', { class: 'eb-annahmen-titel', text: 'So rechnen wir' }),
    text ? h('p', { class: 'eb-annahmen-text', text }) : null,
    zeilen.length ? h('dl', { class: 'eb-annahmen-liste' },
      zeilen.map(([n, w]) => h('div', {}, h('dt', { text: n }), h('dd', { text: w })))) : null,
    fuss ? h('p', { class: 'eb-annahmen-fuss', text: fuss }) : null);
  const knopf = h('button', {
    type: 'button', class: 'eb-i', 'aria-expanded': 'false', 'aria-controls': id,
  }, ikon('info'), h('span', { class: 'eb-sr', text: `So rechnen wir: ${name}` }));
  knopf.addEventListener('click', () => {
    const offen = knopf.getAttribute('aria-expanded') !== 'true';
    knopf.setAttribute('aria-expanded', String(offen));
    panel.hidden = !offen;
    tippen();
  });
  return { knopf, panel };
}

// ======================================================================= Einblicke

/** Anlagen, für die zuletzt die Karte „Speicher-Potenzial“ gezeichnet wurde: zeichneTipps() lässt dort
    den Tipp „speicher_nachruesten“ weg (das Angebot erscheint einmal, VERTRAG-DESIGN.md Feinschliff 7). */
const speicherKarte = new Map();

/**
 * Zeichnet die Einblicke-Karten in `container` (ersetzt dessen Inhalt). Tipps zeichnet zeichneTipps().
 * @param {HTMLElement} container
 * @param {object} einblicke  Einblicke laut VERTRAG-WOW.md
 * @param {{anlage?: object, kontakt?: object}} optionen
 */
export function zeichneEinblicke(container, einblicke, { anlage = null, kontakt = null } = {}) {
  const aufraeumen = neuerZyklus(container);
  alteMerkerEntfernen();
  const anlageId = String(anlage?.id ?? 'anlage');
  const e = einblicke;
  if (!e || typeof e !== 'object') {
    speicherKarte.delete(anlageId);
    container.replaceChildren();
    return;
  }

  const kx = { anlage, kontakt, aufraeumen, anlageId };
  const wurzel = h('div', { class: 'eb' });
  const feier = e.heute_ist_rekord && e.rekord_tag ? karteFeier(e, kx) : null;

  const kacheln = [];
  if (istZahl(e.co2_heute_kg) || istZahl(e.co2_jahr_kg)) kacheln.push((breit) => kachelCo2(e, breit));
  if (istZahl(e.serie_tage) && e.serie_tage >= 1) kacheln.push((breit) => kachelSerie(e, breit));
  if (e.rekord_tag && !feier) kacheln.push((breit) => kachelRekord(e, breit));

  wurzel.append(karteVorteil(e, kx));
  if (feier) wurzel.append(feier);
  if (kacheln.length) {
    // ungerade Anzahl: die erste Kachel (CO₂ mit zwei Werten) geht über die ganze Breite
    const ungerade = kacheln.length % 2 === 1;
    wurzel.append(h('div', { class: 'eb-kacheln' }, kacheln.map((baue, i) => baue(ungerade && i === 0))));
  }
  const sp = e.speicher_potenzial && typeof e.speicher_potenzial === 'object' ? e.speicher_potenzial : null;
  if (sp) wurzel.append(karteSpeicher(sp, e, kx));
  speicherKarte.set(anlageId, !!sp);
  const meilensteine = bereichMeilensteine(e, kx);
  if (meilensteine) wurzel.append(meilensteine);

  container.replaceChildren(wurzel);
}

// ----------------------------------------------------------------------- Vorteil (Jahr als Heldenzahl)

function karteVorteil(e, kx) {
  const titelId = neueId('vorteil');
  const [jahr, monat] = String(e.datum || '').split('-').map(Number);

  const jahrZahl = h('span');
  const monatZahl = h('span');
  const heuteZahl = h('span');
  const { knopf: iKnopf, panel } = erklaerung('Vorteil', annahmenVorteil(e));

  const zeitraum = (label, zahlEl, wert) => h('div', { class: 'eb-zeitraum' },
    h('dt', { text: label }),
    h('dd', {},
      h('span', { 'aria-hidden': 'true' }, messwert('', '€', { zahlEl })),
      h('span', { class: 'eb-sr', text: betrag(wert) })));

  const karte = h('section', { class: 'eb-karte eb-vorteil', 'aria-labelledby': titelId },
    h('div', { class: 'eb-kopfzeile' },
      augenbraue(titelId, jahr ? `Vorteil ${jahr}` : 'Vorteil im Jahr', { geschaetzt: true }),
      iKnopf),
    h('p', { class: 'eb-held' },
      h('span', { class: 'eb-held-sicht', 'aria-hidden': 'true' }, messwert('', '€', { zahlEl: jahrZahl })),
      h('span', { class: 'eb-sr', text: betrag(e.vorteil_jahr_eur) })),
    h('p', { class: 'eb-held-unter', text: 'Ersparnis und Einspeisevergütung' }),
    h('dl', { class: 'eb-zeitraeume' },
      zeitraum(monat ? monatName(monat) : 'Dieser Monat', monatZahl, e.vorteil_monat_eur),
      zeitraum('Heute', heuteZahl, e.vorteil_heute_eur)),
    panel);

  const geld = (ziel) => (x) => zahl(x, centStellen(ziel));
  const gemeinsam = { anker: karte, aufraeumen: kx.aufraeumen, anteil: 0.45, dauer: 1400 };
  zaehle(jahrZahl, e.vorteil_jahr_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|jahr`, formatieren: geld(e.vorteil_jahr_eur) });
  zaehle(monatZahl, e.vorteil_monat_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|monat`, formatieren: geld(e.vorteil_monat_eur) });
  zaehle(heuteZahl, e.vorteil_heute_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|heute`, formatieren: geld(e.vorteil_heute_eur) });
  return karte;
}

function annahmenVorteil(e) {
  const a = e.annahmen || {};
  const zeilen = [];
  if (istZahl(a.bezugspreis_eur_kwh)) zeilen.push(['Strompreis', `${cent(a.bezugspreis_eur_kwh)} je kWh`]);
  if (istZahl(a.einspeiseverguetung_eur_kwh)) zeilen.push(['Einspeisevergütung', `${cent(a.einspeiseverguetung_eur_kwh)} je kWh`]);
  const co2Gezeigt = istZahl(e.co2_heute_kg) || istZahl(e.co2_jahr_kg);
  if (co2Gezeigt && istZahl(a.co2_kg_kwh)) {
    zeilen.push(['CO₂-Faktor', `${zahl(a.co2_kg_kwh, stellen(a.co2_kg_kwh))}${NBSP}kg je kWh`]);
  }
  if (co2Gezeigt && a.co2_quelle) zeilen.push(['CO₂-Quelle', String(a.co2_quelle)]);
  return {
    text: a.hinweis ? satz(a.hinweis) : '',
    zeilen,
    fuss: 'Alle Beträge sind Schätzungen, keine Abrechnung.',
  };
}

// ----------------------------------------------------------------------- Kacheln

/** Kachel: Augenbraue, darunter Wert und Beschriftung. Kacheln einer Reihe teilen sich die Zeilen
    (CSS subgrid), damit die Werte auf einer Höhe stehen, auch wenn eine Augenbraue zweizeilig ist. */
function kachel({ art, label, geschaetzt = false, breit = false, kinder }) {
  const id = neueId(art);
  return h('section', { class: `eb-kachel eb-kachel-${art}${breit ? ' eb-breit' : ''}`, 'aria-labelledby': id },
    augenbraue(id, label, { geschaetzt }),
    h('div', { class: 'eb-kachel-inhalt' }, kinder));
}

/** CO₂: das Jahr zuerst (groß), heute als leise Zeile darunter. */
function kachelCo2(e, breit) {
  const [jahr] = String(e.datum || '').split('-').map(Number);
  const jahrText = jahr ? `im Jahr ${jahr}` : 'in diesem Jahr';
  const kinder = [];
  if (istZahl(e.co2_jahr_kg)) {
    kinder.push(h('p', { class: 'eb-kachel-wert' }, messwert(...co2Teile(e.co2_jahr_kg))),
      h('p', { class: 'eb-kachel-unter', text: jahrText }));
    if (istZahl(e.co2_heute_kg)) {
      kinder.push(h('p', { class: 'eb-kachel-neben' },
        h('span', { text: 'Heute' }), ' ', messwert(...co2Teile(e.co2_heute_kg))));
    }
  } else {
    kinder.push(h('p', { class: 'eb-kachel-wert' }, messwert(...co2Teile(e.co2_heute_kg))),
      h('p', { class: 'eb-kachel-unter', text: 'heute' }));
  }
  return kachel({ art: 'co2', label: 'CO₂ vermieden', geschaetzt: true, breit, kinder });
}

/** Serie: Tage in Folge mit mindestens 50 % Autarkie – als sachliche Kennzahl, ohne Kette. */
function kachelSerie(e, breit) {
  const n = Math.floor(e.serie_tage);
  return kachel({
    art: 'serie', label: 'Selbst versorgt', breit,
    kinder: [
      h('p', { class: 'eb-kachel-wert' }, messwert(zahl(n), n === 1 ? 'Tag' : 'Tage')),
      h('p', { class: 'eb-kachel-unter', text: fest(n === 1 ? 'gestern mindestens 50 %' : 'in Folge mindestens 50 %') }),
    ],
  });
}

function kachelRekord(e, breit) {
  const r = e.rekord_tag;
  return kachel({
    art: 'rekord', label: 'Rekordtag', breit,
    kinder: [
      h('p', { class: 'eb-kachel-wert' }, messwert(...kwhTeile(r.pv_kwh))),
      istIsoDatum(r.datum) ? h('p', { class: 'eb-kachel-unter', text: `am ${datumLang(r.datum)}` }) : null,
    ],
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

/** Rekord heute: ruhige Karte mit großer leichter Zahl und einem einzigen Lichtschweif beim ersten
    Sichtbarwerden (kein Glühen, kein Konfetti, kein Hüpfen). */
function karteFeier(e, kx) {
  const r = e.rekord_tag;
  const titelId = neueId('feier');
  const schluessel = `fixpv.feier.${kx.anlageId}.${istIsoDatum(e.datum) ? e.datum : heuteWien()}`;
  const wertEl = h('span');
  const teilen = teilenKnopf(teilenDaten(
    `Neuer Rekord: Meine PV-Anlage hat heute ${energie(r.pv_kwh)} Sonnenstrom erzeugt – so viel wie noch an keinem Tag ${rekordZeitraum(e.datum, kx.anlage)}.`,
    kx.kontakt), 'eb-knopf-leise');

  const karte = h('section', { class: 'eb-karte eb-feier', 'aria-labelledby': titelId },
    h('span', { class: 'eb-feier-glanz', 'aria-hidden': 'true' }),
    h('p', { class: 'eb-augenbraue eb-marke', text: 'Neuer Rekord' }),
    h('h3', { id: titelId, class: 'eb-feier-titel', text: 'Ihr bester Sonnentag' }),
    h('p', { class: 'eb-feier-wert' },
      h('span', { 'aria-hidden': 'true' }, messwert('', 'kWh', { zahlEl: wertEl })),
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
  const tage = Math.round(Number(sp.zeitraum_tage) || 0);
  const groesse = `${kurz(sp.groesse_kwh)}-kWh-Speicher`;
  const { knopf: iKnopf, panel } = erklaerung('Stromspeicher', annahmenSpeicher(e.annahmen || {}, tage, groesse));

  // Pegel „selbst versorgt“: bisher (--text-3) und was der Speicher dazubringt (Markengrün), ohne Glühen
  const fuellung = (klasse, von, breite) => {
    const el = h('span', { class: klasse });
    el.setAttribute('style', `--von: ${von.toFixed(1)}; --wert: ${breite.toFixed(1)}`);
    return el;
  };
  const legende = (klasse, name, wert) => h('div', { class: klasse },
    h('dt', {}, h('span', { class: 'eb-legende-farbe', 'aria-hidden': 'true' }), name),
    h('dd', { text: wert }));
  const vergleich = h('div', { class: 'eb-vergleich' },
    h('p', { class: 'eb-vergleich-titel', text: 'Selbst versorgt' }),
    h('span', { class: 'eb-pegel', 'aria-hidden': 'true' },
      fuellung('eb-pegel-basis', 0, vorher), fuellung('eb-pegel-plus', vorher, nachher - vorher)),
    h('dl', { class: 'eb-legende' },
      legende('eb-legende-vorher', 'Bisher', prozentText(vorher)),
      legende('eb-legende-mit', 'Mit Speicher', prozentText(nachher))));

  // Ein kompakter gefüllter Knopf (Grün-Budget: der eine grüne Knopf auf Live), Ziel E-Mail, Telefon oder Website
  const ziel = beratungsZiel(kx.kontakt, kx.anlage, sp);
  let knoepfe = null;
  if (ziel) {
    const web = ziel.art === 'web';
    // Name als aria-label: ein versteckter Zusatz-Span bekäme im Flex-Knopf ein Leerzeichen vor das Komma
    const zusatz = { mail: ', per E-Mail', tel: `, Anruf: ${ziel.nummer}` }[ziel.art] || ' (öffnet eine neue Seite)';
    const cta = h('a', {
      class: 'eb-cta', href: ziel.href, target: web ? '_blank' : null, rel: web ? 'noopener' : null,
      'aria-label': `Beratung anfragen${zusatz}`,
    },
    ikon({ mail: 'mail', tel: 'telefon' }[ziel.art] || 'web'),
    'Beratung anfragen');
    cta.addEventListener('click', () => tippen());
    knoepfe = h('div', { class: 'eb-cta-zeile' }, cta,
      ziel.telefon ? h('a', { class: 'eb-cta-alt', href: ziel.telefon.href },
        ikon('telefon'), h('span', { class: 'eb-sr', text: 'Anrufen: ' }), ziel.telefon.text) : null);
  }

  const fussnote = `${tage >= 360 ? 'Aus 365 Tagen Ihrer Messwerte.'
    : tage > 0 ? `Aus ${zahl(tage)}${NBSP}Tagen hochgerechnet.` : 'Aus Ihren Messwerten.'} Hängt von Verbrauch und Wetter ab.`;

  const ersparnisZahl = h('span');
  const karte = h('section', { class: 'eb-karte eb-speicher', 'aria-labelledby': titelId },
    h('div', { class: 'eb-kopfzeile' }, augenbraue(titelId, 'Stromspeicher', { geschaetzt: true }), iKnopf),
    h('p', { class: 'eb-speicher-titel' }, 'Mit einem ',
      h('span', { class: 'eb-ganz', text: groesse }),
      ` hätten Sie ${energie(sp.mehr_eigenverbrauch_kwh_jahr)} im Jahr mehr selbst genutzt.`),
    h('p', { class: 'eb-speicher-betrag' },
      h('span', { class: 'eb-speicher-sicht', 'aria-hidden': 'true' }, messwert('', '€', { zahlEl: ersparnisZahl })),
      h('span', { class: 'eb-sr', text: betrag(sp.ersparnis_eur_jahr) }),
      h('span', { class: 'eb-speicher-pro', text: 'Ersparnis im Jahr' })),
    vergleich,
    knoepfe,
    h('p', { class: 'eb-fussnote', text: fussnote }),
    panel);

  zaehle(ersparnisZahl, sp.ersparnis_eur_jahr, {
    schluessel: `${kx.anlageId}|speicher`, formatieren: (x) => zahl(x, centStellen(sp.ersparnis_eur_jahr)),
    anker: karte, aufraeumen: kx.aufraeumen, anteil: 0.45, dauer: 1400,
  });
  einstieg(karte, `${kx.anlageId}|speicher`, vergleich, 0.6, kx.aufraeumen);
  return karte;
}

function annahmenSpeicher(a, tage, groesse) {
  const zeilen = [[
    'Zeitraum',
    tage >= 360 ? 'die letzten 365 Tage' : tage > 0 ? `${zahl(tage)}${NBSP}Tage, auf ein Jahr hochgerechnet` : 'Ihre Messwerte',
  ]];
  if (istZahl(a.bezugspreis_eur_kwh)) zeilen.push(['Strompreis', `${cent(a.bezugspreis_eur_kwh)} je kWh`]);
  if (istZahl(a.einspeiseverguetung_eur_kwh)) zeilen.push(['Einspeisevergütung', `${cent(a.einspeiseverguetung_eur_kwh)} je kWh`]);
  if (istZahl(a.bezugspreis_eur_kwh) && istZahl(a.einspeiseverguetung_eur_kwh)) {
    zeilen.push(['Ersparnis je kWh', cent(Math.max(a.bezugspreis_eur_kwh - a.einspeiseverguetung_eur_kwh, 0))]);
  }
  return {
    text: `Für jeden Tag Ihrer Messwerte: wie viel Überschuss ein ${groesse} aufgenommen und später statt Netzstrom geliefert hätte, abzüglich Verlusten.`,
    zeilen,
    fuss: 'Unverbindliche Schätzung, kein Angebot.',
  };
}

// ----------------------------------------------------------------------- Meilensteine (API: abzeichen)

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

const MEILENSTEINE_SICHTBAR = 3;
const meilensteineOffen = new Set();   // Anlagen, deren Chronik aufgeklappt ist (bleibt beim Neuzeichnen)
let naechsteEnthuellung = 0;           // „Neu“ blendet nacheinander ein, nicht alles gleichzeitig

/** Meilensteine als ruhige Chronik: erreichte als Liste (neue zuerst, dann neueste nach Datum, ohne
    bekanntes Datum zuletzt), drei sichtbar und „Alle anzeigen“; der offene mit dem größten Fortschritt
    als eine Textzeile. Jede Zeile öffnet ein Blatt mit dem Kriterium (und Teilen, wo möglich). */
function bereichMeilensteine(e, kx) {
  const liste = (Array.isArray(e.abzeichen) ? e.abzeichen : []).filter((a) => a && a.id && a.titel);
  if (!liste.length) return null;
  const schluessel = `fixpv.abzeichen.${kx.anlageId}`;
  const gespeichert = merkerLesen(schluessel);
  const gesehen = new Set(jsonListe(gespeichert));
  if (gespeichert === null) {
    // Erster Besuch: Nur kürzlich erreichte Meilensteine (letzte 14 Tage) als „Neu“ zeigen.
    // Ältere bzw. ohne bekanntes Datum gelten als schon gesehen, sonst trägt jeder Meilenstein „Neu“.
    const grenze = vorTagen(e.datum, 14);
    for (const a of liste) {
      if (a.erreicht && (!a.erreicht_am || !grenze || String(a.erreicht_am) < grenze)) gesehen.add(String(a.id));
    }
    merkerSchreiben(schluessel, JSON.stringify([...gesehen]));
  }

  const naechstes = liste.filter((a) => !a.erreicht && istZahl(a.fortschritt) && a.fortschritt > 0)
    .sort((x, y) => y.fortschritt - x.fortschritt)[0];
  // sort() ist stabil; der Index sichert die Reihenfolge der Daten bei gleichem Rang
  const chronik = liste.filter((a) => a.erreicht)
    .map((a, i) => ({ a, i, neu: !gesehen.has(String(a.id)), am: istIsoDatum(a.erreicht_am) ? a.erreicht_am : '' }))
    .sort((x, y) => (Number(y.neu) - Number(x.neu)) || y.am.localeCompare(x.am) || (x.i - y.i));
  if (!chronik.length && !naechstes) return null;

  const titelId = neueId('meilensteine');
  const listeId = neueId('chronik');
  const blatt = meilensteinBlatt(kx);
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
        ? `Neuer Meilenstein erreicht: ${neuAngesagt[0]}`
        : `${neuAngesagt.length} neue Meilensteine erreicht: ${neuAngesagt.join(', ')}`);
      neuAngesagt.length = 0;
    }, 900);
  };
  kx.aufraeumen(() => clearTimeout(ansageTimer));

  const offen = meilensteineOffen.has(kx.anlageId);
  const ul = h('ul', { id: listeId, class: 'eb-abz-liste', role: 'list' });
  chronik.forEach(({ a, neu }, i) => {
    const knopf = meilensteinZeile(a, neu, (ausloeser) => blatt.oeffne(a, ausloeser));
    ul.append(h('li', { class: 'eb-abz-eintrag', hidden: i >= MEILENSTEINE_SICHTBAR && !offen }, knopf));
    if (!neu) return;
    wennSichtbar(knopf, 0.7, () => {
      merke(String(a.id));
      sammleAnsage(a.titel);
      if (reduzierteBewegung()) { knopf.classList.add('eb-enthuellt'); return; }
      const jetzt = performance.now();
      const start = Math.max(jetzt, naechsteEnthuellung);
      naechsteEnthuellung = start + 320;
      const t = setTimeout(() => knopf.classList.add('eb-enthuellt'), start - jetzt);
      kx.aufraeumen(() => clearTimeout(t));
    }, kx.aufraeumen);
  });

  let alle = null;
  if (chronik.length > MEILENSTEINE_SICHTBAR) {
    const beschriftung = (auf) => (auf ? 'Weniger anzeigen' : 'Alle anzeigen');
    const text = h('span', { text: beschriftung(offen) });
    alle = h('button', {
      type: 'button', class: 'eb-abz-alle', 'aria-expanded': String(offen), 'aria-controls': listeId,
    }, text, ikon('runter'));
    alle.addEventListener('click', () => {
      const auf = alle.getAttribute('aria-expanded') !== 'true';
      alle.setAttribute('aria-expanded', String(auf));
      text.textContent = beschriftung(auf);
      [...ul.children].forEach((li, i) => { if (i >= MEILENSTEINE_SICHTBAR) li.hidden = !auf; });
      if (auf) meilensteineOffen.add(kx.anlageId); else meilensteineOffen.delete(kx.anlageId);
      tippen();
    });
  }

  return h('section', { class: 'eb-karte eb-abzeichen', 'aria-labelledby': titelId },
    h('h3', { id: titelId, class: 'eb-augenbraue', text: 'Meilensteine' }),
    chronik.length ? ul : h('p', { class: 'eb-abz-leer', text: 'Noch kein Meilenstein erreicht.' }),
    alle,
    naechstes ? naechsterMeilenstein(naechstes) : null,
    blatt.element);
}

/** „Als Nächstes: Autarker Tag, 96 %“ – eine leise Zeile, ohne Balken. */
function naechsterMeilenstein(a) {
  return h('p', { class: 'eb-abz-naechstes' },
    'Als Nächstes: ',
    h('span', { class: 'eb-abz-naechstes-titel', text: a.titel }),
    `,${NBSP}${prozentText(ganzProzent(a.fortschritt))}`);
}

/** Zeile der Chronik: Liniensymbol, Titel (mit „Neu“ als Wort), Datum rechts. Der Name steht in
    aria-label: genau der sichtbare Text, mit Kommas statt Spalten (kein Leerzeichen vor dem Komma,
    WCAG 2.5.3 „Label in Name“); das lange Datum steht im Blatt. Das Leerzeichen zwischen Titel und
    Datum rendert im Grid nicht, trennt aber die Wörter für Prüfwerkzeuge, die den Text ohne
    Layout zusammensetzen. */
function meilensteinZeile(a, neu, oeffne) {
  const am = istIsoDatum(a.erreicht_am) ? a.erreicht_am : '';
  const datum = am ? datumKurz(am) : 'erreicht';
  const knopf = h('button', {
    type: 'button', class: `eb-abz eb-erreicht${neu ? ' eb-neu' : ''}`, 'aria-haspopup': 'dialog',
    'aria-label': [a.titel, neu ? 'Neu' : '', datum].filter(Boolean).join(', '),
  },
  h('span', { class: 'eb-abz-symbol', 'aria-hidden': 'true' }, ikon(meilensteinSymbol(a.icon))),
  h('span', { class: 'eb-abz-titel' }, a.titel, neu ? [' ', h('span', { class: 'eb-neu-chip', text: 'Neu' })] : null),
  ' ',
  h('span', { class: `eb-abz-datum${am ? '' : ' eb-ohne-datum'}`, text: datum }));
  knopf.addEventListener('click', () => { tippen(); oeffne(knopf); });
  return knopf;
}

/** Details zu einem Meilenstein als Blatt von unten (natives <dialog>: Esc schließt, Fokus zurück). */
function meilensteinBlatt(kx) {
  const titelId = neueId('blatt-titel');
  const textId = neueId('blatt-text');
  const zu = h('button', { type: 'button', class: 'eb-blatt-zu', 'aria-label': 'Schließen' }, ikon('schliessen'));
  const symbol = h('span', { class: 'eb-blatt-symbol', 'aria-hidden': 'true' });
  const ueber = h('p', { class: 'eb-augenbraue eb-blatt-ueber', text: 'Meilenstein' });
  const titel = h('h2', { id: titelId, class: 'eb-blatt-titel' });
  const status = h('p', { class: 'eb-blatt-status' });
  const text = h('p', { id: textId, class: 'eb-blatt-text' });
  const extra = h('div', { class: 'eb-blatt-extra' });
  const fertig = h('button', { type: 'button', class: 'eb-blatt-fertig', text: 'Schließen' });
  const griff = h('div', { class: 'eb-blatt-griff', 'aria-hidden': 'true' }, h('span'));
  const dlg = h('dialog', { class: 'eb-blatt', 'aria-labelledby': titelId, 'aria-describedby': textId },
    h('div', { class: 'eb-blatt-innen' }, griff, zu, symbol, ueber, titel, status, text, extra, fertig));

  let ausloeser = null;
  let schliessTimer = null;
  function schliessen() {
    if (!dlg.open || dlg.classList.contains('eb-schliesst')) return;
    if (reduzierteBewegung()) { dlg.close(); return; }
    dlg.classList.add('eb-schliesst');
    schliessTimer = setTimeout(() => dlg.close(), 200);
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
    symbol.replaceChildren(ikon(meilensteinSymbol(a.icon)));
    titel.textContent = a.titel;
    text.textContent = satz(a.text || '');
    if (a.erreicht) {
      status.replaceChildren(ikon('haken'), istIsoDatum(a.erreicht_am) ? `Erreicht am ${datumLang(a.erreicht_am)}` : 'Erreicht');
      const teilen = teilenKnopf(teilenDaten(`Neuer Meilenstein in meiner FIX PV Energie-App: „${a.titel}“. ${a.text || ''}`.trim(), kx.kontakt), 'eb-knopf-leise');
      extra.replaceChildren(...(teilen ? [teilen] : []));
    } else {
      status.replaceChildren(`Noch nicht erreicht, ${prozentText(ganzProzent(Number(a.fortschritt) || 0))} geschafft`);
      extra.replaceChildren();
    }
    ausloeser = knopf;
    if (!dlg.open) dlg.showModal();
    zu.focus();
  }

  return { element: dlg, oeffne };
}

/** Blatt am Griff nach unten ziehen: ab 80 px (oder schnellem Wisch) schließen, sonst zurückgleiten.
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
 * Zeichnet Tipp-Zeilen in `container`. Ausgeblendete Tipps (heute) bleiben weg, ebenso „Speicher
 * nachrüsten“, wenn zeichneEinblicke() für dieselbe Anlage die Karte „Speicher-Potenzial“ zeigt.
 * Ohne sichtbare Tipps ist der Container leer und `hidden`.
 * @param {HTMLElement} container
 * @param {object[]} tipps  Tipp[] laut VERTRAG-WOW.md (wichtigster zuerst)
 * @param {{anlage?: object, kontakt?: object}} optionen
 */
export function zeichneTipps(container, tipps, { anlage = null, kontakt = null } = {}) {
  const aufraeumen = neuerZyklus(container);
  alteMerkerEntfernen();
  const heute = heuteWien();
  const mitKarte = speicherKarte.get(String(anlage?.id ?? 'anlage')) === true;
  const sichtbar = (Array.isArray(tipps) ? tipps : [])
    .filter((t) => t && t.id && t.titel && merkerLesen(`fixpv.tipp.${t.id}.${heute}`) !== '1')
    .filter((t) => !(mitKarte && t.art === 'speicher_nachruesten'));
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

/** Tipp als ruhige Zeile: Liniensymbol in der Farbe der Energieart, Titel, Text; Haarlinie zur nächsten.
    Titel, Text und Link sind direkte Rasterkinder: der Text läuft unter dem Ausblenden-Knopf weiter (CSS). */
function tippElement(t, kx) {
  const art = Object.hasOwn(TIPP_ARTEN, t.art) ? t.art : 'info';
  const titelId = neueId('tipp');
  const link = tippZiel(t, art, kx);
  const zu = h('button', { type: 'button', class: 'eb-tipp-zu', 'aria-label': `Tipp „${t.titel}“ für heute ausblenden` }, ikon('schliessen'));

  const li = h('li', { class: `eb-tipp eb-art-${art}`, 'aria-labelledby': titelId },
    h('span', { class: 'eb-tipp-symbol', 'aria-hidden': 'true' }, ikon(TIPP_ARTEN[art])),
    h('p', { id: titelId, class: 'eb-tipp-titel', text: t.titel }),
    t.text ? h('p', { class: 'eb-tipp-text', text: satz(t.text) }) : null,
    link ? h('a', {
      class: 'eb-tipp-link', href: link.href,
      target: link.extern ? '_blank' : null, rel: link.extern ? 'noopener' : null,
    }, link.text, ikon('pfeil'),
    link.extern ? h('span', { class: 'eb-sr', text: ' (öffnet eine neue Seite)' }) : null) : null,
    zu);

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
    { opacity: 1, height: `${hoehe}px` },
    { opacity: 0, height: `${hoehe}px`, offset: 0.4 },
    { opacity: 0, height: '0px', paddingTop: '0px', paddingBottom: '0px', borderTopWidth: '0px' },
  ], { duration: 360, easing: 'cubic-bezier(.2, .8, .2, 1)' });
  ani.onfinish = entfernen;
  ani.oncancel = entfernen;
}
