"""Einstellungen der Energie-App. Alles über Umgebungsvariablen änderbar, nichts Geheimes im Code.

Die übrigen Module lesen die Werte zur Laufzeit als `config.NAME`, Tests können sie
deshalb mit monkeypatch ändern.
"""
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _schalter(name: str, standard: bool) -> bool:
    wert = os.environ.get(name, "").strip().lower()
    if not wert:
        return standard
    return wert not in ("0", "false", "nein", "aus", "no", "off")


# Woher die Anlagendaten kommen: "demo" (Beispieldaten) oder "huawei" (FusionSolar Northbound API)
DATENQUELLE = os.environ.get("DATENQUELLE", "").strip().lower() or "demo"

HUAWEI_BASIS_URL = os.environ.get("HUAWEI_BASIS_URL", "").strip().rstrip("/") or "https://eu5.fusionsolar.huawei.com"
HUAWEI_BENUTZER = os.environ.get("HUAWEI_BENUTZER", "")
HUAWEI_PASSWORT = os.environ.get("HUAWEI_PASSWORT", "")

# Schlüssel für die Sitzungs-Cookies. Leer: zufälliger Schlüssel je Prozess,
# dann gelten Anmeldungen nur bis zum nächsten Neustart. In Betrieb unbedingt setzen.
ENERGIE_SECRET = os.environ.get("ENERGIE_SECRET", "")
# Cookie nur über HTTPS senden. Lokal über http://<IP>:8000 (z. B. Test am Handy im WLAN) mit 0 abschalten.
COOKIE_SECURE = _schalter("COOKIE_SECURE", True)
SITZUNG_TAGE = int(os.environ.get("SITZUNG_TAGE", "30"))

# Kunden mit Zugang und ihre Anlagen (Prototyp, später aus dem CRM). JSON, z. B.
# {"mustermann": {"name": "Familie Mustermann", "passwort_hash": "pbkdf2_sha256:…", "anlagen": ["NE=123"]}}
# Hash erzeugen: python -m energie.auth.  "anlagen": ["*"] sieht alle Anlagen (nur für FIX PV intern).
# Der Demo-Zugang (demo/demo, Anlage demo-1) kommt bei DATENQUELLE=demo automatisch dazu.
KUNDEN_JSON = os.environ.get("ENERGIE_KUNDEN", "")

KONTAKT = {
    "firma": os.environ.get("KONTAKT_FIRMA", "FIX PV GmbH"),
    "telefon": os.environ.get("KONTAKT_TELEFON", ""),
    "email": os.environ.get("KONTAKT_EMAIL", ""),
    "web": os.environ.get("KONTAKT_WEB", "fix-pv.com"),
}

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
