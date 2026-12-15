/* Live-Szene der FIX PV Energie-App: das eigene Haus im Rheintal, lebendig.

   Idee: Ein Vorarlberger Holzhaus mit PV-Dach unter dem echten Himmel des Standorts. Die Sonne
   läuft auf ihrem Tagesbogen (links Aufgang, rechts Untergang; im Sommer hoch, im Winter flach),
   nachts stehen Sterne und der Mond in seiner echten Phase am Himmel, die Berge glühen bei
   Sonnenauf- und -untergang. Energie fließt als leuchtende Lichtpunkte in der Farbe ihrer Quelle
   (Sonne grün, Netz magenta, Speicher türkis): vom Dach zum Wechselrichter, von dort in Speicher,
   Netz und Auto – oder zurück.

   Technik: Bild als SVG (ändert sich nur bei neuen Werten), Himmel als CSS-Verlauf, Sterne und
   Wolken als eigene Ebenen mit transform/opacity-Animationen (Compositor). Die Lichtpunkte zeichnet
   ein einziges Canvas über dem SVG in einer requestAnimationFrame-Schleife, die nur läuft, solange
   die Szene sichtbar ist, Werte aktuell sind und keine reduzierte Bewegung gewünscht ist.
   Warum so: Die Illustration bleibt als SVG auf jedem Bildschirm scharf und wird über CSS-Variablen
   neu „beleuchtet“, ohne neu zu entstehen. Hundert bewegte SVG-Knoten kosteten dagegen in jedem Bild
   Stil- und Zeichenarbeit im Hauptthread; im Canvas sind es nur vorgerenderte Leuchtpunkte
   (drawImage), Pfade mit Bogenlängen-Tabelle und höchstens doppelte Pixeldichte.
   Schnittstelle: VERTRAG-WOW.md (LiveSzene). CSP: keine <style>-Elemente, keine Inline-Skripte;
   Farben und Positionen über Stil-Attribute bzw. CSS-Variablen. */

import { s, h, zahl, kw as kwText, prozent, uhrzeit, reduzierteBewegung } from './format.js';
import { sonnenstand, sonnenzeiten, mondstand, mondphase } from './sonne.js';

// ======================================================================= Einstellungen
const B = 400;                       // Breite des Bildes (viewBox)
const H = 500;                       // Höhe des Bildes
const AN = 0.05;                     // ab hier gilt ein Fluss als aktiv (kW), wie in app.js
const STANDORT = { breite: 47.27, laenge: 9.64 };   // Rankweil, wenn die Anlage keine Koordinaten hat
const HORIZONT = 290;                // Talboden hinter dem Haus
// Tagesbogen von Sonne und Mond: Sie steigen über den Grat der Berge (wie im Tal erlebt),
// der Schein in der Dämmerung sitzt tiefer am Horizont.
const BOGEN = { links: 30, rechts: 370, grat: 230, horizont: 292 };
const ZAEHLEN_MS = 900;              // Dauer des Hochzählens neuer Werte
const DPR_MAX = 2;                   // Canvas höchstens in doppelter Auflösung (Akku, Füllrate)

let instanzZaehler = 0;

// ======================================================================= Geometrie (Schrägbild)
// Vorderfront in wahrer Größe, Tiefe nach rechts oben (Kavalierperspektive, verkürzt).
const G = (() => {
  const x0 = 134, x1 = 280, fuss = 392, traufe = 322;
  const tx = 50, ty = 29;                       // Versatz der Rückseite
  const first = 40;                             // Firsthöhe über der Traufe
  const ue = 7;                                 // Dachüberstand
  const lSeite = Math.hypot(tx, ty);            // Länge der Giebelwand im Bild
  const seite = (a, z) => [x1 + (a / lSeite) * tx, fuss - (a / lSeite) * ty - z];
  const giebel = [x1 + tx / 2, traufe - ty / 2 - first];
  const dachL = x0 - ue;
  const dachR = x1 + ue;
  const dachY = traufe + 3;
  const rdx = tx / 2;
  const rdy = giebel[1] - 2 - dachY;
  const dach = (u, w) => [dachL + u + w * rdx, dachY + w * rdy];   // u: px entlang der Traufe, w: 0..1 zum First
  const dachBreite = dachR - dachL;
  const wr = { x: x1 - 21, y: traufe + 33, b: 17, h: 23 };          // Wechselrichter (Knoten aller Flüsse)
  return {
    x0, x1, fuss, traufe, tx, ty, first, ue, lSeite, seite, giebel, dachL, dachR, dachY, rdx, rdy, dach, dachBreite, wr,
    sockel: 6,
    matrixSeite: `matrix(${(tx / lSeite).toFixed(4)} ${(-ty / lSeite).toFixed(4)} 0 1 ${x1} ${fuss})`,
    speicher: { a0: 20, a1: 36, z1: 50 },        // Speicher an der Giebelwand (a entlang der Wand, z Höhe)
    mast: { x: 372, fuss: 382, oben: 240 },
    auto: { x: 24, y: 352 },                     // linke obere Ecke des Autos (82 × 40)
    wallbox: { x: 137, y: 357, b: 10, h: 15 },
    ladeport: [104, 367],
  };
})();

// ======================================================================= Farben
// Himmel je Sonnenhöhe (Grad): [Höhe, oben, Mitte, Horizont]. Morgens rosiger (Morgenrot),
// abends wärmer (Abendrot). Dunkelmodus: tagsüber tiefer und kühler, nachts gleich.
const HIMMEL_MORGEN = tabelle([
  [-90, '#060A18', '#0A1228', '#121C3A'],
  [-18, '#060A18', '#0A1228', '#121C3A'],
  [-12, '#0A1330', '#15214A', '#26325E'],
  [-8, '#132250', '#2A3A70', '#4F4B7E'],
  [-4, '#22386E', '#4F5E96', '#B8788E'],
  [-1, '#34548F', '#7E87B8', '#F2A08E'],
  [2, '#4A75B5', '#A2B4DA', '#FFC6A0'],
  [6, '#4B86CC', '#9FC4E9', '#FADFC0'],
  [12, '#3E86D6', '#8CC3EF', '#E4EEF0'],
  [25, '#2E7DD6', '#7FBDF0', '#D3ECFA'],
  [90, '#2672CF', '#76B5EE', '#CBE7FA'],
]);
const HIMMEL_ABEND = tabelle([
  [-90, '#060A18', '#0A1228', '#121C3A'],
  [-18, '#060A18', '#0A1228', '#121C3A'],
  [-12, '#0A1330', '#17204A', '#2A2F5C'],
  [-8, '#132250', '#2D3770', '#5E4470'],
  [-4, '#23366C', '#5D5890', '#D9775F'],
  [-1, '#34528C', '#8E7FAF', '#FF8A4C'],
  [2, '#4A72B0', '#B5A7C9', '#FFAA5E'],
  [6, '#4B83C8', '#B2C3DE', '#FFCE8A'],
  [12, '#3E86D6', '#94C3EA', '#F3E2C2'],
  [25, '#2E7DD6', '#7FBDF0', '#D3ECFA'],
  [90, '#2672CF', '#76B5EE', '#CBE7FA'],
]);
// Licht auf dem Vordergrund (wird mit den Grundfarben multipliziert)
const LICHT_MORGEN = tabelle([
  [-90, '#232C48'], [-14, '#232C48'], [-8, '#343D66'], [-4, '#5A5C86'], [-1, '#8C84A6'],
  [2, '#D9B6A8'], [7, '#F6DCC6'], [14, '#FFF4E8'], [25, '#FFFFFF'], [90, '#FFFFFF'],
]);
const LICHT_ABEND = tabelle([
  [-90, '#232C48'], [-14, '#232C48'], [-8, '#383C66'], [-4, '#63597F'], [-1, '#9C8195'],
  [2, '#E8AE92'], [7, '#FBD4B4'], [14, '#FFEEDD'], [25, '#FFFFFF'], [90, '#FFFFFF'],
]);
const DUNKEL_KUEHL = rgb('#6F80A6');     // Dunkelmodus: Taghimmel abdunkeln und abkühlen
const DUNKEL_LICHT = rgb('#9AA5B8');     // Dunkelmodus: Vordergrund tagsüber gedämpft
const GRAU_HIMMEL = [rgb('#8C99A8'), rgb('#AEB7C2'), rgb('#CDD2D8')];
const GRAU_HIMMEL_DUNKEL = [rgb('#2F3945'), rgb('#424C58'), rgb('#57616C')];

// Grundfarben des Bildes bei vollem Tageslicht (Hellmodus)
const GRUND = {
  'wiese-hinten': '#A3CF6E', 'wiese-vorne': '#5E9E3E', 'wiese-kante': '#8DBF5B', hecke: '#4F8A3A',
  weg: '#E4D9C0', 'weg-kante': '#CBBC9B', schatten: '#24332A',
  fassade: '#E6C9A0', latte: '#C49A68', seite: '#C99F6E', 'seite-latte': '#A87F52', giebel: '#C29767',
  sockel: '#AEADA6', 'sockel-seite': '#8F8E88',
  dach: '#40474F', 'dach-kante': '#2A3037', 'dach-ort': '#353B43',
  rahmen: '#3B4047', glas: '#8FB2D0', 'glas-hell': '#E1EEF8', tuer: '#6E5139', griff: '#D9DDE1',
  modul: '#172A50', 'modul-linie': '#3E5E98', 'modul-rahmen': '#B4C0CE', 'modul-spiegel': '#D4E6F8',
  untersicht: '#4A3D30', 'traufschatten': '#2A2118', gruendach: '#86A85E', 'gruendach-hell': '#A5C276',
  'wiese-hell': '#B4DB82', 'wiese-dunkel': '#4E8C34',
  holz: '#B98D5E', 'holz-dunkel': '#8D6A45', 'carport-dach': '#4B5159',
  auto: '#F1F4F7', 'auto-schatten': '#C6CFD7', 'auto-scheibe': '#2C3744', reifen: '#22262B', felge: '#B3BBC3',
  kabel: '#2E343B', geraet: '#F3F5F6', 'geraet-seite': '#D3D9DE', 'geraet-dunkel': '#28323B', 'led-aus': '#8E979F',
  mast: '#7B5B3B', 'mast-dunkel': '#5C432B', isolator: '#E9EFF4', draht: '#343A41',
  baum: '#4C8C3B', 'baum-hell': '#71AE52', stamm: '#6E5038', tanne: '#2E6A45', rinne: '#7F7E78',
  'seite-licht': '#FFC46B',
};
const GRUND_WINTER = {
  'wiese-hinten': '#AFC08E', 'wiese-vorne': '#7E9A5E', 'wiese-kante': '#9CB07A', hecke: '#5E7D4A', baum: '#6F7F55',
  'baum-hell': '#8A9A6A', gruendach: '#8E9C72', 'gruendach-hell': '#A3AF86', 'wiese-hell': '#BCC99C', 'wiese-dunkel': '#6E8A52',
};
const BERG = { fern: rgb('#93A5C2'), fernLicht: rgb('#B4C1D6'), schnee: rgb('#F4F7FB'), schneeSchatten: rgb('#C9D3E3'), mitte: rgb('#5B7E8E'), nah: rgb('#44715A'), wald: rgb('#2F5B43') };
const ALPENGLUEHEN = rgb('#FFAE9C');
const FENSTERLICHT = '#FFC46B';
const TOKEN_ERSATZ = { solar: '#4A9E33', haus: '#257DE0', netz: '#C2408C', speicher: '#0B97A0', wallbox: '#E07A1F' };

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
const mal = (a, b) => [(a[0] * b[0]) / 255, (a[1] * b[1]) / 255, (a[2] * b[2]) / 255];
const text = (c, a = 1) => (a >= 1
  ? `rgb(${Math.round(c[0])} ${Math.round(c[1])} ${Math.round(c[2])})`
  : `rgb(${Math.round(c[0])} ${Math.round(c[1])} ${Math.round(c[2])} / ${a.toFixed(3)})`);
const r1 = (v) => Math.round(v * 10) / 10;
const punkte = (...p) => p.map(([x, y]) => `${r1(x)},${r1(y)}`).join(' ');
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

/** Kubische Bézierkurve als Punktliste. */
function bezier(p0, p1, p2, p3, schritte = 24) {
  const aus = [];
  for (let i = 0; i <= schritte; i++) {
    const t = i / schritte;
    const u = 1 - t;
    aus.push([
      u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
      u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
    ]);
  }
  return aus;
}

