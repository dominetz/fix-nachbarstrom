/* Sonne und Mond für die Live-Szene der FIX PV Energie-App.

   Rechnet mit vereinfachten Bahnelementen (Formeln wie bei „Astronomy Answers“ bzw. Meeus,
   „Astronomical Algorithms“, gekürzt). Genauigkeit: Sonnenstand etwa 0,1°, Auf- und Untergang
   etwa 1–2 Minuten, Mond etwa 1°. Das genügt, damit der Himmel in der App zum echten passt.

   Winkel in Grad. Azimut: 0 = Nord, 90 = Ost, 180 = Süd, 270 = West.
   Zeiten sind Date-Objekte (absolute Zeitpunkte); umgerechnet in Wiener Zeit wird erst beim Anzeigen.
   Keine Abhängigkeiten, keine Seiteneffekte beim Import. */

const RAD = Math.PI / 180;
const TAG_MS = 86_400_000;
const J1970 = 2440587.5;          // Julianisches Datum am 1.1.1970, 0 Uhr UTC
const J2000 = 2451545;            // Julianisches Datum am 1.1.2000, 12 Uhr UTC
const SCHIEFE = 23.4397 * RAD;    // Schiefe der Ekliptik
const J0 = 0.0009;                // Korrektur für den Sonnenmittag
const HORIZONT_SONNE = -0.833;    // Sonnenoberrand am Horizont, mit Lichtbrechung (Grad)

const tageSeit2000 = (datum) => datum.getTime() / TAG_MS + J1970 - J2000;
const ausJulian = (j) => new Date((j - J1970) * TAG_MS);
const normiere360 = (grad) => ((grad % 360) + 360) % 360;

// ------------------------------------------------------------------ Grundformeln

/** Rektaszension aus ekliptikaler Länge l und Breite b (Bogenmaß). */
function rektaszension(l, b) {
  return Math.atan2(Math.sin(l) * Math.cos(SCHIEFE) - Math.tan(b) * Math.sin(SCHIEFE), Math.cos(l));
}
/** Deklination aus ekliptikaler Länge l und Breite b (Bogenmaß). */
function deklination(l, b) {
  return Math.asin(Math.sin(b) * Math.cos(SCHIEFE) + Math.cos(b) * Math.sin(SCHIEFE) * Math.sin(l));
}
/** Örtliche Sternzeit (Bogenmaß); laenge in Grad Ost. */
function sternzeit(d, laenge) {
  return RAD * (280.16 + 360.9856235 * d + laenge);
}
/** Höhe und Azimut aus Stundenwinkel H, Breite phi und Deklination dek (alles Bogenmaß). */
function horizontal(H, phi, dek) {
  const hoehe = Math.asin(Math.sin(phi) * Math.sin(dek) + Math.cos(phi) * Math.cos(dek) * Math.cos(H));
  // atan2 liefert den Azimut von Süd aus, westwärts gezählt; +180° → von Nord über Ost
  const vonSued = Math.atan2(Math.sin(H), Math.cos(H) * Math.sin(phi) - Math.tan(dek) * Math.cos(phi));
  return { hoehe: hoehe / RAD, azimut: normiere360(vonSued / RAD + 180) };
}

function mittlereAnomalieSonne(d) {
  return RAD * (357.5291 + 0.98560028 * d);
}
/** Ekliptikale Länge der Sonne aus ihrer mittleren Anomalie M (Bogenmaß). */
function laengeSonne(M) {
  const mittelpunkt = RAD * (1.9148 * Math.sin(M) + 0.02 * Math.sin(2 * M) + 0.0003 * Math.sin(3 * M));
  const perihel = RAD * 102.9372;
  return M + mittelpunkt + perihel + Math.PI;
}

function pruefeOrt(breite, laenge) {
  if (!Number.isFinite(breite) || !Number.isFinite(laenge)) throw new TypeError('Breite und Länge in Grad angeben');
}

// ------------------------------------------------------------------ Sonne

