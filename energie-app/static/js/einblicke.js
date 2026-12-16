/* FIX PV Energie-App – Einblicke (Modul „Einblicke-UI“)
   Vorteil heute, CO₂, Rekordtag, Serie, Meilensteine, Speicher-Potenzial und Tipps.

   Schnittstelle (VERTRAG-WOW.md, VERTRAG-DESIGN.md):
     zeichneEinblicke(container, einblicke, { anlage, kontakt })   ohne Tipps
     zeichneTipps(container, tipps, { anlage, kontakt })           Tipps (z. B. einblicke.tipps)

   Gestaltung (Design-Runde „professionell, futuristisch, edel“, Leitidee „Energie als Licht“):
   große leichte Zahlen, weiches Glühen und feine Haarlinienbögen statt Sonnenstrahlen, Meilensteine
   als Ringe mit Fortschritt um einfarbige Liniensymbole (24er Raster, Strich 1,5 px), Speicher-Potenzial
   als dunkle Premium-Karte (hell: weiße Architekturkarte), Feiern als ein einziger Lichtschweif.
   Farben, Maße und Bewegung stehen in css/einblicke.css.

   „Abzeichen“ heißen in der Oberfläche „Meilensteine“. IDs, API-Felder (einblicke.abzeichen, icon …),
   Klassen (eb-abz …) und localStorage-Schlüssel (fixpv.abzeichen.*) bleiben.

   Beide Funktionen dürfen beliebig oft aufgerufen werden (z. B. nach jeder Aktualisierung):
   Beobachter des vorigen Aufrufs werden aufgeräumt, Beträge zählen nur bei geänderten Werten
   vom zuletzt gezeigten zum neuen Stand. Animationen starten erst, wenn die Karte sichtbar ist
   (IntersectionObserver, document.visibilityState); bei reduzierter Bewegung gibt es keine.

   Kein innerHTML: alle Texte als Textknoten (h()/s() aus format.js). Stil-Attribute nur für
   CSS-Variablen (--wert, --rest …), das erlaubt die CSP (style-src-attr).

   localStorage nur für harmlose Merker, nie für Kundendaten:
     fixpv.feier.<anlage>.<datum>   Rekordfeier an diesem Tag schon gezeigt
     fixpv.abzeichen.<anlage>       JSON-Liste der IDs erreichter Meilensteine, die schon gezeigt wurden
     fixpv.tipp.<id>.<datum>        Tipp an diesem Tag ausgeblendet
   Merker mit Datum von gestern oder früher werden beim ersten Aufruf entfernt. */

import {
  TZ, zahl, euro, kwh, datumLang, monatName, h, s, hochzaehlen, reduzierteBewegung, tippen,
} from './format.js';

// ======================================================================= Grundlagen

const NBSP = ' ';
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
/** "2026-04-23" → "23.04.2026": kompakt für das Meilenstein-Raster (vorgelesen wird das lange Datum). */
function datumKurz(iso) {
  if (!istIsoDatum(iso)) return '';
  const [j, m, t] = iso.split('-');
  return `${t}.${m}.${j}`;
}

