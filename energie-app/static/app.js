/* FIX PV Energie-App – Frontend (ohne Build-Schritt, ohne Framework).
   Bildschirme: Anmeldung, Live (Szene, Tipps, Solarjahr, Einblicke), Heute (Tageskurve), Monat (Balken), Meldungen.
   Datenmodell und Endpunkte: siehe VERTRAG.md und VERTRAG-WOW.md; Anmeldung wie energie/auth.py
   (POST /api/login {benutzer, passwort}, GET /api/ich, POST /api/logout, Sitzung als HttpOnly-Cookie).
   Module der WOW-Runde (static/js/): szene.js (LiveSzene), einblicke.js (Einblicke, Tipps),
   rueckblick.js (Jahresrückblick als Story), format.js (gemeinsame Hilfen). Sie importieren app.js nie. */

import { LiveSzene } from './js/szene.js';
import { zeichneEinblicke, zeichneTipps } from './js/einblicke.js';
import { rueckblickAnbieten, rueckblickJahr, oeffneRueckblick } from './js/rueckblick.js';
import { hochzaehlen, reduzierteBewegung, tippen } from './js/format.js';

// ======================================================================= Einstellungen
const TZ = 'Europe/Vienna';
const LIVE_MS = 60_000;                 // Live-Werte alle 60 s (Server hält 5 min vor)
const TICK_MS = 10_000;                 // Prüftakt für fällige Aktualisierungen
const MELDUNGEN_MS = 10 * 60_000;
const EINBLICKE_MS = 10 * 60_000;       // wie der Server-Cache der Einblicke
const TAG_HEUTE_MS = 5 * 60_000;
const MONAT_AKTUELL_MS = 15 * 60_000;
const VERGANGEN_MS = 6 * 60 * 60_000;   // vergangene Tage/Monate im Arbeitsspeicher
const SKELETT_NACH_MS = 220;            // vorhandene Werte erst abdunkeln, Platzhalter nur bei längerem Laden
const AN = 0.05;                        // ab hier gilt ein Fluss als „aktiv“ (kW)
const SCHLUESSEL_ANLAGE = 'fixpv.anlage';
const SCHLUESSEL_IOS = 'fixpv.ios-hinweis';   // Hinweis „Zum Home-Bildschirm“ schon gezeigt
const RUECKBLICK_CSS = '/static/css/rueckblick.css';
const ANSICHTEN = ['live', 'heute', 'monat', 'meldungen'];
const TITEL = { live: 'Live', heute: 'Tagesverlauf', monat: 'Monat', meldungen: 'Meldungen' };
const TITEL_ID = { live: 'live-titel', heute: 'tag-titel', monat: 'monat-titel', meldungen: 'meldungen-titel' };

// ======================================================================= Zustand
const z = {
  angemeldet: null,
  ich: null,
  demo: false,
  anlagen: [],
  anlage: null,
  kontakt: null,
  ansicht: null,
  tag: null,              // 'YYYY-MM-DD'
  monat: null,            // { jahr, monat }
  monatAuswahl: null,     // 'YYYY-MM-DD'
  live: null,
  liveZeit: 0,
  liveFehler: null,
  liveLaedt: null,        // ID der Anlage, deren Live-Werte gerade geladen werden
  meldungen: null,
  meldungenZeit: 0,
  meldungenFehler: null,
  meldungenLaedt: null,
  einblicke: null,
  einblickeZeit: 0,
  einblickeFehler: null,
  einblickeLaedt: null,
  einblickeGezeichnet: null,   // { daten, kontakt, anlage } des letzten Zeichnens
  heute: null,
  offline: false,
  cache: new Map(),
  laeuft: new Map(),
};
let timer = null;
let szene = null;         // { id: Anlagen-ID, instanz: LiveSzene | null }
let rueckblick = null;    // { steuerung: {schliessen} | null, abbrechen: bool } solange die Story offen ist
let anlageWahl = null;    // gewählte Anlage, solange der Wechsel (View Transition) noch aussteht

// ======================================================================= Hilfen: DOM
const $ = (sel, wurzel = document) => wurzel.querySelector(sel);
const $$ = (sel, wurzel = document) => [...wurzel.querySelectorAll(sel)];
const SVGNS = 'http://www.w3.org/2000/svg';

function h(tag, eig = {}, ...kinder) {
  return fuelle(document.createElement(tag), eig, kinder);
}
function s(tag, eig = {}, ...kinder) {
  return fuelle(document.createElementNS(SVGNS, tag), eig, kinder);
}
function fuelle(el, eig, kinder) {
  for (const [k, v] of Object.entries(eig || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'text') el.textContent = v;
    else if (k === 'html') el.innerHTML = v;          // nur für eigene, feste Symbole
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kind of kinder.flat(Infinity)) {
    if (kind === null || kind === undefined || kind === false) continue;
    el.append(kind instanceof Node ? kind : String(kind));
  }
  return el;
}
function lesen(k) { try { return localStorage.getItem(k); } catch { return null; } }
function schreiben(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* privat */ } }
function ansagen(text) { const a = $('#ansage'); a.textContent = ''; setTimeout(() => { a.textContent = text; }, 30); }

// ======================================================================= Symbole (eigene Zeichnungen, 24 × 24)
const PFADE = {
  sonne: '<circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.3M12 19.2v2.3M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.3M19.2 12h2.3M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/>',
  blitz: '<path d="M13.2 2.5 4.8 13.6h6.4l-1 7.9 8.4-11.1h-6.4z"/>',
  kurve: '<path d="M3.5 20h17"/><path d="M4 16c2.6 0 3.1-8.5 6.2-8.5S13.8 14 16 14s2.6-3.6 4.5-3.6"/>',
  balken: '<path d="M3.5 20h17"/><path d="M6.5 16.5v-5M10.5 16.5v-11M14.5 16.5V8.5M18.5 16.5v-4"/>',
  glocke: '<path d="M6 16.4V11a6 6 0 0 1 12 0v5.4l1.6 2.1H4.4z"/><path d="M10 20.6a2.1 2.1 0 0 0 4 0"/>',
  links: '<path d="m14.5 5.5-6.5 6.5 6.5 6.5"/>',
  rechts: '<path d="m9.5 5.5 6.5 6.5-6.5 6.5"/>',
  auge: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
  augeZu: '<path d="m3.5 3.5 17 17"/><path d="M10.4 5.6a9.6 9.6 0 0 1 1.6-.1c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.9 3.7M6.5 6.6A16.4 16.4 0 0 0 2.5 12s3.5 6.5 9.5 6.5a9.4 9.4 0 0 0 4.6-1.2"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  telefon: '<path d="M8.6 3.5H5.7a2 2 0 0 0-2 2.2c.9 7.9 6.6 13.6 14.4 14.5a2 2 0 0 0 2.2-2v-2.9l-4.3-1.8-2.1 2.1a12.4 12.4 0 0 1-6.2-6.2l2.1-2.1z"/>',
  mail: '<rect x="3" y="5.5" width="18" height="13" rx="2.2"/><path d="m3.6 7.2 8.4 6.3 8.4-6.3"/>',
  web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.4 2.6 3.6 5.6 3.6 9s-1.2 6.4-3.6 9c-2.4-2.6-3.6-5.6-3.6-9S9.6 5.6 12 3z"/>',
  warnung: '<path d="M10.3 4.3 2.8 17.6A2 2 0 0 0 4.5 20.5h15a2 2 0 0 0 1.7-2.9L13.7 4.3a2 2 0 0 0-3.4 0z"/><path d="M12 9.5v4.6"/><path d="M12 17.2h.01"/>',
  stoerung: '<circle cx="12" cy="12" r="9"/><path d="M12 7.4v5.8"/><path d="M12 16.6h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11.2v5.4"/><path d="M12 7.6h.01"/>',
  haken: '<circle cx="12" cy="12" r="9"/><path d="m8.2 12.4 2.6 2.6 5-5.4"/>',
  offline: '<path d="M2.5 8.8a14.5 14.5 0 0 1 19 0"/><path d="M5.6 12.2a10 10 0 0 1 12.8 0"/><path d="M8.9 15.6a5 5 0 0 1 6.2 0"/><path d="M12 19.4h.01"/><path d="m3.5 3.5 17 17"/>',
  abmelden: '<path d="M10 4.5H6.5a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2H10"/><path d="m14.5 7.5 4.5 4.5-4.5 4.5M19 12H9"/>',
  teilen: '<path d="M12 14.5v-11M7.8 7.4 12 3.2l4.2 4.2"/><path d="M8.2 10.5H6.6A1.6 1.6 0 0 0 5 12.1v6.8a1.6 1.6 0 0 0 1.6 1.6h10.8a1.6 1.6 0 0 0 1.6-1.6v-6.8a1.6 1.6 0 0 0-1.6-1.6h-1.6"/>',
  schliessen: '<path d="m6.6 6.6 10.8 10.8M17.4 6.6 6.6 17.4"/>',
};
function icon(name) {
  return `<svg viewBox="0 0 24 24" class="ikon" aria-hidden="true" focusable="false">${PFADE[name] || ''}</svg>`;
}
function setzeIcons(wurzel = document) {
  for (const el of wurzel.querySelectorAll('[data-icon]')) {
    if (!el.firstElementChild) el.innerHTML = icon(el.dataset.icon);
  }
}

// ======================================================================= Hilfen: Zahlen (de-AT)
const NBSP = ' ';
const zahlFormate = new Map();
function zahl(wert, stellen = 0) {
  let f = zahlFormate.get(stellen);
  if (!f) {
    f = new Intl.NumberFormat('de-AT', { minimumFractionDigits: stellen, maximumFractionDigits: stellen });
    zahlFormate.set(stellen, f);
  }
  return f.format(wert);
}
const istZahl = (w) => typeof w === 'number' && Number.isFinite(w);
const n = (w) => (istZahl(w) ? Math.max(0, w) : 0);
function kwZahl(w) { return !istZahl(w) ? '–' : Math.abs(w) < AN ? '0' : zahl(w, 1); }
function kw(w) { return istZahl(w) ? kwZahl(w) + NBSP + 'kW' : '–'; }
function kwhZahl(w) { return !istZahl(w) ? '–' : zahl(w, Math.abs(w) >= 100 ? 0 : 1); }
function kwh(w) { return istZahl(w) ? kwhZahl(w) + NBSP + 'kWh' : '–'; }
function prozentZahl(w) { return istZahl(w) ? zahl(Math.round(Math.min(100, Math.max(0, w))), 0) : '–'; }
function prozent(w) { return istZahl(w) ? prozentZahl(w) + NBSP + '%' : '–'; }
function zahlKurz(w) { return Number.isInteger(w) ? zahl(w, 0) : zahl(w, 1); }

// ======================================================================= Hilfen: Datum/Zeit (Europe/Vienna)
const fTeile = new Intl.DateTimeFormat('de-AT', {
  timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const fUhr = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const fTagMonatKurzW = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, day: 'numeric', month: 'short' });
