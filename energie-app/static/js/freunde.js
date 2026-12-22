/* FIX PV Energie-App – Freunde (VERTRAG-GEMEINSCHAFT.md 7.2, 8.1, 8.3, 8.6)

   Schnittstelle:
     zeichneFreunde(container, { api, anlagen, imBlatt }) → Promise<void>
       Freunde in `container` (ersetzt den Inhalt). `api` ist die Abruf-Funktion der App
       (api(pfad, { methode, json }) → JSON | null, Fehler mit .status und deutschem Text), `anlagen` die
       Liste aus /api/anlagen. Optional `beiEinstellungen(neu, alt)`: wird nach dem Speichern der
       Einstellungen gerufen (die Einblicke holen dann Vergleich und Hinweise neu). `imBlatt`: ohne
       Kartenrahmen und Augenbraue (das Blatt „Freunde“ trägt den Titel).
     freundeBlattOeffnen(ausloeser, { api, anlagen, beiEinstellungen }) → Blatt
       Blatt „Freunde“ (Liste, Einladen, offene Einladungen, Einstellungen). Seit der ruhigen Live-Ansicht
       (8.6) stehen die Freunde nicht mehr in den Einblicken; die Stufen-Karte öffnet dieses Blatt.
     freundeBeobachten(fn, { api }) → abmelden()
       fn({ verfuegbar, anzahl }) sofort und nach jeder Änderung (Knopf „Freunde 4“ der Stufen-Karte);
       anzahl ist null, solange nichts geladen ist. Lädt /api/freunde, wenn der Stand älter als 5 Minuten ist.
     einladungOeffnen(code, { api }) → Promise<void>
       Dialog „Einladung von …“ (Annehmen · Ablehnen). Das Versprechen erfüllt sich, sobald der Dialog
       steht (oder der Fehlertext gezeigt wird).
     einstellungenOeffnen(ausloeser, { api, anlagen, beiEinstellungen }) → Promise<void>
     freundeZuruecksetzen()       vergisst den Zwischenstand (Abmelden, Anlagenwechsel)
     freundeBlaetterSchliessen()  schließt das Blatt „Freunde“ und alle daraus geöffneten Blätter sofort
     blatt({ titel, augenbraue, klasse, schliessenKnopf })   Blatt von unten (auch für einblicke.js)

   Datenschutz und Sicherheit: Einladungscodes stehen nur im Anker und im POST-Körper, nie im Pfad, nie im
   Speicher des Geräts. Alle Texte als Textknoten, kein innerHTML. Freunde sehen nur Stufen (und Werte, wenn
   der Freund sie freigibt); die Karte zeigt keine Rangfolge (Sortierung nach Name), keine Bilder.

   Gestaltung (8.3, 8.6): im Blatt „Freunde“ ohne Kartenrahmen; je Freund Name 15/600 (eine Zeile, voller
   Name im aria-label), „Befreundet seit …“ 13/500, je Anlage ein Raster aus Kategorie, Stufenwort und Marke
   (mit Werten zusätzlich der Wert); höchstens 5 Freunde sichtbar. Knöpfe sekundär (.knopf-zweit); in den
   Dialogen trägt genau eine Hauptaktion das Grün. Dialoge sind native <dialog> wie die Meilenstein-Blätter;
   Einladen, Einstellungen und ein Freund öffnen sich über dem Blatt „Freunde“ und geben den Fokus dorthin
   zurück. */

import { TZ, h, s, monatName, uhrzeit, tippen, reduzierteBewegung } from './format.js';
import { stufenMarke, stufenName, stufenPlatz } from './stufenmarke.js';

const NBSP = '\u00A0';
const FRISCH_MS = 5 * 60_000;            // /api/freunde höchstens alle 5 Minuten neu holen
const SICHTBAR = 5;                      // höchstens 5 Freunde ohne „Alle anzeigen“
const MELDUNG_MS = 6000;
const CODE_MUSTER = /^[A-Za-z0-9_-]{24}$/;
const FEHLER_EINGABE = 'Bitte prüfen Sie Ihre Eingaben.';
const FEHLER_ALLGEMEIN = 'Das hat nicht geklappt. Bitte versuchen Sie es später noch einmal.';
const KATEGORIE_REIHE = ['unabhaengigkeit', 'direktnutzung', 'winter', 'lebensleistung', 'solar_laden'];

let idZaehler = 0;
const neueId = (teil) => `fr-${teil}-${++idZaehler}`;
const istIsoDatum = (w) => typeof w === 'string' && /^\d{4}-\d{2}-\d{2}/.test(w);

// ======================================================================= Datum (Wiener Zeit)

const fTagMonat = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, day: 'numeric', month: 'long' });
/** "2026-03-16" → "März 2026" */
function monatJahr(iso) {
  if (!istIsoDatum(iso)) return '';
  const [j, m] = iso.split('-').map(Number);
  return `${monatName(m)} ${j}`;
}
/** "2026-12-21" → "21. Dezember" (Kalenderdatum ohne Zeitzone) */
function tagMonat(iso) {
  if (!istIsoDatum(iso)) return '';
  const [, m, t] = iso.slice(0, 10).split('-').map(Number);
  return `${t}. ${monatName(m)}`;
}
/** Zeitstempel mit Versatz → "28. Dezember" in Wiener Zeit */
function tagMonatZeit(iso) {
  const d = new Date(String(iso || ''));
  return Number.isNaN(d.getTime()) ? '' : fTagMonat.format(d);
}

/** Fehler der App-API als Satz: deutscher Text vom Server, sonst die Sätze aus 7.2. */
function fehlerText(e) {
  const text = String(e?.message || '').trim();
  if (e?.status > 0 && text && !/^Fehler \d+$/.test(text)) return text;
  return e?.status === 422 ? FEHLER_EINGABE : FEHLER_ALLGEMEIN;
}

// ======================================================================= Symbole (24er Raster, 1,5 px)

