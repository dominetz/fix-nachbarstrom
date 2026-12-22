# Gestaltung der Energie-App – Kurzleitfaden

Für alle, die an `static/` arbeiten. Verbindlich bleibt `VERTRAG-DESIGN.md` (Richtung, Token-Namen,
Zuständigkeiten, Abschnitt „Feinschliff“); hier steht, wie man es im Alltag anwendet.

## Grundsätze

- **Energie als Licht – sparsam:** ruhige Flächen, Präzision wie ein Messinstrument. Farbe nur, wo
  Energie fließt oder ein Zustand es verlangt. Edel heißt: wenig Grün, kein Glühen im Rahmen.
- **Dunkel = Bühne, Hell = Architekturmodell.** Beide folgen `prefers-color-scheme` und sind gleich
  sorgfältig. Die Anmeldung ist in beiden Schemata dunkel (lokale Token in `.login`); die Kachel
  „Ihr Solarjahr“ folgt dem Schema (hell: weiße Karte, Sonnenbogen in `--gruen-text`).
- **Hierarchie über Größe und Gewicht**, nicht über Farbe. Haarlinien statt Kästen, viel Luft.
- **Sachlich, Sie-Form**, keine Emojis, keine Ausrufezeichen. Status immer mit Symbol **und** Wort.
- **Nichts doppelt:** Anlagen-Kenndaten nur im Kopf (die Anlagenwahl zeigt nur Namen), „Alles in
  Ordnung“ genau einmal, kein Datum über einer Meldung, deren Text das Datum schon nennt.

## Token (nur über `var(--…)`, Werte in `app.css` `:root`)

| Gruppe | Token | Regel |
|---|---|---|
| Flächen | `--bg` `--flaeche` `--flaeche-2` `--segment` | Karten deckend, nie halbtransparent über Text |
| Linien | `--rand` (Haarlinie), `--rand-stark` | `--rand-stark` für Eingabefelder (≥ 3:1) |
| Text | `--text` `--text-2` `--text-3` | alle ≥ 4,5:1; `--text-3` nur für Fußnoten |
| Marke | `--gruen` `--gruen-hell` `--gruen-text` `--gruen-knopf(-text)` | #57B33E erreicht hell nur 2,3–2,7:1 → nur Fläche/Zierde; Linien, Symbole, Text mit `--gruen-text` (4,7–5,4:1) |
| Status | `--stoerung` `--warnung` `--info` (+ `-text`, `-tint`) | Symbolform (Achteck, Dreieck, Kreis) + Wort, keine Farbstreifen |
| Energie | `--solar` `--haus` `--netz` `--speicher` `--wallbox` | nur für Energiearten (Szene, Diagramme, Bilanz-Punkte) |
| Material | `--glanz` `--schatten` `--schatten-held` `--leuchten` | `--glanz` an jeder Kartenoberkante; `--leuchten` nur im Glüh-Budget (unten) |
| Abstände | `--abstand-karte` 20 · `--abstand` 16 · `--abstand-abschnitt` 40 | Karten-Innenabstand · innerhalb eines Abschnitts · zwischen Abschnitten |
| Form/Zeit | `--radius` 22 · `--radius-klein` 14 · `--ease` · `--dauer-1/2/3` 160/320/640 ms | kein Überschwingen |

Neue Werte nur nach Kontrastprüfung in beiden Schemata (Text 4,5:1, große Schrift und Grafik 3:1).

## Schriftskala

Inter 4.1 variabel (`static/fonts/inter-variabel.woff2`, Achsen `opsz` und `wght`, Lizenz
`fonts/OFL.txt`), vorgeladen und im Service Worker. Zahlen immer `font-variant-numeric: tabular-nums`.
**Nur diese Größen** (`--fs-*`, in rem – sie wachsen mit der Schriftgröße des Browsers) und Gewichte (`--fw-*`):

