# VERTRAG-GEMEINSCHAFT: Stufen, Vergleich, Freunde, GEA, SmartAssistant, Wallbox, Huawei-OAuth

Stand 21.12.2026. Ergänzt `VERTRAG.md`, `VERTRAG-WOW.md`, `VERTRAG-DESIGN.md` und `DESIGN.md`; deren Regeln gelten
weiter (Sie-Form, de-AT-Zahlen mit U+00A0 als Tausendertrennzeichen, strenge CSP, keine fremden Adressen, Merker mit
Präfix `fixpv.`). Für die hier beschriebenen Teile geht dieser Vertrag vor.

**Kürzel:** [K x] = `/tmp/runde4/konzept-stufen.md` Abschnitt x · [G x] = `/tmp/runde4/recherche-gea.md` ·
[SA x] = `/tmp/runde4/recherche-smartassistant.md` · [H26 x] = Huawei-Northbound-Doku (nur die Abschnittsnummer
zitieren, keinen Text daraus ins Repo) · [A] = Festlegung dieses Vertrags. Die Dateien unter `/tmp` kommen nicht ins
Repo: Code-Kommentare verweisen auf diesen Vertrag, nicht auf `/tmp`.

## 0 Überblick

### 0.1 Entscheidungen der Projektleitung (Kurzform)

1. **Stufen** Bronze, Silber, Gold, Platin, Diamant in Unabhängigkeit, Direktnutzung, Winter, Gemeinschaft,
   Lebensleistung, dazu Solar laden nur mit Wallbox-Ladewerten (demo-1 ja, Huawei nein); Schwellen und Formeln
   nach [K 2]. Die 8 Meilensteine bleiben unverändert als Chronik. Neues optionales Tagesfeld Speicherladung.
2. **Vergleich** als anonyme Bänder nach [K 3]; für alle Kunden an, Widerspruch in den Einstellungen,
   Schalter `VERGLEICH_STANDARD`; Demo mit 300 erfundenen Anlagen.
3. **Freunde** per Einladungslink mit Einmal-Code; Freundschaft erst nach Annahme; Anzeigename, Freigabe je Anlage,
   Werte nur auf Wunsch (Standard: nur Stufen); Teilen über `navigator.share`, kein Facebook/Instagram;
   SQLite in `DATEN_ORDNER`; Oberfläche in den Einblicken; 3–4 erfundene Demo-Freunde.
4. **GEA** mit Quelle Demo, Datei oder HTTP (Nachbarstrom-Plattform), Zuordnung `GEA_ZUORDNUNG`, Schutzregeln
   [G 5], korrigierter Vorteil [G 3], neue Anlage demo-3, eine Story-Folie, eine Karte mit belegten Fakten.
5. **Huawei SmartAssistant** (ehemals EMMA): Feld `hat_smartassistant`, Karte mit Heizstab-Schätzung für Anlagen
   ohne Gerät, kurze Karte für Anlagen mit Gerät. demo-1 hat einen, demo-2 und demo-3 nicht.
6. **Wallbox-Tab** nur bei Anlagen mit Wallbox: Status, Leistung, Energie heute, Sonnenanteil, Einstellungen;
   jedes „Übernehmen“ ist ein Steuerbefehl gegen 100 je Eigentümer und Tag; Huawei meldet „nicht unterstützt“.
7. **Huawei OAuth und Kontingent:** `huawei/oauth.py`, `huawei/kontingent.py`, Kommandozeile statt Admin-Seite;
   echte Huawei-Aufrufe nur mit Mocks getestet.

### 0.2 Festlegungen des Architekten [A]

1. Stufen, Vergleich, SmartAssistant-Karte und GEA kommen als neue optionale Felder in die bestehenden Antworten
   `/einblicke` und `/jahr`, ohne eigene Endpunkte. So nimmt die Klick-Demo sie ohne Umbau auf.
2. Der Server filtert je Kunde: bei Widerspruch keine Vergleichsbänder, bei „Hinweise auf Angebote“ aus keine
   Produkt-Hebel und keine SmartAssistant-Werbekarte. Die Einstellung „Hinweise auf Angebote“ kommt aus [K 4.2].
3. Freunde sehen nur einen gespeicherten Stand der Stufen (`stufen_stand`). Er entsteht, wenn die Einblicke der
   eigenen Anlage abgerufen werden. Das Ansehen von Freunden löst nie einen Huawei-Abruf aus. Gemeinschaft,
   Vergleich, Hebel, Anlagenname und Ort sehen Freunde nie.
4. Einladungscodes stehen nur im Anker (`#einladung/<code>`) und in POST-Körpern, nie in einem Pfad (wegen der
   Zugriffsprotokolle). Gespeichert wird nur ihr SHA-256.
5. Konten mit Zugriff `"*"` (FIX PV intern) können keine Freunde haben.
6. Freunde sehen standardmäßig alle eigenen Anlagen, aber nur die Stufen.
7. Neues Anlage-Feld `hat_ladestation` steuert den Wallbox-Tab (Huawei: Gerät 45577/45578 in der Geräteliste).
   `hat_wallbox` bleibt „Ladewerte vorhanden“.
8. `Tagesbilanz` bekommt vier optionale Felder (Speicher laden/entladen, Wallbox, Wallbox aus Sonne). Damit
   lassen sich Direktnutzung, Solar laden und der Wallbox-Tab aus Tageswerten rechnen.
9. Vergleichsgruppen in dieser Runde: mit Speicher, ohne Speicher, alle (keine Wärmepumpe, Größenklasse oder
   Region, dafür fehlen die Daten). GEA-Anlagen bekommen keinen Vergleich.
10. Hebel in dieser Runde: Verhalten, Speicher, SmartAssistant, Nachbarstrom. Überschussladen und Servicevertrag
    kommen später.
11. Die Gemeinschaft kommt nur aus der GEA-Quelle. demo-2 ist anders als in [K 2.4] nicht bei Nachbarstrom.
12. Die Demo-Wallbox hält ihre Einstellungen im Arbeitsspeicher, je Wiener Kalendertag. Die Messwerte kommen
    unverändert aus der Simulation, die Demo sagt das dazu.
13. Kontingent-Zähltag ist der UTC-Kalendertag (Annahme, offen). Für Sicherheitsbefehle bleiben 10 Steuerbefehle
    in Reserve.
14. GEA nur aus Sicht des Betreibers; die Sicht einer Wohnung kommt später.
15. GEA-Anlagen bekommen die SmartAssistant-Karte ohne Zahl. Ihr Überschuss geht schon an die Wohnungen.
16. Die Zeile mit der Stufe kommt nur auf Wunsch ins Teilbild (Schalter, Standard aus).

## 1 Zuständigkeiten und Arbeitsregeln

| Rolle | Exklusive Dateien (N = neu) |
|---|---|
| **B1** Backend Einblicke | `energie/stufen.py` N, `energie/vergleich.py` N (mit `__main__`), `energie/gea.py` N, `energie/smartassistant.py` N, `energie/demo_flotte.json` N, `werkzeuge/demo_flotte.py` N, `energie/einblicke.py`, `energie/modelle.py`, `energie/demo.py`, `energie/config.py`, `energie/cache.py` (nur falls nötig), `energie/huawei/datenquelle.py` (nur die Felder aus 4.1), `tests/vertrag.py`, `tests/test_stufen.py` N, `tests/test_vergleich.py` N, `tests/test_gea.py` N, `tests/test_smartassistant.py` N |
| **B2** Backend Freunde und Wallbox | `energie/datenbank.py` N, `energie/bremse.py` N, `energie/einstellungen.py` N, `energie/freunde.py` N, `energie/wallbox.py` N, `Dockerfile`, `DATENSCHUTZ.md`, `.gitignore` N (in `energie-app/`, Inhalt `daten/`), `tests/test_datenbank.py` N, `tests/test_freunde.py` N, `tests/test_wallbox.py` N; **nach dem Backend**: `werkzeuge/demo_seite.py`, `werkzeuge/demo/demo-api.js`, `tests/test_demo_seite.py` |
| **B3** Backend Huawei OAuth und Kontingent | `energie/huawei/oauth.py` N (mit `router`), `energie/huawei/kontingent.py` N (mit `__main__`), `requirements.txt` (`cryptography==50.0.1`), `tests/test_huawei_oauth.py` N, `tests/test_huawei_kontingent.py` N |
| **F1** Story | `static/js/rueckblick.js`, `static/css/rueckblick.css`, `tests/test_story_gemeinschaft_browser.py` N |
| **F2** Einblicke, Stufen, Freunde, SmartAssistant, GEA | `static/js/einblicke.js`, `static/js/freunde.js` N, `static/js/stufenmarke.js` N, `static/css/einblicke.css`, `static/css/freunde.css` N, `tests/test_einblicke_gemeinschaft_browser.py` N |
| **F3** Wallbox-Tab und Navigation | `static/js/wallbox.js` N, `static/css/wallbox.css` N, `static/index.html`, `static/app.js`, `static/app.css`, `static/sw.js`, `tests/test_wallbox_browser.py` N |

**Geteilte Dateien** (nur die genannte Rolle, nur das Genannte):

| Datei | Rolle: Änderung |
|---|---|
| `energie/main.py` | B1: Routen `/einblicke` und `/jahr` bekommen `kunde: AngemeldeterKunde`, filtern je Kunde (6.3) und rufen `freunde.stufen_merken`; Wochenlauf des Vergleichs im Lebenszyklus (nur `DATENQUELLE=huawei`). B2: im Lebenszyklus `datenbank.datenbank()` und `freunde.demo_freunde_anlegen()`; `app.include_router(einstellungen.router)`, `…(freunde.router)`, `…(wallbox.router)` direkt **nach** `app.include_router(api)`. B3: im Lebenszyklus `oauth.einstellungen_pruefen()`; `app.include_router(oauth.router)` direkt **vor** `app.include_router(seiten)`. |
| `energie/auth.py` | B1: `DEMO_KUNDE.anlagen` um `"demo-3"` erweitern. |
| `tests/conftest.py` | B1: neue Namen aus 2 in `_EINSTELLUNGEN`. B2: autouse-Fixture `config.DATEN_ORDNER = tmp_path / "daten"` mit `datenbank.zuruecksetzen()` davor und danach. |
| `tests/test_frontend_browser.py` | B2: Umgebung `DATEN_ORDNER=<tmp>` für den uvicorn-Prozess. |
| `README.md` | B1 „Stufen, Vergleich, GEA und SmartAssistant“, B2 „Freunde, Einstellungen und Wallbox“ (mit Daten-Ordner und Docker-Volume), B3 „Huawei OAuth und Kontingent“; je ein neuer Abschnitt direkt vor `## Quellen`. |
| `.env.beispiel` | B1, B2, B3: je ein Block mit eigenen Namen aus 2 am Dateiende. |
| bestehende Tests | Wer sie mit einer eigenen Änderung bricht, passt sie minimal an (z. B. B1: drei statt zwei Demo-Anlagen). |

**Regel für geteilte Dateien:** nur mit dem Edit-Werkzeug und kleinen, eindeutigen Ersetzungen; die Stelle direkt
vor jeder Änderung frisch lesen; nie die ganze Datei neu schreiben, nie fremde Zeilen umformatieren; eigene Blöcke
mit einem Kommentar `# Gemeinschaft (B2): …` kennzeichnen. Klemmt eine Ersetzung, neu lesen und erneut versuchen.

**Reihenfolge**, damit niemand wartet: **B1 zuerst** `config.py` (alle Namen aus 2), `modelle.py` (alle Modelle aus
4.1–4.4, Felder mit Standardwerten, Berechnung darf noch fehlen), `tests/vertrag.py`, Namen in `conftest.py`.
Die Modelle aus 4.5 und 4.6 legen B2 und B3 in ihren eigenen Modulen an.
**B2 zuerst** `datenbank.py`, `bremse.py`, `einstellungen.py` mit `lesen()` und `vergleich_ausgeschlossen()`,
dazu `freunde.py` mit `stufen_merken()` (B1 ruft es in `main.py`).
**B3 zuerst** `kontingent.py` (B2 braucht ihn für die Wallbox). **F2 zuerst** `stufenmarke.js`, `freunde.js` und
`freunde.css` als lauffähige Rümpfe mit den Exporten aus 8.1, damit F3 sie eintragen kann. **F3** trägt neue
Dateien erst in `index.html` und `sw.js` ein, wenn es sie gibt (sonst bricht `test_qa_wow`). Frontends bauen zuerst
Testseiten unter `/tmp` mit den Beispielen aus 6, dann gegen den Demo-Server.

**Für alle:** Am Ende läuft die ganze Suite grün (`pytest`, mit Browser-Tests, wenn Playwright da ist). Fehler in
fremden Bereichen nicht selbst beheben, sondern im Abschlussbericht mit Testnamen melden. Keine Commits.

## 2 Einstellungen (`config.py`, angelegt von B1)

Alle Werte liest der Code zur Laufzeit als `config.NAME` (in Tests per monkeypatch änderbar).

| Name | Standard | Bedeutung | nutzt |
|---|---|---|---|
| `DATEN_ORDNER` | `./daten` | Ordner für `energie.db` und `vergleich.json`; wird bei Bedarf mit 0700 angelegt | B2, B1, B3 |
| `VERGLEICH_STANDARD` | an (`_schalter`) | gilt für Kunden ohne eigene Wahl; aus = nur wer zustimmt | B2, B1 |
| `GEA_QUELLE` | `demo` bei `DATENQUELLE=demo`, sonst `aus` | `aus`, `demo`, `datei`, `http` | B1 |
| `GEA_ZUORDNUNG` | leer | JSON `{"<anlagen_id>": "<gea_schluessel>"}`; leer im Demo-Modus = `{"demo-3": "gea-demo-sonnenhof"}` | B1 |
| `GEA_ORDNER` | leer = `<DATEN_ORDNER>/gea` | Dateien `gea-<schluessel>-<jahr>.json` | B1 |
| `GEA_URL` | None (`_https_adresse`) | Basis der Nachbarstrom-Plattform | B1 |
| `GEA_TOKEN` | leer | Bearer-Token der Plattform; nie protokollieren | B1 |
| `SMARTASSISTANT_FOERDERUNG_TEXT` / `_QUELLE` / `_BIS` | leer | optionale Förderzeile [SA 5.5]; nur mit Quelle und ISO-Enddatum, nach dem Enddatum nicht mehr | B1 |
| `KONTINGENT_BASIS_TAG` / `KONTINGENT_STEUERUNG_TAG` | 1000 / 100 | Aufrufe je Eigentümer und Tag im OAuth-Modus [H26 4.1] | B3, B2 |
| `KONTINGENT_BASIS_RESERVE` / `KONTINGENT_STEUERUNG_RESERVE` | 100 / 10 | Rest nur für Vorrang-Aufrufe (5.6) | B3 |
| `TOKEN_SCHLUESSEL` | leer | 32 Byte base64url; Pflicht, sobald `HUAWEI_OAUTH_CLIENT_ID` gesetzt ist | B3 |
| `HUAWEI_OAUTH_CLIENT_ID`, `HUAWEI_OAUTH_CLIENT_SECRET` | leer | App-Zugang bei Huawei | B3 |
| `HUAWEI_OAUTH_AUTORISIERUNG_URL`, `HUAWEI_OAUTH_TOKEN_URL`, `HUAWEI_OAUTH_RUECKRUF_URL` | None (`_https_adresse`) | Adressen nach [H26 3.1.2]; Rückruf = `https://<host>/api/huawei/verbindung/rueckruf` | B3 |

## 3 Speicher: SQLite (`energie/datenbank.py`, B2)

```python
DATEI = "energie.db"                      # liegt in config.DATEN_ORDNER (*.db ist im Repo ignoriert)
class Datenbank:
    def __init__(self, ordner: Path) -> None   # Ordner 0700, Datei 0600, PRAGMA journal_mode=WAL, foreign_keys=ON
    @contextmanager
    def transaktion(self) -> Iterator[sqlite3.Connection]   # BEGIN IMMEDIATE … COMMIT/ROLLBACK, prozessweites RLock
    def schema(self, sql: str) -> None         # idempotentes DDL (CREATE TABLE IF NOT EXISTS …), einmal je Instanz und Text
    def schliessen(self) -> None
def datenbank() -> Datenbank   # Instanz für config.DATEN_ORDNER; legt sie beim ersten Zugriff an (lazy, auch ohne
                               # Lebenszyklus: Tests und demo_seite.py starten ihn nicht immer); neu bei anderem Ordner
def zuruecksetzen() -> None    # schließt die Instanz (Tests)
```

