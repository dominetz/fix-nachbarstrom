/* Diagramme (Tagesverlauf als Linien/Flächen, Monat als Balken): SVG, Tooltip, Tastatur, Bildschirmleser.
   Gestaltung „Messinstrument“ (Design-Runde): Punktraster als Haarlinie, ruhige Achsen mit Stundenstrichen,
   Solar als Verlaufsfläche mit klarer Oberkante, Netzbezug gestrichelt (nicht nur über Farbe unterscheidbar),
   „Jetzt“-Marke am heutigen Tag, deckender Tooltip, schlanke Balken mit Glühen für den gewählten Tag.
   Farben und Stärken stehen als --d-* in css/diagramme.css. Importiert app.js nie.
   Export: linienDiagramm(ziel, cfg), balkenDiagramm(ziel, cfg), schoenesMax(wert, minimum).
   linienDiagramm-cfg optional zusätzlich: datum (ISO-Tag des Diagramms) oder jetzt (Minute des Tages, null =
   keine Marke). Ohne beides gilt das data-iso des umgebenden Rahmens (#tag-inhalt), sonst keine Marke. */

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
const farbe = (se) => `var(--${se.farbe})`;
/** Netzbezug ist gestrichelt (Form statt nur Farbe), alle anderen Linien durchgezogen. */
const strichArt = (se) => se?.strich ?? (se?.farbe === 'netz' ? 'gestrichelt' : null);
const NULL_GRENZE = 1e-6;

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

const groessenBeobachter = typeof ResizeObserver === 'function' ? new ResizeObserver((eintraege) => {
  for (const e of eintraege) {
    const el = e.target;
    const breite = Math.round(el.clientWidth);
    if (el._zeichne && breite && breite !== el._breite) requestAnimationFrame(() => el._zeichne());
  }
}) : null;

// Dauerbewegung (Atmen des „Jetzt“-Lichthofs) ruht, solange das Diagramm außer Sicht ist
const sichtBeobachter = typeof IntersectionObserver === 'function' ? new IntersectionObserver((eintraege) => {
  for (const e of eintraege) e.target.classList.toggle('d-ausser-sicht', !e.isIntersecting);
}) : null;