const IKONEN = {
  schliessen: ['m6.75 6.75 10.5 10.5M17.25 6.75l-10.5 10.5'],
  teilen: ['M12 14.5V3.75M7.9 7.6 12 3.5l4.1 4.1',
    'M8.25 10.5H6.75a1.75 1.75 0 0 0-1.75 1.75v6.5c0 .97.78 1.75 1.75 1.75h10.5c.97 0 1.75-.78 1.75-1.75v-6.5c0-.97-.78-1.75-1.75-1.75h-1.5'],
  rechts: ['m9.75 6 6 6-6 6'],
  runter: ['m6.75 9.5 5.25 5.25 5.25-5.25'],
  kopieren: ['M9.25 8.25V5.75c0-.97.78-1.75 1.75-1.75h7.25c.97 0 1.75.78 1.75 1.75V13c0 .97-.78 1.75-1.75 1.75h-2.5',
    'M4 11c0-.97.78-1.75 1.75-1.75H13c.97 0 1.75.78 1.75 1.75v7.25c0 .97-.78 1.75-1.75 1.75H5.75C4.78 20 4 19.22 4 18.25z'],
};
function ikon(name, klasse = '') {
  return s('svg', {
    viewBox: '0 0 24 24', class: `fr-ikon ${klasse}`.trim(), 'aria-hidden': 'true', focusable: 'false',
  }, (IKONEN[name] || []).map((d) => s('path', { d })));
}

// ======================================================================= Ansage für Bildschirmleser

let ansageEl = null;
function ansagen(text) {
  if (!ansageEl || !ansageEl.isConnected) {
    ansageEl = h('div', { class: 'fr-sr', 'aria-live': 'polite', 'aria-atomic': 'true' });
    document.body.append(ansageEl);
  }
  ansageEl.textContent = '';
  setTimeout(() => { ansageEl.textContent = text; }, 60);
}

// ======================================================================= Blatt (Dialog von unten)

/**
 * Blatt von unten als natives <dialog> wie die Meilenstein-Details: Esc und Klick auf den Hintergrund
 * schließen, der Fokus bleibt im Dialog und kehrt danach zum Auslöser zurück, am Griff herunterziehen
 * schließt. Das Blatt hängt sich beim Öffnen an <body> und entfernt sich nach dem Schließen.
 */
export function blatt({ titel = '', augenbraue = '', klasse = '', schliessenKnopf = true } = {}) {
  const titelId = neueId('blatt');
  const zu = h('button', { type: 'button', class: 'eb-blatt-zu', 'aria-label': 'Schließen' }, ikon('schliessen'));
  const griff = h('div', { class: 'eb-blatt-griff', 'aria-hidden': 'true' }, h('span'));
  const titelEl = h('h2', { id: titelId, class: 'eb-blatt-titel', text: titel });
  const inhalt = h('div', { class: 'fr-blatt-inhalt' });
  const fertig = h('button', { type: 'button', class: 'eb-blatt-fertig', text: 'Schließen', hidden: !schliessenKnopf });
  const dlg = h('dialog', { class: `eb-blatt fr-blatt ${klasse}`.trim(), 'aria-labelledby': titelId },
    h('div', { class: 'eb-blatt-innen' }, griff, zu,
      augenbraue ? h('p', { class: 'eb-augenbraue eb-blatt-ueber fr-blatt-ueber', text: augenbraue }) : null,
      titelEl, inhalt, fertig));

  let ausloeser = null;
  let timer = null;
  const beimZu = [];
  /** sofort === true: ohne Ausblenden (Abmelden, Anlagenwechsel); als Klick-Handler kommt ein Ereignis an. */
  function schliessen(sofort = false) {
    if (!dlg.open) return;
    if (sofort === true || reduzierteBewegung()) { dlg.close(); return; }
    if (dlg.classList.contains('eb-schliesst')) return;
    dlg.classList.add('eb-schliesst');
    timer = setTimeout(() => dlg.close(), 200);
  }
  dlg.addEventListener('cancel', (ev) => { ev.preventDefault(); schliessen(); });
  dlg.addEventListener('close', () => {
    clearTimeout(timer);
    dlg.classList.remove('eb-schliesst', 'eb-zieht');
    dlg.style.removeProperty('transform');
    const ziel = ausloeser;
    ausloeser = null;
    dlg.remove();
    for (const f of beimZu.splice(0)) { try { f(); } catch { /* weiter */ } }
    const ersatz = typeof ziel === 'function' ? ziel() : ziel;
    if (ersatz && ersatz.isConnected) ersatz.focus();
  });
  dlg.addEventListener('click', (ev) => { if (ev.target === dlg) schliessen(); });
  zu.addEventListener('click', () => schliessen());
  fertig.addEventListener('click', () => schliessen());
  herunterziehen(griff, dlg, schliessen);

  return {
    dlg, titelEl, inhalt, fertig,
    /** ausloeser: Element (oder Funktion, die eines liefert), das nach dem Schließen den Fokus bekommt */
    oeffne(ausloeserEl = null, fokus = null) {
      ausloeser = ausloeserEl;
      if (!dlg.isConnected) document.body.append(dlg);
      if (!dlg.open) dlg.showModal();
      (fokus || zu).focus();
    },
    schliessen,
    beimSchliessen(f) { beimZu.push(f); },
    /** Ziel für den Fokus nach dem Schließen ändern (null: keiner, z. B. beim Wechsel in eine andere Ansicht) */
    fokusNach(el) { ausloeser = el; },
  };
}

/** Blatt am Griff nach unten ziehen: ab 80 px (oder schnellem Wisch) schließen, sonst zurückgleiten. */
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
    if (dy > 80 || (dy > 24 && dy / Math.max(performance.now() - zeit, 1) > 0.6)) { schliessen(); return; }
    dlg.style.removeProperty('transform');
  };
  griff.addEventListener('pointerup', loslassen);
  griff.addEventListener('pointercancel', loslassen);
}

/* Blätter der Freunde-Oberfläche (Freunde, Einladen, Einstellungen, ein Freund, Rückfrage): Beim Abmelden
   oder Anlagenwechsel schließen sie sofort (freundeBlaetterSchliessen, aus einblicke.js). Das Blatt
   „Einladung von …“ gehört nicht dazu: Es öffnet sich nach der Anmeldung, unabhängig von den Einblicken. */