const fTagMonatJahrW = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, day: 'numeric', month: 'short', year: 'numeric' });
const fWochentag = new Intl.DateTimeFormat('de-AT', { timeZone: 'UTC', weekday: 'long' });
const fDatumLang = new Intl.DateTimeFormat('de-AT', { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' });
const fTagLang = new Intl.DateTimeFormat('de-AT', { timeZone: 'UTC', weekday: 'long', day: 'numeric', month: 'long' });
const fMonatJahr = new Intl.DateTimeFormat('de-AT', { timeZone: 'UTC', month: 'long', year: 'numeric' });
const fMonat = new Intl.DateTimeFormat('de-AT', { timeZone: 'UTC', month: 'long' });

function wienTeile(d) {
  const t = {};
  for (const p of fTeile.formatToParts(d)) t[p.type] = p.value;
  return t;
}
function isoDatumWien(d) { const t = wienTeile(d); return `${t.year}-${t.month}-${t.day}`; }
function heuteIso() { return isoDatumWien(new Date()); }
function minutenWien(d) { const t = wienTeile(d); return (Number(t.hour) % 24) * 60 + Number(t.minute); }
function parseZeit(wert) {
  if (!wert) return null;
  const d = new Date(String(wert).replace(/(\.\d{3})\d+/, '$1'));
  return Number.isNaN(d.getTime()) ? null : d;
}
function isoZuUtc(iso) { const [j, m, t] = iso.split('-').map(Number); return new Date(Date.UTC(j, m - 1, t, 12)); }
function isoPlus(iso, tage) { const d = isoZuUtc(iso); d.setUTCDate(d.getUTCDate() + tage); return d.toISOString().slice(0, 10); }
function monatIso(jahr, monat) { return `${jahr}-${String(monat).padStart(2, '0')}`; }
function tageImMonat(jahr, monat) { return new Date(Date.UTC(jahr, monat, 0)).getUTCDate(); }
function uhrText(min) { return `${String(Math.floor(min / 60) % 25).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`; }

function zeitpunktText(d) {
  const iso = isoDatumWien(d);
  const heute = heuteIso();
  const uhr = `${fUhr.format(d)} Uhr`;
  if (iso === heute) return uhr;
  if (iso === isoPlus(heute, -1)) return `gestern, ${uhr}`;
  return `${fTagMonatKurzW.format(d)}, ${uhr}`;
}
function meldungZeitText(d) {
  if (!d) return '';
  const iso = isoDatumWien(d);
  const heute = heuteIso();
  if (iso === heute) return `Heute, ${fUhr.format(d)}`;
  if (iso === isoPlus(heute, -1)) return `Gestern, ${fUhr.format(d)}`;
  if (iso.slice(0, 4) === heute.slice(0, 4)) return `${fTagMonatKurzW.format(d)}, ${fUhr.format(d)}`;
  return fTagMonatJahrW.format(d);
}

// ======================================================================= API
class ApiFehler extends Error {
  constructor(status, text) { super(text || `Fehler ${status}`); this.status = status; }
}
class NichtAngemeldet extends ApiFehler {
  constructor() { super(401, 'Nicht angemeldet'); }
}

async function api(pfad, { methode = 'GET', json, stumm401 = false } = {}) {
  const headers = { Accept: 'application/json' };
  let body;
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(json);
  }
  let antwort;
  try {
    antwort = await fetch(pfad, { method: methode, headers, body, credentials: 'same-origin', cache: 'no-store' });
  } catch {
    if (!navigator.onLine) setzeOffline(true);
    throw new ApiFehler(0, 'Keine Verbindung');
  }
  if (antwort.status === 401) {
    if (!stumm401) abgemeldet();
    throw new NichtAngemeldet();
  }
  if (!antwort.ok) {
    let detail = '';
    try { const d = await antwort.json(); if (typeof d?.detail === 'string') detail = d.detail; } catch { /* kein JSON */ }
    throw new ApiFehler(antwort.status, detail);
  }
  setzeOffline(false);
  if (antwort.status === 204) return null;
  const typ = antwort.headers.get('content-type') || '';
  return typ.includes('json') ? antwort.json() : null;
}

/** Holt eine Antwort und hält sie für maxAlter ms im Arbeitsspeicher (kein Service-Worker-Cache). */
function holeGemerkt(schluessel, pfad, maxAlter) {
  const e = z.cache.get(schluessel);
  if (e && Date.now() - e.zeit < maxAlter) return Promise.resolve(e.daten);
  if (z.laeuft.has(schluessel)) return z.laeuft.get(schluessel);
  const p = api(pfad)
    .then((daten) => { z.cache.set(schluessel, { zeit: Date.now(), daten }); return daten; })
    .finally(() => z.laeuft.delete(schluessel));
  z.laeuft.set(schluessel, p);
  return p;
}
const anlagePfad = (a, rest) => `/api/anlagen/${encodeURIComponent(a.id)}/${rest}`;
function holeTag(a, iso) {
  const heute = iso === heuteIso();
  return holeGemerkt(`${a.id}|tag|${iso}`, anlagePfad(a, `tag?datum=${iso}`), heute ? TAG_HEUTE_MS : VERGANGEN_MS);
}
function holeMonat(a, jahr, monat) {
  const jetzt = heuteIso();
  const aktuell = monatIso(jahr, monat) === jetzt.slice(0, 7);
  return holeGemerkt(`${a.id}|monat|${monatIso(jahr, monat)}`, anlagePfad(a, `monat?jahr=${jahr}&monat=${monat}`),
    aktuell ? MONAT_AKTUELL_MS : VERGANGEN_MS);
}
function gemerktAlter(schluessel) { const e = z.cache.get(schluessel); return e ? Date.now() - e.zeit : Infinity; }

// ======================================================================= Anmeldung
/** Antwort {benutzer, name}; die Sitzung setzt der Server als HttpOnly-Cookie (kein Token im Browser). */
function anmelden(benutzer, passwort) {
  return api('/api/login', { methode: 'POST', stumm401: true, json: { benutzer, passwort } });
}

function loginFehlerText(e) {
  if (!e) return 'Die Anmeldung hat nicht geklappt.';
  // 422: Eingabe zu lang (über 200 Zeichen) – für Kunden dasselbe wie falsche Zugangsdaten
  if ([400, 401, 403, 422].includes(e.status)) return 'Benutzername oder Passwort stimmt nicht.';
  if (e.status === 429) return 'Zu viele Versuche. Bitte warten Sie einen Moment.';
  if (e.status === 0) return 'Keine Verbindung. Bitte prüfen Sie Ihre Internetverbindung.';
  // Anmeldung angenommen, aber das Cookie kommt nicht zurück (Cookies gesperrt oder Secure-Cookie über http)
  if (e.status === -1) return 'Ihr Browser hat die Anmeldung nicht gespeichert. Bitte erlauben Sie Cookies für diese Seite.';
  return 'Die Anmeldung ist gerade nicht möglich. Bitte versuchen Sie es später erneut.';
}

function zeigeLoginFehler(text, { neutral = false } = {}) {
  const el = $('#login-fehler');
  el.replaceChildren(h('span', { html: icon(neutral ? 'info' : 'stoerung'), 'aria-hidden': 'true' }), h('span', { text }));
  el.classList.toggle('neutral', neutral);
  el.hidden = !text;
}

async function beimLogin(ereignis) {
  ereignis.preventDefault();
  const feldB = $('#login-benutzer');
  const feldP = $('#login-passwort');
  const benutzer = feldB.value.trim();
  const passwort = feldP.value;
  feldB.removeAttribute('aria-invalid');
  feldP.removeAttribute('aria-invalid');
  if (!benutzer || !passwort) {
    const leer = !benutzer ? feldB : feldP;
    leer.setAttribute('aria-invalid', 'true');
    zeigeLoginFehler(!benutzer ? 'Bitte geben Sie Ihren Benutzernamen ein.' : 'Bitte geben Sie Ihr Passwort ein.');
    leer.focus();
    return;
  }
  const knopf = $('#login-knopf');
  knopf.disabled = true;
  knopf.textContent = 'Anmeldung läuft …';
  $('#login-fehler').hidden = true;
  try {
    await anmelden(benutzer, passwort);
    try {
      z.ich = await api('/api/ich', { stumm401: true });   // prüft, ob das Sitzungs-Cookie ankommt
    } catch (e) {
      throw e.status === 401 ? new ApiFehler(-1, 'Sitzung nicht gespeichert') : e;
    }
    feldP.value = '';
    await starteApp();
  } catch (e) {
    zeigeLoginFehler(loginFehlerText(e));
    if (e.status === 401 || e.status === 403) {
      feldP.setAttribute('aria-invalid', 'true');
      feldP.select();
    }
  } finally {
    knopf.disabled = false;
    knopf.textContent = 'Anmelden';
  }
}

function zeigeLogin({ hinweis = '' } = {}) {
  stopTimer();
  $('#startbild').hidden = true;
  $('#app').hidden = true;
  $('#login').hidden = false;
  document.title = 'Anmelden – FIX PV Energie';
  zeigeLoginFehler(hinweis, { neutral: true });
  zeigeLoginKontakt();
  const feld = $('#login-benutzer').value ? $('#login-passwort') : $('#login-benutzer');
  // Auf Touch-Geräten nicht sofort die Tastatur öffnen
  if (!matchMedia('(pointer: coarse)').matches) feld.focus();
}

/** Falls /api/kontakt ohne Anmeldung erreichbar ist: Telefonnummer im Fuß der Anmeldung zeigen. */
async function zeigeLoginKontakt() {
  const fuss = $('#login-fuss');
  if (fuss.dataset.geladen) return;
  try {
    const k = await api('/api/kontakt', { stumm401: true });
    const nummer = String(k?.telefon || '').replace(/[^\d+]/g, '');
    if (!nummer) return;
    fuss.dataset.geladen = '1';
    fuss.replaceChildren('Zugangsdaten vergessen? Rufen Sie uns an: ', h('a', { href: `tel:${nummer}`, text: k.telefon }));
  } catch { /* nur mit Anmeldung verfügbar: Standardtext bleibt */ }
}

function abgemeldet() {
  // Laufen mehrere Abrufe gleichzeitig in die abgelaufene Sitzung (z. B. beim Anlagenwechsel), meldet nur
  // der erste ab – sonst löscht der zweite den Hinweis „Bitte melden Sie sich erneut an.“ gleich wieder.
  if (z.angemeldet === false && !$('#login').hidden) return;
  const warAngemeldet = z.angemeldet === true;
  z.angemeldet = false;
  leereDaten();
  zeigeLogin({ hinweis: warAngemeldet ? 'Bitte melden Sie sich erneut an.' : '' });
}

async function abmelden() {
  // Löscht das HttpOnly-Cookie (geht nur über den Server). Ohne Netz bleibt es bis zum Ablauf gültig.
  try { await api('/api/logout', { methode: 'POST', stumm401: true }); } catch { /* trotzdem abmelden */ }
  z.angemeldet = false;
  leereDaten();
  zeigeLogin({ hinweis: '' });
  ansagen('Sie sind abgemeldet.');
}

function leereDaten() {
  stopTimer();
  schliesseRueckblick();
  entferneSzene();
  Object.assign(z, {
    ich: null, anlagen: [], anlage: null, kontakt: null, live: null, liveZeit: 0, liveFehler: null,
    meldungen: null, meldungenZeit: 0, meldungenFehler: null, monatAuswahl: null,
  });
  setzeEinblickeZurueck();
  z.cache.clear();
  anlageWahl = null;
  $('#ios-hinweis').hidden = true;
  // Ansichten der vorigen Sitzung nicht kurz aufblitzen lassen
  delete $('#tag-inhalt').dataset.iso;
  delete $('#monat-inhalt').dataset.monat;
  z.ansicht = null;
}

async function pruefeDemo() {
  try {
    const g = await api('/api/gesundheit', { stumm401: true });
    z.demo = g?.datenquelle === 'demo';
  } catch {
    z.demo = false;
  }
  $('#demo-hinweis').hidden = !z.demo;
  aktualisiereFuss();
  zeichneSolarjahr();   // im Demo-Modus gibt es den Rückblick das ganze Jahr
}

// ======================================================================= Start
async function start() {
  setzeIcons();
  bindeEreignisse();
  setzeOffline(!navigator.onLine);
  registriereServiceWorker();
  pruefeDemo();
  await pruefeSitzung();
}

async function pruefeSitzung() {
  try {
    z.ich = await api('/api/ich', { stumm401: true });
  } catch (e) {
    if (e.status === 401) zeigeLogin(); else zeigeStartFehler(e);
    return;
  }
  await starteApp();
}

function zeigeStartFehler(e, text, { abmeldenAnbieten = false } = {}) {
  $('#login').hidden = true;
  $('#app').hidden = true;
  $('#startbild').hidden = false;
  $('#startbild-lader').hidden = true;
  const textEl = $('#startbild-text');
  textEl.classList.remove('sr-only');
  textEl.textContent = text || (e && e.status === 0
    ? 'Keine Verbindung. Bitte prüfen Sie Ihre Internetverbindung.'
    : 'Die App ist gerade nicht erreichbar. Bitte versuchen Sie es gleich noch einmal.');
  $('#startbild-nochmal').hidden = false;
  $('#startbild-abmelden').hidden = !abmeldenAnbieten;
}

async function starteApp() {
  let anlagen;
  try {
    anlagen = await api('/api/anlagen');
  } catch (e) {
    if (e instanceof NichtAngemeldet) return;
    zeigeStartFehler(e);
    return;
  }
  if (!Array.isArray(anlagen) || anlagen.length === 0) {
    zeigeStartFehler(null, 'Für Ihren Zugang ist noch keine Anlage hinterlegt. Bitte wenden Sie sich an FIX PV.',
      { abmeldenAnbieten: true });
    return;
  }
  z.angemeldet = true;
  z.anlagen = anlagen;
  const gemerkt = lesen(SCHLUESSEL_ANLAGE);
  z.anlage = anlagen.find((a) => a.id === gemerkt) || anlagen[0];
  z.heute = heuteIso();
  const wer = String(z.ich?.benutzer || z.ich?.name || '');
  $('#angemeldet-als').textContent = wer && `Angemeldet als ${wer}`;
  $('#angemeldet-als').hidden = !wer;
  // Nach einem Neuladen mit offener Story: Merker im Verlauf nicht mehr als „Story offen“ deuten
  if (history.state?.fixpvRueckblick) history.replaceState(null, '', location.href);
  baueAnlagenWahl();
  zeichneKopf();
  $('#startbild').hidden = true;
  $('#login').hidden = true;
  $('#app').hidden = false;
  zeigeAnsicht(leseRoute());
  ladeMeldungen();
  ladeEinblicke();
  // Kontakt brauchen Einblicke (Beratung) und Story; Einblicke danach mit Kontakt neu zeichnen
  ladeKontakt().then(() => zeichneEinblickeBereich());
  starteTimer();
  spaeter(ladeRueckblickCss);
  pruefeIosHinweis();
}

/** Nach dem ersten Zeichnen erledigen, wenn der Browser Zeit hat. */
function spaeter(fn) {
  if (typeof requestIdleCallback === 'function') requestIdleCallback(() => fn(), { timeout: 3000 });
  else setTimeout(fn, 1500);
}

function waehleAnlage(id) {
  const a = z.anlagen.find((x) => x.id === id);
  // Mit View Transition wechselt z.anlage erst im nächsten Frame: gegen die ausstehende Wahl prüfen,
  // sonst geht bei schnellem Hin und Her (A → B → A) die letzte Wahl verloren.
  if (!a || a === (anlageWahl ?? z.anlage)) return;
  tippen();
  ansagen(`Anlage ${a.name} gewählt.`);
  anlageWahl = a;
  // Weicher Wechsel; die aktuelle Ansicht bleibt (z. B. Monat beider Anlagen vergleichen)
  mitUebergang(() => {
    if (anlageWahl !== a) return;   // inzwischen andere Anlage gewählt oder abgemeldet
    anlageWahl = null;
    if (a === z.anlage) return;
    z.anlage = a;
    schreiben(SCHLUESSEL_ANLAGE, a.id);
    Object.assign(z, { live: null, liveZeit: 0, liveFehler: null, meldungen: null, meldungenZeit: 0, meldungenFehler: null, monatAuswahl: null });
    entferneSzene();
    setzeEinblickeZurueck();
    delete $('#tag-inhalt').dataset.iso;
    delete $('#monat-inhalt').dataset.monat;
    zeichneKopf();
    aktualisiereZaehler();
    zeigeAnsicht(leseRoute());
    ladeMeldungen();
    ladeEinblicke();
  });
}

function zeichneKopf() {
  const a = z.anlage;
  $('#anlage-name').textContent = a.name || 'Ihre Anlage';
  $('#anlage-unter').textContent = anlageKurz(a, { speicherGroesse: true }).join(' · ');
  markiereAnlage();
  zeichneAnlageInfo();
  aktualisiereFuss();
  zeichneSolarjahr();
}

/** Kurzbeschreibung einer Anlage: „9,9 kWp“, „Speicher 10 kWh“ bzw. „Speicher“, „Wallbox“. */
function anlageKurz(a, { speicherGroesse = false, wallbox = true } = {}) {
  const teile = [];
  if (istZahl(a.leistung_kwp)) teile.push(`${zahl(a.leistung_kwp, 1)}${NBSP}kWp`);
  if (istZahl(a.speicher_kwh) && a.speicher_kwh > 0) teile.push(speicherGroesse ? `Speicher ${zahlKurz(a.speicher_kwh)}${NBSP}kWh` : 'Speicher');
  if (wallbox && a.hat_wallbox) teile.push('Wallbox');
  return teile;
}

// ----------------------------------------------------------------------- Anlagenauswahl (Segment)
/** Baut die Auswahl einmal je Anmeldung (Radiogruppe, Pfeiltasten wie bei Optionsfeldern). */
function baueAnlagenWahl() {
  const wahl = $('#anlagen-wahl');
  const mehrere = z.anlagen.length > 1;
  wahl.hidden = !mehrere;
  if (!mehrere) { wahl.replaceChildren(); return; }
  // Kurzname: Ort, wenn er die Anlagen unterscheidet, sonst der ganze Name
  const orte = z.anlagen.map((a) => String(a.ort || '').trim());
  const orteEindeutig = orte.every((o, i) => o && orte.indexOf(o) === i);
  wahl.replaceChildren(...z.anlagen.map((a, i) => h('button', {
    type: 'button', class: 'anlage-chip', role: 'radio', 'data-anlage': a.id,
    onclick: () => waehleAnlage(a.id),
  },
  h('span', { class: 'anlage-chip-punkt', 'aria-hidden': 'true' }),
  h('span', { class: 'anlage-chip-text' },
    h('span', { class: 'anlage-chip-name', text: orteEindeutig ? orte[i] : (a.name || `Anlage ${i + 1}`) }),
    h('span', { class: 'anlage-chip-info', text: anlageKurz(a, { wallbox: false }).join(' · ') })))));
  wahl.onkeydown = (e) => {
    const richtung = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!richtung) return;
    e.preventDefault();
    const knoepfe = $$('.anlage-chip', wahl);
    const jetzt = knoepfe.indexOf(document.activeElement);
    const ziel = knoepfe[(Math.max(0, jetzt) + richtung + knoepfe.length) % knoepfe.length];
    ziel.focus();
    waehleAnlage(ziel.dataset.anlage);
  };
  markiereAnlage();
}

