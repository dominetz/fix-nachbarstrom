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
 "abzeichen":[{"id":"erste_mwh","titel":"Erste Megawattstunde","text":"1.000 kWh Sonnenstrom erzeugt.","icon":"blitz","erreicht":true,"erreicht_am":"2025-07-02","fortschritt":1.0},
              {"id":"serie_7","titel":"Sieben sonnige Tage","text":"7 Tage in Folge mindestens 50 % selbst versorgt.","icon":"flamme","erreicht":false,"erreicht_am":null,"fortschritt":0.57}],
 "tipps":[{"id":"jetzt","art":"jetzt_verbrauchen","titel":"Sonnenstrom übrig","text":"Gerade gehen 3,1 kW ins Netz. Ein guter Moment für Waschmaschine oder Geschirrspüler.","link":null,"link_text":null}],
 "speicher_potenzial":null,
 "annahmen":{"bezugspreis_eur_kwh":0.30,"einspeiseverguetung_eur_kwh":0.08,"co2_kg_kwh":0.2,"co2_quelle":"Beispielquelle 2025","hinweis":"Geschätzt mit 30 ct Bezugspreis und 8 ct Einspeisevergütung je kWh."}}
```
Ohne Speicher zusätzlich z. B.:
```json
"speicher_potenzial":{"groesse_kwh":7.0,"zeitraum_tage":365,"mehr_eigenverbrauch_kwh_jahr":1640.0,"ersparnis_eur_jahr":360.8,"autarkie_vorher_prozent":34.0,"autarkie_nachher_prozent":63.0}
```
