/* FIX PV Energie-App – „Ihr Solarjahr" als Story (Design-Runde „professionell, futuristisch, edel")

   Leitidee „Energie als Licht": eine ruhige, fast schwarze Bühne, nur die Energie leuchtet. Herzstück ist
   das „Sonnenjahr“ – Datenkunst statt Illustration: jeder Tag des Jahres ein feiner Lichtstrahl auf einem
   Kreis (1. Jänner oben, im Uhrzeigersinn), Länge nach Tagesertrag, Helligkeit nach Wert. Der Kreis ist
   ein gemeinsames Bühnenelement: Er baut sich im Intro in einer Umdrehung auf, trägt dann die Jahreszahl,
   die Jahressumme und den stärksten Tag (beschriftet) und tritt danach zurück. Die übrigen Folien sind
   typografisch: zwölf schlanke Monatsbalken, ein präziser Ring für die Autarkie, der Vorteil in Euro mit
   seinen zwei Quellen, das eingesparte CO₂ als ruhige Punktmatrix (zwölf Spalten, jeder Punkt gleich groß
   und eine feste, runde Menge). Zum Schluss Dank, Zahlen und ein Teilbild (dunkles Poster mit dem
   Sonnenjahr, ohne Name und Ort).

   Feinschliff (VERTRAG-DESIGN.md): Glühen nur am Sonnenjahr-Ring; eine Achse (alles mittig); Schrift nur aus
   der Skala (Token --fs-… und --fw-…, in rem); „geschätzt“ einmal statt „ca.“ vor jeder Zahl derselben Folie;
   Wert und Einheit mit geschütztem Leerzeichen.

   Daten: `tage` (PV-kWh je Tag vom 1.1. bis `bis`, VERTRAG-DESIGN.md) ergibt einen Strahl je Tag. Fehlt
   die Reihe, zeigt der Kreis zwölf Monatsfelder aus feinen Höhenlinien (mittlerer Tagesertrag je Monat)
   und den stärksten Tag als einzelnen Strahl – es wird nichts erfunden.

   Gemeinschaft (VERTRAG-GEMEINSCHAFT.md 7.4 und 8.4): nach dem Klima drei Folien, jede nur mit Daten.
   „Gemeinsam im Haus“ zeigt die GEA (Summen des Netzbetreibers, Aufteilung im Haus und ins Netz als feine
   Linie), „Ihre Stufen“ eine Zeile je Kategorie (Stufenwort im Metallton, Marke aus stufenmarke.js, danach ein
   einziger Lichtschweif über die höchste Stufe), „Anonymer Vergleich“ das Band („Top 20 %“ auf einer feinen
   Skala) bzw. die gemeinsame Leistung aller Anlagen. Den Metallton tragen nur Wort und Marke; die
   Bühne nutzt immer die dunklen Stufentöne (--rb-stufe-*, im Teilbild als Konstanten). Das Teilbild bekommt
   auf Wunsch (Schalter auf der Danke-Folie, Standard aus, nicht gemerkt) eine Zeile „Gold in Unabhängigkeit“,
   nie GEA, Gemeinschaft, Produkte oder Gruppengrößen.

   Schnittstelle (VERTRAG-WOW.md):
     rueckblickAnbieten(heute, { demo, anlage }) → true vom 1.12. bis 31.1. (Wiener Zeit) oder im Demo-Modus;
                                                  mit `anlage` zusätzlich false, wenn sie erst danach in Betrieb ging
     oeffneRueckblick({ anlage, jahr, holeJson, kontakt, beimSchliessen }) → Promise<{ schliessen() }>
   Zusätzlich: rueckblickJahr(heute) → das passende Jahr (im Jänner das Vorjahr).

   CSP: kein innerHTML, keine <style>-Elemente, Bilder nur von 'self' (Logo). Das Teilbild wird per Canvas
   gezeichnet und als Datei geteilt bzw. über <a download> mit Blob-URL gespeichert (kein <img src="blob:…">
   nötig). static/css/rueckblick.css lädt das Modul selbst, falls die Seite es nicht schon verlinkt.
   Bewegung: eine einzige requestAnimationFrame-Schleife (Bühne), sie läuft nur, solange sich etwas bewegt,
   und hält beim Festhalten bzw. in verborgenen Tabs an. Zahlen: alles Geschätzte gekennzeichnet, mit Annahme. */

import { h, s, zahl, euro, monatName, datumLang, hochzaehlen, reduzierteBewegung, tippen, TZ } from './format.js';
import { stufenMarke } from './stufenmarke.js';

const CSS_URL = new URL('../css/rueckblick.css', import.meta.url).href;
const LOGO_HELL_URL = new URL('../icons/logo-dunkel.png', import.meta.url).href; // helle Schrift für dunklen Grund

const DAUER_MS = 6000;                 // automatisches Weiterblättern je Folie
const AUFBAU_MS = 2800;                // eine Umdrehung: das Sonnenjahr baut sich im Intro auf
const AUTO_KWH_JE_100KM = 18;          // Annahme E-Auto, wird auf der Folie genannt
const ERDUMFANG_KM = 40075;            // Äquator
const WOCHENTAGE = ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag'];
const MONATSKUERZEL = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];
const SCHRIFT = '"Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
const FOKUSSIERBAR = 'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';
const NB = '\u00a0';                   // geschütztes Leerzeichen: Wert und Einheit nie getrennt
const MATRIX_SPALTEN = 12;             // CO₂-Folie: Punktmatrix mit zwölf Spalten
const MATRIX_MAX = 150;                // höchstens so viele Punkte (die 1-2-5-Reihe ergibt dann mindestens 60)

// Farben für Canvas: Dunkel-Token aus app.css (die Story ist immer dunkel), Markengrün #57B33E
const F = {
  buehne: '#060807', text: '#EEF3F0', text2: '#9EA9A4', text3: '#7F8A85',
  gruen: '#57B33E', gruenText: '#86DB6B', linie: 'rgba(238, 243, 240, 0.14)',
};
const LICHT = [242, 255, 236];         // fast weißes Licht (Spitze des stärksten Tags)

// Stufen (VERTRAG-GEMEINSCHAFT.md 4.2, 8.2): Reihenfolge wie KategorieSchluessel, Namen und dunkle Töne der Bühne
const KATEGORIEN = ['unabhaengigkeit', 'direktnutzung', 'winter', 'gemeinschaft', 'lebensleistung', 'solar_laden'];
const STUFEN = ['bronze', 'silber', 'gold', 'platin', 'diamant'];
const STUFEN_NAMEN = { bronze: 'Bronze', silber: 'Silber', gold: 'Gold', platin: 'Platin', diamant: 'Diamant' };
const STUFEN_TON = { bronze: '#B8977A', silber: '#9EA8B3', gold: '#D9C894', platin: '#D6DEE6', diamant: '#F3F8F6' };

// ====================================================================== Öffentliche Schnittstelle

/** Jahr, das der Rückblick zeigt: im Jänner das Vorjahr, sonst das laufende Jahr (Wiener Zeit). */
export function rueckblickJahr(heute = new Date()) {
  const { jahr, monat } = wienerDatum(gueltig(heute));
  return monat === 1 ? jahr - 1 : jahr;
}

/** true vom 1. Dezember bis 31. Jänner oder im Demo-Modus. */
export function rueckblickAnbieten(heute = new Date(), { demo = false, anlage = null } = {}) {
  const datum = gueltig(heute);
  const { monat } = wienerDatum(datum);
  if (!demo && monat !== 12 && monat !== 1) return false;
  const seit = Number(String(anlage?.inbetriebnahme || '').slice(0, 4));
  return !(seit && seit > rueckblickJahr(datum));
}

let offen = null;

/** Öffnet die Story als Vollbild-Dialog. Löst auf, sobald der Dialog offen ist; Laden und Fehler zeigt er selbst. */
export async function oeffneRueckblick({ anlage, jahr, holeJson, kontakt = null, beimSchliessen = null } = {}) {
  if (offen) return offen.steuerung;
  const story = new Story({ anlage, jahr: Number(jahr) || rueckblickJahr(), holeJson, kontakt, beimSchliessen });
  offen = story;
  try {
    await story.oeffnen();
  } catch (fehler) {
    story.schliessen();
    throw fehler;
  }
  return story.steuerung;
}

// ====================================================================== Hilfen

const fWien = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, year: 'numeric', month: 'numeric', day: 'numeric' });
function wienerDatum(datum) {
  const t = {};
  for (const { type, value } of fWien.formatToParts(datum)) t[type] = Number(value);
  return { jahr: t.year, monat: t.month, tag: t.day };
}
function gueltig(datum) {
  return datum instanceof Date && !Number.isNaN(datum.getTime()) ? datum : new Date();
}
const istZahl = Number.isFinite;
const klemme = (x, a, b) => Math.min(b, Math.max(a, x));
const fFaktor = new Intl.NumberFormat('de-AT', { maximumFractionDigits: 3 });
/** CO₂-Faktor je kWh: 0,123 kg → „123 g“, 1,25 kg → „1,25 kg“. */
const co2Faktor = (kg) => (kg < 1 ? `${fFaktor.format(Math.round(kg * 1000))} g` : `${fFaktor.format(kg)} kg`);
/** Menge je Matrixpunkt: 5 g, 10 kg, 2 t … (Werte der 1-2-5-Reihe, daher immer glatt). */
const mengeText = (kg) => (kg >= 1000 ? `${zahl(kg / 1000)}${NB}t` : kg >= 1 ? `${zahl(kg)}${NB}kg` : `${zahl(Math.round(kg * 1000))}${NB}g`);
const mitCo2Zeichen = (text) => String(text || '').replace(/CO2/g, 'CO₂');
/** Annahmen fürs Teilbild: ohne Klammerzusatz „(Beispielwerte)“ – das geteilte Bild nennt die Werte „geschätzt“. */
const ohneBeispielZusatz = (text) => String(text || '').replace(/\s*\(\s*Beispielwerte?\s*\)/gi, '').replace(/\s+([.,;])/g, '$1').trim();
/** Annahmen fürs Teilbild: ohne die Sätze zur Gemeinschaftlichen Erzeugungsanlage („… GEA-Preis von 8 ct je kWh.“,
 *  „… ohne die Gemeinschaftliche Erzeugungsanlage gerechnet.“). Sie bleiben in der App; ins geteilte Bild kommen weder
 *  Zahlen noch Hinweise der Gemeinschaft (VERTRAG-GEMEINSCHAFT 5.3 Nr. 4 und 8.4). */
const ohneHausSatz = (text) => String(text || '')
  .replace(/[^.]*(?:\bGEA\b|Gemeinschaftliche[\s\u00a0]+Erzeugungsanlage|Energiegemeinschaft|Wohnungen\s+im\s+Haus)[^.]*\.(?=\s|$)/gi, ' ')
  .replace(/\s+/g, ' ').trim();
/** Vorteil-Folie: Der CO₂-Teil der Annahmen („und 123 g CO₂ je kWh Netzstrom (Quelle)“) gehört zur Klima-Folie. */
const ohneCo2Teil = (text) => String(text || '')
  .replace(/\s+und\s+[\d.,\s\u00a0\u202f]+g\s+CO₂ je kWh Netzstrom(?:\s*\([^)]*\))?/, '').trim();
