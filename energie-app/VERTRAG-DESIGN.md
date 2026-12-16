# Design-Runde: professionell, futuristisch, edel

Auftrag von Dominik (16.12.2026) nach der WOW-Runde: „sieht etwas zu kindlich aus – soll professionell
aussehen, professionell, futuristisch, edel“. Funktionen, Daten und Texte der App bleiben, das
Erscheinungsbild wird neu. Dieses Dokument ist der Vertrag für alle Beteiligten.

## Leitidee: „Energie als Licht“

Eine ruhige, fast schwarze Bühne; Energie ist das Einzige, was leuchtet. Präzise wie ein Messinstrument,
zurückhaltend wie ein gutes Architekturmodell. Haltung (nicht kopieren): Energie-Ansichten in
Premium-E-Auto-Apps, Apple-Typografie, Vorarlberger Baukunst (klare Holzkuben, Pultdach), technische
Zeichnungen und HUDs.

- **Dunkel ist die Bühne** (Screenshots, Story, Teilbild). **Hell ist das „Architekturmodell“**: weiß, matt,
  feine Schatten. Beide folgen `prefers-color-scheme`, beide müssen gleich edel wirken.
- Weniger, aber präziser: feine Linien (1–1,5 px), viel Luft, große leichte Zahlen, kleine gesperrte Beschriftungen.
- Bewegung ist ruhig und fließend, nie verspielt.

## Was raus muss (wirkt kindlich)

- Comic-Illustration: Wolken, Schneegipfel, Tannen, Wiese, Weg, Holzlatten, Fensterkreuze, Comic-Auto,
  gezeichneter Strommast, Sonne mit Strahlenkranz, Gesichter/Formen mit „Kulleraugen“-Wirkung.
- Bonbonfarben und Pink, gelbe Verlaufsflächen, große gesättigte Farbflächen (z. B. knallgrüne Karte).
- Krone, Stern in Farbkreisen, Konfetti, Hüpfen, Wackeln, Überschwingen.
- Namen wie „Sonnenkönig“, „Winterheld“, „Abzeichen“; Ausrufezeichen-Ketten; Emojis.

## Token (in `static/app.css`, Namen sind fest)

Werte stehen in `app.css` (`:root` hell, `@media (prefers-color-scheme: dark)` dunkel). Neue Werte nur nach
Kontrastprüfung (WCAG 2.2 AA: Text 4,5:1, große Schrift und Grafik 3:1). Module definieren eigene
Variablen mit Präfix (`--sz-*`, `--eb-*`, `--rb-*`, `--d-*`) und leiten sie aus diesen Token ab.