Docker (B2): `RUN mkdir -p /app/daten && chown 10001:10001 /app/daten` vor `USER`, dazu `VOLUME /app/daten`; das
Image ist sonst schreibgeschützt für den App-Nutzer. Jedes Modul legt **seine** Tabellen mit `datenbank().schema(...)`
vor dem ersten Zugriff an. Zeiten als ISO 8601 mit
Versatz (Europe/Vienna), außer `kontingent.tag` (UTC-Datum). Aufräumen beim Start und einmal täglich beim ersten
Schreibzugriff: Einladungen 30 Tage nach Ablauf oder Annahme, Kontingent-Zeilen nach 30 Tagen, abgelaufene
OAuth-Zustände.

```sql
-- B2 (einstellungen.py / freunde.py)
CREATE TABLE IF NOT EXISTS kunden (benutzer TEXT PRIMARY KEY, kennung TEXT NOT NULL UNIQUE,
  anzeigename TEXT, vergleich INTEGER, angebote INTEGER NOT NULL DEFAULT 1, freunde_werte INTEGER NOT NULL DEFAULT 0,
  freunde_anlagen TEXT, fiktiv INTEGER NOT NULL DEFAULT 0, geaendert TEXT NOT NULL);
  -- anzeigename NULL = Kunde.name; vergleich NULL = config.VERGLEICH_STANDARD; freunde_anlagen JSON-Liste, NULL = alle
CREATE TABLE IF NOT EXISTS einladungen (id TEXT PRIMARY KEY, code_hash TEXT NOT NULL UNIQUE, von TEXT NOT NULL,
  erstellt TEXT NOT NULL, ablauf TEXT NOT NULL, angenommen_von TEXT, angenommen_am TEXT);
CREATE TABLE IF NOT EXISTS freundschaften (a TEXT NOT NULL, b TEXT NOT NULL, seit TEXT NOT NULL,
  PRIMARY KEY (a, b), CHECK (a < b));
CREATE TABLE IF NOT EXISTS stufen_stand (anlage_id TEXT PRIMARY KEY, stand TEXT NOT NULL, daten TEXT NOT NULL);
-- B3 (kontingent.py / oauth.py)
CREATE TABLE IF NOT EXISTS kontingent (eigentuemer TEXT NOT NULL, art TEXT NOT NULL CHECK (art IN ('basis','steuerung')),
  tag TEXT NOT NULL, verbraucht INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (eigentuemer, art, tag));
CREATE TABLE IF NOT EXISTS huawei_token (benutzer TEXT PRIMARY KEY, zugang BLOB NOT NULL, erneuerung BLOB NOT NULL,
  zugang_ablauf TEXT NOT NULL, verbunden_seit TEXT NOT NULL, erneuert_am TEXT);
CREATE TABLE IF NOT EXISTS oauth_zustand (zustand_hash TEXT PRIMARY KEY, benutzer TEXT NOT NULL, ablauf TEXT NOT NULL);
```

`energie/bremse.py` (B2, nutzt auch B3): `Bremse(fenster_s: float, hoechstens: int, uhr=time.monotonic)` mit
`pruefen(schluessel) -> float | None` (zählt den Versuch; Rückgabe = Sekunden bis zum nächsten erlaubten Versuch,
None = erlaubt). Höchstens 10 000 Schlüssel (älteste fallen weg). Bei Ablehnung 429 mit `Retry-After`.

## 4 Datenmodell

### 4.1 Geänderte Modelle (`modelle.py`, B1, alles abwärtskompatibel)

| Modell | Neues Feld | Typ, Einheit | Bedeutung |
|---|---|---|---|
| `Anlage` | `hat_smartassistant` | `bool \| None = None` | Huawei SmartAssistant vorhanden. Huawei: Gerät `devTypeId` 23070 in der Geräteliste [SA 2.1], None = Geräteliste unbekannt. Demo: demo-1 True, sonst False |
| `Anlage` | `hat_ladestation` | `bool \| None = None` | Ladestation bekannt, zeigt den Tab Wallbox. Huawei: 45577 oder 45578 in der Geräteliste [H26 8.10]. Demo: wie `hat_wallbox` |
| `Tagesbilanz` | `speicher_laden_kwh` | `float \| None = None`, kWh | in den Speicher geladen. Huawei `chargeCap`, Demo Σ `laden`·Δt |
| `Tagesbilanz` | `speicher_entladen_kwh` | `float \| None = None`, kWh | aus dem Speicher. Huawei `dischargeCap`, Demo Σ `entladen`·Δt |
| `Tagesbilanz` | `wallbox_kwh` | `float \| None = None`, kWh | Ladeenergie. Demo Σ `wallbox`·Δt, Huawei None |
| `Tagesbilanz` | `wallbox_sonne_kwh` | `float \| None = None`, kWh | davon Sonnenstrom: Σ_t max(wallbox_t − bezug_t; 0)·Δt (Netzbezug zählt zuerst fürs Auto). Demo, Huawei None |
| `SpeicherPotenzial` | `stufen_zeile` | `str \| None = None` | [K 6.5] „Damit wäre 2026 Gold erreichbar gewesen, geschätzt.“, nur wenn die Untergrenze eine höhere Stufe der Unabhängigkeit erreicht |
| `Einblicke` | `stufen` | `Stufen \| None = None` | 4.2; None, solange die Einblicke vorläufig sind (Monate laden noch) |
| `Einblicke` | `smartassistant` | `SmartAssistantKarte \| None = None` | 4.4 |
| `Einblicke` | `gea` | `GeaJahr \| None = None` | laufendes Kalenderjahr, 4.3 |
| `Jahresrueckblick` | `stufen` | `list[Kategorie] = []` | Werte des Kalenderjahres (Winter: Saison, die im Jahr endete) |
| `Jahresrueckblick` | `stufen_hinweis` | `str \| None = None` | solange das Jahr läuft: „Stand 20. Dezember. Der Jahreswert steht Anfang Jänner fest.“ |
| `Jahresrueckblick` | `stufen_schaetzung` | `str \| None = None` | höchstens eine Schätzzeile [K 5.6], ein Produkt-Hebel (entfällt bei Angebote aus) |
| `Jahresrueckblick` | `vergleich_band`, `vergleich_gemeinsam` | `VergleichFolie \| None = None` | Folie „vergleich“; das Band nur bis Top 30 % |
| `Jahresrueckblick` | `gea` | `GeaJahr \| None = None` | Folie „GEA“ |

`bilanz_berechnen(datum, pv, verbrauch, bezug, einspeisung, *, speicher_laden=None, speicher_entladen=None,
wallbox=None, wallbox_sonne=None)`. Die neuen Felder werden wie die übrigen gerundet. `bilanz_summe` summiert ein
Feld nur, wenn jeder Tag einen Wert hat, sonst None. Die Demo ohne Speicher liefert 0.0. `Abzeichen` bleibt
unverändert; neue Chronik-IDs siehe 5.1. B1 erweitert `tests/vertrag.py` um alle neuen Felder und um Feldsätze
für `KATEGORIE`, `STUFEN`, `GEA_JAHR` und `SMARTASSISTANT_KARTE`.

### 4.2 Stufen (`modelle.py`)

```python
KategorieSchluessel = Literal["unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft", "lebensleistung", "solar_laden"]
StufenSchluessel = Literal["bronze", "silber", "gold", "platin", "diamant"]

class Vergleichsband(BaseModel):
    gruppe: Literal["mit_speicher", "ohne_speicher", "alle"]
    text: str | None            # "Top 20 % aller Anlagen" | "Obere Hälfte der Anlagen mit Speicher" | None unter dem Median
    band_prozent: int | None    # 1, 2, 5, 10, 15, 20, 25, 30, 40, sonst None
    obere_haelfte: bool         # 40 < r ≤ 50
    median_text: str | None     # nur unter dem Median, nur im Detail: "Ähnliche Anlagen liegen meist um 50 %."
    gruppe_gerundet: int        # Anlagen der Gruppe, auf 10 gerundet
    stand: date                 # Montag der Quantil-Tabelle
    erklaerung: str             # Satz fürs „i“ (7.1)

class Hebel(BaseModel):
    art: Literal["verhalten", "speicher", "smartassistant", "nachbarstrom"]
    produkt: bool               # True: entfällt, wenn der Kunde „Hinweise auf Angebote“ aus hat
    text: str                   # fertiger Satz [K 6.5]
    von: float | None           # Untergrenze der Schätzung (Einheit der Kategorie)
    bis: float | None
    stufe: StufenSchluessel | None   # Stufe der Untergrenze; None = nur Prozent
    annahmen: str | None        # Satz fürs „i“
    aktion: Literal["beratung", "nachbarstrom", "wallbox"] | None
    beratung_text: str | None   # vorbefüllter, sichtbarer Text fürs Kontaktformular

class Jahreswert(BaseModel):
    zeitraum: str               # "2025" | "2025-26"
    zeitraum_text: str          # "2025" | "Winter 2025/26"
    stufe: StufenSchluessel | None
    wert_text: str | None       # "61,6 %"

class Kategorie(BaseModel):
    schluessel: KategorieSchluessel
    name: str                   # [K 6.1]
    untertitel: str             # [K 6.1], {Monat Jahr} ersetzt
    erklaerung: str             # [K 6.1] + Schwellen + Datenstand, fürs „i“
    zeitraum: str               # "laufend" | "2026" | "2025-26" | "gesamt"
    zeitraum_text: str          # "Letzte 12 Monate" | "2026" | "Winter 2025/26" | "Seit April 2025"
    einheit: Literal["%", "Sonnenjahre"]
    wert: float | None          # 1 Nachkommastelle, 2 an der Schwelle (5.1); None = kein Wert
    wert_text: str | None       # "62,6 %" | "1,8 Sonnenjahre"
    stufe: StufenSchluessel | None   # None = noch keine Stufe
    stufe_nummer: int           # 0 bis 5
    vorlaeufig: bool
    naechste: StufenSchluessel | None
    abstand: float | None       # Schwelle der nächsten Stufe minus angezeigter Wert
    fortschritt_text: str | None   # [K 6.3] oder "Diamant ist die höchste Stufe."
    zustand_text: str | None    # höchstens ein Satz aus [K 6.2]
    zusatz_text: str | None     # Speicher-Beitrag, "18,0 MWh erzeugt, 2,2 t CO₂ vermieden", Bezug zum Wohnhaus
    hoechste: StufenSchluessel | None   # nur wenn höher als stufe (laufend gesunken)
    hoechste_seit: date | None
    skala: list[float]          # die 5 Schwellen; Gemeinschaft [0, 15, 30, 50, 70]
    skala_position: float | None   # 0 bis 6, für Wertpunkt und Skala (5.1)
    vergleich: list[Vergleichsband]   # [0] = Gruppe der Übersicht, [1] = "alle" fürs Detail; leer = kein Vergleich
    vergleich_hinweis: str | None
    hebel: list[Hebel]          # höchstens 2, davon höchstens 1 mit produkt=True
    verlauf: list[Jahreswert]   # abgeschlossene Jahre bzw. Saisons, neueste zuerst

class Stufen(BaseModel):
    stand: date                 # letzter Tag der Daten (gestern)
    kategorien: list[Kategorie] # Reihenfolge wie KategorieSchluessel; solar_laden nur mit Ladewerten

class VergleichFolie(BaseModel):
    kategorie: KategorieSchluessel | None   # None bei der gemeinsamen Leistung
    gross: str                  # "Top 20 %" | "2,7 GWh"
    zeile: str                  # "Ihre Unabhängigkeit im Vergleich mit allen FIX-PV-Anlagen"
    klein: str                  # "rund 300 Anlagen, Stand 21. Dezember"
```

### 4.3 GEA (`modelle.py` für die Antworten, `gea.py` für die Rohdaten)

```python
class GeaDatenstand(BaseModel):
    daten_bis: date | None      # letzter Tag mit vollständigen Werten aller Zählpunkte
    werte_bis: date | None      # letzter Tag mit irgendeinem Wert
    endgueltig_bis: date | None # letztes endgültiges Monatsende (daten_bis ≥ Monatsende und 17 Tage vergangen)
    quelle: Literal["energiedatenreport", "viertelstundenexport", "monatsreport", "ecprofiledata", "demo"]
    eingelesen_am: datetime
    hinweis: str | None         # z. B. "Dezember noch vorläufig."
class Gea(BaseModel):
    name: str                   # vom Betreiber freigegebener Anzeigename, nie der EDA-Gemeinschaftsname
    aktiv_seit: date
    wohnungen: int
    aufteilung: Literal["dynamisch", "statisch"]
    messkonzept: Literal["huawei_hinter_allgemeinzaehler", "huawei_im_vorzaehlerfeld", "unbekannt"]
    rolle: Literal["betreiber"] # diese Runde nur Betreibersicht
    datenstand: GeaDatenstand
class GeaBilanz(BaseModel):     # ein Monat oder ein Jahr, alle Werte laut Netzbetreiber (EDA)
    von: date; bis: date        # bis einschließlich, im laufenden Zeitraum = werte_bis
    abgegeben_kwh: float        # G.01T am Anlagenzählpunkt [G 1.1]
    abgegeben_geschaetzt: bool
    im_haus_genutzt_kwh: float  # Σ G.03 aller Wohnungen
    ins_netz_kwh: float         # P.01T (Restüberschuss)
    genutzt_prozent: float | None       # im_haus / abgegeben × 100, 1 Nachkommastelle
    verbrauch_wohnungen_kwh: float | None   # None bei weniger als 3 Wohnungen
    deckung_prozent: float | None       # im_haus / verbrauch_wohnungen × 100; None bei weniger als 3 Wohnungen
    tage_mit_daten: int
    vollstaendig: bool
class GeaFakt(BaseModel):
    id: str; text: str; quelle: str; url: str          # 7.4
class GeaJahr(BaseModel):
    jahr: int
    gea: Gea
    summe: GeaBilanz            # 1.1. bis 31.12. bzw. bis werte_bis
    monate: list[GeaBilanz]     # je Kalendermonat mit Daten
    bester_monat: GeaBilanz | None   # nach im_haus_genutzt_kwh
    fakten: list[GeaFakt]       # nur die, die für `jahr` gelten
    fusszeile: str              # "Werte des Netzbetreibers, Daten bis 30. November 2026. Dezember vorläufig."
```

### 4.4 SmartAssistant (`modelle.py`)

```python
class SmartAssistantKarte(BaseModel):
    art: Literal["vorhanden", "heizstab", "ohne_zahl"]
    titel: str                  # [SA 5.4] | [SA 5.1] | [SA 5.2]
    zeilen: list[str]           # fertige Sätze
    zeilen_waermepumpe: list[str]   # nur art "heizstab": ersetzt `zeilen`, wenn der Kunde „Mit Wärmepumpe“ wählt
    von_kwh: float | None       # Heizstab ein/aus, auf 10 kWh gerundet
    bis_kwh: float | None       # Heizstab geregelt
    eur_zeile: str | None       # erst zeigen, wenn der Kunde „Mit Strom“ gewählt hat
    eur_hinweis: str | None     # solange er nichts gewählt hat
    foerderung: str | None      # nur mit Text, Quelle und gültigem Enddatum (2)
    annahmen: str | None        # [SA 5.6]
    beratung_text: str
```

### 4.5 Einstellungen und Freunde (`einstellungen.py`, `freunde.py`, B2)

```python
class Einstellungen(BaseModel):         # GET/PUT /api/einstellungen, immer vollständig
    anzeigename: str                    # 2–40 Zeichen, getrimmt, ohne Steuerzeichen; Standard Kunde.name
    vergleich: bool                     # wirksamer Wert (Standard config.VERGLEICH_STANDARD)
    angebote: bool                      # „Hinweise auf Angebote von FIX PV“, Standard True
    freunde_werte: bool                 # Freunde sehen auch Werte, Standard False
    freunde_anlagen: list[str]          # für Freunde freigegebene eigene Anlagen; Standard alle
class FreundStufe(BaseModel):
    kategorie: KategorieSchluessel      # nie "gemeinschaft"
    name: str; stufe: StufenSchluessel | None; stufe_nummer: int; vorlaeufig: bool
    wert_text: str | None               # None, wenn der Freund keine Werte teilt
class FreundAnlage(BaseModel):
    bezeichnung: str                    # "Anlage" bzw. "Anlage 1", "Anlage 2" (nach Anlagen-ID sortiert)
    stand: date | None                  # None: noch kein Stand gespeichert
    stufen: list[FreundStufe]
class Freund(BaseModel):
    kennung: str                        # zufällig, 12 Zeichen [A-Za-z0-9_-]; nie der Login-Name
    anzeigename: str; seit: date; werte_sichtbar: bool; fiktiv: bool   # fiktiv = Demo-Freund
    anlagen: list[FreundAnlage]
class Einladung(BaseModel):
    id: str                             # 12 Hex-Zeichen
    erstellt: datetime; ablauf: datetime    # ablauf = erstellt + 7 Tage
class NeueEinladung(Einladung):
    code: str                           # secrets.token_urlsafe(18), 24 Zeichen; nur in dieser Antwort
class EinladungVorschau(BaseModel):
    von_anzeigename: str; ablauf: datetime
class FreundeUebersicht(BaseModel):
    ich: dict                           # {"kennung": str, "anzeigename": str}
    freunde: list[Freund]               # nach Anzeigename sortiert (de)
    einladungen: list[Einladung]        # eigene offene
    grenzen: dict                       # {"einladungen": 10, "freunde": 50}
```