const isoMonat = (iso) => Number(String(iso || '').slice(5, 7));
function wochentag(iso) {
  const [j, m, t] = String(iso || '').slice(0, 10).split('-').map(Number);
  return WOCHENTAGE[new Date(Date.UTC(j, m - 1, t)).getUTCDay()] || '';
}
const warte = (ms) => new Promise((fertig) => setTimeout(fertig, ms));
const ganzOderKomma = (x) => zahl(x, Number.isInteger(Math.round(x * 10) / 10) ? 0 : 1);
const webKurz = (kontakt) => (kontakt?.web ? String(kontakt.web).replace(/^https?:\/\//, '').replace(/^www\./, '').replace(/\/$/, '') : '');

let cssVersprechen = null;
/** Lädt rueckblick.css einmal nach (CSP style-src-elem 'self' erlaubt <link>). */
function ladeCss() {
  if (cssVersprechen) return cssVersprechen;
  const vorhanden = [...document.querySelectorAll('link[rel="stylesheet"]')]
    .find((l) => l.href.split(/[?#]/)[0] === CSS_URL);
  const link = vorhanden || h('link', { rel: 'stylesheet', href: CSS_URL });
  cssVersprechen = (vorhanden && vorhanden.sheet) ? Promise.resolve() : new Promise((fertig) => {
    link.addEventListener('load', fertig, { once: true });
    link.addEventListener('error', fertig, { once: true });
    setTimeout(fertig, 4000);
  });
  if (!vorhanden) document.head.append(link);
  return cssVersprechen;
}

let schriftVersprechen = null;
/** Inter für Canvas-Text bereitstellen (höchstens 1,5 s warten, sonst Systemschrift). */
function schriftBereit() {
  if (!schriftVersprechen) {
    const laden = document.fonts?.load
      ? Promise.all(['250 100px Inter', '400 20px Inter', '500 20px Inter', '600 20px Inter'].map((f) => document.fonts.load(f))).catch(() => {})
      : Promise.resolve();
    schriftVersprechen = Promise.race([laden, warte(1500)]);
  }
  return schriftVersprechen;
}

function ladeBild(url) {
  return new Promise((fertig, fehler) => {
    const bild = new Image();
    bild.onload = () => fertig(bild);
    bild.onerror = () => fehler(new Error(`Bild nicht geladen: ${url}`));
    bild.src = url;
  });
}

const IKONEN = {
  zu: ['M6.5 6.5l11 11M17.5 6.5l-11 11'],
  pause: ['M9 6v12M15 6v12'],
  abspielen: ['M8.5 6.2v11.6L18 12z'],
  teilen: ['M12 3.8v10.4', 'M8 7.6 12 3.8l4 3.8', 'M6 11.5v6.7c0 .9.7 1.6 1.6 1.6h8.8c.9 0 1.6-.7 1.6-1.6v-6.7'],
  nochmal: ['M4.8 12a7.2 7.2 0 1 0 2.1-5.1', 'M4.8 4.6v3.8h3.8'],
  weiter: ['M10 6.5l5.5 5.5-5.5 5.5'],
  warnung: ['M12 4.2 3.2 19.2h17.6z', 'M12 10v4.2', 'M12 16.9v.1'],
};
function ikon(name) {
  return s('svg', { class: `rb-ikon rb-ikon--${name}`, viewBox: '0 0 24 24', 'aria-hidden': 'true', focusable: 'false' },
    ...IKONEN[name].map((d) => s('path', { d })));
}

/** Zahl, die hochzählt, ohne dass das Layout springt: Platzhalter mit Endwert, sichtbar die laufende Zahl. */
function zaehler(ziel, formatieren, { dauer = 1500, klasse = '' } = {}) {
  // Bei reduzierter Bewegung steht sofort der Endwert da (kein Aufblitzen der 0).
  const sofort = reduzierteBewegung();
  const lauf = h('span', { class: 'rb-lauf', text: formatieren(sofort ? ziel : 0) });
  const el = h('span', { class: `rb-zaehler ${klasse}`.trim(), 'aria-hidden': 'true' },
    h('span', { class: 'rb-geist', text: formatieren(ziel) }), lauf);
  return {
    el,
    start: (verzoegerung = 0) => (sofort ? Promise.resolve() : warte(verzoegerung).then(() => hochzaehlen(lauf, ziel, { dauer, formatieren }))),
  };
}

/** Verkleinert eine einzeilige Zeile, bis sie in ihren Container (bzw. einen Anteil davon) passt. */
function passeEin(el, anteil = 1) {
  if (!el?.isConnected) return;
  el.style.removeProperty('font-size');
  const eltern = el.parentElement;
  const st = getComputedStyle(eltern);
  const platz = (eltern.clientWidth - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight)) * anteil;
  const breite = el.scrollWidth;
  if (breite > platz && platz > 0) {
    const groesse = parseFloat(getComputedStyle(el).fontSize);
    el.style.fontSize = `${Math.floor(groesse * (platz / breite) * 0.97)}px`;
  }
}

/** Ragt der Inhalt einer Folie unten über seinen Platz hinaus? (Layoutmaße, unabhängig von Eintritts-Animationen) */
function ueberlaeuft(inhalt) {
  const letztes = inhalt.lastElementChild;
  if (!letztes) return false;
  const unten = inhalt.clientHeight - parseFloat(getComputedStyle(inhalt).paddingBottom);
  return letztes.offsetTop + letztes.offsetHeight > unten + 1;
}

/** Fügt nacheinander Klassen hinzu, bis der Inhalt passt (große Schrift, kleine Geräte); Reihenfolge = Verzicht. */
function verdichte(inhalt, klassen) {
  if (!inhalt?.isConnected) return;
  inhalt.classList.remove(...klassen);
  for (const klasse of klassen) {
    if (!ueberlaeuft(inhalt)) break;
    inhalt.classList.add(klasse);
  }
}

/**
 * Lage eines Elements im Rahmen in px. Rechnet mit offsetLeft/offsetTop, damit laufende
 * Eintritts-Animationen (transform) das Ergebnis nicht verfälschen.
 */
function lageImRahmen(el, rahmen) {
  if (!el || !rahmen) return null;
  let x = 0;
  let y = 0;
  let e = el;
  while (e && e !== rahmen) { x += e.offsetLeft; y += e.offsetTop; e = e.offsetParent; }
  if (e !== rahmen) return null;
  return { x, y, b: el.offsetWidth, h: el.offsetHeight };
}

const ein = (i, extra = '') => ({ class: `rb-ein ${extra}`.trim(), style: `--i:${i}` });

// ====================================================================== Sonnenjahr: Modell

const VOLL = Math.PI * 2;
const TAG_MS = 864e5;
const tageImJahr = (jahr) => Math.round((Date.UTC(jahr + 1, 0, 1) - Date.UTC(jahr, 0, 1)) / TAG_MS);
const monatsAnfang = (jahr, m) => Math.round((Date.UTC(jahr, m, 1) - Date.UTC(jahr, 0, 1)) / TAG_MS);
/** Tag im Jahr (0 = 1. Jänner) für ein ISO-Datum, sonst -1. */
function tagIndex(iso, jahr) {
  const [j, m, t] = String(iso || '').slice(0, 10).split('-').map(Number);
  if (j !== jahr || !m || !t) return -1;
  return Math.round((Date.UTC(j, m - 1, t) - Date.UTC(jahr, 0, 1)) / TAG_MS);
}
/** Winkel: 1. Jänner oben, im Uhrzeigersinn; `grenze` = Beginn von Tag i, `tagWinkel` = Mitte von Tag i. */
const grenzWinkel = (i, n) => -Math.PI / 2 + VOLL * (i / n);
const tagWinkel = (i, n) => grenzWinkel(i + 0.5, n);
function winkelAbstand(a, b) {
  const d = Math.abs(((a - b) % VOLL + VOLL) % VOLL);
  return Math.min(d, VOLL - d);
}

// Lichtrampe der Strahlen: schwach → Markengrün → Leuchtgrün (--gruen-hell dunkel) → fast Weiß
const RAMPE = [[0, [36, 70, 31]], [0.4, [70, 150, 50]], [0.66, [87, 179, 62]], [0.86, [124, 219, 92]], [1, [222, 250, 208]]];
function rampe(t) {
  const x = klemme(t, 0, 1);
  for (let i = 1; i < RAMPE.length; i += 1) {
    const [b, fb] = RAMPE[i];
    if (x <= b) {
      const [a, fa] = RAMPE[i - 1];
      const u = (x - a) / (b - a);
      return fa.map((w, k) => Math.round(w + (fb[k] - w) * u));
    }
  }
  return RAMPE[RAMPE.length - 1][1];
}
const mische = (fa, fb, u) => fa.map((w, k) => Math.round(w + (fb[k] - w) * u));
const rgba = ([r, g, b], a = 1) => `rgba(${r}, ${g}, ${b}, ${klemme(a, 0, 1).toFixed(3)})`;

/**
 * Das Sonnenjahr aus dem Jahresrückblick: mit `tage` je Tag ein Strahl, sonst je Monat der mittlere
 * Tagesertrag (nur Tage mit Daten: ab Inbetriebnahme bis `bis`). Der stärkste Tag kommt aus `bester_tag`,
 * damit Grafik und Text dasselbe sagen.
 */
function sonnenjahr(d, jahr, inbetriebnahme, monate) {
  const n = tageImJahr(jahr);
  const bt = d.bester_tag && istZahl(d.bester_tag.pv_kwh) && d.bester_tag.pv_kwh > 0 ? d.bester_tag : null;
  const btIndex = bt ? tagIndex(bt.datum, jahr) : -1;
  const roh = Array.isArray(d.tage) && d.tage.length > 0 && d.tage.length <= n
    ? d.tage.map((x) => (istZahl(x) && x >= 0 ? x : null)) : null;
  const gemessen = roh ? roh.filter((x) => x !== null) : [];
  if (roh && gemessen.some((x) => x > 0)) {
    const spitze = Math.max(...gemessen);
    const max = Math.max(spitze, bt?.pv_kwh || 0);
    const bester = btIndex >= 0 && btIndex < roh.length ? btIndex : roh.indexOf(spitze);
    const strahlen = roh.map((v, i) => {
      const w = tagWinkel(i, n);
      return { c: Math.cos(w), s: Math.sin(w), rel: v === null ? null : v / max, farbe: v === null ? null : rampe(v / max) };
    });
    return { art: 'tage', jahr, n, max, strahlen, ende: roh.length - 1, bester, besterWert: bt ? bt.pv_kwh : spitze };
  }
  const bisIndex = tagIndex(d.bis, jahr);
  const ende = bisIndex >= 0 ? Math.min(bisIndex, n - 1) : n - 1;
  const ib = String(inbetriebnahme || '');
  const start = ib.startsWith(String(jahr)) ? Math.max(0, tagIndex(ib, jahr)) : 0;
  const felder = monate.map((summe, m) => {
    if (!istZahl(summe) || summe < 0) return null;
    const von = Math.max(monatsAnfang(jahr, m), start);
    const bis = Math.min(monatsAnfang(jahr, m + 1) - 1, ende);
    return bis >= von ? { von, bis, mittel: summe / (bis - von + 1) } : null;
  });
  const mittel = felder.filter(Boolean).map((f) => f.mittel);
  if (!mittel.length) return null;
  const max = Math.max(...mittel, bt?.pv_kwh || 0) || 1;
  return { art: 'monate', jahr, n, max, felder, ende, bester: btIndex, besterWert: bt ? bt.pv_kwh : null };
}

// ====================================================================== Sonnenjahr: Zeichnung (Bühne und Teilbild)

// Maße relativ zum Durchmesser D: Grundkreis, Strahlbeginn, größte Strahllänge, Monatskranz außen
const RING = { basis: 0.287, r0: 0.3, lang: 0.15, kranz: 0.482 };
/** Anteil der Ringmitte, den eine Zahl höchstens einnimmt (Luft zum Innenkreis). */
const RING_ZAHL = 0.86;
const WELLE = 0.14;                    // Breite der Aufbau-Welle (Anteil des Jahres)

/** Breite eines gesperrten Texts (Zeichen einzeln, damit Sperrung auch ohne ctx.letterSpacing klappt). */
function sperrBreite(g, text, abstand) {
  const zeichen = [...text];
  return zeichen.reduce((summe, z) => summe + g.measureText(z).width, 0) + abstand * Math.max(0, zeichen.length - 1);
}
function sperrText(g, text, x, y, abstand, ausrichtung = 'left') {
  const gesamt = sperrBreite(g, text, abstand);
  let px = ausrichtung === 'center' ? x - gesamt / 2 : ausrichtung === 'right' ? x - gesamt : x;
  const alt = g.textAlign;
  g.textAlign = 'left';
  for (const z of text) { g.fillText(z, px, y); px += g.measureText(z).width + abstand; }
  g.textAlign = alt;
  return gesamt;
}

/** Anteil des Aufbaus für einen Zeitpunkt t (0..1 im Jahr): eine weiche Welle im Uhrzeigersinn. */
function aufbauAnteil(auf, t) {
  if (auf >= 1) return 1;
  const p = klemme((auf * (1 + WELLE) - t) / WELLE, 0, 1);
  return 1 - (1 - p) ** 3;
}

/**
 * Zeichnet Skala und Strahlen des Sonnenjahrs um den Ursprung (Aufrufer verschiebt), ohne Schrift.
 * D = Durchmesser in Zeichen-Einheiten; auf: Aufbau 0..1 (im Uhrzeigersinn); hervor: stärksten Tag
 * hervorheben 0..1; dimmen: übrige Tage zurücknehmen 0..1.
 */
function zeichneSonnenjahr(g, sj, D, { auf = 1, hervor = 0, dimmen = hervor } = {}) {
  const r0 = RING.r0 * D;
  const L = RING.lang * D;
  const rb = RING.basis * D;
  const strich = Math.max(0.7, D * 0.0027);
  const anteil = (t) => aufbauAnteil(auf, t);
  const rest = 1 - 0.62 * dimmen;
  const linie = (c, sn, a, b) => { g.beginPath(); g.moveTo(c * a, sn * a); g.lineTo(c * b, sn * b); g.stroke(); };
  const punkt = (i, a, farbe = [238, 243, 240]) => {
    const w = tagWinkel(i, sj.n);
    g.fillStyle = rgba(farbe, a);
    g.beginPath(); g.arc(Math.cos(w) * r0, Math.sin(w) * r0, strich * 0.6, 0, VOLL); g.fill();
  };
  g.save();
  g.lineCap = 'round';

  // Grundkreis mit Monatsmarken (Quartale länger, Jänner hell) – wie die Skala eines Messinstruments
  g.lineWidth = Math.max(0.75, D * 0.0021);
  g.strokeStyle = 'rgba(238, 243, 240, 0.16)';
  g.beginPath(); g.arc(0, 0, rb, 0, VOLL); g.stroke();
  for (let m = 0; m < 12; m += 1) {
    const w = grenzWinkel(monatsAnfang(sj.jahr, m), sj.n);
    const quartal = m % 3 === 0;
    g.strokeStyle = `rgba(238, 243, 240, ${m === 0 ? 0.8 : quartal ? 0.45 : 0.26})`;
    linie(Math.cos(w), Math.sin(w), rb, rb - D * (quartal ? 0.024 : 0.013));
  }

  if (sj.art === 'tage') {
    // je Tag ein dünner Strahl, Länge und Helligkeit nach Ertrag; 0 kWh = kurzer Punkt, null = Lücke
    sj.strahlen.forEach((st, i) => {
      if (st.rel === null) return;
      const p = anteil(i / sj.n);
      if (p <= 0) return;
      const ist = i === sj.bester;
      const a = (0.42 + 0.58 * st.rel) * p * (ist ? 1 : rest);
      if (st.rel === 0) { punkt(i, a, st.farbe); return; }
      g.lineWidth = ist ? strich * (1 + 0.7 * hervor) : strich;
      g.strokeStyle = rgba(ist ? mische(st.farbe, LICHT, hervor) : st.farbe, a);
      linie(st.c, st.s, r0, r0 + Math.max(strich * 0.3, L * st.rel * p));
    });
    // noch offene Tage bis Jahresende: feine Punkte, der Kreis bleibt als Jahr lesbar
    for (let i = sj.ende + 1; i < sj.n; i += 1) punkt(i, 0.13 * anteil(i / sj.n) * rest);
  } else {
    // Rückfall ohne Tageswerte: je Monat ein Bogenfeld aus feinen Höhenlinien bis zum mittleren Tagesertrag
    const luecke = (VOLL / sj.n) * 1.3;
    const schritt = Math.max(2.2, D * 0.0105);
    sj.felder.forEach((fe) => {
      if (!fe) return;
      const p = anteil(fe.von / sj.n);
      if (p <= 0) return;
      const w0 = grenzWinkel(fe.von, sj.n) + luecke;
      const w1 = grenzWinkel(fe.bis + 1, sj.n) - luecke;
      const rel = fe.mittel / sj.max;
      const oben = r0 + L * rel * p;
      g.lineWidth = Math.max(0.6, D * 0.0017);
      for (let r = r0; r <= oben - schritt * 0.6; r += schritt) {
        const k = (r - r0) / L;
        g.strokeStyle = rgba(rampe(k), (0.12 + 0.45 * (k / Math.max(rel, 0.05))) * p * rest);
        g.beginPath(); g.arc(0, 0, r, w0, w1); g.stroke();
      }
      g.lineWidth = Math.max(1, D * 0.0034);
      g.strokeStyle = rgba(rampe(rel), 0.95 * p * rest);
      g.beginPath(); g.arc(0, 0, oben, w0, w1); g.stroke();
    });
    for (let i = sj.ende + 1; i < sj.n; i += 1) punkt(i, 0.13 * anteil(i / sj.n) * rest);
  }

  // Stärkster Tag: im Rückfall als einzelner echter Strahl; hervorgehoben mit Lichtpunkt an der Spitze
  if (sj.bester >= 0 && istZahl(sj.besterWert)) {
    const w = tagWinkel(sj.bester, sj.n);
    const c = Math.cos(w);
    const sn = Math.sin(w);
    const p = anteil(sj.bester / sj.n);
    const spitze = r0 + L * (sj.besterWert / sj.max) * p;
    if (sj.art === 'monate' && p > 0) {
      // ohne Hervorhebung zurückhaltend, damit der einzelne Strahl nicht wie ein Zeiger wirkt
      g.lineWidth = strich * (1.2 + 0.5 * hervor);
      g.strokeStyle = rgba(mische(rampe(sj.besterWert / sj.max), LICHT, 0.15 + 0.85 * hervor), p * (0.7 + 0.3 * hervor));
      linie(c, sn, r0, spitze);
    }
    if (hervor > 0.01 && p > 0) {
      const rad = D * 0.022;
      const v = g.createRadialGradient(c * spitze, sn * spitze, 0, c * spitze, sn * spitze, rad);
      v.addColorStop(0, `rgba(242, 255, 236, ${(0.95 * hervor).toFixed(3)})`);
      v.addColorStop(0.25, `rgba(190, 245, 170, ${(0.45 * hervor).toFixed(3)})`);
      v.addColorStop(1, 'rgba(124, 219, 92, 0)');
      g.fillStyle = v;
      g.beginPath(); g.arc(c * spitze, sn * spitze, rad, 0, VOLL); g.fill();
    }
  }

  // Lichtzeiger während des Aufbaus: eine feine Linie, die das Jahr einmal umrundet
  if (auf > 0 && auf < 1) {
    const w = grenzWinkel(Math.min(1, auf * (1 + WELLE)) * sj.n, sj.n);
    const a = 1 - klemme((auf - 0.8) / 0.2, 0, 1);
    const c = Math.cos(w);
    const sn = Math.sin(w);
    const aussen = r0 + L * 1.1;
    const v = g.createLinearGradient(c * rb, sn * rb, c * aussen, sn * aussen);
    v.addColorStop(0, 'rgba(242, 255, 236, 0)');
    v.addColorStop(1, `rgba(242, 255, 236, ${(0.75 * a).toFixed(3)})`);
    g.strokeStyle = v;
    g.lineWidth = Math.max(0.75, D * 0.0022);
    linie(c, sn, rb, aussen);
    g.fillStyle = `rgba(242, 255, 236, ${(0.9 * a).toFixed(3)})`;
    g.beginPath(); g.arc(c * aussen, sn * aussen, strich * 0.9, 0, VOLL); g.fill();
  }
  g.restore();
}

/**
 * Monatsbuchstaben außen am Kranz und die Marke des stärksten Tags (neben ihr weichen die Buchstaben aus).
 * In der App ist die Marke eine Beschriftung in Satzschreibung; nur das Teilbild setzt sie `versal`
 * (gesperrte Großbuchstaben wie alle seine Beschriftungen).
 */
function zeichneKranz(g, sj, D, { auf = 1, hervor = 0, marke = '', versal = false } = {}) {
  const R = RING.kranz * D;
  const fs = D * 0.029;
  const markeText = versal ? marke.toLocaleUpperCase('de-AT') : marke;
  const markeSchrift = `${versal ? 600 : 500} ${(versal ? fs : fs * 1.08).toFixed(2)}px ${SCHRIFT}`;
  const markeSperr = versal ? fs * 0.12 : 0;
  g.save();
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  let mw = null;
  let halb = 0;
  if (marke && hervor > 0.01 && sj.bester >= 0) {
    g.font = markeSchrift;
    mw = tagWinkel(sj.bester, sj.n);
    halb = (sperrBreite(g, markeText, markeSperr) / 2 + fs * 0.9) / R;
  }
  g.font = `500 ${fs.toFixed(2)}px ${SCHRIFT}`;
  for (let m = 0; m < 12; m += 1) {
    const w = (grenzWinkel(monatsAnfang(sj.jahr, m), sj.n) + grenzWinkel(monatsAnfang(sj.jahr, m + 1), sj.n)) / 2;
    let a = 0.9 * aufbauAnteil(auf, monatsAnfang(sj.jahr, m) / sj.n);
    if (mw !== null && winkelAbstand(w, mw) < halb) a *= 1 - hervor;
    if (a <= 0.01) continue;
    g.fillStyle = `rgba(127, 138, 133, ${a.toFixed(3)})`;
    g.fillText(MONATSKUERZEL[m], Math.cos(w) * R, Math.sin(w) * R);
  }
  if (mw !== null) {
    g.font = markeSchrift;
    g.fillStyle = `rgba(242, 255, 236, ${hervor.toFixed(3)})`;
    sperrText(g, markeText, Math.cos(mw) * R, Math.sin(mw) * R, markeSperr, 'center');
  }
  g.restore();
}

/**
 * Weiches Leuchten für eine Leinwand mit durchsichtigem Grund: in zwei Stufen verkleinert und vergrößert
 * aufaddiert – wirkt wie ein Weichzeichner, braucht keinen Canvas-Filter (läuft auch in Safari).
 */
const bloomPuffer = [];
function leuchten(leinwand, staerke = 1) {
  const b = leinwand.width;
  const hh = leinwand.height;
  if (!b || !hh) return;
  let quelle = leinwand;
  const stufen = [4, 12].map((faktor, i) => {
    const p = bloomPuffer[i] || (bloomPuffer[i] = document.createElement('canvas'));
    const w = Math.max(1, Math.round(b / faktor));
    const ph = Math.max(1, Math.round(hh / faktor));
    if (p.width !== w || p.height !== ph) { p.width = w; p.height = ph; }
    const pg = p.getContext('2d');
    pg.clearRect(0, 0, w, ph);
    pg.imageSmoothingEnabled = true;
    pg.imageSmoothingQuality = 'high';
    pg.drawImage(quelle, 0, 0, w, ph);
    quelle = p;
    return p;
  });
  const g = leinwand.getContext('2d');
  g.save();
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.globalCompositeOperation = 'lighter';
  g.imageSmoothingEnabled = true;
  g.imageSmoothingQuality = 'high';
  g.globalAlpha = 0.6 * staerke;
  g.drawImage(stufen[0], 0, 0, b, hh);
  g.globalAlpha = 0.9 * staerke;
  g.drawImage(stufen[1], 0, 0, b, hh);
  g.restore();
}

// ====================================================================== Kennzahlen (eine Quelle für Folien und Teilbild)

/** Vorteil in seine zwei Quellen zerlegt – nur, wenn die Summe zum gemeldeten Vorteil passt. */
function vorteilTeile(d) {
  const a = d.annahmen || {};
  const su = d.summe || {};
  if (![a.bezugspreis_eur_kwh, a.einspeiseverguetung_eur_kwh, su.eigenverbrauch_kwh, su.einspeisung_kwh, d.vorteil_eur].every(istZahl)) return null;
  const selbst = Math.max(0, su.eigenverbrauch_kwh) * a.bezugspreis_eur_kwh;
  const netz = Math.max(0, su.einspeisung_kwh) * a.einspeiseverguetung_eur_kwh;
  if (!(selbst > 0 && netz >= 0) || Math.abs(selbst + netz - d.vorteil_eur) > Math.max(2, d.vorteil_eur * 0.02)) return null;
  return { selbst, netz, bezug: a.bezugspreis_eur_kwh, verguetung: a.einspeiseverguetung_eur_kwh };
}

/**
 * Wie viel CO₂ ein Matrixpunkt bedeutet: die kleinste runde Menge der 1-2-5-Reihe (… 5 g, 10 kg, 20 kg, 50 kg …),
 * mit der höchstens MATRIX_MAX Punkte entstehen. Weil zwei Stufen höchstens 2,5-fach auseinanderliegen, sind es
 * immer mindestens 60 Punkte (1 246 kg → 10 kg je Punkt, 125 Punkte; 8 t → 100 kg, 80 Punkte).
 */
function punktMenge(kg) {
  let stufe = 10 ** Math.floor(Math.log10(kg / MATRIX_MAX));
  for (let runde = 0; runde < 4; runde += 1, stufe *= 10) {
    for (const f of [1, 2, 5]) {
      const menge = Number((stufe * f).toPrecision(1));   // 0.1 * 5 → 0,5 statt 0,5000000000000001
      if (kg / menge <= MATRIX_MAX) return menge;
    }
  }
  return stufe;
}

function kennzahlen(d, anlage, jahr) {
  const summe = d.summe || {};
  const pv = summe.pv_kwh;
  const tage = d.tage_mit_daten > 0 ? d.tage_mit_daten : null;
  const kmRoh = istZahl(pv) ? (pv / AUTO_KWH_JE_100KM) * 100 : NaN;
  const km = kmRoh >= 1000 ? Math.round(kmRoh / 100) * 100 : Math.round(kmRoh / 10) * 10;
  const monate = new Array(12).fill(null);
  for (const m of d.monate || []) {
    const i = isoMonat(m.datum) - 1;
    if (i >= 0 && i < 12 && istZahl(m.pv_kwh)) monate[i] = m.pv_kwh;
  }
  const besterMonat = d.bester_monat && istZahl(d.bester_monat.pv_kwh) ? d.bester_monat : null;
  const co2 = istZahl(d.co2_kg) && d.co2_kg > 0 ? d.co2_kg : null;
  const ganzesJahr = String(d.bis || '') >= `${jahr}-12-31`;
  const ib = String(anlage?.inbetriebnahme || '');
  const von = ib.startsWith(String(jahr)) ? ib : `${jahr}-01-01`;
  const sj = sonnenjahr(d, jahr, ib, monate);
  const bt = d.bester_tag && d.bester_tag.pv_kwh > 0 ? d.bester_tag : null;
  return {
    pv,
    pvText: zahl(pv, pv < 100 ? 1 : 0),
    km,
    tage,
    schnitt: tage && istZahl(pv) ? pv / tage : null,
    monate,
    besterMonat,
    besterMonatIndex: besterMonat ? isoMonat(besterMonat.datum) - 1 : -1,
    hatVerbrauch: summe.verbrauch_kwh > 0 && istZahl(summe.autarkie_prozent),
    autarkie: summe.autarkie_prozent,
    eigenverbrauch: summe.eigenverbrauch_prozent,
    vorteil: istZahl(d.vorteil_eur) && d.vorteil_eur > 0 ? d.vorteil_eur : null,
    teile: vorteilTeile(d),
    co2,
    co2Tonnen: co2 !== null && co2 >= 1000,
    co2Text: co2 === null ? '' : co2 >= 1000 ? `${zahl(co2 / 1000, 1)} t` : `${zahl(co2, 0)} kg`,
    vorjahr: istZahl(d.vorjahr_pv_kwh) && d.vorjahr_pv_kwh > 0 ? d.vorjahr_pv_kwh : null,
    ganzesJahr,
    zeitraum: ganzesJahr && von.endsWith('-01-01')
      ? `Das ganze Jahr ${jahr}`
      : `${datumLang(von, { jahr: false })} bis ${datumLang(d.bis)}`,
    annahmen: d.annahmen || {},
    sj,
    besterTagKurz: bt ? datumLang(bt.datum, { jahr: false }) : '',
    stufeImBild: stufeFuersBild(d),
  };
}

// ---------------------------------------------------------------------- Stufen, Vergleich, GEA (Daten)

const gueltigeStufe = (stufe) => (STUFEN.includes(stufe) ? stufe : null);
const stufenNummer = (stufe) => STUFEN.indexOf(stufe) + 1;

/** Kategorien des Jahres in der Reihenfolge von KategorieSchluessel, nur mit Wert oder Stufe (ohne beides
    gibt es im Rückblick nichts zu zeigen, etwa die Gemeinschaft einer Anlage, die nicht dabei ist). */
function stufenListe(d) {
  const liste = Array.isArray(d.stufen) ? d.stufen : [];
  return KATEGORIEN.flatMap((schluessel) => liste.filter((k) => k && k.schluessel === schluessel))
    .filter((k) => gueltigeStufe(k.stufe) || (typeof k.wert_text === 'string' && k.wert_text.trim()));
}

/** Höchste Stufe einer Liste (bei Gleichstand die erste in der Reihenfolge von KategorieSchluessel). */
function hoechsteStufe(liste) {
  let beste = null;
  for (const k of liste) {
    const stufe = gueltigeStufe(k.stufe);
    if (stufe && (!beste || stufenNummer(stufe) > stufenNummer(beste.stufe))) beste = k;
  }
  return beste;
}

/**
 * Die Zeile fürs Teilbild (VERTRAG-GEMEINSCHAFT.md 8.4): höchste Stufe ohne Gemeinschaft, dazu das Band aus
 * `vergleich_band`, wenn es dieselbe Kategorie betrifft. Nie GEA, Gemeinschaft, Produkte oder Gruppengrößen.
 */
function stufeFuersBild(d) {
  const k = hoechsteStufe(stufenListe(d).filter((x) => x.schluessel !== 'gemeinschaft'));
  if (!k || typeof k.name !== 'string' || !k.name.trim()) return null;
  const vb = d.vergleich_band;
  const band = vb && vb.kategorie === k.schluessel && typeof vb.gross === 'string' && vb.gross.trim() ? vb.gross.trim() : '';
  return { stufe: k.stufe, nummer: stufenNummer(k.stufe), vorlaeufig: !!k.vorlaeufig, kategorie: k.name.trim(), band };
}

/** „62,6 %“ → { zahl: '62,6', einheit: '%' }, „1,8 Sonnenjahre“ → { zahl: '1,8', einheit: 'Sonnenjahre' }. */
function wertTeile(text) {
  const t = String(text || '').trim();
  if (!t) return null;
  const m = /^(.*\d)[\s\u00a0\u202f]*(\D+)$/.exec(t);
  return m ? { zahl: m[1], einheit: m[2].trim() } : { zahl: t, einheit: '' };
}
/** Wert für Bildschirmleser: „62,6 %“ → „62,6 Prozent“. */
const wertGesprochen = (text) => String(text || '').trim().replace(/[\s\u00a0\u202f]*%$/, ' Prozent');
/** Stufenwort mit Zusatz: „Gold“, „Gold, vorläufig“, „Noch keine Stufe“. */
function stufenWort(stufe, vorlaeufig) {
  if (!gueltigeStufe(stufe)) return 'Noch keine Stufe';
  return vorlaeufig ? `${STUFEN_NAMEN[stufe]}, vorläufig` : STUFEN_NAMEN[stufe];
}

/** GEA-Jahr für die Folie „Gemeinsam im Haus“, nur mit Strom, der im Haus genutzt wurde. */
function geaDaten(d) {
  const g = d.gea;
  const su = g?.summe;
  if (!g || !su || !istZahl(su.im_haus_genutzt_kwh) || !(su.im_haus_genutzt_kwh > 0)) return null;
  const wohnungen = Number.isInteger(g.gea?.wohnungen) && g.gea.wohnungen > 0 ? g.gea.wohnungen : null;
  const abgegeben = istZahl(su.abgegeben_kwh) && su.abgegeben_kwh > 0 ? su.abgegeben_kwh : null;
  const prozent = istZahl(su.genutzt_prozent) ? klemme(su.genutzt_prozent, 0, 100)
    : abgegeben ? klemme((su.im_haus_genutzt_kwh / abgegeben) * 100, 0, 100) : null;
  const bm = g.bester_monat && istZahl(g.bester_monat.im_haus_genutzt_kwh) && g.bester_monat.im_haus_genutzt_kwh > 0
    ? g.bester_monat : null;
  return {
    jahr: Number(g.jahr) || null,
    imHaus: su.im_haus_genutzt_kwh,
    insNetz: istZahl(su.ins_netz_kwh) && su.ins_netz_kwh >= 0 ? su.ins_netz_kwh : null,
    prozent,
    wohnungen,
    besterMonat: bm ? { name: monatName(isoMonat(bm.von)), kwh: bm.im_haus_genutzt_kwh } : null,
    fusszeile: typeof g.fusszeile === 'string' ? g.fusszeile.trim() : '',
  };
}

/** Vergleichsfolie: das Band (bis Top 30 %), sonst die gemeinsame Leistung, sonst nichts. */
function vergleichDaten(d) {
  const gut = (v) => v && typeof v.gross === 'string' && v.gross.trim() && typeof v.zeile === 'string' && v.zeile.trim();
  if (gut(d.vergleich_band)) return { art: 'band', ...d.vergleich_band };
  if (gut(d.vergleich_gemeinsam)) return { art: 'gemeinsam', ...d.vergleich_gemeinsam };
  return null;
}

function vorjahrVergleich(k, jahr) {
  if (!k.vorjahr || !istZahl(k.pv)) return null;
  const diff = (k.pv / k.vorjahr - 1) * 100;
  const p = Math.round(Math.abs(diff));
  const vj = jahr - 1;
  if (p < 1) return { text: `Etwa gleich viel wie ${vj}.`, plus: true };
  if (diff > 0) return { text: k.ganzesJahr ? `${p} % mehr als ${vj}.` : `Schon jetzt ${p} % mehr als im ganzen Jahr ${vj}.`, plus: true };
  return { text: k.ganzesJahr ? `${p} % weniger als ${vj}.` : `Zum Vergleich: ${zahl(k.vorjahr)} kWh im ganzen Jahr ${vj}.`, plus: false };
}

/** Ein Satz, der das Sonnenjahr für Bildschirmleser beschreibt. */
function sonnenjahrText(k) {
  if (!k.sj) return '';
  const art = k.sj.art === 'tage'
    ? 'ein Lichtstrahl je Tag, im Kreis vom 1. Jänner oben im Uhrzeigersinn; je länger der Strahl, desto mehr Sonnenstrom'
    : 'je Monat ein Bogen, im Kreis vom Jänner oben im Uhrzeigersinn; je weiter außen, desto mehr Sonnenstrom am Tag';
  const tag = k.besterTagKurz ? ` Der längste Strahl ist Ihr stärkster Tag, der ${k.besterTagKurz}.` : '';
  const monat = k.besterMonat ? ` Am meisten im ${monatName(k.besterMonatIndex + 1)}.` : '';
  return `Grafik zum Solarjahr: ${art}.${tag}${monat}`;
}

// ====================================================================== Bühne (Lichtfelder und Sonnenjahr, eine Bildschleife nur für den Ring)

class Buehne {
  constructor(reduziert) {
    this.reduziert = reduziert;
    this.leinwand = h('canvas', { class: 'rb-ring-leinwand' });
    this.ring = h('div', { class: 'rb-ring ist-aus' }, h('div', { class: 'rb-ring-licht' }), this.leinwand);
    this.el = h('div', { class: 'rb-buehne', 'aria-hidden': 'true' },
      h('div', { class: 'rb-feld rb-feld--a' }), h('div', { class: 'rb-feld rb-feld--b' }), this.ring);
    this.sj = null;
    this.marke = '';
    this.dmax = 0;
    this.dpr = 1;
    this.lage = null;
    this.auf = 1;
    this.hervor = 0;
    this.zielHervor = 0;
    this.aufbauSeit = null;
    this.raf = 0;
    this.letzt = 0;
    this.angehalten = false;
    this.zerstoert = false;
    this.kranz = true;
  }

  daten(sj, marke) {
    this.sj = sj;
    this.marke = marke;
    this.auf = 1;
    this.zeichne();
    // Monatsbuchstaben und Marke in Inter, sobald die Schrift da ist
    schriftBereit().then(() => this.zeichne());
  }

  /** Größe nach dem Rahmen: der Ring wird einmal in voller Größe gezeichnet und nur verkleinert. */
  mass(rahmen) {
    const d = Math.round(klemme(Math.min(rahmen.clientWidth * 0.96, rahmen.clientHeight * 0.66), 160, 620));
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    if (d === this.dmax && dpr === this.dpr) return;
    this.dmax = d;
    this.dpr = dpr;
    rahmen.style.setProperty('--rb-dmax', `${d}px`);
    this.ring.style.width = `${d}px`;
    this.ring.style.height = `${d}px`;
    this.leinwand.width = Math.round(d * dpr);
    this.leinwand.height = Math.round(d * dpr);
    this.zeichne();
  }

  /** Ring auf seinen Platz (Mitte x/y, Durchmesser d in px) bringen oder ausblenden. */
  stelle({ x, y, d, an = false, hervor = 0, sofort = false } = {}) {
    if (an && istZahl(x) && istZahl(y) && d > 0) this.lage = { x, y, d };
    this.zielHervor = an ? hervor : 0;
    // Klein (Dank-Folie) ohne Monatsbuchstaben: sie wären nur noch Krümel
    const kranz = !this.lage || this.lage.d >= this.dmax * 0.7;
    if (kranz !== this.kranz) { this.kranz = kranz; this.zeichne(); }
    if (sofort) this.ring.classList.add('ohne-uebergang');
    if (this.lage && this.dmax) {
      const { x: lx, y: ly, d: ld } = this.lage;
      const sk = (ld / this.dmax) * (an ? 1 : 0.94);
      this.ring.style.transform = `translate3d(${(lx - this.dmax / 2).toFixed(1)}px, ${(ly - this.dmax / 2).toFixed(1)}px, 0) scale(${sk.toFixed(4)})`;
    }
    this.ring.classList.toggle('ist-aus', !an);
    if (sofort) { void this.ring.offsetWidth; this.ring.classList.remove('ohne-uebergang'); }
    if (this.reduziert || sofort) { this.hervor = this.zielHervor; this.zeichne(); }
    this.wecke();
  }

  /** Intro: das Jahr baut sich in einer Umdrehung auf (bei reduzierter Bewegung sofort vollständig). */
  aufbauen(verzoegerung = 0) {
    if (this.reduziert || !this.sj) { this.auf = 1; this.zeichne(); return; }
    this.auf = 0;
    this.aufbauSeit = performance.now() + verzoegerung;
    this.zeichne();
    this.wecke();
  }

  anhalten(an) {
    if (an === this.angehalten) return;
    this.angehalten = an;
    if (an) {
      cancelAnimationFrame(this.raf);
      this.raf = 0;
      this.pauseSeit = performance.now();
    } else {
      if (this.aufbauSeit !== null) this.aufbauSeit += performance.now() - this.pauseSeit;
      this.letzt = 0;
      this.wecke();
    }
  }

  wecke() {
    if (!this.raf && !this.angehalten && !this.zerstoert) this.raf = requestAnimationFrame((t) => this.bild(t));
  }

  bild(t) {
    this.raf = 0;
    const dt = this.letzt ? Math.min(64, t - this.letzt) : 16;
    this.letzt = t;
    let weiter = false;
    let neu = false;
    if (this.aufbauSeit !== null) {
      const p = klemme((t - this.aufbauSeit) / AUFBAU_MS, 0, 1);
      if (p !== this.auf) { this.auf = p; neu = true; }
      if (p >= 1) this.aufbauSeit = null; else weiter = true;
    }
    const diff = this.zielHervor - this.hervor;
    if (Math.abs(diff) > 0.003) {
      this.hervor += diff * Math.min(1, dt / 240);      // weich nachführen, ohne Überschwingen
      neu = true;
      weiter = true;
    } else if (diff !== 0) {
      this.hervor = this.zielHervor;
      neu = true;
    }
    if (neu) this.zeichne();
    if (weiter) this.wecke(); else this.letzt = 0;
  }

  zeichne() {
    if (!this.dmax) return;
    const g = this.leinwand.getContext('2d');
    if (!g) return;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.leinwand.width, this.leinwand.height);
    if (!this.sj) return;
    const mitte = (this.dmax * this.dpr) / 2;
    const zustand = { auf: this.auf, hervor: this.hervor, marke: this.marke };
    g.setTransform(this.dpr, 0, 0, this.dpr, mitte, mitte);
    zeichneSonnenjahr(g, this.sj, this.dmax, zustand);
    leuchten(this.leinwand);
    g.setTransform(this.dpr, 0, 0, this.dpr, mitte, mitte);
    if (this.kranz) zeichneKranz(g, this.sj, this.dmax, zustand);
  }

  zerstoere() {
    this.zerstoert = true;
    cancelAnimationFrame(this.raf);
  }
}

/**
 * Punktmatrix (CO₂-Folie): zwölf Spalten, jeder Punkt gleich groß und steht für dieselbe Menge, gelesen wie
 * Text (links oben beginnend). Die Punkte erscheinen ruhig nacheinander (CSS, keine Bildschleife); bei
 * reduzierter Bewegung stehen sie sofort da. Die Zellgröße folgt dem freien Platz (Container-Abfrage).
 */
function punktMatrix(anzahl) {
  const zeilen = Math.ceil(anzahl / MATRIX_SPALTEN);
  const takt = Math.min(14, 1400 / anzahl);              // ganze Matrix in höchstens ~1,4 s
  return h('div', { class: 'rb-matrix-feld', 'aria-hidden': 'true' },
    h('div', { class: 'rb-matrix', style: `--spalten:${MATRIX_SPALTEN};--zeilen:${zeilen}` },
      ...Array.from({ length: anzahl }, (_, i) => h('span', { class: 'rb-punkt', style: `--t:${Math.round(i * takt)}ms` }))));
}

// ====================================================================== Folien

function folie(typ, meta, ...kinder) {
  return h('section', {
    class: `rb-folie rb-folie--${typ}`, role: 'group', 'aria-roledescription': 'Folie',
    'aria-label': `${meta.index + 1} von ${meta.anzahl}`,
  }, ...kinder);
}

/** Platz für den Ring der Bühne (bzw. ein eigenes Instrument); die Mitte trägt Zahl, Jahr oder Zeichen. */
function ringPlatz(mitte, ...extra) {
  return h('div', { class: 'rb-ring-platz' }, ...extra, h('div', { class: 'rb-ring-mitte', 'aria-hidden': 'true' }, ...mitte));
}

function folieIntro(ctx, meta) {
  const { anlage, jahr, k } = ctx;
  const kwp = istZahl(anlage?.leistung_kwp) ? `${ganzOderKomma(anlage.leistung_kwp)}${NB}kWp` : '';
  const zeiger = window.matchMedia?.('(hover: hover) and (pointer: fine)').matches;
  // lange und kurze Fassung: auf kleinen Ringen passt „Ein Strahl je Tag“ in eine Zeile
  const legende = k.sj ? (k.sj.art === 'tage' ? ['Ein Lichtstrahl je Tag', 'Ein Strahl je Tag'] : ['Ein Bogen je Monat', 'Ein Bogen je Monat']) : null;
  const el = folie('intro', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber') }, 'Ihr Solarjahr', h('span', { class: 'rb-sr', text: ` ${jahr}` })),
      ringPlatz([
        h('span', { ...ein(2, 'rb-jahr'), text: String(jahr) }),
        legende ? h('span', ein(4, 'rb-ring-legende'),
          h('span', { class: 'rb-legende-lang', text: legende[0] }), h('span', { class: 'rb-legende-kurz', text: legende[1] })) : null,
      ]),
      h('div', { class: 'rb-fuss' },
        anlage?.name ? h('p', { ...ein(5, 'rb-intro-name'), text: anlage.name }) : null,
        h('p', { ...ein(6, 'rb-intro-meta'), text: [kwp, k.zeitraum].filter(Boolean).join(' · ') })),
      k.sj ? h('p', { class: 'rb-sr', text: sonnenjahrText(k) }) : null),
    h('p', { ...ein(9, 'rb-hinweis') },
      h('span', { text: zeiger ? 'Klicken Sie rechts, um weiterzublättern' : 'Tippen Sie rechts, um weiterzublättern' }),
      ikon('weiter')));
  return { el, ansage: `Ihr Solarjahr ${jahr}. ${anlage?.name ? `${anlage.name}. ` : ''}${k.zeitraum}. ${sonnenjahrText(k)}` };
}

function folieGesamt(ctx, meta) {
  const { k, jahr } = ctx;
  const z = zaehler(k.pv, (x) => zahl(x, k.pv < 100 ? 1 : 0), { dauer: 1900, klasse: 'rb-ring-zahl' });
  const zeile = h('span', { ...ein(2, 'rb-ring-zeile') }, z.el);
  const vj = vorjahrVergleich(k, jahr);
  let vjBlock = null;
  if (vj) {
    const max = Math.max(k.pv, k.vorjahr) * 1.04;
    vjBlock = h('div', ein(5, 'rb-vorjahr'),
      h('div', { class: 'rb-vorjahr-spur', 'aria-hidden': 'true' },
        h('span', { class: 'rb-vorjahr-fuell', style: `--w:${(k.pv / max).toFixed(3)}` }),
        h('span', { class: 'rb-vorjahr-marke', style: `--x:${(k.vorjahr / max).toFixed(3)}` },
          h('span', { text: String(jahr - 1) }))),
      h('p', { class: `rb-vorjahr-text${vj.plus ? ' rb-vorjahr-text--plus' : ''}`, text: vj.text }));
  }
  const km = zaehler(k.km, (x) => zahl(x, 0), { dauer: 2200, klasse: 'rb-km' });
  const erde = k.km >= ERDUMFANG_KM;
  const annahme = `Annahme: ${AUTO_KWH_JE_100KM}${NB}kWh je 100${NB}km.`;
  const el = folie('gesamt', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Ihr Jahresertrag' }),
      ringPlatz([zeile, h('span', { ...ein(3, 'rb-ring-einheit'), text: 'kWh' })]),
      h('div', { class: 'rb-fuss' },
        h('p', { ...ein(4, 'rb-unter') }, h('span', { class: 'rb-sr', text: `${k.pvText}${NB}kWh ` }),
          `Sonnenstrom hat Ihre Anlage ${jahr} erzeugt.`),
        vjBlock,
        h('div', ein(6, 'rb-vergleich'),
          h('p', { class: 'rb-vergleich-haupt' }, 'Das reicht für ', h('span', { class: 'rb-vergleich-zahl' }, `ca.${NB}`, km.el, `${NB}km`),
            h('span', { class: 'rb-sr', text: `ca.${NB}${zahl(k.km)}${NB}km` }), ' im E-Auto.'),
          h('p', { class: 'rb-annahme', text: `${erde ? 'Weiter als einmal um die Erde. ' : ''}${annahme}` })))));
  return {
    el,
    ansage: `${k.pvText}${NB}kWh Sonnenstrom hat Ihre Anlage ${jahr} erzeugt. ${vj ? `${vj.text} ` : ''}Das reicht für ca.${NB}${zahl(k.km)}${NB}km im E-Auto. `
      + `${annahme}${erde ? ' Weiter als einmal um die Erde.' : ''}`,
    start() { passeEin(zeile, RING_ZAHL); z.start(350); km.start(1000); },
    anpassen() { passeEin(zeile, RING_ZAHL); },
  };
}

function folieTag(ctx, meta) {
  const { d, k } = ctx;
  const t = d.bester_tag;
  const z = zaehler(t.pv_kwh, (x) => zahl(x, 1), { dauer: 1500, klasse: 'rb-ring-zahl' });
  const zeile = h('span', { ...ein(2, 'rb-ring-zeile') }, z.el);
  const faktor = k.schnitt ? t.pv_kwh / k.schnitt : 0;
  const ganz = Math.abs(faktor - Math.round(faktor)) < 0.05 || faktor >= 10;
  const faktorText = faktor >= 1.3 ? `${zahl(faktor, ganz ? 0 : 1)}-mal so viel wie an einem Durchschnittstag.` : '';
  const datum = `${wochentag(t.datum)}, ${datumLang(t.datum, { jahr: false })}`;
  const el = folie('tag', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Ihr stärkster Tag' }),
      ringPlatz([zeile, h('span', { ...ein(3, 'rb-ring-einheit'), text: 'kWh' })]),
      h('div', { class: 'rb-fuss' },
        h('p', { ...ein(4, 'rb-datum'), text: datum }),
        h('p', { ...ein(5, 'rb-unter') }, h('span', { class: 'rb-sr', text: `${zahl(t.pv_kwh, 1)}${NB}kWh ` }), 'an einem einzigen Tag.'),
        faktorText ? h('p', { ...ein(6, 'rb-zusatz'), text: faktorText }) : null)));
  return {
    el,
    ansage: `Ihr stärkster Tag: ${datum} mit ${zahl(t.pv_kwh, 1)}${NB}kWh. ${faktorText}`,
    start() { passeEin(zeile, RING_ZAHL); z.start(300); },
    anpassen() { passeEin(zeile, RING_ZAHL); },
  };
}