function markiereAnlage() {
  for (const knopf of $$('#anlagen-wahl .anlage-chip')) {
    const aktiv = knopf.dataset.anlage === z.anlage?.id;
    knopf.setAttribute('aria-checked', String(aktiv));
    knopf.tabIndex = aktiv ? 0 : -1;
  }
}

// ======================================================================= Navigation
function leseRoute() {
  const [ansicht, param] = location.hash.replace(/^#\/?/, '').split('/');
  return { ansicht: ANSICHTEN.includes(ansicht) ? ansicht : 'live', param: param || '' };
}

function zeigeAnsicht({ ansicht, param }, { fokus = false } = {}) {
  if (!z.anlage) return;
  const wechsel = z.ansicht !== ansicht;
  z.ansicht = ansicht;
  for (const a of ANSICHTEN) $(`#ansicht-${a}`).hidden = a !== ansicht;
  for (const t of document.querySelectorAll('.tab')) {
    if (t.dataset.ansicht === ansicht) t.setAttribute('aria-current', 'page');
    else t.removeAttribute('aria-current');
  }
  setzeTabIndikator(ansicht);
  document.title = `${TITEL[ansicht]} – FIX PV Energie`;
  if (wechsel) window.scrollTo(0, 0);
  if (ansicht === 'live') zeigeLive();
  else if (ansicht === 'heute') {
    z.tag = gueltigerTag(param);
    // Zukunft, vor Inbetriebnahme oder ungültig: Adresse an den gezeigten Tag anpassen
    if (param && param !== z.tag) setzeRoute(z.tag === heuteIso() ? '#heute' : `#heute/${z.tag}`);
    zeigeTag();
  } else if (ansicht === 'monat') {
    z.monat = gueltigerMonat(param);
    const m = monatIso(z.monat.jahr, z.monat.monat);
    if (param && param !== m) setzeRoute(`#monat/${m}`);
    zeigeMonat();
  } else if (ansicht === 'meldungen') zeigeMeldungen();
  if (fokus) $(`#${TITEL_ID[ansicht]}`).focus({ preventScroll: true });
}

function setzeRoute(hash) {
  // Tag/Monat blättern: kein neuer Verlaufseintrag
  history.replaceState(null, '', hash);
}

/** Hervorgehobene Fläche unter dem aktiven Tab gleitet zum neuen Tab (CSS-Übergang). */
function setzeTabIndikator(ansicht) {
  const innen = $('.tabs-innen');
  innen.style.setProperty('--tab-index', String(Math.max(0, ANSICHTEN.indexOf(ansicht))));
  // erst nach der ersten Platzierung gleiten (nicht beim Start von links hereinfahren)
  if (!innen.classList.contains('tabs-bereit')) requestAnimationFrame(() => requestAnimationFrame(() => innen.classList.add('tabs-bereit')));
}

// ----------------------------------------------------------------------- Weiche Ansichtswechsel
// View Transitions API, wo vorhanden (Kopf und Tab-Leiste bleiben stehen, der Inhalt gleitet in
// Tab-Richtung); sonst blendet CSS die neue Ansicht kurz ein (.ansicht). Reduzierte Bewegung: keins von beidem.
const MIT_VT = typeof document.startViewTransition === 'function';
if (MIT_VT) document.documentElement.classList.add('mit-vt');
let uebergangNr = 0;

function mitUebergang(aendern, { richtung = 0 } = {}) {
  if (!MIT_VT || reduzierteBewegung() || document.visibilityState !== 'visible' || $('#app').hidden) { aendern(); return; }
  const wurzel = document.documentElement;
  const nr = ++uebergangNr;
  wurzel.dataset.richtung = richtung > 0 ? 'vor' : richtung < 0 ? 'zurueck' : 'gleich';
  let uebergang;
  try {
    uebergang = document.startViewTransition(aendern);
  } catch {
    aendern();
    return;
  }
  // Übersprungene Übergänge (z. B. schnelles Weitertippen) sind kein Fehler; Fehler beim Ändern schon
  uebergang.ready.catch(() => {});
  uebergang.updateCallbackDone.catch((fehler) => console.error(fehler));
  uebergang.finished.catch(() => {}).then(() => { if (nr === uebergangNr) delete wurzel.dataset.richtung; });
}

function richtungZu(ansicht) {
  const alt = ANSICHTEN.indexOf(z.ansicht);
  const neu = ANSICHTEN.indexOf(ansicht);
  return alt < 0 || neu < 0 ? 0 : Math.sign(neu - alt);
}

// ======================================================================= Live
function zeigeLive() {
  zeichneLive();
  if (Date.now() - z.liveZeit >= LIVE_MS || !z.live) ladeLive();
  ladeHeuteKurz();
  zeichneLiveStoerung();
  zeichneEinblickeBereich();
  if (Date.now() - z.einblickeZeit >= EINBLICKE_MS) ladeEinblicke();
}

async function ladeLive() {
  const a = z.anlage;
  if (!a || z.liveLaedt === a.id) return;
  z.liveLaedt = a.id;
  z.liveZeit = Date.now(); // Takt ab Abrufbeginn: alle 60 s
  try {
    const live = await api(anlagePfad(a, 'live'));
    if (a !== z.anlage) return;
    z.live = live;
    z.liveFehler = null;
  } catch (e) {
    if (e instanceof NichtAngemeldet || a !== z.anlage) return;
    z.liveFehler = e;
  } finally {
    if (z.liveLaedt === a.id) z.liveLaedt = null;
  }
  if (z.ansicht === 'live') zeichneLive();
}

async function ladeHeuteKurz() {
  const a = z.anlage;
  const karte = $('#live-heute');
  // Erstes Laden je Anlage: Karte mit Platzhaltern zeigen, damit darunter nichts springt
  if (karte.hidden || karte.dataset.anlage !== a.id) {
    karte.dataset.anlage = '';
    karte.hidden = false;
    karte.setAttribute('aria-busy', 'true');
    for (const sel of ['#live-heute-ertrag', '#live-heute-autarkie']) {
      const el = $(sel);
      delete el.dataset.wert;
      el.replaceChildren(skelett('skelett-wert'));
    }
  }
  try {
    const t = await holeTag(a, heuteIso());
    if (a !== z.anlage || z.ansicht !== 'live') return;
    const b = t?.bilanz;
    if (!b || !t.punkte?.length) { karte.hidden = true; return; }
    const neu = karte.dataset.anlage !== a.id;
    karte.dataset.anlage = a.id;
    zaehleText($('#live-heute-ertrag'), b.pv_kwh, kwh, { vonNull: neu });
    zaehleText($('#live-heute-autarkie'), b.autarkie_prozent, prozent, { vonNull: neu });
  } catch {
    if (a === z.anlage) karte.hidden = true;
  } finally {
    if (a === z.anlage) karte.removeAttribute('aria-busy');
  }
}

/** Zahl in el hochzählen: vom zuletzt gezeigten Wert (oder von 0) zum neuen; ohne Zahl „–“. */
function zaehleText(el, ziel, formatieren, { vonNull = false, dauer = 900 } = {}) {
  const alt = Number(el.dataset.wert);
  const von = !vonNull && el.dataset.wert !== undefined && Number.isFinite(alt) ? alt : 0;
  // Ein neues Textziel je Zählung: eine noch laufende Zählung schreibt dann ins Leere
  const lauf = h('span');
  el.replaceChildren(lauf);
  if (!istZahl(ziel)) { delete el.dataset.wert; lauf.textContent = '–'; return; }
  el.dataset.wert = String(ziel);
  if (von === ziel) { lauf.textContent = formatieren(ziel); return; }
  hochzaehlen(lauf, ziel, { von, dauer, formatieren });
}

/** Satz über der Szene als Teile: Text und hervorgehobene Stelle ({hervor}). */
function liveSatz(l) {
  const pv = n(l.pv_kw);
  const verbrauch = n(l.haus_kw) + n(l.wallbox_kw);
  const bezug = n(l.netz_bezug_kw);
  const einsp = n(l.netz_einspeisung_kw);
  const laden = n(l.speicher_laden_kw);
  const entladen = n(l.speicher_entladen_kw);
  let titel;
  if (verbrauch < AN) titel = ['Ihr Haus braucht gerade kaum Strom.'];
  else {
    const anteil = Math.min(1, Math.max(0, (verbrauch - bezug) / verbrauch));
    if (anteil >= 0.995) titel = ['Sie versorgen sich gerade ', { hervor: 'komplett' }, ' selbst.'];
    else if (anteil >= 0.05) titel = ['Sie versorgen sich gerade zu ', { hervor: prozent(anteil * 100) }, ' selbst.'];
    else titel = ['Ihr Strom kommt gerade aus dem Netz.'];
  }
  const teile = [pv >= AN ? `Ihre Anlage erzeugt ${kw(pv)}.` : 'Ihre Anlage erzeugt gerade keinen Strom.'];
  if (einsp >= AN) teile.push(`Sie speisen ${kw(einsp)} ins Netz ein.`);
  else if (laden >= AN) teile.push(`Ihr Speicher lädt mit ${kw(laden)}.`);
  else if (entladen >= AN) teile.push(`Ihr Speicher liefert ${kw(entladen)}.`);
  return { titel, unter: teile.join(' ') };
}

/** Überschrift der Live-Ansicht; null zeigt Platzhalter (Bildschirmleser hören „werden geladen“). */
function setzeLiveTitel(teile) {
  const titel = $('#live-titel');
  titel.classList.toggle('laedt', teile === null);
  if (teile === null) {
    titel.replaceChildren(h('span', { class: 'sr-only', text: 'Live-Werte werden geladen …' }),
      h('span', { class: 'skelett skelett-titel', 'aria-hidden': 'true' }),
      h('span', { class: 'skelett skelett-titel kurz', 'aria-hidden': 'true' }));
    return;
  }
  titel.replaceChildren(...teile.map((t) => (typeof t === 'string' ? t : h('span', { class: 'hervor', text: t.hervor }))));
}

/** Szene der gewählten Anlage (einmal je Anlage gebaut, beim Wechsel erst zerstört, dann neu). */
function sichereSzene() {
  const a = z.anlage;
  if (!a) return null;
  if (szene?.id === a.id) return szene.instanz;
  entferneSzene();
  const el = $('#live-szene');
  let instanz = null;
  try {
    instanz = new LiveSzene(el, { anlage: a });
  } catch (fehler) {
    console.error('Live-Szene:', fehler);   // ohne Szene bleibt der Satz darunter
  }
  el.hidden = !instanz;
  szene = { id: a.id, instanz };
  return instanz;
}

function entferneSzene() {
  try { szene?.instanz?.zerstoere(); } catch { /* schon weg */ }
  szene = null;
  $('#live-szene').classList.add('laedt');
}

function zeichneLive() {
  const l = z.live;
  const fehler = z.liveFehler;
  const punkt = $('#live-punkt');
  const bild = sichereSzene();
  // Platzhalter-Schimmer nur bis zur ersten Antwort
  $('#live-szene').classList.toggle('laedt', !l && !fehler);
  $('#live-fehler').hidden = !fehler;
  if (fehler) {
    $('#live-fehler-text').textContent = fehler.status === 0
      ? 'Keine Verbindung. Wir versuchen es in einer Minute erneut.'
      : 'Live-Werte sind gerade nicht verfügbar. Wir versuchen es in einer Minute erneut.';
  }
  if (!l) {
    punkt.classList.toggle('aus', !!fehler);
    $('#live-stand').textContent = 'Live';
    setzeLiveTitel(fehler ? ['Live-Werte nicht verfügbar'] : null);
    $('#live-unter').textContent = '';
    $('#live-veraltet').hidden = true;
    bild?.aktualisiere(null);
    return;
  }
  const zp = parseZeit(l.zeitpunkt);
  const stand = zp ? zeitpunktText(zp) : '';
  // Nicht aktuell: Anlage meldet sich nicht, Abruf gescheitert oder Gerät offline
  const angehalten = !!(l.veraltet || fehler || z.offline);
  punkt.classList.toggle('aus', angehalten);
  $('#live-stand').textContent = angehalten ? `Stand ${stand}` : `Live · Stand ${stand}`;
  $('#live-fehler').hidden = !fehler || z.offline;
  if (l.veraltet) {
    setzeLiveTitel(['Keine aktuellen Werte']);
    $('#live-unter').textContent = `Angezeigt wird der letzte Stand von ${stand}.`;
    $('#live-veraltet-text').textContent = `Seit ${stand} kommen keine neuen Werte. Oft liegt das an der Internetverbindung der Anlage.`;
  } else {
    const satz = liveSatz(l);
    setzeLiveTitel(satz.titel);
    $('#live-unter').textContent = satz.unter;
  }
  $('#live-veraltet').hidden = !l.veraltet;
  // Die Szene kennt nur „veraltet“: Abruffehler und offline halten den Fluss ebenso an
  bild?.aktualisiere(angehalten && !l.veraltet ? { ...l, veraltet: true } : l);
}

function zeichneLiveStoerung() {
  const offen = (z.meldungen || []).filter((m) => !m.erledigt && m.stufe === 'stoerung');
  const el = $('#live-stoerung');
  el.hidden = offen.length === 0;
  if (offen.length) {
    $('#live-stoerung-titel').textContent = offen.length === 1 ? `Störung: ${offen[0].titel}` : `${offen.length} offene Störungen`;
  }
}

// ----------------------------------------------------------------------- Einblicke und Tipps
async function ladeEinblicke() {
  const a = z.anlage;
  if (!a || z.einblickeLaedt === a.id) return;
  z.einblickeLaedt = a.id;
  z.einblickeZeit = Date.now();
  try {
    const daten = await api(anlagePfad(a, 'einblicke'));
    if (a !== z.anlage) return;
    z.einblicke = daten && typeof daten === 'object' ? daten : null;
    z.einblickeFehler = null;
  } catch (e) {
    if (e instanceof NichtAngemeldet || a !== z.anlage) return;
    z.einblickeFehler = e;   // leise: Bereich bleibt mit alten Werten oder verschwindet
  } finally {
    if (z.einblickeLaedt === a.id) z.einblickeLaedt = null;
  }
  zeichneEinblickeBereich();
}

/** Einblicke und Tipps zeichnen, wenn sich Daten, Kontakt oder Anlage geändert haben. */
function zeichneEinblickeBereich() {
  const a = z.anlage;
  const bereich = $('#einblicke-bereich');
  const ziel = $('#einblicke');
  const e = z.einblicke;
  if (!a) return;
  if (!e) {
    if (z.einblickeFehler) {
      // Fehler leise: ohne Einblicke keine Lücke, kein roter Hinweis
      bereich.hidden = true;
      bereich.removeAttribute('aria-busy');
      if (z.einblickeGezeichnet) setzeEinblickeZurueck({ fehler: z.einblickeFehler });
      return;
    }
    // Erstes Laden: Platzhalter in Kartenform
    bereich.hidden = false;
    bereich.setAttribute('aria-busy', 'true');
    if (!ziel.querySelector('.skelett-einblicke')) ziel.replaceChildren(skelettEinblicke());
    return;
  }
  bereich.hidden = false;
  bereich.removeAttribute('aria-busy');
  const g = z.einblickeGezeichnet;
  if (g && g.daten === e && g.kontakt === z.kontakt && g.anlage === a) return;
  z.einblickeGezeichnet = { daten: e, kontakt: z.kontakt, anlage: a };
  const optionen = { anlage: a, kontakt: z.kontakt };
  zeichneEinblicke(ziel, e, optionen);
  zeichneTipps($('#tipps'), e.tipps, optionen);
}

/** Einblicke der vorigen Anlage/Sitzung wegräumen (Beobachter der Module inklusive). */
function setzeEinblickeZurueck({ fehler = null } = {}) {
  zeichneEinblicke($('#einblicke'), null);
  zeichneTipps($('#tipps'), []);
  Object.assign(z, { einblicke: null, einblickeZeit: 0, einblickeFehler: fehler, einblickeGezeichnet: null });
  $('#einblicke-bereich').hidden = true;
}

function skelettEinblicke() {
  const zeile = (klasse) => h('span', { class: `skelett ${klasse}`, 'aria-hidden': 'true' });
  return h('div', { class: 'skelett-einblicke', 'aria-hidden': 'true' },
    h('div', { class: 'skelett-karte gross' }, zeile('skelett-text kurz'), zeile('skelett-held'), zeile('skelett-text')),
    h('div', { class: 'skelett-paar' },
      h('div', { class: 'skelett-karte' }, zeile('skelett-rund'), zeile('skelett-text kurz'), zeile('skelett-zahl')),
      h('div', { class: 'skelett-karte' }, zeile('skelett-rund'), zeile('skelett-text kurz'), zeile('skelett-zahl'))));
}

// ----------------------------------------------------------------------- Jahresrückblick („Ihr Solarjahr“)
function zeichneSolarjahr() {
  const knopf = $('#solarjahr');
  const a = z.anlage;
  const jetzt = new Date();
  const zeigen = !!a && rueckblickAnbieten(jetzt, { demo: z.demo, anlage: a });
  knopf.hidden = !zeigen;
  if (zeigen) $('#solarjahr-jahr').textContent = String(rueckblickJahr(jetzt));
  beobachteSolarjahr(knopf);
}

/** Sonnenstrahlen im Einstieg drehen sich nur, solange er zu sehen ist. */
let solarjahrBeobachter = null;
function beobachteSolarjahr(knopf) {
  if (solarjahrBeobachter || typeof IntersectionObserver !== 'function') return;
  solarjahrBeobachter = new IntersectionObserver((eintraege) => {
    for (const e of eintraege) knopf.classList.toggle('laeuft', e.isIntersecting);
  });
  solarjahrBeobachter.observe(knopf);
}

/** Stil der Story schon vor dem ersten Öffnen holen (nicht blockierend, Modul fände ihn sonst selbst). */
function ladeRueckblickCss() {
  if ($('#solarjahr').hidden) return;
  const da = $$('link[rel="stylesheet"]').some((l) => new URL(l.href, location.href).pathname === RUECKBLICK_CSS);
  if (!da) document.head.append(h('link', { rel: 'stylesheet', href: RUECKBLICK_CSS }));
}

async function oeffneSolarjahr() {
  const a = z.anlage;
  if (!a || rueckblick) return;
  tippen();
  const eintrag = { steuerung: null, abbrechen: false };
  rueckblick = eintrag;
  // Eigener Verlaufseintrag: Die Zurück-Taste (Android, Browser) schließt die Story statt die App zu verlassen
  history.pushState({ fixpvRueckblick: true }, '', location.href);
  const zu = () => {
    if (rueckblick === eintrag) rueckblick = null;
    if (history.state?.fixpvRueckblick) history.back();
  };
  try {
    eintrag.steuerung = await oeffneRueckblick({
      anlage: a,
      jahr: rueckblickJahr(new Date()),
      holeJson: (pfad) => api(pfad),     // Fehler mit .status (0, 401, 404/422, 503) wie ApiFehler
      kontakt: z.kontakt,
      beimSchliessen: zu,
    });
    if (eintrag.abbrechen) eintrag.steuerung.schliessen();
  } catch (fehler) {
    console.error('Rückblick:', fehler);
    zu();
  }
}

function schliesseRueckblick() {
  const offen = rueckblick;
  if (!offen) return;
  if (offen.steuerung) offen.steuerung.schliessen();
  else offen.abbrechen = true;
}

// ----------------------------------------------------------------------- Hinweis „Zum Home-Bildschirm“ (iOS)
function istIosSafari() {
  const ua = navigator.userAgent || '';
  const ios = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  // Andere Browser und In-App-Browser auf iOS können „Zum Home-Bildschirm“ nicht oder anders
  const safari = /Safari\//.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|OPT\/|YaBrowser|DuckDuckGo|GSA\/|FBAN|FBAV|Instagram|Line\/|Snapchat|Pinterest/.test(ua);
  return ios && safari;
}
function istInstalliert() {
  return navigator.standalone === true || !!window.matchMedia?.('(display-mode: standalone)').matches;
}

function pruefeIosHinweis() {
  if (lesen(SCHLUESSEL_IOS) || !istIosSafari() || istInstalliert()) return;
  setTimeout(() => {
    if (z.angemeldet !== true || document.hidden || $('#app').hidden || rueckblick || lesen(SCHLUESSEL_IOS)) return;
    schreiben(SCHLUESSEL_IOS, 'gezeigt');   // einmalig, auch wenn er nicht weggeklickt wird
    $('#ios-hinweis').hidden = false;
  }, 2500);
}

function schliesseIosHinweis() {
  const el = $('#ios-hinweis');
  schreiben(SCHLUESSEL_IOS, 'weg');
  const weg = () => { el.hidden = true; el.classList.remove('geht'); };
  if (reduzierteBewegung()) { weg(); return; }
  el.classList.add('geht');
  setTimeout(weg, 220);
}

// ======================================================================= Heute / Tag
function gueltigerTag(param) {
  const heute = heuteIso();
  let iso = /^\d{4}-\d{2}-\d{2}$/.test(param) ? param : heute;
  if (iso > heute) iso = heute;
  const min = z.anlage?.inbetriebnahme;
  if (min && /^\d{4}-\d{2}-\d{2}$/.test(min) && iso < min) iso = min;
  return iso;
}

async function zeigeTag({ still = false } = {}) {
  const a = z.anlage;
  const iso = z.tag;
  const heute = heuteIso();
  $('#tag-titel').textContent = iso === heute ? 'Heute' : iso === isoPlus(heute, -1) ? 'Gestern' : fWochentag.format(isoZuUtc(iso));
  $('#tag-datum').textContent = fDatumLang.format(isoZuUtc(iso));
  $('#tag-zurueck').disabled = !!(a.inbetriebnahme && iso <= a.inbetriebnahme);
  $('#tag-vor').disabled = iso >= heute;
  const rahmen = $('#tag-inhalt');
  const fehlerEl = $('#tag-fehler');
  const schluessel = `${a.id}|tag|${iso}`;
  const skelettUhr = !still && !z.cache.has(schluessel)
    ? zeigeLaden(rahmen, fehlerEl, rahmen.dataset.iso, () => iso === z.tag && a === z.anlage, zeigeTagSkelett) : 0;
  try {
    const t = await holeTag(a, iso);
    if (a !== z.anlage || iso !== z.tag || z.ansicht !== 'heute') return;
    fehlerEl.hidden = true;
    rahmen.hidden = false;
    zeichneTag(t);
  } catch (e) {
    if (e instanceof NichtAngemeldet || iso !== z.tag) return;
    if (still && rahmen.dataset.iso === iso) return;  // alte Werte bleiben stehen
    fehlerEl.querySelector('.fehler-text').textContent = e.status === 0
      ? 'Keine Verbindung. Die Daten konnten nicht geladen werden.'
      : 'Die Daten für diesen Tag konnten nicht geladen werden.';
    fehlerEl.hidden = false;
    rahmen.hidden = true;
  } finally {
    clearTimeout(skelettUhr);
    if (iso === z.tag) fertigGeladen(rahmen);
  }
}

/** Ladeanzeige ohne „wird geladen …“: Ohne gezeigte Werte sofort Platzhalter in Form der Inhalte;
    mit Werten (anderer Tag/Monat) erst abdunkeln und nur bei längerem Laden Platzhalter (kein Flackern). */
function zeigeLaden(rahmen, fehlerEl, gezeigt, nochAktuell, skelett) {
  rahmen.setAttribute('aria-busy', 'true');
  if (gezeigt && !rahmen.hidden) {
    rahmen.classList.add('laedt');
    return setTimeout(() => { if (nochAktuell() && rahmen.classList.contains('laedt')) skelett(); }, SKELETT_NACH_MS);
  }
  fehlerEl.hidden = true;
  rahmen.hidden = false;
  skelett();
  return 0;
}
function fertigGeladen(rahmen) {
  rahmen.classList.remove('laedt', 'mit-skelett');
  rahmen.removeAttribute('aria-busy');
}

function zeigeTagSkelett() {
  const rahmen = $('#tag-inhalt');
  delete rahmen.dataset.iso;
  rahmen.classList.remove('laedt', 'leer');
  rahmen.classList.add('mit-skelett');
  skelettKpis($('#tag-kpis'));
  for (const sel of ['#tag-legende', '#tag-wallbox-hinweis', '#tag-leer', '#tag-tabelle', '#soc-karte']) $(sel).hidden = true;
  skelettDiagramm($('#tag-diagramm'), 230, 'kurve');
  skelettBilanz($('#tag-bilanz'));
}

// ----------------------------------------------------------------------- Platzhalter (Skelett)
const skelett = (klasse) => h('span', { class: `skelett ${klasse}`, 'aria-hidden': 'true' });

function skelettKpis(ziel, anzahl = 3) {
  ziel.replaceChildren(...Array.from({ length: anzahl }, () => h('div', { class: 'kpi skelett-kachel', 'aria-hidden': 'true' },
    skelett('skelett-text kurz'), skelett('skelett-zahl'))));
}

function skelettDiagramm(ziel, hoehe, art) {
  // alte Grafik nicht bei Größenänderung wieder hervorholen, keine Bedienung ohne Werte
  ziel._zeichne = null;
  for (const name of ['role', 'aria-label', 'tabindex']) ziel.removeAttribute(name);
  ziel.onkeydown = null;
  ziel.onblur = null;
  ziel.hidden = false;
  const flaeche = h('div', { class: 'skelett-diagramm', 'aria-hidden': 'true', style: `height: ${hoehe}px` });
  if (art === 'kurve') flaeche.append(h('span', { class: 'skelett skelett-huegel' }));
  else {
    // Balken in ruhiger, fester Folge (kein Zufall: gleiches Bild bei jedem Laden)
    const hoehen = [46, 62, 38, 71, 55, 30, 66, 80, 52, 44, 74, 58, 35, 69, 83, 61, 49, 72, 40, 64, 77, 53, 45, 68];
    flaeche.append(h('span', { class: 'skelett-balken' }, ...hoehen.map((p) => h('span', { class: 'skelett', style: `height: ${p}%` }))));
  }
  ziel.replaceChildren(flaeche);
}

function skelettBilanz(dl, anzahl = 6) {
  dl.replaceChildren(...Array.from({ length: anzahl }, (_, i) => h('div', { class: `bilanz-zeile skelett-zeile${i % 3 ? ' unter' : ''}`, 'aria-hidden': 'true' },
    h('dt', {}, skelett(i % 3 ? 'skelett-text' : 'skelett-text lang')), h('dd', {}, skelett('skelett-text kurz')))));
}

/** Kennzahl-Kacheln setzen. Gleiche Kacheln wie zuvor werden nur aktualisiert: Die Zahl zählt vom alten
    zum neuen Wert (format.js hochzaehlen), der Balken gleitet. Neue Kacheln zählen von 0 hoch.
    kacheln: [{ label, wert: Zahl|null, format: (x) => Text, einheit, meter? }] */
function setzeKpis(ziel, kacheln) {
  const alt = [...ziel.children];
  const gleich = alt.length === kacheln.length && alt.every((el, i) => el.dataset.kpi === kacheln[i].label);
  if (!gleich) ziel.replaceChildren(...kacheln.map(baueKpi));
  [...ziel.children].forEach((el, i) => fuelleKpi(el, kacheln[i]));
}

function baueKpi(k) {
  return h('div', { class: 'kpi', 'data-kpi': k.label },
    h('p', { class: 'kpi-label', text: k.label }),
    h('p', { class: 'kpi-wert' }, h('span', { class: 'zahl', text: '–' }), k.einheit ? h('span', { class: 'einheit', text: k.einheit }) : null),
    // ohne Balken ein unsichtbarer Platzhalter, damit die Zahlen aller Kacheln auf einer Linie stehen
    k.meter === undefined ? h('div', { class: 'meter meter-platz', 'aria-hidden': 'true' })
      : h('div', { class: 'meter', 'aria-hidden': 'true' }, h('span')));
}

function fuelleKpi(el, k) {
  const hat = istZahl(k.wert);
  const einheit = $('.einheit', el);
  if (einheit) einheit.hidden = !hat;
  zaehleText($('.zahl', el), hat ? k.wert : null, k.format);
  const balken = $('.meter > span', el);
  if (balken) {
    const breite = hat && istZahl(k.meter) ? Math.min(100, Math.max(0, k.meter)) : 0;
    balken.getBoundingClientRect();   // Ausgangsbreite festhalten, damit neue Balken von 0 aus gleiten
    balken.style.width = `${breite}%`;
  }
}

function bilanzZeilen(b) {
  const zeile = (name, wert, farbe, unter = false) => h('div', { class: `bilanz-zeile${unter ? ' unter' : ''}` },
    h('dt', {}, h('span', { class: `bilanz-schluessel${farbe ? '' : ' leer'}`, style: farbe ? `--farbe: var(--${farbe})` : null, 'aria-hidden': 'true' }), name),
    h('dd', { text: kwh(wert) }));
  const ausEigen = istZahl(b.verbrauch_kwh) && istZahl(b.netz_bezug_kwh) ? Math.max(0, b.verbrauch_kwh - b.netz_bezug_kwh) : null;
  return [
    zeile('Erzeugt', b.pv_kwh, 'solar'),
    zeile('davon selbst genutzt', b.eigenverbrauch_kwh, null, true),
    zeile('davon ins Netz eingespeist', b.einspeisung_kwh, null, true),
    zeile('Verbraucht', b.verbrauch_kwh, 'haus'),
    zeile('davon aus eigener Anlage', ausEigen, null, true),
    zeile('davon aus dem Netz', b.netz_bezug_kwh, 'netz', true),
  ];
}

function tagPunkte(t) {
  const liste = [];
  for (const p of t.punkte || []) {
    const d = parseZeit(p.zeit);
    if (!d) continue;
    liste.push({
      x: minutenWien(d), pv: n(p.pv_kw), haus: n(p.haus_kw) + n(p.wallbox_kw), bezug: n(p.netz_bezug_kw),
      einsp: n(p.netz_einspeisung_kw), soc: istZahl(p.speicher_soc) ? p.speicher_soc : null,
      wb: istZahl(p.wallbox_kw),
    });
  }
  liste.sort((a, b) => a.x - b.x);
  return liste;
}

function zeichneTag(t) {
  const b = t.bilanz || {};
  const punkte = tagPunkte(t);
  const leer = punkte.length === 0;
  const rahmen = $('#tag-inhalt');
  rahmen.dataset.iso = z.tag;
  rahmen.classList.toggle('leer', leer);

  setzeKpis($('#tag-kpis'), [
    { label: 'Ertrag', wert: leer ? null : b.pv_kwh, format: kwhZahl, einheit: 'kWh' },
    { label: 'Autarkie', wert: leer ? null : b.autarkie_prozent, format: prozentZahl, einheit: '%', meter: b.autarkie_prozent },
    { label: 'Eigen\u00ADverbrauch', wert: leer ? null : b.eigenverbrauch_prozent, format: prozentZahl, einheit: '%', meter: b.eigenverbrauch_prozent },
  ]);
  $('#tag-bilanz').replaceChildren(...bilanzZeilen(b));

  const serien = [
    { schluessel: 'pv', name: 'Solar', farbe: 'solar', flaeche: true },
    { schluessel: 'haus', name: 'Verbrauch', farbe: 'haus' },   // Haus + Wallbox
    { schluessel: 'bezug', name: 'Netzbezug', farbe: 'netz' },
  ];
  $('#tag-legende').replaceChildren(...serien.map((se) => h('li', {},
    h('span', { class: se.flaeche ? 'l-flaeche' : 'l-linie', style: `--farbe: var(--${se.farbe})`, 'aria-hidden': 'true' }), se.name)));
  $('#tag-leer').hidden = !leer;
  $('#tag-legende').hidden = leer;
  $('#tag-wallbox-hinweis').hidden = leer || !z.anlage?.hat_wallbox || punkte.some((p) => p.wb);
  const ziel = $('#tag-diagramm');
  ziel.hidden = leer;
  $('#tag-tabelle').hidden = leer;
  const mitSoc = !leer && punkte.some((p) => p.soc !== null);
  $('#soc-karte').hidden = !mitSoc;
  if (leer) { ziel.replaceChildren(); return; }

  const yMax = schoenesMax(Math.max(...punkte.map((p) => Math.max(p.pv, p.haus, p.bezug))), 1);
  const spitze = punkte.reduce((m, p) => (p.pv > m.pv ? p : m), punkte[0]);
  const beschreibung = `Leistung im Tagesverlauf. Höchste Solarleistung ${kw(spitze.pv)} um ${uhrText(spitze.x)} Uhr. `
    + `Höchster Verbrauch ${kw(Math.max(...punkte.map((p) => p.haus)))}. Alle Werte stehen auch in der Tabelle.`;
  linienDiagramm(ziel, {
    punkte, serien, yMax, hoehe: 230, einheit: 'kW', beschreibung,
    tooltip: (p) => [
      { name: 'Solar', wert: kw(p.pv), farbe: 'solar' },
      { name: 'Verbrauch', wert: kw(p.haus), farbe: 'haus' },
      { name: 'Netzbezug', wert: kw(p.bezug), farbe: 'netz' },
      { name: 'Einspeisung', wert: kw(p.einsp) },
      p.soc !== null ? { name: 'Speicher', wert: prozent(p.soc) } : null,
    ],
  });
  zeichneTagTabelle(punkte);

  if (mitSoc) {
    const socPunkte = punkte.filter((p) => p.soc !== null);
    const letzter = socPunkte[socPunkte.length - 1];
    linienDiagramm($('#soc-diagramm'), {
      punkte: socPunkte,
      serien: [{ schluessel: 'soc', name: 'Ladestand', farbe: 'speicher', flaeche: true }],
      yMax: { max: 100, schritt: 50 }, hoehe: 130, einheit: '%',
      beschreibung: `Ladestand des Speichers im Tagesverlauf, zuletzt ${prozent(letzter.soc)}.`,
      tooltip: (p) => [{ name: 'Ladestand', wert: prozent(p.soc), farbe: 'speicher' }],
    });
  }
}

function zeichneTagTabelle(punkte) {
  // Stundenwerte: Mittelwert der Leistung = Energie dieser Stunde (kWh)
  const stunden = new Map();
  for (const p of punkte) {
    const std = Math.floor(p.x / 60);
    const e = stunden.get(std) || { pv: 0, haus: 0, bezug: 0, einsp: 0, anzahl: 0 };
    e.pv += p.pv; e.haus += p.haus; e.bezug += p.bezug; e.einsp += p.einsp; e.anzahl += 1;
    stunden.set(std, e);
  }
  const zeilen = [...stunden.entries()].sort((a, b) => a[0] - b[0]).map(([std, e]) => h('tr', {},
    h('th', { scope: 'row', text: `${String(std).padStart(2, '0')}–${String(std + 1).padStart(2, '0')} Uhr` }),
    h('td', { text: zahl(e.pv / e.anzahl, 2) }),
    h('td', { text: zahl(e.haus / e.anzahl, 2) }),
    h('td', { text: zahl(e.bezug / e.anzahl, 2) }),
    h('td', { text: zahl(e.einsp / e.anzahl, 2) })));
  const tabelle = h('table', {},
    h('caption', { text: 'Energie je Stunde in kWh' }),
    h('thead', {}, h('tr', {}, ...['Stunde', 'Erzeugt', 'Verbrauch', 'Netzbezug', 'Eingespeist'].map((t) => h('th', { scope: 'col', text: t })))),
    h('tbody', {}, ...zeilen));
  $('#tag-tabelle .tabelle-scroll').replaceChildren(tabelle);
  markiereScrollbereich($('#tag-tabelle .tabelle-scroll'), 'Tabelle Energie je Stunde');
}

function markiereScrollbereich(el, name) {
  // Scrollbare Tabelle auch per Tastatur erreichbar
  el.tabIndex = 0;
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', name);
}

// ======================================================================= Monat
function gueltigerMonat(param) {
  const heute = heuteIso();
  let wert = /^\d{4}-\d{2}$/.test(param) ? param : heute.slice(0, 7);
  if (wert > heute.slice(0, 7)) wert = heute.slice(0, 7);
  const min = z.anlage?.inbetriebnahme?.slice(0, 7);
  if (min && wert < min) wert = min;
  const [jahr, monat] = wert.split('-').map(Number);
  return { jahr, monat };
}

function monatVerschieben(delta) {
  let { jahr, monat } = z.monat;
  monat += delta;
  if (monat < 1) { monat = 12; jahr -= 1; }
  if (monat > 12) { monat = 1; jahr += 1; }
  z.monat = gueltigerMonat(monatIso(jahr, monat));
  z.monatAuswahl = null;
  setzeRoute(`#monat/${monatIso(z.monat.jahr, z.monat.monat)}`);
  zeigeMonat();
}

async function zeigeMonat({ still = false } = {}) {
  const a = z.anlage;
  const { jahr, monat } = z.monat;
  const kennung = monatIso(jahr, monat);
  const heute = heuteIso();
  const datum = new Date(Date.UTC(jahr, monat - 1, 1, 12));
  $('#monat-titel').textContent = fMonatJahr.format(datum);
  $('#monat-unter').textContent = kennung === heute.slice(0, 7) ? 'laufender Monat' : '';
  $('#monat-zurueck').disabled = !!(a.inbetriebnahme && kennung <= a.inbetriebnahme.slice(0, 7));
  $('#monat-vor').disabled = kennung >= heute.slice(0, 7);
  const rahmen = $('#monat-inhalt');
  const fehlerEl = $('#monat-fehler');
  const aktuell = () => a === z.anlage && kennung === monatIso(z.monat.jahr, z.monat.monat);
  const skelettUhr = !still && !z.cache.has(`${a.id}|monat|${kennung}`)
    ? zeigeLaden(rahmen, fehlerEl, rahmen.dataset.monat, aktuell, () => zeigeMonatSkelett(datum)) : 0;
  try {
    const m = await holeMonat(a, jahr, monat);
    if (a !== z.anlage || z.ansicht !== 'monat' || kennung !== monatIso(z.monat.jahr, z.monat.monat)) return;
    fehlerEl.hidden = true;
    rahmen.hidden = false;
    zeichneMonat(m, datum);
  } catch (e) {
    if (e instanceof NichtAngemeldet) return;
    if (still && rahmen.dataset.monat === kennung) return;
    fehlerEl.querySelector('.fehler-text').textContent = e.status === 0
      ? 'Keine Verbindung. Die Daten konnten nicht geladen werden.'
      : 'Die Daten für diesen Monat konnten nicht geladen werden.';
    fehlerEl.hidden = false;
    rahmen.hidden = true;
  } finally {
    clearTimeout(skelettUhr);
    if (kennung === monatIso(z.monat.jahr, z.monat.monat)) fertigGeladen(rahmen);
  }
}

function zeigeMonatSkelett(datum) {
  const rahmen = $('#monat-inhalt');
  delete rahmen.dataset.monat;
  rahmen.classList.remove('laedt', 'leer');
  rahmen.classList.add('mit-skelett');
  $('#monat-summe-titel').textContent = `Ertrag im ${fMonat.format(datum)}`;
  const ertrag = $('#monat-ertrag');
  delete ertrag.dataset.wert;
  ertrag.replaceChildren(skelett('skelett-held'));
  $('#monat-schnitt').replaceChildren(skelett('skelett-text'));
  skelettKpis($('#monat-kpis'));
  for (const sel of ['#monat-leer', '#monat-tabelle']) $(sel).hidden = true;
  $('#monat-auswahl').replaceChildren();
  skelettDiagramm($('#monat-diagramm'), 200, 'balken');
  skelettBilanz($('#monat-bilanz'));
}

function zeichneMonat(m, datum) {
  const summe = m.summe || {};
  const tage = (m.tage || []).filter((t) => t && /^\d{4}-\d{2}-\d{2}$/.test(t.datum)).sort((x, y) => (x.datum < y.datum ? -1 : 1));
  const leer = tage.length === 0;
  const rahmen = $('#monat-inhalt');
  rahmen.dataset.monat = monatIso(m.jahr ?? z.monat.jahr, m.monat ?? z.monat.monat);
  rahmen.classList.toggle('leer', leer);
  const monatsname = fMonat.format(datum);
  $('#monat-summe-titel').textContent = `Ertrag im ${monatsname}`;
  // Großer Ertrag: zählt hoch (vom zuletzt gezeigten Monat aus, sonst von 0)
  const ertrag = $('#monat-ertrag');
  const ertragZahl = ertrag.querySelector('.held-zahl') || h('span', { class: 'held-zahl' });
  const ertragEinheit = ertrag.querySelector('.einheit') || h('span', { class: 'einheit', text: 'kWh' });
  if (ertragZahl.parentNode !== ertrag || ertragEinheit.parentNode !== ertrag) ertrag.replaceChildren(ertragZahl, ertragEinheit);
  ertragEinheit.hidden = leer;
  zaehleText(ertragZahl, leer ? null : summe.pv_kwh, kwhZahl, { dauer: 1100 });
  const mitWerten = tage.filter((t) => istZahl(t.pv_kwh));
  const schnitt = mitWerten.length ? mitWerten.reduce((acc, t) => acc + t.pv_kwh, 0) / mitWerten.length : null;
  $('#monat-schnitt').textContent = leer ? 'Keine Messwerte' : `Ø ${kwh(schnitt)} pro Tag · ${mitWerten.length} ${mitWerten.length === 1 ? 'Tag' : 'Tage'}`;

  setzeKpis($('#monat-kpis'), [
    { label: 'Verbrauch', wert: leer ? null : summe.verbrauch_kwh, format: kwhZahl, einheit: 'kWh' },
    { label: 'Autarkie', wert: leer ? null : summe.autarkie_prozent, format: prozentZahl, einheit: '%', meter: summe.autarkie_prozent },
    { label: 'Eigen\u00ADverbrauch', wert: leer ? null : summe.eigenverbrauch_prozent, format: prozentZahl, einheit: '%', meter: summe.eigenverbrauch_prozent },
  ]);
  $('#monat-bilanz').replaceChildren(...bilanzZeilen(summe));

  const ziel = $('#monat-diagramm');
  $('#monat-leer').hidden = !leer;
  ziel.hidden = leer;
  $('#monat-tabelle').hidden = leer;
  if (leer) { ziel.replaceChildren(); $('#monat-auswahl').replaceChildren(); return; }
  if (!z.monatAuswahl || !tage.some((t) => t.datum === z.monatAuswahl)) z.monatAuswahl = tage[tage.length - 1].datum;
  balkenDiagramm(ziel, {
    jahr: m.jahr ?? z.monat.jahr, monat: m.monat ?? z.monat.monat, tage, schnitt,
    auswahl: () => z.monatAuswahl,
    beimWaehlen: (iso, perTaste) => { z.monatAuswahl = iso; zeichneMonatAuswahl(tage, perTaste); },
  });
  zeichneMonatAuswahl(tage, false);
  zeichneMonatTabelle(tage);
}

function zeichneMonatAuswahl(tage, ansage) {
  const t = tage.find((x) => x.datum === z.monatAuswahl);
  const ziel = $('#monat-auswahl');
  if (!t) { ziel.replaceChildren(); return; }
  const titel = t.datum === heuteIso() ? 'Heute' : t.datum === isoPlus(heuteIso(), -1) ? 'Gestern' : fTagLang.format(isoZuUtc(t.datum));
  ziel.replaceChildren(
    h('p', { class: 'tag-detail-titel', text: titel }),
    h('p', { class: 'tag-detail-werte' },
      h('span', {}, 'Erzeugt ', h('strong', { text: kwh(t.pv_kwh) })),
      h('span', {}, 'Verbraucht ', h('strong', { text: kwh(t.verbrauch_kwh) })),
      h('span', {}, 'Autarkie ', h('strong', { text: prozent(t.autarkie_prozent) }))),
    h('a', { href: `#heute/${t.datum}` }, 'Tagesverlauf ansehen', h('span', { class: 'sr-only', text: `: ${titel}` }), h('span', { html: icon('rechts'), 'aria-hidden': 'true' })));
  if (ansage) ansagen(`${titel}: ${kwh(t.pv_kwh)} erzeugt, ${kwh(t.verbrauch_kwh)} verbraucht, Autarkie ${prozent(t.autarkie_prozent)}.`);
}

function zeichneMonatTabelle(tage) {
  const tabelle = h('table', {},
    h('caption', { text: 'Werte je Tag (Energie in kWh)' }),
    h('thead', {}, h('tr', {}, ...['Tag', 'Erzeugt', 'Verbraucht', 'Netzbezug', 'Autarkie'].map((t) => h('th', { scope: 'col', text: t })))),
    h('tbody', {}, ...tage.map((t) => h('tr', {},
      h('th', { scope: 'row', text: fTagMonatKurzW.format(isoZuUtc(t.datum)) }),
      h('td', { text: kwhZahl(t.pv_kwh) }),
      h('td', { text: kwhZahl(t.verbrauch_kwh) }),
      h('td', { text: kwhZahl(t.netz_bezug_kwh) }),
      h('td', { text: prozent(t.autarkie_prozent) })))));
  $('#monat-tabelle .tabelle-scroll').replaceChildren(tabelle);
  markiereScrollbereich($('#monat-tabelle .tabelle-scroll'), 'Tabelle Werte je Tag');
}

// ======================================================================= Diagramme (eigene SVG-Zeichnung)
function schoenesMax(wert, minimum = 1) {
  if (typeof wert === 'object' && wert) return wert;
  const m = Math.max(istZahl(wert) ? wert : 0, minimum);
  for (const schritt of [0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000]) {
    if (m / schritt <= 4) return { max: Math.ceil(m / schritt - 1e-9) * schritt, schritt };
  }
  const schritt = 10 ** Math.ceil(Math.log10(m / 4));
  return { max: Math.ceil(m / schritt) * schritt, schritt };
}
function tickText(t) { return zahl(t, Number.isInteger(t) ? 0 : t * 10 === Math.round(t * 10) ? 1 : 2); }

const groessenBeobachter = typeof ResizeObserver === 'function' ? new ResizeObserver((eintraege) => {
  for (const e of eintraege) {
    const el = e.target;
    const breite = Math.round(el.clientWidth);
    if (el._zeichne && breite && breite !== el._breite) requestAnimationFrame(() => el._zeichne());
  }
}) : null;

function vorbereiteDiagramm(ziel, zeichne) {
  ziel._zeichne = zeichne;
  if (groessenBeobachter && !ziel._beobachtet) { groessenBeobachter.observe(ziel); ziel._beobachtet = true; }
}

function tooltipElement(ziel) {
  let tt = ziel.querySelector('.d-tooltip');
  if (!tt) tt = h('div', { class: 'd-tooltip', 'aria-hidden': 'true', hidden: true });
  return tt;
}

function linienDiagramm(ziel, cfg) {
  vorbereiteDiagramm(ziel, () => linienDiagramm(ziel, cfg));
  const { punkte, serien, hoehe = 220, einheit, beschreibung, tooltip } = cfg;
  const breite = Math.max(240, Math.round(ziel.clientWidth || 320));
  ziel._breite = breite;
  const y = schoenesMax(cfg.yMax, 1);
  const r = { l: 44, r: 10, o: 12, u: 26 };
  const pw = breite - r.l - r.r;
  const ph = hoehe - r.o - r.u;
  const sx = (x) => r.l + (x / 1440) * pw;
  const sy = (v) => r.o + ph - (Math.min(Math.max(0, v), y.max) / y.max) * ph;

  const svg = s('svg', { viewBox: `0 0 ${breite} ${hoehe}`, width: breite, height: hoehe, 'aria-hidden': 'true', focusable: 'false' });
  for (let t = 0; t <= y.max + 1e-9; t += y.schritt) {
    svg.append(s('line', { class: t === 0 ? 'd-achse' : 'd-raster', x1: r.l, x2: breite - r.r, y1: sy(t).toFixed(1), y2: sy(t).toFixed(1) }));
    const oberster = t + y.schritt > y.max + 1e-9;
    svg.append(s('text', { class: 'd-tick', x: r.l - 6, y: sy(t) + 4, 'text-anchor': 'end' }, tickText(t) + (oberster ? `${NBSP}${einheit}` : '')));
  }
  for (const std of [0, 6, 12, 18, 24]) {
    const anker = std === 0 ? 'start' : std === 24 ? 'end' : 'middle';
    svg.append(s('text', { class: 'd-tick', x: sx(std * 60), y: hoehe - 6, 'text-anchor': anker }, `${String(std).padStart(2, '0')}:00`));
  }

  // Lücken > 20 min (bzw. > 2,5 × üblicher Abstand) unterbrechen die Linie
  const abstaende = punkte.slice(1).map((p, i) => p.x - punkte[i].x).filter((d) => d > 0).sort((a, b) => a - b);
  const ueblich = abstaende.length ? abstaende[Math.floor(abstaende.length / 2)] : 5;
  const luecke = Math.max(20, ueblich * 2.5);
  const segmente = [];
  let aktuell = [];
  punkte.forEach((p, i) => {
    if (i > 0 && p.x - punkte[i - 1].x > luecke) { segmente.push(aktuell); aktuell = []; }
    aktuell.push(p);
  });
  if (aktuell.length) segmente.push(aktuell);

  const linien = s('g');
  for (const se of serien) {
    for (const seg of segmente) {
      const d = seg.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)} ${sy(p[se.schluessel]).toFixed(1)}`).join('');
      if (se.flaeche) {
        const grund = sy(0).toFixed(1);
        const fd = `${d}L${sx(seg[seg.length - 1].x).toFixed(1)} ${grund}L${sx(seg[0].x).toFixed(1)} ${grund}Z`;
        svg.append(s('path', { class: 'd-flaeche', d: fd, fill: `var(--${se.farbe === 'solar' ? 'solar-flaeche' : se.farbe})`, 'fill-opacity': '.17' }));
      }
      linien.append(s('path', { class: 'd-linie', d, stroke: `var(--${se.farbe})` }));
    }
  }
  // Reihenfolge: Netzbezug unten, Solar oben
  [...linien.children].reverse().forEach((c) => linien.append(c));
  svg.append(linien);

  // Fadenkreuz und Punkte
  const kreuz = s('line', { class: 'd-fadenkreuz', y1: r.o, y2: r.o + ph, visibility: 'hidden' });
  const marken = serien.map((se) => s('circle', { class: 'd-punkt', r: 4.5, fill: `var(--${se.farbe})`, visibility: 'hidden' }));
  svg.append(kreuz, ...marken);

  const tt = tooltipElement(ziel);
  ziel.replaceChildren(svg, tt);
  ziel.tabIndex = 0;
  ziel.setAttribute('role', 'group');
  ziel.setAttribute('aria-label', `${beschreibung} Mit den Pfeiltasten links und rechts können Sie einzelne Zeitpunkte ansehen.`);

  let index = -1;
  const zeige = (i, ansage) => {
    if (!punkte.length) return;
    index = Math.max(0, Math.min(punkte.length - 1, i));
    const p = punkte[index];
    const x = sx(p.x);
    kreuz.setAttribute('x1', x); kreuz.setAttribute('x2', x); kreuz.setAttribute('visibility', 'visible');
    serien.forEach((se, k) => {
      marken[k].setAttribute('cx', x);
      marken[k].setAttribute('cy', sy(p[se.schluessel]));
      marken[k].setAttribute('visibility', 'visible');
    });
    const zeilen = tooltip(p).filter(Boolean);
    tt.replaceChildren(h('div', { class: 'tt-zeit', text: `${uhrText(p.x)} Uhr` }),
      ...zeilen.map((zl) => h('div', { class: 'tt-zeile' },
        h('span', { class: zl.farbe ? 'tt-schluessel' : 'tt-leer', style: zl.farbe ? `--farbe: var(--${zl.farbe})` : null }),
        h('span', { class: 'tt-name', text: zl.name }), h('span', { class: 'tt-wert', text: zl.wert }))));
    tt.hidden = false;
    const massstab = ziel.clientWidth / breite;
    const px = x * massstab;
    const w = tt.offsetWidth;
    let links = px < ziel.clientWidth / 2 ? px + 14 : px - 14 - w;
    links = Math.max(0, Math.min(ziel.clientWidth - w, links));
    tt.style.transform = `translate(${links}px, ${-8}px)`;
    if (ansage) ansagen(`${uhrText(p.x)} Uhr: ${zeilen.map((zl) => `${zl.name} ${zl.wert}`).join(', ')}`);
  };
  const verstecke = () => {
    index = -1;
    tt.hidden = true;
    kreuz.setAttribute('visibility', 'hidden');
    marken.forEach((m) => m.setAttribute('visibility', 'hidden'));
  };
  const naechster = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const x = ((clientX - rect.left) / rect.width) * breite;
    const minute = ((x - r.l) / pw) * 1440;
    let lo = 0;
    let hi = punkte.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (punkte[mid].x < minute) lo = mid + 1; else hi = mid; }
    if (lo > 0 && Math.abs(punkte[lo - 1].x - minute) <= Math.abs(punkte[lo].x - minute)) lo -= 1;
    return lo;
  };
  let gedrueckt = false;
  svg.addEventListener('pointerdown', (e) => { gedrueckt = true; zeige(naechster(e.clientX)); });
  svg.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse' || gedrueckt) zeige(naechster(e.clientX)); });
  svg.addEventListener('pointerup', () => { gedrueckt = false; });
  svg.addEventListener('pointercancel', () => { gedrueckt = false; verstecke(); });
  svg.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') verstecke(); });
  ziel.onkeydown = (e) => {
    const schritt = Math.max(1, Math.round(15 / ueblich));
    if (e.key === 'ArrowRight') zeige(index < 0 ? 0 : index + schritt, true);
    else if (e.key === 'ArrowLeft') zeige(index < 0 ? punkte.length - 1 : index - schritt, true);
    else if (e.key === 'Home') zeige(0, true);
    else if (e.key === 'End') zeige(punkte.length - 1, true);
    else if (e.key === 'Escape') verstecke();
    else return;
    e.preventDefault();
  };
  ziel.onblur = verstecke;
}

function balkenPfad(x, y, w, hoehe, radius) {
  const r = Math.min(radius, w / 2, hoehe);
  const unten = y + hoehe;
  return `M${x} ${unten}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${unten}Z`;
}

function balkenDiagramm(ziel, cfg) {
  vorbereiteDiagramm(ziel, () => balkenDiagramm(ziel, cfg));
  const { jahr, monat, tage, schnitt } = cfg;
  const breite = Math.max(240, Math.round(ziel.clientWidth || 320));
  ziel._breite = breite;
  const hoehe = 200;
  const r = { l: 40, r: 40, o: 22, u: 26 };
  const pw = breite - r.l - r.r;
  const ph = hoehe - r.o - r.u;
  const anzahl = tageImMonat(jahr, monat);
  const slot = pw / anzahl;
  const bw = Math.max(3, Math.min(24, slot - 2));
  const y = schoenesMax(Math.max(...tage.map((t) => n(t.pv_kwh))), 1);
  const sy = (v) => r.o + ph - (Math.min(Math.max(0, v), y.max) / y.max) * ph;
  const nachTag = new Map(tage.map((t) => [Number(t.datum.slice(8, 10)), t]));

  const svg = s('svg', { viewBox: `0 0 ${breite} ${hoehe}`, width: breite, height: hoehe, 'aria-hidden': 'true', focusable: 'false' });
  for (let t = 0; t <= y.max + 1e-9; t += y.schritt) {
    svg.append(s('line', { class: t === 0 ? 'd-achse' : 'd-raster', x1: r.l, x2: breite - r.r, y1: sy(t).toFixed(1), y2: sy(t).toFixed(1) }));
    const oberster = t + y.schritt > y.max + 1e-9;
    svg.append(s('text', { class: 'd-tick', x: r.l - 6, y: sy(t) + 4, 'text-anchor': 'end' }, tickText(t) + (oberster ? `${NBSP}kWh` : '')));
  }
  const markierung = s('rect', { class: 'd-auswahl', y: r.o, width: slot, height: ph, rx: 3, visibility: 'hidden' });
  svg.append(markierung);
  const balken = s('g');
  for (let tag = 1; tag <= anzahl; tag += 1) {
    const x = r.l + (tag - 1) * slot + (slot - bw) / 2;
    const t = nachTag.get(tag);
    if ([1, 5, 10, 15, 20, 25, 30].includes(tag)) {
      svg.append(s('text', { class: 'd-tick', x: r.l + (tag - 0.5) * slot, y: hoehe - 6, 'text-anchor': 'middle' }, String(tag)));
    }
    if (!t || !istZahl(t.pv_kwh)) continue;
    const v = n(t.pv_kwh);
    const bh = Math.max(2, sy(0) - sy(v));
    balken.append(s('path', { class: 'd-balken', d: balkenPfad(x, sy(0) - bh, bw, bh, 4), fill: v > 0 ? 'var(--solar-flaeche)' : 'var(--achse)', 'data-tag': tag }));
  }
  svg.append(balken);
  if (istZahl(schnitt) && tage.length >= 2) {
    const ys = sy(schnitt);
    svg.append(s('line', { class: 'd-referenz', x1: r.l, x2: breite - r.r + 2, y1: ys, y2: ys }));
    svg.append(s('text', { class: 'd-referenz-text', x: breite - r.r + 5, y: ys + 4, 'text-anchor': 'start' }, `Ø ${kwhZahl(schnitt)}`));
  }
  const wertText = s('text', {
    class: 'd-balken-wert', visibility: 'hidden',
    'paint-order': 'stroke', stroke: 'var(--flaeche)', 'stroke-width': 3, 'stroke-linejoin': 'round',
  });
  svg.append(wertText);

  ziel.replaceChildren(svg);
  ziel.tabIndex = 0;
  ziel.setAttribute('role', 'group');
  const summeText = tage.length ? `${tage.length} Tage mit Werten, höchster Ertrag ${kwh(Math.max(...tage.map((t) => n(t.pv_kwh))))}.` : '';
  ziel.setAttribute('aria-label', `Ertrag je Tag. ${summeText} Mit den Pfeiltasten links und rechts wählen Sie einen Tag.`);

  const markiere = () => {
    const iso = cfg.auswahl();
    const tag = iso ? Number(iso.slice(8, 10)) : null;
    const t = tag ? nachTag.get(tag) : null;
    for (const b of balken.children) b.style.opacity = tag && Number(b.dataset.tag) !== tag ? '.55' : '1';
    if (!t) { markierung.setAttribute('visibility', 'hidden'); wertText.setAttribute('visibility', 'hidden'); return; }
    markierung.setAttribute('x', r.l + (tag - 1) * slot);
    markierung.setAttribute('visibility', 'visible');
    let xt = r.l + (tag - 0.5) * slot;
    xt = Math.max(r.l + 14, Math.min(breite - r.r - 14, xt));
    wertText.setAttribute('x', xt);
    wertText.setAttribute('y', Math.max(r.o - 5, sy(n(t.pv_kwh)) - 6));
    wertText.textContent = kwhZahl(t.pv_kwh);
    wertText.setAttribute('visibility', 'visible');
  };
  const waehle = (tag, perTaste) => {
    const t = nachTag.get(tag);
    if (!t) return;
    cfg.beimWaehlen(t.datum, perTaste);
    markiere();
  };
  const tagBei = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const x = ((clientX - rect.left) / rect.width) * breite;
    let tag = Math.floor((x - r.l) / slot) + 1;
    tag = Math.max(1, Math.min(anzahl, tag));
    if (nachTag.has(tag)) return tag;
    // nächster Tag mit Daten
    let best = null;
    for (const k of nachTag.keys()) if (best === null || Math.abs(k - tag) < Math.abs(best - tag)) best = k;
    return best;
  };
  let gedrueckt = false;
  svg.addEventListener('pointerdown', (e) => { gedrueckt = true; const t = tagBei(e.clientX); if (t) waehle(t, false); });
  svg.addEventListener('pointermove', (e) => { if (gedrueckt) { const t = tagBei(e.clientX); if (t) waehle(t, false); } });
  svg.addEventListener('pointerup', () => { gedrueckt = false; });
  svg.addEventListener('pointercancel', () => { gedrueckt = false; });
  ziel.onkeydown = (e) => {
    const vorhanden = [...nachTag.keys()].sort((a, b) => a - b);
    const iso = cfg.auswahl();
    const jetzt = iso ? Number(iso.slice(8, 10)) : vorhanden[vorhanden.length - 1];
    const pos = vorhanden.indexOf(jetzt);
    let neu = null;
    if (e.key === 'ArrowRight') neu = vorhanden[Math.min(vorhanden.length - 1, pos + 1)];
    else if (e.key === 'ArrowLeft') neu = vorhanden[Math.max(0, pos - 1)];
    else if (e.key === 'Home') neu = vorhanden[0];
    else if (e.key === 'End') neu = vorhanden[vorhanden.length - 1];
    else if (e.key === 'Enter' && iso) { location.hash = `#heute/${iso}`; e.preventDefault(); return; }
    else return;
    e.preventDefault();
    if (neu) waehle(neu, true);
  };
  markiere();
}