### 4.6 Wallbox (`wallbox.py`, B2) und Kontingent, OAuth (B3)

```python
class WallboxEinstellungen(BaseModel):
    modus: str                          # "sonne" | "sonne_netz" | "sofort" | "zeitplan" (von Hand geprüft, 6.4)
    min_leistung_kw: float | None       # nur sonne_netz
    max_leistung_kw: float
    zeitplan_beginn: str | None         # "HH:MM", Viertelstunden, nur zeitplan; Beginn > Ende = über Mitternacht
    zeitplan_ende: str | None
    ziel_kwh: int | None                # optional, 1–100: Laden endet nach dieser Energie
class WallboxStatus(BaseModel):
    anlage_id: str
    unterstuetzt: bool
    hinweis: str | None                 # Text 7.5, nur wenn nicht unterstützt
    demo: bool                          # Demo-Hinweis zeigen
    zustand: Literal["laedt", "bereit", "unbekannt"]
    leistung_kw: float | None           # jetzt, 1 Nachkommastelle
    energie_heute_kwh: float | None     # 1 Nachkommastelle
    sonnenanteil_heute_prozent: int | None   # None ohne Ladung heute (unter 0,05 kWh)
    nennleistung_kw: float | None       # Demo 11.0
    mindestleistung_kw: float | None    # Demo 1.4 (einphasig mit Phasenumschaltung)
    einstellungen: WallboxEinstellungen | None
    kontingent: KontingentStand | None  # Steuerbefehle des Eigentümers heute
    zeitpunkt: datetime
class WallboxAntwort(BaseModel):
    geaendert: bool; status: WallboxStatus

# energie/huawei/kontingent.py (B3)
class KontingentStand(BaseModel):
    art: Literal["basis", "steuerung"]
    grenze: int; reserve: int; verbraucht: int
    rest: int                           # max(grenze − reserve − verbraucht, 0): was die App ohne Vorrang noch darf
    neu_ab: datetime                    # Beginn des nächsten UTC-Tages, in Europe/Vienna
# energie/huawei/oauth.py (B3)
class Verbindung(BaseModel):
    verfuegbar: bool                    # OAuth eingerichtet (HUAWEI_OAUTH_CLIENT_ID gesetzt); Demo: False
    verbunden: bool
    seit: date | None
    basis: KontingentStand | None; steuerung: KontingentStand | None
```

## 5 Rechenregeln

### 5.1 Stufen (`stufen.py`, B1)

1. **Schwellen** wie [K 2.0]: Unabhängigkeit 30/40/55/70/85 %, Direktnutzung 35/50/60/70/80 %, Winter
   15/25/35/50/65 %, Gemeinschaft Teilnahme/15/30/50/70 %, Lebensleistung 1/3/6/10/20 Sonnenjahre, Solar laden
   30/40/55/70/85 %. Die Formeln stehen in [K 2.1–2.6]. Gerechnet wird mit Summen, nie mit Mitteln aus
   Tagesprozenten. Die Stufe folgt dem genauen Wert.
2. **Zeiträume:** laufend = 365 Tage bis gestern; Kalenderjahr (Abschluss ab 2. Jänner, Gemeinschaft erst mit
   endgültigem Dezember); Winter-Saison 1.11. bis Ende Februar, Schlüssel `2025-26`, Text „Winter 2025/26“,
   Abschluss ab 1. März; Lebensleistung seit der Inbetriebnahme.
3. **Genug Daten:** final ab 330 Tagen mit Tagesbilanz in 365 Tagen (Winter: 100 von 120). Mit 30 bis 329 Tagen gibt
   es Wert und Stufe mit `vorlaeufig=True` („Vorläufig seit {Monat}: {x} %. Endgültig ab {Monat Jahr}.“). Unter 30
   Tagen gibt es keinen Wert („Noch zu wenige Daten. Die Stufe erscheint ab {Monat Jahr}.“).
4. **Was die Übersicht zeigt:** Unabhängigkeit, Direktnutzung, Solar laden: laufend. Winter: die letzte
   abgeschlossene Saison, in der Saison mit `zustand_text` „Saison 2026/27 läuft, Stand 20. Dezember: 46,1 %.“,
   sonst „Nächste Saison ab 1. November.“. Gemeinschaft: die letzten 12 endgültigen Monate. Lebensleistung: gesamt.
5. **Anzeige** [K 2.0 Nr. 7]: eine Nachkommastelle. Zwei, wenn die Rundung die Schwelle zeigt, obwohl sie knapp
   verfehlt ist („49,96 %“). `abstand` = Schwelle minus angezeigter Wert, mindestens 0,1 (bei zwei Stellen 0,01).
   Zahlen wie `_zahl()`/`_kurz()` in `einblicke.py`.
6. **Direktnutzung, Rückfall** für `speicher_laden_kwh`: Anlage ohne Speicher (`speicher_kwh` None oder 0) → 0.
   Mit Speicher und None → der Tag zählt nicht. Ein Tag mit speicher_laden > pv − einspeisung + 0,01 (Laden aus dem
   Netz) zählt ebenfalls nicht [K 2.2]. Die Datenregel 3 gilt für die zählenden Tage.
7. **Gemeinschaft** nur für Anlagen in `GEA_ZUORDNUNG` mit Daten. G = Σ `im_haus_genutzt_kwh` / Σ `abgegeben_kwh`
   über endgültige Monate. Bronze ab dem ersten endgültigen Monat mit geteilten kWh (Datum = letzter Tag dieses
   Monats). Silber und höher erst nach 12 endgültigen Monaten, davor `stufe="bronze"` und „Zwischenstand nach {n}
   Monaten: {x} %. Silber und höher nach 12 Monaten.“. Ohne Zuordnung: keine Stufe, „Noch nicht dabei. Bronze ab dem
   ersten Monat mit geteiltem Strom.“. Ist der letzte Monat noch nicht endgültig: „{Monat} noch vorläufig.“.
8. **Lebensleistung** = Σ pv seit Inbetriebnahme / `leistung_kwp` / 1000. Prognose: die Monatserträge der letzten 12
   Monate fortschreiben, bis die Schwelle erreicht ist; Jahreszeit nach Monat (Dez–Feb Winter, Mär–Mai Frühjahr,
   Jun–Aug Sommer, Sep–Nov Herbst). `zusatz_text` „{x} MWh erzeugt, {y} t CO₂ vermieden“ (CO₂ nur mit
   konfiguriertem Faktor).
9. **Solar laden** nur bei `hat_wallbox` und mindestens 30 Tagen mit `wallbox_kwh`: SL = Σ `wallbox_sonne_kwh` /
   Σ `wallbox_kwh` × 100. Unter 10 kWh Ladung im Zeitraum kein Wert („Noch zu wenige Ladungen für eine Stufe.“).
10. **Speicher-Beitrag** (Unabhängigkeit, mit Speicher): Σ `speicher_entladen_kwh` / Σ verbrauch × 100, ganze Zahl:
    „Ihr Speicher hat in den letzten 12 Monaten rund {x} Prozentpunkte beigetragen.“.
11. **Skala:** Abschnitt 0 = unter Bronze [0; s1), k = 1–4 [s_k; s_k+1), 5 = Diamant [s5; max] mit max = 100 % bzw.
    40 Sonnenjahre. `skala_position` = Abschnitt + linearer Anteil darin (62,6 % → 3 + 7,6/15 = 3,51). Ist die Stufe
    durch eine Regel gedeckelt (Gemeinschaft unter 12 Monaten), höchstens `stufe_nummer` + 0,99.
12. **Höchste Stufe und Chronik:** Der laufende Wert wird für jeden Tag im geladenen Zeitraum (höchstens 24 Monate,
    wie `REKORD_MONATE`) mit Präfixsummen gerechnet, nur an finalen Tagen. `hoechste` und `hoechste_seit` gelten,
    wenn ein früherer Tag höher lag („Laufend Silber. Höchste Stufe: Gold, Juni 2026.“). Neue `Abzeichen` mit
    `erreicht=True` und `fortschritt=1.0`, immer hinter den 8 bestehenden:
    `stufe_<kategorie>_<stufe>` (Icon `stern`, Datum = erster Tag; Titel „Gold in Unabhängigkeit“; Text „Laufender
    Wert erstmals mindestens {Schwelle}.“; Gemeinschaft Bronze: Titel „Gemeinschaft: erster Monat mit geteiltem
    Strom“; Lebensleistung: „Lebensleistung Silber: drei Sonnenjahre“) und `abschluss_<kategorie>_<zeitraum>` (Icon
    `krone`, Datum = Abschlusstag; Titel „Jahresabschluss 2026: Unabhängigkeit Gold“ bzw. „Winter 2025/26:
    Silber“; Text „Ergebnis: {wert_text}.“). Für den Winter gibt es nur Abschlüsse, ohne Stufe keinen Eintrag.
13. **Hebel** nach [K 4.2]. Sie erscheinen nur, wenn die Untergrenze eine höhere Stufe erreicht (dann `stufe`) oder
    den Wert um mindestens 5 Prozentpunkte hebt (dann `stufe=None`, Text „… wären geschätzt {a} bis {b} % möglich
    gewesen.“). Ausnahme: Hebel ohne Zahl. Erst Verhalten, dann höchstens ein Produkt (größter Stufensprung, bei
    Gleichstand größter Zuwachs). Es gibt diese Hebel:
    - Direktnutzung, `verhalten`: Geschirrspüler einmal je Woche mittags, 1 kWh (Umweltbundesamt: moderne Geräte
      unter 1 kWh je Spülgang; erst 1,7 kWh ohne Quelle) je Woche mit mindestens einem Tag mit einspeisung ≥ 1 kWh; Δ = kWh / Σ möglich × 100. Text [K 6.5] „Verhaltenstipp“.
    - Unabhängigkeit und Winter, `speicher` (nur ohne Speicher): Rechnung wie `speicher_potenzial()` auf den Tagen
      des Zeitraums, Mehrnutzung × 0,8 bis 1,0 als Spanne; Texte und Annahmen [K 6.5]; `aktion="beratung"`.
    - Direktnutzung, `smartassistant` (nur `hat_smartassistant` False, keine GEA): Heizstab nach 5.4 als neue Last,
      direkt_d + R_d, möglich_d = min(pv_d; verbrauch_d + R_d) [K 2.2]; `aktion="beratung"`.
    - Gemeinschaft, `nachbarstrom` (nicht dabei, Einspeisung ≥ 1000 kWh in 12 Monaten, `NACHBARSTROM_URL` gesetzt):
      ohne Zahl, `produkt=True`, `aktion="nachbarstrom"`.
    - Solar laden, `verhalten` ohne Zahl: „Laden mit Sonnenstrom hebt Ihren Anteil. Den Lademodus stellen Sie unter
      Wallbox ein.“, `aktion="wallbox"`.
    `stufen_schaetzung` im Rückblick = der größte Produkt-Stufensprung des Jahres als Satz [K 6.5]. Die Speicher-Karte
    bekommt `stufen_zeile` aus demselben Speicher-Hebel der Unabhängigkeit.

### 5.2 Vergleich (`vergleich.py`, B1)

1. **Band:** `BAENDER = (1, 2, 5, 10, 15, 20, 25, 30, 40)`. Die Quantil-Tabelle hat P1…P99 aufsteigend. F(v) ist der
   linear interpolierte Rang in % (unter P1 → 0,5, ab P99 → 99,5), r = 100 − F(v). Band = kleinstes p mit p ≥ r und
   p·N ≥ 300 (mindestens 3 Anlagen im Band). Bei 40 < r ≤ 50 → `obere_haelfte`. Bei r > 50 → `text=None` und
   `median_text` (Median auf 5 gerundet). Nie Rang, nie Werte anderer, nie Gruppen unter 20.
2. **Gruppen:** Unabhängigkeit und Winter: `[mit_speicher|ohne_speicher, alle]`. Direktnutzung und Solar laden:
   `[alle]`. Ist eine Gruppe kleiner als 20, entfällt sie. Hat auch `alle` unter 20, bleibt `vergleich` leer, mit
   „Für einen Vergleich sind noch zu wenige ähnliche Anlagen dabei.“. Lebensleistung: kein Band, ohne Hinweis.
   Gemeinschaft: erst ab 20 Erzeugern, in dieser Runde leer mit demselben Hinweis. GEA-Anlagen: leer mit „Für
   Mehrparteienhäuser gibt es noch keinen Vergleich.“.
3. **Tabellen** `<DATEN_ORDNER>/vergleich.json` (Betrieb) bzw. `energie/demo_flotte.json` (Demo):
   `{"version": 1, "beispieldaten": bool, "stand": "YYYY-MM-DD", "tabellen": {"<kategorie>|<zeitraum>|<gruppe>":
   {"n": 129, "p": [99 Werte], "median": 58.4}}, "gemeinsam": {"jahr": 2026, "haushalte": 300, "pv_mwh": 2712.4}}`.
   Gesucht wird erst mit dem genauen Zeitraum (`laufend`, `2026`, `2025-26`), dann `*`. Für das laufende Jahr gilt im
   Rückblick die Tabelle `laufend`. In der Demo ist `stand` der letzte Montag bis heute.
4. **Wochenlauf** (nur Huawei): im Lebenszyklus montags 03:00 Europe/Vienna; zusätzlich von Hand mit
   `python -m energie.vergleich`. Er rechnet aus `DatenquelleMitCache` für alle Anlagen, die nicht ausgeschlossen
   sind (`einstellungen.vergleich_ausgeschlossen`), mindestens 330 Tage Daten haben, nicht in `GEA_ZUORDNUNG`
   stehen und nicht `demo-*` heißen. Gespeichert werden nur Tabellen und `gemeinsam`; die Datei wird atomar
   geschrieben (temporäre Datei, dann umbenennen). Keine Einzelwerte im Speicher oder im Protokoll, nur Anzahlen.
5. **Widerspruch:** Eine Anlage fehlt ab dem nächsten Lauf, wenn ein Kunde mit ausdrücklichem Zugriff auf sie
   (nicht `"*"`) `vergleich=False` hat. Wer widerspricht, sieht sofort keine Bänder mehr (6.3).
6. **Demo-Flotte:** `werkzeuge/demo_flotte.py` portiert `/tmp/runde4/werkzeug/flotte.py` mit den Annahmen aus [K 3.6]
   und festem Startwert `"fixpv-flotte-2025"`. Es schreibt `energie/demo_flotte.json` mit Zeitraum `*`, gekennzeichnet
   als Beispieldaten (höchstens 200 KB, Laufzeit rund 40 s, nicht in den Tests). Die erwartete Anzeige steht in
   [K 3.6] und in 9.1.
7. **Story** [K 5.6]: `vergleich_band` = das kleinste `band_prozent` ≤ 30 über alle Kategorien des Jahres und beide
   Gruppen (bei Gleichstand erst die ähnliche Gruppe, dann die Reihenfolge von `KategorieSchluessel`). Gibt es keins,
   ist es None und die Folie zeigt `vergleich_gemeinsam` (None, wenn die Tabelle kein `gemeinsam` hat).

### 5.3 GEA (`gea.py`, B1)

1. **Quelle:** `class GeaQuelle(Protocol): async def jahr(self, schluessel: str, jahr: int) -> GeaRoh | None`.
   `GeaRoh` ist das Schema aus Punkt 2 mit `extra="ignore"`; unbekannte Felder fallen weg. Umsetzungen: `GeaDemo`
   (Punkt 9), `GeaDatei(ordner)` liest `gea-<schluessel>-<jahr>.json`, `GeaHttp(url, token)` ruft
   `GET {GEA_URL}/api/v1/gea/{schluessel}/jahr/{jahr}` mit `Authorization: Bearer {GEA_TOKEN}` (nur https, 10 s
   Zeitlimit; 404 → None). Zwischenspeicher im Arbeitsspeicher: laufendes Jahr 24 h, Vorjahre 7 Tage, Fehler 1 h.
   Jeder Fehler (Netz, Status, Schema) wird ohne Token protokolliert und gilt als „keine GEA-Daten“. `/einblicke`
   und `/jahr` antworten dann ohne `gea`, nie mit 5xx.