/** Linienzug, gleichmäßig in 1-px-Schritten abgetastet: punkt(s) in O(1). */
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
  const d = `M${pts.map(([x, y]) => `${r1(x)} ${r1(y)}`).join('L')}`;
  return {
    laenge,
    d,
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

// ======================================================================= Himmel: Bögen und Heuristik

/** Höhe des Tagesbogens über dem Horizont (Bildpunkte) für eine Kulminationshöhe in Grad.
    Nicht maßstäblich, aber gleichsinnig: im Sommer hoch, im Winter flach, immer über dem Dach. */
function scheitel(maxHoehe) {
  return 112 + klemme((maxHoehe - 15) / 52) * 58;
}

/** Position eines Gestirns auf seinem Bogen: x nach Anteil der Zeit zwischen Auf- und Untergang,
    y nach der echten Höhe im Verhältnis zur Kulmination. */
function bogenPunkt(anteil, hoehe, maxHoehe) {
  const x = BOGEN.links + klemme(anteil, -0.05, 1.05) * (BOGEN.rechts - BOGEN.links);
  const y = BOGEN.grat - (Math.max(hoehe, -4) / Math.max(maxHoehe, 1)) * scheitel(maxHoehe);
  return [x, y];
}

/** Sucht den aktuellen Lauf des Mondes (Aufgang bis Untergang), falls er gerade über dem Horizont steht. */
function mondBogen(jetzt, breite, laenge) {
  const hoehe = mondstand(jetzt, breite, laenge).hoehe;
  if (hoehe < -0.3) return null;
  const SCHRITT = 12 * 60_000;
  const t0 = jetzt.getTime();
  let maxHoehe = hoehe;
  const suche = (richtung) => {
    let t = t0;
    let hVor = hoehe;
    for (let i = 0; i < 140; i++) {          // höchstens 28 h
      const t2 = t + richtung * SCHRITT;
      const h2 = mondstand(new Date(t2), breite, laenge).hoehe;
      if (h2 < -0.3) return t + richtung * SCHRITT * ((hVor + 0.3) / (hVor - h2));
      maxHoehe = Math.max(maxHoehe, h2);
      t = t2;
      hVor = h2;
    }
    return t;
  };
  const auf = suche(-1);
  const unter = suche(1);
  return { anteil: (t0 - auf) / Math.max(unter - auf, 1), hoehe, maxHoehe };
}

/** HEURISTIK (nur für die Darstellung): erwartete PV-Leistung bei klarem Himmel.
    Annahmen: Module 30° geneigt nach Süden, Direktstrahlung nach Meinel mit Luftmasse nach
    Kasten/Young, pauschal 10 % Himmelslicht, 85 % Systemwirkungsgrad. Die echte Ausrichtung kennt
    die App nicht – daher werden Wolken erst bei deutlich weniger Leistung gezeichnet. */
function klarhimmelKw(hoehe, azimut, kwp) {
  if (!(hoehe > 0) || !(kwp > 0)) return 0;
  const RAD = Math.PI / 180;
  const sinH = Math.sin(hoehe * RAD);
  const luftmasse = 1 / (sinH + 0.50572 * (hoehe + 6.07995) ** -1.6364);
  const direkt = 1361 * 0.7 ** (luftmasse ** 0.678);
  const neigung = 30 * RAD;
  const cosEinfall = sinH * Math.cos(neigung) + Math.cos(hoehe * RAD) * Math.sin(neigung) * Math.cos((azimut - 180) * RAD);
  const modul = direkt * Math.max(cosEinfall, 0) + 0.1 * direkt * (1 + Math.cos(neigung)) / 2;
  return (kwp * modul * 0.85) / 1000;
}

/** HEURISTIK: Bewölkung 0..1 aus dem Verhältnis echte / erwartete Leistung.
    Ab 75 % der Erwartung klar, bei 20 % und weniger bedeckt. Nur bei Sonne über 6° und genug
    Erwartung, sonst 0 (Morgen, Abend, Nacht: keine Aussage möglich). */
function bewoelkungAus(pvKw, hoehe, azimut, kwp) {
  if (!istZahl(pvKw) || !(kwp > 0)) return 0;
  const erwartet = klarhimmelKw(hoehe, azimut, kwp);
  if (erwartet < 0.08 * kwp) return 0;
  const verhaeltnis = pvKw / erwartet;
  return klemme((0.75 - verhaeltnis) / 0.55) * stufe(3, 9, hoehe);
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
  return {
    dach: { kw: pv, mix: [['solar', 1]] },
    speicherLaden: { kw: laden, mix: mix(['solar', pvSpeicher], ['netz', netzSpeicher]) },
    speicherEntladen: { kw: entladen, mix: [['speicher', 1]] },
    einspeisen: { kw: einsp, mix: mix(['solar', pvNetz], ['speicher', speicherNetz]) },
    bezug: { kw: bezug, mix: [['netz', 1]] },
    wallbox: { kw: wb, mix: verbrauchMix.length ? verbrauchMix : [['netz', 1]] },
  };
}
const STROEME = ['dach', 'speicherLaden', 'speicherEntladen', 'einspeisen', 'bezug', 'wallbox'];
const rate = (kw) => Math.min(8.5, 0.7 + 1.15 * kw);                 // Lichtpunkte je Sekunde
const tempo = (kw) => Math.min(92, 34 + 15 * Math.sqrt(kw));          // Bildpunkte je Sekunde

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
    this._stroeme = {};
    this._wolkenHalt = [];
    this._zaehlen = null;
    this._aktiv = false;
    this._sonnig = 0;
    this._laedtAuto = false;
    this._dunkel = false;

    this._mqBewegung = window.matchMedia?.('(prefers-reduced-motion: reduce)') || null;
    this._mqDunkel = window.matchMedia?.('(prefers-color-scheme: dark)') || null;
    this._reduziert = reduzierteBewegung();
    this._dunkelModus = !!this._mqDunkel?.matches;

    this._schritt = this._schritt.bind(this);
    this._beiSichtbarkeit = () => this._pruefeSchleife();
    this._beiBewegung = () => { this._reduziert = reduzierteBewegung(); this._wurzel.classList.toggle('ist-reduziert', this._reduziert); this._neuZeichnen(); };
    this._beiFarbschema = () => { this._dunkelModus = !!this._mqDunkel?.matches; this._sprites.clear(); this._tokens.clear(); this._neuZeichnen(); };

    this._baue();

    this._io = 'IntersectionObserver' in window ? new IntersectionObserver((eintraege) => {
      for (const e of eintraege) this._sichtbar = e.isIntersecting;
      this._pruefeSchleife();
    }) : null;
    if (this._io) this._io.observe(this._wurzel); else this._sichtbar = true;
    this._ro = 'ResizeObserver' in window ? new ResizeObserver(() => this._passeCanvasAn()) : null;
    this._ro?.observe(this._wurzel);
    document.addEventListener('visibilitychange', this._beiSichtbarkeit);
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
      this._baueVordergrund();
    }

    const l = this._live;
    this._aktiv = !!(l && !l.veraltet);
    this._wurzel.classList.toggle('ist-ruhig', !this._aktiv);
    this._zeichneHimmel(zeit);
    this._setzeFluesse();
    this._setzeWerte();
    this._c.setAttribute('aria-label', this._satz());
    this._pruefeSchleife();
  }

  zerstoere() {
    if (!this._wurzel) return;
    cancelAnimationFrame(this._raf);
    this._raf = 0;
    clearInterval(this._uhr);
    this._wolkenHalt.forEach(clearTimeout);
    this._io?.disconnect();
    this._ro?.disconnect();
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
    this._wurzel = h('div', { class: 'szene ist-ruhig' });
    this._wurzel.classList.toggle('ist-reduziert', this._reduziert);
    this._bild = h('div', { class: 'sz-bild', 'aria-hidden': 'true' });
    this._himmel = h('div', { class: 'sz-himmel' });
    this._sterne = [this._baueSterne('a', 0), this._baueSterne('b', 1), this._baueSterne('c', 2)];
    this._sonne = h('div', { class: 'sz-gestirn sz-sonne' },
      h('div', { class: 'sz-strahlen' }), h('div', { class: 'sz-sonne-hof' }), h('div', { class: 'sz-sonne-kern' }));
    this._mond = h('div', { class: 'sz-gestirn sz-mond' });
    this._berge = this._baueBerge();
    this._wolken = this._baueWolken();
    this._vorne = s('svg', { class: 'sz-vorne', viewBox: `0 0 ${B} ${H}`, preserveAspectRatio: 'xMidYMid slice', focusable: 'false' });
    this._canvas = h('canvas', { class: 'sz-fluss' });
    this._ctx = this._canvas.getContext('2d');
    this._bild.append(this._himmel, ...this._sterne, this._mond, this._sonne, this._berge, this._wolken, this._vorne, this._canvas,
      h('div', { class: 'sz-vignette' }));

    this._werteEbene = h('div', { class: 'sz-werte', 'aria-hidden': 'true' });
    this._chips = {
      solar: this._baueChip('solar', 'Solar', { links: 3.5, oben: 2.8, gross: true }),
      netz: this._baueChip('netz', 'Netz', { rechts: 3.5, oben: 2.8 }),
      wallbox: this._baueChip('wallbox', 'Wallbox', { links: 3.5, unten: 3 }),
      haus: this._baueChip('haus', 'Haus', { mitte: 50, unten: 3 }),
      speicher: this._baueChip('speicher', 'Speicher', { rechts: 3.5, unten: 3 }),
    };
    this._stand = h('div', { class: 'sz-stand', hidden: true },
      this._uhrIcon(), h('span', { class: 'sz-stand-text' }));
    this._werteEbene.append(...Object.values(this._chips).map((c) => c.el), this._stand);
    this._wurzel.append(this._bild, this._werteEbene);

    this._c.replaceChildren(this._wurzel);
    this._c.setAttribute('role', 'img');
    this._baueVordergrund();
    this._passeCanvasAn();
  }

  _uhrIcon() {
    return s('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' },
      s('circle', { cx: 12, cy: 12, r: 9 }), s('path', { d: 'M12 7v5l3 2' }));
  }

  _baueChip(k, name, { links, rechts, oben, unten, mitte, gross = false }) {
    const lage = [];
    if (links !== undefined) lage.push(`left: ${links}%`);
    if (rechts !== undefined) lage.push(`right: ${rechts}%`);
    if (mitte !== undefined) lage.push(`left: ${mitte}%`, 'transform: translateX(-50%)');
    if (oben !== undefined) lage.push(`top: ${oben}%`);
    if (unten !== undefined) lage.push(`bottom: ${unten}%`);
    lage.push(`--sz-farbe: var(--${k}, ${TOKEN_ERSATZ[k]})`);
    const zahlEl = h('span', { class: 'sz-zahl', text: '–' });
    const einheit = h('span', { class: 'sz-einheit', text: k === 'speicher' ? '%' : 'kW' });
    const nameEl = h('span', { class: 'sz-wert-name', text: name });
    const unter = h('span', { class: 'sz-wert-unter' });
    const el = h('div', { class: `sz-wert sz-wert-${k}${gross ? ' sz-wert-gross' : ''}`, style: lage.join('; ') },
      h('span', { class: 'sz-wert-kopf' }, h('span', { class: 'sz-punkt' }), nameEl),
      h('span', { class: 'sz-wert-zahl' }, zahlEl, einheit),
      unter);
    return { el, zahl: zahlEl, einheit, name: nameEl, unter, wert: NaN, ziel: NaN, von: NaN, text: '–' };
  }

  _baueSterne(gruppe, index) {
    const svg = s('svg', { class: `sz-sterne sz-sterne-${gruppe}`, viewBox: `0 0 ${B} ${H}`, preserveAspectRatio: 'xMidYMid slice' });
    const z = zufall(4711 + index * 97);
    const anzahl = [46, 30, 22][index];
    for (let i = 0; i < anzahl; i++) {
      const x = z() * B;
      const y = 6 + z() ** 1.35 * 250;
      const gross = z();
      const r = gross > 0.94 ? 1.35 : gross > 0.75 ? 0.95 : 0.55 + z() * 0.3;
      const art = z();
      svg.append(s('circle', { cx: r1(x), cy: r1(y), r: r1(r * 10) / 10, class: art > 0.88 ? 'sz-stern-warm' : art > 0.74 ? 'sz-stern-kalt' : null }));
    }
    return svg;
  }

  _baueBerge() {
    const svg = s('svg', { class: 'sz-berge', viewBox: `0 0 ${B} ${H}`, preserveAspectRatio: 'xMidYMid slice' });
    // Ferne Kette: abstrakte Rheintal-Silhouette (rechts eine Gruppe aus drei Zacken)
    const fern = [[0, 238], [18, 226], [34, 232], [56, 204], [70, 214], [86, 196], [104, 216], [122, 208], [140, 226],
      [164, 214], [182, 222], [206, 200], [226, 214], [244, 206], [262, 220], [284, 212], [300, 186], [312, 200],
      [322, 190], [334, 204], [344, 194], [362, 218], [382, 210], [400, 222]];
    const fernD = `M${fern.map(([x, y]) => `${x} ${y}`).join('L')}L400 ${HORIZONT + 10}L0 ${HORIZONT + 10}Z`;
    // Sonnenseiten der Gipfel (heller): Dreiecke rechts der Spitzen
    const licht = [];
    const schnee = [];
    const schneeSchatten = [];
    for (let i = 1; i < fern.length - 1; i++) {
      const [x, y] = fern[i];
      if (y < fern[i - 1][1] && y < fern[i + 1][1]) {
        const [xr, yr] = fern[i + 1];
        const [xl, yl] = fern[i - 1];
        const tief = Math.min(34, HORIZONT - y - 30);
        licht.push(`M${x} ${y}L${r1(x + (xr - x) * 0.9)} ${r1(y + (yr - y) * 0.9)}L${r1(x + 6)} ${y + tief}Z`);
        if (y < 222) {
          // Schneekappe mit gezackter Unterkante
          const k = 0.42;
          const lx = x + (xl - x) * k; const ly = y + (yl - y) * k;
          const rx = x + (xr - x) * k; const ry = y + (yr - y) * k;
          schnee.push(`M${x} ${y}L${r1(rx)} ${r1(ry)}L${r1(rx - 3)} ${r1(ry + 2)}L${r1(x + 2)} ${r1(y + (ry - y) + 3)}L${r1(x - 1)} ${r1(y + (ly - y) + 1)}L${r1(lx + 3)} ${r1(ly + 2)}L${r1(lx)} ${r1(ly)}Z`);
          schneeSchatten.push(`M${x} ${y}L${r1(lx)} ${r1(ly)}L${r1(lx + 3)} ${r1(ly + 2)}L${r1(x - 1)} ${r1(y + (ly - y) + 1)}Z`);
        }
      }
    }
    const mitte = `M0 252C26 244 44 236 70 240C96 244 112 230 138 232C164 234 176 246 204 244C236 242 252 226 282 230C310 234 322 246 350 240C372 236 386 238 400 242L400 ${HORIZONT + 10}L0 ${HORIZONT + 10}Z`;
    const nah = `M0 274C30 266 58 262 92 268C126 274 150 270 186 266C224 262 252 272 292 270C330 268 366 262 400 266L400 ${HORIZONT + 10}L0 ${HORIZONT + 10}Z`;
    // Waldkante auf den nahen Hügeln: kleine Tannen-Silhouetten
    const z = zufall(77);
    const tannen = [];
    for (let x = 4; x < B; x += 7 + z() * 9) {
      const basis = 268 + Math.sin(x / 37) * 3 + z() * 2;
      const hoehe = 7 + z() * 8;
      tannen.push(`M${r1(x - hoehe * 0.32)} ${r1(basis)}L${r1(x)} ${r1(basis - hoehe)}L${r1(x + hoehe * 0.32)} ${r1(basis)}Z`);
    }
    svg.append(
      s('path', { class: 'sz-berg-fern', d: fernD }),
      s('path', { class: 'sz-berg-fern-licht', d: licht.join('') }),
      s('path', { class: 'sz-schnee sz-schnee-gruppe', d: schnee.join('') }),
      s('path', { class: 'sz-schnee-schatten sz-schnee-gruppe', d: schneeSchatten.join('') }),
      s('path', { class: 'sz-berg-mitte', d: mitte }),
      s('path', { class: 'sz-wald', d: tannen.join('') }),
      s('path', { class: 'sz-berg-nah', d: nah }),
      s('rect', { class: 'sz-dunst', x: 0, y: HORIZONT - 22, width: B, height: 34 }),
    );
    return svg;
  }

  _baueWolken() {
    const ebene = h('div', { class: 'sz-wolken' });
    // y in %, Größe, Dauer (s), Startversatz (Anteil), fester Platz bei ruhiger Szene (%)
    const LAGEN = [
      [17, 1.0, 150, 0.15, 58], [7, 0.78, 190, 0.55, 108], [30, 0.86, 170, 0.8, 22],
      [12, 1.12, 210, 0.35, 82], [24, 0.66, 130, 0.05, 128], [4, 0.95, 230, 0.7, 40],
    ];
    this._wolkenListe = LAGEN.map(([y, groesse, dauer, start, fest], i) => {
      const svg = s('svg', { viewBox: '0 0 160 64', style: `width: ${r1(40 * groesse)}%` });
      const kreise = i % 2 === 0
        ? [[34, 44, 18], [58, 32, 24], [88, 28, 27], [116, 38, 20], [134, 46, 13]]
        : [[30, 46, 15], [52, 36, 20], [78, 34, 22], [104, 40, 19], [126, 47, 12]];
      const koerper = (dy, klasse, fill) => s('g', { class: klasse, ...(fill ? { fill } : {}) },
        ...kreise.map(([cx, cy, r]) => s('circle', { cx, cy: cy + dy, r })),
        s('rect', { x: 22, y: 40 + dy, width: 120, height: 14 + Math.min(dy, 0), rx: 7 }));
      // Volumen: oben sonnenbeschienen, unten im Eigenschatten (ein Verlauf über die ganze Wolke)
      const vid = `${this._id}-wolke-${i}`;
      svg.append(
        s('defs', {}, s('linearGradient', { id: vid, gradientUnits: 'userSpaceOnUse', x1: 0, y1: 6, x2: 0, y2: 56 },
          s('stop', { offset: '0.35', class: 'st-wolke-a' }), s('stop', { offset: '1', class: 'st-wolke-b' }))),
        koerper(3, 'sz-wolke-unten'),
        koerper(0, 'sz-wolke-koerper', `url(#${vid})`),
        // Lichtkante: kleinere, nach oben versetzte Kreise wie Papierlagen
        s('g', { class: 'sz-wolke-licht' }, ...kreise.slice(1, 4).map(([cx, cy, r]) => s('circle', { cx: cx - r * 0.12, cy: cy - r * 0.2, r: r * 0.74 }))));
      const el = h('div', {
        class: 'sz-wolke',
        style: `top: ${y}%; --sz-dauer: ${dauer}s; --sz-start: ${-r1(dauer * start)}s; --sz-fest: ${fest}%`,
      }, svg);
      ebene.append(el);
      return el;
    });
    return ebene;
  }

  // --------------------------------------------------------------------- Vordergrund (Haus & Co.)
  _baueVordergrund() {
    const svg = this._vorne;
    const id = this._id;
    const ref = (name) => `url(#${id}-${name})`;
    svg.replaceChildren();
    this._fenster = [];

    const verlauf = (name, stops, lage) => s('linearGradient', { id: `${id}-${name}`, ...lage },
      ...stops.map(([o, k]) => s('stop', { offset: o, class: k })));
    const rund = (name, stops) => s('radialGradient', { id: `${id}-${name}` },
      ...stops.map(([o, k]) => s('stop', { offset: o, class: k })));
    const senkrecht = { x1: 0, y1: 0, x2: 0, y2: 1 };
    svg.append(s('defs', {},
      verlauf('wiese', [['0', 'st-wiese-a'], ['1', 'st-wiese-b']], senkrecht),
      verlauf('modul', [['0', 'st-modul-a'], ['.5', 'st-modul-b']], { x1: 0, y1: 0, x2: 1, y2: 1 }),
      verlauf('leuchten', [['0', 'st-leucht-a'], ['.6', 'st-leucht-b'], ['1', 'st-leucht-c']], senkrecht),
      verlauf('traufe', [['0', 'st-traufe-a'], ['1', 'st-traufe-b']], senkrecht),
      rund('schein', [['0', 'st-schein-a'], ['1', 'st-schein-b']]),
      rund('schatten', [['0', 'st-schatten-a'], ['.55', 'st-schatten-b'], ['1', 'st-schatten-c']]),
    ));

    // Talboden mit Feldern und Heckenzeilen (Rheintal), dann die Wiese vor dem Haus
    const z = zufall(31);
    const hecken = [];
    for (const [y, dichte] of [[298, 0.45], [309, 0.3]]) {
      for (let x = 4 + z() * 12; x < B; x += 14 + z() * 30) {
        if (z() > dichte + 0.25) continue;
        // kleine Baumgruppe: zwei, drei flache Kronen nebeneinander
        const n = 2 + Math.floor(z() * 2);
        for (let i = 0; i < n; i++) hecken.push(`M${r1(x + i * 3.2)} ${r1(y - z())}a${r1(1.8 + z())} ${r1(1.5 + z() * 0.6)} 0 1 1 0 .1Z`);
      }
    }
    svg.append(
      s('rect', { x: 0, y: HORIZONT - 6, width: B, height: H - HORIZONT + 6, fill: ref('wiese') }),
      s('path', { class: 'sz-wiese-hell', opacity: '.5', d: `M0 ${HORIZONT + 4}C90 ${HORIZONT + 1} 170 ${HORIZONT + 7} 260 ${HORIZONT + 4}C320 ${HORIZONT + 2} 370 ${HORIZONT + 5} 400 ${HORIZONT + 3}L400 ${HORIZONT + 11}C330 ${HORIZONT + 14} 250 ${HORIZONT + 9} 170 ${HORIZONT + 13}C100 ${HORIZONT + 16} 40 ${HORIZONT + 11} 0 ${HORIZONT + 13}Z` }),
      s('path', { class: 'sz-wiese-dunkel', opacity: '.28', d: `M0 ${HORIZONT + 20}C80 ${HORIZONT + 16} 160 ${HORIZONT + 23} 240 ${HORIZONT + 19}C300 ${HORIZONT + 16} 360 ${HORIZONT + 21} 400 ${HORIZONT + 18}L400 ${HORIZONT + 27}C320 ${HORIZONT + 31} 230 ${HORIZONT + 25} 150 ${HORIZONT + 29}C90 ${HORIZONT + 32} 40 ${HORIZONT + 27} 0 ${HORIZONT + 30}Z` }),
      s('path', { class: 'sz-hecke', opacity: '.6', d: hecken.join('') }),
      s('path', { class: 'sz-wiese-kante', d: `M0 ${HORIZONT - 4}C80 ${HORIZONT - 8} 150 ${HORIZONT - 2} 230 ${HORIZONT - 5}C300 ${HORIZONT - 8} 360 ${HORIZONT - 3} 400 ${HORIZONT - 6}L400 ${HORIZONT - 1}L0 ${HORIZONT - 1}Z` }),
      this._baueDorf(),
    );

    // Bäume hinter dem Haus
    svg.append(this._tanne(118, 318, 64), this._tanne(101, 323, 46), this._tanne(343, 314, 42), this._tanne(356, 318, 30));

    // Netz: Holzmast mit Querträger und Leitungen (rechts)
    svg.append(this._baueMast());

    // weicher Schatten (Richtung folgt der Sonne) und Kontaktschatten
    this._schatten = s('ellipse', { fill: ref('schatten'), cx: 232, cy: G.fuss + 6, rx: 126, ry: 15 });
    svg.append(this._schatten,
      s('ellipse', { class: 'sz-schatten', cx: 226, cy: G.fuss + 1.5, rx: 112, ry: 4.5, opacity: '.2' }));

    // Carport mit Auto und Wallbox – oder ein Obstbaum
    if (this._mitWallbox) svg.append(this._baueCarport());
    else svg.append(this._obstbaum(70, G.fuss + 2));

    // Haus
    svg.append(this._baueHaus());

    // sanfte Geländewelle vorne, Weg zur Tür, Blumen und Büsche
    const blumen = [];
    const zb = zufall(5);
    for (let i = 0; i < 16; i++) {
      const y = 406 + zb() ** 0.8 * 86;
      const x = 8 + zb() * (B - 16);
      const wegMitte = 221 + (y - G.fuss) * 0.35;
      if (Math.abs(x - wegMitte) < 30 + (y - G.fuss) * 0.5) continue;
      const art = zb();
      for (let k = 0; k < 3 + Math.floor(zb() * 3); k++) blumen.push([x + (zb() - 0.5) * 9, y + (zb() - 0.5) * 4, art]);
    }
    svg.append(
      s('path', { class: 'sz-wiese-dunkel', opacity: '.3', d: `M0 ${H - 70}C60 ${H - 86} 120 ${H - 84} 180 ${H - 70}C250 ${H - 54} 320 ${H - 82} 400 ${H - 92}L400 ${H}L0 ${H}Z` }),
      s('path', { class: 'sz-weg', d: `M212 ${G.fuss}L230 ${G.fuss}C236 420 250 452 268 ${H}L170 ${H}C186 452 204 420 212 ${G.fuss}Z` }),
      s('path', { class: 'sz-weg-kante', d: `M212 ${G.fuss}L230 ${G.fuss}L231 ${G.fuss + 2}L211 ${G.fuss + 2}Z` }),
      s('g', { class: 'sz-blumen' },
        s('path', { class: 'sz-blume-a', d: blumen.filter((b) => b[2] < 0.5).map(([x, y]) => `M${r1(x)} ${r1(y)}a1.3 1.3 0 1 1 0 .1Z`).join('') }),
        s('path', { class: 'sz-blume-b', d: blumen.filter((b) => b[2] >= 0.5 && b[2] < 0.8).map(([x, y]) => `M${r1(x)} ${r1(y)}a1.3 1.3 0 1 1 0 .1Z`).join('') }),
        s('path', { class: 'sz-blume-c', d: blumen.filter((b) => b[2] >= 0.8).map(([x, y]) => `M${r1(x)} ${r1(y)}a1.2 1.2 0 1 1 0 .1Z`).join('') })),
      this._busch(298, 399, 13), this._busch(317, 402, 9), this._busch(126, 401, 10), this._busch(346, 396, 8),
    );

    // Leitungen der Flüsse (leuchten, wenn aktiv) und Pfeile für die ruhige Darstellung
    this._pfade = this._bauePfade();
    const leitungen = s('g', { class: 'sz-leitungen' });
    this._leitungen = {};
    for (const k of STROEME) {
      const p = this._pfade[k];
      if (!p) continue;
      const hof = s('path', { class: 'sz-leitung-hof', d: p.anzeige.d });
      const linie = s('path', { class: 'sz-leitung', d: p.anzeige.d });
      const pfeil = s('path', { class: 'sz-pfeil', d: 'M-4 -5.5L5 0L-4 5.5L-1.6 0Z' });
      leitungen.append(hof, linie, pfeil);
      this._leitungen[k] = { hof, linie, pfeil };
    }
    svg.append(leitungen);
  }

  /** Kleines Dorf im Talboden, links ein Kirchlein auf seinem Hügel (Anspielung auf Rankweil).
      Nachts brennen in den Häusern Lichter. */
  _baueDorf() {
    const g = s('g', { class: 'sz-dorf' });
    const huegel = `M18 ${HORIZONT + 4}C26 ${HORIZONT - 6} 34 ${HORIZONT - 12} 46 ${HORIZONT - 12}C58 ${HORIZONT - 12} 66 ${HORIZONT - 5} 76 ${HORIZONT + 4}Z`;
    const k = [46, HORIZONT - 12];
    const kirche = `M${k[0] - 8} ${k[1]}V${k[1] - 5}L${k[0] - 4} ${k[1] - 8}L${k[0]} ${k[1] - 5}V${k[1] - 9}L${k[0] + 1.6} ${k[1] - 15}L${k[0] + 3.2} ${k[1] - 9}V${k[1]}Z`;
    g.append(s('path', { class: 'sz-dorf-huegel', d: huegel }), s('path', { class: 'sz-dorf-huegel', d: kirche }));
    const lichter = [];
    // [x, Breite, Höhe] kleiner Häuser auf dem Talboden
    for (const [x, b, hh] of [[6, 6, 3.4], [80, 7, 4], [91, 5, 3], [345, 6, 3.6], [384, 7, 4.2], [396, 5, 3]]) {
      const y = HORIZONT + 3;
      g.append(
        s('rect', { class: 'sz-dorf-haus', x, y: y - hh, width: b, height: hh }),
        s('path', { class: 'sz-dorf-dach', d: `M${x - 0.8} ${r1(y - hh)}L${r1(x + b / 2)} ${r1(y - hh - 2.6)}L${x + b + 0.8} ${r1(y - hh)}Z` }),
      );
      lichter.push(`M${r1(x + b * 0.3)} ${r1(y - hh + 1)}h1.3v1.2h-1.3Z`);
    }
    g.append(s('path', { class: 'sz-dorf-licht', d: lichter.join('') }));
    return g;
  }

  _tanne(x, fuss, hoehe) {
    const b = hoehe * 0.36;
    return s('g', {},
      s('rect', { class: 'sz-stamm', x: x - 1.5, y: fuss - 6, width: 3, height: 6 }),
      s('path', { class: 'sz-tanne', d: `M${x} ${fuss - hoehe}L${r1(x + b * 0.55)} ${r1(fuss - hoehe * 0.62)}L${r1(x + b * 0.35)} ${r1(fuss - hoehe * 0.62)}L${r1(x + b * 0.8)} ${r1(fuss - hoehe * 0.3)}L${r1(x + b * 0.55)} ${r1(fuss - hoehe * 0.3)}L${r1(x + b)} ${fuss - 5}L${r1(x - b)} ${fuss - 5}L${r1(x - b * 0.55)} ${r1(fuss - hoehe * 0.3)}L${r1(x - b * 0.8)} ${r1(fuss - hoehe * 0.3)}L${r1(x - b * 0.35)} ${r1(fuss - hoehe * 0.62)}L${r1(x - b * 0.55)} ${r1(fuss - hoehe * 0.62)}Z` }),
    );
  }

  _obstbaum(x, fuss) {
    return s('g', {},
      s('ellipse', { class: 'sz-schatten', cx: x + 4, cy: fuss + 1, rx: 30, ry: 4, opacity: '.2' }),
      s('path', { class: 'sz-stamm', d: `M${x - 3} ${fuss}L${x - 2} ${fuss - 30}L${x - 9} ${fuss - 42}L${x - 6} ${fuss - 43}L${x} ${fuss - 34}L${x + 7} ${fuss - 45}L${x + 9} ${fuss - 43}L${x + 3} ${fuss - 30}L${x + 4} ${fuss}Z` }),
      s('circle', { class: 'sz-baum-krone', cx: x, cy: fuss - 56, r: 27 }),
      s('circle', { class: 'sz-baum-krone', cx: x - 20, cy: fuss - 44, r: 17 }),
      s('circle', { class: 'sz-baum-krone', cx: x + 21, cy: fuss - 46, r: 18 }),
      s('circle', { class: 'sz-baum-licht', cx: x - 7, cy: fuss - 64, r: 15, opacity: '.7' }),
      s('circle', { class: 'sz-baum-licht', cx: x - 24, cy: fuss - 49, r: 8, opacity: '.6' }),
    );
  }

  _busch(x, y, r) {
    return s('g', {},
      s('ellipse', { class: 'sz-schatten', cx: x + 2, cy: y + 1, rx: r * 1.3, ry: r * 0.25, opacity: '.18' }),
      s('path', { class: 'sz-hecke', d: `M${x - r * 1.2} ${y}C${x - r * 1.3} ${y - r * 0.9} ${x - r * 0.4} ${y - r * 1.3} ${x} ${y - r * 0.95}C${x + r * 0.5} ${y - r * 1.4} ${x + r * 1.35} ${y - r * 0.8} ${x + r * 1.2} ${y}Z` }),
    );
  }

  _baueMast() {
    const { x, fuss, oben } = G.mast;
    const g = s('g', { class: 'sz-netz' });
    const arm = oben + 7;
    g.append(
      s('ellipse', { class: 'sz-schatten', cx: x + 2, cy: fuss + 1, rx: 9, ry: 2.2, opacity: '.25' }),
      // Leitungen nach rechts aus dem Bild (durchhängend)
      s('path', { class: 'sz-draht', d: `M${x - 12} ${arm - 3}Q${x + 14} ${arm + 9} ${B + 4} ${arm + 2}` }),
      s('path', { class: 'sz-draht', d: `M${x} ${arm - 5}Q${x + 20} ${arm + 6} ${B + 4} ${arm - 1}` }),
      s('path', { class: 'sz-draht', d: `M${x + 12} ${arm - 3}Q${x + 22} ${arm + 4} ${B + 4} ${arm + 6}` }),
      s('path', { class: 'sz-mast', d: `M${x - 2.6} ${fuss}L${x - 1.8} ${oben}L${x + 1.8} ${oben}L${x + 2.6} ${fuss}Z` }),
      s('path', { class: 'sz-mast-dunkel', d: `M${x + 0.6} ${fuss}L${x + 0.6} ${oben}L${x + 1.8} ${oben}L${x + 2.6} ${fuss}Z` }),
      s('rect', { class: 'sz-mast-dunkel', x: x - 15, y: arm, width: 30, height: 3, rx: 1 }),
      s('path', { class: 'sz-mast-dunkel', d: `M${x - 9} ${arm + 3}L${x - 1} ${arm + 13}L${x - 1} ${arm + 15}L${x - 11} ${arm + 3}Z` }),
    );
    for (const dx of [-12, 0, 12]) {
      const yy = dx === 0 ? arm - 5 : arm - 3;
      g.append(s('rect', { class: 'sz-isolator', x: x + dx - 1.6, y: yy, width: 3.2, height: dx === 0 ? 5 : 3, rx: 1 }));
    }
    return g;
  }

  _baueCarport() {
    const g = s('g', { class: 'sz-carport' });
    const { x, y } = G.auto;
    const boden = G.fuss;
    const dachY = 334;
    const tief = [22, -13];
    g.append(
      s('ellipse', { class: 'sz-schatten', cx: 68, cy: boden, rx: 56, ry: 4.5, opacity: '.25' }),
      // hinterer Pfosten (unter dem Dach sichtbar)
      s('rect', { class: 'sz-holz-dunkel', x: 14 + tief[0], y: dachY + 4 + tief[1], width: 3.2, height: boden - dachY - 4 }),
    );
    // Auto (Seitenansicht, fährt nach links)
    const auto = s('g', { class: 'sz-auto-gruppe', transform: `translate(${x} ${y})` });
    auto.append(
      s('ellipse', { class: 'sz-schatten', cx: 41, cy: 39.5, rx: 40, ry: 2.6, opacity: '.35' }),
      s('path', { class: 'sz-auto', d: 'M2 29C1.5 22 4 18.5 11 17L29 13.5C33 9 38 4 44 2.6C52 1 66 1 72 2.8C77 4.6 80 9 81.5 15C82.6 19 82.6 24 81.8 30L79 32L72 32A9.5 9.5 0 0 0 53 32L29 32A9.5 9.5 0 0 0 10 32L4 32Z' }),
      s('path', { class: 'sz-auto-schatten', d: 'M2.4 26L81.9 25.2L81.8 30L79 32L72 32A9.5 9.5 0 0 0 53 32L29 32A9.5 9.5 0 0 0 10 32L4 32L2 29Z' }),
      s('path', { class: 'sz-auto-scheibe', d: 'M33 13.6C37 9.2 41 5.6 45.5 4.6C52 3.4 64 3.4 70 4.8C73.5 6 76 9.4 77.2 13.4Z' }),
      s('path', { class: 'sz-glas-glanz', d: 'M40 12.8L48.5 5L53 4.6L45 12.8Z' }),
      s('rect', { class: 'sz-auto', x: 56, y: 3.5, width: 2.2, height: 10.5 }),
      s('rect', { class: 'sz-auto-streifen', x: 12, y: 21.6, width: 66, height: 1.6, rx: 0.8 }),
      s('path', { class: 'sz-auto-licht', d: 'M3 21.5C4.5 19.5 7 18.8 10 18.6L9.4 21.6Z' }),
      s('path', { class: 'sz-auto-ruecklicht', d: 'M80.6 13.4L82.2 13.8L82.4 18.6L80.4 18.4Z' }),
      s('circle', { class: 'sz-reifen', cx: 19.5, cy: 32, r: 7.6 }),
      s('circle', { class: 'sz-felge', cx: 19.5, cy: 32, r: 3.9 }),
      s('circle', { class: 'sz-reifen', cx: 62.5, cy: 32, r: 7.6 }),
      s('circle', { class: 'sz-felge', cx: 62.5, cy: 32, r: 3.9 }),
    );
    this._autoStreifen = auto.querySelector('.sz-auto-streifen');
    g.append(auto);
    // vorderer Pfosten und Flachdach mit Begrünung (Holzblende vorne)
    const ecken = [[8, dachY], [G.x0, dachY], [G.x0 + tief[0], dachY + tief[1]], [8 + tief[0], dachY + tief[1]]];
    const zg = zufall(12);
    const tupfen = [];
    for (let i = 0; i < 26; i++) {
      const t = zg();
      const u = zg();
      const px = 10 + u * (G.x0 - 12) + t * tief[0];
      const py = dachY - 1.5 + t * tief[1];
      tupfen.push(`M${r1(px)} ${r1(py)}a${r1(1.6 + zg() * 1.8)} ${r1(0.8 + zg() * 0.6)} 0 1 1 0 .1Z`);
    }
    g.append(
      s('rect', { class: 'sz-holz', x: 14, y: dachY + 5, width: 4, height: boden - dachY - 5 }),
      s('rect', { class: 'sz-holz-dunkel', x: 16.6, y: dachY + 5, width: 1.4, height: boden - dachY - 5 }),
      s('polygon', { class: 'sz-gruendach', points: punkte(...ecken) }),
      s('path', { class: 'sz-gruendach-hell', d: tupfen.join('') }),
      s('rect', { class: 'sz-holz', x: 8, y: dachY, width: G.x0 - 8, height: 6 }),
      s('rect', { class: 'sz-holz-dunkel', x: 8, y: dachY + 4.8, width: G.x0 - 8, height: 1.2 }),
      s('rect', { class: 'sz-kies', x: 8, y: dachY - 0.6, width: G.x0 - 8, height: 1.2 }),
    );
    return g;
  }

  _baueHaus() {
    const g = s('g', { class: 'sz-haus' });
    const { x0, x1, fuss, traufe, sockel, tx, ty } = G;
    const hoehe = fuss - traufe;
    const D = G.dach;
    const W = G.dachBreite;
    const hinten = [G.dachR + tx, G.dachY - ty];
    const traufVerlauf = `url(#${this._id}-traufe)`;

    // --- Untersicht des Dachüberstands am Giebel (liegt im Schatten)
    g.append(s('polygon', { class: 'sz-untersicht', points: punkte(D(W, 0), D(W, 1), hinten, [x1 + tx, traufe - ty], G.giebel, [x1, traufe]) }));

    // --- Giebelseite (rechts, im Schatten) mit Lattung, Fenster und Speicher
    const seite = s('g', { transform: G.matrixSeite });
    const L = G.lSeite;
    const latten = [];
    for (let a = 3; a < L - 1; a += 3.4) latten.push(`M${r1(a)} ${-sockel}V${-hoehe}`);
    seite.append(
      s('rect', { class: 'sz-seite', x: 0, y: -hoehe, width: L, height: hoehe }),
      s('path', { class: 'sz-seite-latten', d: latten.join('') }),
      s('rect', { x: 0, y: -hoehe, width: L, height: 12, fill: traufVerlauf }),
      s('rect', { class: 'sz-sockel-seite', x: 0, y: -sockel, width: L, height: sockel }),
      // Fenster oben
      s('rect', { class: 'sz-rahmen', x: 37, y: -62, width: 15, height: 18 }),
      s('rect', { class: 'sz-glas', x: 38.2, y: -60.8, width: 12.6, height: 15.6 }),
      this._fensterLicht(38.2, -60.8, 12.6, 15.6, 'sz-seite-licht'),
    );
    if (this._mitSpeicher) {
      const { a0, a1, z1 } = G.speicher;
      const b = a1 - a0;
      const fenster = { x: a0 + 4.6, y: -z1 + 10, w: b - 9.2, h: z1 - 19 };
      this._speicherFuellung = s('rect', { class: 'sz-speicher-fuellung', x: fenster.x, y: fenster.y, width: fenster.w, height: fenster.h, style: 'transform: scaleY(0)' });
      this._speicherLed = s('circle', { class: 'sz-led', cx: a0 + b / 2, cy: -z1 + 5, r: 1.4 });
      seite.append(
        s('rect', { class: 'sz-schatten', x: a0 + 1.5, y: -z1 + 1.5, width: b + 1.5, height: z1 - 1.5, opacity: '.2' }),
        s('rect', { class: 'sz-geraet', x: a0, y: -z1, width: b, height: z1 - 1, rx: 2.4 }),
        s('rect', { class: 'sz-geraet-seite', x: a0, y: -z1 + 17, width: b, height: 0.8 }),
        s('rect', { class: 'sz-geraet-seite', x: a0, y: -z1 + 33, width: b, height: 0.8 }),
        s('rect', { class: 'sz-geraet-dunkel', x: fenster.x - 0.6, y: fenster.y - 0.6, width: fenster.w + 1.2, height: fenster.h + 1.2, rx: 1.8 }),
        this._speicherFuellung,
        s('rect', { class: 'sz-speicher-glanz', x: fenster.x, y: fenster.y, width: fenster.w * 0.38, height: fenster.h, rx: 1 }),
        this._speicherLed,
      );
    } else {
      this._speicherFuellung = null;
      this._speicherLed = null;
    }
    g.append(seite);

    // Giebeldreieck mit kleinem Dachfenster
    g.append(s('polygon', { class: 'sz-giebel', points: punkte([x1, traufe], [x1 + tx, traufe - ty], G.giebel) }));
    const mitteA = G.lSeite / 2;
    g.append(
      s('polygon', { class: 'sz-rahmen', points: punkte(G.seite(mitteA - 5.5, 80), G.seite(mitteA + 5.5, 80), G.seite(mitteA + 5.5, 93), G.seite(mitteA - 5.5, 93)) }),
      s('polygon', { class: 'sz-glas', points: punkte(G.seite(mitteA - 4.3, 81.2), G.seite(mitteA + 4.3, 81.2), G.seite(mitteA + 4.3, 91.8), G.seite(mitteA - 4.3, 91.8)) }),
    );

    // --- Vorderfront (Süd) mit senkrechter Lärchenschalung
    const front = [];
    for (let x = x0 + 3; x < x1 - 1; x += 3.6) front.push(`M${r1(x)} ${traufe}V${fuss - sockel}`);
    g.append(
      s('rect', { class: 'sz-fassade', x: x0, y: traufe, width: x1 - x0, height: hoehe }),
      s('path', { class: 'sz-fassade-latten', d: front.join('') }),
      s('rect', { class: 'sz-sockel', x: x0, y: fuss - sockel, width: x1 - x0, height: sockel }),
      s('path', { class: 'sz-leitung-grund', d: `M${x0 + 1} ${fuss - 3}H${x1}` }),
    );
    // Lichthöfe hinter den Fenstern (abends), dann Fenster, Tür
    const fenster = [
      [x0 + 14, traufe + 10, 24, 21], [x0 + 61, traufe + 10, 24, 21], [x0 + 108, traufe + 10, 24, 21],
      [x0 + 18, traufe + 38, 54, 26], [x0 + 112, traufe + 42, 12, 18],
    ];
    for (const [x, y, b, hh] of fenster) {
      g.append(s('ellipse', { class: 'sz-licht-hof', cx: x + b / 2, cy: y + hh / 2, rx: b * 0.95 + 6, ry: hh * 0.95 + 5, fill: `url(#${this._id}-schein)` }));
    }
    const hoefe = [...g.querySelectorAll('.sz-licht-hof')];
    fenster.forEach(([x, y, b, hh], i) => {
      g.append(
        s('rect', { class: 'sz-rahmen', x: x - 1.4, y: y - 1.4, width: b + 2.8, height: hh + 2.8, rx: 0.6 }),
        s('rect', { class: 'sz-glas', x, y, width: b, height: hh }),
        s('path', { class: 'sz-glas-glanz', d: `M${x} ${y + hh * 0.62}L${x + b * 0.5} ${y}L${x + b * 0.72} ${y}L${x} ${y + hh}Z` }),
      );
      const licht = this._fensterLicht(x, y, b, hh);
      licht.hof = hoefe[i];
      g.append(licht);
      if (b > 40) g.append(s('rect', { class: 'sz-rahmen', x: x + b / 2 - 0.7, y, width: 1.4, height: hh }));
      g.append(s('rect', { class: 'sz-fensterbank', x: x - 2.4, y: y + hh + 1.2, width: b + 4.8, height: 1.6 }));
    });
    // Tür
    g.append(
      s('rect', { class: 'sz-rahmen', x: x0 + 85.6, y: traufe + 35.6, width: 20.8, height: hoehe - 35.6 - sockel }),
      s('rect', { class: 'sz-tuer', x: x0 + 87, y: traufe + 37, width: 18, height: hoehe - 37 - sockel }),
      s('rect', { class: 'sz-glas', x: x0 + 89.5, y: traufe + 40, width: 3.4, height: 24 }),
      this._fensterLicht(x0 + 89.5, traufe + 40, 3.4, 24, 'sz-tuer-licht'),
      s('rect', { class: 'sz-griff', x: x0 + 101, y: traufe + 49, width: 1.4, height: 9, rx: 0.7 }),
    );
    // Schatten unter der Traufe (Dachüberstand)
    g.append(s('rect', { x: x0, y: traufe, width: x1 - x0, height: 14, fill: traufVerlauf }));
    // Lichtschein vor den Fenstern auf der Wiese (abends)
    this._scheine = s('g', { class: 'sz-lichtschein' },
      s('ellipse', { cx: x0 + 45, cy: fuss + 10, rx: 44, ry: 9, fill: `url(#${this._id}-schein)` }),
      s('ellipse', { cx: x0 + 96, cy: fuss + 9, rx: 20, ry: 6, fill: `url(#${this._id}-schein)` }));
    g.append(this._scheine);

    // Wechselrichter (Knoten aller Flüsse) an der Hausecke
    const { wr } = G;
    this._wrLed = s('circle', { class: 'sz-led', cx: wr.x + wr.b - 4, cy: wr.y + 4.2, r: 1.3 });
    g.append(
      s('rect', { class: 'sz-schatten', x: wr.x + 1.2, y: wr.y + 1.4, width: wr.b, height: wr.h, rx: 2, opacity: '.2' }),
      s('rect', { class: 'sz-geraet', x: wr.x, y: wr.y, width: wr.b, height: wr.h, rx: 2 }),
      s('rect', { class: 'sz-geraet-seite', x: wr.x, y: wr.y + wr.h - 4, width: wr.b, height: 4, rx: 1 }),
      s('rect', { class: 'sz-geraet-dunkel', x: wr.x + 3, y: wr.y + 3, width: 7, height: 2.4, rx: 0.8 }),
      this._wrLed,
    );

    // Wallbox an der Fassade links
    if (this._mitWallbox) {
      const w = G.wallbox;
      this._wallboxLed = s('circle', { class: 'sz-led sz-led-wallbox', cx: w.x + w.b / 2, cy: w.y + 4, r: 1.25 });
      const [px, py] = G.ladeport;
      g.append(
        s('rect', { class: 'sz-schatten', x: w.x + 1, y: w.y + 1.2, width: w.b, height: w.h, rx: 2, opacity: '.2' }),
        s('rect', { class: 'sz-geraet', x: w.x, y: w.y, width: w.b, height: w.h, rx: 2.2 }),
        s('rect', { class: 'sz-geraet-dunkel', x: w.x + 2.6, y: w.y + 7, width: w.b - 5.2, height: 3.2, rx: 1 }),
        this._wallboxLed,
        s('path', { class: 'sz-ladekabel', d: `M${w.x + w.b / 2} ${w.y + w.h}C${w.x + 4} ${w.y + w.h + 14} ${px + 9} ${py + 14} ${px} ${py}` }),
      );
    } else {
      this._wallboxLed = null;
    }

    // --- Dach: Vorderfläche mit PV-Modulen, Traufe, Ortgang
    g.append(
      s('polygon', { class: 'sz-dach-ort', points: punkte(D(W, 0), D(W, 1), hinten, [hinten[0], hinten[1] + 3.5], [D(W, 1)[0] + 0.6, D(W, 1)[1] + 3.5], [D(W, 0)[0], D(W, 0)[1] + 3.5]) }),
      s('polygon', { class: 'sz-dach', points: punkte(D(0, 0), D(W, 0), D(W, 1), D(0, 1)) }),
      s('polygon', { class: 'sz-dach-kante', points: punkte(D(0, 0), D(W, 0), [D(W, 0)[0], D(W, 0)[1] + 3.2], [D(0, 0)[0], D(0, 0)[1] + 3.2]) }),
      s('polygon', { class: 'sz-dach-first', points: punkte(D(0, 1), D(W, 1), [D(W, 1)[0], D(W, 1)[1] + 1.8], [D(0, 1)[0], D(0, 1)[1] + 1.8]) }),
    );
    // PV-Feld: 3 Reihen × 9 Module
    const feld = { u0: 9, u1: W - 9, w0: 0.1, w1: 0.93, reihen: 3, spalten: 9 };
    this._feld = feld;
    const zellen = [];
    const flaechen = [];
    const du = (feld.u1 - feld.u0) / feld.spalten;
    const dw = (feld.w1 - feld.w0) / feld.reihen;
    for (let r = 0; r < feld.reihen; r++) {
      for (let c = 0; c < feld.spalten; c++) {
        const ua = feld.u0 + c * du + 0.55;
        const ub = feld.u0 + (c + 1) * du - 0.55;
        const wa = feld.w0 + r * dw + 0.012;
        const wb = feld.w0 + (r + 1) * dw - 0.012;
        flaechen.push(`M${punkte(D(ua, wa), D(ub, wa), D(ub, wb), D(ua, wb)).replaceAll(' ', 'L')}Z`);
        const um = (ua + ub) / 2;
        zellen.push(`M${punkte(D(um, wa), D(um, wb)).replace(' ', 'L')}`);
        for (const t of [1 / 3, 2 / 3]) {
          const w = wa + (wb - wa) * t;
          zellen.push(`M${punkte(D(ua, w), D(ub, w)).replace(' ', 'L')}`);
        }
      }
    }
    const feldUmriss = punkte(D(feld.u0, feld.w0), D(feld.u1, feld.w0), D(feld.u1, feld.w1), D(feld.u0, feld.w1));
    this._modulLeuchten = s('polygon', { class: 'sz-modul-leuchten', points: feldUmriss, fill: `url(#${this._id}-leuchten)` });
    this._modulZellen = s('path', { class: 'sz-modul-zelle', d: zellen.join('') });
    g.append(s('g', { class: 'sz-module' },
      s('polygon', { class: 'sz-modul-fuge', points: punkte(D(feld.u0 - 1.2, feld.w0 - 0.02), D(feld.u1 + 1.2, feld.w0 - 0.02), D(feld.u1 + 1.2, feld.w1 + 0.02), D(feld.u0 - 1.2, feld.w1 + 0.02)) }),
      s('path', { class: 'sz-modul', d: flaechen.join('') }),
      s('polygon', { class: 'sz-modul-himmel', points: feldUmriss, fill: `url(#${this._id}-modul)` }),
      this._modulZellen,
      this._modulLeuchten,
      s('path', { class: 'sz-modul-rahmen', d: flaechen.join('') }),
    ));
    // Leitung vom Dach zum Wechselrichter
    g.append(s('rect', { class: 'sz-geraet-seite', x: wr.x + wr.b - 5.5, y: G.dachY + 2, width: 2.2, height: wr.y - G.dachY - 2 }));
    return g;
  }

  _fensterLicht(x, y, b, hh, extra = '') {
    const el = s('rect', { class: `sz-licht ${extra}`.trim(), x, y, width: b, height: hh });
    this._fenster.push(el);
    return el;
  }

  /** Pfade der Lichtpunkte (Bildkoordinaten). Alle Ströme treffen sich am Wechselrichter. */
  _bauePfade() {
    const { wr, fuss } = G;
    const unten = [wr.x + wr.b / 2, wr.y + wr.h];
    const rinne = fuss - 3;
    const pfade = {};
    // Dach → Wechselrichter: jeder Lichtpunkt startet woanders auf dem Modulfeld (siehe _dachPfad)
    const steig = wr.x + wr.b - 4.4;
    pfade.dach = { anzeige: linienzug([G.dach(G.dachBreite - 12, 0.02), [steig, G.dachY + 3], [steig, wr.y + 2]]) };
    pfade.steigleitung = [[steig, G.dachY + 3], [steig, wr.y + 2]];
    if (this._mitSpeicher) {
      const { a0, a1 } = G.speicher;
      const mitte = (a0 + a1) / 2;
      const zug = linienzug([unten, [unten[0], rinne], [G.x1, rinne], G.seite(mitte, 3), G.seite(mitte, 9)]);
      pfade.speicherLaden = { anzeige: zug, zug };
      pfade.speicherEntladen = { anzeige: zug, zug, rueckwaerts: true };
    }
    // Netz: unter der Wiese zum Mast, den Mast hinauf und in die Leitung hinaus
    const m = G.mast;
    const netz = linienzug([
      [unten[0] - 3, unten[1]], [unten[0] - 3, fuss + 5],
      ...bezier([unten[0] - 3, fuss + 5], [unten[0] + 30, fuss + 16], [m.x - 40, m.fuss + 14], [m.x, m.fuss - 1], 20).slice(1),
      [m.x, m.oben + 8], [m.x + 12, m.oben + 5], ...bezier([m.x + 12, m.oben + 5], [m.x + 20, m.oben + 10], [m.x + 26, m.oben + 12], [B + 4, m.oben + 13], 8).slice(1),
    ]);
    pfade.einspeisen = { anzeige: netz, zug: netz };
    pfade.bezug = { anzeige: netz, zug: netz, rueckwaerts: true };
    if (this._mitWallbox) {
      const w = G.wallbox;
      const [px, py] = G.ladeport;
      const zug = linienzug([
        [unten[0] - 6, unten[1]], [unten[0] - 6, rinne], [w.x + w.b / 2, rinne], [w.x + w.b / 2, w.y + w.h],
        ...bezier([w.x + w.b / 2, w.y + w.h], [w.x + 4, w.y + w.h + 14], [px + 9, py + 14], [px, py], 18).slice(1),
      ]);
      pfade.wallbox = { anzeige: zug, zug };
    }
    return pfade;
  }

  /** Eigener Weg eines Lichtpunkts vom Modulfeld zum Wechselrichter. */
  _dachPfad() {
    const f = this._feld;
    const u = f.u0 + 4 + Math.random() * (f.u1 - f.u0 - 8);
    const w = f.w0 + 0.1 + Math.random() * (f.w1 - f.w0 - 0.14);
    const start = G.dach(u, w);
    const [ecke, unten] = this._pfade.steigleitung;
    return linienzug([start, ...bezier(start, [start[0] + 6, start[1] + 18], [ecke[0] - 10, ecke[1] - 4], ecke, 10).slice(1), unten]);
  }

  // --------------------------------------------------------------------- Himmel & Licht
  _zeichneHimmel(jetzt) {
    if (!this._wurzel) return;
    const { _breite: br, _laenge: la } = this;
    const sonne = sonnenstand(jetzt, br, la);
    const zeiten = sonnenzeiten(jetzt, br, la);
    const kulmination = sonnenstand(zeiten.mittag, br, la).hoehe;
    const abend = stufe(150, 210, sonne.azimut);
    const hoehe = sonne.hoehe;
    const dunkelModus = this._dunkelModus;
    const live = this._live;
    const kwp = Number(this._anlage.leistung_kwp);
    // Wolken: Heuristik aus PV-Leistung und Klarhimmel-Erwartung (nur bei frischen Werten)
    const wolkenZiel = live && !live.veraltet ? bewoelkungAus(n0(live.pv_kw), hoehe, sonne.azimut, kwp) : 0;
    const wolken = wolkenZiel;
    this._bewoelkung = wolken;

    // --- Himmelsfarben
    let [oben, mitte, unten] = auswerten(HIMMEL_MORGEN, hoehe).map((f, i) => mische(f, auswerten(HIMMEL_ABEND, hoehe)[i], abend));
    const tag = stufe(-6, 8, hoehe);
    if (dunkelModus) {
      const k = 0.62 * stufe(-8, 6, hoehe);
      [oben, mitte, unten] = [oben, mitte, unten].map((f) => mische(f, mal(f, DUNKEL_KUEHL), k));
    }
    if (wolken > 0) {
      const grau = dunkelModus ? GRAU_HIMMEL_DUNKEL : GRAU_HIMMEL;
      const k = wolken * 0.82 * tag;
      [oben, mitte, unten] = [oben, mitte, unten].map((f, i) => mische(f, grau[i], k));
    }

    // --- Sonne auf ihrem Tagesbogen
    let sonnenPunkt = null;
    if (zeiten.aufgang && zeiten.untergang && hoehe > -3) {
      const anteil = (jetzt - zeiten.aufgang) / (zeiten.untergang - zeiten.aufgang);
      sonnenPunkt = bogenPunkt(anteil, hoehe, kulmination);
    } else if (!zeiten.aufgang && hoehe > 0) {
      sonnenPunkt = bogenPunkt(klemme((sonne.azimut - 45) / 270), hoehe, kulmination);   // Mitternachtssonne
    }
    // Schein am Horizont: auch kurz nach Untergang bzw. vor Aufgang auf der richtigen Seite
    const scheinX = sonnenPunkt ? sonnenPunkt[0] : abend > 0.5 ? BOGEN.rechts - 10 : BOGEN.links + 10;
    // tief am Horizont, solange die Sonne unten ist; dann wandert der Schein mit ihr (ohne Sprung)
    const scheinY = sonnenPunkt
      ? BOGEN.horizont + (Math.min(sonnenPunkt[1], BOGEN.horizont) - BOGEN.horizont) * stufe(-3, 2, hoehe)
      : BOGEN.horizont;
    const daemmerung = stufe(-9, -1, hoehe) * (1 - stufe(4, 16, hoehe));
    const scheinFarbe = mische(rgb('#FFD9A0'), rgb(abend > 0.5 ? '#FF7A3D' : '#FF9A8A'), stufe(10, -2, hoehe));
    const scheinAlpha = (0.55 * daemmerung + 0.35 * stufe(0, 12, hoehe) * (1 - stufe(30, 60, hoehe))) * (1 - wolken * 0.8);
    const nacht = 1 - stufe(-14, -6, hoehe);
    const schichten = [];
    if (sonnenPunkt && hoehe > -1) {
      const a = (0.42 + 0.25 * (1 - stufe(5, 40, hoehe))) * (1 - wolken * 0.7);
      schichten.push(`radial-gradient(circle at ${r1((sonnenPunkt[0] / B) * 100)}% ${r1((sonnenPunkt[1] / H) * 100)}%, ${text(mische(rgb('#FFF3C8'), scheinFarbe, 0.5), a)} 0%, ${text(scheinFarbe, 0)} 30%)`);
    }
    if (scheinAlpha > 0.01) {
      schichten.push(`radial-gradient(ellipse 70% 32% at ${r1((scheinX / B) * 100)}% ${r1((scheinY / H) * 100)}%, ${text(scheinFarbe, scheinAlpha)} 0%, ${text(scheinFarbe, 0)} 100%)`);
    }
    if (nacht > 0.05) {
      // Milchstraße, nur in tiefer Nacht und ohne Wolken
      schichten.push(`linear-gradient(118deg, transparent 22%, rgb(190 200 255 / ${r1(0.07 * nacht * 100) / 100}) 38%, rgb(255 240 230 / ${r1(0.05 * nacht * 100) / 100}) 44%, transparent 58%)`);
    }
    schichten.push(`linear-gradient(180deg, ${text(oben)} 0%, ${text(mitte)} 34%, ${text(unten)} 58%, ${text(unten)} 100%)`);
    this._himmel.setAttribute('style', `background-image: ${schichten.join(', ')}`);

    // --- Sterne
    const sterne = nacht * (1 - wolken) * (dunkelModus ? 1 : 0.95);
    for (const ebene of this._sterne) {
      ebene.setAttribute('style', `opacity: ${r1(sterne * 100) / 100}; --sz-sterne-max: ${r1(sterne * 100) / 100}`);
      ebene.classList.toggle('aus', sterne < 0.01);
    }

    // --- Sonnenscheibe
    if (sonnenPunkt) {
      const tief = 1 - stufe(2, 22, hoehe);
      const kern = mische(rgb('#FFE680'), rgb('#FF9A4A'), tief);
      const rand = mische(rgb('#FFC94D'), rgb('#F26A3A'), tief);
      const deckkraft = (1 - wolken * 0.85) * stufe(-2.5, 0.5, hoehe);
      const strahlen = (1 - wolken) * stufe(1, 12, hoehe) * (dunkelModus ? 0.55 : 0.8);
      this._sonne.setAttribute('style', [
        `left: ${r1((sonnenPunkt[0] / B) * 100)}%`, `top: ${r1((sonnenPunkt[1] / H) * 100)}%`,
        `opacity: ${r1(deckkraft * 100) / 100}`,
        `--sz-sonne-kern: ${text(kern)}`, `--sz-sonne-rand: ${text(rand)}`,
        `--sz-sonne-hof: ${text(mische(rgb('#FFF0B8'), rgb('#FFB070'), tief), 0.5 + 0.2 * tief)}`,
        `--sz-sonne-schein: ${text(mische(rgb('#FFE7A0'), rgb('#FF9A50'), tief), 0.9)}`,
        `--sz-strahlen: ${r1(strahlen * 100) / 100}`,
        `--sz-strahl-farbe: ${text(mische(rgb('#FFF6D8'), rgb('#FFC890'), tief))}`,
      ].join('; '));
      // unsichtbare Teile nicht animieren (spart Arbeit im Compositor)
      this._sonne.classList.toggle('ist-weg', deckkraft < 0.01);
      this._sonne.classList.toggle('ohne-strahlen', strahlen < 0.02);
    } else {
      this._sonne.setAttribute('style', 'opacity: 0');
      this._sonne.classList.add('ist-weg', 'ohne-strahlen');
    }

    // --- Mond (echte Phase, auf seinem eigenen Bogen, wenn er über dem Horizont steht)
    const mb = mondBogen(jetzt, br, la);
    if (mb && mb.hoehe > -1) {
      const p = bogenPunkt(mb.anteil, mb.hoehe, mb.maxHoehe);
      const phase = mondphase(jetzt);
      // am Taghimmel blass; schmale Sicheln gehen im hellen Himmel unter (wie draußen)
      const amTag = tag * (1 - stufe(0.15, 0.45, phase.anteil));
      const sichtbarkeit = (0.3 + 0.7 * (1 - tag)) * (1 - amTag) * (1 - wolken * 0.9) * stufe(-1, 1.5, mb.hoehe);
      this._zeichneMond(phase);
      this._mond.setAttribute('style', `left: ${r1((p[0] / B) * 100)}%; top: ${r1((p[1] / H) * 100)}%; opacity: ${r1(sichtbarkeit * 100) / 100}`);
    } else {
      this._mond.setAttribute('style', 'opacity: 0');
    }

    // --- Licht auf Bergen und Vordergrund
    let licht = mische(auswerten(LICHT_MORGEN, hoehe)[0], auswerten(LICHT_ABEND, hoehe)[0], abend);
    if (dunkelModus) licht = mische(licht, mal(licht, DUNKEL_LICHT), stufe(-8, 6, hoehe));
    if (wolken > 0) licht = mische(licht, mal(rgb('#DCDFE3'), licht.map((c) => Math.max(c, 200))), wolken * 0.55 * tag);
    const gluehen = Math.max(0, 1 - Math.abs(hoehe - 1.5) / 6.5) * (1 - wolken);
    const winter = this._istWinter(jetzt);
    const var_ = [];
    const setze = (name, farbe, alpha = 1) => var_.push(`--sz-${name}: ${text(farbe, alpha)}`);
    const grund = { ...GRUND, ...(winter ? GRUND_WINTER : {}) };
    for (const [name, hex] of Object.entries(grund)) setze(name, mal(rgb(hex), licht));
    setze('berg-fern', mische(mal(BERG.fern, licht), unten, 0.45));
    setze('berg-fern-licht', mische(mische(mal(BERG.fernLicht, licht), unten, 0.38), ALPENGLUEHEN, gluehen * 0.35));
    const schnee = mische(mische(mal(BERG.schnee, licht.map((c) => Math.min(255, c * 1.08))), unten, 0.18), ALPENGLUEHEN, gluehen * 0.7);
    setze('schnee', schnee);
    setze('schnee-schatten', mische(mische(mal(BERG.schneeSchatten, licht), unten, 0.3), mal(ALPENGLUEHEN, [200, 190, 220]), gluehen * 0.4));
    setze('berg-mitte', mische(mal(BERG.mitte, licht), unten, 0.24));
    setze('wald', mische(mal(BERG.wald, licht), unten, 0.16));
    setze('berg-nah', mische(mal(BERG.nah, licht), unten, 0.1));
    setze('dunst', unten, 0.32 + wolken * 0.2);
    setze('dorf-wand', mische(mal(rgb('#ECE4D3'), licht), unten, 0.32));
    setze('dorf-dach', mische(mal(rgb('#8E4F3C'), licht), unten, 0.32));
    const wolkeHell = mische(mische(rgb('#FFFFFF'), unten, 0.12), mal(rgb('#FFFFFF'), licht), 0.6);
    setze('wolke-hell', wolken > 0.6 ? mische(wolkeHell, rgb(dunkelModus ? '#7D8794' : '#C3C9D0'), (wolken - 0.6) * 1.6) : wolkeHell);
    setze('wolke-schatten', mische(mal(rgb('#B8C2CF'), licht), unten, 0.2));
    // Abend: warmes Fensterlicht, mehr Fenster bei mehr Verbrauch
    const dunkelheit = 1 - stufe(-5, 5, hoehe);
    var_.push(`--sz-licht: ${r1((0.2 + 0.8 * dunkelheit) * 100) / 100}`);
    var_.push(`--sz-fensterlicht: ${FENSTERLICHT}`);
    var_.push(`--sz-pfeil-rand: ${dunkelModus || hoehe < 1 ? '#0E1512' : '#FFFFFF'}`);
    this._wurzel.setAttribute('style', var_.join('; '));
    this._dunkel = dunkelModus || hoehe < 1;
    this._wurzel.classList.toggle('ist-dunkel', this._dunkel);
    this._wurzel.classList.toggle('ist-nacht', hoehe < -4);
    this._dunkelheit = dunkelheit;
    this._sonnenHoehe = hoehe;
    this._sonnenX = sonnenPunkt ? sonnenPunkt[0] : scheinX;

    // Fenster: abends leuchten so viele, wie der Verbrauch hergibt
    this._setzeFensterLicht();
    // Blumen auf der Wiese von April bis September
    const monat = Number(new Intl.DateTimeFormat('en', { timeZone: 'Europe/Vienna', month: 'numeric' }).format(jetzt));
    this._vorne.querySelector('.sz-blumen')?.setAttribute('visibility', monat >= 4 && monat <= 9 ? 'visible' : 'hidden');
    // Schnee nur im Winterhalbjahr auf den Gipfeln
    for (const el of this._berge.querySelectorAll('.sz-schnee-gruppe')) el.setAttribute('visibility', winter || this._istSchneezeit(jetzt) ? 'visible' : 'hidden');
    // Wolken ein- und ausblenden
    const anzahl = Math.round(wolken * this._wolkenListe.length + (wolken > 0.12 ? 0.5 : 0));
    this._wolkenListe.forEach((el, i) => {
      el.style.setProperty('opacity', i < anzahl ? String(r1((0.55 + 0.4 * wolken) * 100) / 100) : '0');
      // ausgeblendete Wolken ziehen nicht weiter (erst nach dem Ausblenden anhalten)
      clearTimeout(this._wolkenHalt[i]);
      if (i < anzahl) el.classList.remove('aus');
      else if (!el.classList.contains('aus')) this._wolkenHalt[i] = setTimeout(() => el.classList.add('aus'), 2100);
    });
    // Schatten des Hauses: weg von der Sonne, länger bei tiefer Sonne
    this._setzeSchatten();
    // Module leuchten bei Sonne
    this._setzeModulLeuchten();
    this._sprites.clear();
  }

  _istWinter(jetzt) {
    const m = Number(new Intl.DateTimeFormat('en', { timeZone: 'Europe/Vienna', month: 'numeric' }).format(jetzt));
    return m === 12 || m <= 2;
  }
  _istSchneezeit(jetzt) {
    const m = Number(new Intl.DateTimeFormat('en', { timeZone: 'Europe/Vienna', month: 'numeric' }).format(jetzt));
    return m >= 11 || m <= 5;
  }

  _zeichneMond({ phase, anteil }) {
    const schluessel = Math.round(phase * 200);
    if (this._mondSchluessel === schluessel) return;
    this._mondSchluessel = schluessel;
    const r = 10;
    const c = 12;
    const rx = r1(Math.abs(Math.cos(phase * 2 * Math.PI)) * r);
    const zunehmend = phase < 0.5;
    const sichel = anteil < 0.5;
    // beleuchtete Hälfte (rechts bei zunehmendem Mond) plus Schattengrenze als Halbellipse
    const rand = zunehmend ? `A${r} ${r} 0 0 1 ${c} ${c + r}` : `A${r} ${r} 0 0 0 ${c} ${c + r}`;
    const grenzeRichtung = zunehmend ? (sichel ? 0 : 1) : (sichel ? 1 : 0);
    const d = `M${c} ${c - r}${rand}A${rx} ${r} 0 0 ${grenzeRichtung} ${c} ${c - r}Z`;
    const kid = `${this._id}-mond`;
    this._mond.replaceChildren(s('svg', { viewBox: '0 0 24 24' },
      s('defs', {}, s('radialGradient', { id: `${kid}-schein` },
        s('stop', { offset: '0', 'stop-color': '#E8ECFF', 'stop-opacity': '.32' }),
        s('stop', { offset: '1', 'stop-color': '#E8ECFF', 'stop-opacity': '0' })),
      s('clipPath', { id: `${kid}-hell` }, s('path', { d }))),
      s('circle', { cx: c, cy: c, r: 26, fill: `url(#${kid}-schein)`, opacity: r1(0.35 + 0.65 * anteil) }),
      s('circle', { class: 'sz-mond-dunkel', cx: c, cy: c, r }),
      s('path', { class: 'sz-mond-hell', d }),
      s('g', { 'clip-path': `url(#${kid}-hell)` },
        s('circle', { class: 'sz-mond-krater', cx: 9, cy: 9, r: 2.2 }),
        s('circle', { class: 'sz-mond-krater', cx: 15.5, cy: 14.5, r: 2.8 }),
        s('circle', { class: 'sz-mond-krater', cx: 10.5, cy: 16.5, r: 1.4 }),
        s('circle', { class: 'sz-mond-krater', cx: 16, cy: 7.5, r: 1.2 }))));
  }

  _setzeFensterLicht() {
    const l = this._live;
    const verbrauch = l ? n0(l.haus_kw) : 0.4;
    const fenster = (this._fenster || []).filter((el) => !el.classList.contains('sz-tuer-licht'));
    const tuer = (this._fenster || []).find((el) => el.classList.contains('sz-tuer-licht'));
    // Annahme fürs Bild: je 0,35 kW ein Fenster mehr hell, mindestens eines (abends ist jemand zu Hause)
    const anzahl = Math.max(1, Math.min(fenster.length, Math.round(verbrauch / 0.35)));
    const reihenfolge = [4, 1, 5, 0, 3, 2];   // Panoramafenster zuerst, dann oben Mitte, Seite, …
    const an = this._dunkelheit > 0.15;
    fenster.forEach((el, i) => {
      const hell = an && reihenfolge.indexOf(i) < anzahl;
      el.classList.toggle('an', hell);
      el.hof?.classList.toggle('an', hell);
    });
    tuer?.classList.toggle('an', an);
    if (this._scheine) this._scheine.setAttribute('style', `opacity: ${r1(this._dunkelheit * (an ? 1 : 0) * 100) / 100}`);
  }

  _setzeSchatten() {
    if (!this._schatten) return;
    const hoehe = this._sonnenHoehe ?? 30;
    const sichtbar = stufe(-1, 5, hoehe) * (1 - (this._bewoelkung || 0) * 0.85);
    // Die Sonne steht hinter dem Haus: der Schatten fällt nach vorne und weg von ihr, tiefe Sonne → länger
    const richtung = klemme((200 - (this._sonnenX ?? 200)) / 170, -1, 1);
    const laenge = klemme(8 / Math.tan((Math.max(hoehe, 3) * Math.PI) / 180), 6, 40);
    this._schatten.setAttribute('cx', r1(234 + richtung * laenge * 1.6));
    this._schatten.setAttribute('cy', r1(G.fuss + 4 + laenge * 0.22));
    this._schatten.setAttribute('rx', r1(122 + Math.abs(richtung) * laenge * 0.8));
    this._schatten.setAttribute('ry', r1(9 + laenge * 0.32));
    this._schatten.setAttribute('style', `opacity: ${r1(sichtbar * 100) / 100}`);
  }

  _setzeModulLeuchten() {
    const l = this._live;
    const kwp = Number(this._anlage.leistung_kwp) || 10;
    const anteil = l && !l.veraltet ? klemme(n0(l.pv_kw) / (kwp * 0.7)) : 0;
    this._sonnig = anteil;
    // Module leuchten mit der Leistung: sanfter Schimmer, hellere Zellraster
    if (this._modulLeuchten) this._modulLeuchten.setAttribute('style', `opacity: ${anteil > 0.02 ? r1((0.12 + 0.5 * anteil) * 100) / 100 : 0}`);
    if (this._modulZellen) this._modulZellen.setAttribute('style', `--sz-zellen: ${r1(anteil * 100) / 100}`);
  }

  // --------------------------------------------------------------------- Flüsse
  _setzeFluesse() {
    const l = this._live;
    const teile = l ? aufteilen(l) : null;
    for (const k of STROEME) {
      const pfad = this._pfade[k];
      let st = this._stroeme[k];
      if (!pfad) { delete this._stroeme[k]; continue; }
      if (!st) {
        st = { name: k, ziel: 0, ist: 0, sicht: 0, mix: [['solar', 1]], teile: [], akku: Math.random() };
        this._stroeme[k] = st;
      }
      const t = teile?.[k];
      st.ziel = t && t.kw >= AN ? t.kw : 0;
      if (t?.mix?.length) st.mix = t.mix;
      if (!this._aktiv || this._reduziert) {
        st.ist = st.ziel;
        st.sicht = st.ziel > 0 ? 1 : 0;
      }
    }
    // Leitungen leuchten in der Farbe der Hauptquelle; Pfeil (nur ohne Bewegung) zeigt die Richtung.
    // Laden/Entladen bzw. Einspeisen/Bezug teilen sich eine Leitung: angezeigt wird der aktive Fluss.
    const aktivAuf = (k) => !!l && (this._stroeme[k]?.ziel || 0) > 0;
    const zeigen = {
      dach: aktivAuf('dach'),
      speicherLaden: aktivAuf('speicherLaden'),
      speicherEntladen: aktivAuf('speicherEntladen') && !aktivAuf('speicherLaden'),
      einspeisen: aktivAuf('einspeisen'),
      bezug: aktivAuf('bezug') && !aktivAuf('einspeisen'),
      wallbox: aktivAuf('wallbox'),
    };
    for (const [k, lt] of Object.entries(this._leitungen)) {
      const st = this._stroeme[k];
      const pfad = this._pfade[k];
      const an = !!zeigen[k];
      const name = hauptfarbe(st?.mix || [['solar', 1]]);
      const farbe = `--sz-farbe: var(--${name}, ${TOKEN_ERSATZ[name]})`;
      for (const el of [lt.hof, lt.linie, lt.pfeil]) {
        el.classList.toggle('an', an);
        el.setAttribute('style', farbe);
      }
      if (an) {
        // Pfeil in die Mitte des Pfads, in Flussrichtung gedreht
        const zug = pfad.zug || pfad.anzeige;
        const s0 = zug.laenge * (k === 'dach' ? 0.5 : 0.56);
        const a = zug.punkt(Math.max(0, s0 - 2), [0, 0]);
        const b = zug.punkt(Math.min(zug.laenge, s0 + 2), [0, 0]);
        let winkel = (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
        if (pfad.rueckwaerts) winkel += 180;
        const m = zug.punkt(s0, [0, 0]);
        lt.pfeil.setAttribute('transform', `translate(${r1(m[0])} ${r1(m[1])}) rotate(${r1(winkel)})`);
      }
    }
    // Geräte-LEDs, Auto, Speicherstand
    const pv = l ? n0(l.pv_kw) : 0;
    this._wrLed?.classList.toggle('an', !!l && pv >= AN);
    const wb = l ? n0(l.wallbox_kw) : 0;
    this._laedtAuto = !!l && wb >= AN;
    this._wallboxLed?.classList.toggle('an', this._laedtAuto);
    if (this._autoStreifen) this._autoStreifen.setAttribute('style', `opacity: ${this._laedtAuto ? 0.95 : 0}`);
    if (this._speicherFuellung) {
      const soc = l && istZahl(l.speicher_soc) ? klemme(l.speicher_soc / 100) : 0;
      this._speicherFuellung.setAttribute('style', `transform: scaleY(${r1(soc * 1000) / 1000})`);
      this._speicherLed?.classList.toggle('an', !!l && (n0(l.speicher_laden_kw) >= AN || n0(l.speicher_entladen_kw) >= AN));
    }
    this._setzeModulLeuchten();
    this._setzeFensterLicht();
    if (!this._aktiv) this._leereCanvas();
    // Beim ersten Mal nicht leer anfangen: Fluss vorlaufen lassen
    if (this._aktiv && !this._reduziert && !this._vorgelaufen) {
      this._vorgelaufen = true;
      for (const st of Object.values(this._stroeme)) { st.ist = st.ziel; st.sicht = st.ziel > 0 ? 1 : 0; }
      for (let i = 0; i < 150; i++) this._bewege(1 / 30);
    }
    if (!this._aktiv) this._vorgelaufen = false;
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

    c.netz.name.textContent = leer ? 'Netz' : einsp >= AN ? 'Einspeisung' : bezug >= AN ? 'Netzbezug' : 'Netz';
    const netz = leer ? NaN : einsp >= AN ? einsp : bezug >= AN ? bezug : 0;
    c.wallbox.el.hidden = !this._mitWallbox;
    c.wallbox.name.textContent = !leer && wb >= AN ? 'Auto lädt' : 'Wallbox';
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
  _pruefeSchleife() {
    if (!this._wurzel) return;
    const sichtbar = this._sichtbar === true && document.visibilityState === 'visible';
    this._wurzel.classList.toggle('ist-pausiert', !sichtbar);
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
    if (this._sichtbar === true && document.visibilityState === 'visible' && !this._reduziert && (this._aktiv || this._zaehlen !== null)) {
      this._raf = requestAnimationFrame(this._schritt);
    }
  }

  _bewege(dt) {
    const glaetten = 1 - Math.exp(-dt / 0.7);
    for (const st of Object.values(this._stroeme)) {
      st.ist += (st.ziel - st.ist) * glaetten;
      st.sicht += ((st.ziel > 0 ? 1 : 0) - st.sicht) * (1 - Math.exp(-dt / 0.45));
      const pfad = this._pfade[st.name];
      if (st.ziel > 0) {
        st.akku += rate(st.ist) * (st.name === 'dach' ? 1.25 : 1) * dt;
        while (st.akku >= 1) {
          st.akku -= 1;
          const zug = st.name === 'dach' ? this._dachPfad() : pfad.zug;
          st.teile.push({
            s: 0,
            v: tempo(st.ist) * (0.9 + Math.random() * 0.2),
            zug,
            farbe: this._waehleFarbe(st.mix),
            g: 0.85 + Math.random() * 0.35,
            rueck: !!pfad.rueckwaerts,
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
      if (st.teile.length > 140) st.teile.splice(0, st.teile.length - 140);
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
    this._sprites.clear();
  }

  _leereCanvas() {
    const { b, h: hh } = this._groesse;
    if (b && hh) this._ctx.clearRect(0, 0, b, hh);
  }

  _farbeVon(name) {
    let f = this._tokens.get(name);
    if (!f) {
      f = leseFarbe(getComputedStyle(this._wurzel).getPropertyValue(`--${name}`)) || rgb(TOKEN_ERSATZ[name]);
      this._tokens.set(name, f);
    }
    return f;
  }

  /** Vorgerenderter Leuchtpunkt je Farbe (schneller als Verläufe pro Bild). */
  _sprite(name) {
    let sp = this._sprites.get(name);
    if (sp) return sp;
    const groesse = 64;
    const cv = document.createElement('canvas');
    cv.width = groesse;
    cv.height = groesse;
    const x = cv.getContext('2d');
    const f = name === 'sonnenlicht' ? rgb('#FFD66B') : this._farbeVon(name);
    const hell = mische(f, [255, 255, 255], this._dunkel ? 0.55 : 0.35);
    const g = x.createRadialGradient(groesse / 2, groesse / 2, 0, groesse / 2, groesse / 2, groesse / 2);
    g.addColorStop(0, text(mische(hell, [255, 255, 255], 0.6)));
    g.addColorStop(0.14, text(hell));
    g.addColorStop(0.3, text(f, this._dunkel ? 0.85 : 1));
    g.addColorStop(0.5, text(f, this._dunkel ? 0.32 : 0.34));
    g.addColorStop(1, text(f, 0));
    x.fillStyle = g;
    x.fillRect(0, 0, groesse, groesse);
    sp = cv;
    this._sprites.set(name, sp);
    return sp;
  }

  _zeichne() {
    const ctx = this._ctx;
    const { b, h: hh } = this._groesse;
    if (!b || !hh) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, b, hh);
    // Bild füllt die Fläche wie das SVG (slice); Seitenverhältnis ist ohnehin fest
    const massstab = Math.max(b / B, hh / H);
    ctx.setTransform(massstab, 0, 0, massstab, (b - B * massstab) / 2, (hh - H * massstab) / 2);

    this._zeichneBesuch(ctx);
    // Glanz, der über die Module wandert (nur bei kräftiger Sonne)
    if (this._sonnig > 0.25 && this._sonnenHoehe > 3) this._zeichneGlanz(ctx);
    // Auto pulsiert beim Laden
    if (this._laedtAuto) this._zeichneLadepuls(ctx);

    ctx.globalCompositeOperation = this._dunkel ? 'lighter' : 'source-over';
    const p = this._tmp;
    for (const st of Object.values(this._stroeme)) {
      if (!st.teile.length) continue;
      const sicht = st.sicht;
      for (const t of st.teile) {
        const L = t.zug.laenge;
        const pos = t.rueck ? L - t.s : t.s;
        const ein = Math.min(1, t.s / 9) * Math.min(1, (L - t.s) / 12);
        const alpha = ein * sicht;
        if (alpha < 0.02) continue;
        const sp = this._sprite(t.farbe);
        // auf dem Dach: warmes Sonnenlicht, das auf dem Weg zum Wechselrichter zu grünem Strom wird
        const licht = st.name === 'dach' ? 1 - stufe(0.3, 0.72, t.s / L) : 0;
        const spLicht = licht > 0.02 ? this._sprite('sonnenlicht') : null;
        // Schweif: vier kleiner werdende Punkte hinter dem Kopf
        for (let k = 4; k >= 1; k--) {
          const sk = t.rueck ? pos + k * 2.8 : pos - k * 2.8;
          if (sk < 0 || sk > L) continue;
          t.zug.punkt(sk, p);
          const r = 5.6 * t.g * (1 - k * 0.16);
          const a = alpha * (0.62 - k * 0.12);
          if (licht < 0.98) { ctx.globalAlpha = a * (1 - licht); ctx.drawImage(sp, p[0] - r, p[1] - r, r * 2, r * 2); }
          if (spLicht) { ctx.globalAlpha = a * licht; ctx.drawImage(spLicht, p[0] - r, p[1] - r, r * 2, r * 2); }
        }
        t.zug.punkt(pos, p);
        const r = 6.4 * t.g;
        if (licht < 0.98) { ctx.globalAlpha = alpha * (1 - licht); ctx.drawImage(sp, p[0] - r, p[1] - r, r * 2, r * 2); }
        if (spLicht) { ctx.globalAlpha = alpha * licht; ctx.drawImage(spLicht, p[0] - r, p[1] - r, r * 2, r * 2); }
      }
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
  }

  /** Kleine Überraschungen: ab und zu ein Vogelschwarm am Tag, eine Sternschnuppe in klarer Nacht. */
  _zeichneBesuch(ctx) {
    const hoehe = this._sonnenHoehe ?? 0;
    const klar = (this._bewoelkung || 0) < 0.6;
    if (!this._besuch) {
      if (this._naechsterBesuch === undefined) this._naechsterBesuch = this._zeit + 8 + Math.random() * 10;
      if (this._zeit < this._naechsterBesuch) return;
      this._naechsterBesuch = this._zeit + 35 + Math.random() * 40;
      if (hoehe > 4 && klar) {
        const links = Math.random() < 0.5;
        this._besuch = { art: 'voegel', start: this._zeit, dauer: 16, links, y: 120 + Math.random() * 70, n: 3 + Math.floor(Math.random() * 3) };
      } else if (hoehe < -10 && klar) {
        this._besuch = { art: 'schnuppe', start: this._zeit, dauer: 0.9, x: 60 + Math.random() * 260, y: 30 + Math.random() * 90 };
      } else return;
    }
    const b = this._besuch;
    const t = (this._zeit - b.start) / b.dauer;
    if (t >= 1) { this._besuch = null; return; }
    ctx.save();
    if (b.art === 'voegel') {
      ctx.strokeStyle = this._dunkel ? 'rgb(20 24 36 / .55)' : 'rgb(38 46 58 / .55)';
      ctx.lineWidth = 0.9;
      ctx.lineCap = 'round';
      for (let i = 0; i < b.n; i++) {
        const x0 = b.links ? -20 - i * 9 : B + 20 + i * 9;
        const x = x0 + (b.links ? 1 : -1) * t * (B + 60);
        const y = b.y + (i % 2 ? 5 : -2) * Math.min(i, 2) + Math.sin(this._zeit * 0.8 + i) * 2;
        const schlag = Math.sin(this._zeit * 9 + i * 1.7);
        const spann = 3.6 - i * 0.2;
        ctx.beginPath();
        ctx.moveTo(x - spann, y - 1.2 - schlag * 1.6);
        ctx.quadraticCurveTo(x - spann * 0.45, y - 1.1, x, y);
        ctx.quadraticCurveTo(x + spann * 0.45, y - 1.1, x + spann, y - 1.2 - schlag * 1.6);
        ctx.stroke();
      }
    } else {
      const e = glatt(t);
      const x = b.x + e * 70;
      const y = b.y + e * 34;
      const g = ctx.createLinearGradient(x, y, x - 34, y - 16);
      const a = Math.sin(Math.PI * t);
      g.addColorStop(0, `rgb(255 255 255 / ${(0.9 * a).toFixed(3)})`);
      g.addColorStop(1, 'rgb(255 255 255 / 0)');
      ctx.strokeStyle = g;
      ctx.lineWidth = 1.1;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(x - 34, y - 16);
      ctx.lineTo(x, y);
      ctx.stroke();
    }
    ctx.restore();
  }

  _zeichneGlanz(ctx) {
    const periode = 7;
    const phase = (this._zeit % periode) / 2.2;   // 2,2 s Glanz, dann Pause
    if (phase > 1) return;
    const f = this._feld;
    const D = G.dach;
    const a = D(f.u0, f.w1);
    const bb = D(f.u1, f.w0);
    ctx.save();
    ctx.beginPath();
    const ecken = [D(f.u0, f.w0), D(f.u1, f.w0), D(f.u1, f.w1), D(f.u0, f.w1)];
    ctx.moveTo(ecken[0][0], ecken[0][1]);
    for (let i = 1; i < 4; i++) ctx.lineTo(ecken[i][0], ecken[i][1]);
    ctx.closePath();
    ctx.clip();
    const x = a[0] + (bb[0] - a[0] + 60) * glatt(phase) - 30;
    const g = ctx.createLinearGradient(x - 26, a[1], x + 26, bb[1]);
    const staerke = 0.32 * this._sonnig;
    g.addColorStop(0, 'rgb(255 255 255 / 0)');
    g.addColorStop(0.5, `rgb(255 255 255 / ${staerke.toFixed(3)})`);
    g.addColorStop(1, 'rgb(255 255 255 / 0)');
    ctx.fillStyle = g;
    ctx.fillRect(G.dachL, G.giebel[1] - 4, G.dachBreite + G.rdx + 4, G.dachY - G.giebel[1] + 8);
    ctx.restore();
  }

  _zeichneLadepuls(ctx) {
    const { x, y } = G.auto;
    const puls = 0.5 + 0.5 * Math.sin(this._zeit * 2 * Math.PI / 1.8);
    const f = this._farbeVon('wallbox');
    ctx.save();
    ctx.globalCompositeOperation = this._dunkel ? 'lighter' : 'source-over';
    const cx = x + 42;
    const cy = y + 22;
    const g = ctx.createRadialGradient(cx, cy, 4, cx, cy, 52);
    g.addColorStop(0, text(f, 0.2 + 0.22 * puls));
    g.addColorStop(1, text(f, 0));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.ellipse(cx, cy, 54, 26, 0, 0, Math.PI * 2);
    ctx.fill();
    const [px, py] = G.ladeport;
    const r = 3 + 2.5 * puls;
    const k = ctx.createRadialGradient(px, py, 0, px, py, r * 2);
    k.addColorStop(0, text(mische(f, [255, 255, 255], 0.6), 0.95));
    k.addColorStop(1, text(f, 0));
    ctx.fillStyle = k;
    ctx.beginPath();
    ctx.arc(px, py, r * 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  _neuZeichnen() {
    if (!this._wurzel) return;
    this.aktualisiere(this._live, { jetzt: new Date(Date.now() + this._versatz) });
  }
}