function folieMonat(ctx, meta) {
  const { k } = ctx;
  const bm = k.besterMonat;
  const bi = k.besterMonatIndex;
  const max = Math.max(1, ...k.monate.filter(istZahl));
  const anteil = bm && k.pv > 0 ? Math.round((bm.pv_kwh / k.pv) * 100) : null;
  const liste = h('ol', { class: 'rb-saeulen', 'aria-label': 'Sonnenstrom je Monat' },
    ...k.monate.map((wert, i) => {
      const hat = istZahl(wert);
      const hoehe = hat ? Math.max(0.02, wert / max).toFixed(3) : 0;
      return h('li', { class: `rb-saeule${i === bi ? ' rb-saeule--beste' : ''}${hat ? '' : ' rb-saeule--leer'}`, style: `--i:${i};--h:${hoehe}` },
        h('span', { class: 'rb-saeule-spur', 'aria-hidden': 'true' },
          hat ? h('span', { class: 'rb-saeule-balken' }) : null,
          i === bi ? h('span', { class: 'rb-saeule-wert', text: zahl(wert) }) : null),
        h('span', { class: 'rb-saeule-name', 'aria-hidden': 'true', text: MONATSKUERZEL[i] }),
        h('span', { class: 'rb-sr', text: `${monatName(i + 1)}: ${hat ? `${zahl(wert)}${NB}kWh` : 'keine Daten'}` }));
    }));
  const name = bm ? monatName(bi + 1) : '';
  const held = h('p', { ...ein(1, 'rb-held rb-held--wort'), text: name });
  const el = folie('monat', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Ihr Sonnenmonat' }),
      held,
      h('p', { ...ein(2, 'rb-unter') }, h('span', { class: 'rb-wert', text: `${zahl(bm.pv_kwh)}${NB}kWh` }),
        anteil ? ` – ${anteil}${NB}% Ihres Jahresertrags.` : '.'),
      h('div', ein(3, 'rb-diagramm'), liste, h('p', { class: 'rb-diagramm-notiz', 'aria-hidden': 'true', text: 'kWh je Monat' }))));
  return {
    el,
    ansage: `Ihr Sonnenmonat: ${name} mit ${zahl(bm.pv_kwh)}${NB}kWh${anteil ? `, ${anteil}${NB}% Ihres Jahresertrags` : ''}.`,
    start() { passeEin(held); },
    anpassen() { passeEin(held); },
  };
}