| Größe | Rolle | Gewicht |
|---|---|---|
| `--fs-11` | Augenbraue einer Karte („BILANZ“) – die einzigen Versalien: +0,08 em (`--sperrung-augenbraue`), `"case"` | 600 |
| `--fs-13` | Beschriftung, Legende, Einheit, Unterzeile, „Erledigt“, „Störung“ – Satzschreibung | 500 (Fußnoten 400) |
| `--fs-15` | Fließtext, Listenzeilen, Knöpfe (600) | 400 |
| `--fs-17` | Listentitel (Meldung), Abschnittstitel (600), Name im Kopf (600) | 500 |
| `--fs-22` | Bereichstitel („Ihre Einblicke“, 600), Kartentitel („Ihr Solarjahr“, 300) | 600 / 300 |
| `--fs-28` | Bildschirmtitel (600), Live-Satz (300, Hervorhebung 500 in `--gruen-text`), Kennzahl in Leisten (300) | 600 / 300 |
| `--fs-40` | einzelne Kennzahl (Jahr im Solarjahr) | 300 |
| `--fs-56` | höchstens eine Heldenzahl je Bildschirm (Monatsertrag) | 300 |

Zahlen sind leicht (300), ihre Einheit 13/500 in `--text-2`; Wert und Einheit stehen mit
`white-space: nowrap` bzw. geschütztem Leerzeichen zusammen. Kein `overflow-wrap: anywhere` und keine
Silbentrennung in Beschriftungen; sie brechen höchstens an Wortgrenzen um.

## Glüh- und Grün-Budget

- **Glühen** nur für Energieflüsse der Szene, den Sonnenjahr-Ring der Story und den „Jetzt“-Punkt im
  Diagramm. Im Rahmen nirgends: keine Schatten-Aura an Knöpfen, Tab-Markierung, Pegeln, Kacheln,
  Überschriften; kein `text-shadow`. Dunkel tragen Karten nur eine Innen-Haarlinie.
- **Bewegung auf Dauer** nur in der Szene: Live-Punkt statisch, Solarjahr-Kachel ohne Animation.
- **Grün gefüllt** genau ein Knopf je Ablauf (Anmeldung „Anmelden“; Story „Bild teilen“ und die
  Speicher-Beratung gehören den Modulen). Alles andere ist **sekundär**: 48 px hoch, Haarlinie,
  Text `--text`, Symbol darf `--gruen-text` sein („FIX PV kontaktieren“, „Abmelden“, „Ansehen“).
  Grün als Text nur für Links, die Hervorhebung im Live-Satz und den aktiven Tab; Datenbalken dürfen
  grün sein (ohne Glühen).

## Bausteine

- **Karte** `.karte`: `--glanz` über `--flaeche`, 1 px `--rand`, `--radius`, `--schatten`,
  Innenabstand `--abstand-karte`; Augenbraue `.karte-titel` (11/600/Versalien).
- **Kennzahlen** `.kpis` (Container `kpis`): unter 24 em Leistenbreite (alle Telefone bis ~420 px, bei
  großer Schrift auch breiter) gestapelte Zeilen „Beschriftung links, Wert rechts“ mit Haarlinien
  dazwischen; darüber drei Spalten, nie schmaler als ihr Inhalt. Ab vierstelligen Werten (`.lang`)
  bleiben es Zeilen. Anteile als 2-px-Linie `.meter`.
- **Bilanz** `.bilanz`: gruppiert wie ein Kontoauszug – Hauptzeile 15/500 mit Energie-Punkt, „davon“-
  Zeilen in `--text-2` bündig darunter, Linien innerhalb der Gruppe ab dem Text, zwischen Gruppen voll.
  Paare: „ins Netz“ / „aus dem Netz“. Heute bei Anlagen mit Speicher zusätzlich eine Stufe tiefer
  „davon in den Speicher“ (unter „selbst genutzt“) bzw. „davon aus dem Speicher“ (unter „aus eigener
  Anlage“) = Eigenverbrauch − (Verbrauch − Netzbezug), ab 0,05 kWh; erklärt unter „Was bedeuten die
  Werte?“. Damit gehen die Zahlen sichtbar auf.