2. **Schema** (Plattform und Datei, Version 1):
   ```json
   {"version": 1, "schluessel": "gea-demo-sonnenhof", "name": "Haus Sonnenhof", "jahr": 2026,
    "aktiv_seit": "2025-04-01", "wohnungen": 6, "aufteilung": "dynamisch",
    "messkonzept": "huawei_hinter_allgemeinzaehler", "tarif_eur_kwh": 0.0,
    "datenstand": {"daten_bis": "2026-11-30", "werte_bis": "2026-12-18", "endgueltig_bis": "2026-11-30",
                   "quelle": "energiedatenreport", "eingelesen_am": "2026-12-19T06:10:00+01:00"},
    "summe": {"abgegeben_kwh": 14381.2, "im_haus_genutzt_kwh": 5236.0, "ins_netz_kwh": 9145.2,
              "verbrauch_wohnungen_kwh": 15890.4, "abgegeben_geschaetzt": false, "tage_mit_daten": 352},
    "monate": [{"monat": "2026-01", "abgegeben_kwh": 296.4, "im_haus_genutzt_kwh": 231.0, "ins_netz_kwh": 65.4,
                "verbrauch_wohnungen_kwh": 1712.9, "abgegeben_geschaetzt": false, "tage_mit_daten": 31,
                "vollstaendig": true}]}
   ```
   Pflicht sind `version`, `name`, `jahr`, `aktiv_seit`, `wohnungen` (≥ 1), `datenstand` und `monate`. Standards:
   `aufteilung` dynamisch, `messkonzept` unbekannt, `tarif_eur_kwh` 0.0 (Gratis-Abgabe). `genutzt_prozent` und
   `deckung_prozent` rechnet die App selbst. Ein Monat mit im_haus > abgegeben fällt weg (Warnung). Weicht abgegeben −
   im_haus − ins_netz um mehr als 1 % ab, gibt es nur eine Warnung. Weicht `summe` mehr als 1 % von Σ `monate` ab, gilt
   Σ `monate`. Ein Monat ist endgültig, wenn `daten_bis` ≥ Monatsende ist und heute ≥ Monatsende + 17 Tage.
3. **Zuordnung:** Nur Anlagen in `GEA_ZUORDNUNG` haben eine GEA. Ungültiges JSON → Start mit Fehlermeldung.
4. **Schutzregeln** [G 5], in `gea.py` erzwungen, gleich welche Quelle: nur Summen. Bei weniger als 3 Wohnungen
   `verbrauch_wohnungen_kwh` und `deckung_prozent` = None. Nie EDA-Gemeinschafts-ID, Zählpunkte, Namen oder Werte
   einzelner Wohnungen. Keine Datenbank für GEA-Daten. GEA-Zahlen nie ins Teilbild (F1), nie an Freunde (B2), nie
   ins Protokoll.
5. **Vorteil** (B1 in `einblicke.py`, für `vorteil_heute/monat/jahr_eur` und `Jahresrueckblick.vorteil_eur`): bei
   `huawei_hinter_allgemeinzaehler` mit Daten gilt je Tag d im Monat m:
   q_m = im_haus_m / abgegeben_m. Monate ohne Daten seit `aktiv_seit` nehmen das q des letzten Monats mit Daten,
   vor `aktiv_seit` ist q = 0. Dann ist
   vorteil_d = eigenverbrauch_d · p_B + einspeisung_d · ((1 − q) · p_E + q · tarif). An `annahmen.hinweis` kommt
   der Satz „Strom für die Wohnungen im Haus zählt mit dem GEA-Preis von {x} Cent je kWh.“. Bei anderem
   Messkonzept oder ohne Daten bleibt die Rechnung, mit dem Satz „Der Vorteil ist ohne die Gemeinschaftliche
   Erzeugungsanlage gerechnet.“.
6. **Fakten** je Jahr (Texte 7.4): F1 (nur `aufteilung` dynamisch) und F9 immer; F5 und F7 nur bis 2026; F6 bis 2026,
   ab 2027 stattdessen F6a.
7. **Gemeinschaft-Stufe** aus denselben Monaten (5.1 Nr. 7).
8. **Fußzeile:** „Werte des Netzbetreibers, Daten bis {d. Monat Jahr}.“, dazu „ {Monat} vorläufig.“, wenn ein
   gezeigter Monat nicht endgültig ist.
9. **Demo** (`GeaDemo`, Schlüssel `gea-demo-sonnenhof`): aus den Tagesbilanzen von demo-3 ab `aktiv_seit`
   2025-04-01. Je Tag: abgegeben = einspeisung, r = `random.Random(f"demo-3|{datum}|gea")`,
   wohnungen_d = 6 · (6,2 + 2,2 · `_winteranteil(datum)`) · r.uniform(0,9; 1,1),
   im_haus_d = min(abgegeben · A[Monat] · r.uniform(0,9; 1,1); abgegeben; wohnungen_d), ins_netz = abgegeben − im_haus,
   mit A = (0,78; 0,66; 0,45; 0,33; 0,28; 0,26; 0,27; 0,30; 0,38; 0,52; 0,70; 0,80) für Jän bis Dez.
   Datenstand am Tag T: `daten_bis` = Ende des Vormonats, wenn T.day ≥ 17, sonst Ende des Monats davor;
   `werte_bis` = T − 3 Tage; `endgueltig_bis` = `daten_bis`; `quelle` demo; `eingelesen_am` T 06:10. Name „Haus
   Sonnenhof“, 6 Wohnungen, dynamisch, hinter dem Allgemeinzähler, Tarif 0.

### 5.4 SmartAssistant (`smartassistant.py`, B1)

| Fall | Karte |
|---|---|
| `hat_smartassistant` True | `vorhanden`: [SA 5.4] Zeilen 1 und 3 (Zeile 1 in der Fassung „… steuert die eingebundenen Geräte nach Sonne und Strompreis.“) |
| `hat_smartassistant` None | keine Karte |
| GEA-Anlage, oder weniger als 330 Tage Daten, oder Untergrenze unter 300 kWh | `ohne_zahl`: [SA 5.2] |
| sonst | `heizstab`: [SA 5.1] mit Spanne, `zeilen_waermepumpe` = [SA 5.2] mit der Zeile für die Wärmepumpe |

Heizstab nach [SA 4.2]/[SA 4.6]: Boiler 200 l, 55 → 70 °C (Q_Band 3,49 kWh), 2 Personen (W = 5 kWh), 3 kW. Die
Untergrenze ist ein/aus mit Halbsinus und T_d = 0,6 × Tageslänge (Breite der Anlage, sonst 47,3°), die Obergrenze ist
geregelt. Gerechnet wird mit der Einspeisung der letzten 365 Tage; ein vorhandener Speicher steckt schon darin.
Beides wird auf 10 kWh gerundet. Euro = gerundete kWh × (Bezugspreis − Einspeisevergütung), auf 10 € gerundet. Es
gibt keine E-Auto-Zeile (die einzige Anlage mit Ladewerten hat schon einen SmartAssistant). Die Förderzeile kommt nur
mit allen drei Werten aus 2, als „{Text} Quelle: {Quelle}.“. Bei Angebote aus entfällt die Karte, außer `vorhanden`.

### 5.5 Wallbox (`wallbox.py`, B2)

```python
class WallboxSteuerung(Protocol):
    async def status(self, anlage: Anlage, eigentuemer: str) -> WallboxStatus
    def befehle(self, alt: WallboxEinstellungen, neu: WallboxEinstellungen) -> int   # Steuerbefehle für die Änderung
    async def anwenden(self, anlage: Anlage, neu: WallboxEinstellungen) -> None
```

- **Auswahl:** `DATENQUELLE=demo` → `DemoWallbox`, `huawei` → `HuaweiWallbox`. Ohne `hat_ladestation` → 404.
- **DemoWallbox:** Einstellungen im Arbeitsspeicher je (Anlage, Wiener Datum). Standard: `sofort`, 11,0 kW, sonst
  null. `befehle` = 1, wenn sich etwas ändert, sonst 0. `leistung_kw` = `wallbox_kw` aus `quelle.live()`.
  Energie und Sonnenanteil aus `quelle.tag(heute).bilanz` (`wallbox_kwh`, `wallbox_sonne_kwh`); fehlen sie, aus den
  Punkten (`wallbox_kw`, `netz_bezug_kw`, 5 min). `zustand` = `laedt` bei Leistung > 0, sonst `bereit`; `demo=True`.
- **HuaweiWallbox:** `unterstuetzt=False`, `hinweis` (7.5), Werte, Einstellungen und Kontingent None; `anwenden`
  wirft `NichtUnterstuetzt` → 409. Grundlage: Huawei-Auskunft vom 17.12.2026 (Wallbox nicht in der API) und
  [H26 8.10].
- **Ablauf PUT:** prüfen und normalisieren (6.4); gleich wie bisher → 200 mit `geaendert=false`, zählt nicht.
  n = `befehle()`. `kontingent().verbrauchen(benutzer, "steuerung", n)` wirft bei Erschöpfung
  `TagesgrenzeErreicht` → 429. Dann `anwenden()`; scheitert sie, bevor der Befehl hinaus ging, wird mit `erstatten()`
  zurückgebucht → 503. Ein `asyncio.Lock` je Anlage. Eigentümer = angemeldeter `benutzer` (Annahme: ein Kunde ist
  ein Huawei-Eigentümer).

### 5.6 Huawei OAuth und Kontingent (B3)

**`kontingent.py`:**
```python
class TagesgrenzeErreicht(Exception): stand: KontingentStand
class Kontingent:
    def __init__(self, db: Datenbank | None = None, *, jetzt: Callable[[], datetime] | None = None)  # Standard config.jetzt
    def stand(self, eigentuemer: str, art: str) -> KontingentStand
    def verbrauchen(self, eigentuemer: str, art: str, anzahl: int = 1, *, vorrang: bool = False) -> KontingentStand
    def erstatten(self, eigentuemer: str, art: str, anzahl: int = 1) -> KontingentStand
def kontingent() -> Kontingent
def kapazitaet_api_konto(anlagen: int, geraete: dict[int, int] | None = None, live_minuten: int = 5,
                         alte_regel: bool = False) -> list[Zeile]
def kapazitaet_oauth(live_minuten: int = 5, geraetetypen: int = 2, verlauf_je_tag: int = 2) -> list[Zeile]
```
- `verbrauchen` ist atomar (eine Transaktion, ein bedingtes UPDATE). Ohne Vorrang darf es bis `grenze − reserve`,
  mit Vorrang bis `grenze`. Sonst wirft es `TagesgrenzeErreicht` und zählt nichts. Die Zähler liegen dauerhaft in
  SQLite (Neustart verliert nichts).
- Vorrang haben: Steuerung = Sicherheitsbefehle (zum Beispiel Speicher zurück auf Eigenverbrauch); Basis =
  Abrufe für einen wartenden Kunden. Ohne Vorrang: Hintergrund (Vorwärmen, Wochenlauf) und Wallbox-Änderungen.
- Kapazität: Grenzen nur aus `drossel.Abrufgrenzen` (keine doppelten Zahlen). Je Schnittstelle eine `Zeile`
  (Schnittstelle, Fenster, Grenze, Bedarf bei den Intervallen, Auslastung in %, passt ja/nein, höchstens Anlagen).
  OAuth: Aufrufe je Eigentümer und Tag gegen 1000 (Beispiel: Live alle 5 min mit 2 Gerätetypen ergibt
  288 · 3 = 864).
- `python -m energie.huawei.kontingent [--anlagen N] [--geraete TYP=ANZAHL …] [--live-minuten M] [--alte-regel]`
  gibt aus: (1) Zähler von heute je Eigentümer und Art aus SQLite, (2) die Kapazitätstabellen. Deutsch, ohne Tokens.

**`oauth.py`** (Ablauf nach [H26 3.1.2]; Parameter nach OAuth 2.0, Abweichungen mit `# ANNAHME` kennzeichnen):
- `autorisierungs_adresse(benutzer)`: Der Zustand ist `secrets.token_urlsafe(32)`, gespeichert als SHA-256 mit
  benutzer und 10 Minuten Gültigkeit. Die Adresse enthält `response_type=code`, `client_id`, `redirect_uri` und
  `state`.
- `rueckruf(benutzer, code, zustand)`: Der Zustand gilt nur einmal, nur für denselben benutzer und nur unverfallen.
  Der Code wird gegen Tokens getauscht (POST an die Token-Adresse, httpx, 10 s). Gespeichert werden
  Zugangs-Token (60 min), Erneuerungs-Token und Ablauf.
- `async zugangstoken(benutzer) -> str`: Erneuert nur, wenn das Token abgelaufen ist oder in weniger als 300 s
  abläuft. Ein `asyncio.Lock` je benutzer, weil eine Erneuerung das alte Token ungültig macht [H26 3.1.2]. Neue
  Tokens werden gespeichert, bevor die Sperre freigegeben wird. Ein abgelehntes Erneuerungs-Token löscht die
  Verbindung (`NichtVerbunden`).
- `status(benutzer) -> Verbindung`, `trennen(benutzer)` (löscht lokal; einen Widerruf bei Huawei gibt es in dieser
  Runde nicht).
- **Verschlüsselung:** AES-GCM (`cryptography`) mit `TOKEN_SCHLUESSEL`, 12 Byte Nonce je Wert, AAD =
  `"{benutzer}|zugang"` bzw. `"{benutzer}|erneuerung"`. Gespeichert wird Nonce + Geheimtext.
  `einstellungen_pruefen()`: Ist eine Client-ID gesetzt, aber der Schlüssel fehlt, ist ungültig oder die Adressen
  sind nicht https → `RuntimeError` beim Start.
- **Nie** Tokens, Codes oder Zustände protokollieren, zurückgeben oder in Ausnahmetexte schreiben (`repr` ohne
  Geheimnis). Echte Huawei-Aufrufe gibt es nur mit respx-Mocks; es gibt keine Zugangsdaten.

## 6 API

### 6.1 Übersicht

Alle Endpunkte liegen unter `/api` und brauchen eine Anmeldung (sonst 401 „Bitte melden Sie sich an.“). Antworten
sind `no-store` und tragen die Sicherheitsheader. POST, PUT und DELETE durchlaufen die bestehende
Sec-Fetch-Site-Regel (fremde Seite → 403 „Anfrage von einer fremden Seite abgelehnt.“), Körper höchstens 16 KiB, nur
`application/json`. Fachliche Fehler kommen als `{"detail": "<deutscher Satz>"}`. Pydantic-422 behalten ihr
Listenformat; die Frontends zeigen dann „Bitte prüfen Sie Ihre Eingaben.“. Bremsen pro Kunde (`bremse.py`, 429 mit
`Retry-After`).