// ======================================================================= Meldungen
const STUFE_NAME = { stoerung: 'Störung', warnung: 'Warnung', info: 'Info' };
const STUFE_RANG = { stoerung: 0, warnung: 1, info: 2 };
const STUFE_ICON = { stoerung: 'stoerung', warnung: 'warnung', info: 'info' };

async function ladeMeldungen() {
  const a = z.anlage;
  if (!a || z.meldungenLaedt === a.id) return;
  z.meldungenLaedt = a.id;
  try {
    const liste = await api(anlagePfad(a, 'meldungen'));
    if (a !== z.anlage) return;
    z.meldungen = Array.isArray(liste) ? liste : [];
    z.meldungenFehler = null;
  } catch (e) {
    if (e instanceof NichtAngemeldet || a !== z.anlage) return;
    z.meldungenFehler = e;
  } finally {
    // Antwort für eine inzwischen abgewählte Anlage zählt nicht
    if (z.meldungenLaedt === a.id) z.meldungenLaedt = null;
    if (a === z.anlage) z.meldungenZeit = Date.now();
  }
  aktualisiereZaehler();
  if (z.ansicht === 'meldungen') zeichneMeldungen();
  if (z.ansicht === 'live') zeichneLiveStoerung();
}

function aktualisiereZaehler() {
  const offen = (z.meldungen || []).filter((m) => !m.erledigt && (m.stufe === 'stoerung' || m.stufe === 'warnung'));
  const stoerungen = offen.filter((m) => m.stufe === 'stoerung').length;
  const zaehler = $('#tab-zaehler');
  const tab = $('#tab-meldungen');
  zaehler.hidden = offen.length === 0;
  zaehler.textContent = String(offen.length);
  zaehler.classList.toggle('nur-warnung', stoerungen === 0);
  const teile = [];
  if (stoerungen) teile.push(`${stoerungen} ${stoerungen === 1 ? 'offene Störung' : 'offene Störungen'}`);
  const warnungen = offen.length - stoerungen;
  if (warnungen) teile.push(`${warnungen} ${warnungen === 1 ? 'Warnung' : 'Warnungen'}`);
  $('#tab-zaehler-text', tab).textContent = teile.length ? `, ${teile.join(', ')}` : '';
}