/** Präziser Ring für einen Anteil (0–100): Skala mit 100 Teilstrichen, feiner Bogen, Kopf als Lichtpunkt (ohne Glühen). */
function messring(wert) {
  const v = klemme(wert, 0, 100).toFixed(2);
  const skala = Array.from({ length: 100 }, (_, i) => {
    const gross = i % 10 === 0;
    return s('line', { class: gross ? 'ist-gross' : null, x1: 0, y1: -86, x2: 0, y2: gross ? -92.5 : -89.5, transform: `rotate(${i * 3.6})` });
  });
  return s('svg', { class: 'rb-messring', viewBox: '-100 -100 200 200', 'aria-hidden': 'true', focusable: 'false', style: `--v:${v}` },
    s('g', { class: 'rb-mess-skala' }, ...skala),
    s('g', { transform: 'rotate(-90)' },
      s('circle', { class: 'rb-mess-spur', r: 78, pathLength: 100 }),
      s('circle', { class: 'rb-mess-bogen', r: 78, pathLength: 100 })),
    s('g', { class: 'rb-mess-kopf' },
      s('circle', { class: 'rb-mess-kopf-punkt', cx: 0, cy: -78, r: 2.4 })));
}

function folieAutarkie(ctx, meta) {
  const { d, k } = ctx;
  const autarkie = klemme(k.autarkie, 0, 100);
  const ev = istZahl(k.eigenverbrauch) ? klemme(k.eigenverbrauch, 0, 100) : null;
  const z = zaehler(autarkie, (x) => zahl(x, 0), { dauer: 1600, klasse: 'rb-ring-zahl' });
  const at = d.autarkster_tag;
  const el = folie('autarkie', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Selbst versorgt' }),
      ringPlatz([h('span', { ...ein(2, 'rb-ring-zeile') }, z.el, h('span', { class: 'rb-ring-prozent', text: '%' }))],
        h('div', { class: 'rb-messring-halter' }, messring(autarkie))),
      h('div', { class: 'rb-fuss' },
        h('p', { ...ein(3, 'rb-unter') }, h('span', { class: 'rb-sr', text: `${zahl(autarkie, 0)}${NB}% ` }), 'Ihres Strombedarfs hat die Sonne gedeckt.'),
        ev !== null ? h('div', ein(5, 'rb-anteil'),
          h('p', { class: 'rb-anteil-titel', 'aria-hidden': 'true', text: 'Ihr Sonnenstrom' }),
          h('div', { class: 'rb-anteil-balken', 'aria-hidden': 'true' },
            h('span', { class: 'rb-anteil-selbst', style: `--w:${(ev / 100).toFixed(3)}` }),
            h('span', { class: 'rb-anteil-netz' })),
          h('p', { class: 'rb-anteil-text' },
            h('span', { class: 'rb-anteil-eintrag rb-anteil-eintrag--selbst' }, h('span', { class: 'rb-wert', text: `${zahl(ev, 0)}${NB}%` }), ' selbst genutzt'),
            h('span', { class: 'rb-anteil-eintrag rb-anteil-eintrag--netz' }, h('span', { class: 'rb-wert', text: `${zahl(100 - ev, 0)}${NB}%` }), ' ins Netz')),
          h('p', { class: 'rb-sr', text: `${zahl(ev, 0)}${NB}% Ihres Sonnenstroms haben Sie selbst genutzt, ${zahl(100 - ev, 0)}${NB}% gingen ins Netz.` })) : null,
        at && istZahl(at.autarkie_prozent) && at.autarkie_prozent >= 90
          ? h('p', { ...ein(6, 'rb-chip'), text: `Unabhängigster Tag: ${datumLang(at.datum, { jahr: false })} mit ${zahl(at.autarkie_prozent, 0)}${NB}%` })
          : null)));
  return {
    el,
    ansage: `${zahl(autarkie, 0)}${NB}% Ihres Strombedarfs hat die Sonne gedeckt.${ev !== null ? ` ${zahl(ev, 0)}${NB}% Ihres Sonnenstroms haben Sie selbst genutzt.` : ''}`,
    start() { z.start(250); },
  };
}

