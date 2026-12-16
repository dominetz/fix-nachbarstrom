/* Diagramme (Tagesverlauf als Linien/Flächen, Monat als Balken): SVG, Tooltip, Tastatur, Bildschirmleser.
   Gestaltung „Messinstrument“ (Feinschliff 16.12.): Haarlinien-Raster, ruhige Achsen mit Stundenstrichen,
   Kurven monoton kubisch (geht durch jeden Punkt, schwingt nie über, nie unter null) und auf die Auflösung
   des Bildschirms geglättet (σ ≈ ¾ Bildpunkt) – Tooltip, Tabelle und Kennzahlen zeigen immer die Messwerte.
   Solar als Verlaufsfläche, Verbrauch als Linie, Netzbezug als Kupferfläche (Anteil am Verbrauch) mit
   gestrichelter Oberkante über der Verbrauchslinie (nicht nur über Farbe unterscheidbar). Glühen nur am
   kleinen „Jetzt“-Punkt; der gewählte Balken hebt sich über Füllung, Spalte und Wert-Chip ab.
   Schrift aus der Skala (--fs-11/13/15), Ränder nach gemessener Schrift (wächst mit der Browser-Schrift).
   Farben und Stärken stehen als --d-* in css/diagramme.css. Importiert app.js nie.
   Export: linienDiagramm(ziel, cfg), balkenDiagramm(ziel, cfg), schoenesMax(wert, minimum).
   linienDiagramm-cfg optional zusätzlich: datum (ISO-Tag des Diagramms) oder jetzt (Minute des Tages, null =
   keine Marke). Ohne beides gilt das data-iso des umgebenden Rahmens (#tag-inhalt), sonst keine Marke.
   glaettung: σ in Minuten (0 = aus), Standard ≈ ¾ Bildpunkt. Serie optional: strich ('gestrichelt'),
   anteil (Fläche ohne Verlauf) – beides Standard bei farbe 'netz'. */

// ------------------------------------------------------------------ Hilfen (wie in app.js)
const $ = (sel, wurzel = document) => wurzel.querySelector(sel);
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
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  for (const kind of kinder.flat(Infinity)) {
    if (kind === null || kind === undefined || kind === false) continue;
    el.append(kind instanceof Node ? kind : String(kind));
  }
  return el;
}
function ansagen(text) { const a = $('#ansage'); if (!a) return; a.textContent = ''; setTimeout(() => { a.textContent = text; }, 30); }
const NBSP = ' ';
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
function kwhZahl(w) { return !istZahl(w) ? '–' : zahl(w, Math.abs(w) >= 100 ? 0 : 1); }
function kwh(w) { return istZahl(w) ? kwhZahl(w) + NBSP + 'kWh' : '–'; }
function tageImMonat(jahr, monat) { return new Date(Date.UTC(jahr, monat, 0)).getUTCDate(); }
function uhrText(min) { return `${String(Math.floor(min / 60) % 25).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`; }

// ------------------------------------------------------------------ Zeit (Europe/Vienna), Bewegung, IDs
const fWien = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Europe/Vienna', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
function wienJetzt() {
  const t = {};
  for (const p of fWien.formatToParts(new Date())) t[p.type] = p.value;
  return { iso: `${t.year}-${t.month}-${t.day}`, minute: (Number(t.hour) % 24) * 60 + Number(t.minute) };
}
const bewegungAus = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
let laufNr = 0;
const neueId = (name) => `d-${name}-${++laufNr}`;      // eindeutig je Zeichnung (zwei Liniendiagramme je Seite)
const EINBLENDEN_MS = 560;                              // Einstieg ≤ 600 ms, Kurve aus --ease

/** --ease als SMIL-keySplines („x1 y1 x2 y2“), damit der Wisch dieselbe Kurve hat wie die CSS-Bewegungen. */
function easeSpline() {
  const wert = getComputedStyle(document.documentElement).getPropertyValue('--ease') || '';
  const m = /cubic-bezier\(([^)]+)\)/.exec(wert);
  const z = m ? m[1].split(',').map(Number) : [];
  return z.length === 4 && z.every((v) => Number.isFinite(v) && v >= 0 && v <= 1) ? z.join(' ') : '0.2 0.8 0.2 1';
}

/** Haarlinien liegen auf halben Pixeln, damit 1 px scharf bleibt. */
const px = (v) => Math.round(v) + 0.5;
const f1 = (v) => v.toFixed(1);
const farbe = (se) => `var(--${se.farbe})`;
/** Netzbezug ist gestrichelt (Form statt nur Farbe), alle anderen Linien durchgezogen. */
const strichArt = (se) => se?.strich ?? (se?.farbe === 'netz' ? 'gestrichelt' : null);
/** Netzbezug tönt seinen Anteil (Fläche ohne Verlauf): zeigt, welcher Teil des Verbrauchs aus dem Netz kam. */
const anteilFlaeche = (se) => !se?.flaeche && (se?.anteil ?? se?.farbe === 'netz');