| # | Methode und Pfad | Rolle | Erfolg | Fehler | Bremse | Klick-Demo |
|---|---|---|---|---|---|---|
| 1 | GET `/api/anlagen` | B1 | Liste mit 2 neuen Feldern, demo-3 | wie bisher | – | aufgenommen |
| 2 | GET `/api/anlagen/{id}/einblicke` | B1 | `Einblicke` + `stufen`, `smartassistant`, `gea`, je Kunde gefiltert | wie bisher | – | aufgenommen |
| 3 | GET `/api/anlagen/{id}/jahr?jahr=` | B1 | `Jahresrueckblick` + 6 Felder, je Kunde gefiltert | wie bisher | – | aufgenommen |
| 4 | GET `/api/einstellungen` | B2 | `Einstellungen` | – | – | aufgenommen |
| 5 | PUT `/api/einstellungen` | B2 | 200 `Einstellungen` | 422, 429 | 60/h | simuliert |
| 6 | GET `/api/freunde` | B2 | `FreundeUebersicht` | 403 (`"*"`) | – | aufgenommen |
| 7 | POST `/api/freunde/einladungen` | B2 | 201 `NeueEinladung` | 403, 409, 429 | 20/Tag | simuliert |
| 8 | DELETE `/api/freunde/einladungen/{id}` | B2 | 204 | 404 | – | simuliert |
| 9 | POST `/api/freunde/einladung/pruefen` `{"code"}` | B2 | 200 `EinladungVorschau` | 403, 404, 422, 429 | 20/h, ein Zähler mit Nr. 10 | simuliert: 404 |
| 10 | POST `/api/freunde/einladung/annehmen` `{"code"}` | B2 | 200 `Freund` | 403, 404, 409, 422, 429 | 20/h, ein Zähler mit Nr. 9 | simuliert: 404 |
| 11 | DELETE `/api/freunde/{kennung}` | B2 | 204 | 404 | – | simuliert |
| 12 | GET `/api/anlagen/{id}/wallbox` | B2 | `WallboxStatus` | 404, 503 | – | aufgenommen (Zeitleiste) |
| 13 | PUT `/api/anlagen/{id}/wallbox/einstellungen` | B2 | 200 `WallboxAntwort` | 404, 409, 422, 429, 503 | Kontingent | simuliert |
| 14 | GET `/api/huawei/verbindung` | B3 | `Verbindung` | – | – | aufgenommen |
| 15 | POST `/api/huawei/verbindung/start` | B3 | 200 `{"adresse": "https://…"}` | 409, 429 | 10/h | simuliert: 409 |
| 16 | GET `/api/huawei/verbindung/rueckruf?code=&state=` | B3 | 303 auf `/#huawei/verbunden` | 303 auf `/#huawei/fehler` oder `/#huawei/abgebrochen` (Parameter `error`) | – | – |
| 17 | DELETE `/api/huawei/verbindung` | B3 | 204 | – | – | simuliert: 204 |

Nr. 16 ist eine Navigation von Huawei her. Das Cookie kommt mit (`SameSite=Lax`), der Endpunkt prüft die Anmeldung
selbst und leitet immer weiter, ohne JSON-Fehler und ohne Details. Nr. 12 und 13 prüfen die eigene Anlage wie
`EigeneAnlage` (fremd → 404 „Diese Anlage wurde nicht gefunden.“). B2 baut sich Abhängigkeiten für Quelle und eigene
Anlage in `wallbox.py` nach (`request.app.state.quelle`, `auth.angemeldeter_kunde`); kein Import aus `main.py`.
Ist `app.state.quelle` None (Tests ohne Lebenszyklus), legt die Abhängigkeit sie wie `main._quelle` an:
`DatenquelleMitCache(datenquelle_aus_config(), monate_je_tag=config.VERLAUF_MONATE_JE_TAG)`.

### 6.2 Regeln je Endpunkt

- **Einstellungen (5):** Alle fünf Felder sind Pflicht. `freunde_anlagen` nur aus eigenen Anlagen (`kunde.sieht`),
  Doppelte fallen weg; sind es alle eigenen, wird NULL gespeichert (neue Anlagen kommen dann von selbst dazu).
- **Einladung (7):** Höchstens 10 offene und 50 Freunde. Code, id und Ablauf wie in 4.5. In der Datenbank steht nur
  `sha256(code)`.
- **Prüfen und annehmen (9, 10):** Der Code muss `^[A-Za-z0-9_-]{24}$` erfüllen, sonst 404. Unbekannt, abgelaufen
  und verbraucht geben denselben 404-Text. Annehmen verbraucht den Code und legt die Freundschaft (a < b) in einer
  Transaktion an.
- **Freund entfernen (11):** Beide Seiten dürfen. Offene Einladungen bleiben.
- **Was Freunde sehen:** Für jede freigegebene Anlage eines Freundes (Schnitt mit `Kunde.anlagen` aus dem
  Kundenverzeichnis; fiktive Demo-Freunde ohne Abgleich) den gespeicherten `stufen_stand` ohne `gemeinschaft`;
  `wert_text` nur bei `freunde_werte`. Freundschaften mit Konten, die es nicht mehr gibt, fallen beim Lesen weg.
- **`freunde.stufen_merken(anlage_id: str, stufen: Stufen | None) -> None`** (B2, gerufen von B1 in Route 2 nach dem
  Rechnen, Fehler nur protokollieren): Ist die Anlage mit mindestens einem Freund geteilt und `stufen` nicht None,
  wird der Stand als JSON-Liste von `FreundStufe` mit `wert_text` gespeichert, nur bei Änderung. Bei `stufen=None`
  (Einblicke noch vorläufig) bleibt der alte Stand. Ist die Anlage mit niemandem mehr geteilt, wird er gelöscht.

### 6.3 Filter je Kunde (B1, in `main.py`, auf einer Kopie der zwischengespeicherten Antwort)

`einstellungen.lesen(kunde) -> Einstellungen` (B2). Bei `vergleich=False` werden in allen Kategorien `vergleich` = []
und `vergleich_hinweis` = None, dazu `vergleich_band` = None (`vergleich_gemeinsam` bleibt). Bei `angebote=False`
fallen Hebel mit `produkt=True` weg, dazu `stufen_schaetzung`, `speicher_potenzial.stufen_zeile` und
`smartassistant`, außer bei `art="vorhanden"`. Für den Wochenlauf liefert
`einstellungen.vergleich_ausgeschlossen(kunden: dict[str, Kunde]) -> set[str]` die Anlagen-IDs.

### 6.4 Prüfung der Wallbox-Einstellungen

`modus` muss einer der vier Werte sein. `max_leistung_kw` liegt zwischen `mindestleistung_kw` und `nennleistung_kw`,
gerundet auf 0,1. `sonne_netz` braucht `min_leistung_kw` zwischen der Mindestleistung und `max_leistung_kw`.
`zeitplan` braucht Beginn und Ende auf der Viertelstunde, nicht gleich. `ziel_kwh` ist null oder eine ganze Zahl von 1
bis 100. Felder, die zum Modus nicht passen, setzt der Server auf null (kein Fehler). Texte in 7.7.

### 6.5 Beispiele (für Testseiten der Frontends)

```jsonc
// 1 GET /api/anlagen (Ausschnitt)
[{"id":"demo-3","name":"Haus Sonnenhof, Götzis","ort":"Götzis","leistung_kwp":19.8,"speicher_kwh":15.0,
  "hat_wallbox":false,"inbetriebnahme":"2025-02-14","breitengrad":47.33,"laengengrad":9.63,
  "hat_smartassistant":false,"hat_ladestation":false}]
// 2 GET /api/anlagen/demo-2/einblicke (nur neue Felder, eine Kategorie gekürzt)
{"stufen":{"stand":"2026-12-20","kategorien":[{"schluessel":"direktnutzung","name":"Direktnutzung",
  "untertitel":"Verbrauch zur Sonnenzeit","erklaerung":"Wie viel Sonnenstrom Sie im Moment der Erzeugung genutzt haben, …",
  "zeitraum":"laufend","zeitraum_text":"Letzte 12 Monate","einheit":"%","wert":49.7,"wert_text":"49,7 %",
  "stufe":"bronze","stufe_nummer":1,"vorlaeufig":false,"naechste":"silber","abstand":0.3,
  "fortschritt_text":"Noch 0,3 Prozentpunkte bis Silber","zustand_text":null,"zusatz_text":null,
  "hoechste":null,"hoechste_seit":null,"skala":[35,50,60,70,80],"skala_position":1.98,
  "vergleich":[{"gruppe":"alle","text":"Top 40 % aller Anlagen","band_prozent":40,"obere_haelfte":false,
    "median_text":null,"gruppe_gerundet":300,"stand":"2026-12-21","erklaerung":"Verglichen mit rund 300 FIX-PV-Anlagen, …"}],
  "vergleich_hinweis":null,
  "hebel":[{"art":"verhalten","produkt":false,"text":"Starten Sie den Geschirrspüler an sonnigen Tagen mittags. Einmal pro Woche bringt das etwa 1,7 Prozentpunkte, geschätzt.",
     "von":51.4,"bis":51.4,"stufe":"silber","annahmen":"…","aktion":null,"beratung_text":null},
    {"art":"smartassistant","produkt":true,"text":"Mit Huawei SmartAssistant und Heizstab im Boiler wäre 2026 Silber erreichbar gewesen, geschätzt.",
     "von":58.3,"bis":65.9,"stufe":"silber","annahmen":"Geschätzt aus Ihren Tageswerten der letzten 12 Monate: Boiler 200 Liter, …",
     "aktion":"beratung","beratung_text":"Ich interessiere mich für den Huawei SmartAssistant mit Heizstab. …"}],
  "verlauf":[{"zeitraum":"2025","zeitraum_text":"2025","stufe":"bronze","wert_text":"47,9 %"}]}]},
 "smartassistant":{"art":"heizstab","titel":"Überschuss für Warmwasser nutzen",
  "zeilen":["In den letzten 12 Monaten haben Sie 5 360 kWh Sonnenstrom ins Netz eingespeist.",
            "Mit dem Huawei SmartAssistant und einem Heizstab im Boiler könnten Sie davon geschätzt 710 bis 1 060 kWh pro Jahr für Warmwasser nutzen.",
            "Ihre Anlage erzeugt dadurch nicht mehr Strom, Sie nutzen aber mehr davon selbst."],
  "zeilen_waermepumpe":["Der Huawei SmartAssistant steuert Speicher, Wallbox, Wärmepumpe oder Heizstab nach Sonne und Strompreis.",
            "Bei einer Wärmepumpe mit SG Ready kann er Überschuss gezielt für Heizung und Warmwasser einsetzen.",
            "Wir prüfen gern, was bei Ihrer Anlage möglich ist."],
  "von_kwh":710,"bis_kwh":1060,"eur_zeile":"Wird Ihr Warmwasser heute mit Strom erwärmt, sind das geschätzt 160 bis 230 € im Jahr.",
  "eur_hinweis":"Der Wert in Euro hängt davon ab, wie Ihr Warmwasser heute erwärmt wird.","foerderung":null,
  "annahmen":"Geschätzt aus Ihren Tageswerten der letzten 12 Monate: …","beratung_text":"…"},
 "gea":null}
// 3 GET /api/anlagen/demo-3/jahr?jahr=2026 (nur neue Felder, gekürzt)
{"stufen":[…],"stufen_hinweis":"Stand 20. Dezember. Der Jahreswert steht Anfang Jänner fest.","stufen_schaetzung":null,
 "vergleich_band":null,"vergleich_gemeinsam":{"kategorie":null,"gross":"2,7 GWh",
  "zeile":"Sonnenstrom gemeinsam mit rund 300 Haushalten im Jahr 2026","klein":"300 erfundene Anlagen, Stand 21. Dezember"},
 "gea":{"jahr":2026,"gea":{"name":"Haus Sonnenhof","aktiv_seit":"2025-04-01","wohnungen":6,"aufteilung":"dynamisch",
   "messkonzept":"huawei_hinter_allgemeinzaehler","rolle":"betreiber","datenstand":{"daten_bis":"2026-11-30",
   "werte_bis":"2026-12-18","endgueltig_bis":"2026-11-30","quelle":"demo","eingelesen_am":"2026-12-21T06:10:00+01:00",
   "hinweis":"Dezember noch vorläufig."}},
  "summe":{"von":"2026-01-01","bis":"2026-12-18","abgegeben_kwh":14381.2,"abgegeben_geschaetzt":false,
   "im_haus_genutzt_kwh":5236.0,"ins_netz_kwh":9145.2,"genutzt_prozent":36.4,"verbrauch_wohnungen_kwh":15890.4,
   "deckung_prozent":33.0,"tage_mit_daten":352,"vollstaendig":false},
  "monate":[…],"bester_monat":{"von":"2026-07-01","bis":"2026-07-31","im_haus_genutzt_kwh":571.3,"…":"…"},
  "fakten":[{"id":"F5","text":"Strom aus der Anlage im Haus fließt nur über die Hausleitungen, …",
   "quelle":"Koordinationsstelle für Energiegemeinschaften: Laufender Betrieb – GEA, Stand 02.10.2026",
   "url":"https://energiegemeinschaften.gv.at/laufender-betrieb-gea/"}],
  "fusszeile":"Werte des Netzbetreibers, Daten bis 30. November 2026. Dezember vorläufig."}}
// 4/5 GET bzw. PUT /api/einstellungen
{"anzeigename":"Familie Muster","vergleich":true,"angebote":true,"freunde_werte":false,
 "freunde_anlagen":["demo-1","demo-2","demo-3"]}
// 6 GET /api/freunde (gekürzt)
{"ich":{"kennung":"Qm7xK2pLw9aE","anzeigename":"Familie Muster"},
 "freunde":[{"kennung":"beispiel0001","anzeigename":"Familie Morgenrot","seit":"2026-03-16","werte_sichtbar":true,
   "fiktiv":true,"anlagen":[{"bezeichnung":"Anlage 1","stand":"2026-12-21","stufen":[
     {"kategorie":"unabhaengigkeit","name":"Unabhängigkeit","stufe":"platin","stufe_nummer":4,"vorlaeufig":false,
      "wert_text":"71,4 %"}]}]}],
 "einladungen":[{"id":"3f9c2a71b0de","erstellt":"2026-12-21T13:02:11+01:00","ablauf":"2026-12-28T13:02:11+01:00"}],
 "grenzen":{"einladungen":10,"freunde":50}}
// 7 POST /api/freunde/einladungen (ohne Körper) → 201
{"id":"3f9c2a71b0de","code":"x2Jf9QmZr8Lw0pT6vY4kNc1H","erstellt":"2026-12-21T13:02:11+01:00","ablauf":"2026-12-28T13:02:11+01:00"}
// 9 POST /api/freunde/einladung/pruefen {"code":"x2Jf9QmZr8Lw0pT6vY4kNc1H"} → 200
{"von_anzeigename":"Familie Muster","ablauf":"2026-12-28T13:02:11+01:00"}
// 10 annehmen → 200: ein Freund wie in 6; 8 und 11 → 204 ohne Körper
// 12 GET /api/anlagen/demo-1/wallbox
{"anlage_id":"demo-1","unterstuetzt":true,"hinweis":null,"demo":true,"zustand":"laedt","leistung_kw":11.0,
 "energie_heute_kwh":6.4,"sonnenanteil_heute_prozent":3,"nennleistung_kw":11.0,"mindestleistung_kw":1.4,
 "einstellungen":{"modus":"sofort","min_leistung_kw":null,"max_leistung_kw":11.0,"zeitplan_beginn":null,
  "zeitplan_ende":null,"ziel_kwh":null},
 "kontingent":{"art":"steuerung","grenze":100,"reserve":10,"verbraucht":0,"rest":90,"neu_ab":"2026-12-22T01:00:00+01:00"},
 "zeitpunkt":"2026-12-21T19:30:00+01:00"}
// 12 Huawei: {"anlage_id":"NE=1","unterstuetzt":false,"hinweis":"Huawei bietet …","demo":false,"zustand":"unbekannt",
//   "leistung_kw":null,"energie_heute_kwh":null,"sonnenanteil_heute_prozent":null,"nennleistung_kw":null,
//   "mindestleistung_kw":null,"einstellungen":null,"kontingent":null,"zeitpunkt":"…"}
// 13 PUT /api/anlagen/demo-1/wallbox/einstellungen
{"modus":"sonne_netz","min_leistung_kw":1.4,"max_leistung_kw":7.4,"zeitplan_beginn":null,"zeitplan_ende":null,"ziel_kwh":20}
// → 200 {"geaendert":true,"status":{… "einstellungen":{…}, "kontingent":{… "verbraucht":1,"rest":89 …}}}
// 14 GET /api/huawei/verbindung
{"verfuegbar":false,"verbunden":false,"seit":null,"basis":null,"steuerung":null}
// 15 POST /api/huawei/verbindung/start → 200
{"adresse":"https://oauth.example.invalid/authorize?response_type=code&client_id=…&redirect_uri=…&state=…"}
```

## 7 Texte (sachlich, ohne Ausrufezeichen, Sie-Form; „geschätzt“ einmal je Aussage)

### 7.1 Stufen und Vergleich (Server, B1)

Wörtlich aus [K 6.1] (Namen, Unterzeilen, „i“), [K 6.2] (Zustände), [K 6.3] (Fortschritt), [K 6.4] (Vergleich),
[K 6.5] (Hebel und Annahmen) und [K 6.6] (Chronik). B1 überträgt sie als Konstanten in `stufen.py` bzw.
`vergleich.py`. Ergänzungen:
- Gruppentexte: „aller Anlagen“, „der Anlagen mit Speicher“, „der Anlagen ohne Speicher“. Mediansatz: „Ähnliche
  Anlagen liegen meist um {m} %.“, für `alle` „FIX-PV-Anlagen liegen meist um {m} %.“.