/** Messwert mit kleiner Einheit und kleinem, gedämpftem „ca.“ (Gestaltung: .eb-zahl, .eb-einheit, .eb-ca). */
function messwert(zahlText, einheit, { ca = false, zahlEl = null, klasse = '' } = {}) {
  const zahlTeil = zahlEl || h('span', { text: zahlText });
  zahlTeil.classList.add('eb-zahl');
  return h('span', { class: `eb-messwert ${klasse}`.trim() },
    ca ? h('span', { class: 'eb-ca', text: `ca.${NBSP}` }) : null,
    zahlTeil,
    einheit ? h('span', { class: 'eb-einheit', text: `${NBSP}${einheit}` }) : null);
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

/** Dauer-Animationen (ruhiges Atmen des „Jetzt“-Punkts) nur, solange el sichtbar ist: Klasse eb-laeuft. */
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
  haken: [['path', { d: 'm5.25 12.5 4.25 4.25 9.25-9.5' }]],
  mail: [['rect', { x: 3.25, y: 5.75, width: 17.5, height: 12.5, rx: 2 }], ['path', { d: 'm3.75 7.25 8.25 6.25 8.25-6.25' }]],
  telefon: [['path', { d: 'M8.6 3.75H5.9a2 2 0 0 0-2 2.2c.9 7.75 6.45 13.3 14.2 14.2a2 2 0 0 0 2.15-2v-2.7l-4.2-1.75-2.05 2.05a12.2 12.2 0 0 1-6.1-6.1l2.05-2.05z' }]],
  web: [['circle', { cx: 12, cy: 12, r: 8.75 }], ['path', { d: 'M3.25 12h17.5M12 3.25c2.35 2.55 3.5 5.45 3.5 8.75s-1.15 6.2-3.5 8.75c-2.35-2.55-3.5-5.45-3.5-8.75S9.65 5.8 12 3.25z' }]],
  teilen: [['path', { d: 'M12 14.5V3.75M7.9 7.6 12 3.5l4.1 4.1' }], ['path', { d: 'M8.25 10.5H6.75a1.75 1.75 0 0 0-1.75 1.75v6.5c0 .97.78 1.75 1.75 1.75h10.5c.97 0 1.75-.78 1.75-1.75v-6.5c0-.97-.78-1.75-1.75-1.75h-1.5' }]],
  messung: [['path', { d: 'M3.75 19.5h16.5' }], ['path', { d: 'm4.75 15.5 4-4.5 3.5 3 6.25-7.25' }], ['path', { d: 'M15.5 6.5h3.25v3.25' }]],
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

// ======================================================================= Medaillon (Meilenstein, Rekord)

/** Durchmesser in px; die SVG-Einheiten entsprechen CSS-Pixeln, damit Linien genau 1–1,5 px bleiben. */
const MEDAILLON = { klein: 64, feier: 64, gross: 128 };

/** Feine Teilung (60 Striche, jeder fünfte länger) als ein Pfad – wie der Rand eines Messinstruments. */
function skala(m, r, anzahl = 60) {
  let d = '';
  for (let i = 0; i < anzahl; i += 1) {
    const w = (i / anzahl) * 2 * Math.PI;
    const innen = r - (i % 5 === 0 ? 5 : 2.5);
    const [x, y] = [Math.sin(w), -Math.cos(w)];
    d += `M${(m + x * innen).toFixed(2)} ${(m + y * innen).toFixed(2)}L${(m + x * r).toFixed(2)} ${(m + y * r).toFixed(2)}`;
  }
  return s('path', { class: 'eb-med-skala', d });
}

/** Medaillon: feiner Fortschrittsring (erreicht: geschlossen, Markengrün mit leichtem Glühen; offen:
    Teilring in --text-3) um eine Scheibe mit einfarbigem Liniensymbol. Nur Schmuck (aria-hidden):
    Stand und Datum stehen immer auch als Text daneben. */
function medaille(icon, { erreicht = true, fortschritt = 1, groesse = 'klein', klasse = '' } = {}) {
  const d = MEDAILLON[groesse] || MEDAILLON.klein;
  const m = d / 2;
  const r = m - 1.5;
  const umfang = 2 * Math.PI * r;
  const p = erreicht ? 1 : klemme(fortschritt, 0, 1);
  const wert = s('circle', {
    class: 'eb-med-wert', cx: m, cy: m, r, transform: `rotate(-90 ${m} ${m})`,
    'stroke-dasharray': umfang.toFixed(2),
  });
  wert.setAttribute('style', `--rest: ${(umfang * (1 - p)).toFixed(2)}px; --voll: ${umfang.toFixed(2)}px`);
  if (!erreicht && p <= 0) wert.setAttribute('visibility', 'hidden');   // sonst bleibt ein Punkt vom runden Linienende
  const ring = s('svg', { class: 'eb-med-ring', viewBox: `0 0 ${d} ${d}`, focusable: 'false' },
    groesse === 'gross' ? skala(m, r - 7) : null,
    s('circle', { class: 'eb-med-spur', cx: m, cy: m, r }),
    wert);
  return h('span', {
    class: `eb-med eb-med-${groesse} ${erreicht ? 'eb-med-erreicht' : 'eb-med-offen'} ${klasse}`.trim(), 'aria-hidden': 'true',
  },
  h('span', { class: 'eb-med-glut' }),
  ring,
  h('span', { class: 'eb-med-scheibe' }),
  ikon(meilensteinSymbol(icon), 'eb-med-ikon'));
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
  const meilensteine = bereichMeilensteine(e, kx);
  if (meilensteine) wurzel.append(meilensteine);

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
      h('span', { 'aria-hidden': 'true' }, messwert('', '€', { ca: true, zahlEl })),
      h('span', { class: 'eb-sr', text: `ca. ${betrag(wert)}` })));

  const karte = h('section', { class: 'eb-karte eb-vorteil', 'aria-labelledby': titelId },
    lichtDeko(),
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
  const aufgluehen = () => {   // nach dem Hochzählen glüht das Licht einmal sanft auf
    karte.classList.remove('eb-glanz');
    void karte.offsetWidth;   // Animation neu starten
    karte.classList.add('eb-glanz');
  };
  zaehle(heuteZahl, e.vorteil_heute_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|heute`, formatieren: geld(e.vorteil_heute_eur), dauer: 1400, danach: aufgluehen });
  zaehle(monatZahl, e.vorteil_monat_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|monat`, formatieren: geld(e.vorteil_monat_eur), dauer: 1400 });
  zaehle(jahrZahl, e.vorteil_jahr_eur, { ...gemeinsam, schluessel: `${kx.anlageId}|jahr`, formatieren: geld(e.vorteil_jahr_eur), dauer: 1400 });
  einstieg(karte, `${kx.anlageId}|vorteil`, karte, 0.3, kx.aufraeumen);
  return karte;
}