/** Vorteil: mehrere geschätzte Beträge auf einer Folie – daher einmal „Geschätzt“ statt „ca.“ vor jeder Zahl. */
function folieVorteil(ctx, meta) {
  const { k, jahr } = ctx;
  const z = zaehler(k.vorteil, (x) => zahl(x, 0), { dauer: 1800 });
  const held = h('p', ein(1, 'rb-held'), z.el, h('span', { class: 'rb-einheit', text: '€' }));
  const proTag = k.tage ? k.vorteil / k.tage : null;
  const hinweis = ohneCo2Teil(mitCo2Zeichen(k.annahmen.hinweis)) || 'Geschätzt aus Eigenverbrauch und Einspeisung.';
  const t = k.teile;
  const cent = (eur) => `${zahl(eur * 100, 0)}${NB}ct`;
  const euroGanz = (eur) => `${zahl(eur, 0)}${NB}€`;
  const teile = t ? h('div', ein(3, 'rb-teile'),
    h('div', { class: 'rb-teile-balken', 'aria-hidden': 'true' },
      h('span', { class: 'rb-teil rb-teil--selbst', style: `--a:${t.selbst.toFixed(1)}` }),
      h('span', { class: 'rb-teil rb-teil--netz', style: `--a:${t.netz.toFixed(1)}` })),
    h('ul', { class: 'rb-teile-liste' },
      h('li', { class: 'rb-teil-zeile rb-teil-zeile--selbst' },
        h('span', { class: 'rb-teil-name', text: 'Weniger Strom gekauft' }),
        h('span', { class: 'rb-teil-wert', text: euroGanz(t.selbst) }),
        h('span', { class: 'rb-teil-notiz', text: `selbst genutzt, je kWh ${cent(t.bezug)}` })),
      h('li', { class: 'rb-teil-zeile rb-teil-zeile--netz' },
        h('span', { class: 'rb-teil-name', text: 'Einspeisevergütung' }),
        h('span', { class: 'rb-teil-wert', text: euroGanz(t.netz) }),
        h('span', { class: 'rb-teil-notiz', text: `ins Netz, je kWh ${cent(t.verguetung)}` })))) : null;
  const unter = proTag ? `Geschätzt – das sind ${euro(proTag)} an jedem Tag.` : 'Geschätzt aus Eigenverbrauch und Einspeisung.';
  const el = folie('vorteil', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: `Ihr Vorteil ${jahr}` }),
      held,
      h('p', { ...ein(2, 'rb-unter') }, h('span', { class: 'rb-sr', text: `${euroGanz(k.vorteil)}. ` }), h('span', { class: 'rb-unter-text', text: unter })),
      teile,
      h('p', { ...ein(4, 'rb-annahme'), text: hinweis })));
  const teileText = t ? ` Davon ${euroGanz(t.selbst)} durch weniger gekauften Strom und ${euroGanz(t.netz)} Einspeisevergütung.` : '';
  return {
    el,
    ansage: `Ihr geschätzter Vorteil ${jahr}: ${euroGanz(k.vorteil)}.${proTag ? ` Das sind ${euro(proTag)} an jedem Tag.` : ''}${teileText} ${hinweis}`,
    start() { passeEin(held); z.start(450); },
    anpassen() { passeEin(held); },
  };
}

/** Klima: eingespartes CO₂ als ruhige Punktmatrix – jeder Punkt gleich groß, jeder dieselbe runde Menge. */
function folieCo2(ctx, meta) {
  const { k, jahr } = ctx;
  const tonnen = k.co2Tonnen;
  const wert = tonnen ? k.co2 / 1000 : k.co2;
  const z = zaehler(wert, (x) => zahl(x, tonnen ? 1 : 0), { dauer: 1700 });
  const held = h('p', ein(1, 'rb-held'), h('span', { class: 'rb-ca', text: 'ca.' }), z.el, h('span', { class: 'rb-einheit', text: tonnen ? 't' : 'kg' }));
  const a = k.annahmen;
  const quelle = [
    istZahl(a.co2_kg_kwh) && a.co2_kg_kwh > 0 ? `Geschätzt mit ${co2Faktor(a.co2_kg_kwh)} CO₂ je kWh Netzstrom.` : 'Geschätzt.',
    a.co2_quelle ? `Quelle: ${String(a.co2_quelle).replace(/\.?$/, '.')}` : '',
  ].filter(Boolean).join(' ');
  const menge = punktMenge(k.co2);
  const anzahl = Math.max(1, Math.round(k.co2 / menge));
  const legende = `Jeder Punkt steht für ${mengeText(menge)} CO₂.`;
  const el = folie('co2', meta,
    h('div', { class: 'rb-inhalt' },
      h('h2', { ...ein(0, 'rb-ueber'), text: 'Gut fürs Klima' }),
      held,
      h('p', { ...ein(2, 'rb-unter') }, h('span', { class: 'rb-sr', text: `${tonnen ? `${zahl(wert, 1)} Tonnen` : `${zahl(wert, 0)} Kilogramm`} ` }),
        'CO', h('sub', { text: '2' }), ` hat Ihr Sonnenstrom ${jahr} eingespart.`),
      punktMatrix(anzahl),
      h('p', { ...ein(3, 'rb-matrix-legende'), text: legende }),
      h('p', { ...ein(4, 'rb-annahme'), text: quelle })));
  return {
    el,
    ansage: `Ca. ${zahl(wert, tonnen ? 1 : 0)} ${tonnen ? 'Tonnen' : 'Kilogramm'} CO2 hat Ihr Sonnenstrom ${jahr} eingespart. ${legende} ${quelle}`,
    start() { passeEin(held); z.start(300); },
    anpassen() { passeEin(held); },
  };
}

// ---------------------------------------------------------------------- Gemeinschaft: GEA, Stufen, Vergleich

// Was bei wenig Platz (große Schrift, kleine Geräte) nacheinander wegfällt; Bildschirmleser hören immer alles
const GEA_VERZICHT = ['ist-eng', 'ohne-balken', 'ohne-monat'];
const STUFEN_VERZICHT = ['ist-eng', 'ohne-werte', 'ohne-notizen'];
const DANKE_VERZICHT = ['ohne-kacheln'];

/** Stufenmarke in der großen Fassung (stufenmarke.js); die Story färbt sie mit den dunklen Tönen (CSS). */
function grosseMarke(stufe, vorlaeufig) {
  const st = gueltigeStufe(stufe);
  return stufenMarke(st, st ? stufenNummer(st) : 0, { vorlaeufig: !!(st && vorlaeufig), gross: true });
}

/** Stufenwort im Metallton (vorläufig neutral); `data-wort` trägt den Lichtschweif der höchsten Stufe. */
function stufenWortEl(stufe, vorlaeufig) {
  const st = gueltigeStufe(stufe);
  const text = stufenWort(st, vorlaeufig);
  return h('span', {
    class: `rb-stufe-wort rb-ton--${st || 'keine'}${st && vorlaeufig ? ' ist-vorlaeufig' : ''}`,
    'data-wort': text, text,
  });
}

/** GEA (7.4): Summen des Netzbetreibers. Die Abgabe als feine Linie: im Haus genutzt und ins Netz. */
function folieGea(ctx, meta) {
  const { d } = ctx;
  const g = geaDaten(d);
  const jahr = g.jahr || ctx.jahr;
  const z = zaehler(g.imHaus, (x) => zahl(x, 0), { dauer: 1800 });
  const held = h('p', ein(1, 'rb-held rb-held--leicht'), z.el, h('span', { class: 'rb-einheit', 'aria-hidden': 'true', text: 'kWh' }));
  const an = g.wohnungen === 1 ? 'an 1 Wohnung' : g.wohnungen ? `an ${g.wohnungen} Wohnungen` : 'an die Wohnungen';
  const satz = `Sonnenstrom gingen ${jahr} ${an} im Haus.`;
  const aufteilung = g.prozent !== null && g.insNetz !== null
    ? `${zahl(g.prozent, 1)}${NB}% der Abgabe blieben im Haus, ${zahl(g.insNetz, 0)}${NB}kWh gingen ins Netz.` : '';
  const monat = g.besterMonat ? `Stärkster Monat: ${g.besterMonat.name} mit ${zahl(g.besterMonat.kwh, 0)}${NB}kWh.` : '';
  const gk = stufenListe(d).find((k) => k.schluessel === 'gemeinschaft' && gueltigeStufe(k.stufe));
  const stufeText = gk ? `Gemeinschaft: ${stufenWort(gk.stufe, gk.vorlaeufig)}.` : '';
  const inhalt = h('div', { class: 'rb-inhalt' },
    h('h2', { ...ein(0, 'rb-ueber'), text: 'Gemeinsam im Haus' }),
    held,
    h('p', ein(2, 'rb-unter'), h('span', { class: 'rb-sr', text: `${zahl(g.imHaus, 0)}${NB}kWh ` }), satz),
    g.prozent !== null ? h('div', ein(3, 'rb-gea-teile'),
      // links grün, was im Haus blieb; rechts Kupfer, was ins Netz ging (wie „Selbst versorgt“); der Satz erklärt es
      h('div', { class: 'rb-gea-balken', 'aria-hidden': 'true', style: `--w:${(g.prozent / 100).toFixed(3)}` },
        h('span', { class: 'rb-gea-haus' }), h('span', { class: 'rb-gea-netz' })),
      aufteilung ? h('p', { class: 'rb-gea-satz', text: aufteilung }) : null) : null,
    monat || gk ? h('div', ein(4, 'rb-gea-zeilen'),
      monat ? h('p', { class: 'rb-gea-zeile', text: monat }) : null,
      gk ? h('p', { class: 'rb-gea-zeile rb-gea-stufe' },
        h('span', { class: 'rb-sr', text: stufeText }),
        h('span', { 'aria-hidden': 'true' }, 'Gemeinschaft: ', stufenWortEl(gk.stufe, gk.vorlaeufig), '.'),
        h('span', { class: 'rb-gea-marke', 'aria-hidden': 'true' }, grosseMarke(gk.stufe, gk.vorlaeufig))) : null) : null,
    g.fusszeile ? h('p', { ...ein(5, 'rb-annahme rb-gea-fuss'), text: g.fusszeile }) : null);
  const el = folie('gea', meta, inhalt);
  return {
    el,
    ansage: `Gemeinsam im Haus: ${zahl(g.imHaus, 0)}${NB}kWh ${satz} ${[aufteilung, monat, stufeText, g.fusszeile].filter(Boolean).join(' ')}`.trim(),
    start() { passeEin(held); verdichte(inhalt, GEA_VERZICHT); z.start(350); },
    anpassen() { passeEin(held); verdichte(inhalt, GEA_VERZICHT); },
  };
}

/** Eine Zeile der Stufen-Folie: Name und Wert, darunter Marke und Stufenwort; für Bildschirmleser ein Satz. */
function stufenZeile(k, i, hoechste) {
  const st = gueltigeStufe(k.stufe);
  const vorl = !!(st && k.vorlaeufig);
  const name = String(k.name || '').trim();
  const zt = String(k.zeitraum_text || '').trim();
  // Winter: „Winter 2025/26“ – die Saison steht leiser hinter dem Namen
  const saison = name && zt.startsWith(`${name} `) ? zt.slice(name.length + 1) : '';
  const wt = wertTeile(k.wert_text);
  const satz = `${name}${saison ? ` ${saison}` : ''}: ${stufenWort(st, vorl)}${st ? `, Stufe ${stufenNummer(st)} von 5` : ''}`
    + `${wt ? `, ${wertGesprochen(k.wert_text)}` : ''}.`;
  return {
    satz,
    el: h('li', { class: `rb-stufe-zeile${hoechste ? ' rb-stufe-zeile--hoechste' : ''}`, style: `--z:${i}` },
      h('span', { class: 'rb-stufe-kopf', 'aria-hidden': 'true' },
        h('span', { class: 'rb-stufe-name' }, name, saison ? h('span', { class: 'rb-stufe-saison', text: ` ${saison}` }) : null),
        wt ? h('span', { class: 'rb-stufe-wert' }, h('span', { class: 'rb-stufe-zahl', text: wt.zahl }),
          wt.einheit ? h('span', { class: 'rb-stufe-einheit', text: `${NB}${wt.einheit}` }) : null) : null),
      h('span', { class: `rb-stufe${st ? '' : ' rb-stufe--keine'}`, 'aria-hidden': 'true' },
        grosseMarke(st, vorl), stufenWortEl(st, vorl)),
      h('span', { class: 'rb-sr', text: satz })),
  };
}