- „i“ zum Vergleich: „Verglichen mit rund {N} FIX-PV-Anlagen{ mit Speicher| ohne Speicher}. Neu berechnet jeden
  Montag. Sie sehen nur Ihre eigene Einordnung, niemand sieht Ihre Werte. In den Einstellungen können Sie den
  Vergleich ausschalten.“. Demo zusätzlich: „In der Demo sind es 300 erfundene Anlagen.“.
- Story: `zeile` = „Ihre {Kategorie} im Vergleich mit {allen FIX-PV-Anlagen|FIX-PV-Anlagen mit Speicher|…}“,
  `klein` = „rund {N} Anlagen, Stand {d. Monat}“ (Demo: „300 erfundene Anlagen, Stand …“). Gemeinsam: `gross` =
  „{x} GWh“ (unter 1 GWh „{x} MWh“), `zeile` = „Sonnenstrom gemeinsam mit rund {N} Haushalten im Jahr {Jahr}“.

### 7.2 Freunde und Einstellungen (F2)

| Ort | Text |
|---|---|
| Kartentitel | Freunde |
| leer | Vergleichen Sie Ihre Stufen mit Freunden. Jede Seite sieht nur, was die andere freigibt. |
| Knöpfe | Freunde einladen · Einstellungen |
| Freund | „Befreundet seit {Monat Jahr}“ · Marke „Beispiel“ bei `fiktiv` · „Teilt nur Stufen, keine Werte.“ · „Stand {d. Monat}“ · ohne Stand: „Noch keine Stufen sichtbar.“ · mehr als 5: „Alle {n} anzeigen“ |
| Freundschaft beenden | Knopf „Freundschaft beenden“ → Dialog „Freundschaft mit {Name} beenden?“ / „Sie sehen dann gegenseitig keine Stufen mehr. Sie können jederzeit neu einladen.“ / „Beenden“ · „Abbrechen“ → „Freundschaft beendet.“ |
| Einladen | Titel „Freunde einladen“; „Mit diesem Link kann eine Person Ihre Einladung einmal annehmen. Er gilt 7 Tage. Annehmen können nur Kundinnen und Kunden von FIX PV mit Zugang zur App.“; „Link teilen“, ohne `navigator.share` ein schreibgeschütztes Feld mit „Link kopieren“ → „Link kopiert.“ (klappt das nicht, wird der Text markiert) |
| Teilen-Daten | title „Einladung zu FIX PV Energie“, text „{Anzeigename} lädt Sie ein, Stufen in der Energie-App von FIX PV zu vergleichen.“, url `location.origin + location.pathname + '#einladung/' + code` |
| offene Einladungen | „Offene Einladungen“; Zeile „Gültig bis {d. Monat}, {HH:MM} Uhr“; Knopf „Löschen“ (aria-label „Einladung vom {d. Monat} löschen“) |
| Annehmen | Titel „Einladung von {Anzeigename}“; „Wenn Sie annehmen, sehen Sie gegenseitig die Stufen der freigegebenen Anlagen. Was andere von Ihnen sehen, legen Sie in den Einstellungen fest. Standard: nur Stufen, keine Werte.“; „Annehmen“ · „Ablehnen“ → „Sie sind jetzt mit {Anzeigename} befreundet.“ |
| Einstellungen | Titel „Einstellungen“; „Anzeigename“ („So sehen Ihre Freunde Sie.“); „Anlagen für Freunde“; „Werte zeigen“ („Aus: Freunde sehen nur Ihre Stufen. An: auch Prozentwerte und Sonnenjahre.“); „Anonymer Vergleich“ („Ihre Werte fließen ohne Namen in den Vergleich mit anderen FIX-PV-Anlagen ein, und Sie sehen Ihre Einordnung. Niemand sieht Ihre Werte. Aus: Sie sehen keinen Vergleich und sind ab dem nächsten Montag nicht mehr dabei.“); „Hinweise auf Angebote von FIX PV“ („Zeigt bei den Stufen, welches Produkt Sie weiterbringen könnte. Tipps zum Verhalten bleiben.“); „Speichern“ · „Abbrechen“ → „Gespeichert.“ |
| Stufen-Detail | Abschnitte „Verlauf“, „Vergleich“ (Umschalter „Ähnliche Anlagen“ · „Alle Anlagen“), „Was Sie weiterbringt“, „So wird gerechnet“; Knöpfe „Beratung anfragen“, „Nachbarstrom ansehen“, „Zur Wallbox“, „Nicht mehr zeigen“ |
| Marke | aria-label „Stufe {Stufe}, {n} von 5“ bzw. „Noch keine Stufe“; vorläufig „{Stufe}, vorläufig“ |
| Screenreader je Zeile | [K 5.7], zum Beispiel „Unabhängigkeit: Gold, Stufe 3 von 5, 62,6 Prozent. Noch 7,4 Prozentpunkte bis Platin. Top 20 Prozent aller Anlagen.“ |
| Fehler ohne Text | „Bitte prüfen Sie Ihre Eingaben.“ bzw. „Das hat nicht geklappt. Bitte versuchen Sie es später noch einmal.“ |

### 7.3 SmartAssistant

Server: Kartentexte wörtlich aus [SA 5.1], [SA 5.2], [SA 5.4] und [SA 5.6] mit echten Zahlen. `beratung_text`:
„Ich interessiere mich für den Huawei SmartAssistant mit Heizstab. Laut Energie-App wären geschätzt {a} bis {b} kWh
im Jahr für Warmwasser nutzbar.“ (bei `vorhanden`: „Ich möchte weitere Geräte in meinen Huawei SmartAssistant
einbinden.“). F2: Augenbraue „Huawei SmartAssistant“, im „i“ zusätzlich „Der Huawei SmartAssistant (ehemals EMMA)
ist der Energiemanager von Huawei.“; Frage „Wie wird Ihr Warmwasser heute erwärmt?“ mit „Mit Strom“ · „Mit
Wärmepumpe“ · „Anders“ und „Ihre Antwort bleibt auf diesem Gerät.“; Knopf „Beratung anfragen“ (bei `vorhanden` mit
Unterzeile „Weitere Geräte einbinden“); „Nicht mehr zeigen“. Verboten: „höhere Erträge“, „mehr Ertrag“, „+10 %“,
„kostenlos“, „förderfähig“ [K 4.3].

### 7.4 GEA

Fakten (Server, B1), Text wörtlich aus [G 4.1]:

| id | gilt | Quelle (Text) | url |
|---|---|---|---|
| F1 | immer, wenn dynamisch | § 71 Abs. 4 ElWG; Koordinationsstelle für Energiegemeinschaften: Messung und Aufteilung | https://energiegemeinschaften.gv.at/messung-und-aufteilung/ |
| F5 | bis 2026 | Koordinationsstelle für Energiegemeinschaften: Laufender Betrieb – GEA, Stand 02.10.2026 | https://energiegemeinschaften.gv.at/laufender-betrieb-gea/ |
| F6 | bis 2026 | Koordinationsstelle: FAQs zum ElWG, 4.6, Stand 24.11.2026 | https://energiegemeinschaften.gv.at/faqs-zum-elwg/ |
| F6a | ab 2027 | Unternehmensserviceportal: Elektrizitätsabgabe | https://www.usp.gv.at/steuern-finanzen/weitere-steuern-und-abgaben/verbrauchsteuern_und_energieabgaben/elektrizitaetsabgabe.html |
| F7 | bis 2026 | Koordinationsstelle: FAQs zum ElWG, 4.6, Stand 24.11.2026 | https://energiegemeinschaften.gv.at/faqs-zum-elwg/ |
| F9 | immer | Koordinationsstelle: Datenaustausch und Verwaltung über die EDA Infrastruktur, Stand 19.10.2026 | https://energiegemeinschaften.gv.at/registrierung-in-der-eda-infrastruktur/ |

Karte (F2): Augenbraue „Gemeinsam im Haus“, Titel = `gea.name`, Held „{im_haus} kWh“ mit „Im Haus genutzt {Jahr}“,
Zeilen mit den Beschriftungen aus [G 4.2] („Von der Anlage abgegeben“, „Ins Netz eingespeist“, „Im Haus genutzt, in %
der Abgabe“, ab 3 Wohnungen „Bedarf der Wohnungen aus der Anlage gedeckt“), „{n} Wohnungen nehmen teil.“, aufklappbar
„Gut zu wissen“ mit den Fakten und „Quelle: {quelle}“ als Link, darunter die `fusszeile`. Folie (F1): Augenbraue
„Gemeinsam im Haus“, groß „{im_haus} kWh“, „Sonnenstrom gingen {Jahr} an {n} Wohnungen im Haus.“ (bei 1: „an 1
Wohnung“), „{genutzt_prozent} % der Abgabe blieben im Haus, {ins_netz} kWh gingen ins Netz.“, „Stärkster Monat:
{Monat} mit {kWh} kWh.“, mit Gemeinschaft-Stufe „Gemeinschaft: {Stufe}.“ samt Marke, Fußzeile = `fusszeile`.

### 7.5 Wallbox (F3, Hinweis vom Server)

| Ort | Text |
|---|---|
| Tab, Titel | Wallbox |
| Status | „Lädt“ / „Bereit“; „Ladeleistung“, „Heute geladen“, „Sonnenanteil heute“ (ohne Ladung „–“, für Screenreader „noch keine Ladung heute“); „i“: „Anteil der heutigen Ladung, der von Ihrer Anlage kam, direkt oder über den Speicher. Netzbezug zählt zuerst für das Auto.“ |
| Einstellungen | Titel „Laden“; Gruppe „Lademodus“: „Sonnenstrom“ („Lädt nur mit Überschuss Ihrer Anlage.“), „Sonne und Netz“ („Lädt mindestens mit der Mindestleistung, den Rest mit Sonnenstrom.“), „Sofort“ („Lädt sofort mit der Höchstleistung.“), „Zeitplan“ („Lädt im gewählten Zeitfenster.“); „Mindestleistung“, „Höchstleistung“, „Beginn“, „Ende“, „Ladeenergie begrenzen“ mit „Zielenergie“ („Das Laden endet, sobald so viel Energie geladen ist.“) |
| Kontingent | „Heute noch {n} Änderungen möglich.“ (1: „Heute noch 1 Änderung möglich.“; 0: „Heute sind keine Änderungen mehr möglich. Ab {H:MM} Uhr wieder.“); „i“: „Huawei erlaubt je Eigentümer {grenze} Steuerbefehle am Tag. {reserve} davon hält die App für Sicherheitsbefehle zurück. Jedes Übernehmen zählt als ein Befehl, egal wie viele Werte Sie ändern.“ |
| Knopf | „Übernehmen“ (gesperrt ohne Änderung); beim Senden „Wird übernommen …“ → „Übernommen.“; darunter „Alle Änderungen gehen als ein Befehl an die Wallbox.“ |
| Demo | „Demo: Die Einstellungen ändern die angezeigten Messwerte nicht.“ |
| nicht unterstützt | Titel „Einstellungen in der FusionSolar-App“; Text = `hinweis` vom Server: „Huawei bietet für Wallboxen derzeit keine Schnittstelle an, über die diese App Werte lesen oder Einstellungen ändern kann. Lademodus und Ladeleistung stellen Sie in der FusionSolar-App ein.“ |

### 7.6 FusionSolar-Verbindung (F3, in der Anlagen-Info, nur bei `verfuegbar`)

Zeile „FusionSolar-Zugang“: „Verbunden seit {d. Monat Jahr}“ / „Nicht verbunden“; Knöpfe „Mit FusionSolar
verbinden“ / „Verbindung trennen“; Erklärung „Für Steuerbefehle braucht die App Ihre Freigabe in FusionSolar. Huawei
erlaubt je Eigentümer 100 Steuerbefehle am Tag.“. Nach der Rückkehr: „FusionSolar ist verbunden.“ / „Die
Verbindung mit FusionSolar hat nicht geklappt. Bitte versuchen Sie es später noch einmal.“ / „Die Verbindung mit
FusionSolar wurde abgebrochen.“. Trennen: „Verbindung mit FusionSolar trennen?“ / „Die App löscht ihre
Zugangsschlüssel. Die Freigabe können Sie zusätzlich in der FusionSolar-App entziehen.“ / „Trennen“ · „Abbrechen“.

### 7.7 Fehlertexte des Servers

| Status | Text |
|---|---|
| 403 | Für dieses Konto gibt es keine Freunde. |
| 404 | Diese Einladung ist ungültig oder abgelaufen. · Diese Einladung gibt es nicht mehr. · Diese Freundschaft gibt es nicht mehr. · Diese Anlage hat keine Wallbox. |
| 409 | Sie haben bereits 10 offene Einladungen. Bitte löschen Sie zuerst eine. · Sie haben bereits 50 Freunde. · Diese Einladung kann nicht angenommen werden, weil schon 50 Freunde eingetragen sind. · Sie sind bereits befreundet. · Diese Wallbox lässt sich in der App nicht steuern. Einstellungen nehmen Sie in der FusionSolar-App vor. · Die Verbindung mit FusionSolar ist hier nicht eingerichtet. |
| 422 | Das ist Ihre eigene Einladung. · Der Anzeigename muss 2 bis 40 Zeichen lang sein. · Der Anzeigename darf nicht wie FIX PV aussehen. (aus der Sicherheitsprüfung) · Diese Anlage gehört nicht zu Ihrem Konto. · Bitte wählen Sie einen Lademodus. · Bitte wählen Sie eine Höchstleistung zwischen {min} und {max} kW. · Bitte wählen Sie eine Mindestleistung zwischen {min} kW und der Höchstleistung. · Bitte geben Sie Beginn und Ende im Viertelstundentakt an, zum Beispiel 22:00. · Beginn und Ende dürfen nicht gleich sein. · Bitte geben Sie eine Zielenergie zwischen 1 und 100 kWh an. |
| 429 | Zu viele Versuche. Bitte warten Sie einige Minuten. · Heute wurden schon viele Einladungen erstellt. Bitte versuchen Sie es morgen wieder. · Heute sind keine Änderungen mehr möglich. Ab {H:MM} Uhr wieder. |
| 503 | wie bisher: Die Anlagendaten sind gerade nicht abrufbar. Bitte versuchen Sie es später noch einmal. |

### 7.8 Änderungen aus der Textprüfung

Stand 21.12.2026. Diese Fassungen gelten vor den Texten oben, in 3, 5.1 Nr. 13, 5.3 Nr. 5 und im Beispiel 6.5.

| Ort | bisher | jetzt |
|---|---|---|
| Hebel Speicher, Unabhängigkeit (auch `stufen_schaetzung` der Story) | „Mit einem Speicher wäre {Jahr} {Stufe} erreichbar gewesen, geschätzt.“ | „Mit einem Speicher wäre {Jahr} {Stufe} in der Unabhängigkeit erreichbar gewesen, geschätzt.“ |
| Speicher-Karte, `stufen_zeile` | „Damit wäre {Jahr} {Stufe} erreichbar gewesen, geschätzt.“ | „Damit wäre {Jahr} {Stufe} in der Unabhängigkeit erreichbar gewesen, geschätzt.“ |
| Hebel SmartAssistant mit Stufe | „… wäre {Jahr} {Stufe} erreichbar gewesen, geschätzt.“ | „Mit Huawei SmartAssistant und Heizstab im Boiler wäre {Jahr} {Stufe} in der Direktnutzung erreichbar gewesen, geschätzt.“ |
| Annahmen Geschirrspüler | „… ein Lauf mit 1,7 kWh in jeder der {n} Wochen mit mindestens einem Tag, an dem so viel ins Netz ging. …“ | „… je Woche ein Lauf mit rund 1 kWh (moderne Geräte brauchen laut Umweltbundesamt weniger als 1 kWh je Spülgang), an einem sonnigen Tag in die Mittagszeit verschoben. Gezählt sind die {n} Wochen (bei 1: „Gezählt ist die eine Woche“) mit mindestens einem Tag, an dem mindestens 1 kWh ins Netz ging. Das sind {kWh} kWh mehr direkt genutzter Sonnenstrom.“ (1 kWh statt 1,7 kWh nach der Textprüfung, Quelle Umweltbundesamt, Stand 17.04.2026) |
| Hebel Solar laden | „… Den Lademodus stellen Sie unter Wallbox ein.“ (stimmt nicht für Huawei-Wallboxen) | „Laden mit Sonnenstrom hebt Ihren Anteil. Unter Wallbox sehen Sie, wo Sie den Lademodus einstellen.“ |
| Laufend gesunken, unter Bronze | „Laufend keine Stufe. …“ | „Laufend unter Bronze. Höchste Stufe: {Stufe}, {Monat Jahr}.“ |
| Lebensleistung, „So wird gerechnet“ | „Die Zeit vor {Monat Jahr} ist … geschätzt.“ | „Der Ertrag vor {Monat Jahr} ist aus denselben Kalendertagen späterer Jahre geschätzt.“ |
| Annahmen mit GEA | „… GEA-Preis von {x} Cent je kWh.“ | „… GEA-Preis von {x} ct je kWh.“ (wie „30 ct Bezugspreis“ im selben Absatz) |
| Story, Folie Vergleich mit Band | Augenbraue „Im Vergleich“ | „Anonymer Vergleich“ (wie der Schalter in den Einstellungen) |
| Blatt Einstellungen | Augenbraue „Freunde und Vergleich“ | „Stufen und Freunde“ (das Blatt enthält auch die Hinweise auf Angebote) |
| E-Mail SmartAssistant | Betreff „Beratung Huawei SmartAssistant – {Anlage}“ | „SmartAssistant-Beratung – {Anlage}“ (wie „Speicher-Beratung“); nach „Guten Tag,“ beginnt der vorbefüllte Text klein („ich interessiere mich …“) |
| Ansage nach „Nicht mehr zeigen“ | „Ausgeblendet.“ | „Für 12 Monate ausgeblendet.“ |
| Umschalter im Stufen-Detail | aria-label „Vergleich mit“ | „Vergleichsgruppe“ |
| Story-Intro, Bildschirmleser | „Grafik „Sonnenjahr“: …“ | „Grafik zum Solarjahr: …“ (Sonnenjahr ist die Einheit der Lebensleistung) |

