/* FIX PV Energie-App – Einblicke (Modul „Einblicke-UI“)
   Vorteil im Jahr, SmartAssistant, CO₂, Rekordtag, Serie, Stufen (mit Freunden im Blatt), GEA,
   Speicher-Potenzial, Meilensteine und Tipps.

   Schnittstelle (VERTRAG-WOW.md, VERTRAG-DESIGN.md, VERTRAG-GEMEINSCHAFT.md 8.1):
     zeichneEinblicke(container, einblicke, { anlage, kontakt, api, anlagen })   ohne Tipps
       api      Abruf-Funktion der App (für Freunde, Einstellungen und das Neuladen nach dem Speichern)
       anlagen  /api/anlagen des Kunden (Einstellung „Anlagen für Freunde“)
     zeichneTipps(container, tipps, { anlage, kontakt })           Tipps (z. B. einblicke.tipps)

   Reihenfolge (VERTRAG-GEMEINSCHAFT.md 8.6, ruhige Live-Ansicht): Vorteil · Feier · SmartAssistant ·
   Kacheln · Stufen · GEA · Speicher (mit `stufen_zeile`) · Meilensteine. Im Feed stehen nur kurze Karten;
   alles Weitere öffnet ein Blatt (<dialog>, blatt() aus freunde.js):
   - SmartAssistant ohne Gerät: Kurzkarte (Augenbraue, Titel, Spanne oder erste Zeile, „Mehr erfahren“),
     das Blatt hat alle Zeilen, die Warmwasser-Frage, Euro erst nach der Antwort, „Beratung anfragen“.
     Mit Gerät (`vorhanden`): eine schlanke Zeile „Huawei SmartAssistant · Aktiv“, das Blatt die zwei Zeilen.
   - Stufen: Kurzkarte mit der stärksten Kategorie, Vergleichssatz, „Alle Stufen“ (Blatt mit allen Zeilen:
     Wort, Marke, Wert, Band, Skala, Fortschritt; Antippen öffnet das Detail darüber) und „Freunde“
     (Blatt mit Freunden, Einladen, offenen Einladungen und Einstellungen aus freunde.js).
   - GEA: Kurzkarte mit der Heldenzahl und der Quelle, „Details“ öffnet das Blatt mit allen Zeilen.
   Der einzige gefüllte grüne Knopf im Feed bleibt „Beratung anfragen“ auf der Speicher-Karte.
   Steigt eine Stufe gegenüber dem letzten Besuch, fährt einmal ein Lichtschweif über Wort und Marke.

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
     fixpv.stufe.<anlage>.<kategorie>          zuletzt gesehene Stufe (für den Lichtschweif)
     fixpv.hebel.<anlage>.<art>                Hebel ausgeblendet bis zu diesem ISO-Datum (12 Monate)
     fixpv.angebot.smartassistant.<anlage>     SmartAssistant-Karte ausgeblendet bis zu diesem ISO-Datum
     fixpv.warmwasser.<anlage>                 Antwort auf die Warmwasser-Frage: strom | waermepumpe | anders
   Merker mit Datum von gestern oder früher werden beim ersten Aufruf entfernt. */

import {
  TZ, zahl, euro, kwh, datumLang, monatName, h, s, hochzaehlen, reduzierteBewegung, tippen,
} from './format.js';
import { stufenMarke, stufenName, stufenPlatz } from './stufenmarke.js';
import {
  freundeZuruecksetzen, freundeBeobachten, freundeBlattOeffnen, freundeBlaetterSchliessen, blatt as neuesBlatt,
} from './freunde.js';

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
const MONATE = 'Jänner|Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember';
const TAG_MONAT = new RegExp(`(?<![\\p{L}\\d])(\\d{1,2})\\. (?=(?:${MONATE})(?![\\p{L}]))`, 'gu');
/** Texte aus den Daten: kein Umbruch vor Einheiten, nach „ca.“ und zwischen Tag und Monat. */
const satz = (text) => fest(text).replace(/\bca\. (?=\d)/g, `ca.${NBSP}`).replace(TAG_MONAT, `$1.${NBSP}`);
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
      // Ausgeblendete Angebote und Hebel: Wert = ISO-Datum, bis zu dem sie ausgeblendet bleiben
      if (/^fixpv\.(?:hebel|angebot)\./.test(k)) {
        const bis = window.localStorage.getItem(k) || '';
        if (!istIsoDatum(bis) || bis <= heute) weg.push(k);
      }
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
  rechts: [['path', { d: 'm9.75 6 6 6-6 6' }]],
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

/** Ziel des Knopfs „Beratung anfragen“: E-Mail, sonst Telefon, sonst Website. Mit `anliegen` steht statt
    des Speicher-Satzes der vorbefüllte Text vom Server in der E-Mail (Hebel, SmartAssistant); gesendet
    wird erst, wenn der Kunde die E-Mail selbst abschickt. */
