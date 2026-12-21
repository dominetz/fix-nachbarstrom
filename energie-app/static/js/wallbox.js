/* FIX PV Energie-App – Wallbox (VERTRAG-GEMEINSCHAFT.md 4.6, 5.5, 6.4, 7.5 und 8.5; Rolle F3).

   Schnittstelle:
     zeigeWallbox(container, { api, anlage }) → { stoppen() }
       api     wie in app.js: api(pfad, { methode, json }) → Promise. Fehler tragen .status (0 = keine
               Verbindung; 401 meldet app.js selbst ab) und .detail (deutscher Satz des Servers oder leer).
       anlage  Anlage mit hat_ladestation === true (app.js zeigt den Tab nur dann).

   Ablauf: GET /api/anlagen/{id}/wallbox beim Start und danach alle 30 s, solange die Seite sichtbar ist.
   Änderungen sammeln sich in einem Entwurf; erst „Übernehmen“ schickt genau ein PUT …/wallbox/einstellungen.
   Jedes Übernehmen ist ein Steuerbefehl gegen das Tageskontingent des Eigentümers (Huawei: 100 am Tag, die
   App hält 10 für Sicherheitsbefehle zurück). Darum gibt es keine Regler, die beim Ziehen senden, kein
   Auto-Speichern und keinen Befehl beim Verlassen: Nicht übernommene Änderungen fallen mit stoppen() still weg.

   Meldet der Server unterstuetzt=false (Huawei bietet die Wallbox derzeit nicht in der Schnittstelle an),
   zeigt die Ansicht nur den Hinweis auf die FusionSolar-App, ohne Werte und ohne weitere Abfragen.

   Gestaltung in css/wallbox.css (Präfix wb-) mit den Bausteinen aus app.css (.karte, .kpis, .meter, .knopf).
   Kein innerHTML: alle Inhalte als Textknoten über h()/s() aus format.js. */

import { h, s, tippen } from './format.js';

const TZ = 'Europe/Vienna';
const ABFRAGE_MS = 30_000;
const NBSP = '\u00A0';
const AN = 0.05;                        // darunter gilt die Ladeleistung als 0 (wie app.js)

const MODI = [
  { wert: 'sonne', name: 'Sonnenstrom', text: 'Lädt nur mit Überschuss Ihrer Anlage.', ikon: 'sonne' },
  { wert: 'sonne_netz', name: 'Sonne und Netz', text: 'Lädt mindestens mit der Mindestleistung, den Rest mit Sonnenstrom.', ikon: 'sonneNetz' },
  { wert: 'sofort', name: 'Sofort', text: 'Lädt sofort mit der Höchstleistung.', ikon: 'blitz' },
  { wert: 'zeitplan', name: 'Zeitplan', text: 'Lädt im gewählten Zeitfenster.', ikon: 'uhr' },
];
const TEXT = {
  sonnenanteilInfo: 'Anteil der heutigen Ladung, der von Ihrer Anlage kam, direkt oder über den Speicher. Netzbezug zählt zuerst für das Auto.',
  keineLadung: 'noch keine Ladung heute',
  zielHilfe: 'Das Laden endet, sobald so viel Energie geladen ist.',
  alleAenderungen: 'Alle Änderungen gehen als ein Befehl an die Wallbox.',
  demo: 'Demo: Die Einstellungen ändern die angezeigten Messwerte nicht.',
  fremdTitel: 'Einstellungen in der FusionSolar-App',
  fremdText: 'Huawei bietet für Wallboxen derzeit keine Schnittstelle an, über die diese App Werte lesen oder Einstellungen ändern kann. Lademodus und Ladeleistung stellen Sie in der FusionSolar-App ein.',
  uebernehmen: 'Übernehmen',
  sendet: 'Wird übernommen …',
  uebernommen: 'Übernommen.',
  eingaben: 'Bitte prüfen Sie Ihre Eingaben.',
  allgemein: 'Das hat nicht geklappt. Bitte versuchen Sie es später noch einmal.',
  offline: 'Keine Verbindung. Bitte prüfen Sie Ihre Internetverbindung.',
  ladefehler: 'Die Daten der Wallbox konnten nicht geladen werden.',
  ladefehlerOffline: 'Keine Verbindung. Die Daten konnten nicht geladen werden.',
  nochmal: 'Erneut versuchen',
  viertel: 'Bitte geben Sie Beginn und Ende im Viertelstundentakt an, zum Beispiel 22:00.',
  gleich: 'Beginn und Ende dürfen nicht gleich sein.',
  ziel: 'Bitte geben Sie eine Zielenergie zwischen 1 und 100 kWh an.',
  modus: 'Bitte wählen Sie einen Lademodus.',
};
const STANDARD = { beginn: '22:00', ende: '06:00', ziel: 20 };