Fakten 2027: F6a ist belegt (USP Regelsatz 1,5 ct/kWh; BMF-Pressemeldung vom 15.11.2026: Senkung läuft Ende 2026
aus; Parlamentskorrespondenz Nr. 1226 vom 11.12.2026), am 21.12.2026 ohne Verlängerung. F6a erscheint mit den ersten
GEA-Daten 2027, also ab Anfang Jänner; vorher erneut prüfen (11 Offene Punkte, „Für die Juristin“ Nr. 4). F5 und
F7 bleiben 2027 weg.

## 8 Gestaltung (DESIGN.md gilt; Prüfung bei 320, 360, 390, 430 px, 150 % und 200 % Schrift, hell und dunkel)

### 8.1 Schnittstellen der Frontend-Module

```js
// static/js/stufenmarke.js (F2; F1 importiert es für DOM-Folien)
export function stufenMarke(stufe, nummer, { vorlaeufig = false, gross = false } = {}) → SVGElement  // role="img", aria-label 7.2
// static/js/freunde.js (F2)
export function zeichneFreunde(container, { api, anlagen }) → Promise<void>   // anlagen = /api/anlagen des Kunden
export function einladungOeffnen(code, { api }) → Promise<void>              // Dialog „Einladung von …“
// static/js/einblicke.js (F2): zeichneEinblicke(container, einblicke, { anlage, kontakt, api, anlagen }) wie bisher plus api, anlagen
// static/js/wallbox.js (F3)
export function zeigeWallbox(container, { api, anlage }) → { stoppen() }    // Abfrage alle 30 s, nur sichtbar
```

F3 übergibt in `app.js` `api` und `anlagen` an `zeichneEinblicke`. Die Route `#einladung/<code>` (Code
`^[A-Za-z0-9_-]{24}$`) merkt F3 in sessionStorage `fixpv.einladung`, ersetzt den Anker durch `#live` und ruft nach
Anmeldung und Start `einladungOeffnen`. `vergissMerker()` löscht auch diesen Schlüssel. `#huawei/<ergebnis>` zeigt
die Meldung aus 7.6 und dann `#live`. Neue localStorage-Merker: `fixpv.stufe.<anlage>.<kategorie>` (zuletzt gesehene
Stufe, für den Lichtschweif), `fixpv.hebel.<anlage>.<art>` und `fixpv.angebot.smartassistant.<anlage>` (ausgeblendet
bis ISO-Datum, 12 Monate), `fixpv.warmwasser.<anlage>` (`strom` | `waermepumpe` | `anders`).

### 8.2 Stufen

- Token in `app.css` (F3): `--stufe-bronze`, `--stufe-silber`, `--stufe-gold`, `--stufe-platin`, `--stufe-diamant`.
  Hell in `:root` #8C5B3F, #5A6571, #80661C (wärmer als das erste #736A2C, gleicher Kontrast), #33404E, #0B110E. Dunkel unter `prefers-color-scheme: dark` #B8977A,
  #9EA8B3, #D9C894, #D6DEE6, #F3F8F6. Alle Kontraste sind in [K 5.2] geprüft: ≥ 4,5:1 auf `--bg`, `--flaeche` und
  `--flaeche-2`. Die Story-Bühne ist immer dunkel und nutzt die dunklen Werte (`--rb-stufe-*` in `rueckblick.css`,
  im Teilbild als Konstanten).
- Den Metallton tragen nur das Stufenwort, die leuchtenden Segmente, der Wertpunkt und die Diamant-Doppellinie. Nie
  Flächen, Verläufe, Glanz, Glühen oder `text-shadow`, nie in Energiediagrammen. Vorläufig: Wort in `--text-2`,
  Segmente in `--rand-stark`. `forced-colors`: Wort und Marke in `CanvasText`.
- **Marke:** 5 Segmente 8 × 2 px, Abstand 3 px (52 px breit), runde Enden. Erreichte Segmente im Stufenton, die
  übrigen in `--rand`. Diamant: alle fünf und eine Haarlinie (1 px) 2 px darunter über die ganze Breite. `gross`
  skaliert auf 12 × 3 px mit 5 px Abstand (Story). Die Marke steht immer neben dem Stufenwort.
- **Karte „Stufen“** (`.karte`, Augenbraue „Stufen“) mit einer Zeile je Kategorie, getrennt durch Haarlinien. Aufbau
  nach [K 5.4]: Kategorie 15/500 mit Stufenwort 15/600 und Marke rechts; Wert `--fs-28`/300 `tabular-nums` mit
  `vergleich[0].text` 13/500 `--text-2` rechts; Skala 2 px in `--rand` mit sechs gleichen Abschnitten, Teilstriche
  1 × 6 px `--rand-stark`, Wertpunkt 6 px im Stufenton bei `skala_position / 6`; darunter `fortschritt_text` und
  `zustand_text` 13/500 `--text-2`. Bei 320 px oder großer Schrift rutschen Stufenwort und Band unter die Zeile. Kein
  Ring, kein Zähler, keine Produktzeile in der Übersicht. Antippen öffnet das Detail als Blatt von unten (Muster der
  Meilensteine, Tastatur und Fokus wie dort).
- **Bewegung:** Steigt die Stufe gegenüber `fixpv.stufe.*`, fährt einmal ein Lichtschweif über Wort und Marke
  (640 ms, `--ease`). Beim ersten Besuch ohne Merker wird still gespeichert. Kein Hochzählen, kein Konfetti. Bei
  `prefers-reduced-motion` keine Bewegung.

### 8.3 Einblicke: Reihenfolge, Freunde, Karten (F2)

Reihenfolge: Vorteil · Feier · Kacheln · **Stufen** · **Freunde** · **GEA** · Speicher (mit `stufen_zeile` unter dem
Potenzial) · **SmartAssistant** · Meilensteine. Das Grün-Budget bleibt: der einzige gefüllte grüne Knopf der
Einblicke ist der auf der Speicher-Karte. Freunde, SmartAssistant, GEA und Hebel nutzen `.knopf-zweit`.
Freunde-Karte: Name 15/600 (eine Zeile mit Auslassung, voller Name im aria-label), „Befreundet seit …“ 13/500
`--text-2`. Je Anlage ein Raster aus Kategorie, Stufenwort und Marke (bei Werten zusätzlich der Wert), höchstens
5 Freunde sichtbar. Keine Bilder, keine Avatare, keine Rangfolge (Sortierung nach Name). Dialoge als `<dialog>` mit
Fokusfalle wie im Bestand. SmartAssistant-Karte: Spanne als Held `--fs-28`/300 mit dem Label „geschätzt“, die Frage
als drei Auswahlchips (48 px hoch). GEA-Karte ohne Knopf, „Gut zu wissen“ als `<details>`.

### 8.4 Story (F1)

Reihenfolge: intro · gesamt · tag · monat · autarkie · vorteil · co2 · **gea** (nur mit `gea`) · **stufen** (nur mit
`stufen`) · **vergleich** (mit `vergleich_band`, sonst `vergleich_gemeinsam`, ohne beide keine Folie) · danke.
- **stufen:** Augenbraue „Ihre Stufen {Jahr}“. Je Kategorie eine Zeile (17/500 Name, 17/600 Stufenwort, große Marke,
  Wert 22/300). Die Zeilen erscheinen nacheinander (320 ms Einblenden und 8 px Anstieg, 160 ms Abstand), danach ein
  Lichtschweif über die höchste Stufe. Unten höchstens `stufen_hinweis` und `stufen_schaetzung` (13/500, dritte
  Textstufe).
- **vergleich:** `gross` in `--fs-56`/300, darunter `zeile` und `klein`.
- **gea:** Texte 7.4, Zahl in `--fs-56`/300.
- Kein neues Glühen; der Jahresring bleibt das einzige.
- **Teilbild:** Auf der Danke-Folie gibt es den Schalter „Stufe im Bild zeigen“ (Standard aus, wird nicht gemerkt).
  Ist er an, kommt eine Zeile „{Stufe} in {Kategorie}“ mit Marke ins Bild, dazu „ · {gross}“, wenn `vergleich_band`
  dieselbe Kategorie hat. Gewählt wird die höchste Stufe ohne Gemeinschaft (bei Gleichstand in der Reihenfolge von
  `KategorieSchluessel`). Nie GEA, Gemeinschaft, Produkte oder Gruppengrößen.
  `zeichneTeilbild`, `teilen` und `kennzahlen` bleiben frei von Anlagendaten (`test_sicherheit_wow`).
- Für die Klick-Demo bleiben genau einmal im Text: `melde('Bild gespeichert.');` und `    const bild = new Image();`.

### 8.5 Wallbox-Tab und Navigation (F3)

- Der Tab „Wallbox“ (Icon `stecker`, eigene Linienzeichnung in `PFADE`) sitzt zwischen Monat und Meldungen. Er ist
  `hidden`, wenn `anlage.hat_ladestation !== true`; `#wallbox` ohne Ladestation führt auf `#live`.
  `ANSICHTEN`, `TITEL` und `TITEL_ID` (`wallbox-titel`) kommen dazu. `--tab-index` zählt nur sichtbare Tabs.
  `.tabs-innen` bekommt `grid-template-columns: repeat(var(--tab-anzahl, 4), 1fr)`, der Indikator
  `width: calc(100% / var(--tab-anzahl, 4))`. `app.js` setzt `--tab-anzahl` beim Anlagenwechsel; die Regel für
  kleine Breiten bleibt sinngemäß (`repeat(var(--tab-anzahl, 4), minmax(0, auto))`).
- Ansicht `#ansicht-wallbox` mit `h2#wallbox-titel`. Statuskarte: Ladeleistung `--fs-40`/300 `tabular-nums` in
  `--text`, ein kleiner Punkt in `--wallbox`, daneben Heute und Sonnenanteil als KPI-Leiste. Karte „Laden“: Modi als
  Radiogruppe (Karten, mindestens 48 px, 2 × 2 ab 360 px, einspaltig darunter); Zahlen als `<select>` in 0,1-kW-
  bzw. 1-kWh-Schritten oder Zahlenfeld; Zeitfelder `<input type="time" step="900">`. Darüber die Kontingentzeile,
  darunter „Übernehmen“ als einziger gefüllter grüner Knopf. **Keine Schieberegler, die beim Ziehen senden, kein
  Auto-Speichern.** Nicht übernommene Änderungen fallen beim Verlassen still weg.
- `index.html`: `freunde.css` und `wallbox.css` als Stylesheets nach `einblicke.css`; `modulepreload` für
  `stufenmarke.js`, `freunde.js`, `wallbox.js`; der Tab-Anker `<a class="tab" href="#wallbox" data-ansicht="wallbox"
  id="tab-wallbox" hidden>`. Die Zeilen mit `manifest.webmanifest` und `src="/static/app.js"` bleiben genau so (Klick-
  Demo). `app.js`: keine neuen `'/static/…'`-Literale; `RUECKBLICK_CSS`, `registriereServiceWorker()` und
  `istIosSafari()` bleiben unverändert (`demo_seite.app_js`).
- `sw.js`: `VERSION` auf `'fixpv-shell-v10'`, alle neuen js- und css-Dateien in `SHELL`.

### 8.6 Ruhige Live-Ansicht (Rückmeldung 22.12.2026)

Rückmeldung des Inhabers: Den SmartAssistant sah man nicht (er stand nach rund 4 000 px ganz unten), und die
Live-Ansicht war zu voll (390 × 844: demo-1 4 843 px, demo-2 5 807 px, demo-3 5 517 px). Dieser Abschnitt ersetzt
die Reihenfolge aus 8.3 und die Feed-Regeln für Stufen, Freunde, SmartAssistant und GEA aus 8.2 und 8.3. Texte (7.2
bis 7.4), Merker (8.1), Detailblatt der Stufen und Einladungsweg bleiben. Kein neuer Tab.

- **Reihenfolge:** Vorteil · Feier · **SmartAssistant** · Kacheln · **Stufen** (kurz) · **GEA** (kurz, nur mit
  `gea`) · Speicher (unverändert) · Meilensteine. Freunde stehen nicht mehr im Feed, nur im Blatt „Freunde“.
- **Kurze Karte:** Augenbraue, eine Aussage, höchstens zwei Knöpfe; bei 390 px höchstens etwa 200 px (GEA 220).
  Weiter-Knopf `.eb-weiter`: Text 15/600 in `--text`, Winkel in `--text-2`, 44 px Fläche über negative Ränder,
  Fokusring am Knopf. In Karten mit Auftakt (`.eb-auftakt`: SmartAssistant, GEA) steht er rechts neben der
  Augenbraue (unter 22,5 em unter dem Inhalt), im DOM zuletzt, und seine Fläche deckt die ganze Karte.
- **SmartAssistant ohne Gerät** (`heizstab`, `ohne_zahl`) als zweite Karte: Augenbraue „Huawei SmartAssistant“,
  `titel`, bei `heizstab` die Spanne als Held (`--fs-28`/300) mit „im Jahr, geschätzt“ (nach der Antwort „Mit
  Wärmepumpe“ stattdessen die erste Zeile), bei `ohne_zahl` die erste Zeile; Knopf „Mehr erfahren“ (nur hier ein
  Winkel in `--gruen-text`). Das Blatt (Titel = `titel`) enthält alles aus 7.3: Spanne mit „geschätzt“ und „i“
  (Annahmen), alle Zeilen, die Frage, Euro erst nach „Mit Strom“, Förderung, „Beratung anfragen“, „Nicht mehr
  zeigen“ (schließt Blatt und Karte, Fokus zur nächsten Karte) und den Satz zu EMMA als Fußnote statt im „i“.
  **Mit Gerät** (`vorhanden`): eine Zeile „Huawei SmartAssistant · Aktiv“ (Haken in `--gruen-text`, 56 px), das
  Blatt mit den zwei Zeilen vom Server und „Beratung anfragen“ mit „Weitere Geräte einbinden“.
- **Stufen kurz:** Augenbraue „Ihre Stufen · {zeitraum_text}“, darunter die stärkste Kategorie (höchste Stufe, bei
  Gleichstand endgültig vor vorläufig, dann die Reihenfolge vom Server; ohne Stufe die höchste `skala_position`) als
  Zeile mit Wort, Marke, Wert, `vergleich[0].text` und `fortschritt_text`, ohne Skala; Antippen öffnet das Detail.
  Knöpfe „Alle Stufen“ (Blatt bis 90 dvh mit allen Zeilen aus 8.2; eine Zeile öffnet das Detail darüber, Escape
  führt zur Zeile zurück) und „Freunde“ mit Anzahl bzw. „Freunde einladen“ ohne Freunde (Blatt mit Liste, Einladen,
  offenen Einladungen und Einstellungen). Ist die Freunde-Funktion nicht verfügbar, fehlt der Knopf.
- **GEA kurz:** Augenbraue „Gemeinsam im Haus“, Held „{im_haus} kWh“ mit „Im Haus genutzt {Jahr}“, `fusszeile`
  („Werte des Netzbetreibers, Daten bis …“), Knopf „Details“. Das Blatt (Titel = `gea.name`) hat Held, Zeilen,
  „{n} Wohnungen nehmen teil.“, „Gut zu wissen“ und die Fußzeile.