// σ der Anzeige-Glättung in Bildpunkten: nimmt nur, was feiner ist als der Bildschirm auflöst (bei 5-Minuten-Werten
// liegt auf dem Telefon rund ein Messwert je Bildpunkt). Ausschläge ab 15 Minuten behalten ≈ 97 % ihrer Höhe.
const GLAETTUNG_PX = 0.75;
const NULL_PX = 0.6;         // Strecken flacher als das liegen auf der Nulllinie (die zeichnet sie selbst)
const DECKUNG_PX = 1.25;     // so nah an der Verbrauchslinie gilt Netzbezug als deckungsgleich

// ------------------------------------------------------------------ Kurven
/** Anzeigewerte einer Serie: Messwerte, je Segment mit einem Gauß-Kern (σ in Minuten) geglättet, Ränder normiert.
    Nur für die Zeichnung – Tooltip, Tabelle und Kennzahlen bleiben Messwerte. Positive Gewichte: nie unter null. */
function anzeigeWerte(punkte, segmente, k, sigma) {
  const werte = punkte.map((p) => n(p[k]));
  if (!(sigma > 0.05)) return werte;
  const aus = werte.slice();
  const reichweite = 3 * sigma;
  const nenner = 2 * sigma * sigma;
  for (const [a, b] of segmente) {
    for (let i = a; i < b; i += 1) {
      const x = punkte[i].x;
      let summe = 0;
      let gewicht = 0;
      for (let j = i; j >= a && x - punkte[j].x <= reichweite; j -= 1) {
        const g = Math.exp(-((x - punkte[j].x) ** 2) / nenner);
        summe += g * werte[j]; gewicht += g;
      }
      for (let j = i + 1; j < b && punkte[j].x - x <= reichweite; j += 1) {
        const g = Math.exp(-((punkte[j].x - x) ** 2) / nenner);
        summe += g * werte[j]; gewicht += g;
      }
      aus[i] = gewicht > 0 ? summe / gewicht : werte[i];
    }
  }
  return aus;
}

/** Monotone kubische Hermite-Kurve (Steffen 1990, wie d3.curveMonotoneX) als SVG-Pfad in Bildschirmkoordinaten:
    geht durch jeden Punkt und bleibt zwischen zwei Nachbarwerten – kein Überschwingen, also nie unter null.
    zeichne(i) === false lässt die Strecke i → i+1 aus. */
function kurvenPfad(xs, ys, zeichne) {
  const anz = xs.length;
  if (!anz) return '';
  if (anz === 1) return `M${f1(xs[0])} ${f1(ys[0])}`;
  const sek = [];
  for (let i = 0; i < anz - 1; i += 1) {
    const dx = xs[i + 1] - xs[i];
    sek.push(dx > 0 ? (ys[i + 1] - ys[i]) / dx : 0);
  }
  const m = new Array(anz).fill(0);
  if (anz === 2) {
    m[0] = sek[0]; m[1] = sek[0];
  } else {
    for (let i = 1; i < anz - 1; i += 1) {
      const h0 = xs[i] - xs[i - 1];
      const h1 = xs[i + 1] - xs[i];
      const p = h0 + h1 > 0 ? (sek[i - 1] * h1 + sek[i] * h0) / (h0 + h1) : 0;
      m[i] = (Math.sign(sek[i - 1]) + Math.sign(sek[i]))
        * Math.min(Math.abs(sek[i - 1]), Math.abs(sek[i]), 0.5 * Math.abs(p)) || 0;
    }
    // Ränder einseitig, auf Monotonie begrenzt
    const rand = (sk, nachbar) => {
      const t = (3 * sk - nachbar) / 2;
      return t * sk <= 0 ? 0 : Math.abs(t) > 3 * Math.abs(sk) ? 3 * sk : t;
    };
    m[0] = rand(sek[0], m[1]);
    m[anz - 1] = rand(sek[anz - 2], m[anz - 2]);
  }
  let d = '';
  let offen = false;
  for (let i = 0; i < anz - 1; i += 1) {
    if (zeichne && !zeichne(i)) { offen = false; continue; }
    if (!offen) { d += `M${f1(xs[i])} ${f1(ys[i])}`; offen = true; }
    const dx = (xs[i + 1] - xs[i]) / 3;
    d += `C${f1(xs[i] + dx)} ${f1(ys[i] + dx * m[i])} ${f1(xs[i + 1] - dx)} ${f1(ys[i + 1] - dx * m[i + 1])} ${f1(xs[i + 1])} ${f1(ys[i + 1])}`;
  }
  return d;
}

// ------------------------------------------------------------------ Schrift messen
/** Misst Texte in der Schrift einer Diagramm-Klasse (Achsen: --fs-11, Chip: --fs-13). Die Ränder richten sich
    danach, auch bei vergrößerter Browser-Schrift. Ohne Layout (verborgen) eine Schätzung aus der Schriftgröße. */
