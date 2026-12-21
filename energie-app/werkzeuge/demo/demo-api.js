/* FIX PV Energie: Demo ohne Server (gebaut von werkzeuge/demo_seite.py).

   Läuft vor der App (klassisches Skript vor den Modulen) und
   - stellt die Uhr der Seite auf den Start des Szenarios (Mittag oder Abend am Demo-Tag); von dort
     läuft sie normal weiter, nach dem aufgenommenen Zeitfenster lädt die Seite neu,
   - beantwortet die Abrufe der App unter /api/ aus den Aufnahmen in demo/*.json
     (gleiche Antworten wie der Demo-Server, kurz verzögert wie über das Netz),
   - spielt Ändern nach (Einstellungen, Einladungen, Freunde entfernen, Wallbox), im Arbeitsspeicher
     und je Laden neu, mit den Prüfungen und Fehlertexten des Servers,
   - ersetzt, was in einer Vorschau nicht geht: Teilen und Herunterladen (zeigt das Teilbild an).
   Szenario und Anmeldung überdauern das Neuladen in window.name, ohne Speicher-APIs (die in einer
   Vorschau fehlen können). index.html schaltet das Szenario per postMessage. */
(() => {
  'use strict';

  const META = /*@@META@@*/ null;   // vom Build: { datum, fensterMs, szenarien: { mittag: ms, abend: ms } }
  const EchtesDatum = window.Date;
  const echterFetch = window.fetch.bind(window);
  const ORDNER = new URL('.', document.currentScript.src);   // …/demo/
  const VERZOEGERUNG_MS = 140;

  // ------------------------------------------------------------------ Zustand (Szenario, Anmeldung)
  let zustand = {};
  try { zustand = JSON.parse(window.name || '{}'); } catch { zustand = {}; }
  if (!zustand || typeof zustand !== 'object' || zustand.fixpvDemo !== 1) zustand = {};
  if (!Object.hasOwn(META.szenarien, zustand.szenario)) zustand.szenario = Object.keys(META.szenarien)[0];
  zustand.angemeldet = zustand.angemeldet === true;
  function merke() {
    try {
      window.name = JSON.stringify({ fixpvDemo: 1, szenario: zustand.szenario, angemeldet: zustand.angemeldet });
    } catch { /* dann gilt es nur bis zum Neuladen */ }
  }
  merke();

  // ------------------------------------------------------------------ Uhr
  const start = META.szenarien[zustand.szenario];
  const versatz = start - EchtesDatum.now();
  class DemoDatum extends EchtesDatum {
    constructor(...werte) {
      if (werte.length === 0) super(EchtesDatum.now() + versatz);
      else super(...werte);
    }
    static now() { return EchtesDatum.now() + versatz; }
    static [Symbol.hasInstance](x) { return x instanceof EchtesDatum; }
  }
  window.Date = DemoDatum;
  // Nach dem aufgenommenen Fenster von vorn (Szenario, Anmeldung und Ansicht bleiben)
  setInterval(() => { if (DemoDatum.now() >= start + META.fensterMs) location.reload(); }, 20000);

  // ------------------------------------------------------------------ Aufnahmen laden
  function ladeJson(name) {
    return echterFetch(new URL(name, ORDNER)).then((r) => {
      if (!r.ok) throw new Error(`${name}: ${r.status}`);
      return r.json();
    });
  }
  const basisP = ladeJson('basis.json');
  const szenarioP = ladeJson(`szenario-${zustand.szenario}.json`);
  const monate = new Map();
  function monatsDatei(id, monat) {
    const name = `tage/${id}-${monat}.json`;
    if (!monate.has(name)) monate.set(name, ladeJson(name).catch((e) => { monate.delete(name); throw e; }));
    return monate.get(name);
  }
  basisP.catch(() => {});
  szenarioP.catch(() => {});

  // ------------------------------------------------------------------ Auspacken (siehe demo_seite.py)
  function entpacken(w) {
    if (Array.isArray(w)) return w.map(entpacken);
    if (w && typeof w === 'object') {
      if ('§k' in w) return w['§z'].map((zeile) => Object.fromEntries(w['§k'].map((k, i) => [k, entpacken(zeile[i])])));
      return Object.fromEntries(Object.entries(w).map(([k, v]) => [k, entpacken(v)]));
    }
    return w;
  }

  const fWien = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Europe/Vienna', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  });
  const zwei = (n) => String(n).padStart(2, '0');
  /** Sekunden seit 1970 → Wiener Ortszeit mit Versatz, wie der Server sie schreibt. */
  function zeitWien(sekunden) {
    const ms = sekunden * 1000;
    const t = {};
    for (const teil of fWien.formatToParts(new EchtesDatum(ms))) t[teil.type] = teil.value;
    const lokal = EchtesDatum.UTC(+t.year, +t.month - 1, +t.day, +t.hour, +t.minute, +t.second);
    const minuten = Math.round((lokal - ms) / 60000);
    const betrag = Math.abs(minuten);
    return `${t.year}-${t.month}-${t.day}T${t.hour}:${t.minute}:${t.second}`
      + `${minuten < 0 ? '-' : '+'}${zwei(Math.floor(betrag / 60))}:${zwei(betrag % 60)}`;
  }

  /** Verdichteter Tagesverlauf → Antwort wie GET /api/anlagen/{id}/tag; `anzahl`: nur die ersten Punkte. */
  function tagAus(k, anzahl) {
    let sekunden;
    if (k.achse) {
      const [beginn, schritt, n] = k.achse;
      sekunden = Array.from({ length: n }, (_, i) => beginn + i * schritt);
    } else {
      sekunden = k.zeiten;
    }
    if (anzahl !== undefined) sekunden = sekunden.slice(0, anzahl);
    const felder = Object.keys(k.spalten);
    const punkte = sekunden.map((s, i) => {
      const p = { zeit: zeitWien(s) };
      for (const f of felder) {
        const spalte = k.spalten[f];
        const roh = spalte === null ? null : spalte[1][i];
        p[f] = roh === null ? null : roh / 10 ** spalte[0];
      }
      return p;
    });
    return { datum: k.datum, punkte, bilanz: k.bilanz };
  }

  /** Antwort aus einer Zeitleiste [[ab ms, Antwort], …]: die letzte, die zur Uhr der Seite schon galt. */
  function ausLeiste(leiste) {
    const jetzt = DemoDatum.now();
    let wahl = leiste[0];
    for (const eintrag of leiste) {
      if (eintrag[0] > jetzt) break;
      wahl = eintrag;
    }
    return wahl[1];
  }

  // ------------------------------------------------------------------ Antworten
  function json(status, daten) {
    return new Response(JSON.stringify(daten), { status, headers: { 'content-type': 'application/json' } });
  }
  const leer = () => new Response(null, { status: 204 });

  // ------------------------------------------------------------------ Gemeinschaft (B2): Ändern im Browser
  // Zustand `sim` im Arbeitsspeicher, je Laden neu, gefüllt aus den Aufnahmen. Prüfungen wie der Server
  // (VERTRAG-GEMEINSCHAFT 6.2, 6.4), Fehlertexte aus den Aufnahmen (basis.texte, gemessen beim Bau).
  const GRENZE_EINLADUNGEN = 10;
  const EINLADUNG_S = 7 * 86400;
  const MODI = ['sonne', 'sonne_netz', 'sofort', 'zeitplan'];
  const UHRZEIT = /^([01]\d|2[0-3]):(00|15|30|45)(?::00)?$/;
  const WALLBOX_FELDER = ['modus', 'min_leistung_kw', 'max_leistung_kw', 'zeitplan_beginn', 'zeitplan_ende', 'ziel_kwh'];
  let simP = null;
  function simulation() {
    simP ??= basisP.then((basis) => ({
      einstellungen: structuredClone(basis.fest['/api/einstellungen']),
      standardName: basis.fest['/api/einstellungen'].anzeigename,
      freunde: structuredClone(basis.fest['/api/freunde']),
      codes: new Map(),     // Code → Einladungs-ID der eigenen offenen Einladungen (nie in einer Antwort außer bei POST)
      wallbox: {},          // Anlagen-ID → Einstellungen seit dem Laden
      befehle: 0,           // übernommene Wallbox-Änderungen seit dem Laden (zählen im Kontingent)
    }));
    return simP;
  }
  const zufall = (n) => crypto.getRandomValues(new Uint8Array(n));
  const hex = (n) => Array.from(zufall(n), (b) => b.toString(16).padStart(2, '0')).join('');
  /** 24 Zeichen base64url wie secrets.token_urlsafe(18) auf dem Server. */
  const neuerCode = () => btoa(String.fromCharCode(...zufall(18))).replace(/\+/g, '-').replace(/\//g, '_');
  function ausJson(text) {
    try { return JSON.parse(text || 'null'); } catch { return undefined; }
  }
  const objekt = (d) => d !== null && typeof d === 'object' && !Array.isArray(d);
  const ungueltig = () => json(422, { detail: [{ type: 'model_attributes_type', loc: ['body'], msg: 'Input should be a valid dictionary' }] });
  /** Wie anzeigename_normalisieren() auf dem Server: NFC, Leerraum zu einem Leerzeichen, ohne Steuerzeichen. */
  function normalisiert(text) {
    return text.normalize('NFC').replace(/\s/gu, ' ').replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Zl}\p{Zp}]/gu, '')
      .split(' ').filter(Boolean).join(' ');
  }
  function uhrzeit(x) {
    const m = typeof x === 'string' ? UHRZEIT.exec(x.trim()) : null;
    return m ? `${m[1]}:${m[2]}` : null;
  }
  const zehntel = (x) => (typeof x === 'number' && Number.isFinite(x) ? Math.round(x * 10) / 10 : null);

  /** Status aus der Zeitleiste, Einstellungen und Kontingent aus `sim`. */
  function wallboxStatus(id, aufnahme, s) {
    const status = entpacken(aufnahme);
    if (s.wallbox[id]) status.einstellungen = { ...s.wallbox[id] };
    const k = status.kontingent;
    if (k) {
      k.verbraucht += s.befehle;
      k.rest = Math.max(k.grenze - k.reserve - k.verbraucht, 0);
    }
    return status;
  }

  async function wallboxEinstellen(id, koerper, basis, t) {
    if (!basis.fest['/api/anlagen'].some((a) => a.id === id)) return json(404, { detail: t.nichtGefunden });
    const zeitleiste = (await szenarioP).leisten[`${id}/wallbox`];
    if (!zeitleiste) return json(404, { detail: t.keineWallbox });
    const s = await simulation();
    const status = wallboxStatus(id, ausLeiste(zeitleiste), s);
    const d = ausJson(koerper);
    if (!objekt(d)) return ungueltig();
    const fehler = (text) => json(422, { detail: text });
    const { mindestleistung_kw: min, nennleistung_kw: nenn } = status;
    if (!MODI.includes(d.modus)) return fehler(t.wallboxLademodus);
    const hoechst = zehntel(d.max_leistung_kw);
    if (hoechst === null || hoechst < min || hoechst > nenn) return fehler(t.wallboxHoechstleistung);
    let mindest = null;
    if (d.modus === 'sonne_netz') {
      mindest = zehntel(d.min_leistung_kw);
      if (mindest === null || mindest < min || mindest > hoechst) return fehler(t.wallboxMindestleistung);
    }
    let beginn = null;
    let ende = null;
    if (d.modus === 'zeitplan') {
      beginn = uhrzeit(d.zeitplan_beginn);
      ende = uhrzeit(d.zeitplan_ende);
      if (beginn === null || ende === null) return fehler(t.wallboxViertelstunde);
      if (beginn === ende) return fehler(t.wallboxGleicheZeit);
    }
    const ziel = d.ziel_kwh ?? null;
    if (ziel !== null && !(Number.isInteger(ziel) && ziel >= 1 && ziel <= 100)) return fehler(t.wallboxZielenergie);
    const neu = { modus: d.modus, min_leistung_kw: mindest, max_leistung_kw: hoechst, zeitplan_beginn: beginn,
      zeitplan_ende: ende, ziel_kwh: ziel };
    if (WALLBOX_FELDER.every((f) => neu[f] === (status.einstellungen?.[f] ?? null))) {
      return json(200, { geaendert: false, status });   // gleich wie bisher: zählt nicht
    }
    if (status.kontingent && status.kontingent.rest <= 0) return json(429, { detail: t.wallboxKeineAenderung });
    s.wallbox[id] = neu;
    s.befehle += 1;    // ein Steuerbefehl je Übernehmen, egal wie viele Werte sich ändern
    return json(200, { geaendert: true, status: wallboxStatus(id, ausLeiste(zeitleiste), s) });
  }

  async function gemeinschaft(methode, pfad, koerper, basis, t) {
    const s = await simulation();
    if (pfad === '/api/einstellungen') {
      if (methode === 'GET') return json(200, s.einstellungen);
      if (methode !== 'PUT') return json(405, { detail: 'Method Not Allowed' });
      const d = ausJson(koerper);
      if (!objekt(d) || typeof d.anzeigename !== 'string' || !Array.isArray(d.freunde_anlagen)
        || ['vergleich', 'angebote', 'freunde_werte'].some((k) => typeof d[k] !== 'boolean')
        || d.freunde_anlagen.some((a) => typeof a !== 'string')) return ungueltig();
      const name = normalisiert(d.anzeigename);
      const laenge = [...name].length;
      if (name !== normalisiert(s.standardName) && (laenge < 2 || laenge > 40)) return json(422, { detail: t.anzeigename });
      const eigene = basis.fest['/api/anlagen'].map((a) => a.id);
      if (d.freunde_anlagen.some((a) => !eigene.includes(a))) return json(422, { detail: t.fremdeAnlage });
      s.einstellungen = { anzeigename: name, vergleich: d.vergleich, angebote: d.angebote,
        freunde_werte: d.freunde_werte, freunde_anlagen: [...new Set(d.freunde_anlagen)].sort() };
      s.freunde.ich.anzeigename = name;
      return json(200, s.einstellungen);
    }
    if (pfad === '/api/freunde') {
      return methode === 'GET' ? json(200, s.freunde) : json(405, { detail: 'Method Not Allowed' });
    }
    if (pfad === '/api/freunde/einladungen') {
      if (methode !== 'POST') return json(405, { detail: 'Method Not Allowed' });
      if (s.freunde.einladungen.length >= GRENZE_EINLADUNGEN) return json(409, { detail: t.einladungenVoll });
      const jetzt = Math.floor(DemoDatum.now() / 1000);
      const einladung = { id: hex(6), erstellt: zeitWien(jetzt), ablauf: zeitWien(jetzt + EINLADUNG_S) };
      const code = neuerCode();
      s.freunde.einladungen.push(einladung);
      s.codes.set(code, einladung.id);
      return json(201, { ...einladung, code });
    }
    const einladung = /^\/api\/freunde\/einladungen\/([^/]+)$/.exec(pfad);
    if (einladung) {
      if (methode !== 'DELETE') return json(405, { detail: 'Method Not Allowed' });
      const id = decodeURIComponent(einladung[1]);
      const i = s.freunde.einladungen.findIndex((e) => e.id === id);
      if (i < 0) return json(404, { detail: t.einladungWeg });
      s.freunde.einladungen.splice(i, 1);
      for (const [code, eid] of s.codes) if (eid === id) s.codes.delete(code);
      return leer();
    }
    if (pfad === '/api/freunde/einladung/pruefen' || pfad === '/api/freunde/einladung/annehmen') {
      if (methode !== 'POST') return json(405, { detail: 'Method Not Allowed' });
      const d = ausJson(koerper);
      if (!objekt(d) || typeof d.code !== 'string') return ungueltig();
      // Die Demo kennt nur erfundene Freunde: fremde Codes gibt es hier nicht, eigene erkennt sie.
      return s.codes.has(d.code) ? json(422, { detail: t.eigeneEinladung }) : json(404, { detail: t.einladungUngueltig });
    }
    const freund = /^\/api\/freunde\/([^/]+)$/.exec(pfad);
    if (freund) {
      if (methode !== 'DELETE') return json(405, { detail: 'Method Not Allowed' });
      const kennung = decodeURIComponent(freund[1]);
      const i = s.freunde.freunde.findIndex((f) => f.kennung === kennung);
      if (i < 0) return json(404, { detail: t.freundschaftWeg });
      s.freunde.freunde.splice(i, 1);
      return leer();
    }
    if (pfad === '/api/huawei/verbindung') {
      if (methode === 'GET') return json(200, basis.fest[pfad]);
      return methode === 'DELETE' ? leer() : json(405, { detail: 'Method Not Allowed' });
    }
    if (pfad === '/api/huawei/verbindung/start') {
      return methode === 'POST' ? json(409, { detail: t.huaweiNichtEingerichtet }) : json(405, { detail: 'Method Not Allowed' });
    }
    const wallbox = /^\/api\/anlagen\/([^/]+)\/wallbox\/einstellungen$/.exec(pfad);
    if (wallbox) {
      return methode === 'PUT' ? wallboxEinstellen(decodeURIComponent(wallbox[1]), koerper, basis, t)
        : json(405, { detail: 'Method Not Allowed' });
    }
    return json(404, { detail: 'Not Found' });
  }
  const GEMEINSCHAFT = /^\/api\/(einstellungen$|freunde(\/|$)|huawei\/|anlagen\/[^/]+\/wallbox\/einstellungen$)/;

  async function beantworte(methode, pfad, such, koerper) {
    const basis = await basisP;
    const t = basis.texte;
    if (pfad === '/api/gesundheit' || pfad === '/api/kontakt') return json(200, basis.fest[pfad]);
    if (pfad === '/api/login' && methode === 'POST') {
      let d = {};
      try { d = JSON.parse(koerper || '{}'); } catch { /* bleibt leer */ }
      const name = String(d?.benutzer ?? '').trim().toLowerCase();
      if (name === 'demo' && d?.passwort === 'demo') {
        zustand.angemeldet = true;
        merke();
        return json(200, basis.fest.login);
      }
      return json(401, { detail: t.falscheAnmeldung });
    }
    if (pfad === '/api/logout' && methode === 'POST') {
      zustand.angemeldet = false;
      merke();
      return json(200, basis.fest.logout);
    }
    if (GEMEINSCHAFT.test(pfad)) {   // Gemeinschaft (B2)
      return zustand.angemeldet ? gemeinschaft(methode, pfad, koerper, basis, t) : json(401, { detail: t.nichtAngemeldet });
    }
    if (methode !== 'GET') return json(405, { detail: 'Method Not Allowed' });
    if (!zustand.angemeldet) {
      return (pfad === '/api/ich' || pfad.startsWith('/api/anlagen')) ? json(401, { detail: t.nichtAngemeldet })
        : json(404, { detail: 'Not Found' });
    }
    if (pfad === '/api/ich' || pfad === '/api/anlagen') return json(200, basis.fest[pfad]);

    const m = /^\/api\/anlagen\/([^/]+)\/(live|tag|monat|einblicke|meldungen|jahr|wallbox)$/.exec(pfad);
    if (!m) return json(404, { detail: 'Not Found' });
    const id = decodeURIComponent(m[1]);
    const art = m[2];
    const anlage = basis.fest['/api/anlagen'].find((a) => a.id === id);
    if (!anlage) return json(404, { detail: t.nichtGefunden });
    const sz = await szenarioP;
    const leiste = (name) => entpacken(ausLeiste(sz.leisten[`${id}/${name}`]));
    const heute = basis.datum;
    const seit = anlage.inbetriebnahme;

    if (art === 'live' || art === 'einblicke' || art === 'meldungen') return json(200, leiste(art));
    if (art === 'wallbox') {   // Gemeinschaft (B2): Zeitleiste nur für Anlagen mit Ladestation
      const zeitleiste = sz.leisten[`${id}/wallbox`];
      return zeitleiste ? json(200, wallboxStatus(id, ausLeiste(zeitleiste), await simulation()))
        : json(404, { detail: t.keineWallbox });
    }

    if (art === 'tag') {
      const datum = such.get('datum') || heute;
      if (!/^\d{4}-\d{2}-\d{2}$/.test(datum)) return json(422, { detail: t.tagFrueh });
      if (datum > heute) return json(422, { detail: t.tagZukunft });
      if (datum < seit) return json(422, { detail: t.tagFrueh });
      if (datum === heute) {
        const e = ausLeiste(sz.leisten[`${id}/tag`]);
        return json(200, { ...tagAus(sz.heute[id], e['§heute']), bilanz: e.bilanz });
      }
      const datei = await monatsDatei(id, datum.slice(0, 7));
      return datei[datum] ? json(200, tagAus(datei[datum])) : json(422, { detail: t.tagFrueh });
    }

    if (art === 'monat') {
      const jahr = Number(such.get('jahr') || heute.slice(0, 4));
      const monat = Number(such.get('monat') || heute.slice(5, 7));
      const kennung = `${jahr}-${zwei(monat)}`;
      if (kennung > heute.slice(0, 7)) return json(422, { detail: t.monatZukunft });
      if (kennung < seit.slice(0, 7)) return json(422, { detail: t.monatFrueh });
      if (kennung === heute.slice(0, 7)) return json(200, leiste('monat'));
      const verlauf = basis.monate[id]?.[kennung];
      return verlauf ? json(200, entpacken(verlauf)) : json(422, { detail: t.monatFrueh });
    }

    // art === 'jahr'
    const jahr = Number(such.get('jahr') || heute.slice(0, 4));
    if (jahr > Number(heute.slice(0, 4))) return json(422, { detail: t.jahrZukunft });
    if (jahr < Number(seit.slice(0, 4))) return json(422, { detail: t.jahrFrueh });
    if (jahr === Number(heute.slice(0, 4))) return json(200, leiste('jahr'));
    const rueckblick = basis.jahre[id]?.[String(jahr)];
    return rueckblick ? json(200, entpacken(rueckblick)) : json(422, { detail: t.jahrFrueh });
  }

  window.fetch = async function demoFetch(eingabe, optionen = {}) {
    const ziel = typeof eingabe === 'string' ? eingabe : eingabe?.url;
    if (typeof ziel !== 'string' || !ziel.startsWith('/api/')) return echterFetch(eingabe, optionen);
    const url = new URL(ziel, 'https://demo.invalid');
    const methode = String(optionen.method || 'GET').toUpperCase();
    await new Promise((fertig) => setTimeout(fertig, VERZOEGERUNG_MS));
    try {
      return await beantworte(methode, url.pathname, url.searchParams, optionen.body);
    } catch (fehler) {
      console.warn('Demo-Daten nicht geladen:', fehler);
      return json(503, { detail: 'Die Anlagendaten sind gerade nicht abrufbar. Bitte versuchen Sie es später noch einmal.' });
    }
  };

  // ------------------------------------------------------------------ Was die Vorschau nicht kann
  // Teilen gibt es in der Vorschau nicht: Knöpfe dafür blendet die App dann selbst aus bzw. lädt herunter.
  for (const name of ['share', 'canShare']) {
    try { Object.defineProperty(Navigator.prototype, name, { value: undefined, configurable: true, writable: true }); } catch { /* egal */ }
  }
  // Herunterladen auch nicht: Das Teilbild der Story erscheint stattdessen in einem Fenster.
  const echterKlick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function klick() {
    if (this.hasAttribute('download') && this.href.startsWith('blob:')) {
      zeigeBild(this.href);
      return undefined;
    }
    return echterKlick.call(this);
  };

  const STIL = `
    .demo-bild { border: 0; padding: 0; background: #0E1311; color: #E8EEEA; border-radius: 20px;
      width: min(92vw, 400px); max-height: 92vh; box-shadow: 0 24px 80px rgb(0 0 0 / .6);
      font: 15px/1.5 Inter, system-ui, sans-serif; }
    .demo-bild::backdrop { background: rgb(3 5 4 / .78); }
    .demo-bild > div { display: grid; gap: 12px; padding: 14px; }
    .demo-bild img { width: 100%; max-height: 64vh; object-fit: contain; border-radius: 12px; display: block; }
    .demo-bild p { margin: 0 4px; color: #A9B6AF; }
    .demo-bild button { min-height: 44px; border: 0; border-radius: 999px; background: #57B33E; color: #04110A;
      font: 600 15px/1 Inter, system-ui, sans-serif; cursor: pointer; }
    .demo-bild button:focus-visible { outline: 2px solid #7CDB5C; outline-offset: 3px; }`;
  function zeigeBild(url) {
    if (!document.getElementById('demo-bild-stil')) {
      const stil = document.createElement('style');
      stil.id = 'demo-bild-stil';
      stil.textContent = STIL;
      document.head.append(stil);
    }
    const fenster = document.createElement('dialog');
    fenster.className = 'demo-bild';
    fenster.setAttribute('aria-label', 'Teilbild');
    const innen = document.createElement('div');
    const bild = document.createElement('img');
    bild.src = url;
    bild.alt = 'Teilbild „Mein Solarjahr“';
    const text = document.createElement('p');
    text.textContent = 'So sieht das Teilbild aus. In der App teilt oder speichert man es mit einem Tipp.';
    const zu = document.createElement('button');
    zu.type = 'button';
    zu.textContent = 'Schließen';
    zu.addEventListener('click', () => fenster.close());
    innen.append(bild, text, zu);
    fenster.append(innen);
    fenster.addEventListener('close', () => fenster.remove());
    document.body.append(fenster);
    try { fenster.showModal(); } catch { fenster.setAttribute('open', ''); }
    zu.focus();
  }

  // Ohne „allow-forms“ verwirft der Browser das Absenden, bevor die App davon erfährt. Deshalb schickt
  // die Demo das submit-Ereignis selbst (Klick oder Eingabetaste auf dem Absenden-Knopf), die App
  // verhindert das Absenden ohnehin und meldet per fetch an.
  document.addEventListener('click', (e) => {
    const knopf = e.target instanceof Element ? e.target.closest('button, input[type="submit"]') : null;
    const formular = knopf?.type === 'submit' ? knopf.form : null;
    if (!formular || e.defaultPrevented) return;
    e.preventDefault();
    formular.dispatchEvent(new SubmitEvent('submit', { bubbles: true, cancelable: true, submitter: knopf }));
  }, true);

  // Manche Vorschauen verbieten die Verlauf-API: dann wenigstens den Anker setzen statt abzubrechen.
  for (const name of ['pushState', 'replaceState']) {
    const echt = History.prototype[name];
    History.prototype[name] = function verlauf(...werte) {
      try {
        return echt.apply(this, werte);
      } catch {
        if (name === 'replaceState' && typeof werte[2] === 'string') {
          try {
            const ziel = new URL(werte[2], location.href);
            if (ziel.hash !== location.hash) location.replace(ziel.hash || '#');
          } catch { /* egal */ }
        }
        return undefined;
      }
    };
  }

  // ------------------------------------------------------------------ Handyrahmen
  // Im Rahmen auf dem PC wirkt die breite graue Bildlaufleiste fremd: schmal und dezent wie am Handy.
  // Über CSSOM statt <style>, damit keine Inhaltsrichtlinie der Vorschau im Weg steht.
  if (window.parent !== window) {
    const wurzel = document.documentElement.style;
    wurzel.setProperty('scrollbar-width', 'thin');
    wurzel.setProperty('scrollbar-color', 'rgba(128, 128, 128, 0.4) transparent');
  }

  // ------------------------------------------------------------------ Szenario von index.html
  window.addEventListener('message', (e) => {
    if (e.source !== window.parent || e.data?.fixpvDemo !== 'szenario') return;
    if (!Object.hasOwn(META.szenarien, e.data.wert) || e.data.wert === zustand.szenario) return;
    zustand.szenario = e.data.wert;
    merke();
    location.reload();
  });
  if (window.parent !== window) {
    try { window.parent.postMessage({ fixpvDemo: 'bereit', szenario: zustand.szenario }, '*'); } catch { /* egal */ }
  }
})();
