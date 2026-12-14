# FIX PV Energie-App: Schnittstellenvertrag (verbindlich für alle Teammitglieder)

Ziel Phase 1: Kunden-App (PWA, mobil zuerst), die die Daten einer Huawei-Anlage zeigt.
Läuft jetzt mit **Beispieldaten** (`DATENQUELLE=demo`), später mit der FusionSolar
Northbound API (`DATENQUELLE=huawei`), ohne dass Frontend oder API sich ändern.

Sprache in UI, Code-Kommentaren und Bezeichnern der Fachlogik: Deutsch (wie im restlichen Repo).
Python 3.12+, FastAPI, keine weiteren schweren Abhängigkeiten. Frontend ohne Build-Schritt
(reines HTML/CSS/JS, keine CDN-Abhängigkeiten, alles lokal ausgeliefert).

## Ordner und Zuständigkeiten

```
energie-app/
  VERTRAG.md                 (Projektleitung)
  README.md                  (DevOps)
  requirements.txt           (DevOps)  fastapi, uvicorn, httpx
  requirements-dev.txt       (DevOps)  pytest, respx
  Dockerfile, .env.beispiel  (DevOps)
  energie/
    __init__.py
    config.py                (Backend)  Einstellungen aus Umgebungsvariablen
    modelle.py               (Backend)  Datenklassen unten, Pydantic
    datenquelle.py           (Backend)  Protokoll `Datenquelle` + Fabrik `datenquelle_aus_config()`
    cache.py                 (Backend)  Zwischenspeicher mit TTL je Abfrageart
    auth.py                  (Backend)  Kunden-Login (Demo: fester Demo-Kunde)
    main.py                  (Backend)  FastAPI-App, Endpunkte unten, liefert static/ aus
    demo.py                  (Huawei-Integration)  DemoDatenquelle
    huawei/
      __init__.py
      client.py              (Huawei-Integration)  HTTP-Client Northbound API
      datenquelle.py         (Huawei-Integration)  HuaweiDatenquelle (Mapping auf modelle.py)
      drossel.py             (Huawei-Integration)  Abrufbegrenzung
  static/                    (Frontend)
    index.html, app.css, app.js, manifest.webmanifest, sw.js, icons/, logo.png
  tests/                     (QA)
```

Jeder schreibt nur in seine Dateien. Fehlt etwas aus einer fremden Datei, nicht anfassen,
sondern im Abschlussbericht melden.

## Datenmodell (`energie/modelle.py`, Pydantic v2 BaseModel)

Einheiten: Leistung in kW, Energie in kWh, Prozent 0–100, Zeit als timezone-aware datetime (Europe/Vienna).
Vorzeichen: alle Leistungen positiv, Richtung steckt im Feldnamen.

```python
class Anlage(BaseModel):
    id: str                 # interne ID, Demo: "demo-1"
    name: str               # "Familie Muster, Rankweil"
    ort: str
    leistung_kwp: float
    speicher_kwh: float | None
    hat_wallbox: bool
    inbetriebnahme: date

class LiveWerte(BaseModel):
    zeitpunkt: datetime
    pv_kw: float
    haus_kw: float          # Hausverbrauch ohne Wallbox
    netz_bezug_kw: float
    netz_einspeisung_kw: float
    speicher_laden_kw: float
    speicher_entladen_kw: float
    speicher_soc: float | None
    wallbox_kw: float | None
    veraltet: bool          # True, wenn Werte älter als 15 min

class Zeitpunkt(BaseModel):   # ein 5-Minuten- oder Stundenwert
    zeit: datetime
    pv_kw: float
    haus_kw: float
    netz_bezug_kw: float
    netz_einspeisung_kw: float
    speicher_soc: float | None
    wallbox_kw: float | None = None   # ergänzt: sonst passt der Netzbezug beim Laden nicht zur Kurve

class Tagesbilanz(BaseModel):
    datum: date
    pv_kwh: float
    verbrauch_kwh: float      # Haus + Wallbox
    netz_bezug_kwh: float
    einspeisung_kwh: float
    eigenverbrauch_kwh: float # pv - einspeisung
    autarkie_prozent: float   # (verbrauch - bezug)/verbrauch*100
    eigenverbrauch_prozent: float  # eigenverbrauch/pv*100

class Tagesverlauf(BaseModel):
    datum: date
    punkte: list[Zeitpunkt]
    bilanz: Tagesbilanz

class Monatsverlauf(BaseModel):  # jahr, monat; tage = Tagesbilanz je Tag bis heute
    jahr: int
    monat: int
    tage: list[Tagesbilanz]
    summe: Tagesbilanz        # datum = 1. des Monats

class Meldung(BaseModel):
    id: str
    zeit: datetime
    stufe: Literal["info", "warnung", "stoerung"]
    titel: str
    text: str
    erledigt: bool
```

## Datenquelle (`energie/datenquelle.py`)

```python
class Datenquelle(Protocol):
    async def anlagen(self) -> list[Anlage]: ...
    async def live(self, anlage_id: str) -> LiveWerte: ...
    async def tag(self, anlage_id: str, datum: date) -> Tagesverlauf: ...
    async def monat(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf: ...
    async def meldungen(self, anlage_id: str) -> list[Meldung]: ...
```
Unbekannte anlage_id → `KeyError`. Fabrik: `datenquelle_aus_config()` liefert
`DemoDatenquelle()` oder `HuaweiDatenquelle(...)` je nach `config.DATENQUELLE`.

## HTTP-API (`energie/main.py`), alles JSON, Präfix `/api`

| Methode | Pfad | Antwort |
|---|---|---|
| GET | /api/anlagen | list[Anlage] (nur die des eingeloggten Kunden) |
| GET | /api/anlagen/{id}/live | LiveWerte |
| GET | /api/anlagen/{id}/tag?datum=YYYY-MM-DD (Standard heute) | Tagesverlauf |
| GET | /api/anlagen/{id}/monat?jahr=&monat= (Standard aktuell) | Monatsverlauf |
| GET | /api/anlagen/{id}/meldungen | list[Meldung] |
| GET | /api/kontakt | {firma, telefon, email, web} aus config |
| GET | /api/gesundheit | {"status":"ok","datenquelle":"demo"} |
| POST | /api/login | JSON {benutzer, passwort} → {benutzer, name}, setzt HttpOnly-Cookie |
| GET | /api/ich | {benutzer, name} |
| POST | /api/logout | {"status":"abgemeldet"} |

401 ohne Anmeldung. 404 bei fremder/unbekannter Anlage. Datum oder Monat in der Zukunft → 422.
503, wenn die Datenquelle (Huawei) gerade nicht liefert.
`/` liefert `static/index.html`, `/static/...` die Dateien.

## Cache-Zeiten (wegen Huawei-Abrufgrenzen; nie direkt pro App-Aufruf zu Huawei)

live 5 min, tag (heute) 15 min, tag (vergangen) 24 h, monat 1 h, meldungen 10 min, anlagen 24 h.

## Marke

Grün #57B33E, Logo `static/logo.png` (oben rechts bzw. im Kopf), Schrift: System-Schrift.
Kundentexte kurz, Du- oder Sie? → **Sie**. Keine Huawei-Logos.