function beratungsZiel(kontakt, anlage, sp, { thema = 'Speicher-Beratung', anliegen = '' } = {}) {
  const k = kontakt || {};
  const email = String(k.email || '').trim();
  const nummer = String(k.telefon || '').replace(/[^\d+]/g, '');
  const telefon = nummer ? { href: `tel:${nummer}`, text: String(k.telefon).trim() } : null;
  if (/^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[^\s@<>(),;:"]+$/.test(email)) {
    const name = String(anlage?.name || '').trim();
    const betreff = name ? `${thema} – ${name}` : thema;
    const zeilen = [
      'Guten Tag,', '',
      String(anliegen || '').trim().replace(/^Ich /, 'ich ') || 'ich interessiere mich für einen Stromspeicher und bitte um eine unverbindliche Beratung.', '',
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
function erklaerung(name, { titel = 'So rechnen wir', text = '', zeilen = [], fuss = '' }) {
  const id = neueId('annahmen');
  const panel = h('div', { id, class: 'eb-annahmen', hidden: true },
    h('p', { class: 'eb-annahmen-titel', text: titel }),
    text ? h('p', { class: 'eb-annahmen-text', text }) : null,
    zeilen.length ? h('dl', { class: 'eb-annahmen-liste' },
      zeilen.map(([n, w]) => h('div', {}, h('dt', { text: n }), h('dd', { text: w })))) : null,
    fuss ? h('p', { class: 'eb-annahmen-fuss', text: fuss }) : null);
  const knopf = h('button', {
    type: 'button', class: 'eb-i', 'aria-expanded': 'false', 'aria-controls': id,
  }, ikon('info'), h('span', { class: 'eb-sr', text: `${titel}: ${name}` }));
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

/** Zuletzt gezeichnete Einblicke je Container (Neuladen nach dem Speichern der Einstellungen). */
const gezeichnet = new WeakMap();
/** Anlage des letzten Zeichnens je Container: wechselt sie, schließen offene Blätter. */
const zuletztAnlage = new WeakMap();

/* Blätter der Einblicke (Alle Stufen, Stufen-Detail, SmartAssistant, GEA) je Container. Sie bleiben beim
   Neuzeichnen derselben Anlage offen (alle 10 Minuten) und schließen sofort, ohne Fokus in die neue
   Ansicht zu setzen, beim Abmelden und beim Anlagenwechsel – samt dem Blatt „Freunde“ (freunde.js). */
const offeneBlaetter = new WeakMap();   // container → Set<Blatt>
function blattMerken(kx, b) {
  let menge = offeneBlaetter.get(kx.container);
  if (!menge) {
    menge = new Set();
    offeneBlaetter.set(kx.container, menge);
  }
  menge.add(b);
  b.beimSchliessen(() => menge.delete(b));
  return b;
}
function blaetterSchliessen(container) {
  for (const b of [...(offeneBlaetter.get(container) || [])].reverse()) {
    try { b.fokusNach(null); b.schliessen(true); } catch { /* weiter */ }
  }
  freundeBlaetterSchliessen();
}

/** Knopf im aktuellen Feed, der ein Blatt öffnet (Fokus nach dem Schließen, auch nach dem Neuzeichnen). */
function knopfImFeed(kx, art, bisher = null) {
  if (bisher && bisher.isConnected && bisher.getClientRects().length) return bisher;
  const el = kx.container.querySelector(`[data-eb-blatt="${CSS.escape(art)}"]`);
  if (el && el.getClientRects().length) return el;
  return art === 'freunde' ? kx.container.querySelector('[data-eb-blatt="stufen"]') : null;
}

/**
 * Zeichnet die Einblicke-Karten in `container` (ersetzt dessen Inhalt). Tipps zeichnet zeichneTipps().
 * Reihenfolge (VERTRAG-GEMEINSCHAFT.md 8.6): Vorteil · Feier · SmartAssistant · Kacheln · Stufen · GEA ·
 * Speicher · Meilensteine. Freunde stehen im Blatt „Freunde“ (Knopf auf der Stufen-Karte).
 * @param {HTMLElement} container
 * @param {object} einblicke  Einblicke laut VERTRAG-WOW.md und VERTRAG-GEMEINSCHAFT.md
 * @param {{anlage?: object, kontakt?: object, api?: Function, anlagen?: object[]}} optionen
 */
export function zeichneEinblicke(container, einblicke, { anlage = null, kontakt = null, api = null, anlagen = null } = {}) {
  const aufraeumen = neuerZyklus(container);
  alteMerkerEntfernen();
  const anlageId = String(anlage?.id ?? 'anlage');
  const e = einblicke;
  if (!e || typeof e !== 'object') {
    blaetterSchliessen(container);     // Abmelden oder Anlagenwechsel: kein Blatt der vorigen Anlage
    zuletztAnlage.delete(container);
    speicherKarte.delete(anlageId);
    gezeichnet.delete(container);
    freundeZuruecksetzen();            // nichts Fremdes stehen lassen
    container.replaceChildren();
    return;
  }
  if (zuletztAnlage.has(container) && zuletztAnlage.get(container) !== anlageId) blaetterSchliessen(container);
  zuletztAnlage.set(container, anlageId);

  const kx = { anlage, kontakt, aufraeumen, anlageId, api, anlagen, container, e };
  gezeichnet.set(container, e);
  const wurzel = h('div', { class: 'eb' });
  const feier = e.heute_ist_rekord && e.rekord_tag ? karteFeier(e, kx) : null;

  const kacheln = [];
  if (istZahl(e.co2_heute_kg) || istZahl(e.co2_jahr_kg)) kacheln.push((breit) => kachelCo2(e, breit));
  if (istZahl(e.serie_tage) && e.serie_tage >= 1) kacheln.push((breit) => kachelSerie(e, breit));
  if (e.rekord_tag && !feier) kacheln.push((breit) => kachelRekord(e, breit));

  wurzel.append(karteVorteil(e, kx));
  if (feier) wurzel.append(feier);
  const smart = karteSmartAssistant(e, kx);
  if (smart) wurzel.append(smart);
  if (kacheln.length) {
    // ungerade Anzahl: die erste Kachel (CO₂ mit zwei Werten) geht über die ganze Breite
    const ungerade = kacheln.length % 2 === 1;
    wurzel.append(h('div', { class: 'eb-kacheln' }, kacheln.map((baue, i) => baue(ungerade && i === 0))));
  }
  const stufen = karteStufen(e, kx);
  if (stufen) wurzel.append(stufen);
  const gea = karteGea(e, kx);
  if (gea) wurzel.append(gea);
  const sp = e.speicher_potenzial && typeof e.speicher_potenzial === 'object' ? e.speicher_potenzial : null;
  if (sp) wurzel.append(karteSpeicher(sp, e, kx));
  speicherKarte.set(anlageId, !!sp);
  const meilensteine = bereichMeilensteine(e, kx);
  if (meilensteine) wurzel.append(meilensteine);

  // Fokus auf einem Knopf, der ein Blatt öffnet, übersteht das Neuzeichnen (alle 10 Minuten)
  const aktiv = document.activeElement;
  const fokusArt = container.contains(aktiv) ? aktiv.closest('[data-eb-blatt]')?.dataset.ebBlatt : null;
  container.replaceChildren(wurzel);
  if (fokusArt) knopfImFeed(kx, fokusArt)?.focus({ preventScroll: true });
}

/** Nach dem Speichern der Einstellungen: Vergleich oder Angebote geändert → Einblicke frisch holen, damit
    der Server Vergleich, Hebel und Angebote nach der neuen Wahl filtert (VERTRAG-GEMEINSCHAFT.md 6.3). */
async function nachEinstellungen(container, neu, alt, optionen) {
  if (!neu || !alt || (!!neu.vergleich === !!alt.vergleich && !!neu.angebote === !!alt.angebote)) return;
  const id = optionen.anlage?.id;
  const vorher = gezeichnet.get(container);
  if (!id || typeof optionen.api !== 'function' || !vorher) return;
  try {
    const frisch = await optionen.api(`/api/anlagen/${encodeURIComponent(id)}/einblicke`);
    // nur, wenn inzwischen nichts anderes gezeichnet wurde (Anlagenwechsel, Abmelden)
    if (frisch && container.isConnected && gezeichnet.get(container) === vorher) zeichneEinblicke(container, frisch, optionen);
  } catch { /* der nächste Abruf der App bringt den neuen Stand */ }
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

  // Gemeinschaft: „Damit wäre 2026 Gold in der Unabhängigkeit erreichbar gewesen, geschätzt.“ unter dem Potenzial, mit der Marke
  // der Stufe aus dem Speicher-Hebel der Unabhängigkeit (gleiche Schätzung wie im Stufen-Detail)
  let stufenZeile = null;
  if (sp.stufen_zeile) {
    const u = (Array.isArray(e.stufen?.kategorien) ? e.stufen.kategorien : []).find((k) => k && k.schluessel === 'unabhaengigkeit');
    const ziel = (Array.isArray(u?.hebel) ? u.hebel : []).find((x) => x && x.art === 'speicher')?.stufe;
    const marke = stufenPlatz(ziel) ? dekorativ(stufenMarke(ziel, stufenPlatz(ziel))) : null;   // der Satz nennt die Stufe
    stufenZeile = h('p', { class: `eb-speicher-stufe ${stufenKlasse(ziel, false)}` }, marke, h('span', { text: satz(sp.stufen_zeile) }));
  }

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
    stufenZeile,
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

// ----------------------------------------------------------------------- Gemeinsame Helfer (Gemeinschaft)

/** ISO-Datum heute in 12 Monaten: bis dahin bleibt ein Angebot nach „Nicht mehr zeigen“ ausgeblendet. */
function inZwoelfMonaten() {
  const [j, m, t] = heuteWien().split('-').map(Number);
  return new Date(Date.UTC(j + 1, m - 1, t)).toISOString().slice(0, 10);
}
/** Merker mit ISO-Datum, das noch nicht erreicht ist (ausgeblendet). */
function ausgeblendet(schluessel) {
  const bis = merkerLesen(schluessel);
  return istIsoDatum(bis) && bis > heuteWien();
}

/** Marke neben einem Text, der die Stufe schon nennt: nicht doppelt vorlesen. */
function dekorativ(marke) {
  marke.setAttribute('aria-hidden', 'true');
  return marke;
}

/** Wert-Text vom Server („62,6 %“, „1,8 Sonnenjahre“) → [Zahl, Einheit] für die Messwert-Darstellung. */
function wertTeile(text) {
  const t = String(text || '').trim();
  const m = /^(.*\d)[\s\u00A0]+(\D.*)$/.exec(t);
  return m ? [m[1], m[2]] : [t, ''];
}

/** Sekundärer Knopf als Link (Beratung, Nachbarstrom); extern → neues Fenster. Optional mit Unterzeile. */
function linkKnopf(text, href, { extern = false, unterzeile = '' } = {}) {
  const a = h('a', {
    class: `knopf knopf-zweit eb-aktion${unterzeile ? ' eb-aktion-zwei' : ''}`, href,
    target: extern ? '_blank' : null, rel: extern ? 'noopener' : null,
  },
  h('span', { class: 'eb-aktion-text', text }),
  unterzeile ? h('span', { class: 'eb-aktion-unter', text: unterzeile }) : null,
  extern ? h('span', { class: 'eb-sr', text: ' (öffnet eine neue Seite)' }) : null);
  a.addEventListener('click', () => tippen());
  return a;
}

/** „Beratung anfragen“ mit dem vorbefüllten Text vom Server (E-Mail, sonst Telefon oder Website). */
function beratungKnopf(kx, thema, anliegen, unterzeile = '') {
  const ziel = beratungsZiel(kx.kontakt, kx.anlage, null, { thema, anliegen });
  return ziel ? linkKnopf('Beratung anfragen', ziel.href, { extern: ziel.art === 'web', unterzeile }) : null;
}

/** Adresse für „Nachbarstrom ansehen“: der Link des Nachbarstrom-Tipps, sonst die Website von FIX PV
    (der Hebel selbst trägt keine Adresse). */
function nachbarstromAdresse(kx) {
  const tipp = (Array.isArray(kx.e?.tipps) ? kx.e.tipps : []).find((t) => t && t.art === 'nachbarstrom' && t.link);
  const link = tipp ? sichererLink(tipp.link) : null;
  if (link && link.href.startsWith('https:')) return link.href;
  return webAdresse(kx.kontakt?.web);
}

const FOKUSSIERBAR = 'button:not([disabled]), a[href], summary, input:not([disabled])';
/** Erstes (bzw. letztes) sichtbares Bedienelement ab `el` in Richtung `vor`. */
function naechstesBedienelement(el, vor) {
  for (let x = el; x; x = vor ? x.nextElementSibling : x.previousElementSibling) {
    const alle = [...x.querySelectorAll(FOKUSSIERBAR)].filter((y) => y.getClientRects().length);
    if (alle.length) return vor ? alle[0] : alle[alle.length - 1];
  }
  return null;
}

/** Karte ruhig ausblenden (Höhe auf null), Fokus zur nächsten Karte, Ansage für Bildschirmleser. */
function karteEntfernen(karte, ansage) {
  const hatteFokus = karte.contains(document.activeElement);
  const fertig = () => {
    const ziel = hatteFokus ? (naechstesBedienelement(karte.nextElementSibling, true)
      || naechstesBedienelement(karte.previousElementSibling, false)) : null;
    karte.remove();
    ziel?.focus();
    if (ansage) ansagen(ansage);
  };
  if (reduzierteBewegung() || typeof karte.animate !== 'function') { fertig(); return; }
  karte.classList.add('eb-geht');
  const hoehe = karte.offsetHeight;
  const ani = karte.animate([
    { opacity: 1, height: `${hoehe}px` },
    { opacity: 0, height: `${hoehe}px`, offset: 0.4 },
    { opacity: 0, height: '0px', paddingTop: '0px', paddingBottom: '0px', borderTopWidth: '0px', borderBottomWidth: '0px' },
  ], { duration: 360, easing: 'cubic-bezier(.2, .8, .2, 1)' });
  ani.onfinish = fertig;
  ani.oncancel = fertig;
}

// ----------------------------------------------------------------------- Stufen (VERTRAG-GEMEINSCHAFT.md 8.2)

/** Stufenwort samt Marke; ohne Stufe „Noch keine Stufe“ mit leerer Marke. */
function stufenRang(stufe, nummer, vorlaeufig, klasse) {
  const platz = stufenPlatz(stufe);
  const vorl = !!vorlaeufig && platz > 0;
  // Das Wort ist für die Augen; vorgelesen wird die Marke („Stufe Gold, 3 von 5“), sonst doppelt
  return h('span', { class: klasse },
    h('span', {
      class: `eb-stufe-wort${platz ? '' : ' eb-stufe-ohne'}`, 'aria-hidden': 'true',
      text: platz ? `${stufenName(stufe)}${vorl ? ', vorläufig' : ''}` : 'Noch keine Stufe',
    }),
    stufenMarke(platz ? stufe : null, nummer, { vorlaeufig: vorl }));
}
/** Klassen für den Stufenton (--eb-ton) einer Zeile. */
const stufenKlasse = (stufe, vorlaeufig) => {
  const platz = stufenPlatz(stufe);
  return `stufe-${platz ? stufe : 'keine'}${vorlaeufig && platz ? ' eb-vorlaeufig' : ''}`;
};

/** Skala: sechs gleiche Abschnitte (unter Bronze … Diamant), Teilstriche an den fünf Schwellen, Wertpunkt
    bei skala_position / 6. Im Detail stehen die Schwellen unter den Teilstrichen. */
function stufenSkala(position, { schwellen = null } = {}) {
  const anteil = klemme(position, 0, 6) / 6;
  const striche = [1, 2, 3, 4, 5].map((i) => {
    const strich = h('span', { class: 'eb-skala-strich' });
    strich.setAttribute('style', `--i: ${i}`);
    return strich;
  });
  const skala = h('span', { class: 'eb-skala', 'aria-hidden': 'true' }, striche, h('span', { class: 'eb-skala-punkt' }));
  skala.setAttribute('style', `--anteil: ${anteil.toFixed(4)}`);
  if (!Array.isArray(schwellen) || schwellen.length !== 5 || !schwellen.every(istZahl)) return skala;
  const marken = schwellen.map((w, i) => {
    const el = h('span', { class: 'eb-skala-zahl', text: kurz(w) });
    el.setAttribute('style', `--i: ${i + 1}`);
    return el;
  });
  return h('span', { class: 'eb-skala-mit-zahlen', 'aria-hidden': 'true' }, skala, h('span', { class: 'eb-skala-zahlen' }, marken));
}

/** Stärkste Kategorie (Höhepunkt der Stufen-Karte): höchste Stufe, bestätigt vor vorläufig, bei Gleichstand
    die Reihenfolge des Servers (wie das Teilbild der Story); ganz ohne Stufe die, die Bronze am nächsten ist. */
function staerksteKategorie(kategorien) {
  const gewicht = (k) => {
    const platz = stufenPlatz(k.stufe);
    if (platz) return 100 + platz * 2 + (k.vorlaeufig ? 0 : 1);
    return istZahl(k.skala_position) ? klemme(k.skala_position, 0, 6) : -1;
  };
  return kategorien.reduce((beste, k) => (gewicht(k) > gewicht(beste) ? k : beste));
}

/** Stufen-Karte (8.6): Augenbraue mit Zeitraum, die stärkste Kategorie als Höhepunkt (Antippen öffnet ihr
    Detail), darunter „Alle Stufen“ (Blatt mit allen Kategorien) und „Freunde“ (Blatt mit den Freunden). */
function karteStufen(e, kx) {
  const kategorien = (Array.isArray(e.stufen?.kategorien) ? e.stufen.kategorien : [])
    .filter((k) => k && typeof k.schluessel === 'string' && k.name);
  if (!kategorien.length) return null;
  const k = staerksteKategorie(kategorien);
  const titelId = neueId('stufen');
  const zeile = stufenZeile(k, kx, { kurz: true });
  stufeMerken(k, kx, zeile);

  const alle = h('button', { type: 'button', class: 'eb-weiter', 'aria-haspopup': 'dialog', 'data-eb-blatt': 'stufen' },
    h('span', { class: 'eb-weiter-text', text: 'Alle Stufen' }), ikon('rechts', 'eb-weiter-pfeil'));
  alle.addEventListener('click', () => { tippen(); alleStufenBlatt(kategorien, kx, alle); });

  return h('section', { class: 'eb-karte eb-stufen-karte eb-stufen-kurz', 'aria-labelledby': titelId },
    h('h3', { id: titelId, class: 'eb-augenbraue' }, 'Ihre Stufen',
      k.zeitraum_text ? h('span', { class: 'eb-zusatz' },
        h('span', { class: 'eb-zusatz-punkt', 'aria-hidden': 'true', text: `${NBSP}· ` }),
        h('span', { class: 'eb-sr', text: ', ' }),
        String(k.zeitraum_text)) : null),
    zeile,
    h('div', { class: 'eb-weiter-zeile' }, alle, freundeKnopf(kx)));
}

/** Knopf „Freunde 4“ bzw. „Freunde einladen“: erscheint, sobald /api/freunde geantwortet hat (nicht bei 403
    oder Fehler); öffnet das Blatt „Freunde“ aus freunde.js. */
function freundeKnopf(kx) {
  if (typeof kx.api !== 'function') return null;
  const text = h('span', { class: 'eb-weiter-text', text: 'Freunde' });
  const anzahl = h('span', { class: 'eb-weiter-zahl' });
  const knopf = h('button', {
    type: 'button', class: 'eb-weiter', 'aria-haspopup': 'dialog', 'data-eb-blatt': 'freunde', hidden: true,
  }, text, h('span', { class: 'eb-sr', text: ', ' }), anzahl, ikon('rechts', 'eb-weiter-pfeil'));
  kx.aufraeumen(freundeBeobachten((stand) => {
    knopf.hidden = !stand.verfuegbar || stand.anzahl === null;
    if (stand.anzahl === null) return;
    text.textContent = stand.anzahl > 0 ? 'Freunde' : 'Freunde einladen';
    anzahl.textContent = stand.anzahl > 0 ? zahl(stand.anzahl) : '';
  }, { api: kx.api }));
  knopf.addEventListener('click', () => {
    tippen();
    const { anlage, kontakt, api, anlagen } = kx;
    freundeBlattOeffnen(() => knopfImFeed(kx, 'freunde', knopf), {
      api, anlagen: Array.isArray(anlagen) ? anlagen : [],
      beiEinstellungen: (neu, alt) => nachEinstellungen(kx.container, neu, alt, { anlage, kontakt, api, anlagen }),
    });
  });
  return knopf;
}

/** Blatt „Alle Stufen“: eine Zeile je Kategorie wie bisher (Wort, Marke, Wert, Band, Skala, Fortschritt);
    jede Zeile öffnet das Detail darüber, Schließen kehrt zur Zeile zurück. */
function alleStufenBlatt(kategorien, kx, ausloeser) {
  const b = blattMerken(kx, neuesBlatt({ titel: 'Alle Stufen', augenbraue: 'Ihre Stufen', klasse: 'eb-stufen-alle eb-blatt-hoch' }));
  const liste = h('ul', { class: 'eb-stufen', role: 'list' });
  b.inhalt.append(liste);
  for (const k of kategorien) {
    const zeile = stufenZeile(k, kx);
    liste.append(h('li', { class: 'eb-stufen-eintrag' }, zeile));
    stufeMerken(k, kx, zeile);
  }
  b.oeffne(() => knopfImFeed(kx, 'stufen', ausloeser));
}

/** Zeile [K 5.4]: Kategorie mit Stufenwort und Marke; Wert mit Band; Skala; Fortschritt und Zustand.
    Der Name des Knopfs entsteht aus dem Inhalt (sichtbarer Text plus versteckte Satzzeichen), in der
    Reihenfolge von [K 5.7]: „Unabhängigkeit: Gold, Stufe 3 von 5, 62,6 %. Noch 7,4 Prozentpunkte bis
    Platin. Top 20 % aller Anlagen.“ Das Band steht dafür im DOM zuletzt und per Raster neben dem Wert.
    `kurz` (Höhepunkt der Stufen-Karte): ohne Skala und Zustand, der Zeitraum steht in der Augenbraue. */
function stufenZeile(k, kx, { kurz = false } = {}) {
  const platz = stufenPlatz(k.stufe);
  const vorl = !!k.vorlaeufig && platz > 0;
  const band = Array.isArray(k.vergleich) && k.vergleich[0]?.text ? String(k.vergleich[0].text) : '';
  const [zahlText, einheit] = k.wert_text ? wertTeile(k.wert_text) : ['', ''];
  const sr = (text) => h('span', { class: 'eb-sr', text });
  const ende = (text) => (/[.?]$/.test(text) ? '' : '.');
  const marke = stufenMarke(platz ? k.stufe : null, k.stufe_nummer, { vorlaeufig: vorl });
  marke.setAttribute('aria-hidden', 'true');          // vorgelesen wird „Gold, Stufe 3 von 5“
  const texte = (kurz ? [k.fortschritt_text] : [k.fortschritt_text, k.zustand_text]).filter(Boolean).map((x) => satz(x));
  const zeitraum = !kurz && k.zeitraum_text;
  const knopf = h('button', {
    type: 'button', class: `eb-stufe ${stufenKlasse(k.stufe, k.vorlaeufig)}${kurz ? ' eb-stufe-kurz' : ''}`, 'aria-haspopup': 'dialog',
    'data-kategorie': k.schluessel,
  },
  h('span', { class: 'eb-stufe-kopf' },
    h('span', { class: 'eb-stufe-name' }, k.name, sr(': ')),
    h('span', { class: 'eb-stufe-rang' },
      h('span', {
        class: `eb-stufe-wort${platz ? '' : ' eb-stufe-ohne'}`,
        text: platz ? `${stufenName(k.stufe)}${vorl ? ', vorläufig' : ''}` : 'Noch keine Stufe',
      }),
      platz ? sr(`, Stufe ${platz} von 5`) : null,
      marke)),
  // Zeitraum direkt am Wert („Letzte 12 Monate“, „Winter 2025/26“): die Story rechnet im Kalenderjahr
  zahlText ? h('span', { class: 'eb-stufe-wert' }, sr(', '), messwert(zahlText, einheit),
    zeitraum ? [sr(', '), h('span', { class: 'eb-stufe-zeitraum', text: String(k.zeitraum_text) })] : null,
    sr('. ')) : sr('. '),
  !kurz && istZahl(k.skala_position) ? stufenSkala(k.skala_position) : null,
  texte.length ? h('span', { class: 'eb-stufe-texte' },
    texte.map((x) => h('span', { class: 'eb-stufe-text' }, x, sr(`${ende(x)} `)))) : null,
  band ? h('span', { class: 'eb-stufe-band' }, fest(band), sr('.')) : null);
  knopf.addEventListener('click', () => { tippen(); stufenDetail(k, kx, knopf); });
  return knopf;
}

/** Lichtschweif, wenn die Stufe seit dem letzten Besuch gestiegen ist (einmal, beim Sichtbarwerden).
    Beim ersten Besuch, bei gleicher oder gesunkener Stufe und bei reduzierter Bewegung: still merken. */
function stufeMerken(k, kx, zeile) {
  const schluessel = `fixpv.stufe.${kx.anlageId}.${k.schluessel}`;
  const jetzt = stufenPlatz(k.stufe) ? k.stufe : 'keine';
  const alt = merkerLesen(schluessel);
  if (alt === jetzt) return;
  if (alt === null || reduzierteBewegung() || stufenPlatz(jetzt) <= stufenPlatz(alt)) {
    merkerSchreiben(schluessel, jetzt);
    return;
  }
  wennSichtbar(zeile, 0.6, () => {
    merkerSchreiben(schluessel, jetzt);
    zeile.querySelector('.eb-stufe-rang')?.classList.add('eb-schweif');
  }, kx.aufraeumen);
}

const HEBEL_NAMEN = { verhalten: 'Tipp', speicher: 'Stromspeicher', smartassistant: 'Huawei SmartAssistant', nachbarstrom: 'Nachbarstrom' };
const HEBEL_THEMEN = { speicher: 'Speicher-Beratung', smartassistant: 'SmartAssistant-Beratung' };

/** Detail einer Kategorie als Blatt von unten: Wert und Stufe groß, Verlauf, Vergleich, Was Sie
    weiterbringt (höchstens zwei Hebel), So wird gerechnet. Fokus und Tastatur wie bei den Meilensteinen. */
function stufenDetail(k, kx, ausloeser) {
  const b = blattMerken(kx, neuesBlatt({ titel: k.name, augenbraue: 'Stufen', klasse: `eb-stufen-blatt ${stufenKlasse(k.stufe, k.vorlaeufig)}` }));
  const abschnitt = (titel, ...inhalt) => {
    const id = neueId('abschnitt');
    return h('section', { class: 'eb-sd-abschnitt', 'aria-labelledby': id }, h('h3', { id, class: 'eb-sd-titel', text: titel }), ...inhalt);
  };
  const teile = [];
  if (k.untertitel) teile.push(h('p', { class: 'eb-sd-unter', text: satz(k.untertitel) }));

  // Wert und Stufe groß, darunter Zeitraum, Skala mit Schwellen und die Sätze
  const [zahlText, einheit] = k.wert_text ? wertTeile(k.wert_text) : ['', ''];
  const kopf = h('div', { class: 'eb-sd-kopf' },
    zahlText ? h('p', { class: 'eb-sd-wert' }, messwert(zahlText, einheit)) : null,
    stufenRang(k.stufe, k.stufe_nummer, k.vorlaeufig, 'eb-sd-rang'));
  const block = h('div', { class: 'eb-sd-stand' }, kopf,
    k.zeitraum_text ? h('p', { class: 'eb-sd-zeitraum', text: k.zeitraum_text }) : null,
    istZahl(k.skala_position) ? stufenSkala(k.skala_position, { schwellen: k.skala }) : null,
    [k.fortschritt_text, k.zustand_text, k.zusatz_text].filter(Boolean).map((t) => h('p', { class: 'eb-sd-satz', text: satz(t) })));
  teile.push(block);

  // Verlauf: abgeschlossene Jahre bzw. Saisons, neueste zuerst
  const verlauf = (Array.isArray(k.verlauf) ? k.verlauf : []).filter((v) => v && v.zeitraum_text);
  if (verlauf.length) {
    teile.push(abschnitt('Verlauf', h('ul', { class: 'eb-sd-verlauf', role: 'list' }, verlauf.map((v) => h('li', {
      class: `eb-sd-jahr ${stufenKlasse(v.stufe, false)}`,
    },
    h('span', { class: 'eb-sd-jahr-zeit', text: v.zeitraum_text }),
    stufenRang(v.stufe, stufenPlatz(v.stufe), false, 'eb-sd-jahr-rang'),
    h('span', { class: 'eb-sd-jahr-wert', text: v.wert_text ? fest(v.wert_text) : '' }))))));
  }

  // Vergleich: [0] Gruppe der Übersicht, [1] alle Anlagen; Umschalter nur mit zwei Gruppen
  const baender = (Array.isArray(k.vergleich) ? k.vergleich : []).filter((v) => v && typeof v === 'object').slice(0, 2);
  if (baender.length) {
    const anzeige = h('div', { class: 'eb-sd-vergleich' });
    const zeige = (v) => {
      const { knopf: iKnopf, panel } = erklaerung('Vergleich', { text: satz(v.erklaerung || '') });
      const haupt = v.text || v.median_text || '';
      // natives replaceChildren() schreibt null als Text, daher vorher filtern
      anzeige.replaceChildren(...[
        h('div', { class: 'eb-sd-band-zeile' },
          h('p', { class: v.text ? 'eb-sd-band' : 'eb-sd-satz', text: fest(haupt) }),
          v.erklaerung ? iKnopf : null),
        v.text && v.median_text ? h('p', { class: 'eb-sd-satz', text: fest(v.median_text) }) : null,
        v.erklaerung ? panel : null,
      ].filter(Boolean));
    };
    let umschalter = null;
    if (baender.length === 2) {
      const knoepfe = baender.map((v, i) => {
        const knopf = h('button', {
          type: 'button', class: 'eb-umschalter-knopf', 'aria-pressed': String(i === 0),
          text: v.gruppe === 'alle' ? 'Alle Anlagen' : 'Ähnliche Anlagen',
        });
        knopf.addEventListener('click', () => {
          knoepfe.forEach((x) => x.setAttribute('aria-pressed', String(x === knopf)));
          zeige(v);
          tippen();
        });
        return knopf;
      });
      umschalter = h('div', { class: 'eb-umschalter', role: 'group', 'aria-label': 'Vergleichsgruppe' }, knoepfe);
    }
    zeige(baender[0]);
    teile.push(abschnitt('Vergleich', umschalter, anzeige));
  } else if (k.vergleich_hinweis) {
    teile.push(abschnitt('Vergleich', h('p', { class: 'eb-sd-satz', text: satz(k.vergleich_hinweis) })));
  }

  // Was Sie weiterbringt: erst Verhalten, dann höchstens ein Produkt (Reihenfolge vom Server)
  const hebel = (Array.isArray(k.hebel) ? k.hebel : [])
    .filter((x) => x && x.text && !(x.produkt && ausgeblendet(`fixpv.hebel.${kx.anlageId}.${x.art}`)))
    .slice(0, 2);
  if (hebel.length) {
    const bereich = abschnitt('Was Sie weiterbringt', hebel.map((x) => hebelBlock(x, kx, b)));
    bereich.classList.add('eb-sd-hebel');
    teile.push(bereich);
  }

  if (k.erklaerung) teile.push(abschnitt('So wird gerechnet', h('p', { class: 'eb-sd-satz', text: satz(k.erklaerung) })));

  b.inhalt.append(...teile);
  // Fokus nach dem Schließen zurück auf die Zeile (im Blatt „Alle Stufen“ oder auf der Karte, auch wenn die
  // Einblicke inzwischen neu gezeichnet wurden), sonst auf „Alle Stufen“
  b.oeffne(() => {
    if (ausloeser.isConnected) return ausloeser;
    const auswahl = `.eb-stufe[data-kategorie="${CSS.escape(k.schluessel)}"]`;
    return document.querySelector(`dialog.eb-stufen-alle[open] ${auswahl}`) || kx.container.querySelector(auswahl)
      || knopfImFeed(kx, 'stufen');
  });
}

/** Ein Hebel: Satz, „i“ mit den Annahmen, Aktion (sekundär) und bei Produkten „Nicht mehr zeigen“. */
function hebelBlock(x, kx, b) {
  const block = h('div', { class: `eb-hebel eb-hebel-${x.art}` });
  const zeile = h('div', { class: 'eb-hebel-zeile' }, h('p', { class: 'eb-hebel-text', text: satz(x.text) }));
  let panel = null;
  if (x.annahmen) {
    const erk = erklaerung(HEBEL_NAMEN[x.art] || 'Schätzung', { text: satz(x.annahmen) });
    zeile.append(erk.knopf);
    panel = erk.panel;
  }
  let aktion = null;
  if (x.aktion === 'beratung') aktion = beratungKnopf(kx, HEBEL_THEMEN[x.art] || 'Beratung', x.beratung_text);
  else if (x.aktion === 'nachbarstrom') {
    const url = nachbarstromAdresse(kx);
    aktion = url ? linkKnopf('Nachbarstrom ansehen', url, { extern: true }) : null;
  } else if (x.aktion === 'wallbox') {
    aktion = h('a', { class: 'knopf knopf-zweit eb-aktion', href: '#wallbox' }, h('span', { class: 'eb-aktion-text', text: 'Zur Wallbox' }));
    aktion.addEventListener('click', () => { tippen(); b.fokusNach(null); b.schliessen(); });
  }
  const nichtMehr = x.produkt ? h('button', { type: 'button', class: 'eb-nicht-mehr', text: 'Nicht mehr zeigen' }) : null;
  nichtMehr?.addEventListener('click', () => {
    merkerSchreiben(`fixpv.hebel.${kx.anlageId}.${x.art}`, inZwoelfMonaten());
    tippen();
    const bereich = block.closest('.eb-sd-hebel');
    const ziel = naechstesBedienelement(block.nextElementSibling, true)
      || naechstesBedienelement(bereich?.nextElementSibling, true) || b.dlg.querySelector('.eb-blatt-fertig:not([hidden])');
    block.remove();
    if (bereich && !bereich.querySelector('.eb-hebel')) bereich.remove();
    ziel?.focus();
    ansagen('Für 12 Monate ausgeblendet.');
  });
  block.append(...[zeile, panel, aktion || nichtMehr ? h('div', { class: 'eb-aktionen' }, aktion, nichtMehr) : null].filter(Boolean));
  return block;
}

// ----------------------------------------------------------------------- GEA: Gemeinsam im Haus (7.4)

/** kWh ohne Nachkommastellen ab 100, darunter mit einer. */
const kwhZahl = (w) => zahl(w, Math.abs(w) < 100 ? 1 : 0);

/** Kurze GEA-Karte (8.6): Heldenzahl mit der Zeile „Im Haus genutzt 2026“ daneben und die Quelle;
    „Details“ (die ganze Karte) öffnet das Blatt mit Hausname, allen Zeilen, Wohnungen und „Gut zu wissen“. */
function karteGea(e, kx) {
  const g = e.gea;
  const s0 = g?.summe;
  if (!g || typeof g !== 'object' || !g.gea || !s0 || !istZahl(s0.im_haus_genutzt_kwh)) return null;
  const titelId = neueId('gea');
  const details = h('button', { type: 'button', class: 'eb-weiter', 'aria-haspopup': 'dialog', 'data-eb-blatt': 'gea' },
    h('span', { class: 'eb-weiter-text', text: 'Details' }), ikon('rechts', 'eb-weiter-pfeil'));
  details.addEventListener('click', () => { tippen(); geaBlatt(g, kx, details); });
  // Der Knopf steht im DOM zuletzt (Lesereihenfolge), sichtbar rechts neben der Augenbraue (CSS)
  return h('section', { class: 'eb-karte eb-gea eb-gea-kurz eb-auftakt', 'aria-labelledby': titelId },
    h('h3', { id: titelId, class: 'eb-augenbraue', text: 'Gemeinsam im Haus' }),
    geaHeld(g, s0, 'eb-gea-held-kurz'),
    g.fusszeile ? h('p', { class: 'eb-fussnote eb-gea-fuss', text: satz(g.fusszeile) }) : null,
    details);
}

const wohnungenText = (n) => (n === 1 ? '1 Wohnung nimmt teil.' : `${zahl(n)} Wohnungen nehmen teil.`);

/** „5 706 kWh“ mit „Im Haus genutzt 2026“ (in der Karte daneben, im Blatt darunter). */
function geaHeld(g, s0, klasse) {
  const jahr = Number.isInteger(g.jahr) ? g.jahr : Number(String(s0.von || '').slice(0, 4)) || '';
  return h('div', { class: `eb-gea-kopf ${klasse}` },
    h('p', { class: 'eb-gea-held' },
      h('span', { 'aria-hidden': 'true' }, messwert(kwhZahl(s0.im_haus_genutzt_kwh), 'kWh')),
      h('span', { class: 'eb-sr', text: `${kwhZahl(s0.im_haus_genutzt_kwh)} kWh` })),
    h('p', { class: 'eb-gea-held-unter', text: jahr ? `Im Haus genutzt ${jahr}` : 'Im Haus genutzt' }));
}

/** Blatt „Gemeinsam im Haus“: alles der bisherigen Karte (Zeilen, Wohnungen, Gut zu wissen, Quelle). */
function geaBlatt(g, kx, ausloeser) {
  const s0 = g.summe;
  const n = Math.max(0, Math.round(Number(g.gea.wohnungen) || 0));
  const b = blattMerken(kx, neuesBlatt({
    titel: String(g.gea.name || '').trim() || 'Gemeinsam im Haus', augenbraue: 'Gemeinsam im Haus', klasse: 'eb-gea-blatt eb-gea',
  }));

  const zeilen = [];
  const zeile = (label, wert, geschaetzt = false) => zeilen.push(h('div', { class: 'eb-gea-zeile' },
    h('dt', {}, label, geschaetzt ? h('span', { class: 'eb-zusatz eb-gea-geschaetzt' },
      h('span', { 'aria-hidden': 'true', text: `${NBSP}· ` }), h('span', { class: 'eb-sr', text: ', ' }), 'geschätzt') : null),
    h('dd', { text: wert })));
  if (istZahl(s0.abgegeben_kwh)) zeile('Von der Anlage abgegeben', `${kwhZahl(s0.abgegeben_kwh)}${NBSP}kWh`, !!s0.abgegeben_geschaetzt);
  if (istZahl(s0.ins_netz_kwh)) zeile('Ins Netz eingespeist', `${kwhZahl(s0.ins_netz_kwh)}${NBSP}kWh`);
  if (istZahl(s0.genutzt_prozent)) zeile('Im Haus genutzt, in % der Abgabe', `${zahl(s0.genutzt_prozent, 1)}${NBSP}%`);
  if (n >= 3 && istZahl(s0.deckung_prozent)) zeile('Bedarf der Wohnungen aus der Anlage gedeckt', `${zahl(s0.deckung_prozent, 1)}${NBSP}%`);

  const fakten = (Array.isArray(g.fakten) ? g.fakten : []).filter((f) => f && f.text);
  let details = null;
  if (fakten.length) {
    details = h('details', { class: 'eb-gea-details' },
      h('summary', { class: 'eb-gea-summary' }, h('span', { text: 'Gut zu wissen' }), ikon('runter')),
      h('ul', { class: 'eb-gea-fakten', role: 'list' }, fakten.map((f) => {
        const link = sichererLink(f.url);
        const quelle = f.quelle ? `Quelle: ${f.quelle}` : '';
        return h('li', { class: 'eb-gea-fakt' },
          h('p', { class: 'eb-gea-fakt-text', text: satz(f.text) }),
          quelle ? h('p', { class: 'eb-gea-quelle' },
            link && link.href.startsWith('https:')
              ? h('a', { href: link.href, target: '_blank', rel: 'noopener' }, quelle, h('span', { class: 'eb-sr', text: ' (öffnet eine neue Seite)' }))
              : quelle) : null);
      })));
    details.addEventListener('toggle', () => tippen());
  }

  b.inhalt.append(...[
    geaHeld(g, s0, 'eb-gea-held-gross'),
    zeilen.length ? h('dl', { class: 'eb-gea-zeilen' }, zeilen) : null,
    n >= 1 ? h('p', { class: 'eb-gea-wohnungen', text: wohnungenText(n) }) : null,
    details,
    g.fusszeile ? h('p', { class: 'eb-fussnote eb-gea-fuss', text: satz(g.fusszeile) }) : null,
  ].filter(Boolean));
  b.oeffne(() => knopfImFeed(kx, 'gea', ausloeser));
}

// ----------------------------------------------------------------------- Huawei SmartAssistant (7.3, 8.6)

const WARMWASSER = [['strom', 'Mit Strom'], ['waermepumpe', 'Mit Wärmepumpe'], ['anders', 'Anders']];
const EMMA_SATZ = 'Der Huawei SmartAssistant (ehemals EMMA) ist der Energiemanager von Huawei.';

/** Gespeicherte Antwort auf die Warmwasser-Frage (nur bei „heizstab“), sonst null. */
function warmwasserAntwort(sa, kx) {
  if (sa.art !== 'heizstab') return null;
  const w = merkerLesen(`fixpv.warmwasser.${kx.anlageId}`);
  return WARMWASSER.some(([x]) => x === w) ? w : null;
}
/** Zeilen je nach Antwort: „Mit Wärmepumpe“ die Zeilen dafür (ohne Zahl), sonst die allgemeinen. */
function saZeilen(sa, antwort) {
  const wp = antwort === 'waermepumpe' && Array.isArray(sa.zeilen_waermepumpe) && sa.zeilen_waermepumpe.length;
  return (wp ? sa.zeilen_waermepumpe : Array.isArray(sa.zeilen) ? sa.zeilen : []).filter(Boolean);
}
/** Spanne „710–1 060“ (sichtbar) und „710 bis 1 060 kWh“ (vorgelesen), ohne Zahlen null. */
function saSpanne(sa) {
  if (!istZahl(sa.von_kwh) || !istZahl(sa.bis_kwh)) return null;
  const von = zahl(sa.von_kwh, 0);
  const bis = zahl(sa.bis_kwh, 0);
  return von === bis ? { sicht: von, sr: `${von} kWh` } : { sicht: `${von}–${bis}`, sr: `${von} bis ${bis} kWh` };
}

/** SmartAssistant im Feed (8.6). Ohne Gerät („heizstab“, „ohne_zahl“): kurze Karte gleich nach dem Vorteil
    mit dem Titel vom Server, bei „heizstab“ der Spanne als Heldenzahl, sonst der ersten Zeile; „Mehr
    erfahren“ (die ganze Karte) öffnet das Blatt mit allem Weiteren. Mit Gerät („vorhanden“): eine schlanke
    Zeile „Huawei SmartAssistant · Aktiv“, die das Blatt mit den zwei Sätzen vom Server öffnet. */
function karteSmartAssistant(e, kx) {
  const sa = e.smartassistant;
  if (!sa || typeof sa !== 'object' || !sa.titel) return null;
  const merker = `fixpv.angebot.smartassistant.${kx.anlageId}`;
  if (ausgeblendet(merker)) return null;
  const art = sa.art === 'heizstab' ? 'heizstab' : sa.art === 'vorhanden' ? 'vorhanden' : 'ohne-zahl';
  const ctx = { sa, art, merker, karte: null, kurz: null };

  if (art === 'vorhanden') {
    const knopf = h('button', { type: 'button', class: 'eb-sa-aktiv', 'aria-haspopup': 'dialog', 'data-eb-blatt': 'smartassistant' },
      h('span', { class: 'eb-sa-aktiv-name', text: 'Huawei SmartAssistant' }),
      h('span', { class: 'eb-sr', text: ', ' }),
      h('span', { class: 'eb-sa-aktiv-status' }, ikon('haken'), 'Aktiv'),
      ikon('rechts', 'eb-weiter-pfeil'));
    knopf.addEventListener('click', () => { tippen(); smartAssistantBlatt(ctx, kx, knopf); });
    ctx.karte = h('div', { class: 'eb-karte eb-sa eb-sa-vorhanden' }, knopf);
    return ctx.karte;
  }

  const titelId = neueId('sa');
  const satzId = neueId('sa-titel');
  ctx.kurz = h('div', { class: 'eb-sa-kurz' });
  const mehr = h('button', {
    type: 'button', class: 'eb-weiter', 'aria-haspopup': 'dialog', 'data-eb-blatt': 'smartassistant', 'aria-describedby': satzId,
  }, h('span', { class: 'eb-weiter-text', text: 'Mehr erfahren' }), ikon('rechts', 'eb-weiter-pfeil'));
  mehr.addEventListener('click', () => { tippen(); smartAssistantBlatt(ctx, kx, mehr); });
  // Der Knopf steht im DOM zuletzt (Lesereihenfolge), sichtbar rechts neben der Augenbraue (CSS)
  ctx.karte = h('section', { class: `eb-karte eb-sa eb-sa-teaser eb-sa-${art} eb-auftakt`, 'aria-labelledby': titelId },
    augenbraue(titelId, 'Huawei SmartAssistant'),
    h('p', { id: satzId, class: 'eb-karte-titel', text: sa.titel }),
    ctx.kurz,
    mehr);
  saKurzZeichnen(ctx.kurz, sa, art, kx);
  return ctx.karte;
}

/** Inhalt der kurzen Karte: die Spanne mit einer Zeile, was sie bedeutet (bei „Mit Wärmepumpe“ ohne Zahl),
    sonst die erste Zeile vom Server. */
function saKurzZeichnen(kurz, sa, art, kx) {
  const antwort = warmwasserAntwort(sa, kx);
  const spanne = art === 'heizstab' && antwort !== 'waermepumpe' ? saSpanne(sa) : null;
  if (spanne) {
    // Was die Zahl bedeutet, sagt der Titel darüber („Überschuss für Warmwasser nutzen“)
    kurz.replaceChildren(h('div', { class: 'eb-sa-kurz-held' },
      h('p', { class: 'eb-sa-spanne' },
        h('span', { 'aria-hidden': 'true' }, messwert(spanne.sicht, 'kWh')),
        h('span', { class: 'eb-sr', text: spanne.sr })),
      h('p', { class: 'eb-sa-bedeutung', text: 'im Jahr, geschätzt' })));
    return;
  }
  const erste = saZeilen(sa, antwort)[0];
  kurz.replaceChildren(...(erste ? [h('p', { class: 'eb-sa-satz', text: satz(erste) })] : []));
}

/** Blatt „Huawei SmartAssistant“ mit allem der bisherigen Karte: Spanne mit „geschätzt“ und „i“ (Annahmen),
    alle Zeilen, Warmwasser-Frage (die Antwort bleibt auf diesem Gerät), Euro erst nach „Mit Strom“,
    Förderung, „Beratung anfragen“, „Nicht mehr zeigen“ und der Satz zu EMMA. */
function smartAssistantBlatt(ctx, kx, ausloeser) {
  const { sa, art, merker } = ctx;
  const heizstab = art === 'heizstab';
  const b = blattMerken(kx, neuesBlatt({ titel: sa.titel, augenbraue: 'Huawei SmartAssistant', klasse: `eb-sa-blatt eb-sa-${art}` }));
  const wwSchluessel = `fixpv.warmwasser.${kx.anlageId}`;
  let antwort = warmwasserAntwort(sa, kx);

  // Spanne als Held mit „geschätzt“ und „i“ (nicht bei „Mit Wärmepumpe“: dafür gibt es keine Zahl)
  let held = null;
  const spanne = heizstab ? saSpanne(sa) : null;
  if (spanne) {
    const erk = sa.annahmen ? erklaerung('Huawei SmartAssistant', { text: satz(sa.annahmen) }) : null;
    held = h('div', { class: 'eb-sa-held' },
      h('div', { class: 'eb-sa-held-zeile' },
        h('p', { class: 'eb-sa-spanne' },
          h('span', { 'aria-hidden': 'true' }, messwert(spanne.sicht, 'kWh')),
          h('span', { class: 'eb-sr', text: `${spanne.sr}, geschätzt` })),
        erk ? erk.knopf : null),
      h('p', { class: 'eb-sa-label', 'aria-hidden': 'true', text: 'geschätzt' }),
      erk ? erk.panel : null);
  }
  const zeilenEl = h('div', { class: 'eb-sa-zeilen' });
  const euroEl = h('p', { class: 'eb-sa-euro', 'aria-live': 'polite' });
  const aktualisieren = () => {
    zeilenEl.replaceChildren(...saZeilen(sa, antwort).map((z) => h('p', { class: 'eb-sa-zeile', text: satz(z) })));
    if (held) held.hidden = antwort === 'waermepumpe';
    const euro = !heizstab ? '' : antwort === 'strom' ? sa.eur_zeile : antwort === null ? sa.eur_hinweis : '';
    euroEl.textContent = euro ? satz(euro) : '';
    euroEl.classList.toggle('eb-sa-hinweis', antwort === null);
  };

  let frage = null;
  if (heizstab) {
    const gruppe = neueId('warmwasser');
    frage = h('fieldset', { class: 'eb-frage' },
      h('legend', { class: 'eb-frage-titel', text: 'Wie wird Ihr Warmwasser heute erwärmt?' }),
      h('div', { class: 'eb-chips' }, WARMWASSER.map(([wert, text]) => {
        const eingabe = h('input', { type: 'radio', class: 'eb-chip-eingabe', name: gruppe, value: wert, checked: antwort === wert });
        eingabe.addEventListener('change', () => {
          if (!eingabe.checked) return;
          antwort = wert;
          merkerSchreiben(wwSchluessel, wert);
          tippen();
          aktualisieren();
          // Die kurze Karte zeigt bei „Mit Wärmepumpe“ statt der Zahl die erste Zeile
          const kurz = ctx.kurz?.isConnected ? ctx.kurz : kx.container.querySelector('.eb-sa-kurz');
          if (kurz) saKurzZeichnen(kurz, sa, art, kx);
        });
        return h('label', { class: 'eb-chip' }, eingabe, h('span', { class: 'eb-chip-text', text }));
      })),
      h('p', { class: 'eb-frage-hinweis', text: 'Ihre Antwort bleibt auf diesem Gerät.' }));
  }

  const beratung = beratungKnopf(kx, 'SmartAssistant-Beratung', sa.beratung_text, art === 'vorhanden' ? 'Weitere Geräte einbinden' : '');
  const nichtMehr = h('button', { type: 'button', class: 'eb-nicht-mehr', text: 'Nicht mehr zeigen' });
  nichtMehr.addEventListener('click', () => {
    merkerSchreiben(merker, inZwoelfMonaten());
    tippen();
    // Blatt zu, Fokus zur nächsten Karte, Karte ruhig ausblenden
    const karte = ctx.karte?.isConnected ? ctx.karte : kx.container.querySelector('.eb-sa');
    const ziel = karte ? (naechstesBedienelement(karte.nextElementSibling, true)
      || naechstesBedienelement(karte.previousElementSibling, false)) : null;
    b.fokusNach(ziel);
    b.schliessen();
    if (karte) karteEntfernen(karte, 'Für 12 Monate ausgeblendet.');
    else ansagen('Für 12 Monate ausgeblendet.');
  });

  b.inhalt.append(...[
    held,
    zeilenEl,
    frage,
    euroEl,
    sa.foerderung ? h('p', { class: 'eb-sa-foerderung', text: satz(sa.foerderung) }) : null,
    h('div', { class: 'eb-aktionen eb-sa-aktionen' }, beratung, nichtMehr),
    h('p', { class: 'eb-fussnote eb-sa-emma', text: EMMA_SATZ }),
  ].filter(Boolean));
  aktualisieren();
  b.oeffne(() => knopfImFeed(kx, 'smartassistant', ausloeser));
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
/** Stufe eines Stufen-Meilensteins (VERTRAG-GEMEINSCHAFT.md 5.1 Nr. 12): aus der ID `stufe_<kategorie>_<stufe>`
    oder, bei `abschluss_<kategorie>_<zeitraum>`, aus dem letzten Wort des Titels („… Unabhängigkeit Gold“). */
function meilensteinStufe(a) {
  const id = String(a.id || '');
  const m = /^stufe_[a-z_]+_(bronze|silber|gold|platin|diamant)$/.exec(id);
  if (m) return m[1];
  if (id.startsWith('abschluss_')) {
    const wort = String(a.titel || '').trim().split(/\s+/).pop().toLowerCase().replace(/[^a-z]/g, '');
    if (stufenPlatz(wort)) return wort;
  }
  return null;
}

function meilensteinZeile(a, neu, oeffne) {
  const am = istIsoDatum(a.erreicht_am) ? a.erreicht_am : '';
  const datum = am ? datumKurz(am) : 'erreicht';
  const stufe = meilensteinStufe(a);
  const knopf = h('button', {
    type: 'button', class: `eb-abz eb-erreicht${neu ? ' eb-neu' : ''}${stufe ? ` eb-abz-stufe stufe-${stufe}` : ''}`, 'aria-haspopup': 'dialog',
    'aria-label': [a.titel, neu ? 'Neu' : '', datum].filter(Boolean).join(', '),
  },
  h('span', { class: 'eb-abz-symbol', 'aria-hidden': 'true' }, ikon(meilensteinSymbol(a.icon))),
  h('span', { class: 'eb-abz-titel' }, a.titel,
    stufe ? [' ', dekorativ(stufenMarke(stufe, stufenPlatz(stufe)))] : null,
    neu ? [' ', h('span', { class: 'eb-neu-chip', text: 'Neu' })] : null),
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