| Token | Bedeutung |
|---|---|
| `--bg`, `--flaeche`, `--flaeche-2` | Bühne, Karte, verschachtelte Fläche (alle deckend) |
| `--rand`, `--rand-stark` | Haarlinie, Eingabefeld-Rand (3:1) |
| `--text`, `--text-2`, `--text-3` | Haupttext, Nebentext, Beschriftung (alle ≥ 4,5:1) |
| `--gruen` | FIX-PV-Markengrün #57B33E, unverändert |
| `--gruen-hell` | Leuchtakzent (dunkel #7CDB5C) |
| `--gruen-text`, `--gruen-knopf`, `--gruen-knopf-text`, `--gruen-tint`, `--fokus` | Text, Knopf (grün mit fast schwarzer Schrift), Tönung, Fokus |
| `--stoerung*`, `--warnung*`, `--info*`, `--abzeichen` | Status, immer mit Symbol und Wort |
| `--solar` (Markengrün), `--haus` (dunkel Eisweiß, hell Graphit), `--netz` (Kupfer), `--speicher` (Cyan), `--wallbox` (Violett) | Energiearten, überall gleich gemeint |
| `--schatten`, `--schatten-held`, `--glanz` (Oberkanten-Verlauf), `--leuchten` (Glühen) | Material |
| `--radius` 22 px, `--radius-klein` 14 px | Ecken |
| `--schrift` | „Inter“ (selbst gehostet), dann Systemschrift |
| `--ease`, `--dauer-1/2/3` (160/320/640 ms) | Bewegung |

## Typografie

- Schrift: **Inter** (variabel, OFL), selbst gehostet unter `static/fonts/` (kein CDN; CSP `default-src 'self'`).
  Muss Umlaute, ß, €, –, geschütztes Leerzeichen und „CO₂“ (U+2082) darstellen, sonst sauberer Rückfall.
- Beschriftungen: 11–12 px, Großbuchstaben, Sperrung .08–.12 em, Gewicht 600, `--text-2`/`--text-3`.
- Fließtext 15–16 px, Gewicht 400–450. Titel 20–24 px, Gewicht 600, Sperrung −0,01 em.
- Große Zahlen 40–64 px, Gewicht 300–350, `font-variant-numeric: tabular-nums`, Sperrung −0,02 em;
  Einheit klein (≈ 40 %) und in `--text-2`. „ca.“ vor Schätzungen klein und gedämpft.

## Material und Formen

- Karten: `--flaeche`, 1 px `--rand`, Radius `--radius`, Oberkante `--glanz`; dunkel ohne große Schatten.
- Nichts Lesbares darf von `backdrop-filter` abhängen: Wo Text unter einer Fläche liegt, ist die Fläche
  deckend (Software-Rendering zeigt sonst Text scharf durch, siehe Tab-Leiste).
- Symbole: 24er Raster, Strich 1,5 px, runde Enden, einfarbig (`currentColor`), sparsam.
- Leuchten nur für Energie und den einen wichtigsten Akzent je Bildschirm.

## Bewegung

- `--ease`, 160–640 ms; Zahlen zählen ruhig hoch; kein Überschwingen, kein Konfetti.
- Feiern (Rekord, Meilenstein) als ein einziger Lichtschweif oder sanftes Aufglühen.
- Energieflüsse: Lichtimpulse mit Schweif entlang der Leitungen, Tempo und Helligkeit nach Leistung.
- `prefers-reduced-motion`: keine Dauerbewegung, statische Verläufe mit Richtungspfeilen.
- Animationen pausieren, wenn die Seite verborgen oder das Element außer Sicht ist.

## Sprache

Sie-Form, sachlich, kurz; keine Verniedlichung, keine Emojis. Schätzungen mit „ca.“ bzw. „geschätzt“.
„Abzeichen“ heißen in der Oberfläche **„Meilensteine“** (IDs und API-Felder bleiben).

## Bildschirme (Kurzfassung)

- **Live**: „Digitaler Zwilling“ statt Illustration: Vorarlberger Kubus mit Pultdach und PV-Feld,
  Carport mit E-Auto-Silhouette, schlanker Speicher mit Lichtband (Ladestand), Wallbox mit Statuslicht,
  Netzanschluss als feine Leitung zum Horizont. Horizont als 1–2 feine Höhenlinien der Alpen,
  dezentes Bodenraster. Himmel als ruhiger Verlauf nach echtem Sonnenstand; **Sonnenbahn** als feiner
  Bogen von Aufgang bis Untergang mit leuchtendem Punkt und kleinen Uhrzeiten an den Enden; nachts
  Mond mit richtiger Phase. Werte als HUD-Etiketten mit feinen Bezugslinien.
- **Einblicke**: große leichte Zahlen, Glühen statt Sonnenstrahlen, Meilensteine als Ringe mit
  Fortschritt und einfarbigen Liniensymbolen, Speicher-Potenzial als dunkle Premium-Karte.
- **Heute/Monat**: Diagramme mit Haarlinien-Raster, Verlaufsflächen, gläsernem Tooltip, „Jetzt“-Marke.
- **Story „Ihr Solarjahr“**: filmisch und typografisch; Herzstück „Sonnenjahr“: 365 Tageserträge als
  Strahlenkranz (Datenkunst, keine Comic-Sonne). Teilbild ohne Name und Ort.
- **Rahmen**: schlanker Kopf, verfeinerte Anlagenwahl, schwebende deckende Tab-Leiste, edles Login.

## Zuständigkeiten (gleiches Arbeitsverzeichnis, getrennte Dateien)

| Rolle | Dateien |
|---|---|
| Design-Lead & App-Rahmen | `static/app.css`, `static/index.html`, `static/app.js`, `static/sw.js`, `static/fonts/**`, `static/manifest.webmanifest`, `static/icons/**`, `static/logo*.png`, `DESIGN.md` |
| Live-Szene | `static/js/szene.js`, `static/css/szene.css`, `static/js/sonne.js` |
| Diagramme | `static/js/diagramme.js`, `static/css/diagramme.css` |
| Einblicke | `static/js/einblicke.js`, `static/css/einblicke.css` |
| Story | `static/js/rueckblick.js`, `static/css/rueckblick.css` |
| Backend | `energie/**`, `tests/test_einblicke.py`, `tests/test_api.py`, `tests/test_modelle.py`, `tests/vertrag.py`, `tests/test_qa_wow.py`, `VERTRAG-WOW.md` |
| Projektleitung | `VERTRAG-DESIGN.md`, `README.md`, Commits |

Browser-Tests (`tests/test_frontend_*.py`, `tests/browser_*.js`, `tests/test_sicherheit_wow.py`) gehören in
dieser Runde der QA; wer sie bricht, meldet es, statt sie zu ändern.

## Schnittstellen, die bleiben

- `LiveSzene(container, {anlage})`, `.aktualisiere(live, {jetzt})`, `.zerstoere()`; setzt `role="img"` und `aria-label`.
- `zeichneEinblicke(container, einblicke, {anlage, kontakt})`, `zeichneTipps(container, tipps, {anlage, kontakt})`.
- `rueckblickAnbieten(heute, {demo})`, `rueckblickJahr(...)`, `oeffneRueckblick({anlage, jahr, holeJson, kontakt, beimSchliessen})`.
- `linienDiagramm(ziel, cfg)`, `balkenDiagramm(ziel, cfg)`, `schoenesMax(wert, minimum)`.
- IDs, Klassen und `data-*`, die `app.js` oder Tests benutzen, bleiben, außer die Rolle besitzt beide Seiten.
- Neu im Backend: `Jahresrueckblick.tage` = PV-Ertrag je Tag (kWh) vom 1.1. bis `bis` (siehe VERTRAG-WOW.md).

## Technik-Regeln

- CSP bleibt: keine Inline-Skripte, keine `<style>`-Elemente, keine externen Anfragen; Stil-Attribute erlaubt.
- Keine neuen Laufzeit-Abhängigkeiten. Nur die Schrift wird als Datei eingebunden (mit Lizenz).
- Barrierefreiheit: Kontraste wie oben, Fokus sichtbar, nichts nur über Farbe, Bildschirmleser-Texte bleiben.
- Leistung: höchstens eine `requestAnimationFrame`-Schleife je Modul, DPR-bewusst, keine großen SVG-Filter
  auf ganzer Fläche (Glühen lieber im Canvas oder als vorberechneter Verlauf).
- Prüfbilder: `devices['iPhone 13']` mit fester Uhr in Server (`/tmp/lead-werkzeug/start_zeit.py <port> <zeit>`)
  und Browser (`page.clock.setFixedTime`): Wintertag 2026-12-15T13:30+01:00, Winterabend 2026-12-15T19:30+01:00,
  Sommermittag 2026-06-21T12:30+02:00; hell und dunkel; Login `demo`/`demo`, zwei Anlagen.