function zeigeMeldungen() {
  zeichneMeldungen();
  ladeKontakt();
  if (Date.now() - z.meldungenZeit >= 60_000 || !z.meldungen) ladeMeldungen();
}

function sortiereMeldungen(liste) {
  const zeitwert = (m) => parseZeit(m.zeit)?.getTime() || 0;
  return [...liste].sort((a, b) => {
    if (!a.erledigt && !b.erledigt && STUFE_RANG[a.stufe] !== STUFE_RANG[b.stufe]) return (STUFE_RANG[a.stufe] ?? 3) - (STUFE_RANG[b.stufe] ?? 3);
    return zeitwert(b) - zeitwert(a);
  });
}

function skelettMeldung() {
  return h('li', { class: 'meldung skelett-meldung', 'aria-hidden': 'true' },
    skelett('skelett-rund'),
    h('div', {}, skelett('skelett-text lang'), skelett('skelett-text kurz'), skelett('skelett-text')));
}

function meldungElement(m) {
  const stufe = STUFE_NAME[m.stufe] ? m.stufe : 'info';
  const zeit = parseZeit(m.zeit);
  return h('li', { class: `meldung stufe-${stufe} ${m.erledigt ? 'erledigt' : 'offen'}` },
    h('span', { class: 'meldung-icon', html: icon(m.erledigt ? 'haken' : STUFE_ICON[stufe]) }),
    h('div', {},
      h('div', { class: 'meldung-kopf' },
        h('p', { class: 'meldung-titel', text: m.titel || STUFE_NAME[stufe] }),
        h('span', { class: 'abzeichen', text: m.erledigt ? 'Erledigt' : 'Offen' })),
      h('p', { class: 'meldung-zeit' }, `${STUFE_NAME[stufe]} · `, zeit ? h('time', { datetime: zeit.toISOString(), text: meldungZeitText(zeit) }) : ''),
      m.text ? h('p', { class: 'meldung-text', text: m.text }) : null));
}