function schriftMesser(ziel) {
  const probe = s('svg', { class: 'd-mess', 'aria-hidden': 'true', focusable: 'false', width: 1, height: 1 });
  const text = s('text', { x: 0, y: 20 }, '0');
  probe.append(text);
  ziel.append(probe);
  const groessen = new Map();
  const breiten = new Map();
  const stelle = (klasse) => { if (text.getAttribute('class') !== klasse) text.setAttribute('class', klasse); };
  const groesse = (klasse = 'd-tick') => {
    if (!groessen.has(klasse)) {
      stelle(klasse);
      groessen.set(klasse, parseFloat(getComputedStyle(text).fontSize) || 11);
    }
    return groessen.get(klasse);
  };
  const breite = (t, klasse = 'd-tick') => {
    const schluessel = `${klasse}|${t}`;
    if (!breiten.has(schluessel)) {
      stelle(klasse);
      text.textContent = t;
      let w = 0;
      try { w = text.getComputedTextLength(); } catch { w = 0; }
      breiten.set(schluessel, w > 0 ? w : t.length * groesse(klasse) * 0.62);
    }
    return breiten.get(schluessel);
  };
  return { groesse, breite, fertig: () => probe.remove() };
}

// ------------------------------------------------------------------ Diagramme
export function schoenesMax(wert, minimum = 1) {
  if (typeof wert === 'object' && wert) return wert;
  const m = Math.max(istZahl(wert) ? wert : 0, minimum);
  for (const schritt of [0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000]) {
    if (m / schritt <= 4) return { max: Math.ceil(m / schritt - 1e-9) * schritt, schritt };
  }
  const schritt = 10 ** Math.ceil(Math.log10(m / 4));
  return { max: Math.ceil(m / schritt) * schritt, schritt };
}
function tickText(t) { return zahl(t, Number.isInteger(t) ? 0 : t * 10 === Math.round(t * 10) ? 1 : 2); }
function wertTicks(y) {
  const liste = [];
  for (let t = 0; t <= y.max + 1e-9; t += y.schritt) liste.push(t);
  return liste;
}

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

/** Einstieg nur bei neuem Inhalt (anderer Tag/Monat, nach Platzhalter) – nicht bei Größenänderung oder stillem Nachladen. */
function sollEinblenden(ziel, schluessel) {
  const neu = ziel._diagrammSchluessel !== schluessel || !ziel.querySelector('svg.d-svg');
  ziel._diagrammSchluessel = schluessel;
  return neu && !bewegungAus();
}

function tooltipElement(ziel) {
  let tt = ziel.querySelector('.d-tooltip');
  if (!tt) tt = h('div', { class: 'd-tooltip', 'aria-hidden': 'true', hidden: true });
  return tt;
}

/** Waagrechtes Haarlinien-Raster mit Beschriftung, Einheit über der Skala (Nulllinie zeichnet der Aufrufer). */
function zeichneWertachse(gruppe, { y, sy, links, rechts, oben, einheit, fs }) {
  for (const t of wertTicks(y)) {
    if (t > 0) {
      const yy = px(sy(t));
      gruppe.append(s('line', { class: 'd-raster', x1: links, x2: rechts, y1: yy, y2: yy }));
    }
    gruppe.append(s('text', { class: 'd-tick', x: links - 8, y: f1(sy(t) + fs * 0.34), 'text-anchor': 'end' }, tickText(t)));
  }
  if (einheit) gruppe.append(s('text', { class: 'd-einheit', x: links - 8, y: f1(ueberSkala(oben, fs)), 'text-anchor': 'end' }, einheit));
}
/** Grundlinie einer Beschriftung über der Skala (Einheit, „Jetzt“): frei über der obersten Zahl, wächst mit der Schrift. */
const ueberSkala = (oben, fs) => oben - fs * 0.4 - 4.5;

/** Verlauf für Flächen: oben die Serienfarbe, nach unten durchsichtig (Deckkraft je Modus in CSS). */
function flaechenVerlauf(id, farbwert, y1, y2) {
  const v = s('linearGradient', { id, x1: 0, x2: 0, y1, y2, gradientUnits: 'userSpaceOnUse' },
    s('stop', { offset: '0', class: 'd-stop-oben' }),
    s('stop', { offset: '.58', class: 'd-stop-mitte' }),
    s('stop', { offset: '1', class: 'd-stop-unten' }));
  v.style.setProperty('--d-farbe', farbwert);
  return v;
}

/** Weicher Lichthof (vorberechneter Verlauf statt Filter) – nur für den kleinen „Jetzt“-Punkt. */
function lichthof(id, farbwert) {
  const v = s('radialGradient', { id },
    s('stop', { offset: '0', class: 'd-hof-innen' }),
    s('stop', { offset: '1', class: 'd-hof-aussen' }));
  v.style.setProperty('--d-farbe', farbwert);
  return v;
}