/** Sonnenstand zum Zeitpunkt `datum` → { hoehe, azimut } in Grad (Höhe ohne Lichtbrechung). */
export function sonnenstand(datum, breite, laenge) {
  pruefeOrt(breite, laenge);
  const d = tageSeit2000(datum);
  const L = laengeSonne(mittlereAnomalieSonne(d));
  const H = sternzeit(d, laenge) - rektaszension(L, 0);
  return horizontal(H, breite * RAD, deklination(L, 0));
}

/** Aufgang, Mittag (höchster Stand) und Untergang der Sonne für den Sonnentag, dessen Mittag
    `datum` am nächsten liegt (praktisch: der Kalendertag am Ort). Bei Polartag bzw. Polarnacht
    sind aufgang und untergang null. */
export function sonnenzeiten(datum, breite, laenge) {
  pruefeOrt(breite, laenge);
  const lw = -laenge / 360;                                   // Länge in Tagen, West positiv
  const n = Math.round(tageSeit2000(datum) - J0 - lw);        // Zahl des Sonnentags seit 2000
  const ds = J0 + lw + n;                                     // genäherter Sonnenmittag
  const M = mittlereAnomalieSonne(ds);
  const L = laengeSonne(M);
  const dek = deklination(L, 0);
  const jMittag = J2000 + ds + 0.0053 * Math.sin(M) - 0.0069 * Math.sin(2 * L);
  const phi = breite * RAD;
  const cosW = (Math.sin(HORIZONT_SONNE * RAD) - Math.sin(phi) * Math.sin(dek)) / (Math.cos(phi) * Math.cos(dek));
  const mittag = ausJulian(jMittag);
  if (!(cosW >= -1 && cosW <= 1)) return { aufgang: null, mittag, untergang: null };
  const halberBogen = Math.acos(cosW) / (2 * Math.PI);        // halber Tagbogen in Tagen
  return { aufgang: ausJulian(jMittag - halberBogen), mittag, untergang: ausJulian(jMittag + halberBogen) };
}

// ------------------------------------------------------------------ Mond

function mondKoordinaten(d) {
  const L = RAD * (218.316 + 13.176396 * d);   // mittlere Länge
  const M = RAD * (134.963 + 13.064993 * d);   // mittlere Anomalie
  const F = RAD * (93.272 + 13.22935 * d);     // mittlerer Abstand vom aufsteigenden Knoten
  const l = L + RAD * 6.289 * Math.sin(M);     // ekliptikale Länge
  const b = RAD * 5.128 * Math.sin(F);         // ekliptikale Breite
  const entfernung = 385001 - 20905 * Math.cos(M);   // km
  return { l, b, entfernung };
}

/** Mondstand → { hoehe, azimut } in Grad, von der Erdoberfläche aus gesehen (mit Parallaxe). */
export function mondstand(datum, breite, laenge) {
  pruefeOrt(breite, laenge);
  const d = tageSeit2000(datum);
  const m = mondKoordinaten(d);
  const H = sternzeit(d, laenge) - rektaszension(m.l, m.b);
  const stand = horizontal(H, breite * RAD, deklination(m.l, m.b));
  // Horizontalparallaxe (knapp 1°): von der Oberfläche aus steht der Mond etwas tiefer
  const parallaxe = Math.asin(6378.14 / m.entfernung) / RAD;
  stand.hoehe -= parallaxe * Math.cos(stand.hoehe * RAD);
  return stand;
}

/** Mondphase → { phase: 0..1 (0 Neumond, 0,25 erstes Viertel, 0,5 Vollmond, 0,75 letztes Viertel),
    anteil: beleuchteter Anteil 0..1, zunehmend: bool }. */
export function mondphase(datum) {
  const d = tageSeit2000(datum);
  const sonne = laengeSonne(mittlereAnomalieSonne(d));
  const mond = mondKoordinaten(d).l;
  const phase = normiere360((mond - sonne) / RAD) / 360;
  return { phase, anteil: (1 - Math.cos(phase * 2 * Math.PI)) / 2, zunehmend: phase < 0.5 };
}