const offeneBlaetter = new Set();
function merkeBlatt(b) {
  offeneBlaetter.add(b);
  b.beimSchliessen(() => offeneBlaetter.delete(b));
  return b;
}
export function freundeBlaetterSchliessen() {
  for (const b of [...offeneBlaetter].reverse()) {
    try { b.fokusNach?.(null); b.schliessen(true); } catch { /* weiter */ }
  }
  offeneBlaetter.clear();
}

/** Rückfrage als kleiner Dialog in der Mitte (z. B. „Freundschaft … beenden?“). Ergebnis true = Ja. */
function rueckfrage({ titel, text, ja, nein }) {
  return new Promise((fertig) => {
    const titelId = neueId('frage');
    const textId = neueId('frage-text');
    const jaKnopf = h('button', { type: 'button', class: 'knopf knopf-zweit fr-frage-ja', text: ja });
    const neinKnopf = h('button', { type: 'button', class: 'knopf knopf-zweit', text: nein });
    const dlg = h('dialog', { class: 'fr-frage', role: 'alertdialog', 'aria-labelledby': titelId, 'aria-describedby': textId },
      h('h2', { id: titelId, class: 'fr-frage-titel', text: titel }),
      h('p', { id: textId, class: 'fr-frage-text', text }),
      h('div', { class: 'fr-frage-knoepfe' }, jaKnopf, neinKnopf));
    let ergebnis = false;
    const vorher = document.activeElement;
    const eintrag = { schliessen: () => { if (dlg.open) dlg.close(); } };
    offeneBlaetter.add(eintrag);
    dlg.addEventListener('close', () => {
      offeneBlaetter.delete(eintrag);
      dlg.remove();
      if (vorher && vorher.isConnected && !ergebnis) vorher.focus();
      fertig(ergebnis);
    });
    jaKnopf.addEventListener('click', () => { ergebnis = true; tippen(); dlg.close(); });
    neinKnopf.addEventListener('click', () => dlg.close());
    dlg.addEventListener('click', (ev) => { if (ev.target === dlg) dlg.close(); });
    document.body.append(dlg);
    dlg.showModal();
    neinKnopf.focus();
  });
}

// ======================================================================= Zwischenstand und Karten

const stand = { daten: null, zeit: 0, verboten: false, fehler: null, laeuft: null, api: null, meldung: null };
const karten = new Map();   // container → { api, anlagen, beiEinstellungen, offen, imBlatt }
const beobachter = new Set();   // fn({ verfuegbar, anzahl }) – Knopf „Freunde“ der Stufen-Karte

/** Vergisst Freunde und Einladungen (beim Abmelden, damit das nächste Konto nichts Fremdes sieht). */
export function freundeZuruecksetzen() {
  Object.assign(stand, { daten: null, zeit: 0, verboten: false, fehler: null, laeuft: null, api: null, meldung: null });
  for (const [container] of karten) if (!container.isConnected) karten.delete(container);
}

/**
 * Zeichnet die Freunde in `container`. Hat das Konto keine Freunde (403, Zugriff "*"), bleibt der
 * Container leer und `hidden` (im Blatt steht dann ein Satz). Ruft /api/freunde höchstens alle 5 Minuten
 * neu ab; dazwischen zeichnet sie sofort aus dem Zwischenstand (kein Flackern beim Neuzeichnen).
 * @param {HTMLElement} container
 * @param {{api: Function, anlagen?: object[], beiEinstellungen?: Function, imBlatt?: boolean}} optionen
 */
export async function zeichneFreunde(container, { api = null, anlagen = [], beiEinstellungen = null, imBlatt = false } = {}) {
  if (!container) return;
  if (typeof api !== 'function') {
    karten.delete(container);
    container.replaceChildren();
    container.hidden = true;
    return;
  }
  const alt = karten.get(container);
  karten.set(container, {
    api, anlagen: Array.isArray(anlagen) ? anlagen : [], beiEinstellungen, offen: alt?.offen ?? false, imBlatt: !!imBlatt,
  });
  if (stand.api !== api) freundeZuruecksetzen();
  stand.api = api;
  zeichneKarte(container);
  if (!stand.verboten && Date.now() - stand.zeit >= FRISCH_MS) await laden(api);
}

/** Kurzstand für den Knopf „Freunde“: verfuegbar (kein 403, kein Fehler ohne Daten), anzahl (null: lädt). */
function ueberblick() {
  return {
    verfuegbar: !stand.verboten && !(stand.fehler && !stand.daten),
    anzahl: stand.daten ? stand.daten.freunde.length : null,
  };
}

/**
 * Meldet fn({ verfuegbar, anzahl }) sofort und nach jeder Änderung (Laden, Annehmen, Beenden). Lädt
 * /api/freunde, wenn der Stand älter als 5 Minuten ist. Ergebnis: Funktion zum Abmelden.
 */
export function freundeBeobachten(fn, { api = null } = {}) {
  if (typeof api !== 'function' || typeof fn !== 'function') return () => {};
  if (stand.api !== api) freundeZuruecksetzen();
  stand.api = api;
  beobachter.add(fn);
  try { fn(ueberblick()); } catch { /* weiter */ }
  if (!stand.verboten && !stand.laeuft && Date.now() - stand.zeit >= FRISCH_MS) laden(api).catch(() => {});
  return () => { beobachter.delete(fn); };
}

/**
 * Blatt „Freunde“ (8.6): Liste, Freunde einladen, offene Einladungen, Einstellungen. Einladen, Einstellungen
 * und ein Freund öffnen sich darüber; Schließen gibt den Fokus an `ausloeser` (Element oder Funktion).
 */
export function freundeBlattOeffnen(ausloeser, { api = null, anlagen = [], beiEinstellungen = null } = {}) {
  if (typeof api !== 'function') return null;
  const b = merkeBlatt(blatt({ titel: 'Freunde', augenbraue: 'Ihre Stufen', klasse: 'fr-blatt-freunde' }));
  const platz = h('div', { class: 'fr-platz' });
  b.inhalt.append(platz);
  b.beimSchliessen(() => karten.delete(platz));
  b.oeffne(ausloeser);
  zeichneFreunde(platz, { api, anlagen, beiEinstellungen, imBlatt: true }).catch(() => {});
  return b;
}