function vorbereiteDiagramm(ziel, zeichne) {
  ziel._zeichne = zeichne;
  if (groessenBeobachter && !ziel._beobachtet) { groessenBeobachter.observe(ziel); ziel._beobachtet = true; }
  if (sichtBeobachter && !ziel._sichtbarBeobachtet) { sichtBeobachter.observe(ziel); ziel._sichtbarBeobachtet = true; }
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

/** Waagrechtes Punktraster mit Beschriftung, durchgezogene Nulllinie, Einheit über der Skala. */
function zeichneWertachse(gruppe, { y, sy, links, rechts, oben, einheit }) {
  for (let t = y.schritt; t <= y.max + 1e-9; t += y.schritt) {
    const yy = px(sy(t));
    gruppe.append(s('line', { class: 'd-raster', x1: links, x2: rechts, y1: yy, y2: yy }));
  }
  for (let t = 0; t <= y.max + 1e-9; t += y.schritt) {
    gruppe.append(s('text', { class: 'd-tick', x: links - 7, y: sy(t) + 3.5, 'text-anchor': 'end' }, tickText(t)));
  }
  if (einheit) gruppe.append(s('text', { class: 'd-einheit', x: links - 7, y: oben - 9, 'text-anchor': 'end' }, einheit));
}

/** Verlauf für Flächen: oben die Serienfarbe, nach unten durchsichtig (Deckkraft je Modus in CSS). */
function flaechenVerlauf(id, farbwert, y1, y2) {
  const v = s('linearGradient', { id, x1: 0, x2: 0, y1, y2, gradientUnits: 'userSpaceOnUse' },
    s('stop', { offset: '0', class: 'd-stop-oben' }),
    s('stop', { offset: '.58', class: 'd-stop-mitte' }),
    s('stop', { offset: '1', class: 'd-stop-unten' }));
  v.style.setProperty('--d-farbe', farbwert);
  return v;
}

/** Weicher Lichthof (vorberechneter Verlauf statt Filter) für „Jetzt“-Punkt und Fadenkreuz. */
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
  const r = { l: 34, r: 10, o: 24, u: 24 };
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
  zeichneWertachse(raster, { y, sy, links: r.l, rechts: breite - r.r, oben: r.o, einheit });
  // Zeitachse: Punktlinien alle 6 Stunden, Stundenstriche wie auf einem Lineal
  for (const std of [6, 12, 18]) {
    const xx = px(sx(std * 60));
    raster.append(s('line', { class: 'd-raster', x1: xx, x2: xx, y1: r.o, y2: grund }));
  }
  for (let std = 0; std <= 24; std += 1) {
    const xx = px(sx(std * 60));
    const gross = std % 6 === 0;
    raster.append(s('line', { class: gross ? 'd-strich d-strich-gross' : 'd-strich', x1: xx, x2: xx, y1: px(grund) + 1, y2: px(grund) + (gross ? 5 : 3) }));
  }
  const zeitMarken = [0, 6, 12, 18, 24].map((std) => {
    const anker = std === 0 ? 'start' : std === 24 ? 'end' : 'middle';
    const el = s('text', { class: 'd-tick', x: sx(std * 60), y: hoehe - 4, 'text-anchor': anker }, `${String(std).padStart(2, '0')}:00`);
    raster.append(el);
    return { el, x: sx(std * 60), anker };
  });
  if (jetzt !== null) {
    // Zukunft des heutigen Tages ganz leicht abgesetzt
    const xj = px(sx(Math.min(1440, Math.max(0, jetzt))));
    raster.append(s('rect', { class: 'd-zukunft', x: xj, y: r.o, width: Math.max(0, breite - r.r - xj), height: Math.max(0, grund - r.o) }));
  }
  raster.append(s('line', { class: 'd-achse', x1: r.l, x2: breite - r.r, y1: px(grund), y2: px(grund) }));
  svg.append(defs, raster);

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

  // Linien: Strecken, die ganz auf null liegen, zeichnet die Nulllinie selbst (keine farbige Grundlinie)
  const linienPfad = (seg, k) => seg.map((p, i) => {
    const zeichnen = i > 0 && !(n(p[k]) <= NULL_GRENZE && n(seg[i - 1][k]) <= NULL_GRENZE);
    return `${zeichnen ? 'L' : 'M'}${sx(p.x).toFixed(1)} ${sy(p[k]).toFixed(1)}`;
  }).join('');
  const gruppe = s('g', { class: 'd-serien' });
  for (const se of serien) {
    if (!se.flaeche) continue;
    // Verlauf von der Spitze der Serie bis zur Nulllinie: hellster Ton direkt unter der Kurve
    const spitze = Math.max(0, ...punkte.map((p) => n(p[se.schluessel])));
    const id = neueId('verlauf');
    defs.append(flaechenVerlauf(id, farbe(se), Math.min(sy(spitze), grund - 1), grund));
    for (const seg of segmente) {
      if (seg.length < 2) continue;
      const d = seg.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)} ${sy(p[se.schluessel]).toFixed(1)}`).join('');
      const fd = `${d}L${sx(seg[seg.length - 1].x).toFixed(1)} ${grund.toFixed(1)}L${sx(seg[0].x).toFixed(1)} ${grund.toFixed(1)}Z`;
      gruppe.append(s('path', { class: 'd-flaeche', d: fd, fill: `url(#${id})` }));
    }
  }
  // Reihenfolge: Netzbezug unten, Solar oben
  for (const se of [...serien].reverse()) {
    const art = strichArt(se);
    for (const seg of segmente) {
      const d = linienPfad(seg, se.schluessel);
      const linie = s('path', { class: `d-linie${art ? ` d-linie-${art}` : ''}${se.flaeche ? ' d-linie-haupt' : ''}`, d });
      linie.style.setProperty('--d-farbe', farbe(se));
      gruppe.append(linie);
    }
  }
  svg.append(gruppe);

  // „Jetzt“: feine senkrechte Linie, Beschriftung, leuchtender Punkt am letzten Messwert der ersten Serie
  if (jetzt !== null && punkte.length) {
    const xj = px(sx(Math.min(1440, Math.max(0, jetzt))));
    const marke = s('g', { class: 'd-jetzt' });
    marke.append(s('line', { class: 'd-jetzt-linie', x1: xj, x2: xj, y1: r.o - 4, y2: grund }));
    const anker = xj < r.l + 20 ? 'start' : xj > breite - r.r - 20 ? 'end' : 'middle';
    marke.append(s('text', { class: 'd-jetzt-text', x: anker === 'start' ? xj - 3 : anker === 'end' ? xj + 3 : xj, y: r.o - 9, 'text-anchor': anker }, 'JETZT'));
    const letzter = punkte[punkte.length - 1];
    const se0 = serien[0];
    if (se0 && jetzt - letzter.x <= Math.max(luecke, 30) && jetzt >= letzter.x - 10) {
      const hof = neueId('hof');
      defs.append(lichthof(hof, farbe(se0)));
      const cx = sx(letzter.x).toFixed(1);
      const cy = sy(letzter[se0.schluessel]).toFixed(1);
      marke.append(s('circle', { class: 'd-jetzt-hof', cx, cy, r: 12, fill: `url(#${hof})` }));
      const punkt = s('circle', { class: 'd-jetzt-punkt', cx, cy, r: 3.5 });
      punkt.style.setProperty('--d-farbe', farbe(se0));
      marke.append(punkt);
    }
    svg.append(marke);
  }

  // Fadenkreuz, Punkte je Serie (Solar zuoberst) und Zeit-Plakette auf der Zeitachse
  const kreuz = s('line', { class: 'd-fadenkreuz', y1: r.o, y2: grund, visibility: 'hidden' });
  const hofId = neueId('hof');
  if (serien[0]) defs.append(lichthof(hofId, farbe(serien[0])));
  const kreuzHof = s('circle', { class: 'd-punkt-hof', r: 11, fill: `url(#${hofId})`, visibility: 'hidden' });
  const marken = serien.map((se) => {
    const m = s('circle', { class: 'd-punkt', r: 4, visibility: 'hidden' });
    m.style.setProperty('--d-farbe', farbe(se));
    return m;
  });
  const plakettenText = s('text', { class: 'd-plakette-text', x: 0, y: 3.6, 'text-anchor': 'middle' });
  const plakette = s('g', { class: 'd-plakette', visibility: 'hidden' },
    s('rect', { class: 'd-plakette-grund', x: -20, y: -8.5, width: 40, height: 17, rx: 8.5 }), plakettenText);
  svg.append(kreuz, kreuzHof, ...[...marken].reverse(), plakette);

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
    const x = sx(p.x);
    const xk = px(x);
    kreuz.setAttribute('x1', xk); kreuz.setAttribute('x2', xk); kreuz.setAttribute('visibility', 'visible');
    serien.forEach((se, k) => {
      marken[k].setAttribute('cx', x);
      marken[k].setAttribute('cy', sy(p[se.schluessel]));
      marken[k].setAttribute('visibility', 'visible');
    });
    if (serien[0]) {
      kreuzHof.setAttribute('cx', x);
      kreuzHof.setAttribute('cy', sy(p[serien[0].schluessel]));
      kreuzHof.setAttribute('visibility', 'visible');
    }
    plakettenText.textContent = uhrText(p.x);
    const xp = Math.max(r.l + 20, Math.min(breite - r.r - 20, x));
    plakette.setAttribute('transform', `translate(${xp.toFixed(1)} ${(hoehe - 8.5).toFixed(1)})`);
    plakette.setAttribute('visibility', 'visible');
    // Achsenbeschriftungen unter der Plakette ausblenden statt halb verdecken
    for (const m of zeitMarken) {
      const w = m.breite || (m.breite = (m.el.getComputedTextLength?.() || 0) || 31);
      const von = m.anker === 'start' ? m.x : m.anker === 'end' ? m.x - w : m.x - w / 2;
      m.el.style.opacity = von < xp + 24 && von + w > xp - 24 ? '0' : '';
    }

    const zeilen = tooltip(p).filter(Boolean);
    let vorherFarbig = false;
    tt.replaceChildren(h('div', { class: 'tt-zeit', text: `${uhrText(p.x)} Uhr` }),
      ...zeilen.map((zl) => {
        const se = zl.farbe ? serien.find((x2) => x2.farbe === zl.farbe) : null;
        const art = se?.flaeche ? ' tt-flaeche' : strichArt(se) ? ` tt-${strichArt(se)}` : '';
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
    let links = pxl < ziel.clientWidth / 2 ? pxl + 10 : pxl - 10 - w;
    // darf bis 10 px in den Innenrand der Karte ragen, damit das Fadenkreuz auch mittig frei bleibt
    links = Math.max(-10, Math.min(ziel.clientWidth - w + 10, links));
    tt.style.transform = `translate(${links}px, ${-8}px)`;
    if (ansage) ansagen(`${uhrText(p.x)} Uhr: ${zeilen.map((zl) => `${zl.name} ${zl.wert}`).join(', ')}`);
  };
  const verstecke = () => {
    index = -1;
    tt.hidden = true;
    kreuz.setAttribute('visibility', 'hidden');
    kreuzHof.setAttribute('visibility', 'hidden');
    plakette.setAttribute('visibility', 'hidden');
    for (const m of zeitMarken) m.el.style.opacity = '';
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
  const r = { l: 34, r: 40, o: 30, u: 24 };
  const pw = breite - r.l - r.r;
  const ph = hoehe - r.o - r.u;
  const anzahl = tageImMonat(jahr, monat);
  const slot = pw / anzahl;
  const bw = Math.max(3, Math.min(14, slot * 0.54));       // schlank: gut die Hälfte des Platzes, Rest ist Luft
  const y = schoenesMax(Math.max(...tage.map((t) => n(t.pv_kwh))), 1);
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
  const glutFilter = neueId('glut');
  const defs = s('defs', {},
    s('linearGradient', { id: verlauf, x1: 0, y1: 0, x2: 0, y2: 1 },
      s('stop', { offset: '0', class: 'd-balken-oben' }), s('stop', { offset: '1', class: 'd-balken-unten' })),
    s('linearGradient', { id: verlaufAktiv, x1: 0, y1: 0, x2: 0, y2: 1 },
      s('stop', { offset: '0', class: 'd-balken-aktiv-oben' }), s('stop', { offset: '1', class: 'd-balken-aktiv-unten' })),
    // Glühen nur um den einen gewählten Balken (kleine Fläche)
    s('filter', { id: glutFilter, x: '-300%', y: '-25%', width: '700%', height: '150%' }, s('feGaussianBlur', { stdDeviation: 3.5 })));
  const raster = s('g', { class: 'd-raster-gruppe' });
  zeichneWertachse(raster, { y, sy, links: r.l, rechts: breite - r.r, oben: r.o, einheit: 'kWh' });
  raster.append(s('line', { class: 'd-achse', x1: r.l, x2: breite - r.r, y1: px(grund), y2: px(grund) }));
  for (let tag = 1; tag <= anzahl; tag += 1) {
    if ([1, 5, 10, 15, 20, 25, 30].includes(tag)) {
      raster.append(s('text', { class: 'd-tick', x: xMitte(tag), y: hoehe - 4, 'text-anchor': 'middle' }, String(tag)));
    }
  }
  if (heuteTag && heuteTag <= anzahl) {
    // heutiger Tag: kleiner Punkt unter der Achse (der Wert wächst noch)
    raster.append(s('circle', { class: 'd-heute-punkt', cx: xMitte(heuteTag).toFixed(1), cy: (grund + 6.5).toFixed(1), r: 1.75 }));
  }
  const markierung = s('rect', { class: 'd-auswahl', y: r.o - 6, width: Math.max(4, slot - 1), height: ph + 6, rx: Math.min(6, slot / 2), visibility: 'hidden' });
  const glut = s('path', { class: 'd-balken-glut', filter: `url(#${glutFilter})`, visibility: 'hidden' });
  svg.append(defs, raster, markierung, glut);

  const einblenden = sollEinblenden(ziel, `balken|${kennung}`);
  if (einblenden) svg.classList.add('d-rein');
  const balken = s('g', { class: 'd-balken-gruppe' });
  const balkenPfade = new Map();
  for (let tag = 1; tag <= anzahl; tag += 1) {
    const t = nachTag.get(tag);
    if (!t || !istZahl(t.pv_kwh)) continue;
    const v = n(t.pv_kwh);
    const bh = Math.max(2, grund - sy(v));
    const d = balkenPfad(xBalken(tag), grund - bh, bw, bh, bw / 2);
    balkenPfade.set(tag, d);
    const b = s('path', { class: v > 0 ? 'd-balken' : 'd-balken d-balken-null', d, 'data-tag': tag });
    b.style.setProperty('--i', String(tag - 1));
    balken.append(b);
  }
  svg.append(balken);
  if (istZahl(schnitt) && tage.length >= 2) {
    const ys = px(sy(schnitt));
    svg.append(s('line', { class: 'd-referenz', x1: r.l, x2: breite - r.r, y1: ys, y2: ys }));
    svg.append(s('text', { class: 'd-referenz-text', x: breite - r.r + 6, y: ys + 3.5, 'text-anchor': 'start' }, `Ø${NBSP}${kwhZahl(schnitt)}`));
  }
  // Wert-Chip über dem gewählten Balken
  const chipText = s('text', { class: 'd-chip-text', x: 0, y: 4, 'text-anchor': 'middle' });
  const chipGrund = s('rect', { class: 'd-chip-grund', y: -9.5, height: 19, rx: 9.5 });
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
      for (const el of [markierung, glut, chip]) el.setAttribute('visibility', 'hidden');
      return;
    }
    markierung.setAttribute('x', (r.l + (tag - 1) * slot + 0.5).toFixed(1));
    markierung.setAttribute('visibility', 'visible');
    const v = n(t.pv_kwh);
    if (v > 0 && balkenPfade.has(tag)) {
      glut.setAttribute('d', balkenPfade.get(tag));
      glut.setAttribute('visibility', 'visible');
    } else glut.setAttribute('visibility', 'hidden');
    chipText.textContent = `${kwhZahl(t.pv_kwh)}${NBSP}kWh`;
    const gemessen = chipText.getComputedTextLength ? chipText.getComputedTextLength() : 0;
    const cw = Math.ceil((gemessen > 0 ? gemessen : chipText.textContent.length * 6.3) + 16);
    chipGrund.setAttribute('x', (-cw / 2).toFixed(1));
    chipGrund.setAttribute('width', cw);
    // Messwert-Fahne oben auf der Auswahlspalte: verdeckt nie einen Balken
    const xc = Math.max(r.l + cw / 2, Math.min(breite - r.r - cw / 2, xMitte(tag)));
    const yc = r.o - 15;
    chip.setAttribute('transform', `translate(${xc.toFixed(1)} ${yc.toFixed(1)})`);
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