- **Blätter:** `blatt()` aus `freunde.js` (`<dialog>` mit `showModal`, Fokus auf „Schließen“, Escape schließt, Fokus
  zurück auf den Knopf im Feed, auch nach dem Neuzeichnen). Anlagenwechsel und Abmelden schließen alle Blätter
  sofort; das Blatt „Einladung von …“ bleibt. Neu in `freunde.js`: `freundeBlattOeffnen(ausloeser, { api,
  anlagen, beiEinstellungen })`, `freundeBeobachten(fn, { api })` (meldet `{ verfuegbar, anzahl }`, gibt
  `abmelden()` zurück), `freundeBlaetterSchliessen()`; `zeichneFreunde` kennt `imBlatt`. `einladungOeffnen` und
  `#einladung/<code>` bleiben, Einstellungen speichern weiter mit genau einem PUT.
- **Neue Wörter:** „Mehr erfahren“, „Details“, „Alle Stufen“, „Freunde“, „Aktiv“, „im Jahr, geschätzt“, „Ihre Stufen“
  („Freunde einladen“ aus 7.2).
- **Gemessen** (390 × 844, dunkel, 22.12.2026 vormittags): demo-1 2 288 px, demo-2 2 988 px, demo-3 2 709 px.
  `tests/test_einblicke_gemeinschaft_browser.py` prüft Reihenfolge, keine Freunde im Feed, den SmartAssistant als
  zweite Karte bei demo-2, Blätter mit Fokus zurück und die Höhe je Anlage (dort 21.12., 14:30: mit Tipp über dem
  Feed und bei demo-1 einer Kachel mehr).

## 9 Demo (deterministisch je Datum)

### 9.1 Anlagen (B1)

| | demo-1 Familie Muster, Rankweil | demo-2 Familie Beispiel, Feldkirch | demo-3 **Haus Sonnenhof, Götzis** (neu) |
|---|---|---|---|
| Ausstattung | 9,9 kWp, Speicher 10, Wallbox, SmartAssistant | 7,2 kWp, ohne Speicher | 19,8 kWp, Speicher 15, Süd 20°, Wechselrichter 17 kW, 47,33/9,63, seit 2025-02-14, 6 Wohnungen in der GEA (aktiv seit 2025-04-01), Kunde ist Betreiber |
| neue Felder | `hat_smartassistant` True, `hat_ladestation` True | False, False | False, False |
| Erwartung am 21.12.2026 | U 62,6 % Gold („Noch 7,4 …bis Platin“), Vergleich [Obere Hälfte der Anlagen mit Speicher, Top 20 % aller Anlagen]; D 38,9 % Bronze, keine Vergleichszeile, Median im Detail; Winter 2025/26 42,9 % Gold, Obere Hälfte; Lebensleistung 1,8 Sonnenjahre, Bronze, „voraussichtlich im Frühjahr 2028“; Solar laden 1,5 %, keine Stufe, Hebel „Zur Wallbox“; Gemeinschaft nicht dabei; SmartAssistant `vorhanden`; Story-Band „Top 20 %“ (Unabhängigkeit) | U 38,9 % Bronze, Top 30 % der Anlagen ohne Speicher, Speicher-Hebel Gold (66 bis 72 %), `stufen_zeile`; D 49,7 % Bronze, Top 40 %, Hebel Geschirrspüler → Silber und SmartAssistant 58,3 bis 65,9 % → Silber; Winter 21,5 % Bronze, Top 40 %, Speicher-Hebel Gold; Lebensleistung 2,2, „im Herbst 2027“; SmartAssistant `heizstab` 710 bis 1 060 kWh, 160 bis 230 € | Allgemeinstrom etwa 3 500 kWh im Jahr (`_haushalt_3`: Grundlast 0,30 kW + 0,10 kW × Winteranteil, Stiegenhauslicht 18–22 Uhr bis 0,3 kW, 0–3 Waschgänge 8–20 Uhr wie bei demo-1); GEA „Daten bis 30. November 2026“, Dezember vorläufig; Gemeinschaft erwartet Gold (etwa 35–40 %); kein Vergleich (Mehrparteienhaus); SmartAssistant `ohne_zahl`; Vorteil mit GEA-Korrektur |

Die Werte für demo-1 und demo-2 kommen aus [K 2] und [K 3.6]. Weicht ein berechneter Wert um mehr als 0,2
Prozentpunkte ab, meldet B1 das im Abschlussbericht und biegt keine Formel zurecht. Werte für demo-3 hält B1 als
Regressionswerte in den Tests fest. `PROFILE` bekommt `_PROFIL_3 = _Profil(ANLAGE_3, 47.33, 9.63, 20.0, 180.0,
0.87, 17.0, _haushalt_3, wetter_saat="demo-1", meldung_praefix="demo-3")`.

### 9.2 Flotte, Freunde, Wallbox

- **Flotte:** 300 erfundene Einfamilienhäuser nach 5.2 Nr. 6. `gemeinsam` aus derselben Simulation. Nie in den
  Tests neu rechnen.
- **Freunde** (B2, `freunde.demo_freunde_anlegen()`, idempotent, nur `DATENQUELLE=demo`; auch beim ersten Zugriff,
  ohne Lebenszyklus): `fiktiv=1`, Kennungen `beispiel0001` bis `beispiel0004`, `seit` = heute − 280/230/120/44 Tage,
  `stand` = heute. Ein entfernter Demo-Freund kommt nach einem Neustart zurück.

| Kennung, Anzeigename | Werte | Anlagen und Stufen (U · D · Winter · Lebensleistung) |
|---|---|---|
| beispiel0001 Familie Morgenrot | ja | Anlage 1: Platin 71,4 % · Silber 52,8 % · Gold 38,0 % · Silber 3,4 Sonnenjahre; Anlage 2: Gold 58,0 % · Silber 50,4 % · Silber 27,9 % · Bronze 1,1 |
| beispiel0002 Hof Sonnseite | nein | Gold · Bronze · Silber · Gold |
| beispiel0003 WG Lichtblick | nein | Bronze · Gold · Bronze (vorläufig) · Bronze |
| beispiel0004 Familie Abendrot | ja | Silber 45,2 % · Bronze 41,0 % · keine 12,3 % · Bronze 1,2 Sonnenjahre |

- **Wallbox:** Standard `sofort`, 11,0 kW, je Wiener Tag neu. Das Kontingent zählt wie im Betrieb in SQLite, für den
  Eigentümer `demo` (Benutzer des Demo-Kunden), Grenze 100, Reserve 10.

### 9.3 Klick-Demo (B2, erst wenn das Backend steht)

- `demo_seite.py`: neue Namen aus 2 in `_EINSTELLUNGEN`. `einstellen()` setzt `DATEN_ORDNER` auf einen temporären
  Ordner. In `fest` kommen `/api/einstellungen`, `/api/freunde` und `/api/huawei/verbindung`. Für Anlagen mit
  `hat_ladestation` kommt eine Zeitleiste `<id>/wallbox`, ohne 404 für die übrigen. In `texte` kommen die
  Fehlertexte aus 7.7 als gemessene Antworten (unter anderem `einladungUngueltig`, `einladungenVoll`,
  `anzeigename`, `wallbox…`). demo-3 kommt über `/api/anlagen` von selbst dazu (der Bau dauert länger).
- `demo-api.js`: vor `if (methode !== 'GET')` ein Zustand `sim` im Arbeitsspeicher, je Laden neu, gefüllt aus den
  Aufnahmen; GET `/api/einstellungen` und `/api/freunde` antworten aus `sim`. PUT `/api/einstellungen` prüft den
  Anzeigenamen und speichert. POST `/api/freunde/einladungen` legt
  eine Einladung mit zufälliger id und Code an (409 ab 10). DELETE auf Einladung oder Freund entfernt den Eintrag
  (204, sonst 404). POST `pruefen`/`annehmen` → 404 mit dem aufgenommenen Text. GET `/wallbox` nimmt die Zeitleiste,
  setzt aber `einstellungen` und `kontingent` aus `sim`. PUT `/wallbox/einstellungen` prüft wie 6.4, ist bei
  Gleichheit `geaendert:false`, zählt sonst eins hoch und antwortet bei `rest` 0 mit 429. POST
  `/api/huawei/verbindung/start` → 409, DELETE → 204. Die Regex der Anlagenpfade bekommt `wallbox`. `navigator.share`
  fehlt in der Demo, F2 zeigt dann das Link-Feld.
- `tests/test_demo_seite.py` bleibt grün und prüft zusätzlich, dass `demo-api.js` die neuen Pfade kennt.

## 10 Tests (jede Rolle; am Ende die ganze Suite grün)

| Rolle | Mindestens |
|---|---|
| B1 | Schwellen- und Formeltabellen je Kategorie mit erfundenen Tagesbilanzen; Rundung an der Schwelle (49,96), Abstand ≥ 0,1; Datenregel 330/100, vorläufig, zu wenige; Rückfall Direktnutzung (ohne Speicher, None, Netzladung); Winter in und außerhalb der Saison; Gemeinschaft (Bronze, 12-Monats-Deckel, vorläufig); Chronik-IDs und Daten; Hebel-Schwellen (Stufe oder 5 Punkte); Bandfunktion (r, p·N ≥ 300, 20er-Grenze, Median, obere Hälfte); Demo-Erwartungen 9.1 mit `feste_zeit` 2026-12-21; Filter je Kunde (Widerspruch, Angebote aus) über die API; GEA: Schema, Pflichtfelder, unbekannte Felder weg, unter 3 Wohnungen ohne Verbrauch, Endgültigkeit, Fakten 2026/2027, Datei- und HTTP-Quelle mit respx (Bearer-Header, 24 h Zwischenspeicher, Fehler → ohne `gea`, Token nicht im Protokoll), Vorteil-Korrektur; SmartAssistant: [SA 4.7] Beispieltage, demo-2-Spanne ± 10 kWh, Fälle aus 5.4; Huawei-Zuordnung 23070, 45577/45578, chargeCap/dischargeCap; `vertrag.py` mit allen neuen Feldern; alte Clients: bestehende Felder unverändert. |
| B2 | Datenbank im `tmp_path` (Rechte 0700/0600, Schema idempotent, lazy ohne Lebenszyklus); Einladung → prüfen → annehmen (Einmal-Code, 7 Tage mit `uhr`, eigene, schon befreundet, 10 offen, 50 Freunde beidseitig, gleicher 404-Text); entfernen von beiden Seiten; Einstellungen prüfen und speichern, Standardwerte, `VERGLEICH_STANDARD` aus; Freunde sehen nie Gemeinschaft, Werte nur mit Freigabe, nur freigegebene Anlagen; `stufen_merken` nur bei geteilten Anlagen; `"*"` → 403; CSRF 403 für jede POST/PUT/DELETE; 401 ohne Anmeldung; Bremsen 429 mit Retry-After; Code und Anzeigename nie im Protokoll (`caplog`), nur `code_hash` in der Datenbank; Wallbox: Status demo-1, 404 demo-2, alle 422-Texte, ein Befehl je Änderung, Gleichheit zählt nicht, Erschöpfung → 429, Huawei → `unterstuetzt` False und 409; Demo-Freunde idempotent; danach die Klick-Demo-Tests. |
| B3 | Adresse mit allen Parametern; Zustand einmalig, 10 min, an den benutzer gebunden; Rückruf-Tausch mit respx; Tokens in der Datenbank nicht im Klartext, vertauschte Zeilen (AAD) scheitern; Erneuerung nur bei Ablauf ≤ 300 s; 10 gleichzeitige `zugangstoken` → 1 Erneuerung; abgelehnte Erneuerung trennt; kein Token in Protokoll, Antwort oder `repr`; Startprüfung `TOKEN_SCHLUESSEL`; Redirects 303 für Erfolg, Fehler, Abbruch und ohne Anmeldung; Kontingent: je Eigentümer, Art und UTC-Tag, dauerhaft über neue Instanzen, Reserve und Vorrang, atomar unter Threads, `erstatten`; Kapazität gegen handgerechnete Werte aus `Abrufgrenzen` für 100, 250 und 1000 Anlagen; Rauchtest der Kommandozeile. |
| F1 | Browser (Playwright, Muster `test_frontend_browser.py`, eigener uvicorn im Demo-Modus mit `DATEN_ORDNER` im tmp): demo-3-Story hat die GEA-Folie mit „Werte des Netzbetreibers“; demo-1 hat Stufen und „Top 20 %“; demo-2 ohne GEA-Folie; reduzierte Bewegung ohne Animation; keine Konsolenfehler. Statisch: `zeichneTeilbild` nutzt kein `gea`. |
| F2 | Browser: Stufen-Karte (demo-1 mit 6, demo-2 mit 5 Zeilen), aria-label der Marke, Detail per Tastatur, Freunde mit 4 Beispiel-Freunden, Einladen mit Link-Feld ohne `share`, Einstellungen speichern (genau ein PUT), SmartAssistant demo-2 mit Frage und Merker, GEA-Karte demo-3, 320 px ohne waagrechtes Scrollen, keine Konsolenfehler. |
| F3 | Browser: Wallbox-Tab nur bei demo-1; `#wallbox` auf demo-2 → `#live`; Indikator mit 5 und 4 Tabs; mehrere Änderungen + Übernehmen = genau ein PUT, Kontingent −1; kein PUT ohne Übernehmen; `#einladung/<code>` vor und nach der Anmeldung; `test_qa_wow`, `test_sicherheit_wow` und `test_demo_seite` bleiben grün. |

Alle Browser-Tests tragen `pytestmark = pytest.mark.browser` und überspringen sauber ohne Playwright. Kein Test
erzeugt Dateien im Repo (auch `daten/` nicht) oder ruft fremde Adressen.

## 11 Offene Punkte

**Für Dominik**
1. Name der fünften Stufe: „Diamant“ oder „Iridium“ [K Anhang C 9]. Kalibrierung der Schwellen im Jänner 2028.
2. Standard für „Hinweise auf Angebote“ (hier an) und für die Stufe im Teilbild (hier aus).
3. Namen der Demo-Freunde und Eckdaten von demo-3 freigeben.
4. Nachbarstrom-Plattform: Endpunkt `GET /api/v1/gea/{schluessel}/jahr/{jahr}` nach 5.3 bauen, Token ausgeben,
   GEA-Preis je GEA (Pilot: 0) und freigegebene Anzeigenamen pflegen.
5. Huawei: App für OAuth registrieren (Client-ID, Secret, Rückruf-Adresse), Parameter und Token-Format nach
   [H26 3.1.2] bestätigen. Klären, auf welchen Tag (Zeitzone) sich die Zählung bezieht, ob sie je Eigentümer oder je
   App gilt, ob es einen Widerruf gibt und wann Wallbox-Steuerung kommt. Steuerung nur für Wohnanlagen.
6. CRM-Daten für später: Wärmepumpe, Servicevertrag, Warmwasser, Wechselrichtermodell (SmartAssistant-Eignung),
   Geräte am SmartAssistant.
7. Reserve von 10 Steuerbefehlen bestätigen.

**Für die Juristin**
1. Vergleich mit Standard an und Widerspruch (berechtigtes Interesse, Art. 6 Abs. 1 lit. f und Art. 21 DSGVO)
   statt Einwilligung wie in [K 3.1]; Verhältnis zu Vertrag 5.3 und 5.4a (Huawei, wie in `DATENSCHUTZ.md`) für
   Quantil-Tabellen und `stufen_stand`.
2. Freunde: Speicherung abgeleiteter Stufen, Löschfristen, Anzeigename als personenbezogenes Datum.
3. GEA-Anzeige als zusätzlicher Zweck im Auftragsverarbeitungsvertrag (Art. 28), Schwelle von 3 Wohnungen.
4. Faktentexte 2027 (F5, F6a, F7) Anfang Jänner 2027 erneut prüfen [G 4.1].
5. „Hinweise auf Angebote“ standardmäßig an (Werbung).
6. Speicherung der OAuth-Tokens. **DATENSCHUTZ.md** (B2) bekommt: SQLite-Datei mit Inhalt und Fristen,
   Freunde, Einstellungen, Widerspruch zum Vergleich (berechtigtes Interesse, Prüfung durch die Juristin offen),
   verschlüsselte Huawei-Tokens, Kontingent-Zähler, GEA-Anzeige; der Satz „keine Datenbank, keine Dateien auf dem
   Server“ wird ersetzt.