function laden(api) {
  if (stand.laeuft) return stand.laeuft;
  const lauf = (async () => {
    try {
      const d = await api('/api/freunde');
      if (stand.laeuft !== lauf) return;   // inzwischen zurückgesetzt (Abmelden)
      stand.daten = normalisieren(d);
      stand.verboten = false;
      stand.fehler = null;
    } catch (e) {
      if (stand.laeuft !== lauf) return;
      if (e?.status === 403) stand.verboten = true;
      stand.fehler = e;
    } finally {
      if (stand.laeuft === lauf) {
        stand.zeit = Date.now();
        stand.laeuft = null;
      }
    }
    alleNeu();
  })();
  stand.laeuft = lauf;
  return lauf;
}

/** Antwort prüfen und ordnen: Freunde nach Name (de), Stufen in fester Reihenfolge, nie Gemeinschaft. */
function normalisieren(d) {
  const freunde = (Array.isArray(d?.freunde) ? d.freunde : [])
    .filter((f) => f && typeof f.kennung === 'string' && typeof f.anzeigename === 'string')
    .map((f) => ({
      ...f,
      anlagen: (Array.isArray(f.anlagen) ? f.anlagen : []).filter(Boolean).map((a) => ({
        ...a,
        stufen: (Array.isArray(a.stufen) ? a.stufen : [])
          .filter((st) => st && st.kategorie !== 'gemeinschaft' && st.name)
          .sort((x, y) => rang(x.kategorie) - rang(y.kategorie)),
      })),
    }))
    .sort((x, y) => x.anzeigename.localeCompare(y.anzeigename, 'de'));
  return {
    ich: { kennung: String(d?.ich?.kennung || ''), anzeigename: String(d?.ich?.anzeigename || '') },
    freunde,
    einladungen: (Array.isArray(d?.einladungen) ? d.einladungen : []).filter((e) => e && typeof e.id === 'string'),
    grenzen: d?.grenzen || {},
  };
}
const rang = (k) => { const i = KATEGORIE_REIHE.indexOf(k); return i < 0 ? 99 : i; };

function alleNeu(fokus = null) {
  for (const [container] of karten) {
    if (container.isConnected) zeichneKarte(container, fokus);
    else karten.delete(container);
  }
  const kurz = ueberblick();
  for (const f of [...beobachter]) { try { f(kurz); } catch { /* weiter */ } }
}

function meldung(text) {
  stand.meldung = { text, bis: Date.now() + MELDUNG_MS };
  ansagen(text);
  setTimeout(() => {
    if (stand.meldung && Date.now() >= stand.meldung.bis) {
      stand.meldung = null;
      for (const [container] of karten) container.querySelector('.fr-meldung')?.replaceChildren();
    }
  }, MELDUNG_MS + 50);
}

// ======================================================================= Karte

function zeichneKarte(container, fokusSchluessel = null) {
  const ctx = karten.get(container);
  if (!ctx) return;
  if (stand.verboten || (!stand.daten && stand.fehler)) {
    if (ctx.imBlatt) {                    // im Blatt nie leer: ein Satz statt der Liste
      container.hidden = false;
      container.replaceChildren(h('p', { class: 'fr-text', text: FEHLER_ALLGEMEIN }));
      return;
    }
    container.replaceChildren();
    container.hidden = true;
    return;
  }
  // Fokus über das Neuzeichnen retten (gleicher data-fr-fokus, sonst der gewünschte Ersatz)
  const aktiv = document.activeElement;
  const bisher = container.contains(aktiv) ? aktiv.closest('[data-fr-fokus]')?.dataset.frFokus : null;

  container.hidden = false;
  // Im Blatt trägt das Blatt den Titel „Freunde“; die Liste steht ohne Kartenrahmen darin.
  const titelId = neueId('titel');
  const karte = ctx.imBlatt
    ? h('div', { class: 'fr fr-im-blatt' })
    : h('section', { class: 'eb-karte fr', 'aria-labelledby': titelId },
      h('div', { class: 'eb-kopfzeile' }, h('h3', { id: titelId, class: 'eb-augenbraue', text: 'Freunde' })));
  if (!stand.daten) {
    karte.setAttribute('aria-busy', 'true');
    karte.append(h('div', { class: 'fr-laedt', 'aria-hidden': 'true' },
      h('span', { class: 'skelett skelett-text' }), h('span', { class: 'skelett skelett-text kurz' })));
    container.replaceChildren(karte);
    return;
  }

  const d = stand.daten;
  if (!d.freunde.length) {
    karte.append(h('p', { class: 'fr-leer', text: 'Vergleichen Sie Ihre Stufen mit Freunden. Jede Seite sieht nur, was die andere freigibt.' }));
  } else {
    const listeId = neueId('liste');
    const ul = h('ul', { id: listeId, class: 'fr-liste', role: 'list' });
    d.freunde.forEach((f, i) => {
      ul.append(h('li', { class: 'fr-freund', hidden: i >= SICHTBAR && !ctx.offen }, freundBlock(f, container)));
    });
    karte.append(ul);
    if (d.freunde.length > SICHTBAR) {
      const text = (auf) => (auf ? 'Weniger anzeigen' : `Alle ${d.freunde.length} anzeigen`);
      const beschriftung = h('span', { text: text(ctx.offen) });
      const alle = h('button', {
        type: 'button', class: 'fr-alle', 'aria-expanded': String(ctx.offen), 'aria-controls': listeId, 'data-fr-fokus': 'alle',
      }, beschriftung, ikon('runter'));
      alle.addEventListener('click', () => {
        ctx.offen = !ctx.offen;
        alle.setAttribute('aria-expanded', String(ctx.offen));
        beschriftung.textContent = text(ctx.offen);
        [...ul.children].forEach((li, i) => { if (i >= SICHTBAR) li.hidden = !ctx.offen; });
        tippen();
      });
      karte.append(alle);
    }
  }

  const einladen = h('button', {
    type: 'button', class: 'knopf knopf-zweit fr-knopf', 'aria-haspopup': 'dialog', 'data-fr-fokus': 'einladen', text: 'Freunde einladen',
  });
  const einstellungen = h('button', {
    type: 'button', class: 'knopf knopf-zweit fr-knopf', 'aria-haspopup': 'dialog', 'data-fr-fokus': 'einstellungen', text: 'Einstellungen',
  });
  einladen.addEventListener('click', () => { tippen(); einladenOeffnen(container); });
  einstellungen.addEventListener('click', () => { tippen(); einstellungenOeffnen(() => fokusIn(container, 'einstellungen'), ctx); });
  karte.append(h('div', { class: 'fr-knoepfe' }, einladen, einstellungen));

  if (d.einladungen.length) karte.append(offeneEinladungen(d.einladungen, container));
  const aktuell = stand.meldung && Date.now() < stand.meldung.bis ? stand.meldung.text : '';
  karte.append(h('p', { class: 'fr-meldung', role: 'status' }, aktuell));

  container.replaceChildren(karte);
  const ziel = fokusSchluessel || bisher;
  if (ziel && (bisher || container.contains(document.activeElement) || document.activeElement === document.body)) {
    fokusIn(container, ziel, 'einladen')?.focus();
  }
}

