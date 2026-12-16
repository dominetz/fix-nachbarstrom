# WOW-Runde: Schnittstellenvertrag (verbindlich, ergänzt VERTRAG.md)

Ziel: Die App soll begeistern. Kunden sollen sie gern öffnen und herzeigen, und sie soll für
FIX PV verkaufen (Speicher-Nachrüstung, Nachbarstrom). Eigenes Design, keine Kopie anderer Apps.

Regeln für alle:
- Bestehende Regeln aus VERTRAG.md gelten weiter (Sie-Form, de-AT-Zahlen, Wiener Zeit, Marke #57B33E, keine Huawei-Logos).
- **Zahlen:** Alles Geschätzte heißt in der UI „ca.“ bzw. „geschätzt“, und die Annahmen sind in der App
  nachlesbar (Feld `annahmen`). Keine erfundenen Vergleiche ohne genannte Annahme.
- **CSP** (energie/main.py): `script-src 'self'`, keine Inline-Skripte, keine `<style>`-Elemente,
  Stil-Attribute per `setAttribute('style', …)` sind erlaubt, `img-src 'self'` (wer `blob:`/`data:`
  braucht, meldet es im Bericht), `connect-src 'self'`. Keine CDNs, keine externen Schriften.
- **Barrierearm:** Kontrast WCAG AA, Fokus sichtbar, `prefers-reduced-motion` respektieren,
  Animationen nur, solange sichtbar (`IntersectionObserver`, `document.visibilityState`).
- **Leistung:** flüssig auf einem Mittelklasse-Handy; kein Dauer-rAF im Hintergrund.
- Gemeinsame Hilfen: `static/js/format.js` (Zahlen, Datum, `h()`/`s()`, `hochzaehlen`, `reduzierteBewegung`).
  Module importieren nie `app.js`.

## Neue Ordner und Zuständigkeiten

```
static/js/format.js        (Projektleitung, fertig)
static/js/sonne.js         (Szene)        Sonnenstand/-zeiten
static/js/szene.js         (Szene)        Live-Szene
static/css/szene.css       (Szene)
static/js/einblicke.js     (Einblicke-UI) Ersparnis, CO2, Rekorde, Abzeichen, Tipps, Speicher-Potenzial
static/css/einblicke.css   (Einblicke-UI)
static/js/rueckblick.js    (Rückblick)    „Ihr Solarjahr“ als Story
static/css/rueckblick.css  (Rückblick)
energie/einblicke.py       (Daten)        Berechnungen
energie/modelle.py, main.py, cache.py, config.py, demo.py, huawei/datenquelle.py: nur Daten-Team
app.js, app.css, index.html, sw.js: erst in Welle 2 (Integration), in Welle 1 nicht anfassen
```

## Datenmodell-Ergänzungen (`energie/modelle.py`)

```python
class Anlage(BaseModel):            # zwei optionale Felder am Ende
    ...
    breitengrad: float | None = None
    laengengrad: float | None = None

class Annahmen(BaseModel):
    bezugspreis_eur_kwh: float          # z. B. 0.30
    einspeiseverguetung_eur_kwh: float  # z. B. 0.08
    co2_kg_kwh: float | None            # None: kein belegter Faktor → CO2 wird nicht gezeigt
    co2_quelle: str | None              # Kurzquelle mit Jahr, z. B. "Umweltbundesamt 2025"
    hinweis: str                        # ein Satz für die UI, z. B. "Geschätzt mit 30 ct Bezugspreis und 8 ct Einspeisevergütung je kWh."

class Abzeichen(BaseModel):
    id: str
    titel: str                  # "Erste Megawattstunde"
    text: str                   # was man dafür tut / getan hat
    icon: Literal["sonne", "blitz", "haus", "batterie", "auto", "krone", "flamme", "blatt", "stern", "schneeflocke"]
    erreicht: bool
    erreicht_am: date | None
    fortschritt: float          # 0..1

class Tipp(BaseModel):
    id: str
    art: Literal["jetzt_verbrauchen", "speicher_voll", "speicher_abends", "speicher_nachruesten", "nachbarstrom", "info"]
    titel: str
    text: str
    link: str | None = None     # z. B. Nachbarstrom-Anmeldung
    link_text: str | None = None

class SpeicherPotenzial(BaseModel):     # nur für Anlagen ohne Speicher
    groesse_kwh: float                  # vorgeschlagene Größe
    zeitraum_tage: int                  # ausgewertete Tage
    mehr_eigenverbrauch_kwh_jahr: float # hochgerechnet
    ersparnis_eur_jahr: float           # mehr_eigenverbrauch × (bezugspreis − einspeisevergütung)
    autarkie_vorher_prozent: float
    autarkie_nachher_prozent: float

class Einblicke(BaseModel):
    datum: date
    vorteil_heute_eur: float            # eigenverbrauch × bezugspreis + einspeisung × vergütung
    vorteil_monat_eur: float
    vorteil_jahr_eur: float             # laufendes Kalenderjahr
    co2_heute_kg: float | None          # pv × co2_kg_kwh
    co2_jahr_kg: float | None
    rekord_tag: Tagesbilanz | None      # bester PV-Tag (seit Inbetriebnahme, höchstens 24 Monate zurück)
    heute_ist_rekord: bool
    serie_tage: int                     # Tage in Folge bis gestern mit Autarkie ≥ 50 %
    abzeichen: list[Abzeichen]
    tipps: list[Tipp]                   # 0–3, wichtigster zuerst
    speicher_potenzial: SpeicherPotenzial | None
    annahmen: Annahmen

class Jahresrueckblick(BaseModel):
    jahr: int
    bis: date                           # letzter berücksichtigter Tag
    tage_mit_daten: int
    summe: Tagesbilanz                  # datum = 1.1.
    monate: list[Tagesbilanz]           # je Monat mit Daten, datum = 1. des Monats
    tage: list[float | None]            # Design-Runde: PV-Ertrag (kWh) je Kalendertag vom 1.1. bis `bis`,
                                        # None = keine Daten (Regeln siehe „Design-Runde“ unten)
    bester_tag: Tagesbilanz | None      # höchster PV-Ertrag
    bester_monat: Tagesbilanz | None
    autarkster_tag: Tagesbilanz | None
    vorteil_eur: float
    co2_kg: float | None
    vorjahr_pv_kwh: float | None        # nur wenn das Vorjahr vollständig vorliegt
    annahmen: Annahmen
```

## Neue Endpunkte (Login nötig, 404 fremde Anlage)

| Methode | Pfad | Antwort | Cache |
|---|---|---|---|
| GET | /api/anlagen/{id}/einblicke | Einblicke | 10 min |
| GET | /api/anlagen/{id}/jahr?jahr=YYYY (Standard laufendes Jahr) | Jahresrueckblick | laufend 1 h, vergangen 24 h |

Jahr in der Zukunft oder vor dem Inbetriebnahmejahr → 422.
Berechnung nur über die vorhandene Datenquelle (`monat()`, `tag()` heute, `live()`), damit es
mit Demo und Huawei gleich funktioniert; im Huawei-Modus sparsam (Monatsdaten statt Tagesverläufe).

## Demo

Zweite Demo-Anlage **„demo-2“** ohne Speicher und ohne Wallbox (z. B. „Familie Beispiel, Feldkirch“,
7,2 kWp, Inbetriebnahme 2024), damit „Speicher nachrüsten“ vorführbar ist. Der Demo-Kunde sieht
beide Anlagen. Koordinaten nur auf Ortsebene (Rankweil ca. 47,27 / 9,64; Feldkirch ca. 47,24 / 9,60).

## Frontend-Module (Welle 1, je eigenständig mit eigener Testseite in /tmp)

### `static/js/sonne.js`
```js
export function sonnenstand(datum /* Date */, breite, laenge) // → { hoehe: Grad, azimut: Grad (0 = Nord, 90 = Ost) }
export function sonnenzeiten(datum, breite, laenge)            // → { aufgang: Date|null, mittag: Date, untergang: Date|null }
```

### `static/js/szene.js`
```js
export class LiveSzene {
  constructor(container, { anlage /* Anlage */ })   // Standort: anlage.breitengrad/laengengrad, sonst 47,27 / 9,64
  aktualisiere(live /* LiveWerte | null */, { jetzt = new Date() } = {})
  zerstoere()
}
```
Füllt `container` vollständig (Breite 100 %, eigene Höhe), setzt selbst `role="img"` und ein
`aria-label` mit den Werten in einem Satz.

### `static/js/einblicke.js`
```js
export function zeichneEinblicke(container, einblicke /* Einblicke */, { anlage, kontakt /* {firma, telefon, email, web} */ })
export function zeichneTipps(container, tipps /* Tipp[] */, { anlage, kontakt })
```

### `static/js/rueckblick.js`
```js
export function rueckblickAnbieten(heute /* Date */, { demo = false } = {}) // → true vom 1.12. bis 31.1. oder im Demo-Modus
export async function oeffneRueckblick({ anlage, jahr, holeJson /* async (pfad) => JSON */, kontakt, beimSchliessen })
```

## Beispiel-JSON für die Testseiten (Werte erfunden)

```json
{"datum":"2026-12-15","vorteil_heute_eur":3.42,"vorteil_monat_eur":61.8,"vorteil_jahr_eur":1384.5,
 "co2_heute_kg":3.1,"co2_jahr_kg":2210.0,
 "rekord_tag":{"datum":"2026-06-21","pv_kwh":71.3,"verbrauch_kwh":24.1,"netz_bezug_kwh":0.4,"einspeisung_kwh":49.0,"eigenverbrauch_kwh":22.3,"autarkie_prozent":98.3,"eigenverbrauch_prozent":31.3},
 "heute_ist_rekord":false,"serie_tage":4,
 "abzeichen":[{"id":"erste_mwh","titel":"Erste Megawattstunde","text":"1 000 kWh Sonnenstrom erzeugt.","icon":"blitz","erreicht":true,"erreicht_am":"2025-07-02","fortschritt":1.0},
              {"id":"serie_7","titel":"7-Tage-Serie","text":"7 Tage in Folge mindestens 50 % selbst versorgt.","icon":"flamme","erreicht":false,"erreicht_am":null,"fortschritt":0.57}],
 "tipps":[{"id":"jetzt_verbrauchen","art":"jetzt_verbrauchen","titel":"Überschuss jetzt nutzen","text":"Derzeit werden 3,1 kW ins Netz eingespeist. Ein guter Zeitpunkt für Waschmaschine, Geschirrspüler oder Trockner.","link":null,"link_text":null}],
 "speicher_potenzial":null,
 "annahmen":{"bezugspreis_eur_kwh":0.30,"einspeiseverguetung_eur_kwh":0.08,"co2_kg_kwh":0.2,"co2_quelle":"Beispielquelle 2025","hinweis":"Geschätzt mit 30 ct Bezugspreis und 8 ct Einspeisevergütung je kWh."}}
```
Ohne Speicher zusätzlich z. B.:
```json
"speicher_potenzial":{"groesse_kwh":7.0,"zeitraum_tage":365,"mehr_eigenverbrauch_kwh_jahr":1640.0,"ersparnis_eur_jahr":360.8,"autarkie_vorher_prozent":34.0,"autarkie_nachher_prozent":63.0}
```
Jahresrückblick (Inbetriebnahme 3.1.2026, abgerufen am 7.1.2026 um 13 Uhr; 4.1. verschneit, für den 5.1.
liefert die Datenquelle nichts; Werte erfunden, Quoten gerundet):
```json
{"jahr":2026,"bis":"2026-01-07","tage_mit_daten":4,
 "summe":{"datum":"2026-01-01","pv_kwh":48.84,"verbrauch_kwh":58.5,"netz_bezug_kwh":31.0,"einspeisung_kwh":21.6,"eigenverbrauch_kwh":27.24,"autarkie_prozent":47.01,"eigenverbrauch_prozent":55.77},
 "monate":[{"datum":"2026-01-01","pv_kwh":48.84,"verbrauch_kwh":58.5,"netz_bezug_kwh":31.0,"einspeisung_kwh":21.6,"eigenverbrauch_kwh":27.24,"autarkie_prozent":47.01,"eigenverbrauch_prozent":55.77}],
 "tage":[null,null,18.42,0.0,null,21.07,9.35],
 "bester_tag":{"datum":"2026-01-06","pv_kwh":21.07,"verbrauch_kwh":15.2,"netz_bezug_kwh":4.3,"einspeisung_kwh":10.6,"eigenverbrauch_kwh":10.47,"autarkie_prozent":71.71,"eigenverbrauch_prozent":49.69},
 "bester_monat":{"datum":"2026-01-01","pv_kwh":48.84,"verbrauch_kwh":58.5,"netz_bezug_kwh":31.0,"einspeisung_kwh":21.6,"eigenverbrauch_kwh":27.24,"autarkie_prozent":47.01,"eigenverbrauch_prozent":55.77},
 "autarkster_tag":{"datum":"2026-01-06","pv_kwh":21.07,"verbrauch_kwh":15.2,"netz_bezug_kwh":4.3,"einspeisung_kwh":10.6,"eigenverbrauch_kwh":10.47,"autarkie_prozent":71.71,"eigenverbrauch_prozent":49.69},
 "vorteil_eur":9.9,"co2_kg":6.0,"vorjahr_pv_kwh":null,
 "annahmen":{"bezugspreis_eur_kwh":0.30,"einspeiseverguetung_eur_kwh":0.08,"co2_kg_kwh":0.123,"co2_quelle":"Umweltbundesamt 2025","hinweis":"Geschätzt mit 30 ct Bezugspreis und 8 ct Einspeisevergütung je kWh (Beispielwerte) und 123 g CO₂ je kWh Netzstrom (Umweltbundesamt 2025)."}}
```

## Design-Runde (16.12.2026, siehe VERTRAG-DESIGN.md): Ergänzungen

**`Jahresrueckblick.tage`** – Tagesreihe für das „Sonnenjahr“ der Story. Einziges neues Feld; alle anderen
Felder, Endpunkte, Cache-Zeiten und Grenzen bleiben.
- Genau ein Wert je Kalendertag (Wiener Zeit) vom 1.1. von `jahr` bis `bis` einschließlich, in Datumsfolge:
  `tage[i]` gehört zum 1.1. + i Tage, Länge = (`bis` − 1.1.) + 1 Tage (vergangenes Jahr 365 bzw. 366).
  Tage mit Zeitumstellung sind ein Wert wie jeder andere.
- Wert: PV-Ertrag des Tages in kWh, 2 Nachkommastellen, nie negativ. `0.0` = Daten vorhanden, aber kein
  Ertrag (z. B. Schnee). `null` = keine Daten (vor der Inbetriebnahme oder von der Datenquelle nicht
  geliefert): als Lücke zeigen, nicht als 0.
- Laufendes Jahr: der letzte Wert ist heute bis jetzt (wie in `summe`).
- Aus denselben Tagesbilanzen wie `summe`, `monate` und `bester_tag`: Anzahl der Werte ungleich `null` =
  `tage_mit_daten`, Summe der Werte = `summe.pv_kwh` (bis auf Rundung), der höchste Wert steht am
  `bester_tag`. Geprüft in `tests/vertrag.py` (`jahresrueckblick`).
- Größe: rund 2 kB mehr je Antwort (Demo, 349 Tage: 4,7 → 6,7 kB).

**Meilensteine** (API weiter `abzeichen`): sachliche Titel, IDs, Icons und Kriterien unverändert (die App
merkt sich gesehene Meilensteine je ID). Titel ohne Prozentzahl, das genaue Kriterium steht im Text.

| ID | Icon | bisher | jetzt | Text (Beispiel 10 kWp) |
|---|---|---|---|---|
| `erste_mwh` | blitz | Erste Megawattstunde | Erste Megawattstunde | 1 000 kWh Sonnenstrom erzeugt. |
| `zehn_mwh` | stern | Zehn Megawattstunden | Zehn Megawattstunden | 10 000 kWh Sonnenstrom erzeugt. |
| `sonnenkoenig` | krone | Sonnenkönig | Spitzentag | An einem Tag mindestens 50 kWh erzeugt (5 kWh je kWp). |
| `winterheld` | schneeflocke | Winterheld | Starker Wintertag | An einem Tag im Dezember oder Jänner mindestens 20 kWh erzeugt (2 kWh je kWp). |
| `autarkie_tag` | haus | Selbstversorger-Tag | Autarker Tag | An einem Tag mindestens 90 % selbst versorgt. |
| `serie_7` | flamme | Sieben sonnige Tage | 7-Tage-Serie | 7 Tage in Folge mindestens 50 % selbst versorgt. |
| `eigenverbrauch_monat` | blatt | Eigenverbrauchs-Monat | Überwiegend autarker Monat | Einen Kalendermonat lang mindestens 50 % selbst versorgt. |
| `ein_jahr` | sonne | Ein Jahr Sonnenstrom | Ein Jahr in Betrieb | Ein Jahr seit der Inbetriebnahme. |

**Texte** (Tipps, Hinweis): Sie-Form, sachlich, keine Ausrufezeichen, keine Emojis, Schätzungen mit „ca.“
bzw. „geschätzt“ (geprüft in `tests/test_einblicke.py`). Tipp-Titel „Sonnenstrom übrig“ → „Überschuss jetzt
nutzen“, „Sonnenstrom vom Tag“ → „Speicher versorgt das Haus“; „gerade gehen … ins Netz“ → „derzeit werden …
ins Netz eingespeist“. Der Hinweis schreibt „CO₂“ (U+2082) statt „CO2“. Leerzeichen vor Einheiten bleiben
normale Leerzeichen, die App macht daraus geschützte (`fest()` in einblicke.js).

**Feinschliff (VERTRAG-DESIGN.md, Punkte 5 und 8):**
- Zahlen in allen Texten vom Server wie `Intl.NumberFormat('de-AT')` in der App: Tausender mit geschütztem
  Leerzeichen U+00A0 („1 550“, „10 000 kWh“, auch in der JSON-Antwort als Zeichen U+00A0), Dezimalkomma („10 136,5“), gerundet wie
  Intl (kürzeste Dezimaldarstellung, …5 vom Nullpunkt weg: 96,5 % → „97 %“). `_zahl()`/`_kurz()` in
  `energie/einblicke.py`, gegen Node-Intl abgeglichen und in `tests/test_einblicke.py` festgehalten.
- Speicher-Tipp: „geschätzt“ einmal für beide Ergebnisse, „ca.“ nur vor der vorgeschlagenen Größe
  („Mit einem Speicher von ca. 7 kWh könnten Sie pro Jahr geschätzt 1 460 kWh mehr Sonnenstrom selbst
  nutzen und 321 € sparen.“).
- Demo-Meldungen schreiben das Datum wie die App über dem Text („Am 5. Juni“, „Am 4. Jänner“), nicht „05.06.“.