function zeichneMeldungen() {
  const status = $('#meldungen-status');
  const fehler = $('#meldungen-fehler');
  const listeOffen = $('#meldungen-offen');
  const listeErledigt = $('#meldungen-erledigt');
  fehler.hidden = !(z.meldungenFehler && !z.meldungen);
  const laedt = !z.meldungen && !z.meldungenFehler;
  // Beim Laden: Platzhalter-Karten; „Wird geladen …“ nur für Bildschirmleser
  status.classList.toggle('sr-only', laedt);
  listeOffen.setAttribute('aria-busy', String(laedt));
  if (!z.meldungen) {
    status.textContent = laedt ? 'Wird geladen …' : '';
    listeOffen.replaceChildren(...(laedt ? [skelettMeldung(), skelettMeldung()] : []));
    listeErledigt.replaceChildren();
    $('#meldungen-erledigt-titel').hidden = true;
    return;
  }
  const sortiert = sortiereMeldungen(z.meldungen);
  const offen = sortiert.filter((m) => !m.erledigt);
  const erledigt = sortiert.filter((m) => m.erledigt);
  const stoerungen = offen.filter((m) => m.stufe === 'stoerung').length;
  const warnungen = offen.filter((m) => m.stufe === 'warnung').length;
  if (!offen.length) status.textContent = 'Keine offenen Meldungen.';
  else {
    const teile = [];
    if (stoerungen) teile.push(`${stoerungen} ${stoerungen === 1 ? 'offene Störung' : 'offene Störungen'}`);
    if (warnungen) teile.push(`${warnungen} ${warnungen === 1 ? 'Warnung' : 'Warnungen'}`);
    const rest = offen.length - stoerungen - warnungen;
    if (rest) teile.push(`${rest} ${rest === 1 ? 'Hinweis' : 'Hinweise'}`);
    status.textContent = teile.join(' · ');
  }
  listeOffen.replaceChildren(...(offen.length ? offen.map(meldungElement) : [h('li', { class: 'alles-ok' },
    h('span', { html: icon('haken'), 'aria-hidden': 'true', 'data-icon': 'haken' }),
    h('p', {}, h('strong', { text: 'Alles in Ordnung. ' }), 'Ihre Anlage meldet keine Probleme.'))]));
  listeErledigt.replaceChildren(...erledigt.map(meldungElement));
  $('#meldungen-erledigt-titel').hidden = erledigt.length === 0;
  aktualisiereKontaktLinks();
}