- **Meldungen** `.meldung`: Symbol in Statusfarbe + Titel 17/500, darunter „Störung · Erledigt · Datum“
  (13/500, Datum entfällt, wenn der Text es nennt), keine Plaketten, keine Streifen. Erledigte
  Meldungen ohne Fläche, Symbol Haken in `--text-2`. Ohne offene Meldung nur die Karte „Alles in
  Ordnung“.
- **Kopf**: Name 17/600, Kenndaten 13/500 (bricht unter 360 px ausgewogen nach einem „·“ um). Klebt
  oben; wird er höher als 96 px (große Schrift), setzt `app.js` `.frei` und er scrollt mit.
- **Anlagenwahl**: Segment, nur Namen, 44 px hoch, gewählt = Fläche + gefüllter Punkt (neutral).
- **Tab-Leiste**: schwebend, deckend (kein `backdrop-filter`), Beschriftung 13/500, aktiv =
  `--gruen-text` + 2-px-Linie oben (ohne Glühen), die per `--tab-index` gleitet. Bei großer Schrift
  Spalten nach Wortbreite, Markierung am Tab selbst.
- **Knöpfe**: siehe Grün-Budget; Ziele ≥ 44 px (Knöpfe 48 px), Fokus immer sichtbar (`--fokus`).
- **Symbole**: `PFADE` in `app.js`, 24er Raster, Strich 1,5 px, runde Enden, `currentColor`.
- **Skelette**: Form des späteren Inhalts, leiser Schimmer (1,8 s).

## Ruhige Live-Ansicht

Der Feed „Ihre Einblicke“ zeigt je Thema eine kurze Karte (bei 390 px höchstens etwa 200 px): Augenbraue, eine
Aussage oder Heldenzahl, höchstens zwei Weiter-Knöpfe (`.eb-weiter`, 15/600 in `--text`, Winkel in `--text-2`).
Alles Weitere öffnet ein Blatt (`<dialog>`, Fokus hinein und zurück, Escape schließt). Reihenfolge: Vorteil · Feier ·
SmartAssistant · Kacheln · Stufen · GEA · Speicher · Meilensteine; Freunde nur im Blatt. Wer eine Karte ergänzt,
kürzt eine andere oder legt die Details ins Blatt (VERTRAG-GEMEINSCHAFT.md 8.6).

## Bewegung

Ansichtswechsel per View Transitions (Kopf und Tabs stehen still), sonst Einblenden in `--dauer-2`.
Zahlen zählen in `--dauer-3` hoch. `prefers-reduced-motion` schaltet Dauerbewegung ab; nichts darf
nur durch Bewegung verständlich sein.

## Daten im Gerät

Abmelden und eine abgelaufene Sitzung löschen alle eigenen Merker (`localStorage`-Schlüssel mit
`fixpv.`: Anlage, gezeigte Feiern, Meilensteine, weggeklickte Tipps) – nur `fixpv.ios-hinweis` bleibt.
Wer sich nach Ablauf gleich wieder anmeldet, landet bei derselben Anlage (nur im Speicher der Seite).
Neue Merker immer mit dem Präfix `fixpv.` anlegen.

## Tun / Lassen

- **Tun:** Grün sparsam · Werte groß und leicht, Beschriftung klein in Satzschreibung · eine
  Hauptaussage je Bildschirm · Abstände nur über `--abstand-*` · Module nur mit eigenen Präfixen
  (`sz-`, `eb-`, `rb-`, `d-`) und den Token stylen · bei 320, 360, 390, 430 px und 150 % Schrift prüfen.
- **Lassen:** Glühen außerhalb des Budgets, pulsierende Punkte, Akzentstreifen an abgerundeten Karten,
  Versalien außer der Augenbraue, Größen außerhalb der Skala, Comic-Illustrationen, bunte
  Kachelflächen, Verläufe über ganze Karten, Lesbarkeit über `backdrop-filter`, `<style>`-Elemente,
  Inline-Skripte, fremde Quellen (CSP), neue Laufzeit-Abhängigkeiten.