/** Licht in der Kartenecke (nur Schmuck): weiches Glühen in Markengrün, feine konzentrische
    Haarlinienbögen mit Teilung wie an einem Messinstrument und ein leuchtender Punkt auf einem Bogen
    (Echo der Sonnenbahn der Live-Szene). Mittelpunkt ist die obere rechte Kartenecke; je Bogen wird nur
    das sichtbare Viertel gezeichnet. SVG-Einheiten = CSS-Pixel. */
function lichtDeko() {
  const B = 240;
  const radien = [58, 96, 134, 172, 210];
  const punkt = (r, grad) => {
    const w = (grad * Math.PI) / 180;
    return [B - Math.cos(w) * r, Math.sin(w) * r];
  };
  const boegen = radien.map((r, i) => {
    const laenge = ((Math.PI * r) / 2).toFixed(1);
    const bogen = s('path', { class: `eb-bogen eb-bogen-${i + 1}`, d: `M${B - r} 0A${r} ${r} 0 0 0 ${B} ${r}` });
    bogen.setAttribute('stroke-dasharray', laenge);
    bogen.setAttribute('style', `--umfang: ${laenge}px`);
    return bogen;
  });
  // Teilung außen am zweiten Bogen: alle 6°, alle 30° länger
  let d = '';
  for (let g = 6; g < 90; g += 6) {
    const lang = g % 30 === 0;
    const [x1, y1] = punkt(radien[1] + 3, g);
    const [x2, y2] = punkt(radien[1] + (lang ? 11 : 7), g);
    d += `M${x1.toFixed(2)} ${y1.toFixed(2)}L${x2.toFixed(2)} ${y2.toFixed(2)}`;
  }
  const [px, py] = punkt(radien[1], 33);
  return h('span', { class: 'eb-deko', 'aria-hidden': 'true' },
    h('span', { class: 'eb-deko-glut' }),
    s('svg', { class: 'eb-deko-boegen', viewBox: `0 0 ${B} ${B}`, focusable: 'false' },
      boegen,
      s('path', { class: 'eb-deko-skala', d }),
      s('circle', { class: 'eb-deko-hof', cx: px.toFixed(2), cy: py.toFixed(2), r: 7 }),
      s('circle', { class: 'eb-deko-punkt', cx: px.toFixed(2), cy: py.toFixed(2), r: 2.5 })));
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

/** Kachel: Liniensymbol im feinen Kreisrahmen, darunter Beschriftung und Wert. */
function kachel({ art, symbol, label, kinder, breit = false }) {
  const id = neueId(art);
  return h('section', { class: `eb-kachel eb-kachel-${art}${breit ? ' eb-breit' : ''}`, 'aria-labelledby': id },
    h('span', { class: 'eb-kachel-symbol', 'aria-hidden': 'true' }, symbol),
    h('h3', { id, class: 'eb-kachel-label', text: label }),
    kinder);
}

function kachelCo2(e, breit) {
  const [jahr] = String(e.datum || '').split('-').map(Number);
  const jahrText = jahr ? `im Jahr ${jahr}` : 'dieses Jahr';
  const wert = (kg, unter) => h('div', { class: 'eb-kachel-block' },
    h('p', { class: 'eb-kachel-wert' }, messwert(...co2Teile(kg), { ca: true })),
    h('p', { class: 'eb-kachel-unter', text: unter }));
  const teile = [];
  if (istZahl(e.co2_heute_kg)) teile.push(wert(e.co2_heute_kg, 'heute'));
  if (istZahl(e.co2_jahr_kg)) {
    teile.push(teile.length && !breit
      ? h('div', { class: 'eb-kachel-neben' },
        h('p', { class: 'eb-neben-wert' }, messwert(...co2Teile(e.co2_jahr_kg), { ca: true })),
        h('p', { class: 'eb-kachel-unter', text: jahrText }))
      : wert(e.co2_jahr_kg, jahrText));
  }
  return kachel({ art: 'co2', symbol: ikon('blatt'), label: 'CO₂ vermieden', breit, kinder: h('div', { class: 'eb-kachel-inhalt' }, teile) });
}

function kachelSerie(e, kx) {
  const n = Math.floor(e.serie_tage);
  // Teilung: ein Strich je Tag der Serie (höchstens 7, dann „+n“); bewusst ohne leere Plätze,
  // weil die Daten kein Ziel nennen
  const glieder = Array.from({ length: Math.min(n, 7) }, (_, i) => {
    const glied = h('span', { class: 'eb-kette-glied' });
    glied.setAttribute('style', `--i: ${i}`);
    return glied;
  });
  const kette = h('span', { class: 'eb-kette', 'aria-hidden': 'true' }, glieder,
    n > 7 ? h('span', { class: 'eb-kette-mehr', text: `+${zahl(n - 7)}` }) : null);
  const kinder = n === 1
    ? [h('p', { class: 'eb-kachel-wert' }, messwert('1', 'Tag')),
      h('p', { class: 'eb-kachel-unter', text: fest('Gestern mindestens 50 % selbst versorgt – der Anfang einer Serie.') })]
    : [h('p', { class: 'eb-kachel-wert' }, messwert(zahl(n), 'Tage in Folge')),
      h('p', { class: 'eb-kachel-unter', text: fest('mindestens 50 % selbst versorgt') })];
  const k = kachel({ art: 'serie', symbol: ikon('serie'), label: 'Ihre Serie', kinder: h('div', { class: 'eb-kachel-inhalt' }, kinder, kette) });
  einstieg(k, `${kx.anlageId}|serie|${n}`, k, 0.6, kx.aufraeumen);
  return k;
}

function kachelRekord(e) {
  const r = e.rekord_tag;
  return kachel({
    art: 'rekord', symbol: ikon('spitze'), label: 'Ihr Rekordtag',
    kinder: h('div', { class: 'eb-kachel-inhalt' },
      h('p', { class: 'eb-kachel-wert' }, messwert(...kwhTeile(r.pv_kwh))),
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

/** Rekord heute: ruhige Karte mit Medaillon (Spitze im geschlossenen Ring), großer leichter Zahl und
    einem einzigen Lichtschweif beim ersten Sichtbarwerden (kein Konfetti, kein Hüpfen). */
function karteFeier(e, kx) {
  const r = e.rekord_tag;
  const titelId = neueId('feier');
  const schluessel = `fixpv.feier.${kx.anlageId}.${istIsoDatum(e.datum) ? e.datum : heuteWien()}`;
  const wertEl = h('span');
  const teilen = teilenKnopf(teilenDaten(
    `Neuer Rekord: Meine PV-Anlage hat heute ${energie(r.pv_kwh)} Sonnenstrom erzeugt – so viel wie noch an keinem Tag ${rekordZeitraum(e.datum, kx.anlage)}.`,
    kx.kontakt), 'eb-knopf-leise');

  const karte = h('section', { class: 'eb-karte eb-feier', 'aria-labelledby': titelId },
    h('span', { class: 'eb-feier-licht', 'aria-hidden': 'true' }),
    h('span', { class: 'eb-feier-glanz', 'aria-hidden': 'true' }),
    h('div', { class: 'eb-feier-kopf' },
      h('div', { class: 'eb-feier-ueber' },
        h('p', { class: 'eb-marke', text: 'Neuer Rekord' }),
        h('h3', { id: titelId, class: 'eb-feier-titel', text: 'Ihr bester Sonnentag' })),
      medaille('krone', { groesse: 'feier', klasse: 'eb-med-feier' })),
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
    tage >= 360 ? `Schätzung aus Ihren Messwerten der letzten 365${NBSP}Tage.`
      : tage > 0 ? `Schätzung aus ${zahl(tage)}${NBSP}Tagen Messwerten, auf ein Jahr hochgerechnet.` : 'Schätzung aus Ihren Messwerten.',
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
      h('span', { class: 'eb-balken-name' }, 'Mit ', h('span', { class: 'eb-ganz', text: `${kurz(sp.groesse_kwh)}-kWh-Speicher` })),
      h('span', { class: 'eb-balken-wert' }, h('span', { class: 'eb-ca', text: `ca.${NBSP}` }), prozentText(nachher)),
      balken('eb-balken-mit', fuellung('eb-balken-basis', 0, vorher), fuellung('eb-balken-plus', vorher, nachher - vorher))));

  const ersparnisZahl = h('span');
  const karte = h('section', { class: 'eb-karte eb-speicher', 'aria-labelledby': titelId },
    h('span', { class: 'eb-speicher-licht', 'aria-hidden': 'true' }),
    h('p', { class: 'eb-speicher-label' }, ikon('messung'), 'Schätzung aus Ihren Messwerten'),
    h('h3', { id: titelId, class: 'eb-speicher-titel' }, 'Mit einem ',
      h('span', { class: 'eb-ganz', text: `${kurz(sp.groesse_kwh)}-kWh-Speicher` }),
      ` hätten Sie ca.${NBSP}${energie(sp.mehr_eigenverbrauch_kwh_jahr)} im Jahr mehr selbst genutzt.`),
    h('div', { class: 'eb-speicher-mitte' },
      h('p', { class: 'eb-speicher-betrag' },
        h('span', { class: 'eb-speicher-sicht', 'aria-hidden': 'true' }, messwert('', '€', { ca: true, zahlEl: ersparnisZahl })),
        h('span', { class: 'eb-sr', text: `ca. ${betrag(sp.ersparnis_eur_jahr)}` }),
        h('span', { class: 'eb-speicher-pro', text: 'Ersparnis im Jahr' })),
      akkuGrafik(nachher)),
    vergleich,
    cta,
    ziel?.telefon ? h('p', { class: 'eb-cta-alt' }, 'Lieber anrufen? ', h('a', { href: ziel.telefon.href, text: ziel.telefon.text })) : null,
    h('p', { class: 'eb-fussnote', text: rechnung }));

  zaehle(ersparnisZahl, sp.ersparnis_eur_jahr, {
    schluessel: `${kx.anlageId}|speicher`, formatieren: (x) => zahl(x, centStellen(sp.ersparnis_eur_jahr)),
    anker: karte, aufraeumen: kx.aufraeumen, anteil: 0.45, dauer: 1400,
  });
  einstieg(karte, `${kx.anlageId}|speicher`, vergleich, 0.6, kx.aufraeumen);
  return karte;
}

/** Speicher als feine Linienzeichnung: Gehäuse, Pol, Teilung und ein leuchtender Füllstand (Höhe nach
    „mit Speicher selbst versorgt“, nur Schmuck). SVG-Einheiten = CSS-Pixel (56 × 92); das Glühen ist ein
    vorberechneter Verlauf hinter der Zeichnung (kein SVG-Filter), seine Höhe folgt dem Pegel (--pegel). */
function akkuGrafik(prozent) {
  const innen = { x: 11.5, y: 15, b: 33, h: 70 };   // Innenraum des Gehäuses
  const hoehe = Math.max((innen.h * klemme(prozent, 12, 100)) / 100, 8);
  const oben = innen.y + innen.h - hoehe;
  const unten = innen.y + innen.h;
  const rr = 4.5;
  const fuellung = `M${innen.x} ${oben.toFixed(1)}H${innen.x + innen.b}V${unten - rr}a${rr} ${rr} 0 0 1-${rr} ${rr}H${innen.x + rr}a${rr} ${rr} 0 0 1-${rr}-${rr}z`;
  const teilung = [0.25, 0.5, 0.75].map((t) => `M${innen.x + innen.b - 5} ${(innen.y + innen.h * (1 - t)).toFixed(1)}h3`).join('');
  const verlauf = neueId('akku-licht');   // eindeutig je Karte (mehrere Zeichnungen im Dokument)
  return h('span', { class: 'eb-akku-rahmen', 'aria-hidden': 'true', style: `--pegel: ${((oben / 92) * 100).toFixed(1)}%` },
    h('span', { class: 'eb-akku-glut' }),
    s('svg', { class: 'eb-akku', viewBox: '0 0 56 92', focusable: 'false' },
      s('defs', {}, s('linearGradient', { id: verlauf, x1: 0, y1: 0, x2: 0, y2: 1 },
        s('stop', { offset: 0, class: 'eb-akku-stopp-oben' }), s('stop', { offset: 1, class: 'eb-akku-stopp-unten' }))),
      s('path', { class: 'eb-akku-pol', d: 'M22 4h12' }),
      s('rect', { class: 'eb-akku-huelle', x: 5.75, y: 8.75, width: 44.5, height: 82.5, rx: 10 }),
      s('path', { class: 'eb-akku-teilung', d: teilung }),
      s('path', { class: 'eb-akku-ladung', d: fuellung, fill: `url(#${verlauf})` }),
      s('path', { class: 'eb-akku-pegel', d: `M${innen.x + 1.5} ${oben.toFixed(1)}H${innen.x + innen.b - 1.5}` })));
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

let naechsteEnthuellung = 0;   // Freischalt-Animationen nacheinander, nicht alle gleichzeitig

function bereichMeilensteine(e, kx) {
  const liste = (Array.isArray(e.abzeichen) ? e.abzeichen : []).filter((a) => a && a.id && a.titel);
  if (!liste.length) return null;
  const titelId = neueId('meilensteine');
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
  const anzahlErreicht = liste.filter((a) => a.erreicht).length;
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
    const knopf = meilensteinKnopf(a, neu, (ausloeser) => blatt.oeffne(a, ausloeser));
    raster.append(h('li', {}, knopf));
    if (!neu) continue;
    wennSichtbar(knopf, 0.7, () => {
      merke(String(a.id));
      sammleAnsage(a.titel);
      if (reduzierteBewegung()) { knopf.classList.add('eb-enthuellt'); return; }
      const jetzt = performance.now();
      const start = Math.max(jetzt, naechsteEnthuellung);
      naechsteEnthuellung = start + 320;
      const t = setTimeout(() => { knopf.classList.add('eb-enthuellt'); tippen(10); }, start - jetzt);
      kx.aufraeumen(() => clearTimeout(t));
    }, kx.aufraeumen);
  }

  // Stand als feine Teilung: ein Segment je Meilenstein, erreichte leuchten (Text daneben trägt die Zahl)
  const segmente = h('span', { class: 'eb-abz-segmente', 'aria-hidden': 'true' },
    sortiert.map((a) => h('span', { class: a.erreicht ? 'eb-an' : null })));

  return h('section', { class: 'eb-karte eb-abzeichen', 'aria-labelledby': titelId },
    h('div', { class: 'eb-abz-kopf' },
      h('h3', { id: titelId, class: 'eb-abz-titel-gross', text: 'Meilensteine' }),
      h('p', { class: 'eb-abz-stand' },
        h('span', { class: 'eb-abz-stand-text' }, h('strong', { text: zahl(anzahlErreicht) }), ` von ${zahl(liste.length)}`),
        h('span', { class: 'eb-sr', text: ' erreicht' }),
        segmente)),
    naechstes ? naechsterMeilenstein(naechstes) : null,
    raster,
    blatt.element);
}

/** „Als Nächstes“: Titel und Stand des offenen Meilensteins mit dem größten Fortschritt. */
function naechsterMeilenstein(a) {
  const prozent = ganzProzent(a.fortschritt);
  const meter = h('span', { class: 'eb-meter', 'aria-hidden': 'true' }, h('span'));
  meter.firstChild.setAttribute('style', `--wert: ${prozent}`);
  return h('div', { class: 'eb-abz-naechstes' },
    h('p', { class: 'eb-abz-naechstes-label', text: 'Als Nächstes' }),
    h('p', { class: 'eb-abz-naechstes-zeile' },
      h('strong', { text: a.titel }), ' ',
      h('span', { class: 'eb-abz-naechstes-wert', text: prozentText(prozent) })),
    meter);
}

function meilensteinKnopf(a, neu, oeffne) {
  const erreicht = !!a.erreicht;
  const p = klemme(Number(a.fortschritt) || 0, 0, 1);
  const prozent = ganzProzent(p);
  const datum = istIsoDatum(a.erreicht_am) ? datumLang(a.erreicht_am) : '';
  const unter = erreicht ? (datumKurz(a.erreicht_am) || 'erreicht') : prozentText(prozent);
  const vorlesen = erreicht
    ? (datum ? `, erreicht am ${datum}` : ', erreicht')
    : `, noch nicht erreicht, ${prozentText(prozent)} geschafft`;

  const knopf = h('button', {
    type: 'button', class: `eb-abz ${erreicht ? 'eb-erreicht' : 'eb-offen'}${neu ? ' eb-neu' : ''}`, 'aria-haspopup': 'dialog',
  },
  medaille(a.icon, { erreicht, fortschritt: p }),
  h('span', { class: 'eb-abz-titel', text: a.titel }),
  // „Neu“: Lichtpunkt am Ring (CSS) und das Wort vor dem Datum – nie nur über die Farbe
  h('span', { class: 'eb-abz-unter', 'aria-hidden': 'true' },
    neu ? h('span', { class: 'eb-neu-chip', text: 'Neu' }) : null,
    h('span', { class: 'eb-abz-datum', text: unter })),
  h('span', { class: 'eb-sr', text: `${vorlesen}${neu ? ', neu' : ''}` }));
  knopf.addEventListener('click', () => { tippen(); oeffne(knopf); });
  return knopf;
}

/** Details zu einem Meilenstein als Blatt von unten (natives <dialog>: Esc schließt, Fokus zurück). */
function meilensteinBlatt(kx) {
  const titelId = neueId('blatt-titel');
  const textId = neueId('blatt-text');
  const zu = h('button', { type: 'button', class: 'eb-blatt-zu', 'aria-label': 'Schließen' }, ikon('schliessen'));
  const medPlatz = h('div', { class: 'eb-blatt-med' });
  const ueber = h('p', { class: 'eb-blatt-ueber', text: 'Meilenstein' });
  const titel = h('h2', { id: titelId, class: 'eb-blatt-titel' });
  const status = h('p', { class: 'eb-blatt-status' });
  const text = h('p', { id: textId, class: 'eb-blatt-text' });
  const extra = h('div', { class: 'eb-blatt-extra' });
  const fertig = h('button', { type: 'button', class: 'eb-blatt-fertig', text: 'Schließen' });
  const griff = h('div', { class: 'eb-blatt-griff', 'aria-hidden': 'true' }, h('span'));
  const dlg = h('dialog', { class: 'eb-blatt', 'aria-labelledby': titelId, 'aria-describedby': textId },
    h('div', { class: 'eb-blatt-innen' }, griff, zu, medPlatz, ueber, titel, status, text, extra, fertig));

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
    const erreicht = !!a.erreicht;
    const p = klemme(Number(a.fortschritt) || 0, 0, 1);
    const prozent = ganzProzent(p);
    medPlatz.replaceChildren(medaille(a.icon, { erreicht, fortschritt: p, groesse: 'gross' }));
    titel.textContent = a.titel;
    text.textContent = satz(a.text || '');
    status.className = `eb-blatt-status ${erreicht ? 'eb-status-erreicht' : 'eb-status-offen'}`;
    if (erreicht) {
      status.replaceChildren(ikon('haken'), istIsoDatum(a.erreicht_am) ? `Erreicht am ${datumLang(a.erreicht_am)}` : 'Erreicht');
      const teilen = teilenKnopf(teilenDaten(`Neuer Meilenstein in meiner FIX PV Energie-App: „${a.titel}“. ${a.text || ''}`.trim(), kx.kontakt), 'eb-knopf-leise');
      extra.replaceChildren(...(teilen ? [teilen] : []));
    } else {
      status.replaceChildren('Noch nicht erreicht');
      const meter = h('span', { class: 'eb-meter', 'aria-hidden': 'true' }, h('span'));
      meter.firstChild.setAttribute('style', `--wert: ${prozent}`);
      extra.replaceChildren(h('div', { class: 'eb-blatt-fortschritt' },
        h('p', { class: 'eb-blatt-prozent' },
          h('span', { 'aria-hidden': 'true' }, messwert(zahl(prozent), '%')),
          h('span', { class: 'eb-sr', text: prozentText(prozent) }),
          h('span', { class: 'eb-blatt-prozent-text', text: 'geschafft' })),
        meter));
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
 * Zeichnet Tipp-Zeilen in `container`. Ausgeblendete Tipps (heute) bleiben weg; ohne sichtbare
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

/** Tipp als ruhige Zeile: feine Akzentlinie in der Farbe der Energieart, Liniensymbol, Text. */
function tippElement(t, kx) {
  const art = Object.hasOwn(TIPP_ARTEN, t.art) ? t.art : 'info';
  const titelId = neueId('tipp');
  const link = tippZiel(t, art, kx);
  const zu = h('button', { type: 'button', class: 'eb-tipp-zu', 'aria-label': `Tipp „${t.titel}“ für heute ausblenden` }, ikon('schliessen'));
  const jetzt = art === 'jetzt_verbrauchen';

  const li = h('li', { class: `eb-tipp eb-art-${art}`, 'aria-labelledby': titelId },
    h('span', { class: 'eb-tipp-symbol', 'aria-hidden': 'true' }, ikon(TIPP_ARTEN[art])),
    h('div', { class: 'eb-tipp-inhalt' },
      jetzt ? h('p', { class: 'eb-tipp-jetzt' }, h('span', { class: 'eb-puls', 'aria-hidden': 'true' }), 'Jetzt') : null,
      h('p', { id: titelId, class: 'eb-tipp-titel', text: t.titel }),
      t.text ? h('p', { class: 'eb-tipp-text', text: satz(t.text) }) : null,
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
    { opacity: 0, transform: 'translateX(16px)', height: `${hoehe}px`, offset: 0.45 },
    { opacity: 0, transform: 'translateX(16px)', height: '0px', marginTop: '-10px', paddingTop: '0px', paddingBottom: '0px' },
  ], { duration: 360, easing: 'cubic-bezier(.2, .8, .2, 1)' });
  ani.onfinish = entfernen;
  ani.oncancel = entfernen;
}