/** Stufen des Jahres (8.4): Zeilen erscheinen nacheinander, danach ein Lichtschweif über die höchste Stufe. */
function folieStufen(ctx, meta) {
  const { d, jahr } = ctx;
  const liste = stufenListe(d);
  const beste = hoechsteStufe(liste);
  const zeilen = liste.map((k, i) => stufenZeile(k, i, k === beste));
  const notizen = [d.stufen_hinweis, d.stufen_schaetzung].filter((t) => typeof t === 'string' && t.trim()).map((t) => t.trim());
  const inhalt = h('div', { class: 'rb-inhalt' },
    h('h2', { ...ein(0, 'rb-ueber'), text: `Ihre Stufen ${jahr}` }),
    h('ul', { class: 'rb-stufen', style: `--n:${zeilen.length}` }, ...zeilen.map((z) => z.el)),
    notizen.length ? h('div', { class: 'rb-stufen-fuss', style: `--z:${zeilen.length}` },
      ...notizen.map((t) => h('p', { class: 'rb-stufen-notiz', text: t }))) : null);
  const el = folie('stufen', meta, inhalt);
  return {
    el,
    ansage: `Ihre Stufen ${jahr}. ${zeilen.map((z) => z.satz).join(' ')} ${notizen.join(' ')}`.trim(),
    start() { verdichte(inhalt, STUFEN_VERZICHT); },
    anpassen() { verdichte(inhalt, STUFEN_VERZICHT); },
  };
}

/** „Top 20 %“ → { vor: 'Top', zahl: '20', einheit: '%' }; „2,7 GWh“ → { vor: '', zahl: '2,7', einheit: 'GWh' }. */
function grossTeile(text) {
  const t = String(text || '').trim();
  const m = /^(\D*?)[\s\u00a0\u202f]*(\d(?:[\d.,\s\u00a0\u202f]*\d)?)[\s\u00a0\u202f]*(\D*)$/.exec(t);
  return m ? { vor: m[1].trim(), zahl: m[2], einheit: m[3].trim() } : { vor: '', zahl: t, einheit: '' };
}

/** Skala der Anlagen von schwach (links) bis stark (rechts): feine Spur mit Teilstrichen je 10 %, das Band
    „Top p %“ leuchtet am rechten Ende. Zeigt nur das Band, nie einen Rang. */
function perzentilSkala(p) {
  return h('div', { ...ein(2, 'rb-skala'), 'aria-hidden': 'true', style: `--p:${p}` },
    h('span', { class: 'rb-skala-spur' }),
    ...Array.from({ length: 11 }, (_, i) => h('span', { class: 'rb-skala-strich', style: `--x:${i * 10}` })),
    h('span', { class: 'rb-skala-band' }));
}

/** Vergleich (8.4): das Band als große Aussage mit Skala, sonst die gemeinsame Leistung aller Anlagen. */
function folieVergleich(ctx, meta) {
  const v = vergleichDaten(ctx.d);
  const band = v.art === 'band';
  const t = grossTeile(v.gross);
  const pm = band ? /^Top[\s\u00a0\u202f]+(\d{1,2})[\s\u00a0\u202f]*%$/.exec(v.gross.trim()) : null;
  const p = pm ? Number(pm[1]) : 0;
  const ueber = band ? 'Anonymer Vergleich' : 'Alle FIX-PV-Anlagen';
  // sichtbar in Teilen gesetzt („Top“ leiser, Einheit klein), für Bildschirmleser als ein Ausdruck
  const held = h('p', ein(1, 'rb-held rb-held--leicht'),
    h('span', { class: 'rb-sr', text: v.gross.trim() }),
    t.vor ? h('span', { class: 'rb-held-vor', 'aria-hidden': 'true', text: t.vor }) : null,
    h('span', { class: 'rb-held-zahl', 'aria-hidden': 'true', text: t.zahl }),
    t.einheit ? h('span', { class: 'rb-einheit', 'aria-hidden': 'true', text: t.einheit }) : null);
  const klein = typeof v.klein === 'string' ? v.klein.trim() : '';
  const el = folie('vergleich', meta,
    h('div', { class: `rb-inhalt rb-vergleich-inhalt rb-vergleich--${v.art}` },
      h('h2', { ...ein(0, 'rb-ueber'), text: ueber }),
      held,
      p > 0 && p < 100 ? perzentilSkala(p) : null,
      h('p', { ...ein(3, 'rb-unter'), text: v.zeile.trim() }),
      klein ? h('p', { ...ein(4, 'rb-vergleich-klein'), text: klein }) : null));
  return {
    el,
    ansage: `${ueber}: ${v.gross.trim()}. ${v.zeile.trim()}.${klein ? ` ${klein}.` : ''}`.replace(/\.\./g, '.'),
    start() { passeEin(held); },
    anpassen() { passeEin(held); },
  };
}

function folieDanke(ctx, meta) {
  const { k, jahr, kontakt, story } = ctx;
  const ca = (text) => [h('span', { class: 'rb-ca-klein', text: 'ca.' }), `${NB}${text}`];
  // „geschätzt“ steht beim Vorteil im Namen, daher dort ohne „ca.“; das CO₂ ist ein einzelner Schätzwert
  const kacheln = [
    ['Sonnenstrom', [`${k.pvText}${NB}kWh`]],
    k.hatVerbrauch ? ['Selbst versorgt', [`${zahl(k.autarkie, 0)}${NB}%`]] : null,
    k.vorteil ? ['Vorteil, geschätzt', [`${zahl(k.vorteil, 0)}${NB}€`]] : null,
    k.co2 ? ['CO₂ eingespart', ca(k.co2Text)] : k.besterMonat ? ['Sonnenmonat', [monatName(k.besterMonatIndex + 1)]] : null,
  ].filter(Boolean);
  const status = h('p', { class: 'rb-teilen-status', role: 'status' });
  const teilen = h('button', { type: 'button', class: 'rb-knopf rb-knopf--primaer' }, ikon('teilen'), h('span', { text: 'Bild teilen' }));
  teilen.addEventListener('click', () => story.teilen(teilen, status));
  const schalter = k.stufeImBild ? stufenSchalter(k.stufeImBild, story) : null;
  const web = webKurz(kontakt);
  // Schlussbild wie ein Siegel: das Sonnenjahr vom Anfang, in der Mitte das Zeichen von FIX PV
  const siegel = ringPlatz([h('img', { ...ein(2, 'rb-siegel-logo'), src: LOGO_HELL_URL, alt: '', width: 600, height: 172 })]);
  siegel.classList.add('rb-ring-platz--siegel');
  const inhalt = h('div', { class: 'rb-inhalt' },
      h('p', { ...ein(0, 'rb-ueber'), text: `Ihr Solarjahr ${jahr}` }),
      siegel,
      h('h2', { ...ein(1, 'rb-danke-titel'), text: 'Danke für Ihr Vertrauen.' }),
      h('p', { ...ein(2, 'rb-danke-gruss') },
        h('span', { text: `Auf ein sonniges ${jahr + 1}.` }), web ? h('span', { class: 'rb-web', text: web }) : null,
        h('span', { class: 'rb-sr', text: ' Ihr Team von FIX PV.' })),
      h('ul', { ...ein(3, 'rb-kacheln'), 'aria-label': `Ihr Jahr ${jahr} in Zahlen` },
        ...kacheln.map(([name, wert]) => h('li', { class: 'rb-kachel' },
          h('span', { class: 'rb-kachel-name', text: name }), h('span', { class: 'rb-kachel-wert' }, ...wert)))));
  const el = folie(schalter ? 'danke rb-folie--mit-schalter' : 'danke', meta,
    inhalt,
    h('div', ein(5, 'rb-aktionen'),
      schalter,
      teilen,
      h('button', { type: 'button', class: 'rb-knopf rb-knopf--zweit', onclick: () => story.vonVorn() }, ikon('nochmal'), h('span', { text: 'Nochmals ansehen' })),
      status));
  const zahlen = kacheln.map(([n, w]) => `${n} ${w.map((x) => (typeof x === 'string' ? x : x.textContent)).join('')}`).join(', ');
  // Platz unten nach der echten Höhe der Knopfgruppe: Schalter und Knöpfe brechen bei großer Schrift um
  // (die Rechnung in rueckblick.css bleibt der Startwert). Die Knöpfe brauchen Platz: notfalls ohne Kacheln;
  // reicht es dann noch nicht (320 × 568 bei 200 %), stehen Titel und Vorschau des Schalters je einzeilig.
  const platzUnten = () => {
    const hoehe = el.querySelector('.rb-aktionen')?.offsetHeight || 0;
    if (hoehe > 0) el.style.setProperty('--rb-aktionen-h', `${hoehe}px`);
  };
  const zuEng = () => {
    const sichtbar = [...inhalt.children].filter((x) => x.offsetHeight > 0);
    const letztes = sichtbar[sichtbar.length - 1];
    const unten = inhalt.clientHeight - parseFloat(getComputedStyle(inhalt).paddingBottom);
    return !!letztes && letztes.offsetTop + letztes.offsetHeight > unten + 1;
  };
  const passeUnten = () => {
    el.classList.remove('rb-schalter-knapp');
    platzUnten();
    verdichte(inhalt, DANKE_VERZICHT);
    if (!schalter || !zuEng()) return;
    el.classList.add('rb-schalter-knapp');
    platzUnten();
    verdichte(inhalt, DANKE_VERZICHT);
  };
  return {
    el,
    ansage: `Danke für Ihr Vertrauen. Ihr Solarjahr ${jahr} in Zahlen: ${zahlen}. Mit „Bild teilen“ können Sie Ihr Solarjahr als Bild teilen.`,
    start() {
      passeUnten();
      story.bereiteTeilbildVor().catch(() => {});
    },
    anpassen() { passeUnten(); },
  };
}

let schalterNr = 0;
/** Schalter „Stufe im Bild zeigen“ (8.4): Standard aus, wird nicht gemerkt; darunter, welche Zeile ins Bild käme. */
function stufenSchalter(zeile, story) {
  schalterNr += 1;
  const titelId = `rb-schalter-titel-${schalterNr}`;
  const vorschauId = `rb-schalter-vorschau-${schalterNr}`;
  const vorschau = bildZeileTeile(zeile).join('');
  const knopf = h('button', {
    type: 'button', role: 'switch', class: 'rb-schalter', 'aria-checked': story.mitStufe ? 'true' : 'false',
    'aria-labelledby': titelId, 'aria-describedby': vorschauId,
  },
  h('span', { class: 'rb-schalter-text' },
    h('span', { id: titelId, class: 'rb-schalter-titel', text: 'Stufe im Bild zeigen' }),
    h('span', { id: vorschauId, class: 'rb-schalter-vorschau', text: vorschau })),
  h('span', { class: 'rb-schalter-spur', 'aria-hidden': 'true' }, h('span', { class: 'rb-schalter-knopf' })));
  knopf.addEventListener('click', () => {
    story.mitStufe = !story.mitStufe;
    knopf.setAttribute('aria-checked', story.mitStufe ? 'true' : 'false');
    story.teilbild = null;                        // neu zeichnen, mit bzw. ohne Zeile
    story.bereiteTeilbildVor().catch(() => {});
  });
  return knopf;
}

function folienFuer(ctx) {
  const { d, k } = ctx;
  const liste = [{ id: 'intro', ring: true, baue: folieIntro, dauer: 7000 }];
  liste.push({ id: 'gesamt', ring: true, baue: folieGesamt, dauer: 6500 });
  if (d.bester_tag && d.bester_tag.pv_kwh > 0) liste.push({ id: 'tag', ring: true, hervor: 1, baue: folieTag });
  if (k.besterMonat && k.monate.some(istZahl)) liste.push({ id: 'monat', baue: folieMonat });
  if (k.hatVerbrauch) liste.push({ id: 'autarkie', baue: folieAutarkie, dauer: 6500 });
  if (k.vorteil) liste.push({ id: 'vorteil', baue: folieVorteil, dauer: 7000 });
  if (k.co2) liste.push({ id: 'co2', baue: folieCo2, dauer: 6500 });
  // Gemeinschaft (VERTRAG-GEMEINSCHAFT.md 8.4): jede Folie nur mit Daten
  if (geaDaten(d)) liste.push({ id: 'gea', baue: folieGea, dauer: 8000 });
  if (stufenListe(d).length) liste.push({ id: 'stufen', baue: folieStufen, dauer: 8000 });
  if (vergleichDaten(d)) liste.push({ id: 'vergleich', baue: folieVergleich, dauer: 6000 });
  liste.push({ id: 'danke', ring: true, baue: folieDanke });
  return liste;
}

// ====================================================================== Story (Dialog, Bedienung)

class Story {
  constructor({ anlage, jahr, holeJson, kontakt, beimSchliessen }) {
    Object.assign(this, { anlage, jahr, holeJson, kontakt, beimSchliessen });
    this.reduziert = reduzierteBewegung();
    this.auto = !this.reduziert;            // reduzierte Bewegung: kein automatisches Weiterblättern
    this.pausen = new Set();
    this.folien = [];
    this.index = -1;
    this.aktuell = null;
    this.uhr = null;
    this.rest = DAUER_MS;
    this.geschlossen = false;
    this.abbau = [];
    this.klickSperre = 0;
    this.aufgebaut = false;
    this.mitStufe = false;                  // Stufe im Teilbild: Standard aus, wird nicht gemerkt
    this.steuerung = { schliessen: () => this.schliessen() };
  }

  an(ziel, typ, fn, optionen) {
    ziel.addEventListener(typ, fn, optionen);
    this.abbau.push(() => ziel.removeEventListener(typ, fn, optionen));
  }

  async oeffnen() {
    this.vorherFokus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    await ladeCss();
    if (this.geschlossen) return;
    this.baueGeruest();
    document.body.append(this.wurzel);
    this.buehne.mass(this.rahmen);
    this.sperreHintergrund();
    this.bindeEreignisse();
    this.wurzel.focus({ preventScroll: true });
    // Nicht auf die Daten warten: Der Dialog zeigt Laden und Fehler selbst, der Aufrufer bekommt sofort die Steuerung.
    this.lade().catch((fehler) => console.error('Rückblick:', fehler));
  }

  baueGeruest() {
    this.buehne = new Buehne(this.reduziert);
    this.live = h('p', { class: 'rb-sr', 'aria-live': 'polite', 'aria-atomic': 'true' });
    this.balken = h('div', { class: 'rb-fortschritt', 'aria-hidden': 'true' });
    this.knopfPause = h('button', { type: 'button', class: 'rb-rund rb-pause', onclick: () => this.umschaltenAuto() });
    this.knopfZu = h('button', { type: 'button', class: 'rb-rund', 'aria-label': 'Rückblick schließen', title: 'Schließen', onclick: () => this.schliessen() }, ikon('zu'));
    // Tippzonen: Mit der Tastatur zeigt eine schlanke Lichtkante am Rand samt Pfeilmarke den Fokus (CSS),
    // statt die halbe Folie zu umrahmen; mit feinem Zeiger erscheint die Marke beim Überfahren.
    const marke = () => h('span', { class: 'rb-zone-marke', 'aria-hidden': 'true' }, ikon('weiter'));
    this.zoneZurueck = h('button', { type: 'button', class: 'rb-zone rb-zone--zurueck', 'aria-label': 'Vorherige Folie', onclick: () => this.tippZone(-1) }, marke());
    this.zoneWeiter = h('button', { type: 'button', class: 'rb-zone rb-zone--weiter', 'aria-label': 'Nächste Folie', onclick: () => this.tippZone(1) }, marke());
    this.ebene = h('div', { class: 'rb-folien' });
    this.rahmen = h('div', { class: 'rb-rahmen ist-laden' },
      this.buehne.el,
      h('div', { class: 'rb-kopf' },
        this.balken,
        h('div', { class: 'rb-kopfzeile' },
          h('img', { class: 'rb-kopf-logo', src: LOGO_HELL_URL, alt: 'FIX PV', width: 600, height: 172 }),
          this.knopfPause, this.knopfZu)),
      this.ebene, this.zoneZurueck, this.zoneWeiter, this.live);
    this.wurzel = h('div', { class: 'rb', role: 'dialog', 'aria-modal': 'true', 'aria-label': `Ihr Solarjahr ${this.jahr}`, tabindex: '-1' }, this.rahmen);
    this.zeigeAutoZustand();
  }