function fokusIn(container, schluessel, ersatz = null) {
  return container.querySelector(`[data-fr-fokus="${CSS.escape(schluessel)}"]`)
    || (ersatz ? container.querySelector(`[data-fr-fokus="${CSS.escape(ersatz)}"]`) : null);
}

/** Ein Freund: Kopf (öffnet die Details), Hinweis ohne Werte, je Anlage ein Raster der Stufen. */
function freundBlock(f, container) {
  const seit = monatJahr(f.seit);
  const kopf = h('button', {
    type: 'button', class: 'fr-kopf', 'aria-haspopup': 'dialog', 'data-fr-fokus': `freund-${f.kennung}`,
    'aria-label': [f.anzeigename, f.fiktiv ? 'Beispiel' : '', seit ? `Befreundet seit ${seit}` : ''].filter(Boolean).join(', '),
  },
  // Leerzeichen zwischen den Teilen: sichtbarer Text = aria-label ohne Kommas (WCAG 2.5.3)
  h('span', { class: 'fr-kopf-zeile' },
    h('span', { class: 'fr-name', text: f.anzeigename }),
    f.fiktiv ? [' ', h('span', { class: 'fr-beispiel', text: 'Beispiel' })] : null),
  seit ? [' ', h('span', { class: 'fr-seit', text: `Befreundet seit ${seit}` })] : null,
  ikon('rechts', 'fr-pfeil'));
  kopf.addEventListener('click', () => { tippen(); freundOeffnen(f, container); });
  return [kopf, ...freundInhalt(f, { klein: true })];
}

/** Hinweis und Raster eines Freundes (Karte und Detail). */
function freundInhalt(f, { klein = false } = {}) {
  const teile = [];
  if (!f.werte_sichtbar) teile.push(h('p', { class: 'fr-hinweis', text: 'Teilt nur Stufen, keine Werte.' }));
  const mehrere = f.anlagen.length > 1;
  for (const a of f.anlagen) {
    const kopfText = [mehrere || !klein ? a.bezeichnung : '', istIsoDatum(a.stand) ? `Stand ${tagMonat(a.stand)}` : '']
      .filter(Boolean).join(' · ');
    const block = h('div', { class: 'fr-anlage' },
      kopfText ? h('p', { class: 'fr-anlage-kopf', text: kopfText }) : null);
    if (!istIsoDatum(a.stand) || !a.stufen.length) {
      block.append(h('p', { class: 'fr-keine', text: 'Noch keine Stufen sichtbar.' }));
    } else {
      block.append(h('dl', { class: 'fr-raster' }, a.stufen.map((st) => rasterZelle(st, f.werte_sichtbar))));
    }
    teile.push(block);
  }
  return teile;
}

/** Zelle: Kategorie, darunter Stufenwort mit Marke, darunter (nur mit Freigabe) der Wert. */
function rasterZelle(st, werte) {
  const platz = stufenPlatz(st.stufe);
  const vorl = !!st.vorlaeufig && platz > 0;
  // Das Wort ist für die Augen; vorgelesen wird die Marke („Stufe Silber, 2 von 5“), sonst doppelt.
  // Ohne Stufe steht nur der Satz (eine leere Marke darunter wirkte in der schmalen Zelle wie ein Rest).
  const marke = platz ? stufenMarke(st.stufe, st.stufe_nummer, { vorlaeufig: vorl }) : null;
  const wort = platz ? `${stufenName(st.stufe)}${vorl ? ', vorläufig' : ''}` : 'Noch keine Stufe';
  return h('div', { class: `fr-zelle stufe-${platz ? st.stufe : 'keine'}${vorl ? ' eb-vorlaeufig' : ''}` },
    h('dt', { class: 'fr-kategorie', text: st.name }),
    h('dd', { class: 'fr-stufe' },
      h('span', { class: `fr-stufe-wort${platz ? '' : ' fr-stufe-ohne'}`, 'aria-hidden': platz ? 'true' : null, text: wort }),
      marke),
    werte && st.wert_text ? h('dd', { class: 'fr-wert', text: String(st.wert_text) }) : null);
}