// ======================================================================= Hilfen

const istZahl = (w) => typeof w === 'number' && Number.isFinite(w);
const runde1 = (w) => Math.round(w * 10) / 10;
const fEine = new Intl.NumberFormat('de-AT', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const fGanz = new Intl.NumberFormat('de-AT', { maximumFractionDigits: 0 });
const fUhr = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, hour: 'numeric', minute: '2-digit', hourCycle: 'h23' });
const fUhrStand = new Intl.DateTimeFormat('de-AT', { timeZone: TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

const kwZahl = (w) => (!istZahl(w) ? '–' : Math.abs(w) < AN ? '0' : fEine.format(w));
const kwhZahl = (w) => (!istZahl(w) ? '–' : (Math.abs(w) >= 100 ? fGanz : fEine).format(w));
const kwText = (w) => `${fEine.format(w)}${NBSP}kW`;
const zeitWert = (v) => String(v || '').slice(0, 5);
const VIERTEL = /^([01]\d|2[0-3]):(00|15|30|45)$/;

function datum(wert) {
  const d = new Date(String(wert || '').replace(/(\.\d{3})\d+/, '$1'));
  return Number.isNaN(d.getTime()) ? null : d;
}
/** „1:00“ (H:MM, Wiener Zeit) für 7.5 „Ab {H:MM} Uhr wieder.“ */
function uhrKurz(wert) { const d = datum(wert); return d ? fUhr.format(d) : ''; }

let zaehler = 0;
const neueId = (name) => `wb-${name}-${++zaehler}`;

/** Symbole im Raster der App (24 × 24, Strich 1,5 px über CSS, runde Enden); Punkte gefüllt.
    Lademodi: Sonne; Sonne über dem Boden mit Strommast; Blitz (wie app.js); Uhr. */
const SYMBOLE = {
  sonne: [['circle', { cx: 12, cy: 12, r: 3.5 }],
    ['path', { d: 'M12 3.25v2M12 18.75v2M3.25 12h2M18.75 12h2M5.81 5.81l1.42 1.42M16.77 16.77l1.42 1.42M5.81 18.19l1.42-1.42M16.77 7.23l1.42-1.42' }]],
  sonneNetz: [['path', { d: 'M2.75 20.75h18.5' }], ['circle', { cx: 7.5, cy: 8.5, r: 2.25 }],
    ['path', { d: 'M7.5 3.5v1M7.5 12.5v1M2.5 8.5h1M11.5 8.5h1M3.96 4.96l.71.71M10.33 11.33l.71.71M3.96 12.04l.71-.71M10.33 5.67l.71-.71' }],
    ['path', { d: 'M14.5 20.75 17.25 5l2.75 15.75' }], ['path', { d: 'M13.75 9h7M15 13.75h4.5' }]],
  blitz: [['path', { d: 'M13.25 3 5.75 13.5H12l-1.25 7.5 7.5-10.5H12L13.25 3z' }]],
  uhr: [['circle', { cx: 12, cy: 12, r: 8.75 }], ['path', { d: 'M12 7.25V12l3.25 2' }]],
  info: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', { d: 'M12 11v5.25' }], ['circle', { cx: 12, cy: 7.85, r: 1, class: 'wb-fuellung' }]],
  haken: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', { d: 'm8.25 12.25 2.5 2.5 5-5.25' }]],
  warnung: [['path', { d: 'M10.27 4.25 2.9 17.25A2 2 0 0 0 4.63 20.25h14.74a2 2 0 0 0 1.73-3L13.73 4.25a2 2 0 0 0-3.46 0z' }],
    ['path', { d: 'M12 9.25v4.5' }], ['circle', { cx: 12, cy: 16.75, r: 1, class: 'wb-fuellung' }]],
};
function symbol(name, klasse = '') {
  return s('svg', { viewBox: '0 0 24 24', class: `wb-ikon ${klasse}`.trim(), 'aria-hidden': 'true', focusable: 'false' },
    (SYMBOLE[name] || []).map(([tag, eig]) => s(tag, eig)));
}

/** Knopf „i“ mit aufklappender Erklärung (wie in den Einblicken: aria-expanded, aria-controls). */
function erklaerung(name, text = '') {
  const id = neueId('erklaerung');
  const panel = h('p', { id, class: 'wb-erklaerung', hidden: true, text });
  const knopf = h('button', { type: 'button', class: 'wb-i', 'aria-expanded': 'false', 'aria-controls': id },
    symbol('info'), h('span', { class: 'sr-only', text: `Erklärung: ${name}` }));
  knopf.addEventListener('click', () => {
    const offen = knopf.getAttribute('aria-expanded') !== 'true';
    knopf.setAttribute('aria-expanded', String(offen));
    panel.hidden = !offen;
    tippen();
  });
  return { knopf, panel };
}

// ======================================================================= Einstellungen: Entwurf und Server

/** Formularstand aus den Einstellungen des Servers. Felder, die der Modus nicht braucht (null), behalten den
    Wert des bisherigen Entwurfs bzw. einen Standard: Wer zwischen Modi wechselt, verliert nichts. */
function ausServer(e, alt, st) {
  const modus = MODI.some((m) => m.wert === e?.modus) ? e.modus : 'sofort';
  const nenn = istZahl(st?.nennleistung_kw) ? st.nennleistung_kw : 11;
  const mindest = istZahl(st?.mindestleistung_kw) ? st.mindestleistung_kw : 1.4;
  return {
    modus,
    max: istZahl(e?.max_leistung_kw) ? runde1(e.max_leistung_kw) : (alt?.max ?? runde1(nenn)),
    min: istZahl(e?.min_leistung_kw) ? runde1(e.min_leistung_kw) : (alt?.min ?? runde1(mindest)),
    beginn: zeitWert(e?.zeitplan_beginn) || alt?.beginn || STANDARD.beginn,
    ende: zeitWert(e?.zeitplan_ende) || alt?.ende || STANDARD.ende,
    zielAn: istZahl(e?.ziel_kwh),
    ziel: istZahl(e?.ziel_kwh) ? Math.round(e.ziel_kwh) : (alt?.ziel ?? STANDARD.ziel),
  };
}

/** Körper des PUT (WallboxEinstellungen): Felder, die zum Modus nicht passen, sind null (6.4). */
function fuerServer(d) {
  return {
    modus: d.modus,
    min_leistung_kw: d.modus === 'sonne_netz' ? d.min : null,
    max_leistung_kw: d.max,
    zeitplan_beginn: d.modus === 'zeitplan' ? d.beginn : null,
    zeitplan_ende: d.modus === 'zeitplan' ? d.ende : null,
    ziel_kwh: d.zielAn ? d.ziel : null,
  };
}
const gleich = (a, b) => JSON.stringify(fuerServer(a)) === JSON.stringify(fuerServer(b));

/** Prüfung wie der Server (6.4, Texte 7.7), damit kein Befehl an einer Eingabe scheitert. */
function pruefen(d, st) {
  const mindest = st.mindestleistung_kw;
  const nenn = st.nennleistung_kw;
  if (!MODI.some((m) => m.wert === d.modus)) return { feld: 'modus', text: TEXT.modus };
  if (istZahl(mindest) && istZahl(nenn) && !(d.max >= mindest - 1e-9 && d.max <= nenn + 1e-9)) {
    return { feld: 'max', text: `Bitte wählen Sie eine Höchstleistung zwischen ${fEine.format(mindest)} und ${fEine.format(nenn)} kW.` };
  }
  if (d.modus === 'sonne_netz' && istZahl(mindest) && !(d.min >= mindest - 1e-9 && d.min <= d.max + 1e-9)) {
    return { feld: 'min', text: `Bitte wählen Sie eine Mindestleistung zwischen ${fEine.format(mindest)} kW und der Höchstleistung.` };
  }
  if (d.modus === 'zeitplan') {
    if (!VIERTEL.test(d.beginn)) return { feld: 'beginn', text: TEXT.viertel };
    if (!VIERTEL.test(d.ende)) return { feld: 'ende', text: TEXT.viertel };
    if (d.beginn === d.ende) return { feld: 'ende', text: TEXT.gleich };
  }
  if (d.zielAn && !(Number.isInteger(d.ziel) && d.ziel >= 1 && d.ziel <= 100)) return { feld: 'ziel', text: TEXT.ziel };
  return null;
}

function kontingentText(k) {
  if (k.rest <= 0) {
    const ab = uhrKurz(k.neu_ab);
    return ab ? `Heute sind keine Änderungen mehr möglich. Ab ${ab} Uhr wieder.` : 'Heute sind keine Änderungen mehr möglich.';
  }
  return k.rest === 1 ? 'Heute noch 1 Änderung möglich.' : `Heute noch ${fGanz.format(k.rest)} Änderungen möglich.`;
}

function fehlerText(e) {
  const detail = typeof e?.detail === 'string' ? e.detail.trim() : '';
  if (detail) return detail;
  if (e?.status === 0) return TEXT.offline;
  if (e?.status === 422) return TEXT.eingaben;
  return TEXT.allgemein;
}

// ======================================================================= Ansicht

/**
 * Zeigt die Wallbox der Anlage in `container` (ersetzt dessen Inhalt) und hält die Werte aktuell.
 * @param {HTMLElement} container
 * @param {{api: Function, anlage: object}} optionen
 * @returns {{stoppen: () => void}}
 */
export function zeigeWallbox(container, { api, anlage } = {}) {
  const pfad = `/api/anlagen/${encodeURIComponent(String(anlage?.id ?? ''))}/wallbox`;
  const z = {
    status: null, server: null, entwurf: null, zeit: 0, laedt: false, sendet: false, gestoppt: false,
    timer: 0, art: null, teile: null, meldung: null,
  };

  container.replaceChildren(skelett());
  container.setAttribute('aria-busy', 'true');
  document.addEventListener('visibilitychange', beiSichtbarkeit);
  laden();

  function beiSichtbarkeit() {
    if (!document.hidden && !z.gestoppt && Date.now() - z.zeit >= ABFRAGE_MS) laden();
  }

  function planen() {
    clearTimeout(z.timer);
    if (z.gestoppt || z.status?.unterstuetzt === false) return;   // Hinweis ändert sich nicht: keine Abfragen
    z.timer = setTimeout(() => { if (!document.hidden) laden(); }, ABFRAGE_MS);
  }

  async function laden() {
    if (z.gestoppt || z.laedt) return;
    z.laedt = true;
    clearTimeout(z.timer);
    try {
      const st = await api(pfad);
      if (z.gestoppt) return;
      z.zeit = Date.now();
      if (!st || typeof st !== 'object') throw Object.assign(new Error('leer'), { status: 500, detail: '' });
      uebernehmeStatus(st);
    } catch (e) {
      if (z.gestoppt || e?.status === 401) return;
      z.zeit = Date.now();
      if (!z.status) zeigeLadefehler(e);   // sonst leise: die letzten Werte bleiben stehen
    } finally {
      z.laedt = false;
      if (!z.gestoppt) planen();
    }
  }

  function zeigeLadefehler(e) {
    z.art = 'fehler';
    z.teile = null;
    const nochmal = h('button', { type: 'button', class: 'link-knopf', text: TEXT.nochmal });
    nochmal.addEventListener('click', () => { container.replaceChildren(skelett()); container.setAttribute('aria-busy', 'true'); laden(); });
    const detail = typeof e?.detail === 'string' && e.detail.trim() ? e.detail.trim() : '';
    container.replaceChildren(h('div', { class: 'banner banner-warnung wb-ladefehler', role: 'status' },
      h('span', { class: 'banner-icon', 'aria-hidden': 'true' }, symbol('warnung')),
      h('p', {}, h('span', { text: e?.status === 0 ? TEXT.ladefehlerOffline : detail || TEXT.ladefehler }), ' ', nochmal)));
    container.removeAttribute('aria-busy');
  }

  function uebernehmeStatus(st) {
    z.status = st;
    if (st.unterstuetzt === false) {
      if (z.art !== 'fremd') baueFremd();
      z.teile.text.textContent = typeof st.hinweis === 'string' && st.hinweis.trim() ? st.hinweis.trim() : TEXT.fremdText;
      return;
    }
    if (z.art !== 'eigen') baueEigen();
    const vorher = z.server;
    z.server = ausServer(st.einstellungen, z.entwurf, st);
    // Ohne eigene Änderung folgt das Formular dem Server; mit Änderung bleibt der Entwurf stehen
    if (!z.entwurf || !vorher || gleich(z.entwurf, vorher)) {
      z.entwurf = { ...z.server };
      formularSetzen();
    } else {
      leistungsWahl();   // Grenzen der Wallbox könnten sich geändert haben
    }
    zeichneStatus(st);
    zeichneKontingent(st.kontingent);
    zeichneKnopf();
  }

  // ----------------------------------------------------------------------- Huawei: Hinweis statt Steuerung
  function baueFremd() {
    z.art = 'fremd';
    const titelId = neueId('fremd');
    const text = h('p', { class: 'wb-fremd-text' });
    z.teile = { text };
    container.replaceChildren(h('div', { class: 'wb' },
      h('section', { class: 'karte wb-fremd', 'aria-labelledby': titelId },
        h('span', { class: 'wb-fremd-ikon', 'aria-hidden': 'true' }, symbol('info')),
        h('div', { class: 'wb-fremd-inhalt' },
          h('h3', { id: titelId, class: 'wb-fremd-titel', text: TEXT.fremdTitel }),
          text))));
    container.removeAttribute('aria-busy');
  }

  // ----------------------------------------------------------------------- Status und Einstellungen
  function baueEigen() {
    z.art = 'eigen';
    const t = {};
    z.teile = t;

    // Instrument: Ladeleistung als Kennzahl mit Pegel (Anteil an der Nennleistung), darunter die Leiste
    const titelId = neueId('leistung');
    t.zustand = h('p', { class: 'wb-zustand' }, h('span', { class: 'wb-punkt', 'aria-hidden': 'true' }), t.zustandWort = h('span'));
    t.leistung = h('span', { class: 'wb-zahl' });
    t.leistungEinheit = h('span', { class: 'wb-einheit', text: `${NBSP}kW` });
    t.pegel = h('span');
    t.stand = h('p', { class: 'wb-stand' });
    const karte = h('section', { class: 'karte wb-status', 'aria-labelledby': titelId },
      h('div', { class: 'wb-kopf' }, h('h3', { id: titelId, class: 'karte-titel', text: 'Ladeleistung' }), t.zustand),
      h('p', { class: 'wb-leistung' }, t.leistung, t.leistungEinheit),
      h('div', { class: 'meter wb-pegel', 'aria-hidden': 'true' }, t.pegel),
      t.stand);

    t.heute = h('span', { class: 'zahl' });
    t.heuteEinheit = h('span', { class: 'einheit', text: 'kWh' });
    t.anteil = h('span', { class: 'zahl' });
    t.anteilEinheit = h('span', { class: 'einheit', text: '%' });
    t.anteilSr = h('span', { class: 'sr-only' });
    t.anteilPegel = h('span');
    const info = erklaerung('Sonnenanteil heute', TEXT.sonnenanteilInfo);
    const leiste = h('div', { class: 'kpis wb-kpis' },
      h('div', { class: 'kpi' },
        h('p', { class: 'kpi-label', text: 'Heute geladen' }),
        h('p', { class: 'kpi-wert' }, t.heute, t.heuteEinheit),
        h('div', { class: 'meter meter-platz', 'aria-hidden': 'true' })),
      h('div', { class: 'kpi' },
        h('p', { class: 'kpi-label wb-mit-i' }, h('span', { text: 'Sonnenanteil heute' }), info.knopf),
        h('p', { class: 'kpi-wert' }, t.anteil, t.anteilEinheit, t.anteilSr),
        h('div', { class: 'meter wb-sonne', 'aria-hidden': 'true' }, t.anteilPegel)));
    t.demo = h('p', { class: 'wb-demo', text: TEXT.demo, hidden: true });
    const instrument = h('div', { class: 'wb-instrument' }, karte, leiste, info.panel);

    // Karte „Laden“
    const ladenId = neueId('laden');
    const gruppe = neueId('modus');
    t.modi = MODI.map((m) => {
      const nameId = neueId('modus-name');
      const textId = neueId('modus-text');
      const eingabe = h('input', { type: 'radio', name: gruppe, value: m.wert, class: 'wb-radio', 'aria-labelledby': nameId, 'aria-describedby': textId });
      eingabe.addEventListener('change', () => { if (eingabe.checked) aendern({ modus: m.wert }); });
      const karteModus = h('label', { class: 'wb-modus', 'data-modus': m.wert }, eingabe,
        h('span', { class: 'wb-modus-ikon', 'aria-hidden': 'true' }, symbol(m.ikon)),
        h('span', { class: 'wb-modus-name', id: nameId, text: m.name }),
        h('span', { class: 'wb-modus-text', id: textId, text: m.text }));
      return { m, eingabe, karte: karteModus };
    });

    t.max = h('select', { class: 'wb-auswahl' });
    t.min = h('select', { class: 'wb-auswahl' });
    t.beginn = h('input', { type: 'time', step: '900', class: 'wb-zeit', required: true });
    t.ende = h('input', { type: 'time', step: '900', class: 'wb-zeit', required: true });
    t.zielAn = h('input', { type: 'checkbox', role: 'switch', class: 'wb-schalter-knopf' });
    t.ziel = h('select', { class: 'wb-auswahl' },
      Array.from({ length: 100 }, (_, i) => h('option', { value: String(i + 1), text: `${i + 1}${NBSP}kWh` })));
    const zielHilfeId = neueId('ziel-hilfe');
    t.ziel.setAttribute('aria-describedby', zielHilfeId);

    t.max.addEventListener('change', () => aendern({ max: Number(t.max.value) }));
    t.min.addEventListener('change', () => aendern({ min: Number(t.min.value) }));
    t.beginn.addEventListener('input', () => aendern({ beginn: zeitWert(t.beginn.value) }));
    t.ende.addEventListener('input', () => aendern({ ende: zeitWert(t.ende.value) }));
    t.zielAn.addEventListener('change', () => aendern({ zielAn: t.zielAn.checked }));
    t.ziel.addEventListener('change', () => aendern({ ziel: Number(t.ziel.value) }));

    t.zeileMin = feld('Mindestleistung', t.min, 'auswahl');
    t.zeileMax = feld('Höchstleistung', t.max, 'auswahl');
    t.zeileBeginn = feld('Beginn', t.beginn, 'zeit');
    t.zeileEnde = feld('Ende', t.ende, 'zeit');
    const schalterId = neueId('ziel-an');
    t.zielAn.id = schalterId;
    const zeileSchalter = h('div', { class: 'wb-feld wb-feld-schalter' },
      h('label', { for: schalterId, class: 'wb-feld-name', text: 'Ladeenergie begrenzen' }),
      h('span', { class: 'wb-schalter' }, t.zielAn, h('span', { class: 'wb-schalter-spur', 'aria-hidden': 'true' })));
    t.zeileZiel = feld('Zielenergie', t.ziel, 'auswahl', h('p', { id: zielHilfeId, class: 'wb-hilfe', text: TEXT.zielHilfe }));

    t.kontingentText = h('span');
    t.kontingentSymbol = h('span', { class: 'wb-kontingent-symbol', 'aria-hidden': 'true', hidden: true }, symbol('warnung'));
    t.kontingentInfo = erklaerung('Änderungen heute');
    t.kontingent = h('div', { class: 'wb-kontingent' },
      h('p', { class: 'wb-kontingent-zeile' }, t.kontingentSymbol, t.kontingentText), t.kontingentInfo.knopf);

    const hinweisId = neueId('hinweis');
    t.knopf = h('button', { type: 'button', class: 'knopf knopf-primaer wb-uebernehmen', 'aria-disabled': 'true', 'aria-describedby': hinweisId, text: TEXT.uebernehmen });
    t.knopf.addEventListener('click', uebernehmen);
    t.meldung = h('p', { class: 'wb-meldung', role: 'status' });

    const laden = t.laden = h('section', { class: 'karte wb-laden', 'aria-labelledby': ladenId },
      h('h3', { id: ladenId, class: 'karte-titel', text: 'Laden' }),
      h('fieldset', { class: 'wb-modi' },
        h('legend', { class: 'wb-legende', text: 'Lademodus' }),
        h('div', { class: 'wb-modi-raster' }, t.modi.map((x) => x.karte))),
      h('div', { class: 'wb-felder' }, t.zeileMin, t.zeileMax, t.zeileBeginn, t.zeileEnde, zeileSchalter, t.zeileZiel),
      t.kontingent, t.kontingentInfo.panel,
      t.knopf,
      h('p', { id: hinweisId, class: 'wb-hinweis', text: TEXT.alleAenderungen }),
      t.meldung);

    container.replaceChildren(h('div', { class: 'wb' }, instrument, t.demo, laden));
    container.removeAttribute('aria-busy');
  }

  /** Zeile „Beschriftung – Auswahl“ (Telefon: nebeneinander, bei großer Schrift untereinander). */
  function feld(name, eingabe, art, hilfe = null) {
    const id = neueId('feld');
    eingabe.id = id;
    return h('div', { class: `wb-feld wb-feld-${art}` },
      h('label', { for: id, class: 'wb-feld-name', text: name }),
      h('span', { class: art === 'zeit' ? 'wb-zeitfeld' : 'wb-wahl' }, eingabe),
      hilfe);
  }

  /** Auswahl der Leistung in 0,1-kW-Schritten; ein Wert außerhalb des Rasters (Server) bleibt wählbar. */
  function leistungsOptionen(auswahl, von, bis, wert) {
    const werte = [];
    for (let i = Math.round(von * 10); i <= Math.round(bis * 10); i += 1) werte.push(i / 10);
    if (istZahl(wert) && !werte.some((w) => Math.abs(w - wert) < 0.05)) werte.push(runde1(wert));
    werte.sort((a, b) => a - b);
    const schluessel = werte.join('|');
    if (auswahl.dataset.werte !== schluessel) {
      auswahl.replaceChildren(...werte.map((w) => h('option', { value: w.toFixed(1), text: kwText(w) })));
      auswahl.dataset.werte = schluessel;
    }
    if (istZahl(wert)) auswahl.value = runde1(wert).toFixed(1);
  }

  function grenzen() {
    const st = z.status || {};
    const mindest = istZahl(st.mindestleistung_kw) ? st.mindestleistung_kw : 1.4;
    const nenn = istZahl(st.nennleistung_kw) ? st.nennleistung_kw : 11;
    return { mindest, nenn: Math.max(nenn, mindest) };
  }

  function leistungsWahl() {
    const t = z.teile;
    const d = z.entwurf;
    const { mindest, nenn } = grenzen();
    leistungsOptionen(t.max, mindest, nenn, d.max);
    leistungsOptionen(t.min, mindest, Math.max(mindest, d.max), d.min);
  }

  function formularSetzen() {
    const t = z.teile;
    const d = z.entwurf;
    for (const x of t.modi) x.eingabe.checked = x.m.wert === d.modus;
    leistungsWahl();
    t.beginn.value = d.beginn;
    t.ende.value = d.ende;
    t.zielAn.checked = d.zielAn;
    t.ziel.value = String(d.ziel);
    sichtbarkeit();
  }

  function sichtbarkeit() {
    const t = z.teile;
    const d = z.entwurf;
    t.zeileMin.hidden = d.modus !== 'sonne_netz';
    t.zeileBeginn.hidden = d.modus !== 'zeitplan';
    t.zeileEnde.hidden = d.modus !== 'zeitplan';
    t.zeileZiel.hidden = !d.zielAn;
    for (const x of t.modi) x.karte.classList.toggle('wb-gewaehlt', x.m.wert === d.modus);
  }

  function aendern(teil) {
    if (!z.entwurf || z.sendet) return;
    Object.assign(z.entwurf, teil);
    // Die Mindestleistung liegt nie über der Höchstleistung (Auswahl wird mit der Höchstleistung begrenzt)
    if (z.entwurf.min > z.entwurf.max) z.entwurf.min = z.entwurf.max;
    if ('max' in teil || 'min' in teil) leistungsWahl();
    if ('zielAn' in teil && teil.zielAn) z.teile.ziel.value = String(z.entwurf.ziel);
    sichtbarkeit();
    feldFehlerWeg();
    zeigeMeldung(null);
    zeichneKnopf();
  }

  // ----------------------------------------------------------------------- Werte zeichnen
  function zeichneStatus(st) {
    const t = z.teile;
    const zustand = st.zustand === 'laedt' || st.zustand === 'bereit' ? st.zustand : 'unbekannt';
    t.zustand.dataset.zustand = zustand;
    t.zustandWort.textContent = zustand === 'laedt' ? 'Lädt' : zustand === 'bereit' ? 'Bereit' : '–';
    t.zustand.hidden = zustand === 'unbekannt';
    t.leistung.textContent = kwZahl(st.leistung_kw);
    t.leistungEinheit.hidden = !istZahl(st.leistung_kw);
    const nenn = istZahl(st.nennleistung_kw) && st.nennleistung_kw > 0 ? st.nennleistung_kw : null;
    t.pegel.style.width = `${nenn && istZahl(st.leistung_kw) ? Math.min(100, Math.max(0, (st.leistung_kw / nenn) * 100)) : 0}%`;
    const zeit = datum(st.zeitpunkt);
    t.stand.textContent = zeit ? `Stand ${fUhrStand.format(zeit)} Uhr` : '';
    t.stand.hidden = !zeit;

    t.heute.textContent = kwhZahl(st.energie_heute_kwh);
    t.heuteEinheit.hidden = !istZahl(st.energie_heute_kwh);
    const anteil = st.sonnenanteil_heute_prozent;
    if (istZahl(anteil)) {
      t.anteil.textContent = fGanz.format(Math.round(anteil));
      t.anteil.removeAttribute('aria-hidden');
      t.anteilEinheit.hidden = false;
      t.anteilSr.textContent = '';
      t.anteilPegel.style.width = `${Math.min(100, Math.max(0, anteil))}%`;
    } else {
      t.anteil.textContent = '–';
      t.anteil.setAttribute('aria-hidden', 'true');      // vorgelesen wird „noch keine Ladung heute“
      t.anteilEinheit.hidden = true;
      t.anteilSr.textContent = TEXT.keineLadung;
      t.anteilPegel.style.width = '0%';
    }
    t.demo.hidden = !st.demo;
  }

  function zeichneKontingent(k) {
    const t = z.teile;
    const da = k && istZahl(k.rest);
    t.kontingent.hidden = !da;
    if (!da) { t.kontingentInfo.panel.hidden = true; return; }
    const leer = k.rest <= 0;
    t.kontingent.classList.toggle('wb-erschoepft', leer);
    t.kontingentSymbol.hidden = !leer;
    t.kontingentText.textContent = kontingentText(k);
    t.kontingentInfo.panel.textContent = `Huawei erlaubt je Eigentümer ${fGanz.format(k.grenze)} Steuerbefehle am Tag. `
      + `${fGanz.format(k.reserve)} davon hält die App für Sicherheitsbefehle zurück. `
      + 'Jedes Übernehmen zählt als ein Befehl, egal wie viele Werte Sie ändern.';
  }

  function erschoepft() {
    const rest = z.status?.kontingent?.rest;
    return istZahl(rest) && rest <= 0;
  }

  function zeichneKnopf() {
    const t = z.teile;
    if (!t?.knopf) return;
    const aenderung = !!(z.entwurf && z.server && !gleich(z.entwurf, z.server));
    const leer = erschoepft();
    const bereit = aenderung && !leer && !z.sendet;
    t.knopf.setAttribute('aria-disabled', String(!bereit));
    t.knopf.classList.toggle('wb-sendet', z.sendet);
    t.laden.classList.toggle('wb-sendet', z.sendet);
    // Kontingent erschöpft: Werte bleiben lesbar, lassen sich aber heute nicht mehr ändern
    t.laden.classList.toggle('wb-gesperrt', leer && !z.sendet);
    t.knopf.textContent = z.sendet ? TEXT.sendet : TEXT.uebernehmen;
    for (const el of [...t.modi.map((x) => x.eingabe), t.max, t.min, t.beginn, t.ende, t.zielAn, t.ziel]) el.disabled = z.sendet || leer;
  }

  function zeigeMeldung(meldung) {
    const t = z.teile;
    z.meldung = meldung;
    if (!t?.meldung) return;
    t.meldung.dataset.art = meldung?.art || '';
    if (!meldung) { t.meldung.replaceChildren(); return; }
    t.meldung.replaceChildren(symbol(meldung.art === 'ok' ? 'haken' : 'warnung'), h('span', { text: meldung.text }));
  }

  function feldFehlerWeg() {
    const t = z.teile;
    for (const el of [t.max, t.min, t.beginn, t.ende, t.ziel]) {
      if (el.getAttribute('aria-invalid') === 'true') {
        el.removeAttribute('aria-invalid');
        el.removeAttribute('aria-errormessage');
      }
    }
    for (const x of t.modi) x.eingabe.removeAttribute('aria-invalid');
  }

  function markiereFeld(feldName) {
    const t = z.teile;
    const el = { max: t.max, min: t.min, beginn: t.beginn, ende: t.ende, ziel: t.ziel, modus: t.modi[0]?.eingabe }[feldName];
    if (!el) return;
    t.meldung.id ||= neueId('meldung');
    el.setAttribute('aria-invalid', 'true');
    el.setAttribute('aria-errormessage', t.meldung.id);
    el.focus();
  }

  // ----------------------------------------------------------------------- Übernehmen: genau ein PUT
  async function uebernehmen() {
    const t = z.teile;
    if (z.sendet || !z.entwurf || !z.server || gleich(z.entwurf, z.server) || erschoepft()) return;
    const problem = pruefen(z.entwurf, z.status);
    if (problem) {
      zeigeMeldung({ art: 'fehler', text: problem.text });
      markiereFeld(problem.feld);
      return;
    }
    tippen();
    z.sendet = true;
    zeigeMeldung(null);
    zeichneKnopf();
    const koerper = fuerServer(z.entwurf);
    let neuLaden = false;
    try {
      const antwort = await api(`${pfad}/einstellungen`, { methode: 'PUT', json: koerper });
      if (z.gestoppt) return;
      const st = antwort?.status;
      z.sendet = false;
      if (st && typeof st === 'object') {
        z.status = st;
        z.server = ausServer(st.einstellungen, z.entwurf, st);
        z.entwurf = { ...z.server };
        if (st.unterstuetzt === false) { uebernehmeStatus(st); return; }
        formularSetzen();
        zeichneStatus(st);
        zeichneKontingent(st.kontingent);
      }
      zeigeMeldung({ art: 'ok', text: TEXT.uebernommen });
    } catch (e) {
      if (z.gestoppt || e?.status === 401) return;
      z.sendet = false;
      zeigeMeldung({ art: 'fehler', text: fehlerText(e) });
      // Kontingent erschöpft, Wallbox nicht steuerbar oder nicht mehr da: Stand neu holen (zählt nicht)
      neuLaden = [404, 409, 429].includes(e?.status);
    } finally {
      if (!z.gestoppt) {
        z.sendet = false;
        zeichneKnopf();
        if (document.activeElement === document.body) t.knopf.focus();
        if (neuLaden) laden();
      }
    }
  }

  function stoppen() {
    if (z.gestoppt) return;
    z.gestoppt = true;
    clearTimeout(z.timer);
    document.removeEventListener('visibilitychange', beiSichtbarkeit);
    container.replaceChildren();
    container.removeAttribute('aria-busy');
  }

  return { stoppen };
}

/** Platzhalter in der Form der Ansicht (Instrument, Leiste, Karte „Laden“). */
function skelett() {
  const teil = (klasse) => h('span', { class: `skelett ${klasse}`, 'aria-hidden': 'true' });
  return h('div', { class: 'wb wb-skelett' },
    h('p', { class: 'sr-only', text: 'Wird geladen …' }),
    h('div', { class: 'karte wb-skelett-karte', 'aria-hidden': 'true' },
      teil('skelett-text kurz'), teil('skelett-held'), teil('skelett-text lang')),
    h('div', { class: 'karte wb-skelett-karte', 'aria-hidden': 'true' },
      teil('skelett-text kurz'),
      h('div', { class: 'wb-skelett-raster' }, [1, 2, 3, 4].map(() => teil('wb-skelett-modus'))),
      teil('skelett-text'), teil('skelett-text kurz')));
}