  sperreHintergrund() {
    this.inertGesetzt = [];
    for (const el of document.body.children) {
      if (el === this.wurzel || el.inert || el.tagName === 'SCRIPT') continue;
      el.inert = true;
      this.inertGesetzt.push(el);
    }
    document.documentElement.classList.add('rb-offen');
  }

  bindeEreignisse() {
    this.an(document, 'keydown', (e) => this.beiTaste(e), true);
    this.an(document, 'visibilitychange', () => (document.visibilityState === 'hidden' ? this.pause('sichtbar') : this.fortsetzen('sichtbar')));
    this.an(window, 'resize', () => this.beiGroesse());
    const r = this.rahmen;
    this.an(r, 'pointerdown', (e) => this.beiDruck(e));
    this.an(r, 'pointermove', (e) => this.beiZug(e));
    this.an(r, 'pointerup', (e) => this.beiLoslassen(e, false));
    this.an(r, 'pointercancel', (e) => this.beiLoslassen(e, true));
    this.an(r, 'contextmenu', (e) => { if (!e.target.closest('a')) e.preventDefault(); });
  }

  beiGroesse() {
    if (this.geschlossen) return;
    this.buehne.mass(this.rahmen);
    try { this.aktuell?.anpassen?.(); } catch { /* egal */ }
    this.platziereRing({ sofort: true });
  }

  // ------------------------------------------------------------------ Laden und Zustände

  async lade() {
    this.zeigeStatus(null);
    this.rahmen.classList.add('ist-laden');
    let laderSeit = 0;
    const lader = setTimeout(() => { laderSeit = performance.now(); this.zeigeLaden(); }, 250);
    try {
      if (!this.anlage?.id || typeof this.holeJson !== 'function') throw Object.assign(new Error('Aufruf ohne Anlage oder holeJson'), { status: -2 });
      const pfad = `/api/anlagen/${encodeURIComponent(this.anlage.id)}/jahr?jahr=${encodeURIComponent(this.jahr)}`;
      const daten = await this.holeJson(pfad);
      clearTimeout(lader);
      if (laderSeit) await warte(Math.max(0, 650 - (performance.now() - laderSeit)));
      if (this.geschlossen) return;
      if (!daten || !daten.summe || !(daten.summe.pv_kwh > 0)) { this.zeigeFehler(null, { leer: true }); return; }
      this.starteStory(daten);
    } catch (fehler) {
      clearTimeout(lader);
      if (this.geschlossen) return;
      if (fehler?.status === 401) { this.schliessen(); return; }   // App zeigt die Anmeldung
      if (fehler?.status === -2) console.error('Rückblick:', fehler);
      this.zeigeFehler(fehler);
    }
  }

  zeigeStatus(el) {
    this.ebene.replaceChildren(...(el ? [el] : []));
    this.aktuell = null;
    this.index = -1;
    this.folien = [];
    this.balken.replaceChildren();
    this.zoneZurueck.hidden = true;
    this.zoneWeiter.hidden = true;
    this.knopfPause.hidden = true;
    this.rahmen.dataset.folie = '';
    this.buehne.stelle({ an: false });
    this.stoppeUhr();
  }

  zeigeLaden() {
    if (this.geschlossen || this.folien.length) return;
    this.zeigeStatus(h('div', { class: 'rb-status rb-status--laden', role: 'status' },
      h('span', { class: 'rb-lader', 'aria-hidden': 'true' }),
      h('p', { class: 'rb-status-titel', text: `Ihr Solarjahr ${this.jahr}` }),
      h('p', { class: 'rb-status-text', text: 'wird zusammengestellt …' })));
  }

  zeigeFehler(fehler, { leer = false } = {}) {
    const st = fehler?.status;
    let text = 'Ihr Rückblick konnte gerade nicht geladen werden.';
    if (leer) text = `Für ${this.jahr} liegen noch keine Ertragsdaten vor.`;
    else if (st === 0) text = 'Keine Verbindung. Bitte prüfen Sie Ihre Internetverbindung.';
    else if (st === 422 || st === 404) text = `Für ${this.jahr} gibt es noch keinen Rückblick.`;
    else if (st === 503) text = 'Die Anlagendaten sind gerade nicht erreichbar. Bitte versuchen Sie es später noch einmal.';
    const nochmal = h('button', { type: 'button', class: 'rb-knopf rb-knopf--primaer', onclick: () => this.lade() }, ikon('nochmal'), h('span', { text: 'Erneut versuchen' }));
    this.rahmen.classList.remove('ist-laden');
    this.zeigeStatus(h('div', { class: 'rb-status rb-status--fehler', role: 'alert' },
      h('span', { class: 'rb-status-ikon' }, ikon('warnung')),
      h('p', { class: 'rb-status-titel', text: leer ? 'Noch kein Rückblick' : 'Rückblick gerade nicht verfügbar' }),
      h('p', { class: 'rb-status-text', text }),
      h('div', { class: 'rb-status-knoepfe' },
        leer ? null : nochmal,
        h('button', { type: 'button', class: 'rb-knopf rb-knopf--zweit', onclick: () => this.schliessen() }, h('span', { text: 'Schließen' })))));
    (leer ? this.ebene.querySelector('.rb-knopf') : nochmal).focus({ preventScroll: true });
  }

  starteStory(daten) {
    const k = kennzahlen(daten, this.anlage, this.jahr);
    this.ctx = { d: daten, k, anlage: this.anlage, jahr: this.jahr, kontakt: this.kontakt, reduziert: this.reduziert, story: this, buehne: this.buehne };
    this.teilbild = null;
    this.zeigeStatus(null);
    this.buehne.daten(k.sj, k.besterTagKurz);
    this.folien = folienFuer(this.ctx);
    this.rahmen.classList.remove('ist-laden');
    this.zoneZurueck.hidden = false;
    this.zoneWeiter.hidden = false;
    this.knopfPause.hidden = false;
    if (this.wurzel.contains(document.activeElement) === false || document.activeElement === document.body) this.wurzel.focus({ preventScroll: true });
    this.aufgebaut = false;
    this.zeige(0, 1);
  }

  // ------------------------------------------------------------------ Folienwechsel

  zeige(index, richtung = 1, { aufbau = false } = {}) {
    const def = this.folien[index];
    if (!def || this.geschlossen) return;
    const alt = this.aktuell;
    const fokusDrin = alt?.el.contains(document.activeElement);
    if (alt) {
      try { alt.stopp?.(); } catch { /* egal */ }
      alt.el.classList.add(richtung < 0 ? 'rb-raus-rechts' : 'rb-raus-links');
      alt.el.setAttribute('aria-hidden', 'true');
      alt.el.inert = true;
      const weg = alt.el;
      setTimeout(() => weg.remove(), this.reduziert ? 0 : 480);
    }
    const neu = def.baue(this.ctx, { index, anzahl: this.folien.length });
    neu.el.classList.add(richtung < 0 ? 'rb-von-links' : 'rb-von-rechts');
    this.aktuell = neu;
    this.index = index;
    this.ebene.append(neu.el);
    this.rahmen.dataset.folie = def.id;
    this.platziereRing({ sofort: !alt });
    if (def.id === 'intro' && (aufbau || !this.aufgebaut)) {
      this.aufgebaut = true;
      this.buehne.aufbauen(380);
    }
    this.zeichneFortschritt();
    this.live.textContent = `Folie ${index + 1} von ${this.folien.length}. ${neu.ansage}`;
    if (fokusDrin) this.wurzel.focus({ preventScroll: true });
    requestAnimationFrame(() => {
      if (this.aktuell !== neu || this.geschlossen) return;
      try { neu.start?.(); } catch (e) { console.error(e); }
    });
    this.planeUhr(def.dauer || DAUER_MS);
  }

  /** Ring der Bühne auf den Ring-Platz der aktuellen Folie bringen (oder ausblenden). */
  platziereRing({ sofort = false } = {}) {
    const def = this.folien[this.index];
    const platz = this.aktuell?.el.querySelector('.rb-ring-platz');
    const lage = lageImRahmen(platz, this.rahmen);
    let ziel = null;
    if (lage) {
      const d = Math.max(0, Math.min(lage.b, lage.h, this.buehne.dmax || Infinity));
      platz.style.setProperty('--rb-d', `${d.toFixed(1)}px`);
      ziel = { x: lage.x + lage.b / 2, y: lage.y + lage.h / 2, d };
    }
    const an = !!(ziel && ziel.d >= 72 && def?.ring && this.ctx?.k.sj);
    this.buehne.stelle({ ...(ziel || {}), an, hervor: def?.hervor || 0, sofort });
  }

  weiter({ auto = false } = {}) {
    if (this.index < this.folien.length - 1) this.zeige(this.index + 1, 1);
    else if (!auto) this.stupser();
  }

  zurueck() {
    this.zeige(Math.max(0, this.index - 1), -1);
  }

  vonVorn() {
    this.zeige(0, -1, { aufbau: true });
  }

  /** Kleiner Hinweis, dass es nicht weitergeht (letzte Folie). */
  stupser() {
    if (this.reduziert) return;
    this.rahmen.classList.remove('ist-ende');
    void this.rahmen.offsetWidth;
    this.rahmen.classList.add('ist-ende');
  }

  tippZone(richtung) {
    if (performance.now() - this.klickSperre < 300) return;   // Klick nach Wischen oder Halten
    if (!this.folien.length) return;
    tippen();
    if (richtung > 0) this.weiter(); else this.zurueck();
  }

  zeichneFortschritt() {
    const n = this.folien.length;
    if (this.balken.children.length !== n) {
      this.balken.replaceChildren(...Array.from({ length: n }, () => h('span', { class: 'rb-seg' }, h('span', { class: 'rb-seg-fuell' }))));
    }
    [...this.balken.children].forEach((seg, i) => {
      seg.classList.toggle('ist-fertig', i < this.index);
      seg.classList.toggle('ist-aktiv', i === this.index);
      if (i === this.index) seg.replaceChildren(h('span', { class: 'rb-seg-fuell' }));   // Animation neu starten
    });
  }

  // ------------------------------------------------------------------ Automatisch weiter

  planeUhr(dauer) {
    this.stoppeUhr();
    this.rest = dauer;
    this.rahmen.style.setProperty('--rb-dauer', `${dauer}ms`);
    this.starteUhr();
  }

  starteUhr() {
    if (this.uhr || !this.auto || this.pausen.size || this.geschlossen || this.index < 0 || this.index >= this.folien.length - 1) return;
    this.uhrSeit = performance.now();
    this.uhr = setTimeout(() => { this.uhr = null; this.weiter({ auto: true }); }, this.rest);
  }

  stoppeUhr() {
    if (!this.uhr) return;
    clearTimeout(this.uhr);
    this.uhr = null;
    this.rest = Math.max(0, this.rest - (performance.now() - this.uhrSeit));
  }

  pause(grund) {
    this.pausen.add(grund);
    this.stoppeUhr();
    this.rahmen.classList.add('ist-pausiert');
    this.buehne.anhalten(true);
  }

  fortsetzen(grund) {
    this.pausen.delete(grund);
    if (this.pausen.size) return;
    this.rahmen.classList.remove('ist-pausiert');
    this.buehne.anhalten(false);
    this.starteUhr();
  }

  umschaltenAuto() {
    this.auto = !this.auto;
    this.zeigeAutoZustand();
    if (this.auto) {
      this.zeichneFortschritt();
      this.planeUhr(this.folien[this.index]?.dauer || DAUER_MS);
      this.live.textContent = 'Automatisches Weiterblättern ist an.';
    } else {
      this.stoppeUhr();
      this.live.textContent = 'Automatisches Weiterblättern ist angehalten.';
    }
  }

  zeigeAutoZustand() {
    this.rahmen.classList.toggle('ohne-auto', !this.auto);
    const text = this.auto ? 'Automatisches Weiterblättern anhalten' : 'Automatisch weiterblättern';
    this.knopfPause.replaceChildren(ikon(this.auto ? 'pause' : 'abspielen'));
    this.knopfPause.setAttribute('aria-label', text);
    this.knopfPause.title = text;
  }

  // ------------------------------------------------------------------ Gesten und Tasten

  beiDruck(e) {
    if ((e.pointerType === 'mouse' && e.button !== 0) || !this.folien.length) return;
    if (e.target.closest('button:not(.rb-zone), a, .rb-kopf')) return;
    this.geste = { id: e.pointerId, x: e.clientX, y: e.clientY, bewegt: false, gehalten: false };
    clearTimeout(this.haltUhr);
    this.haltUhr = setTimeout(() => {
      if (!this.geste || this.geste.bewegt) return;
      this.geste.gehalten = true;
      this.pause('halten');
      this.rahmen.classList.add('ist-gehalten');
    }, 220);
  }

  beiZug(e) {
    const g = this.geste;
    if (!g || e.pointerId !== g.id) return;
    if (Math.hypot(e.clientX - g.x, e.clientY - g.y) > 12) {
      g.bewegt = true;
      if (!g.gehalten) clearTimeout(this.haltUhr);
    }
  }

