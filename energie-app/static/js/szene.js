/* Live-Szene der FIX PV Energie-App: der „digitale Zwilling“ der eigenen Anlage.

   Bild: ein Vorarlberger Kubus mit Pultdach als präzises Architekturmodell, axonometrisch von
   Südosten gesehen. Auf dem Dach das PV-Feld (Modulzahl aus der Anlagenleistung), links der Carport mit
   E-Auto und Wallbox, an der Ostwand Wechselrichter und Speicher mit Lichtband (Ladestand); vom Haus
   führt eine feine Netzleitung zu einem Netzknoten am Horizont. Dahinter zwei Höhenlinien der Alpen, darunter
   ein Bodenraster, das nach außen ausblendet. Der Himmel folgt dem echten Sonnenstand am Standort; die
   Sonnenbahn zeigt den Tagesbogen mit Auf- und Untergangszeit und der Sonne als leuchtendem Punkt,
   nachts steht der Mond in seiner echten Phase am Himmel.
   Dunkel ist das Modell Graphit auf fast schwarzer Bühne, hell weiß und matt wie ein Architekturmodell.

   Energie ist das Einzige, was leuchtet: Lichtimpulse mit Schweif laufen entlang der Leitungen am
   Gebäude, in der Farbe ihrer Quelle (Sonne, Speicher, Netz). Breite, Helligkeit und Tempo wachsen
   logarithmisch mit der Leistung; Leitungen ohne Fluss sind kaum zu sehen. Die Werte stehen als
   HUD-Etiketten am Rand, mit feinen Bezugslinien zu ihrem Objekt.

   Technik: Modell, Himmelskörper und Linien als ein SVG (ändert sich nur bei neuen Werten bzw. jede
   Minute), Farben als CSS-Variablen (szene.css, je Hell/Dunkel), Himmelsverlauf als CSS-Hintergrund.
   Die Lichtimpulse zeichnet ein einziges Canvas (DPR-bewusst, höchstens doppelte Dichte) in einer
   requestAnimationFrame-Schleife, die nur läuft, solange die Szene sichtbar ist, Werte aktuell sind und
   keine reduzierte Bewegung gewünscht ist. Ohne Bewegung zeigen statische Verläufe mit Pfeilen die
   Richtung. SVG-Filter nur für die weichen Schatten unter dem Modell (kleine Flächen, statisch).
   Schnittstelle: VERTRAG-DESIGN.md (LiveSzene). CSP: keine <style>-Elemente, keine Inline-Skripte;
   Farben und Lagen über Stil-Attribute bzw. CSS-Variablen. */

import { s, h, zahl, kw as kwText, prozent, uhrzeit, reduzierteBewegung } from './format.js';
import { sonnenstand, sonnenzeiten, mondstand, mondphase } from './sonne.js';

// ======================================================================= Einstellungen
const B = 400;                       // Breite des Bildes (viewBox)
const H = 500;                       // Höhe des Bildes
const AN = 0.05;                     // ab hier gilt ein Fluss als aktiv (kW), wie in app.js
const STANDORT = { breite: 47.27, laenge: 9.64 };   // Rankweil, wenn die Anlage keine Koordinaten hat
const ZAEHLEN_MS = 900;              // Dauer des Hochzählens neuer Werte
const DPR_MAX = 2;                   // Canvas höchstens in doppelter Auflösung (Akku, Füllrate)
const RAD = Math.PI / 180;
const HORIZONT = 216;                // Horizont (Bildkoordinaten): hier beginnt der Boden
// Sonnenbahn: Mitte, Grundlinie, Höhe bei 66° (Sommersonnenwende in Vorarlberg), Breite je Tageslänge
const BAHN = { mitte: 200, grund: 214, hoehe: 114, breiteMin: 160, breiteMax: 284, bezug: 66 };
const MAST = { x: 376, y: HORIZONT - 3 };   // Netzanschluss: Knoten am Horizont (Bildkoordinaten)
// Platz fürs Modell im Bild: unten knapp über den unteren Etiketten, waagrecht um `mitte`, höchstens
// `breite` × `hoehe` groß (Maßstab `kMax` Bildpunkte je Meter, damit ein Haus allein nicht riesig wird)
const RAHMEN = { mitte: 194, unten: 397, breite: 266, hoehe: 184, kMax: 15 };
const ERSATZ = { solar: '#3E9A29', haus: '#26302B', netz: '#9A4914', speicher: '#0B8F9C', wallbox: '#5F52DB' };

let instanzZaehler = 0;

// ======================================================================= kleine Hilfen
function rgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function tabelle(zeilen) { return zeilen.map(([hoehe, ...farben]) => [hoehe, farben.map(rgb)]); }
const klemme = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const glatt = (t) => t * t * (3 - 2 * t);
const stufe = (a, b, v) => glatt(klemme((v - a) / (b - a)));
const mische = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
const text = (c, a = 1) => (a >= 1
  ? `rgb(${Math.round(c[0])} ${Math.round(c[1])} ${Math.round(c[2])})`
  : `rgb(${Math.round(c[0])} ${Math.round(c[1])} ${Math.round(c[2])} / ${Math.max(0, a).toFixed(3)})`);
const r1 = (v) => Math.round(v * 10) / 10;
const r2 = (v) => Math.round(v * 100) / 100;
const punkte = (...p) => p.map(([x, y]) => `${r1(x)},${r1(y)}`).join(' ');
const linie = (liste, zu = false) => `M${liste.map(([x, y]) => `${r1(x)} ${r1(y)}`).join('L')}${zu ? 'Z' : ''}`;
const istZahl = (w) => typeof w === 'number' && Number.isFinite(w);
const n0 = (w) => (istZahl(w) ? Math.max(0, w) : 0);

/** Farbtabelle bei Sonnenhöhe `hoehe` auswerten (weiche Übergänge). */
function auswerten(tab, hoehe) {
  if (hoehe <= tab[0][0]) return tab[0][1];
  for (let i = 1; i < tab.length; i++) {
    if (hoehe <= tab[i][0]) {
      const t = glatt((hoehe - tab[i - 1][0]) / (tab[i][0] - tab[i - 1][0]));
      return tab[i][1].map((f, k) => mische(tab[i - 1][1][k], f, t));
    }
  }
  return tab[tab.length - 1][1];
}

