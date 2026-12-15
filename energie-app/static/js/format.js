/* Gemeinsame Hilfen für alle Frontend-Module (WOW-Runde).
   Keine Abhängigkeiten, keine Seiteneffekte beim Import. Kein innerHTML: Texte nur als Textknoten. */

export const TZ = 'Europe/Vienna';
export const SVGNS = 'http://www.w3.org/2000/svg';

// ------------------------------------------------------------------ Zahlen (de-AT)

const formate = new Map();
function format(stellen) {
  if (!formate.has(stellen)) {
    formate.set(stellen, new Intl.NumberFormat('de-AT', {
      minimumFractionDigits: stellen, maximumFractionDigits: stellen,
    }));
  }
  return formate.get(stellen);
}

/** 1234.5 → "1.234,5" (Tausenderpunkt, Dezimalkomma). Ungültige Werte → "–". */
export function zahl(wert, stellen = 0) {
  return Number.isFinite(wert) ? format(stellen).format(wert) : '–';
}
/** Leistung: unter 10 kW eine Nachkommastelle, sonst keine. */
export function kw(wert) {
  if (!Number.isFinite(wert)) return '–';
  return `${zahl(wert, Math.abs(wert) < 10 ? 1 : 0)} kW`;
}
/** Energie: unter 100 kWh eine Nachkommastelle, sonst keine. */
export function kwh(wert) {
  if (!Number.isFinite(wert)) return '–';
  return `${zahl(wert, Math.abs(wert) < 100 ? 1 : 0)} kWh`;
}
export function euro(wert, stellen = 2) {
  return Number.isFinite(wert) ? `${zahl(wert, stellen)} €` : '–';
}
export function prozent(wert) {
  return Number.isFinite(wert) ? `${zahl(wert, 0)} %` : '–';
}

// ------------------------------------------------------------------ Datum und Zeit (immer Wiener Zeit)

const MONATE = ['Jänner', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August',
  'September', 'Oktober', 'November', 'Dezember'];

export function monatName(monat) { return MONATE[monat - 1] || ''; }

/** "2026-12-15" → "15. Dezember 2026" (ohne Jahr mit {jahr: false}). */
export function datumLang(iso, { jahr = true } = {}) {
  const [j, m, t] = String(iso).split('-').map(Number);
  if (!j || !m || !t) return '';
  return `${t}. ${monatName(m)}${jahr ? ` ${j}` : ''}`;
}

/** Uhrzeit "hh:mm" in Wiener Zeit für ein Date oder einen ISO-Zeitstempel. */
export function uhrzeit(zeit) {
  const d = zeit instanceof Date ? zeit : new Date(zeit);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat('de-AT', { timeZone: TZ, hour: '2-digit', minute: '2-digit' }).format(d);
}

// ------------------------------------------------------------------ DOM

/** HTML-Element: h('p', {class: 'x', text: 'Hallo'}, kind1, kind2). `text` setzt textContent. */
export function h(tag, eig = {}, ...kinder) {
  return fuelle(document.createElement(tag), eig, kinder);
}
/** SVG-Element, gleiche Signatur wie h(). */
export function s(tag, eig = {}, ...kinder) {
  return fuelle(document.createElementNS(SVGNS, tag), eig, kinder);
}
function fuelle(el, eig, kinder) {
  for (const [k, v] of Object.entries(eig || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'text') el.textContent = String(v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kind of kinder.flat()) {
    if (kind === null || kind === undefined || kind === false) continue;
    el.append(kind instanceof Node ? kind : document.createTextNode(String(kind)));
  }
  return el;
}

// ------------------------------------------------------------------ Bewegung

export function reduzierteBewegung() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
}

/** Zählt die Zahl in `el` von `von` auf `ziel` hoch (ease-out). Bei reduzierter Bewegung sofort. */
export function hochzaehlen(el, ziel, { von = 0, dauer = 900, formatieren = (x) => zahl(x) } = {}) {
  if (!Number.isFinite(ziel) || reduzierteBewegung() || dauer <= 0) {
    el.textContent = formatieren(ziel);
    return Promise.resolve();
  }
  return new Promise((fertig) => {
    const start = performance.now();
    const schritt = (jetzt) => {
      const t = Math.min((jetzt - start) / dauer, 1);
      const e = 1 - (1 - t) ** 3;
      el.textContent = formatieren(von + (ziel - von) * e);
      if (t < 1) requestAnimationFrame(schritt);
      else fertig();
    };
    requestAnimationFrame(schritt);
  });
}

/** Kurzes haptisches Feedback, wo unterstützt (Android). */
export function tippen(ms = 8) {
  try { navigator.vibrate?.(ms); } catch { /* egal */ }
}