  beiLoslassen(e, abgebrochen) {
    const g = this.geste;
    if (!g || e.pointerId !== g.id) return;
    this.geste = null;
    clearTimeout(this.haltUhr);
    if (g.gehalten) {
      this.rahmen.classList.remove('ist-gehalten');
      this.fortsetzen('halten');
      this.klickSperre = performance.now();
      return;
    }
    if (!g.bewegt || abgebrochen) return;
    this.klickSperre = performance.now();
    const dx = e.clientX - g.x;
    const dy = e.clientY - g.y;
    if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.2) {
      if (dx < 0) this.weiter(); else this.zurueck();
    } else if (dy > 90 && dy > Math.abs(dx) * 1.2) {
      this.schliessen();
    }
  }

  beiTaste(e) {
    if (this.geschlossen) return;
    // Modal: behandelte Tasten erreichen die App darunter nicht.
    const erledigt = () => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === 'Escape') { erledigt(); this.schliessen(); return; }
    if (e.key === 'Tab') { this.fokusFalle(e); return; }
    if (!this.folien.length || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'ArrowRight' || e.key === 'PageDown') { erledigt(); this.weiter(); }
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { erledigt(); this.zurueck(); }
    else if (e.key === 'Home') { erledigt(); this.zeige(0, -1); }
    else if (e.key === 'End') { erledigt(); this.zeige(this.folien.length - 1, 1); }
  }

  fokusFalle(e) {
    const liste = [...this.wurzel.querySelectorAll(FOKUSSIERBAR)]
      .filter((el) => !el.closest('[inert], [hidden], [aria-hidden="true"]') && el.getClientRects().length > 0);
    if (!liste.length) { e.preventDefault(); this.wurzel.focus(); return; }
    const erstes = liste[0];
    const letztes = liste[liste.length - 1];
    const aktiv = document.activeElement;
    if (e.shiftKey && (aktiv === erstes || aktiv === this.wurzel || !this.wurzel.contains(aktiv))) { e.preventDefault(); letztes.focus(); }
    else if (!e.shiftKey && (aktiv === letztes || !this.wurzel.contains(aktiv))) { e.preventDefault(); erstes.focus(); }
  }

  // ------------------------------------------------------------------ Teilen

  bereiteTeilbildVor() {
    if (!this.teilbild) {
      const auftrag = zeichneTeilbild(this.ctx, this.mitStufe)
        .then((leinwand) => new Promise((fertig, fehler) => leinwand.toBlob((b) => (b ? fertig(b) : fehler(new Error('toBlob leer'))), 'image/png')))
        .catch((fehler) => { if (this.teilbild === auftrag) this.teilbild = null; throw fehler; });
      this.teilbild = auftrag;
    }
    return this.teilbild;
  }

  async teilen(knopf, status) {
    if (knopf.getAttribute('aria-busy') === 'true') return;
    knopf.setAttribute('aria-busy', 'true');
    const melde = (text) => { status.textContent = text; };
    melde('');
    try {
      const blob = await this.bereiteTeilbildVor();
      const name = `mein-solarjahr-${this.jahr}.png`;
      const datei = new File([blob], name, { type: 'image/png' });
      const daten = { files: [datei], title: `Mein Solarjahr ${this.jahr}`, text: `Mein Solarjahr ${this.jahr} mit FIX PV` };
      let geteilt = false;
      if (navigator.canShare?.(daten) && navigator.share) {
        try {
          await navigator.share(daten);
          geteilt = true;
          melde('Danke fürs Teilen.');
        } catch (fehler) {
          if (fehler?.name === 'AbortError') return;     // selbst abgebrochen
        }
      }
      if (!geteilt) {
        const url = URL.createObjectURL(blob);
        const a = h('a', { href: url, download: name, class: 'rb-sr', tabindex: '-1' });
        this.wurzel.append(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
        melde('Bild gespeichert.');
      }
    } catch (fehler) {
      console.error('Teilbild:', fehler);
      melde('Das Bild konnte nicht erstellt werden.');
    } finally {
      knopf.removeAttribute('aria-busy');
    }
  }

  // ------------------------------------------------------------------ Schließen

  schliessen() {
    if (this.geschlossen) return;
    this.geschlossen = true;
    this.stoppeUhr();
    clearTimeout(this.haltUhr);
    for (const weg of this.abbau.splice(0)) weg();
    try { this.aktuell?.stopp?.(); } catch { /* egal */ }
    this.buehne?.zerstoere();
    const wurzel = this.wurzel;
    if (wurzel) {
      wurzel.classList.add('rb--zu');
      wurzel.setAttribute('aria-hidden', 'true');
      wurzel.inert = true;
      setTimeout(() => wurzel.remove(), this.reduziert ? 0 : 260);
    }
    for (const el of this.inertGesetzt || []) el.inert = false;
    document.documentElement.classList.remove('rb-offen');
    if (this.vorherFokus?.isConnected) this.vorherFokus.focus({ preventScroll: true });
    if (offen === this) offen = null;
    try { this.beimSchliessen?.(); } catch (fehler) { console.error(fehler); }
  }
}

// ====================================================================== Teilbild (Canvas, 1080 × 1350, Poster ohne Name und Ort)

function schrift(g, gewicht, groesse) {
  g.font = `${gewicht} ${groesse}px ${SCHRIFT}`;
}

/** Schriftgröße so wählen, dass `text` höchstens `breite` breit ist. */
function passendeGroesse(g, text, gewicht, groesse, breite) {
  schrift(g, gewicht, groesse);
  const w = g.measureText(text).width;
  const neu = w > breite ? Math.floor(groesse * (breite / w)) : groesse;
  schrift(g, gewicht, neu);
  return neu;
}

function textZeile(g, text, x, y, { gewicht = 400, groesse = 40, farbe = F.text, ausrichtung = 'left', breite = 0 } = {}) {
  if (breite) passendeGroesse(g, text, gewicht, groesse, breite); else schrift(g, gewicht, groesse);
  g.fillStyle = farbe;
  g.textAlign = ausrichtung;
  g.textBaseline = 'alphabetic';
  g.fillText(text, x, y);
}

/** Zerlegt einen Satz in Zeilen bis `breite`. */
function umbrechen(g, text, breite) {
  const zeilen = [];
  let zeile = '';
  for (const wort of String(text).split(/[ \t\n]+/)) {
    const probe = zeile ? `${zeile} ${wort}` : wort;
    if (g.measureText(probe).width > breite && zeile) { zeilen.push(zeile); zeile = wort; } else zeile = probe;
  }
  if (zeile) zeilen.push(zeile);
  return zeilen;
}

/** Weiches Lichtfeld (vorberechneter Verlauf statt Filter). */
function lichtfeld(g, x, y, r, farbe, staerke) {
  const v = g.createRadialGradient(x, y, 0, x, y, r);
  v.addColorStop(0, `rgba(${farbe}, ${staerke})`);
  v.addColorStop(0.45, `rgba(${farbe}, ${(staerke * 0.35).toFixed(3)})`);
  v.addColorStop(1, `rgba(${farbe}, 0)`);
  g.fillStyle = v;
  g.fillRect(x - r, y - r, r * 2, r * 2);
}

/** Stufenmarke im Teilbild (8.2, Maße wie `gross` × 5/3): erreichte Segmente im Stufenton, übrige in --rand. */
function zeichneMarke(g, x, y, stufe, vorlaeufig) {
  const n = stufenNummer(stufe);
  const lang = 20;
  const dick = 5;
  const luecke = 8;
  const breite = 5 * lang + 4 * luecke;
  const ton = vorlaeufig ? '#5E6A65' : STUFEN_TON[stufe];      // vorläufig: --rand-stark
  g.save();
  g.lineCap = 'round';
  g.lineWidth = dick;
  for (let i = 0; i < 5; i += 1) {
    const x0 = x + i * (lang + luecke);
    g.strokeStyle = i < n ? ton : '#1E2623';                   // --rand (dunkel)
    g.beginPath(); g.moveTo(x0 + dick / 2, y); g.lineTo(x0 + lang - dick / 2, y); g.stroke();
  }
  if (n === 5) {                                               // Diamant: Haarlinie unter der ganzen Marke
    g.lineWidth = 2;
    g.lineCap = 'butt';
    g.strokeStyle = ton;
    g.beginPath(); g.moveTo(x, y + dick / 2 + 6); g.lineTo(x + breite, y + dick / 2 + 6); g.stroke();
  }
  g.restore();
  return breite;
}

/** Text der Stufen-Zeile, in Stufenwort und Rest geteilt (Schalter und Teilbild sagen dasselbe). */
function bildZeileTeile(z) {
  return [STUFEN_NAMEN[z.stufe], ` in ${z.kategorie}${z.vorlaeufig ? ', vorläufig' : ''}${z.band ? ` · ${z.band}` : ''}`];
}

function zeichneStufenZeile(g, z, mitte, y, breite) {
  const [wort, rest] = bildZeileTeile(z);
  const markeB = 5 * 20 + 4 * 8;
  const luft = 24;
  let groesse = 32;
  const messen = () => {
    schrift(g, 600, groesse);
    const a = g.measureText(wort).width;
    schrift(g, 400, groesse);
    return a + g.measureText(rest).width;
  };
  while (markeB + luft + messen() > breite && groesse > 20) groesse -= 1;
  const wText = messen();
  const x0 = mitte - (markeB + luft + wText) / 2;
  zeichneMarke(g, x0, y - Math.round(groesse * 0.36), z.stufe, z.vorlaeufig);
  g.textAlign = 'left';
  g.textBaseline = 'alphabetic';
  schrift(g, 600, groesse);
  g.fillStyle = z.vorlaeufig ? F.text2 : STUFEN_TON[z.stufe];
  g.fillText(wort, x0 + markeB + luft, y);
  const wWort = g.measureText(wort).width;
  schrift(g, 400, groesse);
  g.fillStyle = F.text;
  g.fillText(rest, x0 + markeB + luft + wWort, y);
}

// Parameter ohne geschweifte Klammern: Die Sicherheitstests lesen den Rumpf ab der ersten „{“.
async function zeichneTeilbild(ctx, mitStufe = false) {
  const { k, jahr, kontakt } = ctx;
  const stufe = mitStufe ? k.stufeImBild : null;   // Zeile „{Stufe} in {Kategorie}“ nur auf Wunsch (8.4)
  const B = 1080;
  const H = 1350;
  const RAND = 84;
  const leinwand = document.createElement('canvas');
  leinwand.width = B;
  leinwand.height = H;
  const g = leinwand.getContext('2d');
  if (!g) throw new Error('Canvas nicht verfügbar');
  const logo = ladeBild(LOGO_HELL_URL).catch(() => null);
  await schriftBereit();
  const mitte = B / 2;

  // Bühne: fast schwarz, ein grünes Lichtfeld hinter dem Sonnenjahr, ein kühles oben
  g.fillStyle = F.buehne;
  g.fillRect(0, 0, B, H);
  // Mit der Stufen-Zeile rückt das Sonnenjahr etwas nach oben und wird kleiner (Platz über den Kennzahlen)
  const ringY = stufe ? 514 : 540;
  const D = stufe ? 696 : 740;
  const m = D / 740;
  lichtfeld(g, mitte, ringY, 560, '87, 179, 62', 0.15);
  lichtfeld(g, B * 0.16, -60, 620, '238, 243, 240', 0.045);

  // Titel: „MEIN SOLARJAHR 2026“, gesperrt
  schrift(g, 600, 34);
  g.textBaseline = 'alphabetic';
  const titel = 'MEIN SOLARJAHR';
  const sperr = 34 * 0.2;
  const jahrText = ` ${jahr}`;
  const wTitel = sperrBreite(g, titel, sperr);
  const wJahr = sperrBreite(g, jahrText, sperr);
  const x0 = mitte - (wTitel + wJahr) / 2;
  g.fillStyle = F.gruenText;
  sperrText(g, titel, x0, 118, sperr);
  g.fillStyle = F.text;
  sperrText(g, jahrText, x0 + wTitel + sperr, 118, sperr);

  // Das Sonnenjahr auf eigener Ebene (leuchtet, ohne den Grund aufzuhellen), stärkster Tag beschriftet
  if (k.sj) {
    const ebene = document.createElement('canvas');
    ebene.width = D;
    ebene.height = D;
    const eg = ebene.getContext('2d');
    const zustand = { hervor: 1, dimmen: 0, marke: k.besterTagKurz, versal: true };
    eg.translate(D / 2, D / 2);
    zeichneSonnenjahr(eg, k.sj, D, zustand);
    leuchten(ebene);
    eg.setTransform(1, 0, 0, 1, D / 2, D / 2);
    zeichneKranz(eg, k.sj, D, zustand);
    g.drawImage(ebene, mitte - D / 2, ringY - D / 2);
    schrift(g, 600, 17);
    g.fillStyle = F.text3;
    sperrText(g, k.sj.art === 'tage' ? 'EIN LICHTSTRAHL JE TAG' : 'EIN BOGEN JE MONAT', mitte, ringY - Math.round(92 * m), 17 * 0.16, 'center');
  }
  // Mitte: Jahresertrag
  textZeile(g, k.pvText, mitte, ringY + Math.round(38 * m), { gewicht: 250, groesse: Math.round(124 * m), ausrichtung: 'center', breite: D * 0.5 });
  schrift(g, 400, Math.round(28 * m));
  g.fillStyle = F.text2;
  g.textAlign = 'center';
  g.fillText('kWh Sonnenstrom', mitte, ringY + Math.round(94 * m));

  // Stufe (nur mit Schalter): Marke und „Gold in Unabhängigkeit · Top 20 %“, mittig über den Kennzahlen
  if (stufe) zeichneStufenZeile(g, stufe, mitte, 931, B - 2 * RAND);

  // Kennzahlen: drei Spalten mit Haarlinien
  const zahlen = [
    k.hatVerbrauch ? { wert: `${zahl(k.autarkie, 0)} %`, name: 'SELBST VERSORGT' } : null,
    k.vorteil ? { wert: `${zahl(k.vorteil, 0)}${NB}€`, name: 'VORTEIL, GESCHÄTZT' } : null,   // „geschätzt“ im Namen statt „ca.“
    k.co2 ? { ca: true, wert: k.co2Text, name: 'CO₂ EINGESPART' }
      : { ca: true, wert: `${zahl(k.km)} km`, name: 'IM E-AUTO' },
  ].filter(Boolean);
  const spaltenY = 1036;
  const spalte = (B - 2 * RAND) / zahlen.length;
  g.strokeStyle = F.linie;
  g.lineWidth = 2;
  g.beginPath(); g.moveTo(RAND, spaltenY - 58); g.lineTo(B - RAND, spaltenY - 58); g.stroke();
  zahlen.forEach((z, i) => {
    const cx = RAND + spalte * (i + 0.5);
    if (i > 0) { g.beginPath(); g.moveTo(RAND + spalte * i, spaltenY - 26); g.lineTo(RAND + spalte * i, spaltenY + 72); g.stroke(); }
    let groesse = passendeGroesse(g, z.wert, 300, 62, spalte - (z.ca ? 96 : 40));
    const wWert = g.measureText(z.wert).width;
    schrift(g, 500, Math.round(groesse * 0.42));
    const wCa = z.ca ? g.measureText('ca.').width + groesse * 0.16 : 0;
    const links = cx - (wWert + wCa) / 2;
    if (z.ca) { g.fillStyle = F.text3; g.textAlign = 'left'; g.fillText('ca.', links, spaltenY + 20); }
    schrift(g, 300, groesse);
    g.fillStyle = F.text;
    g.textAlign = 'left';
    g.fillText(z.wert, links + wCa, spaltenY + 20);
    groesse = 21;
    schrift(g, 600, groesse);
    while (sperrBreite(g, z.name, groesse * 0.14) > spalte - 28 && groesse > 15) { groesse -= 1; schrift(g, 600, groesse); }
    g.fillStyle = F.text2;
    sperrText(g, z.name, cx, spaltenY + 66, groesse * 0.14, 'center');
  });

  // Fußnote mit Annahmen (ehrlich, auch im geteilten Bild)
  const a = k.annahmen;
  const hinweis = ohneHausSatz(ohneBeispielZusatz(mitCo2Zeichen(a.hinweis)));
  const notiz = [`${k.zeitraum}.`, /geschätzt/i.test(hinweis) ? '' : 'Werte mit „ca.“ sind geschätzt.', hinweis,
    k.co2 && istZahl(a.co2_kg_kwh) && !/CO₂/.test(hinweis) ? `CO₂: ${co2Faktor(a.co2_kg_kwh)} je kWh${a.co2_quelle ? ` (${a.co2_quelle})` : ''}.` : '',
    !k.co2 ? `E-Auto: ${AUTO_KWH_JE_100KM} kWh je 100 km.` : ''].filter(Boolean).join(' ');
  let notizGroesse = 22;
  let zeilen;
  for (;;) {
    schrift(g, 400, notizGroesse);
    zeilen = umbrechen(g, notiz, B - 2 * RAND);
    if (zeilen.length <= 2 || notizGroesse <= 17) break;
    notizGroesse -= 1;
  }
  zeilen = zeilen.slice(0, 3);
  const zeilenAbstand = Math.round(notizGroesse * 1.4);
  zeilen.forEach((z, i) => textZeile(g, z, mitte, 1168 + i * zeilenAbstand, { gewicht: 400, groesse: notizGroesse, farbe: F.text3, ausrichtung: 'center' }));

  // Fuß: Haarlinie, Logo (helle Schrift) und Webadresse
  const fussY = 1232;
  g.strokeStyle = F.linie;
  g.lineWidth = 2;
  g.beginPath(); g.moveTo(RAND, fussY); g.lineTo(B - RAND, fussY); g.stroke();
  const bild = await logo;
  const lh = 46;
  const lb = bild ? (lh * bild.naturalWidth) / bild.naturalHeight : 0;
  if (bild) g.drawImage(bild, RAND, fussY + 34, lb, lh);
  else textZeile(g, 'FIX PV', RAND, fussY + 74, { gewicht: 700, groesse: 44 });
  const web = webKurz(kontakt);
  if (web) textZeile(g, web, B - RAND, fussY + 70, { gewicht: 500, groesse: 28, farbe: F.text2, ausrichtung: 'right' });
  return leinwand;
}
