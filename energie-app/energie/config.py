"""Einstellungen der Energie-App. Alles über Umgebungsvariablen änderbar, nichts Geheimes im Code.

Die übrigen Module lesen die Werte zur Laufzeit als `config.NAME`, Tests können sie
deshalb mit monkeypatch ändern.
"""
import json
import math
import os
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _schalter(name: str, standard: bool) -> bool:
    wert = os.environ.get(name, "").strip().lower()
    if not wert:
        return standard
    return wert not in ("0", "false", "nein", "aus", "no", "off")


def _betrag(name: str, standard: float, hoechstens: float) -> float:
    """Zahl zwischen 0 und `hoechstens` (Dezimalpunkt oder -komma); leer: `standard`.
    Ungültige Werte verhindern den Start, statt still falsche Euro-Beträge zu zeigen."""
    text = os.environ.get(name, "").strip()
    if not text:
        return standard
    try:
        wert = float(text.replace(",", "."))
    except ValueError:
        raise RuntimeError(f"{name} muss eine Zahl sein, z. B. 0.30 (ist {text!r}).") from None
    if not (math.isfinite(wert) and 0 <= wert <= hoechstens):
        raise RuntimeError(f"{name} muss zwischen 0 und {hoechstens} liegen (ist {text!r}).")
    return wert


def _anzahl(name: str, standard: int, mindestens: int, hoechstens: int) -> int:
    """Ganze Zahl zwischen `mindestens` und `hoechstens`; leer: `standard`. Ungültig verhindert den Start."""
    text = os.environ.get(name, "").strip()
    if not text:
        return standard
    try:
        wert = int(text)
    except ValueError:
        raise RuntimeError(f"{name} muss eine ganze Zahl sein (ist {text!r}).") from None
    if not mindestens <= wert <= hoechstens:
        raise RuntimeError(f"{name} muss zwischen {mindestens} und {hoechstens} liegen (ist {text!r}).")
    return wert


def _https_adresse(name: str) -> str | None:
    """Link für die App (landet als href im Browser): leer → None, sonst nur https://."""
    text = os.environ.get(name, "").strip()
    if not text:
        return None
    teile = urlsplit(text)
    if teile.scheme != "https" or not teile.hostname or teile.username or teile.password:
        # Sicherheit (Gemeinschaft): Mit Zugangsdaten oder Abfrage (etwa ?token=…) den Wert nicht zeigen, die
        # Meldung landet im Startprotokoll.
        gezeigt = "" if teile.username or teile.password or teile.query else f" (ist {text!r})"
        raise RuntimeError(f"{name} muss eine https://-Adresse ohne Zugangsdaten sein{gezeigt}.")
    return text


def _auswahl(name: str, erlaubt: tuple[str, ...], standard: str) -> str:
    """Einer der erlaubten Werte (Groß-/Kleinschreibung egal); leer: `standard`. Ungültig verhindert den Start."""
    text = os.environ.get(name, "").strip().lower()
    if not text:
        return standard
    if text not in erlaubt:
        raise RuntimeError(f"{name} muss einer dieser Werte sein: {', '.join(erlaubt)} (ist {text!r}).")
    return text


def _zuordnung(name: str) -> dict[str, str]:
    """JSON-Objekt {"<anlagen_id>": "<schluessel>"} mit Texten; leer: {}. Ungültig verhindert den Start."""
    text = os.environ.get(name, "").strip()
    if not text:
        return {}
    try:
        daten = json.loads(text)
    except ValueError:
        raise RuntimeError(f"{name} ist kein gültiges JSON.") from None
    if not isinstance(daten, dict) or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in daten.items()):
        raise RuntimeError(f'{name} muss ein JSON-Objekt {{"<anlagen_id>": "<schlüssel>"}} mit Texten sein.')
    return {k.strip(): v.strip() for k, v in daten.items()}