/** Details eines Freundes als Blatt, mit „Freundschaft beenden“. */
function freundOeffnen(f, container) {
  const seit = monatJahr(f.seit);
  const b = merkeBlatt(blatt({ titel: f.anzeigename, augenbraue: 'Freunde', klasse: 'fr-blatt-freund' }));
  const beenden = h('button', { type: 'button', class: 'knopf knopf-zweit fr-beenden', text: 'Freundschaft beenden' });
  b.inhalt.append(
    h('p', { class: 'fr-blatt-unter' },
      seit ? `Befreundet seit ${seit}` : '', f.fiktiv ? h('span', { class: 'fr-beispiel', text: 'Beispiel' }) : null),
    ...freundInhalt(f),
    beenden);
  beenden.addEventListener('click', async () => {
    const ja = await rueckfrage({
      titel: `Freundschaft mit ${f.anzeigename} beenden?`,
      text: 'Sie sehen dann gegenseitig keine Stufen mehr. Sie können jederzeit neu einladen.',
      ja: 'Beenden', nein: 'Abbrechen',
    });
    if (!ja) return;
    beenden.disabled = true;
    const api = karten.get(container)?.api || stand.api;
    try {
      await api(`/api/freunde/${encodeURIComponent(f.kennung)}`, { methode: 'DELETE' });
      entferneFreund(f.kennung);
      b.schliessen();
      meldung('Freundschaft beendet.');
      alleNeu('einladen');
    } catch (e) {
      if (e?.status === 404) {             // gibt es nicht mehr: trotzdem aus der Liste nehmen
        entferneFreund(f.kennung);
        b.schliessen();
        meldung(fehlerText(e));
        alleNeu('einladen');
        return;
      }
      beenden.disabled = false;
      zeigeFehler(b.inhalt, fehlerText(e));
    }
  });
  b.oeffne(() => fokusIn(container, `freund-${f.kennung}`, 'einladen'));
}

function entferneFreund(kennung) {
  if (stand.daten) stand.daten.freunde = stand.daten.freunde.filter((x) => x.kennung !== kennung);
}

function zeigeFehler(wurzel, text) {
  let el = wurzel.querySelector(':scope > .fr-fehler');
  if (!el) {
    el = h('p', { class: 'fr-fehler', role: 'alert' });
    wurzel.append(el);
  }
  el.textContent = text;
}

// ----------------------------------------------------------------------- Offene Einladungen

function offeneEinladungen(liste, container) {
  const titelId = neueId('einladungen');
  const ul = h('ul', { class: 'fr-einladungen', role: 'list', 'aria-labelledby': titelId });
  for (const e of liste) {
    const bis = tagMonatZeit(e.ablauf);
    const uhr = uhrzeit(e.ablauf);
    const loeschen = h('button', {
      type: 'button', class: 'fr-loeschen', 'data-fr-fokus': `einladung-${e.id}`,
      'aria-label': `Einladung vom ${tagMonatZeit(e.erstellt) || bis} löschen`, text: 'Löschen',
    });
    loeschen.addEventListener('click', () => einladungLoeschen(e, loeschen, container));
    ul.append(h('li', { class: 'fr-einladung' },
      h('span', { class: 'fr-einladung-text', text: bis ? `Gültig bis ${bis}, ${uhr}${NBSP}Uhr` : 'Offen' }),
      loeschen));
  }
  return h('div', { class: 'fr-offen' }, h('h4', { id: titelId, class: 'fr-offen-titel', text: 'Offene Einladungen' }), ul);
}

async function einladungLoeschen(e, knopf, container) {
  const ctx = karten.get(container);
  knopf.disabled = true;
  tippen();
  const liste = stand.daten?.einladungen || [];
  const i = liste.findIndex((x) => x.id === e.id);
  const naechste = liste[i + 1] || liste[i - 1];
  try {
    await ctx.api(`/api/freunde/einladungen/${encodeURIComponent(e.id)}`, { methode: 'DELETE' });
  } catch (fehler) {
    if (fehler?.status !== 404) {
      knopf.disabled = false;
      meldung(fehlerText(fehler));
      alleNeu(`einladung-${e.id}`);
      return;
    }
  }
  if (stand.daten) stand.daten.einladungen = stand.daten.einladungen.filter((x) => x.id !== e.id);
  ansagen('Einladung gelöscht.');
  alleNeu(naechste ? `einladung-${naechste.id}` : 'einladen');
}

// ======================================================================= Einladen

const TEILEN_TITEL = 'Einladung zu FIX PV Energie';
// Ohne eigenen Anzeigenamen neutral, nie „FIX PV“ als Absender (Sicherheit (Gemeinschaft))
const teilenText = (name) => (name
  ? `${name} lädt Sie ein, Stufen in der Energie-App von FIX PV zu vergleichen.`
  : 'Sie sind eingeladen, Stufen in der Energie-App von FIX PV zu vergleichen.');
const einladungsLink = (code) => `${location.origin}${location.pathname}#einladung/${code}`;

async function einladenOeffnen(container) {
  const ctx = karten.get(container);
  if (!ctx) return;
  const b = merkeBlatt(blatt({ titel: 'Freunde einladen', augenbraue: 'Freunde', klasse: 'fr-blatt-einladen' }));
  const kannTeilen = typeof navigator.share === 'function';
  const teilen = kannTeilen ? h('button', { type: 'button', class: 'knopf knopf-primaer fr-teilen', disabled: true },
    ikon('teilen'), 'Link teilen') : null;
  const feldId = neueId('link');
  const feld = h('input', {
    id: feldId, class: 'fr-link-feld', type: 'text', readonly: true, 'aria-label': 'Einladungslink',
    autocomplete: 'off', spellcheck: 'false', value: '',
  });
  const kopieren = h('button', { type: 'button', class: `knopf ${kannTeilen ? 'knopf-zweit' : 'knopf-primaer'} fr-kopieren`, disabled: true },
    ikon('kopieren'), 'Link kopieren');
  const status = h('p', { class: 'fr-status', role: 'status' });
  const linkGruppe = h('div', { class: 'fr-link', hidden: kannTeilen }, feld, kopieren, status);
  b.inhalt.append(
    h('p', { class: 'fr-text', text: 'Mit diesem Link kann eine Person Ihre Einladung einmal annehmen. Er gilt 7 Tage. Annehmen können nur Kundinnen und Kunden von FIX PV mit Zugang zur App.' }),
    ...(teilen ? [teilen] : []), linkGruppe);
  b.oeffne(() => fokusIn(container, 'einladen'));
  b.dlg.setAttribute('aria-busy', 'true');

  let url = '';
  try {
    const neu = await ctx.api('/api/freunde/einladungen', { methode: 'POST' });
    if (!CODE_MUSTER.test(String(neu?.code || ''))) throw new Error('Code fehlt');
    url = einladungsLink(neu.code);
    feld.value = url;
    if (stand.daten && typeof neu.id === 'string' && !stand.daten.einladungen.some((x) => x.id === neu.id)) {
      stand.daten.einladungen.push({ id: neu.id, erstellt: neu.erstellt, ablauf: neu.ablauf });
      alleNeu();
    }
    if (teilen) teilen.disabled = false;
    kopieren.disabled = false;
  } catch (e) {
    teilen?.remove();
    linkGruppe.remove();
    zeigeFehler(b.inhalt, fehlerText(e));
  } finally {
    b.dlg.removeAttribute('aria-busy');
  }
  if (!url) return;
  if (teilen?.isConnected && document.activeElement === document.body) teilen.focus();

  const name = stand.daten?.ich?.anzeigename || '';
  teilen?.addEventListener('click', async () => {
    tippen();
    try {
      await navigator.share({ title: TEILEN_TITEL, text: teilenText(name), url });
    } catch (e) {
      if (e?.name === 'AbortError') return;   // abgebrochen
      linkGruppe.hidden = false;               // Teilen ging nicht: Link zum Kopieren zeigen
      feld.focus();
      feld.select();
    }
  });
  kopieren.addEventListener('click', async () => {
    tippen();
    let ok = false;
    try {
      await navigator.clipboard.writeText(url);
      ok = true;
    } catch {
      feld.focus();
      feld.select();
      try { ok = document.execCommand('copy'); } catch { ok = false; }
    }
    status.textContent = '';
    if (ok) setTimeout(() => { status.textContent = 'Link kopiert.'; }, 30);
    else { feld.focus(); feld.select(); }
  });
  feld.addEventListener('focus', () => feld.select());
}

