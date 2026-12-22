/* FIX PV Energie-App – Stufenmarke (VERTRAG-GEMEINSCHAFT.md 8.1 und 8.2)

   Schnittstelle:
     stufenMarke(stufe, nummer, { vorlaeufig = false, gross = false }) → SVGElement
       stufe   'bronze' | 'silber' | 'gold' | 'platin' | 'diamant' | null (noch keine Stufe)
       nummer  0 bis 5 (wie Kategorie.stufe_nummer; bei gültiger Stufe gilt deren Platz)
     stufenName(stufe) → 'Gold' | ''           Stufenwort
     stufenLabel(stufe, nummer, { vorlaeufig }) → Text für aria-label (7.2)

   Gestaltung: fünf Segmente 8 × 2 px mit 3 px Abstand (52 px breit), runde Enden. Erreichte Segmente
   leuchten im Stufenton, die übrigen stehen in --rand. Diamant: alle fünf und eine Haarlinie (1 px) 2 px
   darunter über die ganze Breite. `gross` (Story) skaliert auf 12 × 3 px mit 5 px Abstand. Die Marke
   steht immer neben dem Stufenwort; sie ist nie ein Abzeichen, nie eine Fläche, nie leuchtend.

   Farben kommen aus CSS (css/einblicke.css, global geladen): erreichte Segmente nutzen currentColor, die
   Marke trägt die Klasse `stufenmarke-<stufe>` mit `color: var(--stufe-<stufe>)`. Die Story setzt in ihrem
   Bereich die Token --stufe-* auf die dunklen Werte; ohne Stil bleibt die Marke lesbar (übrige Segmente
   mit geringer Deckkraft). Vorläufig: Segmente in --rand-stark (Klasse `stufenmarke-vorlaeufig`).
   forced-colors: CanvasText und GrayText, die Zahl der Segmente trägt die Stufe.

   Kein innerHTML, keine Inline-Stile, keine Abhängigkeit außer format.js. */

import { s } from './format.js';

export const STUFEN = ['bronze', 'silber', 'gold', 'platin', 'diamant'];
const NAMEN = { bronze: 'Bronze', silber: 'Silber', gold: 'Gold', platin: 'Platin', diamant: 'Diamant' };

const istStufe = (stufe) => typeof stufe === 'string' && Object.hasOwn(NAMEN, stufe);

/** Stufenwort („Gold“), leer ohne gültige Stufe. */
export function stufenName(stufe) {
  return istStufe(stufe) ? NAMEN[stufe] : '';
}

/** Platz der Stufe 1 bis 5, 0 ohne Stufe. */
export function stufenPlatz(stufe) {
  return istStufe(stufe) ? STUFEN.indexOf(stufe) + 1 : 0;
}

/** aria-label der Marke (VERTRAG-GEMEINSCHAFT.md 7.2): „Stufe Gold, 3 von 5“, „Noch keine Stufe“;
    vorläufig steht hinter dem Stufenwort: „Stufe Gold, vorläufig, 3 von 5“. */
export function stufenLabel(stufe, nummer, { vorlaeufig = false } = {}) {
  const n = stufenPlatz(stufe);
  if (!n) return 'Noch keine Stufe';
  return `Stufe ${NAMEN[stufe]}${vorlaeufig ? ', vorläufig' : ''}, ${n} von 5`;
}

const MASSE = {
  normal: { breite: 8, hoehe: 2, abstand: 3, linie: 1, linieAbstand: 2 },
  gross: { breite: 12, hoehe: 3, abstand: 5, linie: 1.5, linieAbstand: 3 },
};

/**
 * Stufenmarke als SVG mit role="img" und aria-label.
 * @param {string|null} stufe
 * @param {number} nummer  0 bis 5
 * @param {{vorlaeufig?: boolean, gross?: boolean}} optionen
 * @returns {SVGSVGElement}
 */
export function stufenMarke(stufe, nummer, { vorlaeufig = false, gross = false } = {}) {
  const m = gross ? MASSE.gross : MASSE.normal;
  const n = stufenPlatz(stufe);
  const breite = 5 * m.breite + 4 * m.abstand;               // 52 bzw. 80 px
  // Segmente in der Mitte des Kastens, die Diamant-Linie darunter: gleiche Höhe für alle Stufen,
  // damit Zeilen mit und ohne Doppellinie gleich ausgerichtet sind.
  const unten = m.linieAbstand + m.linie;
  const hoehe = m.hoehe + 2 * unten;
  const klassen = ['stufenmarke', `stufenmarke-${n ? stufe : 'keine'}`];
  if (gross) klassen.push('stufenmarke-gross');
  if (vorlaeufig && n) klassen.push('stufenmarke-vorlaeufig');

  const teile = [];
  for (let i = 0; i < 5; i += 1) {
    const an = i < n;
    teile.push(s('rect', {
      class: an ? 'stufenmarke-an' : 'stufenmarke-aus',
      x: i * (m.breite + m.abstand), y: unten, width: m.breite, height: m.hoehe, rx: m.hoehe / 2,
      fill: 'currentColor', 'fill-opacity': an ? null : '0.22',
    }));
  }
  if (n === 5) {
    teile.push(s('rect', {
      class: 'stufenmarke-an stufenmarke-linie',
      x: 0, y: unten + m.hoehe + m.linieAbstand, width: breite, height: m.linie, rx: m.linie / 2,
      fill: 'currentColor',
    }));
  }
  return s('svg', {
    class: klassen.join(' '), viewBox: `0 0 ${breite} ${hoehe}`, width: breite, height: hoehe,
    role: 'img', 'aria-label': stufenLabel(stufe, nummer, { vorlaeufig }), focusable: 'false',
    'data-stufe': n ? stufe : 'keine',
  }, teile);
}