def _datum(name: str) -> date | None:
    """ISO-Datum YYYY-MM-DD; leer: None. Ungültig verhindert den Start."""
    text = os.environ.get(name, "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise RuntimeError(f"{name} muss ein Datum im Format JJJJ-MM-TT sein (ist {text!r}).") from None


# Woher die Anlagendaten kommen: "demo" (Beispieldaten) oder "huawei" (FusionSolar Northbound API)
DATENQUELLE = os.environ.get("DATENQUELLE", "").strip().lower() or "demo"

HUAWEI_BASIS_URL = os.environ.get("HUAWEI_BASIS_URL", "").strip().rstrip("/") or "https://eu5.fusionsolar.huawei.com"
HUAWEI_BENUTZER = os.environ.get("HUAWEI_BENUTZER", "")
HUAWEI_PASSWORT = os.environ.get("HUAWEI_PASSWORT", "")
# Abrufgrenzen des API-Kontos: Neue Konten haben die "neue Regel" (Grenzen wachsen mit Anlagen- und
# Gerätezahl), ältere eventuell noch die alte mit festen Grenzen je Minute, u. a. Tagesverlauf nur
# einmal pro Minute (Huawei SmartPVMS 26.2.0 Northbound API Reference, Kapitel 4.2, 6.2, 8.2.2).
# Lehnt Huawei trotz Drossel mit failCode 407 ab: 1 setzen, dann hält die App beide Regeln ein.
HUAWEI_ALTE_ABRUFREGEL = _schalter("HUAWEI_ALTE_ABRUFREGEL", False)

# Schlüssel für die Sitzungs-Cookies. Leer: zufälliger Schlüssel je Prozess,
# dann gelten Anmeldungen nur bis zum nächsten Neustart. In Betrieb unbedingt setzen.
ENERGIE_SECRET = os.environ.get("ENERGIE_SECRET", "")
# Cookie nur über HTTPS senden. Lokal über http://<IP>:8000 (z. B. Test am Handy im WLAN) mit 0 abschalten.
COOKIE_SECURE = _schalter("COOKIE_SECURE", True)
SITZUNG_TAGE = int(os.environ.get("SITZUNG_TAGE", "30"))

# Kunden mit Zugang und ihre Anlagen (Prototyp, später aus dem CRM). JSON, z. B.
# {"mustermann": {"name": "Familie Mustermann", "passwort_hash": "pbkdf2_sha256:…", "anlagen": ["NE=123"]}}
# Hash erzeugen: python -m energie.auth.  "anlagen": ["*"] sieht alle Anlagen (nur für FIX PV intern).
# Der Demo-Zugang (demo/demo, Anlagen demo-1 und demo-2) kommt bei DATENQUELLE=demo automatisch dazu.
KUNDEN_JSON = os.environ.get("ENERGIE_KUNDEN", "")

KONTAKT = {
    "firma": os.environ.get("KONTAKT_FIRMA", "FIX PV GmbH"),
    "telefon": os.environ.get("KONTAKT_TELEFON", ""),
    "email": os.environ.get("KONTAKT_EMAIL", ""),
    "web": os.environ.get("KONTAKT_WEB", "fix-pv.com"),
}

# --- Einblicke und Jahresrückblick (energie/einblicke.py): alles Schätzungen, die Annahmen stehen
# in der App (Feld "annahmen"). Nichts davon wird als Tatsache dargestellt.

# Strompreise in Euro je kWh für den geschätzten Vorteil (eigenverbrauch × bezugspreis +
# einspeisung × vergütung). Die Standardwerte sind BEISPIELWERTE, kein Tarif eines bestimmten
# Lieferanten oder Kunden; die App schreibt dann "Beispielwerte" in annahmen.hinweis.
# Mit den echten Tarifen beide Variablen setzen.
BEZUGSPREIS_EUR_KWH = _betrag("BEZUGSPREIS_EUR_KWH", 0.30, 5.0)
EINSPEISEVERGUETUNG_EUR_KWH = _betrag("EINSPEISEVERGUETUNG_EUR_KWH", 0.08, 5.0)
PREISE_SIND_BEISPIELWERTE = not (os.environ.get("BEZUGSPREIS_EUR_KWH", "").strip()
                                 and os.environ.get("EINSPEISEVERGUETUNG_EUR_KWH", "").strip())

# CO2-Faktor in kg CO2-Äquivalent je kWh Netzstrom, für "vermiedenes CO2" = PV-Ertrag × Faktor.
# Standard nur mit belegter Quelle:
#   Umweltbundesamt (2025): Harmonisierte österreichische direkte und vorgelagerte THG-Emissions-
#   faktoren für relevante Energieträger & Technologien, Datenstand 2025, Report REP-0989, Wien,
#   Tabelle 4, Zeile "Stromaufbringung Österreich" (Inlandserzeugung und Importe, Netzverluste 6 %,
#   Energiebilanz 2023): direkt 123, vorgelagert 29, gesamt 152 g CO2-eq/kWh.
#   https://www.umweltbundesamt.at/fileadmin/site/publikationen/rep0989.pdf  (gelesen am 15.12.2026)
# Verwendet: die direkten 123 g. Photovoltaik hat keine direkten Emissionen, laut derselben Tabelle
# aber 40 g vorgelagerte (Herstellung); mit dem Gesamtwert 152 g wäre die Einsparung überschätzt
# (gesamt gegen gesamt: 152 − 40 = 112 g, also nahe an 123 g).
# Nicht verwendet: E-Control, Stromkennzeichnungsbericht 2023 (64 g/kWh für 2022), weil er nur die
# Herkunftsnachweise der Lieferanten abbildet, nicht die physikalische Erzeugung.
# CO2_KG_KWH leer setzen schaltet CO2 ab. Ein eigener Faktor gilt nur mit CO2_QUELLE (Kurzquelle
# mit Jahr); ohne Quelle zeigt die App kein CO2.
_CO2_TEXT = os.environ.get("CO2_KG_KWH")
_CO2_QUELLE_TEXT = os.environ.get("CO2_QUELLE", "").strip()
if _CO2_TEXT is None:   # Standard samt fester Quelle (CO2_QUELLE gilt nur für einen eigenen Faktor)
    CO2_KG_KWH: float | None = 0.123
    CO2_QUELLE: str | None = "Umweltbundesamt 2025"
elif not _CO2_TEXT.strip():
    CO2_KG_KWH, CO2_QUELLE = None, None
else:
    CO2_KG_KWH = _betrag("CO2_KG_KWH", 0.0, 2.0)
    CO2_QUELLE = _CO2_QUELLE_TEXT or None

# Anmeldung zu Fix Nachbarstrom (Überschuss an Nachbarn liefern). Gesetzt: Anlagen mit viel
# Einspeisung bekommen einen Tipp mit diesem Link. Leer: kein Nachbarstrom-Tipp. Nur https://.
NACHBARSTROM_URL = _https_adresse("NACHBARSTROM_URL")

# Nur Huawei: Einblicke und Jahresrückblick brauchen bis zu 24 Monate. Abgeschlossene Monate hält
# das Backend im Monatsarchiv (cache.py); fehlende holt es nach und nach, höchstens so viele
# verschiedene Monate in 24 Stunden. Je Monat ein getKpiStationDay-Aufruf für bis zu 100 Anlagen;
# Huawei erlaubt davon nur etwa Roundup(Anlagen/100) + 24 am Tag, und der laufende Monat braucht
# bis zu 12 (huawei/datenquelle.py). Bei mehr als 100 Anlagen kostet ein Monat mehrere Aufrufe:
# dann den Wert senken (mindestens 1, sonst bliebe der Verlauf für immer unvollständig).
# Demo: unbegrenzt.
VERLAUF_MONATE_JE_TAG: int | None = (_anzahl("VERLAUF_MONATE_JE_TAG", 10, 1, 100)
                                     if DATENQUELLE == "huawei" else None)

# --- Gemeinschaft (B1): Stufen, Vergleich, Freunde, GEA, SmartAssistant, Wallbox, Huawei-OAuth
# (VERTRAG-GEMEINSCHAFT.md Abschnitt 2). Nichts Geheimes im Code; Tokens und Schlüssel nie protokollieren.

# Ordner für energie.db und vergleich.json; wird bei Bedarf mit Rechten 0700 angelegt.
DATEN_ORDNER = Path(os.environ.get("DATEN_ORDNER", "").strip() or "./daten")
# Anonymer Vergleich für Kunden ohne eigene Wahl: an (Widerspruch in den Einstellungen) oder aus (nur wer zustimmt)
VERGLEICH_STANDARD = _schalter("VERGLEICH_STANDARD", True)

# Gemeinschaftliche Erzeugungsanlage (GEA, Mehrparteienhaus): Werte des Netzbetreibers (EDA).
# Quelle: "aus", "demo" (aus den Demo-Daten), "datei" (gea-<schlüssel>-<jahr>.json in GEA_ORDNER) oder
# "http" (Nachbarstrom-Plattform unter GEA_URL mit GEA_TOKEN).
GEA_QUELLE = _auswahl("GEA_QUELLE", ("aus", "demo", "datei", "http"), "demo" if DATENQUELLE == "demo" else "aus")
# Welche Anlage zu welcher GEA gehört: JSON {"<anlagen_id>": "<gea_schlüssel>"}. Nur diese Anlagen haben eine GEA.
GEA_ZUORDNUNG: dict[str, str] = (_zuordnung("GEA_ZUORDNUNG")
                                 or ({"demo-3": "gea-demo-sonnenhof"} if DATENQUELLE == "demo" else {}))
# Ordner der GEA-Dateien; None = <DATEN_ORDNER>/gea (zur Laufzeit, weil DATEN_ORDNER sich ändern kann)
GEA_ORDNER: Path | None = Path(os.environ["GEA_ORDNER"].strip()) if os.environ.get("GEA_ORDNER", "").strip() else None
GEA_URL = _https_adresse("GEA_URL")
GEA_TOKEN = os.environ.get("GEA_TOKEN", "").strip()     # Bearer-Token der Plattform, nie protokollieren

# Optionale Förderzeile auf der SmartAssistant-Karte: nur mit Text, Quelle und Enddatum, danach nicht mehr.
SMARTASSISTANT_FOERDERUNG_TEXT = os.environ.get("SMARTASSISTANT_FOERDERUNG_TEXT", "").strip()
SMARTASSISTANT_FOERDERUNG_QUELLE = os.environ.get("SMARTASSISTANT_FOERDERUNG_QUELLE", "").strip()
SMARTASSISTANT_FOERDERUNG_BIS: date | None = _datum("SMARTASSISTANT_FOERDERUNG_BIS")

# Huawei-Kontingent im OAuth-Modus: Aufrufe je Eigentümer und Tag, der Rest unter der Reserve nur für
# Vorrang-Aufrufe (Abrufe für wartende Kunden bzw. Sicherheitsbefehle).
KONTINGENT_BASIS_TAG = _anzahl("KONTINGENT_BASIS_TAG", 1000, 1, 1_000_000)
KONTINGENT_STEUERUNG_TAG = _anzahl("KONTINGENT_STEUERUNG_TAG", 100, 1, 1_000_000)
KONTINGENT_BASIS_RESERVE = _anzahl("KONTINGENT_BASIS_RESERVE", 100, 0, 1_000_000)
KONTINGENT_STEUERUNG_RESERVE = _anzahl("KONTINGENT_STEUERUNG_RESERVE", 10, 0, 1_000_000)

# Huawei OAuth (Freigabe des Eigentümers für Steuerbefehle). TOKEN_SCHLUESSEL: 32 Byte base64url,
# Pflicht, sobald HUAWEI_OAUTH_CLIENT_ID gesetzt ist (geprüft beim Start in huawei/oauth.py).
TOKEN_SCHLUESSEL = os.environ.get("TOKEN_SCHLUESSEL", "").strip()
HUAWEI_OAUTH_CLIENT_ID = os.environ.get("HUAWEI_OAUTH_CLIENT_ID", "").strip()
HUAWEI_OAUTH_CLIENT_SECRET = os.environ.get("HUAWEI_OAUTH_CLIENT_SECRET", "").strip()
HUAWEI_OAUTH_AUTORISIERUNG_URL = _https_adresse("HUAWEI_OAUTH_AUTORISIERUNG_URL")
HUAWEI_OAUTH_TOKEN_URL = _https_adresse("HUAWEI_OAUTH_TOKEN_URL")
HUAWEI_OAUTH_RUECKRUF_URL = _https_adresse("HUAWEI_OAUTH_RUECKRUF_URL")

ZEITZONE_NAME = os.environ.get("ZEITZONE", "").strip() or "Europe/Vienna"
try:
    ZEITZONE = ZoneInfo(ZEITZONE_NAME)
except (ZoneInfoNotFoundError, ValueError) as fehler:
    raise RuntimeError(f"Zeitzone {ZEITZONE_NAME!r} nicht gefunden. Fehlt das Paket tzdata?") from fehler


def jetzt() -> datetime:
    """Aktuelle Zeit in der Zeitzone der Anlagen."""
    return datetime.now(ZEITZONE)


def heute() -> date:
    """Heutiges Datum in der Zeitzone der Anlagen (nicht UTC)."""
    return jetzt().date()
