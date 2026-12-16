# Gestaltung der Energie-App – Kurzleitfaden

Für alle, die an `static/` arbeiten. Verbindlich bleibt `VERTRAG-DESIGN.md` (Richtung, Token-Namen,
Zuständigkeiten); hier steht, wie man es im Alltag anwendet.

## Grundsätze

- **Energie als Licht:** ruhige Flächen, Präzision wie ein Messinstrument. Farbe nur, wo Energie fließt
  oder ein Zustand es verlangt. Leuchten nur für Energie und den einen wichtigsten Akzent je Bildschirm.
- **Dunkel = Bühne, Hell = Architekturmodell.** Beide folgen `prefers-color-scheme`. Anmeldung und die
  Kachel „Ihr Solarjahr“ sind in beiden Schemata dunkel (lokale Token in `.login`).
- **Hierarchie über Größe und Gewicht**, nicht über Farbe. Haarlinien statt Kästen, viel Luft.
- **Sachlich, Sie-Form**, keine Emojis, keine Ausrufezeichen. Status immer mit Symbol **und** Wort.

## Token (nur über `var(--…)`, Werte in `app.css` `:root`)

| Gruppe | Token | Regel |
|---|---|---|
| Flächen | `--bg` `--flaeche` `--flaeche-2` `--segment` | Karten deckend, nie halbtransparent über Text |
| Linien | `--rand` (Haarlinie), `--rand-stark` | `--rand-stark` für Eingabefelder (≥ 3:1) |
| Text | `--text` `--text-2` `--text-3` | alle ≥ 4,5:1; `--text-3` nur für Beschriftungen |
| Marke | `--gruen` `--gruen-hell` `--gruen-text` `--gruen-knopf(-text)` | #57B33E erreicht hell nur 2,3–2,7:1 → nur Fläche/Zierde; Linien, Symbole, Text mit `--gruen-text` (4,7–5,4:1) |
| Status | `--stoerung` `--warnung` `--info` (+ `-text`, `-tint`) | Linie + Symbolform (Achteck, Dreieck, Kreis) + Wort |
| Energie | `--solar` `--haus` `--netz` `--speicher` `--wallbox` | nur für Energiearten (Szene, Diagramme, Bilanz) |
| Material | `--glanz` `--schatten` `--schatten-held` `--leuchten` | `--glanz` an jeder Kartenoberkante; dunkel keine großen Schatten |
| Form/Zeit | `--radius` 22 · `--radius-klein` 14 · `--ease` · `--dauer-1/2/3` 160/320/640 ms | kein Überschwingen |

Neue Werte nur nach Kontrastprüfung in beiden Schemata (Text 4,5:1, große Schrift und Grafik 3:1).

## Schrift und Größen

Inter 4.1 variabel (`static/fonts/inter-variabel.woff2`, 75 KB, Achsen `opsz` und `wght`, Lizenz
`fonts/OFL.txt`), vorgeladen und im Service Worker. Zahlen immer `font-variant-numeric: tabular-nums`.

| Rolle | Größe · Gewicht · Sperrung |
|---|---|
| Große Zahl (`.held`, Jahr) | 40–56 px · 300 · −0,02 em; Einheit ≈ 40 %, `--text-2` |
| Kennzahl (`.kpi-wert`, Heute bisher) | 28–34 px · 300 · −0,02 em |
| Aussage (Live-Satz) | 28 px · 300; Hervorhebung 500 in `--gruen-text` |
| Ansichtstitel, Anmeldung | 24 px · 600 · −0,01 em; Bereichstitel 22 px · 600 |
| Fließtext | 15–16 px · 400 · Zeilenhöhe 1,5 |
| Beschriftung | 11 px · 600 · Versalien · +0,1 em · `font-feature-settings: "case"` |

## Bausteine

- **Karte** `.karte`: `--glanz` über `--flaeche`, 1 px `--rand`, `--radius`, `--schatten`.
- **Kennzahlen** `.kpis`: eine Instrumentenleiste, Felder durch Haarlinien getrennt; Anteile als
  2-px-Linie `.meter`.
- **Hinweise/Meldungen** `.banner`, `.meldung`: neutrale Fläche, 2-px-Linie links in Statusfarbe.
- **Tab-Leiste**: schwebend, deckend (kein `backdrop-filter`), aktiv = Grün + feine Lichtlinie oben,
  die per `--tab-index` gleitet. **Anlagenwahl**: Segment mit Statuslicht.
- **Knöpfe**: primär Markengrün mit fast schwarzer Schrift, sekundär Fläche + Haarlinie;
  Ziele ≥ 44 px, Fokus immer sichtbar (`--fokus`, 2 px, Abstand 3 px).
- **Symbole**: `PFADE` in `app.js`, 24er Raster, Strich 1,5 px, runde Enden, `currentColor`.
- **Skelette**: Form des späteren Inhalts, leiser Schimmer (1,8 s); Szene mit Lichtschein.

## Bewegung

Ansichtswechsel per View Transitions (Kopf und Tabs stehen still), sonst Einblenden in `--dauer-2`.
Zahlen zählen in `--dauer-3` hoch. `prefers-reduced-motion` schaltet Dauerbewegung ab; nichts darf
nur durch Bewegung verständlich sein.

## Tun / Lassen

- **Tun:** Grün sparsam · Werte groß und leicht, Beschriftung klein und gesperrt · eine Hauptaussage je
  Bildschirm · Module nur mit eigenen Präfixen (`sz-`, `eb-`, `rb-`, `d-`) und den Token stylen.
- **Lassen:** Comic-Illustrationen, bunte Kachelflächen, Verläufe über ganze Karten, Glühen auf Text im
  hellen Schema, Lesbarkeit über `backdrop-filter`, `<style>`-Elemente, Inline-Skripte, fremde Quellen
  (CSP), neue Laufzeit-Abhängigkeiten.