// ======================================================================= Einladung annehmen

/**
 * Dialog „Einladung von …“: prüft den Code, zeigt Annehmen · Ablehnen und nimmt an.
 * @param {string} code
 * @param {{api: Function}} optionen
 */
export async function einladungOeffnen(code, { api = null } = {}) {
  if (typeof api !== 'function') return;
  let vorschau = null;
  let fehler = null;
  if (!CODE_MUSTER.test(String(code || ''))) {
    fehler = { status: 404, message: 'Diese Einladung ist ungültig oder abgelaufen.' };
  } else {
    try {
      vorschau = await api('/api/freunde/einladung/pruefen', { methode: 'POST', json: { code } });
    } catch (e) {
      if (e?.status === 401) return;    // die App zeigt die Anmeldung
      fehler = e;
    }
  }
  const name = String(vorschau?.von_anzeigename || '').trim();
  if (!fehler && !name) fehler = { status: 0 };
  if (fehler) {
    const b = blatt({ titel: 'Einladung', augenbraue: 'Freunde', klasse: 'fr-blatt-annehmen' });
    b.inhalt.append(h('p', { class: 'fr-text', text: fehlerText(fehler) }));
    b.oeffne(null, b.fertig);
    return;
  }
  const b = blatt({ titel: `Einladung von ${name}`, augenbraue: 'Freunde', klasse: 'fr-blatt-annehmen', schliessenKnopf: false });
  const annehmen = h('button', { type: 'button', class: 'knopf knopf-primaer', text: 'Annehmen' });
  const ablehnen = h('button', { type: 'button', class: 'knopf knopf-zweit', text: 'Ablehnen' });
  const text = h('p', { class: 'fr-text', text: 'Wenn Sie annehmen, sehen Sie gegenseitig die Stufen der freigegebenen Anlagen. Was andere von Ihnen sehen, legen Sie in den Einstellungen fest. Standard: nur Stufen, keine Werte.' });
  const knoepfe = h('div', { class: 'fr-aktionen' }, annehmen, ablehnen);
  b.inhalt.append(text, knoepfe);
  ablehnen.addEventListener('click', () => b.schliessen());
  annehmen.addEventListener('click', async () => {
    tippen();
    annehmen.disabled = true;
    ablehnen.disabled = true;
    try {
      await api('/api/freunde/einladung/annehmen', { methode: 'POST', json: { code } });
      const erfolg = `Sie sind jetzt mit ${name} befreundet.`;
      text.textContent = erfolg;
      knoepfe.remove();
      b.inhalt.querySelector('.fr-fehler')?.remove();
      b.fertig.hidden = false;
      b.fertig.focus();
      ansagen(erfolg);
      stand.zeit = 0;                    // Freunde neu holen und alle Karten neu zeichnen
      if (stand.api === api || !stand.api) { stand.api = api; laden(api); }
    } catch (e) {
      if (e?.status === 401) { b.schliessen(); return; }
      zeigeFehler(b.inhalt, fehlerText(e));
      if ([404, 409, 422, 403].includes(e?.status)) {   // endgültig: nur noch schließen
        knoepfe.remove();
        b.fertig.hidden = false;
        b.fertig.focus();
      } else {
        annehmen.disabled = false;
        ablehnen.disabled = false;
      }
    }
  });
  b.oeffne(null);
}

// ======================================================================= Einstellungen

/**
 * Blatt „Einstellungen“: Anzeigename, Anlagen für Freunde, Werte zeigen, anonymer Vergleich, Hinweise auf
 * Angebote. Holt die Werte frisch (GET) und speichert sie mit genau einem PUT je „Speichern“.
 */