// ----------------------------------------------------------------------- Kontakt
async function ladeKontakt() {
  if (z.kontakt) return z.kontakt;
  try {
    z.kontakt = await api('/api/kontakt');
  } catch (e) {
    if (!(e instanceof NichtAngemeldet)) $('#kontakt-fehler').hidden = false;
    return null;
  }
  $('#kontakt-fehler').hidden = true;
  aktualisiereKontaktLinks();
  return z.kontakt;
}

function aktualisiereKontaktLinks() {
  const k = z.kontakt;
  const tel = $('#kontakt-tel');
  const mail = $('#kontakt-mail');
  const web = $('#kontakt-web');
  if (!k) { tel.hidden = true; mail.hidden = true; web.hidden = true; return; }
  const nummer = String(k.telefon || '').replace(/[^\d+]/g, '');
  tel.hidden = !nummer;
  if (nummer) {
    tel.href = `tel:${nummer}`;
    $('#kontakt-tel-text').textContent = k.telefon;
  }
  mail.hidden = !k.email;
  if (k.email) {
    const a = z.anlage;
    const stoerung = (z.meldungen || []).find((m) => !m.erledigt && m.stufe === 'stoerung');
    const betreff = stoerung ? `Störung: ${stoerung.titel} – ${a?.name || ''}` : `Frage zu meiner PV-Anlage – ${a?.name || ''}`;
    const zeilen = ['Guten Tag,', '', '', '', '---', `Anlage: ${a?.name || ''}`, `Anlagen-Nr.: ${a?.id || ''}`];
    if (stoerung) zeilen.push(`Meldung: ${stoerung.titel} (${meldungZeitText(parseZeit(stoerung.zeit))})`);
    mail.href = `mailto:${encodeURIComponent(k.email).replace('%40', '@')}?subject=${encodeURIComponent(betreff)}&body=${encodeURIComponent(zeilen.join('\n'))}`;
    $('#kontakt-mail-text').textContent = k.email;
  }
  let adresse = String(k.web || '').trim();
  if (adresse && !/^https?:\/\//i.test(adresse)) adresse = `https://${adresse}`;
  let gueltig = false;
  try { gueltig = ['http:', 'https:'].includes(new URL(adresse).protocol); } catch { gueltig = false; }
  web.hidden = !gueltig;
  if (gueltig) {
    web.href = adresse;
    $('#kontakt-web-text').textContent = adresse.replace(/^https?:\/\//i, '').replace(/\/$/, '');
  }
}

async function beiKontaktKnopf() {
  const knopf = $('#kontakt-knopf');
  const offen = knopf.getAttribute('aria-expanded') === 'true';
  knopf.setAttribute('aria-expanded', String(!offen));
  $('#kontakt-optionen').hidden = offen;
  if (!offen) {
    await ladeKontakt();
    const erstes = [...document.querySelectorAll('.kontakt-option')].find((el) => !el.hidden);
    if (erstes && matchMedia('(pointer: fine)').matches) erstes.focus();
  }
}

function zeichneAnlageInfo() {
  const a = z.anlage;
  if (!a) return;
  const zeile = (name, wert) => h('div', { class: 'bilanz-zeile' }, h('dt', { text: name }), h('dd', { text: wert }));
  let seit = '–';
  if (a.inbetriebnahme && /^\d{4}-\d{2}-\d{2}$/.test(a.inbetriebnahme)) seit = fDatumLang.format(isoZuUtc(a.inbetriebnahme));
  $('#anlage-info').replaceChildren(
    zeile('Leistung', istZahl(a.leistung_kwp) ? `${zahl(a.leistung_kwp, 1)}${NBSP}kWp` : '–'),
    zeile('Speicher', istZahl(a.speicher_kwh) && a.speicher_kwh > 0 ? `${zahlKurz(a.speicher_kwh)}${NBSP}kWh` : 'keiner'),
    zeile('Wallbox', a.hat_wallbox ? 'ja' : 'keine'),
    zeile('In Betrieb seit', seit),
    zeile('Standort', a.ort || '–'),
  );
}

function aktualisiereFuss() {
  const teile = ['FIX PV GmbH'];
  if (z.demo) teile.push('Beispieldaten (Demo)');
  $('#app-fuss').textContent = teile.join(' · ');
}

// ======================================================================= Offline, Aktualisierung, Service Worker
function setzeOffline(aus) {
  const banner = $('#offline-banner');
  if (banner) banner.hidden = !aus;
  if (z.offline === aus) return;
  z.offline = aus;
  if (z.ansicht === 'live' && z.anlage && !$('#app').hidden) zeichneLive();
}

function starteTimer() {
  stopTimer();
  timer = setInterval(tick, TICK_MS);
}
function stopTimer() {
  if (timer) clearInterval(timer);
  timer = null;
}

function tick() {
  if (z.angemeldet !== true || document.hidden || !z.anlage) return;
  const jetzt = Date.now();
  const heute = heuteIso();
  if (z.heute !== heute) {
    // Tageswechsel: „Heute“ zeigt ab jetzt den neuen Tag
    const alt = z.heute;
    z.heute = heute;
    if (z.ansicht === 'heute' && z.tag === alt && !leseRoute().param) { z.tag = heute; zeigeTag({ still: true }); }
    zeichneSolarjahr();   // Rückblick-Zeitraum (Dezember/Jänner) und Jahr können wechseln
  }
  if (z.ansicht === 'live') {
    if (jetzt - z.liveZeit >= LIVE_MS - TICK_MS / 2) ladeLive();
    if (gemerktAlter(`${z.anlage.id}|tag|${heute}`) >= TAG_HEUTE_MS) ladeHeuteKurz();
    if (jetzt - z.einblickeZeit >= EINBLICKE_MS) ladeEinblicke();
  }
  if (jetzt - z.meldungenZeit >= MELDUNGEN_MS) ladeMeldungen();
  if (z.ansicht === 'heute' && z.tag === heute && gemerktAlter(`${z.anlage.id}|tag|${heute}`) >= TAG_HEUTE_MS) zeigeTag({ still: true });
  if (z.ansicht === 'monat' && z.monat && monatIso(z.monat.jahr, z.monat.monat) === heute.slice(0, 7)
    && gemerktAlter(`${z.anlage.id}|monat|${heute.slice(0, 7)}`) >= MONAT_AKTUELL_MS) zeigeMonat({ still: true });
}

async function registriereServiceWorker() {
  if (!('serviceWorker' in navigator) || !window.isSecureContext || !navigator.onLine) return;
  try {
    // Das Backend liefert sw.js an der Wurzel aus: Scope „/“, die ganze App startet auch ohne Netz.
    await navigator.serviceWorker.register('/sw.js', { scope: '/' });
  } catch (e) {
    try {
      // Server ohne Wurzel-Route (reiner Dateiserver): wenigstens /static/ steuern
      await navigator.serviceWorker.register('/static/sw.js', { scope: '/static/' });
    } catch {
      console.info('Service Worker nicht registriert:', e && e.message);
    }
  }
}

// ======================================================================= Ereignisse
function bindeEreignisse() {
  $('#login-form').addEventListener('submit', beimLogin);
  $('#passwort-zeigen').innerHTML = icon('auge');
  $('#passwort-zeigen').addEventListener('click', () => {
    const feld = $('#login-passwort');
    const zeigen = feld.type === 'password';
    feld.type = zeigen ? 'text' : 'password';
    const knopf = $('#passwort-zeigen');
    knopf.setAttribute('aria-pressed', String(zeigen));
    knopf.setAttribute('aria-label', zeigen ? 'Passwort verbergen' : 'Passwort anzeigen');
    knopf.innerHTML = icon(zeigen ? 'augeZu' : 'auge');
  });
  $('#demo-ausfuellen').addEventListener('click', () => {
    $('#login-benutzer').value = 'demo';
    $('#login-passwort').value = 'demo';
    $('#login-knopf').focus();
  });
  $('#startbild-nochmal').addEventListener('click', () => {
    $('#startbild-nochmal').hidden = true;
    $('#startbild-abmelden').hidden = true;
    $('#startbild-lader').hidden = false;
    $('#startbild-text').classList.add('sr-only');
    $('#startbild-text').textContent = 'Wird geladen …';
    pruefeSitzung();
  });
  $('#startbild-abmelden').addEventListener('click', () => {
    $('#startbild-abmelden').hidden = true;
    abmelden();
  });

  window.addEventListener('hashchange', () => {
    const ziel = leseRoute();
    mitUebergang(() => zeigeAnsicht(ziel, { fokus: true }), { richtung: richtungZu(ziel.ansicht) });
  });
  // Zurück-Taste bei offener Story: Story schließen (Verlaufseintrag aus oeffneSolarjahr)
  window.addEventListener('popstate', () => {
    if (rueckblick && !history.state?.fixpvRueckblick) schliesseRueckblick();
  });
  // Kurzes haptisches Feedback beim Tab-Wechsel (Android)
  for (const tab of $$('.tab')) {
    tab.addEventListener('click', () => { if (tab.dataset.ansicht !== z.ansicht) tippen(); });
  }
  $('#solarjahr').addEventListener('click', oeffneSolarjahr);
  $('#ios-hinweis-zu').addEventListener('click', schliesseIosHinweis);

  $('#tag-zurueck').addEventListener('click', () => tagBlaettern(-1));
  $('#tag-vor').addEventListener('click', () => tagBlaettern(1));
  $('#monat-zurueck').addEventListener('click', () => monatVerschieben(-1));
  $('#monat-vor').addEventListener('click', () => monatVerschieben(1));
  $('#live-nochmal').addEventListener('click', () => { z.liveZeit = 0; ladeLive(); });
  for (const knopf of document.querySelectorAll('[data-nochmal]')) {
    knopf.addEventListener('click', () => {
      const was = knopf.dataset.nochmal;
      if (was === 'tag') zeigeTag();
      else if (was === 'monat') zeigeMonat();
      else if (was === 'meldungen') { z.meldungenZeit = 0; ladeMeldungen(); }
    });
  }
  $('#kontakt-knopf').addEventListener('click', beiKontaktKnopf);
  $('#abmelden').addEventListener('click', abmelden);

  window.addEventListener('online', () => {
    setzeOffline(false);
    z.liveZeit = 0;
    // Start war ohne Netz gescheitert: automatisch erneut versuchen
    if (!$('#startbild').hidden && !$('#startbild-nochmal').hidden) $('#startbild-nochmal').click();
    else tick();
  });
  window.addEventListener('offline', () => setzeOffline(true));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
  const kopf = $('.kopf');
  window.addEventListener('scroll', () => { kopf.style.setProperty('--kopf-linie', window.scrollY > 4 ? '1' : '0'); }, { passive: true });
  document.addEventListener('keydown', (e) => {
    // Pfeiltasten blättern Tag/Monat – nur wenn nichts Bedienbares den Fokus hat
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const ziel = document.activeElement;
    if (ziel && ziel !== document.body && !ziel.classList.contains('ansicht-titel')) return;
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const richtung = e.key === 'ArrowLeft' ? -1 : 1;
    if (z.ansicht === 'heute') { const k = $(richtung < 0 ? '#tag-zurueck' : '#tag-vor'); if (!k.disabled) tagBlaettern(richtung); }
    else if (z.ansicht === 'monat') { const k = $(richtung < 0 ? '#monat-zurueck' : '#monat-vor'); if (!k.disabled) monatVerschieben(richtung); }
  });
}

function tagBlaettern(delta) {
  z.tag = gueltigerTag(isoPlus(z.tag, delta));
  setzeRoute(z.tag === heuteIso() ? '#heute' : `#heute/${z.tag}`);
  zeigeTag();
}

start();