export function linienDiagramm(ziel, cfg) {
  vorbereiteDiagramm(ziel, () => linienDiagramm(ziel, cfg));
  const { punkte, serien, hoehe = 220, einheit, beschreibung, tooltip } = cfg;
  const breite = Math.max(240, Math.round(ziel.clientWidth || 320));
  ziel._breite = breite;
  const y = schoenesMax(cfg.yMax, 1);

  // Ränder nach gemessener Schrift
  const mess = schriftMesser(ziel);
  const fs = mess.groesse('d-tick');
  const yBreite = Math.max(...wertTicks(y).map((t) => mess.breite(tickText(t))), einheit ? mess.breite(einheit, 'd-einheit') : 0);
  const zeitBreite = mess.breite('00:00');
  const plakette = { b: Math.ceil(mess.breite('00:00', 'd-plakette-text')) + 14, h: Math.round(mess.groesse('d-plakette-text')) + 7 };
  mess.fertig();
  const r = { l: Math.ceil(yBreite) + 10, r: 8, o: Math.round(fs) + 14, u: Math.round(fs) + 13 };
  const pw = breite - r.l - r.r;
  const ph = hoehe - r.o - r.u;
  const sx = (x) => r.l + (x / 1440) * pw;
  const sy = (v) => r.o + ph - (Math.min(Math.max(0, v), y.max) / y.max) * ph;
  const grund = sy(0);

  // Tag des Diagramms und „Jetzt“ (nur am heutigen Tag)
  const wien = wienJetzt();
  const datum = cfg.datum || ziel.closest('[data-iso]')?.dataset.iso || null;
  let jetzt = null;
  if (istZahl(cfg.jetzt)) jetzt = cfg.jetzt;
  else if (cfg.jetzt === undefined && datum && datum === wien.iso) {
    // Geht die Uhr des Geräts nach, beweist der letzte Messwert, dass es mindestens so spät ist
    jetzt = Math.max(wien.minute, punkte.length ? punkte[punkte.length - 1].x : 0);
  }

  const svg = s('svg', { class: 'd-svg', viewBox: `0 0 ${breite} ${hoehe}`, width: breite, height: hoehe, 'aria-hidden': 'true', focusable: 'false' });
  const defs = s('defs');
  const raster = s('g', { class: 'd-raster-gruppe' });
  if (jetzt !== null) {
    // Zukunft des heutigen Tages ganz leicht abgesetzt
    const xj = px(sx(Math.min(1440, Math.max(0, jetzt))));
    raster.append(s('rect', { class: 'd-zukunft', x: xj, y: r.o, width: Math.max(0, breite - r.r - xj), height: Math.max(0, grund - r.o) }));
  }
  zeichneWertachse(raster, { y, sy, links: r.l, rechts: breite - r.r, oben: r.o, einheit, fs });
  // Zeitachse: Stundenstriche wie auf einem Lineal, Beschriftung alle 6 Stunden (Enden nur, wenn Platz ist)
  for (let std = 0; std <= 24; std += 1) {
    const xx = px(sx(std * 60));
    const gross = std % 6 === 0;
    raster.append(s('line', { class: gross ? 'd-strich d-strich-gross' : 'd-strich', x1: xx, x2: xx, y1: px(grund) + 1, y2: px(grund) + (gross ? 5 : 3) }));
  }
  const mitEnden = pw / 4 - 1.5 * zeitBreite >= 12;
  const zeitMarken = (mitEnden ? [0, 6, 12, 18, 24] : [6, 12, 18]).map((std) => {
    const anker = std === 0 ? 'start' : std === 24 ? 'end' : 'middle';
    const el = s('text', { class: 'd-tick', x: f1(sx(std * 60)), y: hoehe - 4, 'text-anchor': anker }, `${String(std).padStart(2, '0')}:00`);
    raster.append(el);
    return { el, x: sx(std * 60), anker };
  });
  raster.append(s('line', { class: 'd-achse', x1: r.l, x2: breite - r.r, y1: px(grund), y2: px(grund) }));
  svg.append(defs, raster);

  // Lücken > 20 min (bzw. > 2,5 × üblicher Abstand) unterbrechen die Linie; Segmente als Indexbereiche [a, b)
  const abstaende = punkte.slice(1).map((p, i) => p.x - punkte[i].x).filter((d) => d > 0).sort((a, b) => a - b);
  const ueblich = abstaende.length ? abstaende[Math.floor(abstaende.length / 2)] : 5;
  const luecke = Math.max(20, ueblich * 2.5);
  const segmente = [];
  for (let i = 1, a = 0; i <= punkte.length; i += 1) {
    if (i === punkte.length || punkte[i].x - punkte[i - 1].x > luecke) { if (i > a) segmente.push([a, i]); a = i; }
  }

  // Anzeigewerte (geglättet) und Bildschirmkoordinaten je Serie
  const sigma = istZahl(cfg.glaettung) ? Math.max(0, cfg.glaettung) : (1440 / pw) * GLAETTUNG_PX;
  const xPx = punkte.map((p) => sx(p.x));
  const yPx = new Map(serien.map((se) => [se.schluessel, anzeigeWerte(punkte, segmente, se.schluessel, sigma).map(sy)]));
  const flaechenPfad = (ys, a, b) => `${kurvenPfad(xPx.slice(a, b), ys.slice(a, b))}L${f1(xPx[b - 1])} ${f1(grund)}L${f1(xPx[a])} ${f1(grund)}Z`;

  const gruppe = s('g', { class: 'd-serien' });
  // Flächen: Solar als Verlauf von der Spitze der Kurve bis zur Nulllinie, darüber der Netzbezug als Kupfer-Tönung
  for (const se of serien) {
    if (!se.flaeche) continue;
    const ys = yPx.get(se.schluessel);
    const id = neueId('verlauf');
    defs.append(flaechenVerlauf(id, farbe(se), Math.min(Math.min(...ys, grund), grund - 1), grund));
    for (const [a, b] of segmente) {
      if (b - a >= 2) gruppe.append(s('path', { class: 'd-flaeche', d: flaechenPfad(ys, a, b), fill: `url(#${id})` }));
    }
  }
  for (const se of serien) {
    if (!anteilFlaeche(se)) continue;
    const ys = yPx.get(se.schluessel);
    for (const [a, b] of segmente) {
      if (b - a < 2 || ys.slice(a, b).every((v) => grund - v < NULL_PX)) continue;
      const anteil = s('path', { class: 'd-anteil', d: flaechenPfad(ys, a, b) });
      anteil.style.setProperty('--d-farbe', farbe(se));
      gruppe.append(anteil);
    }
  }
  // Linien von unten nach oben: Verbrauch, Netzbezug (gestrichelt, über dem Verbrauch), Solar zuoberst.
  // Wo der Netzbezug den ganzen Verbrauch deckt, ist die Verbrauchslinie die Oberkante der Kupferfläche.
  const rang = (se) => (se.flaeche ? 2 : strichArt(se) ? 1 : 0);
  const folge = serien.map((se, i) => [se, i]).sort((a, b) => rang(a[0]) - rang(b[0]) || a[1] - b[1]).map(([se]) => se);
  const durchgezogen = serien.filter((o) => !o.flaeche && !strichArt(o));
  for (const se of folge) {
    const art = strichArt(se);
    const ys = yPx.get(se.schluessel);
    const unter = anteilFlaeche(se) ? durchgezogen.filter((o) => o !== se).map((o) => yPx.get(o.schluessel)) : [];
    for (const [a, b] of segmente) {
      const zeichne = (i) => {
        const j = a + i;
        if (grund - ys[j] < NULL_PX && grund - ys[j + 1] < NULL_PX) return false;
        return !unter.some((u) => Math.abs(u[j] - ys[j]) < DECKUNG_PX && Math.abs(u[j + 1] - ys[j + 1]) < DECKUNG_PX);
      };
      const d = kurvenPfad(xPx.slice(a, b), ys.slice(a, b), zeichne);
      if (!d) continue;
      const linie = s('path', { class: `d-linie${art ? ` d-linie-${art}` : ''}${se.flaeche ? ' d-linie-haupt' : ''}`, d });
      linie.style.setProperty('--d-farbe', farbe(se));
      gruppe.append(linie);
    }
  }
  svg.append(gruppe);

  // „Jetzt“: feine senkrechte Linie, Beschriftung, kleiner Punkt mit Lichthof am letzten Wert der ersten Serie
  if (jetzt !== null && punkte.length) {
    const xj = px(sx(Math.min(1440, Math.max(0, jetzt))));
    const marke = s('g', { class: 'd-jetzt' });
    marke.append(s('line', { class: 'd-jetzt-linie', x1: xj, x2: xj, y1: r.o - 4, y2: grund }));
    const anker = xj < r.l + 20 ? 'start' : xj > breite - r.r - 20 ? 'end' : 'middle';
    marke.append(s('text', { class: 'd-jetzt-text', x: anker === 'start' ? xj - 3 : anker === 'end' ? xj + 3 : xj, y: f1(ueberSkala(r.o, fs)), 'text-anchor': anker }, 'Jetzt'));
    const i = punkte.length - 1;
    const se0 = serien[0];
    if (se0 && jetzt - punkte[i].x <= Math.max(luecke, 30) && jetzt >= punkte[i].x - 10) {
      const hof = neueId('hof');
      defs.append(lichthof(hof, farbe(se0)));
      const cx = f1(xPx[i]);
      const cy = f1(yPx.get(se0.schluessel)[i]);
      marke.append(s('circle', { class: 'd-jetzt-hof', cx, cy, r: 11, fill: `url(#${hof})` }));
      const punkt = s('circle', { class: 'd-jetzt-punkt', cx, cy, r: 4 });
      punkt.style.setProperty('--d-farbe', farbe(se0));
      marke.append(punkt);
    }
    svg.append(marke);
  }

  // Fadenkreuz, Punkte je Serie (Reihenfolge wie die Linien) und Zeit-Plakette auf der Zeitachse
  const kreuz = s('line', { class: 'd-fadenkreuz', y1: r.o, y2: grund, visibility: 'hidden' });
  const marken = new Map(serien.map((se) => {
    const m = s('circle', { class: 'd-punkt', r: 4, visibility: 'hidden' });
    m.style.setProperty('--d-farbe', farbe(se));
    return [se.schluessel, m];
  }));
  const plakettenText = s('text', { class: 'd-plakette-text', x: 0, y: f1(fs * 0.34), 'text-anchor': 'middle' });
  const plakettenGruppe = s('g', { class: 'd-plakette', visibility: 'hidden' },
    s('rect', { class: 'd-plakette-grund', x: -plakette.b / 2, y: -plakette.h / 2, width: plakette.b, height: plakette.h, rx: plakette.h / 2 }), plakettenText);
  svg.append(kreuz, ...folge.map((se) => marken.get(se.schluessel)), plakettenGruppe);

  // Einstieg: ruhiger Wisch von links nach rechts (SMIL im clipPath, läuft auch in Safari), nicht bei reduzierter Bewegung
  const einblenden = sollEinblenden(ziel, `linie|${datum || ''}|${serien.map((se) => se.schluessel).join(',')}`);
  let wisch = null;
  if (einblenden) {
    const blende = neueId('blende');
    const rechteck = s('rect', { x: r.l - 6, y: 0, width: breite - r.l + 6, height: hoehe });
    wisch = s('animate', {
      attributeName: 'width', from: 0, to: breite - r.l + 6, dur: `${EINBLENDEN_MS}ms`, begin: 'indefinite',
      fill: 'freeze', calcMode: 'spline', keyTimes: '0;1', keySplines: easeSpline(),
    });
    rechteck.append(wisch);
    defs.append(s('clipPath', { id: blende }, rechteck));
    gruppe.setAttribute('clip-path', `url(#${blende})`);
    svg.classList.add('d-rein');
  }

  const tt = tooltipElement(ziel);
  ziel.replaceChildren(svg, tt);
  if (wisch) { try { wisch.beginElement(); } catch { /* ohne SMIL: sofort sichtbar */ } }
  ziel.tabIndex = 0;
  ziel.setAttribute('role', 'group');
  ziel.setAttribute('aria-label', `${beschreibung} Mit den Pfeiltasten links und rechts können Sie einzelne Zeitpunkte ansehen.`);

  let index = -1;
  const zeige = (i, ansage) => {
    if (!punkte.length) return;
    index = Math.max(0, Math.min(punkte.length - 1, i));
    const p = punkte[index];
    const x = xPx[index];
    const xk = px(x);
    kreuz.setAttribute('x1', xk); kreuz.setAttribute('x2', xk); kreuz.setAttribute('visibility', 'visible');
    // Punkte sitzen auf der gezeichneten Kurve; der Tooltip nennt die Messwerte
    for (const se of serien) {
      const m = marken.get(se.schluessel);
      m.setAttribute('cx', f1(x));
      m.setAttribute('cy', f1(yPx.get(se.schluessel)[index]));
      m.setAttribute('visibility', 'visible');
    }
    plakettenText.textContent = uhrText(p.x);
    const halb = plakette.b / 2;
    const xp = Math.max(r.l + halb, Math.min(breite - r.r - halb, x));
    plakettenGruppe.setAttribute('transform', `translate(${f1(xp)} ${f1(hoehe - plakette.h / 2 - 0.5)})`);
    plakettenGruppe.setAttribute('visibility', 'visible');
    // Achsenbeschriftungen unter der Plakette ausblenden statt halb verdecken
    for (const m of zeitMarken) {
      const von = m.anker === 'start' ? m.x : m.anker === 'end' ? m.x - zeitBreite : m.x - zeitBreite / 2;
      m.el.style.opacity = von < xp + halb + 4 && von + zeitBreite > xp - halb - 4 ? '0' : '';
    }

    const zeilen = tooltip(p).filter(Boolean);
    let vorherFarbig = false;
    tt.replaceChildren(h('div', { class: 'tt-zeit', text: `${uhrText(p.x)} Uhr` }),
      ...zeilen.map((zl) => {
        const se = zl.farbe ? serien.find((x2) => x2.farbe === zl.farbe) : null;
        const art = se?.flaeche ? ' tt-flaeche' : strichArt(se) ? ` tt-${strichArt(se)}${anteilFlaeche(se) ? ' tt-anteil' : ''}` : '';
        const trenner = !zl.farbe && vorherFarbig;   // Werte ohne Linie im Diagramm durch Haarlinie abgesetzt
        vorherFarbig = !!zl.farbe;
        return h('div', { class: `tt-zeile${trenner ? ' tt-trenner' : ''}` },
          h('span', { class: zl.farbe ? `tt-schluessel${art}` : 'tt-leer', style: zl.farbe ? `--farbe: var(--${zl.farbe})` : null }),
          h('span', { class: 'tt-name', text: zl.name }), h('span', { class: 'tt-wert', text: zl.wert }));
      }));
    tt.hidden = false;
    const massstab = ziel.clientWidth / breite;
    const pxl = x * massstab;
    const w = tt.offsetWidth;
    let links = pxl < ziel.clientWidth / 2 ? pxl + 12 : pxl - 12 - w;
    // darf bis 10 px in den Innenrand der Karte ragen, damit das Fadenkreuz auch mittig frei bleibt
    links = Math.max(-10, Math.min(ziel.clientWidth - w + 10, links));
    tt.style.transform = `translate(${links}px, ${-8}px)`;
    if (ansage) ansagen(`${uhrText(p.x)} Uhr: ${zeilen.map((zl) => `${zl.name} ${zl.wert}`).join(', ')}`);
  };
  const verstecke = () => {
    index = -1;
    tt.hidden = true;
    kreuz.setAttribute('visibility', 'hidden');
    plakettenGruppe.setAttribute('visibility', 'hidden');
    for (const m of zeitMarken) m.el.style.opacity = '';
    for (const m of marken.values()) m.setAttribute('visibility', 'hidden');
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

/** Balken mit runder Oberkante (Radius), eckig an der Grundlinie. */
function balkenPfad(x, y, w, hoehe, radius) {
  const r = Math.min(radius, w / 2, hoehe);
  const unten = y + hoehe;
  return `M${x} ${unten}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${unten}Z`;
}

export function balkenDiagramm(ziel, cfg) {
  vorbereiteDiagramm(ziel, () => balkenDiagramm(ziel, cfg));
  const { jahr, monat, tage, schnitt } = cfg;
  const breite = Math.max(240, Math.round(ziel.clientWidth || 320));
  ziel._breite = breite;
  const hoehe = 200;
  const anzahl = tageImMonat(jahr, monat);
  const y = schoenesMax(Math.max(...tage.map((t) => n(t.pv_kwh))), 1);
  const mitSchnitt = istZahl(schnitt) && tage.length >= 2;
  const schnittText = mitSchnitt ? `Ø${NBSP}${kwhZahl(schnitt)}` : '';

  // Ränder nach gemessener Schrift
  const mess = schriftMesser(ziel);
  const fs = mess.groesse('d-tick');
  const yBreite = Math.max(...wertTicks(y).map((t) => mess.breite(tickText(t))), mess.breite('kWh', 'd-einheit'));
  const chipFs = mess.groesse('d-chip-text');
  const refBreite = mitSchnitt ? mess.breite(schnittText, 'd-referenz-text') : 0;
  const tagBreite = mess.breite('30');
  mess.fertig();
  const chipH = Math.round(chipFs) + 9;
  const r = { l: Math.ceil(yBreite) + 10, r: Math.max(10, Math.ceil(refBreite) + 12), o: Math.max(30, chipH + 9), u: Math.round(fs) + 13 };
  const pw = breite - r.l - r.r;
  const ph = hoehe - r.o - r.u;
  const slot = pw / anzahl;
  const bw = Math.max(3, Math.min(14, slot * 0.54));       // schlank: gut die Hälfte des Platzes, Rest ist Luft
  const sy = (v) => r.o + ph - (Math.min(Math.max(0, v), y.max) / y.max) * ph;
  const grund = sy(0);
  const nachTag = new Map(tage.map((t) => [Number(t.datum.slice(8, 10)), t]));
  const kennung = `${jahr}-${String(monat).padStart(2, '0')}`;
  const wien = wienJetzt();
  const heuteTag = wien.iso.slice(0, 7) === kennung ? Number(wien.iso.slice(8, 10)) : null;
  const xMitte = (tag) => r.l + (tag - 0.5) * slot;
  const xBalken = (tag) => xMitte(tag) - bw / 2;

  const svg = s('svg', { class: 'd-svg', viewBox: `0 0 ${breite} ${hoehe}`, width: breite, height: hoehe, 'aria-hidden': 'true', focusable: 'false' });
  const verlauf = neueId('balken');
  const verlaufAktiv = neueId('balken-aktiv');
  const defs = s('defs', {},
    s('linearGradient', { id: verlauf, x1: 0, y1: 0, x2: 0, y2: 1 },
      s('stop', { offset: '0', class: 'd-balken-oben' }), s('stop', { offset: '1', class: 'd-balken-unten' })),
    s('linearGradient', { id: verlaufAktiv, x1: 0, y1: 0, x2: 0, y2: 1 },
      s('stop', { offset: '0', class: 'd-balken-aktiv-oben' }), s('stop', { offset: '1', class: 'd-balken-aktiv-unten' })));
  const raster = s('g', { class: 'd-raster-gruppe' });
  zeichneWertachse(raster, { y, sy, links: r.l, rechts: breite - r.r, oben: r.o, einheit: 'kWh', fs });
  raster.append(s('line', { class: 'd-achse', x1: r.l, x2: breite - r.r, y1: px(grund), y2: px(grund) }));
  // Tagesbeschriftung: so dicht, wie die Schrift Platz lässt (große Schrift: nur 1, 10, 20, 30)
  const abstand = (liste) => Math.min(...liste.slice(1).map((t, i) => (t - liste[i]) * slot));
  const tagMarken = [[1, 5, 10, 15, 20, 25, 30], [1, 10, 20, 30], [1, 15, 30]]
    .find((liste) => abstand(liste) >= tagBreite + 6) || [1, 15, 30];
  for (const tag of tagMarken) {
    if (tag <= anzahl) raster.append(s('text', { class: 'd-tick', x: f1(xMitte(tag)), y: hoehe - 4, 'text-anchor': 'middle' }, String(tag)));
  }
  if (heuteTag && heuteTag <= anzahl) {
    // heutiger Tag: kleiner Punkt unter der Achse (der Wert wächst noch)
    raster.append(s('circle', { class: 'd-heute-punkt', cx: f1(xMitte(heuteTag)), cy: f1(grund + 6.5), r: 1.75 }));
  }
  const markierung = s('rect', { class: 'd-auswahl', y: r.o - 6, width: Math.max(4, slot - 1), height: ph + 6, rx: Math.min(6, slot / 2), visibility: 'hidden' });
  svg.append(defs, raster, markierung);

  const einblenden = sollEinblenden(ziel, `balken|${kennung}`);
  if (einblenden) svg.classList.add('d-rein');
  const balken = s('g', { class: 'd-balken-gruppe' });
  for (let tag = 1; tag <= anzahl; tag += 1) {
    const t = nachTag.get(tag);
    if (!t || !istZahl(t.pv_kwh)) continue;
    const v = n(t.pv_kwh);
    const bh = Math.max(2, grund - sy(v));
    const b = s('path', { class: v > 0 ? 'd-balken' : 'd-balken d-balken-null', d: balkenPfad(xBalken(tag), grund - bh, bw, bh, bw / 2), 'data-tag': tag });
    b.style.setProperty('--i', String(tag - 1));
    balken.append(b);
  }
  svg.append(balken);
  if (mitSchnitt) {
    const ys = px(sy(schnitt));
    svg.append(s('line', { class: 'd-referenz', x1: r.l, x2: breite - r.r, y1: ys, y2: ys }));
    svg.append(s('text', { class: 'd-referenz-text', x: breite - r.r + 6, y: f1(ys + fs * 0.34), 'text-anchor': 'start' }, schnittText));
  }
  // Wert-Chip über dem gewählten Balken
  const chipText = s('text', { class: 'd-chip-text', x: 0, y: f1(chipFs * 0.35), 'text-anchor': 'middle' });
  const chipGrund = s('rect', { class: 'd-chip-grund', y: -chipH / 2, height: chipH, rx: chipH / 2 });
  const chip = s('g', { class: 'd-chip', visibility: 'hidden' }, chipGrund, chipText);
  svg.append(chip);

  ziel.replaceChildren(svg);
  ziel.tabIndex = 0;
  ziel.setAttribute('role', 'group');
  const summeText = tage.length ? `${tage.length} Tage mit Werten, höchster Ertrag ${kwh(Math.max(...tage.map((t) => n(t.pv_kwh))))}.` : '';
  ziel.setAttribute('aria-label', `Ertrag je Tag. ${summeText} Mit den Pfeiltasten links und rechts wählen Sie einen Tag.`);

  const markiere = () => {
    const iso = cfg.auswahl();
    const tag = iso ? Number(iso.slice(8, 10)) : null;
    const t = tag ? nachTag.get(tag) : null;
    for (const b of balken.children) {
      const aktiv = !!t && Number(b.dataset.tag) === tag;
      b.classList.toggle('ist-auswahl', aktiv);
      if (!b.classList.contains('d-balken-null')) b.style.fill = `url(#${aktiv ? verlaufAktiv : verlauf})`;
    }
    if (!t) {
      for (const el of [markierung, chip]) el.setAttribute('visibility', 'hidden');
      return;
    }
    markierung.setAttribute('x', f1(r.l + (tag - 1) * slot + 0.5));
    markierung.setAttribute('visibility', 'visible');
    chipText.textContent = `${kwhZahl(t.pv_kwh)}${NBSP}kWh`;
    const gemessen = chipText.getComputedTextLength ? chipText.getComputedTextLength() : 0;
    const cw = Math.ceil((gemessen > 0 ? gemessen : chipText.textContent.length * chipFs * 0.6) + 20);
    chipGrund.setAttribute('x', f1(-cw / 2));
    chipGrund.setAttribute('width', cw);
    // Messwert-Fahne oben auf der Auswahlspalte: verdeckt nie einen Balken
    const xc = Math.max(r.l + cw / 2, Math.min(breite - r.r - cw / 2, xMitte(tag)));
    const yc = r.o - 6 - chipH / 2 - 2;
    chip.setAttribute('transform', `translate(${f1(xc)} ${f1(yc)})`);
    chip.setAttribute('visibility', 'visible');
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