/** CSS-Farbe (Hex oder rgb()) → [r, g, b]; unbekannt → null. */
function leseFarbe(wert) {
  const v = String(wert || '').trim();
  if (/^#[0-9a-f]{6}$/i.test(v)) return rgb(v);
  if (/^#[0-9a-f]{3}$/i.test(v)) return rgb(`#${v[1]}${v[1]}${v[2]}${v[2]}${v[3]}${v[3]}`);
  const m = v.match(/^rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)/i);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
}

/** Reproduzierbarer Zufall (Sterne sollen nicht bei jedem Aufbau springen). */
function zufall(saat) {
  let a = saat >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Linienzug, gleichmäßig in 1-Einheit-Schritten abgetastet: punkt(s) in O(1). */
function linienzug(liste) {
  const pts = [];
  for (const p of liste) {
    const letzter = pts[pts.length - 1];
    if (!letzter || Math.hypot(p[0] - letzter[0], p[1] - letzter[1]) > 0.01) pts.push(p);
  }
  const kum = [0];
  for (let i = 1; i < pts.length; i++) kum.push(kum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const laenge = kum[kum.length - 1] || 1;
  const m = Math.max(2, Math.ceil(laenge) + 1);
  const xs = new Float32Array(m);
  const ys = new Float32Array(m);
  let j = 0;
  for (let k = 0; k < m; k++) {
    const sk = (k / (m - 1)) * laenge;
    while (j < pts.length - 2 && kum[j + 1] < sk) j++;
    const seg = kum[j + 1] - kum[j] || 1;
    const t = klemme((sk - kum[j]) / seg);
    const a = pts[j];
    const b = pts[Math.min(j + 1, pts.length - 1)];
    xs[k] = a[0] + (b[0] - a[0]) * t;
    ys[k] = a[1] + (b[1] - a[1]) * t;
  }
  return {
    laenge,
    d: linie(pts),
    start: pts[0],
    ende: pts[pts.length - 1],
    punkt(sPos, aus) {
      const f = klemme(sPos / laenge) * (m - 1);
      const k = Math.floor(f);
      const k2 = Math.min(k + 1, m - 1);
      const t = f - k;
      aus[0] = xs[k] + (xs[k2] - xs[k]) * t;
      aus[1] = ys[k] + (ys[k2] - ys[k]) * t;
      return aus;
    },
  };
}

/** Quadratische Bézierkurve als Punktliste (Bildkoordinaten). */
function kurve(p0, p1, p2, schritte = 16) {
  const aus = [];
  for (let i = 0; i <= schritte; i++) {
    const t = i / schritte;
    const u = 1 - t;
    aus.push([u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0], u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]]);
  }
  return aus;
}

// ======================================================================= Projektion und Modell (Meter)
// Weltachsen: X nach Osten (entlang der Südfassade), Y nach Norden (Tiefe), Z nach oben. Blick von
// Südosten, leicht von oben, ohne Fluchtpunkte (Axonometrie): X läuft im Bild nach rechts unten,
// Y nach rechts oben, Z senkrecht nach oben.
const ACHSE = (() => {
  const dreh = 38 * RAD;               // Drehung um die Hochachse
  const neig = 30 * RAD;               // Blick von oben
  return {                             // Bildrichtung je Meter (Maßstab 1)
    x: [Math.cos(dreh), Math.sin(dreh) * Math.sin(neig)],
    y: [Math.sin(dreh), -Math.cos(dreh) * Math.sin(neig)],
    z: -Math.cos(neig),
    // Richtung zum Betrachter (für sichtbare Flächen des Autos)
    blick: [Math.sin(dreh) * Math.cos(neig), -Math.cos(dreh) * Math.cos(neig), Math.sin(neig)],
  };
})();

/** Projektion mit Maßstab k (Bildpunkte je Meter); `ursprung` = Südwestecke des Hauses am Boden. */
function projektion(k, ursprung) {
  const [ox, oy] = ursprung;
  const P = (X, Y, Z = 0) => [
    ox + (X * ACHSE.x[0] + Y * ACHSE.y[0]) * k,
    oy + (X * ACHSE.x[1] + Y * ACHSE.y[1] + Z * ACHSE.z) * k,
  ];
  return { k, P, P3: (liste) => liste.map((q) => P(...q)) };
}

// Haus: Kubus 11 × 8,4 m, Pultdach steigt nach Norden (PV-Feld schaut nach Süden, zum Betrachter)
const HAUS = (() => {
  const L = 11;
  const D = 8.4;
  const zv = 5.9;                      // Traufe vorne (Süd)
  const neigung = 7 * RAD;
  const t = Math.tan(neigung);
  const ue = 0.42;                     // Dachüberstand
  const dicke = 0.3;                   // Dachrand
  return {
    L, D, zv, zh: zv + D * t, t, neigung, ue, dicke,
    dachZ: (Y) => zv + dicke + Y * t,                 // Oberkante des Dachs über Y (auch im Überstand)
    gefaelle: (D + 2 * ue) / Math.cos(neigung),       // Länge der Dachfläche in Fallrichtung
    decke: 2.95,                                      // Geschossdecke (feine Fuge in der Fassade)
  };
})();
const CARPORT = { x0: -6.55, x1: -0.2, y0: -0.15, y1: 5.9, z: 2.62, dicke: 0.2 };
const AUTO = { x: -6.02, y: 1.2, breite: 1.9 };       // Heck bei x; Front zeigt nach Osten (zur Wallbox)
const SPEICHER = { y0: 3.55, y1: 4.5, z0: 0.05, z1: 2.0, tiefe: 0.26 };
const WR = { y0: 0.6, y1: 1.12, z0: 1.62, z1: 2.32, tiefe: 0.16 };     // Wechselrichter an der Ostwand
const WALLBOX = { x0: 0.36, x1: 0.8, z0: 1.0, z1: 1.6, tiefe: 0.15 };  // an der Südwand neben dem Carport
const ABSTAND = 0.3;                   // Leitungen laufen am Boden so weit vor der Fassade
const BODEN = 0.04;

// Seitenriss eines schlanken E-Autos (x vom Heck nach vorn, z nach oben; Meter), im Uhrzeigersinn:
// Heck hinauf, über das Glasdach nach vorn, Front hinab, unten mit Radläufen zurück.
const AUTO_PROFIL = (() => {
  const lauf = (cx, von, bis, n = 10) => {
    const pts = [];
    for (let i = 0; i <= n; i++) {
      const a = (von + (bis - von) * (i / n)) * RAD;
      pts.push([cx + Math.cos(a) * 0.4, 0.34 + Math.sin(a) * 0.4]);
    }
    return pts;
  };
  return [
    [0.04, 0.36], [0.0, 0.6], [0.05, 0.86], [0.4, 0.97], [1.04, 1.28], [1.62, 1.42], [2.52, 1.44],
    [3.14, 1.07], [4.3, 0.9], [4.62, 0.77], [4.73, 0.56], [4.69, 0.33], [4.42, 0.27],
    ...lauf(3.76, -6, 186),
    [3.3, 0.27], [1.44, 0.27],
    ...lauf(0.98, -6, 186),
    [0.32, 0.29],
  ];
})();
const AUTO_GLAS = new Set([3, 4, 5, 6]);   // Heckscheibe, Glasdach, Windschutzscheibe (Kanten-Index)
const AUTO_FENSTER = [
  [[0.8, 1.04], [1.16, 1.27], [1.62, 1.365], [1.9, 1.372], [1.9, 1.035]],
  [[1.98, 1.035], [1.98, 1.374], [2.46, 1.38], [3.02, 1.03]],
];
const AUTO_LADEPORT = [4.02, 0.8];

/** PV-Feld: Modulzahl aus der Leistung (ca. 420 Wp je Modul), mittig auf dem Dach. */
function pvFeld(kwp) {
  const n = Math.round(klemme((kwp > 0 ? kwp : 9.9) / 0.42, 6, 36));
  let reihen = n <= 9 ? 1 : n <= 18 ? 2 : 3;
  let spalten = Math.ceil(n / reihen);
  while (spalten > 9) { reihen += 1; spalten = Math.ceil(n / reihen); }
  const mb = 1.134;
  const mh = 1.722;
  const fuge = 0.035;
  const breite = spalten * mb + (spalten - 1) * fuge;
  const hoehe = reihen * mh + (reihen - 1) * fuge;
  const u0 = (HAUS.L - breite) / 2;
  const w0 = Math.max(0.7, (HAUS.gefaelle - hoehe) / 2 - 0.1);
  return { reihen, spalten, mb, mh, fuge, u0, w0, u1: u0 + breite, w1: w0 + hoehe };
}
/** Punkt auf der Dachfläche: u entlang der Traufe (= X), w in Fallrichtung ab der vorderen Dachkante. */
function dachPunkt(u, w, ueber = 0.06) {
  const Y = -HAUS.ue + w * Math.cos(HAUS.neigung);
  return [u, Y, HAUS.dachZ(Y) + ueber];
}

/** Maßstab und Lage so wählen, dass das Modell (mit oder ohne Carport) den RAHMEN füllt. */
function einpassen(mitCarport) {
  const { L, D, ue } = HAUS;
  const pkt = [[0, 0, 0], [L, D, 0], [L + ABSTAND, -ABSTAND, 0], [L + ABSTAND, D + ABSTAND, 0]];
  for (const x of [-ue, L + ue]) for (const y of [-ue, D + ue]) pkt.push([x, y, HAUS.dachZ(y)]);
  if (mitCarport) {
    for (const x of [CARPORT.x0, CARPORT.x1]) for (const y of [CARPORT.y0, CARPORT.y1]) pkt.push([x, y, 0], [x, y, CARPORT.z + CARPORT.dicke]);
  }
  const roh = projektion(1, [0, 0]).P3(pkt);
  const xs = roh.map((p) => p[0]);
  const ys = roh.map((p) => p[1]);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const k = Math.min(RAHMEN.breite / (x1 - x0), RAHMEN.hoehe / (y1 - y0), RAHMEN.kMax);
  return projektion(k, [RAHMEN.mitte - (k * (x0 + x1)) / 2, RAHMEN.unten - k * y1]);
}

// ======================================================================= Himmel
// [Sonnenhöhe in Grad, oben, Mitte, Horizont]. Dunkel: Nacht fast schwarz-blau, Dämmerung tiefes
// Indigo mit gedämpftem Bernstein am Horizont, Tag dunkler Schiefer (nie Bilderbuchblau).
// Hell: blasser Verlauf wie hinter einem Architekturmodell, nachts kühler, in der Dämmerung pfirsichfarben.
const HIMMEL = {
  dunkel: {
    morgen: tabelle([
      [-90, '#04060A', '#05080D', '#080C13'],
      [-15, '#04060A', '#05080D', '#090D15'],
      [-10, '#05080F', '#080C18', '#11152A'],
      [-6, '#070A15', '#0D1124', '#1E1E38'],
      [-3, '#090C19', '#14172D', '#342A40'],
      [0, '#0B0F1C', '#1A1C30', '#4A3438'],
      [3, '#0C121D', '#1B2130', '#4E3C36'],
      [7, '#0D141D', '#19212B', '#363634'],
      [13, '#0E151B', '#162026', '#232C2F'],
      [25, '#0E1519', '#151E23', '#1D272B'],
      [90, '#0E1518', '#141D21', '#1B252A'],
    ]),
    abend: tabelle([
      [-90, '#04060A', '#05080D', '#080C13'],
      [-15, '#04060A', '#05080D', '#090D15'],
      [-10, '#05080F', '#090C18', '#13142A'],
      [-6, '#070A15', '#0E1123', '#241E36'],
      [-3, '#090C19', '#15172C', '#3C2A35'],
      [0, '#0B0F1C', '#1C1C2E', '#553829'],
      [3, '#0C121D', '#1D2130', '#5A4130'],
      [7, '#0D141D', '#1A212A', '#3E3830'],
      [13, '#0E151B', '#162026', '#252C2D'],
      [25, '#0E1519', '#151E23', '#1D272B'],
      [90, '#0E1518', '#141D21', '#1B252A'],
    ]),
    grau: [rgb('#151A1D'), rgb('#1A2024'), rgb('#22292C')],
    boden: rgb('#060808'),
  },
  hell: {
    morgen: tabelle([
      [-90, '#D2D9E1', '#DCE2E8', '#E6EAEE'],
      [-12, '#D2D9E1', '#DCE2E8', '#E6EAEE'],
      [-6, '#D4DAE5', '#E0E3EB', '#EBE6EA'],
      [-2, '#D9DEE8', '#E7E7EE', '#F2E5E0'],
      [2, '#DEE4EC', '#ECEDF0', '#F5E9DF'],
      [8, '#E1E8EE', '#EEF1F3', '#F6F1EB'],
      [16, '#E2E9EE', '#EDF2F4', '#F5F7F6'],
      [90, '#E1E8ED', '#ECF1F3', '#F5F7F6'],
    ]),
    abend: tabelle([
      [-90, '#D2D9E1', '#DCE2E8', '#E6EAEE'],
      [-12, '#D2D9E1', '#DCE2E8', '#E6EAEE'],
      [-6, '#D5D9E4', '#E2E2EA', '#EDE4E4'],
      [-2, '#DADDE7', '#E9E6EA', '#F3E2D7'],
      [2, '#DFE4EB', '#EEECEC', '#F6E6D6'],
      [8, '#E1E8EE', '#EFF1F2', '#F6EFE6'],
      [16, '#E2E9EE', '#EDF2F4', '#F5F7F6'],
      [90, '#E1E8ED', '#ECF1F3', '#F5F7F6'],
    ]),
    grau: [rgb('#DADFE3'), rgb('#E3E7EA'), rgb('#ECEEEF')],
    boden: rgb('#E7EBE9'),
  },
};

/** Zwei Höhenlinien der Alpen, nur als feine Linien: hinten der Grat (fraktal, reproduzierbar: so
    unregelmäßig wie ein echter Kamm, ohne Zickzack), davor dieselbe Kette als weiche, niedrigere
    Höhenlinie. Bildkoordinaten. */
const BERGE = (() => {
  const z = zufall(1234);
  const n = 256;
  const a = new Float32Array(n + 1);
  a[0] = z();
  a[n] = z();
  // Mittelpunktverschiebung: jede feinere Stufe mit 57 % der Stärke der vorigen
  for (let schritt = n, amp = 0.9; schritt > 1; schritt /= 2, amp *= 0.57) {
    for (let i = schritt / 2; i < n; i += schritt) a[i] = (a[i - schritt / 2] + a[i + schritt / 2]) / 2 + (z() * 2 - 1) * amp;
  }
  let lo = Infinity;
  let hi = -Infinity;
  for (const v of a) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const hoehe = Array.from(a, (v) => ((v - lo) / (hi - lo || 1)) ** 1.7);   // Gipfel spitzer, Täler flacher
  const grat = hoehe.map((v, i) => [(i / n) * B, HORIZONT - 8 - v * 31]);
  const vorne = [];
  for (let i = 0; i <= n; i += 8) {
    let summe = 0;
    let gewicht = 0;
    for (let j = -12; j <= 12; j++) {
      const k = i + j;
      if (k < 0 || k > n) continue;
      const g = 1 - Math.abs(j) / 13;
      summe += hoehe[k] * g;
      gewicht += g;
    }
    vorne.push([(i / n) * B, HORIZONT - 5 - (summe / gewicht) * 13]);
  }
  return { grat, vorne };
})();

/** Weiche Kurve durch Punkte (Catmull-Rom als kubische Béziers). */
function glatteLinie(p) {
  let d = `M${r1(p[0][0])} ${r1(p[0][1])}`;
  for (let i = 0; i < p.length - 1; i++) {
    const a = p[Math.max(0, i - 1)];
    const b = p[i];
    const c = p[i + 1];
    const e = p[Math.min(p.length - 1, i + 2)];
    d += `C${r1(b[0] + (c[0] - a[0]) / 6)} ${r1(b[1] + (c[1] - a[1]) / 6)} ${r1(c[0] - (e[0] - b[0]) / 6)} ${r1(c[1] - (e[1] - b[1]) / 6)} ${r1(c[0])} ${r1(c[1])}`;
  }
  return d;
}

/** Höhe der Sonnenbahn im Bild für eine Sonnenhöhe (Grad). Nicht maßstäblich, aber gleichsinnig. */
const bahnY = (hoehe) => BAHN.grund - BAHN.hoehe * (Math.max(hoehe, 0) / BAHN.bezug) ** 0.85;

/** Sucht den aktuellen Lauf des Mondes (Aufgang bis Untergang), falls er gerade über dem Horizont steht. */
function mondBogen(jetzt, breite, laenge) {
  const hoehe = mondstand(jetzt, breite, laenge).hoehe;
  if (hoehe < -0.3) return null;
  const SCHRITT = 12 * 60_000;
  const t0 = jetzt.getTime();
  const suche = (richtung) => {
    let t = t0;
    let hVor = hoehe;
    for (let i = 0; i < 140; i++) {          // höchstens 28 h
      const t2 = t + richtung * SCHRITT;
      const h2 = mondstand(new Date(t2), breite, laenge).hoehe;
      if (h2 < -0.3) return t + richtung * SCHRITT * ((hVor + 0.3) / (hVor - h2));
      t = t2;
      hVor = h2;
    }
    return t;
  };
  const auf = suche(-1);
  const unter = suche(1);
  return { anteil: (t0 - auf) / Math.max(unter - auf, 1), hoehe };
}

/** HEURISTIK (nur für die Darstellung): erwartete PV-Leistung bei klarem Himmel.
    Annahmen: Module 30° geneigt nach Süden, Direktstrahlung nach Meinel mit Luftmasse nach
    Kasten/Young, pauschal 10 % Himmelslicht, 85 % Systemwirkungsgrad. */
function klarhimmelKw(hoehe, azimut, kwp) {
  if (!(hoehe > 0) || !(kwp > 0)) return 0;
  const sinH = Math.sin(hoehe * RAD);
  const luftmasse = 1 / (sinH + 0.50572 * (hoehe + 6.07995) ** -1.6364);
  const direkt = 1361 * 0.7 ** (luftmasse ** 0.678);
  const neigung = 30 * RAD;
  const cosEinfall = sinH * Math.cos(neigung) + Math.cos(hoehe * RAD) * Math.sin(neigung) * Math.cos((azimut - 180) * RAD);
  const modul = direkt * Math.max(cosEinfall, 0) + 0.1 * direkt * (1 + Math.cos(neigung)) / 2;
  return (kwp * modul * 0.85) / 1000;
}

/** HEURISTIK: Bewölkung 0..1 aus dem Verhältnis echte / erwartete Leistung (dämpft Sonne und Glanz).
    Ab 75 % der Erwartung klar, bei 20 % und weniger bedeckt; nur bei Sonne über 6° und genug Erwartung. */
function bewoelkungAus(pvKw, hoehe, azimut, kwp) {
  if (!istZahl(pvKw) || !(kwp > 0)) return 0;
  const erwartet = klarhimmelKw(hoehe, azimut, kwp);
  if (erwartet < 0.08 * kwp) return 0;
  return klemme((0.75 - pvKw / erwartet) / 0.55) * stufe(3, 9, hoehe);
}

// ======================================================================= Flüsse (welche Quelle wohin)
/** Teilt die Live-Werte in Teilflüsse auf. Annahme wie üblich: Sonnenstrom deckt zuerst den
    Verbrauch (Haus + Wallbox), dann den Speicher, der Rest geht ins Netz. */
function aufteilen(l) {
  const pv = n0(l.pv_kw);
  const haus = n0(l.haus_kw);
  const wb = n0(l.wallbox_kw);
  const bezug = n0(l.netz_bezug_kw);
  const einsp = n0(l.netz_einspeisung_kw);
  const laden = n0(l.speicher_laden_kw);
  const entladen = n0(l.speicher_entladen_kw);
  const verbrauch = haus + wb;
  const pvVerbrauch = Math.min(pv, verbrauch);
  const pvSpeicher = Math.min(laden, Math.max(0, pv - pvVerbrauch));
  const netzSpeicher = Math.max(0, laden - pvSpeicher);
  const pvNetz = Math.max(0, Math.min(einsp, pv - pvVerbrauch - pvSpeicher));
  const speicherNetz = Math.max(0, einsp - pvNetz);
  const speicherVerbrauch = Math.max(0, Math.min(entladen - speicherNetz, verbrauch - pvVerbrauch));
  const netzVerbrauch = Math.max(0, verbrauch - pvVerbrauch - speicherVerbrauch);
  const mix = (...teile) => teile.filter(([, w]) => w > 1e-6);
  const verbrauchMix = mix(['solar', pvVerbrauch], ['speicher', speicherVerbrauch], ['netz', netzVerbrauch]);
  const ersatz = verbrauchMix.length ? verbrauchMix : [['netz', 1]];
  // Nur für die Farben der Impulse: das Haus bekommt zuerst Sonne, dann Speicher, dann Netz, die Wallbox den
  // Rest (so laden viele Speicher ohnehin nicht ins Auto)
  const pvHaus = Math.min(pvVerbrauch, haus);
  const speicherHaus = Math.min(speicherVerbrauch, Math.max(0, haus - pvHaus));
  const hausMix = mix(['solar', pvHaus], ['speicher', speicherHaus], ['netz', Math.max(0, haus - pvHaus - speicherHaus)]);
  const pvWb = Math.max(0, pvVerbrauch - pvHaus);
  const speicherWb = Math.max(0, speicherVerbrauch - speicherHaus);
  const wbMix = mix(['solar', pvWb], ['speicher', speicherWb], ['netz', Math.max(0, wb - pvWb - speicherWb)]);
  return {
    dach: { kw: pv, mix: [['solar', 1]] },
    speicherLaden: { kw: laden, mix: mix(['solar', pvSpeicher], ['netz', netzSpeicher]) },
    speicherEntladen: { kw: entladen, mix: [['speicher', 1]] },
    einspeisen: { kw: einsp, mix: mix(['solar', pvNetz], ['speicher', speicherNetz]) },
    bezug: { kw: bezug, mix: [['netz', 1]] },
    wallbox: { kw: wb, mix: wbMix.length ? wbMix : ersatz },
    haus: { kw: haus, mix: hausMix.length ? hausMix : ersatz },
  };
}
const STROEME = ['dach', 'speicherLaden', 'speicherEntladen', 'einspeisen', 'bezug', 'wallbox', 'haus'];
// Leitung, auf der ein Strom läuft (Laden/Entladen und Einspeisen/Bezug teilen sich eine)
const LEITUNG = { dach: 'dach', speicherLaden: 'speicher', speicherEntladen: 'speicher', einspeisen: 'netz', bezug: 'netz', wallbox: 'wallbox', haus: 'haus' };

/** Stärke 0..1 einer Leistung, logarithmisch: 0,05 kW kaum, 1 kW deutlich, ab ca. 12 kW voll. */
const staerke = (kw) => klemme(Math.log1p(Math.max(0, kw) / 0.3) / Math.log1p(12 / 0.3));
const tempo = (f) => 24 + 44 * f;                 // Bildeinheiten je Sekunde (ruhig)
const abstand = (f) => 74 - 32 * f;              // Abstand der Impulse entlang der Leitung

function hauptfarbe(mix) {
  let beste = mix[0]?.[0] || 'solar';
  let max = -1;
  for (const [f, w] of mix) if (w > max) { max = w; beste = f; }
  return beste;
}

// ======================================================================= LiveSzene
export class LiveSzene {
  constructor(container, { anlage } = {}) {
    if (!container) throw new TypeError('LiveSzene braucht einen Container');
    this._c = container;
    this._anlage = anlage || {};
    this._id = `sz${++instanzZaehler}`;
    this._breite = istZahl(this._anlage.breitengrad) ? this._anlage.breitengrad : STANDORT.breite;
    this._laenge = istZahl(this._anlage.laengengrad) ? this._anlage.laengengrad : STANDORT.laenge;
    this._feld = pvFeld(Number(this._anlage.leistung_kwp));
    this._live = null;
    this._versatz = 0;               // simulierte Zeit (Testseiten) läuft mit der Uhr weiter
    this._mitSpeicher = this._hatSpeicher(null);
    this._mitWallbox = this._hatWallbox(null);
    this._sichtbar = null;           // unbekannt, bis der IntersectionObserver meldet
    this._raf = 0;
    this._letzte = 0;
    this._zeit = 0;
    this._groesse = { b: 0, h: 0, dpr: 1 };
    this._sprites = new Map();
    this._tokens = new Map();
    this._tmp = [0, 0];
    this._tmp2 = [0, 0];
    this._stroeme = {};
    this._zaehlen = null;
    this._aktiv = false;
    this._laedtAuto = false;
    this._speicherTun = 0;           // +1 lädt, −1 entlädt (Schimmer im Lichtband)
    this._soc = 0;

    this._mqBewegung = window.matchMedia?.('(prefers-reduced-motion: reduce)') || null;
    this._mqDunkel = window.matchMedia?.('(prefers-color-scheme: dark)') || null;
    this._reduziert = reduzierteBewegung();
    this._dunkelModus = !!this._mqDunkel?.matches;

    this._schritt = this._schritt.bind(this);
    this._beiSichtbarkeit = () => this._pruefeSchleife();
    this._beiBewegung = () => { this._reduziert = reduzierteBewegung(); this._neuZeichnen(); };
    this._beiFarbschema = () => { this._dunkelModus = !!this._mqDunkel?.matches; this._sprites.clear(); this._tokens.clear(); this._neuZeichnen(); };

    this._baue();

    this._io = 'IntersectionObserver' in window ? new IntersectionObserver((eintraege) => {
      for (const e of eintraege) this._sichtbar = e.isIntersecting;
      this._pruefeSchleife();
    }) : null;
    if (this._io) this._io.observe(this._wurzel); else this._sichtbar = true;
    // Größe der Szene und der Etiketten: Canvas anpassen, Bezugslinien neu führen
    this._ro = 'ResizeObserver' in window ? new ResizeObserver(() => { this._passeCanvasAn(); this._ordneHud(); }) : null;
    this._ro?.observe(this._wurzel);
    for (const chip of Object.values(this._chips)) this._ro?.observe(chip.el);
    document.fonts?.ready?.then(() => this._ordneHud()).catch(() => {});
    document.addEventListener('visibilitychange', this._beiSichtbarkeit);
    // Deckt ein Vollbild-Dialog (Story) die App ab, wird sie inert: dann ruht die Schleife wie außer Sicht
    this._verdeckt = typeof MutationObserver === 'function' ? new MutationObserver(this._beiSichtbarkeit) : null;
    this._verdeckt?.observe(document.body, { attributes: true, attributeFilter: ['inert'], subtree: true });
    this._mqBewegung?.addEventListener?.('change', this._beiBewegung);
    this._mqDunkel?.addEventListener?.('change', this._beiFarbschema);
    // Himmel läuft weiter, auch wenn gerade keine neuen Werte kommen (jede Minute, nur sichtbar)
    this._uhr = setInterval(() => {
      if (this._sichtbar && document.visibilityState === 'visible') this._zeichneHimmel(new Date(Date.now() + this._versatz));
    }, 60_000);

    this.aktualisiere(null);
  }

  // --------------------------------------------------------------------- öffentliche Schnittstelle
  aktualisiere(live, { jetzt = new Date() } = {}) {
    if (!this._wurzel) return;
    const zeit = jetzt instanceof Date && !Number.isNaN(jetzt.getTime()) ? jetzt : new Date();
    this._versatz = zeit.getTime() - Date.now();
    this._live = live && typeof live === 'object' ? live : null;

    const mitSpeicher = this._hatSpeicher(this._live);
    const mitWallbox = this._hatWallbox(this._live);
    if (mitSpeicher !== this._mitSpeicher || mitWallbox !== this._mitWallbox) {
      this._mitSpeicher = mitSpeicher;
      this._mitWallbox = mitWallbox;
      this._baueModell();
    }

    const l = this._live;
    this._aktiv = !!(l && !l.veraltet);
    this._wurzel.classList.toggle('ist-ruhig', !this._aktiv);
    this._wurzel.classList.toggle('ist-statisch', this._reduziert || !this._aktiv);
    this._zeichneHimmel(zeit);
    this._setzeFluesse();
    this._setzeGeraete();
    this._setzeWerte();
    this._c.setAttribute('aria-label', this._satz());
    this._pruefeSchleife();
  }

  zerstoere() {
    if (!this._wurzel) return;
    cancelAnimationFrame(this._raf);
    this._raf = 0;
    clearInterval(this._uhr);
    this._io?.disconnect();
    this._ro?.disconnect();
    this._verdeckt?.disconnect();
    document.removeEventListener('visibilitychange', this._beiSichtbarkeit);
    this._mqBewegung?.removeEventListener?.('change', this._beiBewegung);
    this._mqDunkel?.removeEventListener?.('change', this._beiFarbschema);
    this._wurzel.remove();
    this._wurzel = null;
    this._c.removeAttribute('role');
    this._c.removeAttribute('aria-label');
    this._sprites.clear();
    this._stroeme = {};
  }

  // --------------------------------------------------------------------- Ausstattung
  _hatSpeicher(l) {
    return (istZahl(this._anlage.speicher_kwh) && this._anlage.speicher_kwh > 0) || istZahl(l?.speicher_soc) || !!this._mitSpeicher;
  }
  _hatWallbox(l) {
    return this._anlage.hat_wallbox === true || (istZahl(l?.wallbox_kw) && l.wallbox_kw >= AN) || !!this._mitWallbox;
  }

  // --------------------------------------------------------------------- Aufbau
  _baue() {
    this._wurzel = h('div', { class: 'szene ist-ruhig ist-statisch' });
    this._bild = h('div', { class: 'sz-bild', 'aria-hidden': 'true' });
    this._himmel = h('div', { class: 'sz-himmel' });
    this._svg = s('svg', { class: 'sz-welt', viewBox: `0 0 ${B} ${H}`, preserveAspectRatio: 'xMidYMid slice', focusable: 'false' });
    this._canvas = h('canvas', { class: 'sz-fluss' });
    this._ctx = this._canvas.getContext('2d');
    this._bild.append(this._himmel, this._svg, this._canvas);

    // HUD: Werte-Etiketten, Uhrzeiten der Sonnenbahn, Stand-Hinweis
    this._hud = h('div', { class: 'sz-hud', 'aria-hidden': 'true' });
    this._chips = {
      solar: this._baueChip('solar', 'Solar', 'oben', 'sz-lage-ol'),
      netz: this._baueChip('netz', 'Netz', 'oben', 'sz-lage-or'),
      wallbox: this._baueChip('wallbox', 'Wallbox', 'unten', 'sz-lage-ul'),
      haus: this._baueChip('haus', 'Haus', 'unten', 'sz-lage-um'),
      speicher: this._baueChip('speicher', 'Speicher', 'unten', 'sz-lage-ur'),
    };
    this._zeitAuf = this._baueZeit('auf');
    this._zeitUnter = this._baueZeit('unter');
    this._stand = h('div', { class: 'sz-stand', hidden: true }, this._symbol('uhr'), h('span', { class: 'sz-stand-text' }));
    this._hud.append(this._zeitAuf.el, this._zeitUnter.el, ...Object.values(this._chips).map((c) => c.el), this._stand);
    this._wurzel.append(this._bild, this._hud);

    this._c.replaceChildren(this._wurzel);
    this._c.setAttribute('role', 'img');
    this._baueModell();
    this._passeCanvasAn();
  }

  /** Kleine Liniensymbole (24er Raster, Strich 1,5) für Uhrzeit und Sonnenauf-/-untergang. */
  _symbol(art) {
    const wege = {
      uhr: ['M12 7v5l3 2', 'M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0'],
      auf: ['M3 19h18', 'M7 19a5 5 0 0 1 10 0', 'M12 3v7', 'M9 6l3 -3l3 3'],
      unter: ['M3 19h18', 'M7 19a5 5 0 0 1 10 0', 'M12 3v7', 'M9 7l3 3l3 -3'],
    }[art];
    return s('svg', { class: 'sz-symbol', viewBox: '0 0 24 24', 'aria-hidden': 'true' }, ...wege.map((d) => s('path', { d })));
  }

  _baueZeit(art) {
    const zeit = h('span', { class: 'sz-zeit-text', text: '' });
    const el = h('div', { class: `sz-zeit sz-zeit-${art}`, hidden: true }, this._symbol(art), zeit);
    return { el, zeit };
  }

  _baueChip(k, name, lage, klasse) {
    const zahlEl = h('span', { class: 'sz-zahl', text: '–' });
    const einheit = h('span', { class: 'sz-einheit', text: k === 'speicher' ? '%' : 'kW' });
    const unter = h('span', { class: 'sz-chip-unter' });
    const el = h('div', { class: `sz-chip sz-chip-${k} ${klasse}`, style: `--sz-farbe: var(--${k}, ${ERSATZ[k]})` },
      h('span', { class: 'sz-chip-kopf' }, h('span', { class: 'sz-marke' }), h('span', { class: 'sz-chip-name', text: name })),
      h('span', { class: 'sz-chip-wert' }, zahlEl, einheit),
      unter);
    return { el, zahl: zahlEl, einheit, unter, lage, wert: NaN, ziel: NaN, von: NaN, text: '–' };
  }

  // --------------------------------------------------------------------- Modell (SVG)
  _baueModell() {
    const svg = this._svg;
    const id = this._id;
    const ref = (name) => `url(#${id}-${name})`;
    this._proj = einpassen(this._mitWallbox);
    const { P, P3 } = this._proj;
    svg.replaceChildren();
    this._fenster = [];

    // --- Verläufe, Masken, weiche Schatten
    const stop = (offset, klasse, extra = {}) => s('stop', { offset, class: klasse, ...extra });
    this._glanzVerlauf = s('linearGradient', { id: `${id}-glanz`, gradientUnits: 'userSpaceOnUse' },
      stop('0', 'st-glanz-0'), stop('0.4', 'st-glanz-0'), stop('0.5', 'st-glanz-1'), stop('0.6', 'st-glanz-0'), stop('1', 'st-glanz-0'));
    this._flussVerlauf = {};
    const flussDefs = [];
    for (const k of STROEME) {
      const v = s('linearGradient', { id: `${id}-fluss-${k}`, gradientUnits: 'userSpaceOnUse' },
        stop('0', 'st-fluss-a'), stop('1', 'st-fluss-b'));
      this._flussVerlauf[k] = v;
      flussDefs.push(v);
    }
    const mitte = P(HAUS.L / 2, HAUS.D / 2, 0);
    svg.append(s('defs', {},
      s('linearGradient', { id: `${id}-boden`, x1: 0, y1: 0, x2: 0, y2: 1 },
        stop('0', 'st-boden-a'), stop('0.22', 'st-boden-m'), stop('0.75', 'st-boden-b'), stop('1', 'st-boden-b')),
      s('linearGradient', { id: `${id}-grat`, x1: 0, y1: 0, x2: 1, y2: 0 },
        stop('0', 'st-grat-0'), stop('0.16', 'st-grat-1'), stop('0.84', 'st-grat-1'), stop('1', 'st-grat-0')),
      s('radialGradient', { id: `${id}-raster-v`, gradientUnits: 'userSpaceOnUse', cx: r1(mitte[0]), cy: r1(mitte[1] + 10), r: 205, gradientTransform: `translate(0 ${r1(mitte[1] + 10)}) scale(1 .55) translate(0 ${-r1(mitte[1] + 10)})` },
        stop('0', 'st-maske-1'), stop('0.45', 'st-maske-2'), stop('1', 'st-maske-0')),
      s('mask', { id: `${id}-raster` }, s('rect', { x: 0, y: HORIZONT + 3, width: B, height: H - HORIZONT - 3, fill: ref('raster-v') })),
      s('linearGradient', { id: `${id}-glas`, x1: 0, y1: 0, x2: 0, y2: 1 },
        stop('0', 'st-glas-a'), stop('1', 'st-glas-b')),
      s('linearGradient', { id: `${id}-glut`, x1: 0, y1: 0, x2: 0, y2: 1 },
        stop('0', 'st-glut-a'), stop('1', 'st-glut-b')),
      s('radialGradient', { id: `${id}-sonne` }, stop('0', 'st-sonne-a'), stop('0.35', 'st-sonne-b'), stop('1', 'st-sonne-c')),
      s('radialGradient', { id: `${id}-mond` }, stop('0', 'st-mond-a'), stop('1', 'st-mond-b')),
      s('radialGradient', { id: `${id}-schein` }, stop('0', 'st-schein-a'), stop('1', 'st-schein-b')),
      // Himmel über dem Grat: der Mond geht hinter den Bergen auf und unter
      s('clipPath', { id: `${id}-himmel` }, s('path', { d: `M0 0H${B}${linie([...BERGE.grat].reverse()).replace('M', 'L')}Z` })),
      s('filter', { id: `${id}-weich`, x: '-20%', y: '-40%', width: '140%', height: '180%' }, s('feGaussianBlur', { stdDeviation: 3.2 })),
      s('filter', { id: `${id}-weich-fein`, x: '-20%', y: '-40%', width: '140%', height: '180%' }, s('feGaussianBlur', { stdDeviation: 1.1 })),
      this._glanzVerlauf,
      ...flussDefs,
    ));

    // --- Himmel: Sterne (nur dunkel), Höhenlinien, Sonnenbahn, Sonne, Mond
    this._sterne = this._baueSterne();
    svg.append(this._sterne);
    svg.append(s('g', { class: 'sz-berge' },
      s('path', { class: 'sz-grat', d: linie(BERGE.grat), stroke: ref('grat') }),
      s('path', { class: 'sz-hang', d: glatteLinie(BERGE.vorne), stroke: ref('grat') })));
    this._bahnGanz = s('path', { class: 'sz-bahn' });
    this._bahnLauf = s('path', { class: 'sz-bahn-lauf' });
    this._sonne = s('g', { class: 'sz-sonne', visibility: 'hidden' },
      s('circle', { class: 'sz-sonne-schein', r: 17, fill: ref('sonne') }),
      s('circle', { class: 'sz-sonne-ring', r: 5.2 }),
      s('circle', { class: 'sz-sonne-kern', r: 2.5 }));
    this._mond = s('g', { class: 'sz-mond', visibility: 'hidden' });
    this._bahnGruppe = s('g', { class: 'sz-bahn-gruppe' }, this._bahnGanz, this._bahnLauf);
    svg.append(this._bahnGruppe, s('g', { 'clip-path': ref('himmel') }, this._mond), this._sonne);

    // --- Boden mit Raster, Netzleitung zum Mast am Horizont
    svg.append(s('rect', { class: 'sz-boden', x: 0, y: HORIZONT - 1, width: B, height: H - HORIZONT + 1, fill: ref('boden') }));
    svg.append(this._baueRaster(ref('raster')));
    svg.append(this._baueMast());

    // --- weiche Schatten (Umgebungsverdeckung) unter Haus, Carport und Auto
    const { L, D } = HAUS;
    const fuss = (x0, x1, y0, y1, rand) => punkte(...P3([[x0 - rand, y0 - rand, 0], [x1 + rand, y0 - rand, 0], [x1 + rand, y1 + rand, 0], [x0 - rand, y1 + rand, 0]]));
    const schatten = s('g', { class: 'sz-schatten' },
      s('polygon', { class: 'sz-schatten-weit', points: fuss(0, L, 0, D, 0.7), filter: ref('weich') }),
      s('polygon', { class: 'sz-schatten-nah', points: fuss(0, L, 0, D, 0.12), filter: ref('weich-fein') }));
    if (this._mitWallbox) {
      schatten.append(
        s('polygon', { class: 'sz-schatten-carport', points: fuss(CARPORT.x0, CARPORT.x1, CARPORT.y0, CARPORT.y1, 0.2), filter: ref('weich') }),
        s('polygon', { class: 'sz-schatten-nah', points: fuss(AUTO.x + 0.15, AUTO.x + 4.6, AUTO.y + 0.1, AUTO.y + AUTO.breite - 0.1, 0.08), filter: ref('weich-fein') }));
    }
    svg.append(schatten);

    // --- Modell: Carport mit Auto, dann das Haus (liegt näher am Betrachter)
    this._autoLade = null;
    this._ladeport = null;
    if (this._mitWallbox) svg.append(this._baueCarport());
    svg.append(this._baueHaus());
    if (this._mitWallbox) svg.append(this._baueWallbox());

    // --- Leitungen, Knoten, Pfeile (ohne Bewegung), Bezugslinien der Etiketten
    this._pfade = this._bauePfade();
    const leitungen = s('g', { class: 'sz-leitungen' });
    const ruhe = new Set();
    for (const k of STROEME) {
      const p = this._pfade[LEITUNG[k]];
      if (!p || ruhe.has(LEITUNG[k])) continue;
      ruhe.add(LEITUNG[k]);
      leitungen.append(s('path', { class: 'sz-leitung-ruhe', d: p.anzeige.d }));
    }
    this._linien = {};
    for (const k of STROEME) {
      const p = this._pfade[LEITUNG[k]];
      if (!p) continue;
      const linieEl = s('path', { class: 'sz-fluss-linie', d: p.anzeige.d });
      const pfeile = [0, 1, 2].map(() => s('g', { class: 'sz-pfeil', visibility: 'hidden' },
        s('path', { class: 'sz-pfeil-rand', d: 'M-2.6 -3.3L1.7 0L-2.6 3.3' }),
        s('path', { class: 'sz-pfeil-kern', d: 'M-2.6 -3.3L1.7 0L-2.6 3.3' })));
      leitungen.append(linieEl, ...pfeile);
      this._linien[k] = { linie: linieEl, pfeile };
    }
    const knoten = this._pfade.knoten;
    this._knoten = s('g', { class: 'sz-knoten', transform: `translate(${r1(knoten[0])} ${r1(knoten[1])})` },
      s('circle', { class: 'sz-knoten-ring', r: 3.4 }), s('circle', { class: 'sz-knoten-kern', r: 1.5 }));
    leitungen.append(this._knoten);
    svg.append(leitungen);

    this._ziele = this._bezugsziele();
    this._bezug = {};
    const bezugGruppe = s('g', { class: 'sz-bezuege' });
    for (const k of Object.keys(this._chips)) {
      const g = s('g', { class: `sz-bezug sz-bezug-${k}`, style: `--sz-farbe: var(--${k}, ${ERSATZ[k]})`, visibility: 'hidden' });
      const weg = s('path', { class: 'sz-bezug-linie' });
      const ring = s('circle', { class: 'sz-bezug-ring', r: 2.7 });
      const punkt = s('circle', { class: 'sz-bezug-punkt', r: 1.15 });
      g.append(weg, ring, punkt);
      bezugGruppe.append(g);
      this._bezug[k] = { g, weg, ring, punkt };
    }
    svg.append(bezugGruppe);
    this._stroeme = {};
    this._vorgelaufen = false;
    this._ordneHud();
  }

  _baueSterne() {
    const z = zufall(4711);
    const gruppen = [[], [], []];
    for (let i = 0; i < 54; i++) {
      const x = z() * B;
      const y = 4 + z() ** 1.25 * (HORIZONT - 22);
      const hell = z();
      const gruppe = hell > 0.9 ? 0 : hell > 0.6 ? 1 : 2;
      const r = [0.85, 0.6, 0.45][gruppe];
      gruppen[gruppe].push(`M${r1(x - r)} ${r1(y)}a${r} ${r} 0 1 0 ${r1(2 * r)} 0a${r} ${r} 0 1 0 ${r1(-2 * r)} 0Z`);
    }
    return s('g', { class: 'sz-sterne' },
      ...gruppen.map((d, i) => s('path', { class: `sz-sterne-${i}`, d: d.join('') })));
  }

  /** Bodenraster (2 m) in der Ebene des Modells, blendet zum Rand hin aus. */
  _baueRaster(maske) {
    const { P } = this._proj;
    const wege = [];
    const xs = [-22, 34];
    const ys = [-14, 28];
    for (let x = xs[0]; x <= xs[1]; x += 2) wege.push(linie([P(x, ys[0]), P(x, ys[1])]));
    for (let y = ys[0]; y <= ys[1]; y += 2) wege.push(linie([P(xs[0], y), P(xs[1], y)]));
    return s('g', { class: 'sz-raster', mask: maske }, s('path', { d: wege.join('') }));
  }

  /** Netzanschluss: ein feiner Knoten am Horizont (bewusst kein gezeichneter Mast), an dem die Leitung
      vom Haus endet; von dort läuft das Netz als Haarlinie am Horizont aus dem Bild. */
  _baueMast() {
    const { x, y } = MAST;
    this._mastArm = [x, y];
    this._netzpunkt = s('g', { class: 'sz-netzpunkt', transform: `translate(${x} ${y})` },
      s('circle', { class: 'sz-netzpunkt-hof', r: 4.6 }),
      s('circle', { class: 'sz-netzpunkt-kern', r: 1.3 }));
    return s('g', { class: 'sz-mast' },
      s('path', { class: 'sz-freileitung', d: `M${x + 4.6} ${y}H${B}` }),
      this._netzpunkt);
  }

  _baueCarport() {
    const g = s('g', { class: 'sz-carport' });
    const c = CARPORT;
    const pfosten = (px, py) => this._quader(px, px + 0.12, py, py + 0.12, 0, c.z, 'sz-pfosten');
    // hintere Pfosten, Auto, vordere Pfosten, Dach (verdeckt das Auto oben hinten)
    g.append(...pfosten(c.x0 + 0.12, c.y1 - 0.35), ...pfosten(c.x1 - 0.3, c.y1 - 0.35));
    g.append(this._baueAuto());
    g.append(...pfosten(c.x0 + 0.12, c.y0 + 0.08), ...pfosten(c.x1 - 0.3, c.y0 + 0.08));
    g.append(...this._quader(c.x0, c.x1, c.y0, c.y1, c.z, c.z + c.dicke, 'sz-carport-dach'));
    return g;
  }

  /** Sichtbare Flächen eines Quaders (Süd, Ost, oben) als Polygone. */
  _quader(x0, x1, y0, y1, z0, z1, klasse) {
    const { P3 } = this._proj;
    const v = (k, ...p) => s('polygon', { class: `${klasse} ${k}`, points: punkte(...P3(p)) });
    return [
      v('sz-q-sued', [x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]),
      v('sz-q-ost', [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]),
      v('sz-q-oben', [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]),
    ];
  }

  /** E-Auto als Seitenriss, in die Tiefe gezogen: sichtbare Flächen nach ihrer Lage schattiert. */
  _baueAuto() {
    const { P } = this._proj;
    const g = s('g', { class: 'sz-auto' });
    const { x: ax, y: y0, breite } = AUTO;
    const y1 = y0 + breite;
    const W = (x, y, z) => P(ax + x, y, z);
    const [bx, , bz] = ACHSE.blick;
    const pr = AUTO_PROFIL;
    // Flächen oben und vorn (Dach, Haube, Scheiben, Front), von hinten nach vorn
    for (let i = 0; i < pr.length; i++) {
      const a = pr[i];
      const b = pr[(i + 1) % pr.length];
      const dx = b[0] - a[0];
      const dz = b[1] - a[1];
      const lang = Math.hypot(dx, dz) || 1;
      const nx = -dz / lang;
      const nz = dx / lang;
      if (nx * bx + nz * bz <= 0.02) continue;
      const art = AUTO_GLAS.has(i) ? 'sz-auto-glas' : nz > 0.72 ? 'sz-auto-oben' : 'sz-auto-front';
      g.append(s('polygon', { class: art, points: punkte(W(a[0], y0, a[1]), W(b[0], y0, b[1]), W(b[0], y1, b[1]), W(a[0], y1, a[1])) }));
    }
    // Räder (nur der untere Teil schaut aus den Radläufen), dann die Seitenwand
    for (const cx of [0.98, 3.76]) {
      const reifen = [];
      const felge = [];
      for (let i = 0; i < 28; i++) {
        const a = (i / 28) * Math.PI * 2;
        reifen.push(W(cx + Math.cos(a) * 0.34, y0 + 0.05, 0.34 + Math.sin(a) * 0.34));
        felge.push(W(cx + Math.cos(a) * 0.21, y0 + 0.02, 0.34 + Math.sin(a) * 0.21));
      }
      g.append(s('path', { class: 'sz-reifen', d: linie(reifen, true) }), s('path', { class: 'sz-felge', d: linie(felge, true) }));
    }
    g.append(s('polygon', { class: 'sz-auto-seite', points: punkte(...pr.map(([x, z]) => W(x, y0, z))) }));
    for (const f of AUTO_FENSTER) g.append(s('polygon', { class: 'sz-auto-fenster', points: punkte(...f.map(([x, z]) => W(x, y0 - 0.01, z))) }));
    // Schulterlinie, Tagfahrlicht vorn, Lichtlinie beim Laden, Ladeanschluss
    g.append(
      s('path', { class: 'sz-auto-kante', d: linie([W(0.08, y0, 0.84), W(2.2, y0, 0.86), W(4.5, y0, 0.84)]) }),
      s('path', { class: 'sz-auto-licht', d: linie([W(4.66, y0 + 0.1, 0.72), W(4.66, y1 - 0.1, 0.72)]) }),
    );
    // Lichtleiste an der Schulter: leuchtet beim Laden in der Wallbox-Farbe
    this._autoLade = s('path', { class: 'sz-auto-lade', d: linie([W(0.5, y0 - 0.01, 0.8), W(2.2, y0 - 0.01, 0.82), W(4.1, y0 - 0.01, 0.8)]) });
    const port = W(AUTO_LADEPORT[0], y0 - 0.01, AUTO_LADEPORT[1]);
    this._ladeport = s('circle', { class: 'sz-ladeport', cx: r1(port[0]), cy: r1(port[1]), r: r2(0.075 * this._proj.k) });
    g.append(this._autoLade, this._ladeport);
    return g;
  }

  _baueHaus() {
    const { P, P3 } = this._proj;
    const g = s('g', { class: 'sz-haus' });
    const { L, D, zv, zh, ue, dicke, dachZ, decke } = HAUS;
    const id = this._id;
    const v = (klasse, ...p) => s('polygon', { class: klasse, points: punkte(...P3(p)) });

    // --- Ostfassade (Trapez unter dem Pultdach), Licht der Sonne als Deckschicht
    const ost = [[L, 0, 0], [L, D, 0], [L, D, zh], [L, 0, zv]];
    this._lichtOst = v('sz-sonnenlicht sz-licht-ost', ...ost);
    g.append(v('sz-wand sz-wand-ost', ...ost), this._lichtOst,
      v('sz-sockel sz-sockel-ost', [L, 0, 0], [L, D, 0], [L, D, 0.3], [L, 0, 0.3]),
      s('path', { class: 'sz-fuge', d: linie(P3([[L, 0, decke], [L, D, decke]])) }));
    // Fenster Ost: Band im Obergeschoss, schmales Hochfenster hinten
    this._glas(g, 'ost', 3.2, 5.6, 3.45, 5.05, 'og');
    this._glas(g, 'ost', 6.35, 6.95, 0.6, 5.35, 'schlitz');

    // --- Südfassade (lange Seite, großes Glas)
    const sued = [[0, 0, 0], [L, 0, 0], [L, 0, zv], [0, 0, zv]];
    this._lichtSued = v('sz-sonnenlicht sz-licht-sued', ...sued);
    g.append(v('sz-wand sz-wand-sued', ...sued), this._lichtSued,
      v('sz-sockel sz-sockel-sued', [0, 0, 0], [L, 0, 0], [L, 0, 0.3], [0, 0, 0.3]),
      s('path', { class: 'sz-fuge', d: linie(P3([[0, 0, decke], [L, 0, decke]])) }));
    this._glas(g, 'sued', 3.45, 10.2, 0.22, 2.66, 'eg', [5.7, 7.95]);
    this._glas(g, 'sued', 1.15, 10.2, 3.45, 5.05, 'og', [3.4, 5.7, 7.95]);
    // Eingang: zurückgesetzte Tür mit feinem Griff
    g.append(
      v('sz-tuer', [1.15, 0, 0.0], [2.2, 0, 0.0], [2.2, 0, 2.45], [1.15, 0, 2.45]),
      s('path', { class: 'sz-tuer-griff', d: linie(P3([[1.95, 0, 0.9], [1.95, 0, 1.5]])) }));
    // Kante zwischen Süd- und Ostfassade (Streiflicht)
    g.append(s('path', { class: 'sz-kante-licht', d: linie(P3([[L, 0, 0], [L, 0, zv]])) }));

    // --- Wechselrichter und Speicher an der Ostwand
    g.append(...this._quader(L, L + WR.tiefe, WR.y0, WR.y1, WR.z0, WR.z1, 'sz-geraet'));
    const led = P(L + WR.tiefe, WR.y0 + 0.14, WR.z1 - 0.14);
    this._wrLed = s('circle', { class: 'sz-led', cx: r1(led[0]), cy: r1(led[1]), r: r2(0.07 * this._proj.k) });
    g.append(this._wrLed);
    this._speicherBand = null;
    if (this._mitSpeicher) {
      const sp = SPEICHER;
      const x1 = L + sp.tiefe;
      g.append(...this._quader(L, x1, sp.y0, sp.y1, sp.z0, sp.z1, 'sz-geraet sz-speicher'));
      const ym = (sp.y0 + sp.y1) / 2;
      this._band = { x: x1 + 0.005, y0: ym - 0.055, y1: ym + 0.055, z0: sp.z0 + 0.22, z1: sp.z1 - 0.22 };
      const b = this._band;
      g.append(v('sz-band-spur', [b.x, b.y0, b.z0], [b.x, b.y1, b.z0], [b.x, b.y1, b.z1], [b.x, b.y0, b.z1]));
      this._speicherBand = s('polygon', { class: 'sz-band' });
      g.append(this._speicherBand);
    }

    // --- Dach: Pultdach mit schlankem Rand, PV-Feld
    const y0 = -ue;
    const y1 = D + ue;
    const z0 = dachZ(y0);
    const z1 = dachZ(y1);
    g.append(
      v('sz-dach-rand sz-dach-rand-ost', [L + ue, y0, z0 - dicke], [L + ue, y1, z1 - dicke], [L + ue, y1, z1], [L + ue, y0, z0]),
      v('sz-dach-rand sz-dach-rand-sued', [-ue, y0, z0 - dicke], [L + ue, y0, z0 - dicke], [L + ue, y0, z0], [-ue, y0, z0]),
      v('sz-dach', [-ue, y0, z0], [L + ue, y0, z0], [L + ue, y1, z1], [-ue, y1, z1]),
    );
    this._lichtDach = v('sz-sonnenlicht sz-licht-dach', [-ue, y0, z0], [L + ue, y0, z0], [L + ue, y1, z1], [-ue, y1, z1]);
    g.append(this._lichtDach);
    g.append(this._bauePv());
    // Haarlinien der Außenkontur (Streiflicht)
    g.append(s('path', {
      class: 'sz-kontur',
      d: linie(P3([[0, 0, 0], [L, 0, 0], [L, D, 0], [L, D, zh], [L + ue, y1, z1 - dicke], [L + ue, y1, z1], [-ue, y1, z1], [-ue, y0, z0], [-ue, y0, z0 - dicke], [0, y0, z0 - dicke], [0, 0, zv]]), true),
    }));
    g.append(s('path', { class: 'sz-kante-licht', d: linie(P3([[-ue, y0, z0], [L + ue, y0, z0], [L + ue, y1, z1]])) }));
    // Lichtschein des Wohnraums vor dem großen Glas (abends)
    const schein = P(6.8, -1.5, 0);
    const k = this._proj.k;
    this._schein = s('ellipse', { class: 'sz-glut-boden', cx: r1(schein[0]), cy: r1(schein[1]), rx: r1(4.4 * k), ry: r1(1.05 * k), fill: `url(#${id}-schein)` });
    g.append(this._schein);
    return g;
  }

  /** Glasfläche in einer Fassade (Süd: a = X, Ost: a = Y), mit Rahmen, Pfosten und Glut von innen. */
  _glas(g, seite, a0, a1, z0, z1, art, pfosten = []) {
    const { P3 } = this._proj;
    const { L } = HAUS;
    const Q = seite === 'sued' ? (a, z) => [a, 0, z] : (a, z) => [L, a, z];
    const ecken = P3([Q(a0, z0), Q(a1, z0), Q(a1, z1), Q(a0, z1)]);
    const pts = punkte(...ecken);
    const glut = s('polygon', { class: 'sz-glut', points: pts, fill: `url(#${this._id}-glut)` });
    const sturz = punkte(...P3([Q(a0, z1 - 0.16), Q(a1, z1 - 0.16), Q(a1, z1), Q(a0, z1)]));
    g.append(
      s('polygon', { class: `sz-glas sz-glas-${seite}`, points: pts, fill: `url(#${this._id}-glas)` }),
      glut,
      s('polygon', { class: 'sz-laibung', points: sturz }),
      s('path', { class: 'sz-pfosten-glas', d: pfosten.map((a) => linie(P3([Q(a, z0), Q(a, z1)]))).join('') || 'M0 0' }),
      s('polygon', { class: 'sz-rahmen', points: pts }),
    );
    this._fenster.push({ glut, art });
  }

  _bauePv() {
    const { P } = this._proj;
    const f = this._feld;
    const g = s('g', { class: 'sz-pv' });
    const module = [];
    const zellen = [];
    for (let r = 0; r < f.reihen; r++) {
      for (let c = 0; c < f.spalten; c++) {
        const ua = f.u0 + c * (f.mb + f.fuge);
        const ub = ua + f.mb;
        const wa = f.w0 + r * (f.mh + f.fuge);
        const wb = wa + f.mh;
        module.push(linie([P(...dachPunkt(ua, wa)), P(...dachPunkt(ub, wa)), P(...dachPunkt(ub, wb)), P(...dachPunkt(ua, wb))], true));
        // Zellraster: drei Spalten, sechs Reihen je Modul
        for (const t of [1 / 3, 2 / 3]) {
          const u = ua + (ub - ua) * t;
          zellen.push(linie([P(...dachPunkt(u, wa)), P(...dachPunkt(u, wb))]));
        }
        for (let k = 1; k < 6; k++) {
          const w = wa + (wb - wa) * (k / 6);
          zellen.push(linie([P(...dachPunkt(ua, w)), P(...dachPunkt(ub, w))]));
        }
      }
    }
    const umriss = punkte(P(...dachPunkt(f.u0, f.w0)), P(...dachPunkt(f.u1, f.w0)), P(...dachPunkt(f.u1, f.w1)), P(...dachPunkt(f.u0, f.w1)));
    const lu = P(...dachPunkt(f.u0, f.w0));
    const ro = P(...dachPunkt(f.u1, f.w1));
    this._pvEcken = { lu, ro };
    this._pvGlanz = s('polygon', { class: 'sz-pv-glanz', points: umriss, fill: `url(#${this._id}-glanz)` });
    this._pvLeuchten = s('path', { class: 'sz-pv-leuchten', d: zellen.join('') });
    this._pvFlaeche = s('polygon', { class: 'sz-pv-ertrag', points: umriss });
    g.append(
      s('polygon', { class: 'sz-pv-schatten', points: umriss }),
      s('path', { class: 'sz-pv-modul', d: module.join('') }),
      s('path', { class: 'sz-pv-zelle', d: zellen.join('') }),
      this._pvFlaeche,
      this._pvLeuchten,
      this._pvGlanz,
      s('path', { class: 'sz-pv-rahmen', d: module.join('') }),
    );
    return g;
  }

  _baueWallbox() {
    const { P } = this._proj;
    const g = s('g', { class: 'sz-wallbox' });
    const w = WALLBOX;
    g.append(...this._quader(w.x0, w.x1, -w.tiefe, 0, w.z0, w.z1, 'sz-geraet'));
    const led = P((w.x0 + w.x1) / 2, -w.tiefe - 0.005, w.z1 - 0.16);
    this._wallboxLed = s('circle', { class: 'sz-led sz-led-wallbox', cx: r1(led[0]), cy: r1(led[1]), r: r2(0.08 * this._proj.k) });
    g.append(this._wallboxLed);
    // Ladekabel: von der Wallbox im Bogen zum Ladeanschluss des Autos
    const von = P((w.x0 + w.x1) / 2, -w.tiefe, w.z0);
    const bis = P(AUTO.x + AUTO_LADEPORT[0], AUTO.y - 0.02, AUTO_LADEPORT[1]);
    const k = this._proj.k;
    this._kabel = kurve(von, [(von[0] + bis[0]) / 2 + 0.2 * k, Math.max(von[1], bis[1]) + 1.2 * k], bis, 14);
    g.append(s('path', { class: 'sz-kabel', d: linie(this._kabel) }));
    return g;
  }

  /** Wege der Lichtimpulse (Bildkoordinaten). Alle Leitungen treffen sich am Knoten an der Südostecke. */
  _bauePfade() {
    const { P, P3 } = this._proj;
    const { L, D, zv, zh } = HAUS;
    const a = ABSTAND;
    const knoten3 = [L + a, -a, BODEN];
    const pfade = { knoten: P(...knoten3) };
    // Dach → Knoten: Sammelleitung entlang der Traufe, dann die Hausecke hinab
    const f = this._feld;
    const traufe = 0.2;
    const ecke = [[L - 0.1, ...dachPunkt(L - 0.1, traufe, 0.02).slice(1)], [L + 0.1, -0.1, zv - 0.05], [L + 0.1, -0.1, BODEN], knoten3];
    pfade.dachRest = ecke;
    pfade.dach = { anzeige: linienzug(P3([dachPunkt(f.u0 + 0.3, traufe, 0.02), ...ecke])) };
    // Speicher: am Boden entlang der Ostwand, dann hinauf ins Gerät
    if (this._mitSpeicher) {
      const ym = (SPEICHER.y0 + SPEICHER.y1) / 2;
      pfade.speicher = { anzeige: linienzug(P3([knoten3, [L + a, ym, BODEN], [L + SPEICHER.tiefe + 0.02, ym, 0.22]])) };
    }
    // Netz: Ostwand entlang zur Nordostecke, die Ecke hinauf, Freileitung zum Mast am Horizont
    const oben = P(L + 0.1, D + 0.1, zh - 0.1);
    const arm = this._mastArm;
    const frei = kurve(oben, [(oben[0] + arm[0]) / 2 + 4, (oben[1] + arm[1]) / 2 + 9], arm, 16);
    this._freileitung = frei;
    pfade.netz = { anzeige: linienzug([...P3([knoten3, [L + a, D + a, BODEN], [L + 0.1, D + 0.1, BODEN], [L + 0.1, D + 0.1, zh - 0.1]]), ...frei.slice(1)]) };
    // Haus: an der Südwand entlang, hinauf ins große Glas
    pfade.haus = { anzeige: linienzug(P3([knoten3, [L - 0.2, -a, BODEN], [9.1, -a, BODEN], [9.1, -0.02, 0.24], [9.1, -0.02, 1.25]])) };
    // Wallbox: die ganze Südwand entlang, hinauf zur Wallbox, das Kabel hinab zum Auto
    if (this._mitWallbox) {
      const wx = (WALLBOX.x0 + WALLBOX.x1) / 2;
      pfade.wallbox = {
        anzeige: linienzug([...P3([knoten3, [wx, -a, BODEN], [wx, -WALLBOX.tiefe, BODEN + 0.1], [wx, -WALLBOX.tiefe, WALLBOX.z0]]), ...this._kabel.slice(1)]),
      };
    }
    return pfade;
  }

  /** Eigener Weg eines Lichtpunkts vom PV-Feld: die Modulspalte hinab, die Traufe entlang, die Ecke hinab. */
  _dachPfad() {
    const { P3 } = this._proj;
    const f = this._feld;
    const spalte = Math.floor(Math.random() * f.spalten);
    const u = f.u0 + spalte * (f.mb + f.fuge) + f.mb * (0.25 + Math.random() * 0.5);
    const w = f.w0 + 0.4 + Math.random() * (f.w1 - f.w0 - 0.8);
    return linienzug(P3([dachPunkt(u, w, 0.08), dachPunkt(u, 0.2, 0.02), ...this._pfade.dachRest]));
  }

  /** Punkte, auf die die Bezugslinien der Etiketten zeigen. */
  _bezugsziele() {
    const { P } = this._proj;
    const f = this._feld;
    const { L } = HAUS;
    const ziele = {
      // Solar: im zweiten Modul von links, oben im Feld (kurzer Weg vom Etikett links oben)
      solar: P(...dachPunkt(f.u0 + Math.min(1.5 * (f.mb + f.fuge), (f.u1 - f.u0) * 0.3), f.w0 + (f.w1 - f.w0) * 0.72, 0.08)),
      haus: P(5.3, -0.02, 1.45),
      netz: [MAST.x, MAST.y],
    };
    // Speicher und Wallbox: Ring neben dem Lichtband bzw. am Fuß des Geräts, damit Band und LED frei bleiben
    if (this._mitSpeicher) ziele.speicher = P(L + SPEICHER.tiefe, SPEICHER.y0 + 0.16, 1.35);
    if (this._mitWallbox) ziele.wallbox = P((WALLBOX.x0 + WALLBOX.x1) / 2, -WALLBOX.tiefe, WALLBOX.z0 + 0.04);
    return ziele;
  }

  // --------------------------------------------------------------------- HUD: Bezugslinien
  /** Führt die Bezugslinien von den Etiketten (gemessen) zu ihren Objekten: senkrecht aus dem Etikett,
      dann im 45°-Knick zum Ziel; liegt das Ziel weit seitlich, im Bogen waagrecht hinein. Rückt außerdem
      die Uhrzeiten der Sonnenbahn so, dass sie im Bild bleiben und die Netzleitung frei lassen. */
  _ordneHud() {
    if (!this._wurzel || !this._bezug) return;
    const r = this._wurzel.getBoundingClientRect();
    if (!(r.width > 0) || !(r.height > 0)) return;
    const m = Math.max(r.width / B, r.height / H);
    const ox = r.left + (r.width - B * m) / 2;
    const oy = r.top + (r.height - H * m) / 2;
    const senkrecht = [];             // senkrechte Stücke der Bezugslinien: [x, y oben, y unten]
    for (const [k, chip] of Object.entries(this._chips)) {
      const b = this._bezug[k];
      const ziel = this._ziele?.[k];
      if (!b) continue;
      if (chip.el.hidden || !ziel) { b.g.setAttribute('visibility', 'hidden'); continue; }
      const c = chip.el.getBoundingClientRect();
      if (!(c.width > 0)) { b.g.setAttribute('visibility', 'hidden'); continue; }
      const links = (c.left - ox) / m;
      const rechts = (c.right - ox) / m;
      const y0 = ((chip.lage === 'oben' ? c.bottom : c.top) - oy) / m;
      const x0 = klemme(ziel[0], links + 12, rechts - 12);
      const [zx, zy] = ziel;
      const dy = zy - y0;
      const dx = zx - x0;
      const sy = Math.sign(dy) || 1;
      const sx = Math.sign(dx) || 1;
      // oben: lange Wege senkrecht, dann waagrecht hinein (bleibt im Himmel am Rand); unten: kurzer 45°-Knick
      const knick = chip.lage === 'oben' ? Math.abs(dx) <= 24 : Math.abs(dx) <= Math.abs(dy) - 8;
      let d;
      let knie;
      if (Math.abs(dx) < 0.5) { d = linie([[x0, y0], ziel]); knie = zy; }
      else if (knick) { knie = zy - sy * Math.abs(dx); d = linie([[x0, y0], [x0, knie], ziel]); }
      else {
        const bogen = Math.min(6, Math.abs(dy) / 2, Math.abs(dx) / 2);
        knie = zy;
        d = `M${r1(x0)} ${r1(y0)}V${r1(zy - sy * bogen)}Q${r1(x0)} ${r1(zy)} ${r1(x0 + sx * bogen)} ${r1(zy)}H${r1(zx)}`;
      }
      senkrecht.push([x0, Math.min(y0, knie), Math.max(y0, knie)]);
      b.weg.setAttribute('d', d);
      for (const el of [b.ring, b.punkt]) { el.setAttribute('cx', r1(zx)); el.setAttribute('cy', r1(zy)); }
      b.g.setAttribute('visibility', 'visible');
    }
    // Uhrzeiten: mittig unter dem Ende der Bahn, aber im Bild, links der Netzleitung und neben
    // (nicht auf) einer senkrechten Bezugslinie
    for (const z of [this._zeitAuf, this._zeitUnter]) {
      if (z.el.hidden || !istZahl(z.x)) continue;
      const rz = z.el.getBoundingClientRect();
      const w = rz.width / m || 46;
      const hz = rz.height / m || 13;
      const oben = BAHN.grund + 4;
      let grenze = B - 6;
      for (const [px, py] of this._freileitung || []) {
        if (py > oben - 4 && py < oben + hz + 4) grenze = Math.min(grenze, px - 6);
      }
      let links = klemme(z.x - w / 2, 6, Math.max(6, grenze - w));
      for (const [sx, sy0, sy1] of senkrecht) {
        if (sy1 < oben || sy0 > oben + hz || sx < links - 4 || sx > links + w + 4) continue;
        links = sx < z.x ? sx + 5 : sx - 5 - w;
      }
      links = klemme(links, 6, Math.max(6, grenze - w));
      z.el.setAttribute('style', `left: ${r2((links / B) * 100)}%; top: ${r2((oben / H) * 100)}%`);
    }
  }

  // --------------------------------------------------------------------- Himmel & Licht
  _bahnFuer(jetzt) {
    const zeiten = sonnenzeiten(jetzt, this._breite, this._laenge);
    if (!zeiten.aufgang || !zeiten.untergang) return null;
    const schluessel = zeiten.mittag.getTime();
    if (this._bahn?.schluessel === schluessel) return this._bahn;
    const dauer = zeiten.untergang - zeiten.aufgang;
    const breite = BAHN.breiteMin + (BAHN.breiteMax - BAHN.breiteMin) * klemme((dauer / 3_600_000 - 8) / 8);
    const x0 = BAHN.mitte - breite / 2;
    const N = 48;
    const pts = [];
    for (let i = 0; i <= N; i++) {
      const t = new Date(zeiten.aufgang.getTime() + (i / N) * dauer);
      pts.push([x0 + (i / N) * breite, bahnY(sonnenstand(t, this._breite, this._laenge).hoehe)]);
    }
    this._bahn = { schluessel, zeiten, dauer, x0, x1: x0 + breite, breite, pts };
    return this._bahn;
  }

  _zeichneHimmel(jetzt) {
    if (!this._wurzel) return;
    const { _breite: br, _laenge: la } = this;
    const sonne = sonnenstand(jetzt, br, la);
    const hoehe = sonne.hoehe;
    const abend = stufe(150, 210, sonne.azimut);
    const dunkel = this._dunkelModus;
    const live = this._live;
    const kwp = Number(this._anlage.leistung_kwp);
    const wolken = live && !live.veraltet ? bewoelkungAus(n0(live.pv_kw), hoehe, sonne.azimut, kwp) : 0;
    const tag = stufe(-3, 10, hoehe);
    const nacht = 1 - stufe(-13, -5, hoehe);
    const pal = dunkel ? HIMMEL.dunkel : HIMMEL.hell;
    const abendFarben = auswerten(pal.abend, hoehe);
    let farben = auswerten(pal.morgen, hoehe).map((f, i) => mische(f, abendFarben[i], abend));
    if (wolken > 0) farben = farben.map((f, i) => mische(f, pal.grau[i], wolken * 0.65 * tag));
    const [oben, mitte, unten] = farben;

    // --- Sonnenbahn des Tages, Sonne darauf
    const bahn = this._bahnFuer(jetzt);
    let sonnenPunkt = null;
    if (bahn) {
      const anteil = (jetzt - bahn.zeiten.aufgang) / bahn.dauer;
      this._bahnGanz.setAttribute('d', linie(bahn.pts));
      if (anteil > 0 && anteil < 1) {
        sonnenPunkt = [bahn.x0 + anteil * bahn.breite, bahnY(hoehe)];
        const gelaufen = bahn.pts.filter(([x]) => x < sonnenPunkt[0]);
        this._bahnLauf.setAttribute('d', linie([...gelaufen, sonnenPunkt]));
      } else {
        this._bahnLauf.setAttribute('d', anteil >= 1 ? linie(bahn.pts) : 'M0 0');
      }
      this._bahnGruppe.setAttribute('style', `opacity: ${r2(0.42 + 0.58 * tag)}`);
      this._bahnGruppe.setAttribute('visibility', 'visible');
      this._setzeZeit(this._zeitAuf, bahn.x0, bahn.zeiten.aufgang);
      this._setzeZeit(this._zeitUnter, bahn.x1, bahn.zeiten.untergang);
    } else {
      this._bahnGruppe.setAttribute('visibility', 'hidden');
      this._zeitAuf.el.hidden = true;
      this._zeitUnter.el.hidden = true;
    }
    if (sonnenPunkt) {
      const sicht = stufe(-1.5, 1, hoehe) * (1 - wolken * 0.55);
      const tief = 1 - stufe(3, 22, hoehe);
      this._sonne.setAttribute('transform', `translate(${r1(sonnenPunkt[0])} ${r1(sonnenPunkt[1])}) scale(${r2(1 + 0.25 * tief)})`);
      this._sonne.setAttribute('style', `opacity: ${r2(sicht)}; --sz-tief: ${r2(tief)}`);
      this._sonne.setAttribute('visibility', sicht > 0.01 ? 'visible' : 'hidden');
    } else {
      this._sonne.setAttribute('visibility', 'hidden');
    }

    // --- Mond (echte Phase, auf seinem eigenen Lauf), nachts deutlich, am Tag blass
    const mb = mondBogen(jetzt, br, la);
    if (mb && mb.hoehe > 0.5) {
      const phase = mondphase(jetzt);
      const x = BAHN.mitte - 150 + klemme(mb.anteil) * 300;
      const y = bahnY(mb.hoehe);
      const amTag = tag * (1 - stufe(0.2, 0.5, phase.anteil));
      // knapp über dem Horizont verschwindet er hinter den Bergen; am Tag erst, wenn er hoch steht
      const hoch = stufe(3, 8, mb.hoehe) * (1 - tag) + stufe(16, 24, mb.hoehe) * tag;
      const sicht = (0.35 + 0.65 * (1 - tag)) * (1 - amTag) * (1 - wolken * 0.8) * hoch;
      this._zeichneMond(phase);
      this._mond.setAttribute('transform', `translate(${r1(x)} ${r1(y)})`);
      this._mond.setAttribute('style', `opacity: ${r2(sicht)}`);
      this._mond.setAttribute('visibility', sicht > 0.02 ? 'visible' : 'hidden');
    } else {
      this._mond.setAttribute('visibility', 'hidden');
    }

    // --- Himmel als CSS-Verlauf: Grundverlauf, Schein am Horizont (Dämmerung), Licht um die Sonne
    const schichten = [];
    const daemmerung = stufe(-10, -1, hoehe) * (1 - stufe(3, 14, hoehe)) * (1 - wolken * 0.7);
    if (daemmerung > 0.01 && bahn) {
      const x = abend > 0.5 ? bahn.x1 : bahn.x0;
      const f = dunkel ? rgb(abend > 0.5 ? '#B4693A' : '#A0605A') : rgb(abend > 0.5 ? '#F1C29A' : '#EFC3B4');
      schichten.push(`radial-gradient(ellipse 62% 16% at ${r1((x / B) * 100)}% ${r1((HORIZONT / H) * 100)}%, ${text(f, (dunkel ? 0.34 : 0.4) * daemmerung)} 0%, ${text(f, 0)} 100%)`);
    }
    if (sonnenPunkt && hoehe > -1) {
      const f = dunkel ? rgb('#F2D2A0') : rgb('#FFF6E4');
      const a = (dunkel ? 0.1 : 0.55) * stufe(-1, 4, hoehe) * (1 - wolken * 0.7);
      schichten.push(`radial-gradient(circle at ${r1((sonnenPunkt[0] / B) * 100)}% ${r1((sonnenPunkt[1] / H) * 100)}%, ${text(f, a)} 0%, ${text(f, 0)} 26%)`);
    }
    const hz = r1((HORIZONT / H) * 100);
    schichten.push(`linear-gradient(180deg, ${text(oben)} 0%, ${text(mitte)} 30%, ${text(unten)} ${hz}%, ${text(unten)} 100%)`);
    this._himmel.setAttribute('style', `background-image: ${schichten.join(', ')}`);

    // --- Licht auf dem Modell: Lambert je Fläche aus dem echten Sonnenstand (dezent)
    const sx = Math.sin(sonne.azimut * RAD) * Math.cos(hoehe * RAD);
    const sy = Math.cos(sonne.azimut * RAD) * Math.cos(hoehe * RAD);
    const sz = Math.sin(hoehe * RAD);
    const licht = tag * (1 - wolken * 0.6);
    const lamSued = Math.max(0, -sy) * licht;
    const lamOst = Math.max(0, sx) * licht;
    const lamDach = Math.max(0, -sy * Math.sin(HAUS.neigung) + sz * Math.cos(HAUS.neigung)) * licht;
    const dunkelheit = 1 - stufe(-6, 3, hoehe);
    const boden = pal.boden;
    const vars = [
      `--sz-horizont: ${text(unten)}`,
      `--sz-boden-fern: ${text(mische(unten, boden, 0.45))}`,
      `--sz-boden-nah: ${text(boden)}`,
      `--sz-licht-sued: ${r2(lamSued)}`,
      `--sz-licht-ost: ${r2(lamOst)}`,
      `--sz-licht-dach: ${r2(lamDach)}`,
      `--sz-sterne: ${dunkel ? r2(nacht * (1 - wolken)) : 0}`,
      `--sz-dunkelheit: ${r2(dunkelheit)}`,
    ];
    this._wurzel.setAttribute('style', vars.join('; '));
    this._sonnenHoehe = hoehe;
    this._dunkelheit = dunkelheit;
    this._bewoelkung = wolken;

    // Spiegelung auf dem PV-Feld: wandert mit dem Azimut von links (Morgen) nach rechts (Abend)
    if (this._pvEcken) {
      const { lu, ro } = this._pvEcken;
      const lage = klemme((sonne.azimut - 95) / 170);
      const breite = ro[0] - lu[0];
      const x = lu[0] + breite * (lage - 0.5) * 1.3;
      const v = this._glanzVerlauf;
      v.setAttribute('x1', r1(x));
      v.setAttribute('y1', r1(lu[1] + 8));
      v.setAttribute('x2', r1(x + breite * 0.95));
      v.setAttribute('y2', r1(ro[1] - 8));
      this._pvGlanz.setAttribute('style', `opacity: ${r2(stufe(-1, 12, hoehe) * (1 - wolken * 0.75))}`);
    }
    this._setzeGlut();
    this._ordneHud();
  }

  _setzeZeit(z, x, datum) {
    z.zeit.textContent = uhrzeit(datum);
    z.el.hidden = false;
    z.x = x;                         // genaue Lage setzt _ordneHud (misst die Breite); bis dahin geschätzt
    if (!z.el.style.left) z.el.setAttribute('style', `left: ${r2(((x - 22) / B) * 100)}%; top: ${r2(((BAHN.grund + 4) / H) * 100)}%`);
  }

  _zeichneMond({ phase, anteil }) {
    const schluessel = Math.round(phase * 200);
    if (this._mondSchluessel === schluessel) return;
    this._mondSchluessel = schluessel;
    const r = 5.2;
    const rx = r2(Math.abs(Math.cos(phase * 2 * Math.PI)) * r);
    const zunehmend = phase < 0.5;
    const sichel = anteil < 0.5;
    // beleuchtete Hälfte (rechts bei zunehmendem Mond) plus Schattengrenze als Halbellipse
    const rand = zunehmend ? `A${r} ${r} 0 0 1 0 ${r}` : `A${r} ${r} 0 0 0 0 ${r}`;
    const grenze = zunehmend ? (sichel ? 0 : 1) : (sichel ? 1 : 0);
    const d = `M0 ${-r}${rand}A${rx} ${r} 0 0 ${grenze} 0 ${-r}Z`;
    this._mond.replaceChildren(
      s('circle', { class: 'sz-mond-schein', r: 15, fill: `url(#${this._id}-mond)`, style: `opacity: ${r2(0.35 + 0.65 * anteil)}` }),
      s('circle', { class: 'sz-mond-scheibe', r }),
      s('path', { class: 'sz-mond-hell', d }),
      s('circle', { class: 'sz-mond-rand', r }));
  }

  /** Fenster leuchten abends warm, je mehr das Haus braucht, desto mehr und heller. */
  _setzeGlut() {
    const l = this._live;
    const last = l ? klemme(Math.log1p(n0(l.haus_kw) / 0.25) / Math.log1p(3 / 0.25)) : 0.3;
    const d = this._dunkelheit ?? 0;
    const glut = d * (0.2 + 0.8 * last);
    for (const { glut: el, art } of this._fenster || []) {
      const anteil = art === 'eg' ? 1 : art === 'og' ? stufe(0.25, 0.7, last) : stufe(0.1, 0.45, last);
      el.setAttribute('style', `opacity: ${r2(glut * anteil)}`);
    }
    this._schein?.setAttribute('style', `opacity: ${r2(glut * 0.9)}`);
  }

  // --------------------------------------------------------------------- Flüsse
  _setzeFluesse() {
    const l = this._live;
    const teile = l ? aufteilen(l) : null;
    for (const k of STROEME) {
      const pfad = this._pfade[LEITUNG[k]];
      let st = this._stroeme[k];
      if (!pfad) { delete this._stroeme[k]; continue; }
      if (!st) {
        st = { name: k, ziel: 0, ist: 0, sicht: 0, mix: [['solar', 1]], teile: [], akku: Math.random() };
        this._stroeme[k] = st;
      }
      const t = teile?.[k];
      st.ziel = t && t.kw >= AN ? t.kw : 0;
      if (t?.mix?.length) st.mix = t.mix;
      st.rueck = k === 'speicherEntladen' || k === 'bezug';
      if (!this._aktiv || this._reduziert) {
        st.ist = st.ziel;
        st.sicht = st.ziel > 0 ? 1 : 0;
      }
    }
    // Laden/Entladen bzw. Einspeisen/Bezug teilen sich eine Leitung: angezeigt wird der aktive Fluss
    const aktivAuf = (k) => !!l && (this._stroeme[k]?.ziel || 0) > 0;
    const zeigen = {
      dach: aktivAuf('dach'),
      speicherLaden: aktivAuf('speicherLaden'),
      speicherEntladen: aktivAuf('speicherEntladen') && !aktivAuf('speicherLaden'),
      einspeisen: aktivAuf('einspeisen'),
      bezug: aktivAuf('bezug') && !aktivAuf('einspeisen'),
      wallbox: aktivAuf('wallbox'),
      haus: aktivAuf('haus'),
    };
    const statisch = this._reduziert || !this._aktiv;
    for (const [k, lt] of Object.entries(this._linien)) {
      const st = this._stroeme[k];
      const an = !!zeigen[k];
      const name = hauptfarbe(st?.mix || [['solar', 1]]);
      const f = staerke(st?.ziel || 0);
      const farbe = `var(--${name}, ${ERSATZ[name]})`;
      lt.linie.classList.toggle('an', an);
      const stil = [`--sz-farbe: ${farbe}`, `--sz-breite: ${r2(1 + 1.3 * f)}px`, `--sz-staerke: ${r2(f)}`];
      // Ohne Bewegung: Verlauf von blass (Quelle) zu kräftig (Ziel) und Pfeile in Flussrichtung
      const zug = this._pfade[LEITUNG[k]].anzeige;
      const [von, bis] = st?.rueck ? [zug.ende, zug.start] : [zug.start, zug.ende];
      const v = this._flussVerlauf[k];
      v.setAttribute('x1', r1(von[0])); v.setAttribute('y1', r1(von[1]));
      v.setAttribute('x2', r1(bis[0])); v.setAttribute('y2', r1(bis[1]));
      for (const st0 of v.children) st0.setAttribute('style', `stop-color: ${farbe}`);
      if (an && statisch) stil.push(`stroke: url(#${this._id}-fluss-${k})`);
      lt.linie.setAttribute('style', stil.join('; '));
      const anteile = zug.laenge < 60 ? [0.55] : zug.laenge < 130 ? [0.35, 0.72] : [0.25, 0.52, 0.8];
      lt.pfeile.forEach((pf, i) => {
        if (!an || !statisch || i >= anteile.length) { pf.setAttribute('visibility', 'hidden'); return; }
        const s0 = zug.laenge * (st.rueck ? 1 - anteile[i] : anteile[i]);
        const a = zug.punkt(Math.max(0, s0 - 1.5), [0, 0]);
        const b = zug.punkt(Math.min(zug.laenge, s0 + 1.5), [0, 0]);
        let winkel = (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
        if (st.rueck) winkel += 180;
        const m = zug.punkt(s0, [0, 0]);
        pf.setAttribute('transform', `translate(${r1(m[0])} ${r1(m[1])}) rotate(${r1(winkel)})`);
        pf.setAttribute('style', `--sz-farbe: ${farbe}`);
        pf.setAttribute('visibility', 'visible');
      });
    }
    const irgendwas = Object.values(zeigen).some(Boolean);
    this._knoten?.classList.toggle('an', irgendwas);
    this._netzpunkt?.classList.toggle('an', zeigen.einspeisen || zeigen.bezug);
    if (!this._aktiv) this._leereCanvas();
    // Beim ersten Mal nicht leer anfangen: Fluss vorlaufen lassen
    if (this._aktiv && !this._reduziert && !this._vorgelaufen) {
      this._vorgelaufen = true;
      for (const st of Object.values(this._stroeme)) { st.ist = st.ziel; st.sicht = st.ziel > 0 ? 1 : 0; }
      for (let i = 0; i < 150; i++) this._bewege(1 / 30);
    }
    if (!this._aktiv) this._vorgelaufen = false;
  }

  /** Zustand der Geräte: Statuslichter, Ladestand im Lichtband, Ladelicht am Auto, PV-Feld. */
  _setzeGeraete() {
    const { P3 } = this._proj;
    const l = this._live;
    const pv = l ? n0(l.pv_kw) : 0;
    this._wrLed?.classList.toggle('an', !!l && pv >= AN);
    const wb = l ? n0(l.wallbox_kw) : 0;
    this._laedtAuto = !!l && wb >= AN;
    this._wallboxLed?.classList.toggle('an', this._laedtAuto);
    this._autoLade?.classList.toggle('an', this._laedtAuto);
    this._ladeport?.classList.toggle('an', this._laedtAuto);
    // Speicher: Lichtband bis zum Ladestand
    const soc = l && istZahl(l.speicher_soc) ? klemme(l.speicher_soc / 100) : null;
    this._soc = soc ?? 0;
    this._speicherTun = !l ? 0 : n0(l.speicher_laden_kw) >= AN ? 1 : n0(l.speicher_entladen_kw) >= AN ? -1 : 0;
    if (this._speicherBand && this._band) {
      const b = this._band;
      const z = b.z0 + (b.z1 - b.z0) * (soc ?? 0);
      this._speicherBand.setAttribute('points', punkte(...P3([[b.x, b.y0, b.z0], [b.x, b.y1, b.z0], [b.x, b.y1, z], [b.x, b.y0, z]])));
      this._speicherBand.classList.toggle('leer', soc === null);
    }
    // PV-Feld: Zellraster leuchtet mit der Leistung (Anteil an ca. 75 % der Nennleistung)
    const kwp = Number(this._anlage.leistung_kwp) || 9.9;
    const ertrag = l && !l.veraltet ? klemme(pv / (kwp * 0.75)) : 0;
    const f = ertrag > 0.005 ? 0.15 + 0.85 * ertrag : 0;
    this._pvLeuchten?.setAttribute('style', `opacity: ${r2(f)}`);
    this._pvFlaeche?.setAttribute('style', `opacity: ${r2(f)}`);
    this._setzeGlut();
  }

  // --------------------------------------------------------------------- Werte
  _setzeWerte() {
    const l = this._live;
    const c = this._chips;
    const leer = !l;
    const pv = l ? n0(l.pv_kw) : NaN;
    const haus = l ? n0(l.haus_kw) : NaN;
    const bezug = l ? n0(l.netz_bezug_kw) : 0;
    const einsp = l ? n0(l.netz_einspeisung_kw) : 0;
    const laden = l ? n0(l.speicher_laden_kw) : 0;
    const entladen = l ? n0(l.speicher_entladen_kw) : 0;
    const wb = l ? n0(l.wallbox_kw) : NaN;
    const soc = l && istZahl(l.speicher_soc) ? klemme(l.speicher_soc, 0, 100) : NaN;

    c.netz.unter.textContent = leer ? '' : einsp >= AN ? 'Einspeisung' : bezug >= AN ? 'Bezug' : '';
    const netz = leer ? NaN : einsp >= AN ? einsp : bezug >= AN ? bezug : 0;
    c.wallbox.el.hidden = !this._mitWallbox;
    c.wallbox.unter.textContent = !leer && wb >= AN ? 'Auto lädt' : '';
    c.speicher.el.hidden = !this._mitSpeicher;
    c.speicher.unter.textContent = leer || !this._mitSpeicher ? ''
      : laden >= AN ? `lädt ${kwText(laden)}` : entladen >= AN ? `liefert ${kwText(entladen)}` : 'in Ruhe';

    this._zielWert('solar', pv, false);
    this._zielWert('haus', haus, false);
    this._zielWert('netz', netz, false);
    this._zielWert('wallbox', this._mitWallbox ? wb : NaN, false);
    this._zielWert('speicher', this._mitSpeicher ? soc : NaN, true);

    for (const k of ['solar', 'haus', 'netz', 'wallbox']) c[k].el.classList.toggle('ist-null', !leer && !(c[k].ziel >= AN));
    c.speicher.el.classList.toggle('ist-null', false);

    // Veraltet: Stand-Hinweis
    const veraltet = !!l?.veraltet;
    this._stand.hidden = !veraltet;
    if (veraltet) this._stand.querySelector('.sz-stand-text').textContent = `Stand ${uhrzeit(l.zeitpunkt) || '–'}`;
    this._starteZaehlen();
    this._ordneHud();
  }

  _zielWert(k, wert, istProzent) {
    const chip = this._chips[k];
    chip.prozent = istProzent;
    const neu = istZahl(wert) ? wert : NaN;
    if (Number.isNaN(neu)) {
      chip.ziel = NaN; chip.wert = NaN; chip.von = NaN;
      this._schreibeZahl(chip, NaN);
      return;
    }
    chip.von = istZahl(chip.wert) ? chip.wert : 0;
    chip.ziel = neu;
  }

  _starteZaehlen() {
    const sofort = this._reduziert || !this._aktiv || this._sichtbar === false || document.visibilityState !== 'visible';
    let offen = false;
    for (const chip of Object.values(this._chips)) {
      if (!istZahl(chip.ziel)) continue;
      if (sofort || Math.abs(chip.ziel - chip.von) < 0.005) {
        chip.wert = chip.ziel;
        this._schreibeZahl(chip, chip.ziel);
      } else offen = true;
    }
    this._zaehlen = offen ? performance.now() : null;
  }

  _zaehleWeiter(jetzt) {
    if (this._zaehlen === null) return;
    const t = klemme((jetzt - this._zaehlen) / ZAEHLEN_MS);
    const e = 1 - (1 - t) ** 3;
    for (const chip of Object.values(this._chips)) {
      if (!istZahl(chip.ziel)) continue;
      chip.wert = chip.von + (chip.ziel - chip.von) * e;
      this._schreibeZahl(chip, chip.wert);
    }
    if (t >= 1) this._zaehlen = null;
  }

  _schreibeZahl(chip, wert) {
    let t;
    if (!istZahl(wert)) t = '–';
    else if (chip.prozent) t = zahl(Math.round(wert), 0);
    else t = wert < AN ? '0' : zahl(wert, wert < 9.95 ? 1 : 0);
    if (t !== chip.text) { chip.text = t; chip.zahl.textContent = t; }
  }

  _satz() {
    const l = this._live;
    if (!l) return 'Live-Bild Ihrer Anlage, gerade ohne aktuelle Werte.';
    const teile = [];
    const pv = n0(l.pv_kw);
    teile.push(pv >= AN ? `Ihre Anlage erzeugt ${kwText(pv)}` : 'Ihre Anlage erzeugt gerade keinen Strom');
    const haus = n0(l.haus_kw);
    teile.push(haus >= AN ? `Ihr Haus braucht ${kwText(haus)}` : 'Ihr Haus braucht gerade kaum Strom');
    const einsp = n0(l.netz_einspeisung_kw);
    const bezug = n0(l.netz_bezug_kw);
    if (einsp >= AN) teile.push(`${kwText(einsp)} gehen ins Netz`);
    else if (bezug >= AN) teile.push(`${kwText(bezug)} kommen aus dem Netz`);
    if (this._mitSpeicher) {
      const laden = n0(l.speicher_laden_kw);
      const entladen = n0(l.speicher_entladen_kw);
      const tun = laden >= AN ? `lädt mit ${kwText(laden)}` : entladen >= AN ? `liefert ${kwText(entladen)}` : '';
      if (istZahl(l.speicher_soc)) {
        teile.push(`der Speicher ist zu ${prozent(klemme(l.speicher_soc, 0, 100))} voll${tun ? ` und ${tun}` : ''}`);
      } else {
        teile.push(tun ? `der Speicher ${tun}` : 'der Ladestand des Speichers ist gerade unbekannt');
      }
    }
    if (this._mitWallbox) {
      const wb = n0(l.wallbox_kw);
      teile.push(wb >= AN ? `das Auto lädt mit ${kwText(wb)}` : 'das Auto lädt gerade nicht');
    }
    const satz = teile.join(', ');
    const vorne = l.veraltet ? `Letzter Stand ${uhrzeit(l.zeitpunkt) || 'unbekannt'}: ` : '';
    return `${vorne}${satz.charAt(0).toUpperCase()}${satz.slice(1)}.`;
  }

  // --------------------------------------------------------------------- Animation
  /** Im Bild: im Viewport, Seite im Vordergrund und nicht von einem Vollbild-Dialog verdeckt (inert). */
  _imBild() {
    return this._sichtbar === true && document.visibilityState === 'visible' && !this._c.closest('[inert]');
  }

  _pruefeSchleife() {
    if (!this._wurzel) return;
    const sichtbar = this._imBild();
    const soll = sichtbar && !this._reduziert && (this._aktiv || this._zaehlen !== null);
    if (soll && !this._raf) {
      this._letzte = 0;
      // wird die Szene erst jetzt sichtbar, zählen die Werte sichtbar hoch
      if (this._zaehlen !== null) this._zaehlen = performance.now();
      this._raf = requestAnimationFrame(this._schritt);
    } else if (!soll && this._raf) {
      cancelAnimationFrame(this._raf);
      this._raf = 0;
    }
    const unsichtbar = this._sichtbar === false || document.visibilityState !== 'visible';
    if (!soll && this._zaehlen !== null && (unsichtbar || this._reduziert || !this._aktiv)) {
      // ohne Bewegung oder unsichtbar: Zahlen gleich auf den Zielwert
      this._zaehleWeiter(Infinity);
    }
    if (this._reduziert || !this._aktiv) this._leereCanvas();
  }

  _schritt(jetzt) {
    this._raf = 0;
    if (!this._wurzel) return;
    const dt = this._letzte ? Math.min(0.05, (jetzt - this._letzte) / 1000) : 1 / 60;
    this._letzte = jetzt;
    this._zeit += dt;
    this._zaehleWeiter(jetzt);
    if (this._aktiv && !this._reduziert) {
      this._bewege(dt);
      this._zeichne();
    }
    if (this._imBild() && !this._reduziert && (this._aktiv || this._zaehlen !== null)) {
      this._raf = requestAnimationFrame(this._schritt);
    }
  }

  _bewege(dt) {
    const glaetten = 1 - Math.exp(-dt / 0.7);
    for (const st of Object.values(this._stroeme)) {
      st.ist += (st.ziel - st.ist) * glaetten;
      st.sicht += ((st.ziel > 0 ? 1 : 0) - st.sicht) * (1 - Math.exp(-dt / 0.45));
      const pfad = this._pfade[LEITUNG[st.name]];
      const f = staerke(st.ist);
      if (st.ziel > 0) {
        const dach = st.name === 'dach';
        st.akku += (tempo(f) / abstand(f)) * (dach ? 1.7 : 1) * dt;
        while (st.akku >= 1) {
          st.akku -= 1;
          st.teile.push({
            s: 0,
            v: tempo(f) * (0.94 + Math.random() * 0.12),
            zug: dach ? this._dachPfad() : pfad.anzeige,
            farbe: this._waehleFarbe(st.mix),
            rueck: !!st.rueck,
          });
        }
      }
      let schreib = 0;
      for (let i = 0; i < st.teile.length; i++) {
        const t = st.teile[i];
        t.s += t.v * dt;
        if (t.s < t.zug.laenge) st.teile[schreib++] = t;
      }
      st.teile.length = schreib;
      if (st.teile.length > 60) st.teile.splice(0, st.teile.length - 60);
    }
  }

  _waehleFarbe(mix) {
    let summe = 0;
    for (const [, w] of mix) summe += w;
    let r = Math.random() * summe;
    for (const [f, w] of mix) { r -= w; if (r <= 0) return f; }
    return mix[mix.length - 1]?.[0] || 'solar';
  }

  _passeCanvasAn() {
    if (!this._wurzel) return;
    const rect = this._wurzel.getBoundingClientRect();
    const dpr = Math.min(DPR_MAX, window.devicePixelRatio || 1);
    const b = Math.max(1, Math.round(rect.width * dpr));
    const hh = Math.max(1, Math.round(rect.height * dpr));
    if (b === this._groesse.b && hh === this._groesse.h) return;
    this._groesse = { b, h: hh, dpr };
    this._canvas.width = b;
    this._canvas.height = hh;
  }

  _leereCanvas() {
    const { b, h: hh } = this._groesse;
    if (b && hh) {
      this._ctx.setTransform(1, 0, 0, 1, 0, 0);
      this._ctx.clearRect(0, 0, b, hh);
    }
  }

  _farbeVon(name) {
    let f = this._tokens.get(name);
    if (!f) {
      f = leseFarbe(getComputedStyle(this._wurzel).getPropertyValue(`--${name}`)) || rgb(ERSATZ[name]);
      this._tokens.set(name, f);
    }
    return f;
  }

  /** Vorgerenderter Lichtkopf je Farbe: dunkel als Glühen (additiv), hell als satter Punkt mit Hof. */
  _sprite(name) {
    let sp = this._sprites.get(name);
    if (sp) return sp;
    const groesse = 64;
    const cv = document.createElement('canvas');
    cv.width = groesse;
    cv.height = groesse;
    const x = cv.getContext('2d');
    const f = this._farbeVon(name);
    const m = groesse / 2;
    const g = x.createRadialGradient(m, m, 0, m, m, m);
    if (this._dunkelModus) {
      g.addColorStop(0, text(mische(f, [255, 255, 255], 0.85)));
      g.addColorStop(0.12, text(mische(f, [255, 255, 255], 0.45)));
      g.addColorStop(0.28, text(f, 0.7));
      g.addColorStop(0.55, text(f, 0.16));
      g.addColorStop(1, text(f, 0));
    } else {
      g.addColorStop(0, text(mische(f, [255, 255, 255], 0.55)));
      g.addColorStop(0.16, text(f));
      g.addColorStop(0.3, text(f, 0.55));
      g.addColorStop(0.6, text(f, 0.1));
      g.addColorStop(1, text(f, 0));
    }
    x.fillStyle = g;
    x.fillRect(0, 0, groesse, groesse);
    sp = { bild: cv, farbe: text(f), farbeHell: text(mische(f, [255, 255, 255], this._dunkelModus ? 0.25 : 0)) };
    this._sprites.set(name, sp);
    return sp;
  }

  _zeichne() {
    const ctx = this._ctx;
    const { b, h: hh } = this._groesse;
    if (!b || !hh) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, b, hh);
    const m = Math.max(b / B, hh / H);
    ctx.setTransform(m, 0, 0, m, (b - B * m) / 2, (hh - H * m) / 2);
    ctx.globalCompositeOperation = this._dunkelModus ? 'lighter' : 'source-over';
    ctx.lineCap = 'butt';
    ctx.lineJoin = 'round';
    this._zeichneGeraeteLicht(ctx);
    const p = this._tmp;
    const q = this._tmp2;
    for (const st of Object.values(this._stroeme)) {
      if (!st.teile.length) continue;
      const f = staerke(st.ist);
      const breite = 0.9 + 1.5 * f;
      const schweif = 12 + 24 * f;
      const hell = (0.6 + 0.4 * f) * st.sicht;
      const kopf = (1.5 + 1.2 * f) * 3.4;
      const n = 9;
      const schritt = schweif / n;
      for (const t of st.teile) {
        const L = t.zug.laenge;
        const a = hell * Math.min(1, t.s / 8) * Math.min(1, (L - t.s) / 12);
        if (a < 0.02) continue;
        const sp = this._sprite(t.farbe);
        // Schweif in kurzen Abschnitten, nach hinten dünner und blasser
        ctx.strokeStyle = sp.farbeHell;
        t.zug.punkt(t.rueck ? L - t.s : t.s, p);
        for (let i = 1; i <= n; i++) {
          const sn = t.s - i * schritt;
          if (sn < 0) break;
          t.zug.punkt(t.rueck ? L - sn : sn, q);
          const k = 1 - (i - 0.5) / n;
          ctx.globalAlpha = a * k * k * 0.85;
          ctx.lineWidth = breite * (0.3 + 0.7 * k);
          ctx.beginPath();
          ctx.moveTo(p[0], p[1]);
          ctx.lineTo(q[0], q[1]);
          ctx.stroke();
          p[0] = q[0];
          p[1] = q[1];
        }
        t.zug.punkt(t.rueck ? L - t.s : t.s, p);
        ctx.globalAlpha = a;
        ctx.drawImage(sp.bild, p[0] - kopf, p[1] - kopf, kopf * 2, kopf * 2);
      }
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
  }

  /** Ruhiges Atmen der Statuslichter und ein Schimmer im Lichtband des Speichers. */
  _zeichneGeraeteLicht(ctx) {
    const { P } = this._proj;
    const atem = 0.5 + 0.5 * Math.sin((this._zeit * 2 * Math.PI) / 2.8);
    if (this._laedtAuto && this._wallboxLed) {
      const x = Number(this._wallboxLed.getAttribute('cx'));
      const y = Number(this._wallboxLed.getAttribute('cy'));
      const r = 6 + 2 * atem;
      ctx.globalAlpha = 0.35 + 0.35 * atem;
      ctx.drawImage(this._sprite('wallbox').bild, x - r, y - r, r * 2, r * 2);
    }
    if (this._speicherTun && this._band && this._soc > 0.03) {
      const b = this._band;
      const periode = 2.4;
      let t = (this._zeit % periode) / periode;
      if (this._speicherTun < 0) t = 1 - t;
      const z = b.z0 + (b.z1 - b.z0) * this._soc * t;
      const [x, y] = P(b.x, (b.y0 + b.y1) / 2, z);
      const r = 4.2;
      ctx.globalAlpha = 0.55 * Math.sin(Math.PI * t);
      ctx.drawImage(this._sprite('speicher').bild, x - r, y - r, r * 2, r * 2);
    }
    ctx.globalAlpha = 1;
  }

  _neuZeichnen() {
    if (!this._wurzel) return;
    this.aktualisiere(this._live, { jetzt: new Date(Date.now() + this._versatz) });
  }
}