export async function einstellungenOeffnen(ausloeser, { api, anlagen = [], beiEinstellungen = null } = {}) {
  if (typeof api !== 'function') return;
  const b = merkeBlatt(blatt({ titel: 'Einstellungen', augenbraue: 'Stufen und Freunde', klasse: 'fr-blatt-einstellungen', schliessenKnopf: false }));
  const formular = h('form', { class: 'fr-formular', novalidate: true, 'aria-busy': 'true' });
  b.inhalt.append(formular);
  b.oeffne(ausloeser);

  let alt;
  try {
    alt = await api('/api/einstellungen');
    if (!alt || typeof alt !== 'object') throw new Error('leer');
  } catch (e) {
    if (e?.status === 401) { b.schliessen(); return; }
    formular.removeAttribute('aria-busy');
    zeigeFehler(b.inhalt, fehlerText(e));
    b.fertig.hidden = false;
    return;
  }

  // Anzeigename
  const nameId = neueId('name');
  const nameHilfe = neueId('name-hilfe');
  const nameFehler = neueId('name-fehler');
  const name = h('input', {
    id: nameId, class: 'fr-eingabe', type: 'text', name: 'anzeigename', maxlength: '40', autocomplete: 'nickname',
    spellcheck: 'false', 'aria-describedby': `${nameHilfe} ${nameFehler}`, value: String(alt.anzeigename || ''),
  });
  const nameFehlerEl = h('p', { id: nameFehler, class: 'fr-feld-fehler', hidden: true });
  formular.append(h('div', { class: 'fr-feld' },
    h('label', { for: nameId, class: 'fr-label', text: 'Anzeigename' }),
    name,
    h('p', { id: nameHilfe, class: 'fr-hilfe', text: 'So sehen Ihre Freunde Sie.' }),
    nameFehlerEl));

  // Anlagen für Freunde (nur mit Anlagenliste)
  const eigene = (Array.isArray(anlagen) ? anlagen : []).filter((a) => a && typeof a.id === 'string');
  const freigegeben = new Set(Array.isArray(alt.freunde_anlagen) ? alt.freunde_anlagen.map(String) : eigene.map((a) => a.id));
  const wahlen = eigene.map((a) => {
    const box = h('input', { type: 'checkbox', class: 'fr-box', value: a.id, checked: freigegeben.has(a.id) });
    return { id: a.id, box, el: h('label', { class: 'fr-wahl' }, box, h('span', { class: 'fr-wahl-text', text: a.name || a.id })) };
  });
  if (wahlen.length) {
    formular.append(h('fieldset', { class: 'fr-gruppe' },
      h('legend', { class: 'fr-label', text: 'Anlagen für Freunde' }),
      wahlen.map((w) => w.el)));
  }

  // Schalter
  const schalter = (beschriftung, hilfe, wert) => {
    const id = neueId('schalter');
    const hilfeId = neueId('hilfe');
    const box = h('input', { id, type: 'checkbox', role: 'switch', class: 'fr-schalter-box', checked: !!wert, 'aria-describedby': hilfeId });
    const el = h('div', { class: 'fr-schalter' },
      h('label', { for: id, class: 'fr-schalter-zeile' },
        h('span', { class: 'fr-label', text: beschriftung }),
        box, h('span', { class: 'fr-schalter-bahn', 'aria-hidden': 'true' })),
      h('p', { id: hilfeId, class: 'fr-hilfe', text: hilfe }));
    return { box, el };
  };
  const werte = schalter('Werte zeigen', 'Aus: Freunde sehen nur Ihre Stufen. An: auch Prozentwerte und Sonnenjahre.', alt.freunde_werte);
  const vergleich = schalter('Anonymer Vergleich', 'Ihre Werte fließen ohne Namen in den Vergleich mit anderen FIX-PV-Anlagen ein, und Sie sehen Ihre Einordnung. Niemand sieht Ihre Werte. Aus: Sie sehen keinen Vergleich und sind ab dem nächsten Montag nicht mehr dabei.', alt.vergleich);
  const angebote = schalter('Hinweise auf Angebote von FIX PV', 'Zeigt bei den Stufen, welches Produkt Sie weiterbringen könnte. Tipps zum Verhalten bleiben.', alt.angebote);
  formular.append(werte.el, vergleich.el, angebote.el);

  const speichern = h('button', { type: 'submit', class: 'knopf knopf-primaer', text: 'Speichern' });
  const abbrechen = h('button', { type: 'button', class: 'knopf knopf-zweit', text: 'Abbrechen' });
  const fehlerEl = h('p', { class: 'fr-fehler', role: 'alert', hidden: true });
  formular.append(fehlerEl, h('div', { class: 'fr-aktionen' }, speichern, abbrechen));
  formular.removeAttribute('aria-busy');
  abbrechen.addEventListener('click', () => b.schliessen());
  name.focus();

  let sendet = false;
  formular.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (sendet) return;
    fehlerEl.hidden = true;
    const anzeigename = name.value.trim();
    // eslint-disable-next-line no-control-regex
    if (anzeigename.length < 2 || anzeigename.length > 40 || /[\u0000-\u001f\u007f-\u009f]/.test(anzeigename)) {
      nameFehlerEl.textContent = 'Der Anzeigename muss 2 bis 40 Zeichen lang sein.';
      nameFehlerEl.hidden = false;
      name.setAttribute('aria-invalid', 'true');
      name.focus();
      return;
    }
    nameFehlerEl.hidden = true;
    name.removeAttribute('aria-invalid');
    const neu = {
      anzeigename,
      vergleich: vergleich.box.checked,
      angebote: angebote.box.checked,
      freunde_werte: werte.box.checked,
      freunde_anlagen: wahlen.length ? wahlen.filter((w) => w.box.checked).map((w) => w.id)
        : (Array.isArray(alt.freunde_anlagen) ? alt.freunde_anlagen : []),
    };
    sendet = true;
    speichern.disabled = true;
    speichern.textContent = 'Wird gespeichert …';
    try {
      const gespeichert = await api('/api/einstellungen', { methode: 'PUT', json: neu });
      const ergebnis = gespeichert && typeof gespeichert === 'object' ? gespeichert : neu;
      if (stand.daten) stand.daten.ich.anzeigename = String(ergebnis.anzeigename || anzeigename);
      b.schliessen();
      meldung('Gespeichert.');
      alleNeu('einstellungen');
      try {
        document.dispatchEvent(new CustomEvent('fixpv:einstellungen', { detail: { ...ergebnis } }));
      } catch { /* egal */ }
      if (typeof beiEinstellungen === 'function') beiEinstellungen(ergebnis, alt);
    } catch (e) {
      if (e?.status === 401) { b.schliessen(); return; }
      sendet = false;
      speichern.disabled = false;
      speichern.textContent = 'Speichern';
      fehlerEl.textContent = fehlerText(e);
      fehlerEl.hidden = false;
      if (/Anzeigename/.test(fehlerEl.textContent)) name.setAttribute('aria-invalid', 'true');
    }
  });
}
