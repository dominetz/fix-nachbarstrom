"""Gemeinsame Hilfen der Tests (QA).

- Einstellungen der App kommen aus Umgebungsvariablen (energie/config.py). Damit die Umgebung des
  Entwicklers (z. B. DATENQUELLE=huawei in der Shell) die Tests nicht verfälscht, werden sie hier
  vor dem ersten Import von `energie` entfernt; Tests ändern config-Werte nur über monkeypatch.
- `uhr`: falsche monotone Uhr samt `schlafen`, für Zwischenspeicher und Drossel (nie echt warten).
- `feste_zeit`: setzt die Uhrzeit der App (config.jetzt) auf einen festen Wiener Zeitpunkt.
- `starten`: App mit TestClient über https://testserver (das Sitzungs-Cookie ist "Secure").
- `kunden`: Kundenliste ENERGIE_KUNDEN wie im Betrieb (JSON mit Passwort-Hash).
"""
import asyncio
import json
import os
from contextlib import ExitStack
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

_EINSTELLUNGEN = ("DATENQUELLE", "HUAWEI_BASIS_URL", "HUAWEI_BENUTZER", "HUAWEI_PASSWORT", "ENERGIE_SECRET",
                  "COOKIE_SECURE", "SITZUNG_TAGE", "ENERGIE_KUNDEN", "ZEITZONE",
                  # Einblicke (VERTRAG-WOW): Annahmen und Nachladen
                  "BEZUGSPREIS_EUR_KWH", "EINSPEISEVERGUETUNG_EUR_KWH", "CO2_KG_KWH", "CO2_QUELLE",
                  "NACHBARSTROM_URL", "VERLAUF_MONATE_JE_TAG",
                  # Gemeinschaft (B1): Namen aus VERTRAG-GEMEINSCHAFT.md Abschnitt 2
                  "DATEN_ORDNER", "VERGLEICH_STANDARD", "GEA_QUELLE", "GEA_ZUORDNUNG", "GEA_ORDNER", "GEA_URL",
                  "GEA_TOKEN", "SMARTASSISTANT_FOERDERUNG_TEXT", "SMARTASSISTANT_FOERDERUNG_QUELLE",
                  "SMARTASSISTANT_FOERDERUNG_BIS", "KONTINGENT_BASIS_TAG", "KONTINGENT_STEUERUNG_TAG",
                  "KONTINGENT_BASIS_RESERVE", "KONTINGENT_STEUERUNG_RESERVE", "TOKEN_SCHLUESSEL",
                  "HUAWEI_OAUTH_CLIENT_ID", "HUAWEI_OAUTH_CLIENT_SECRET", "HUAWEI_OAUTH_AUTORISIERUNG_URL",
                  "HUAWEI_OAUTH_TOKEN_URL", "HUAWEI_OAUTH_RUECKRUF_URL")
for _name in list(os.environ):
    if _name in _EINSTELLUNGEN or _name.startswith("KONTAKT_"):
        del os.environ[_name]

from fastapi.testclient import TestClient  # noqa: E402

from energie import auth, config  # noqa: E402
from energie.main import erstelle_app  # noqa: E402

WIEN = ZoneInfo("Europe/Vienna")
DEMO = {"benutzer": "demo", "passwort": "demo"}
# Fester Sitzungsschlüssel nur für Tests (lang genug für jede vernünftige Mindestlänge)
TEST_SCHLUESSEL = "nur-fuer-tests-7Qp2xV9mK4sL1dR8wZ3cF6hJ0nB5tY2uE9gA4kM7pS1vX6zC3rN8"


class FalscheUhr:
    """Monotone Uhr in Sekunden zum Weiterstellen; `schlafen` stellt sie vor, statt zu warten."""

    def __init__(self, start: float = 1000.0) -> None:
        self.zeit = start
        self.geschlafen: list[float] = []

    def __call__(self) -> float:
        return self.zeit

    def vor(self, sekunden: float) -> None:
        self.zeit += sekunden

    async def schlafen(self, sekunden: float) -> None:
        self.geschlafen.append(sekunden)
        self.zeit += sekunden
        await asyncio.sleep(0)   # wie echtes Schlafen: andere Aufgaben kommen dran


class FesteZeit:
    """Ersatz für config.jetzt: fester, zeitzonenbewusster Zeitpunkt zum Weiterstellen."""

    def __init__(self, jetzt: datetime) -> None:
        self.jetzt = jetzt

    def __call__(self) -> datetime:
        return self.jetzt

    def vor(self, **dauer: float) -> None:
        self.jetzt = self.jetzt + timedelta(**dauer)


@pytest.fixture
def uhr() -> FalscheUhr:
    return FalscheUhr()


@pytest.fixture
def feste_zeit(monkeypatch):
    """Aufruf mit einem Wiener Zeitpunkt; gilt für App, Zwischenspeicher und Demo-Datenquelle."""

    def setzen(jetzt: datetime) -> FesteZeit:
        assert jetzt.tzinfo is not None
        zeit = FesteZeit(jetzt)
        monkeypatch.setattr(config, "jetzt", zeit)
        return zeit

    return setzen


@pytest.fixture(autouse=True)
def _einstellungen(monkeypatch):
    """Jeder Test beginnt mit den Standardwerten (Demo-Betrieb, HTTPS-Cookie, keine Kunden)."""
    monkeypatch.setattr(config, "DATENQUELLE", "demo")
    monkeypatch.setattr(config, "KUNDEN_JSON", "")
    monkeypatch.setattr(config, "COOKIE_SECURE", True)
    monkeypatch.setattr(config, "SITZUNG_TAGE", 30)
    monkeypatch.setattr(config, "ENERGIE_SECRET", TEST_SCHLUESSEL)


# Gemeinschaft (B2): jeder Test bekommt eine eigene, leere SQLite-Datei im tmp_path (nie im Repo).
@pytest.fixture(autouse=True)
def _daten_ordner(monkeypatch, tmp_path):
    """config.DATEN_ORDNER = tmp_path / "daten"; die Datenbank-Instanz davor und danach schließen."""
    from energie import datenbank

    datenbank.zuruecksetzen()
    monkeypatch.setattr(config, "DATEN_ORDNER", tmp_path / "daten")
    yield tmp_path / "daten"
    datenbank.zuruecksetzen()


@pytest.fixture
def starten():
    """App starten (mit Lebenszyklus wie unter uvicorn) und TestClient liefern; am Testende beenden."""
    with ExitStack() as stapel:
        def starten(datenquelle=None, app=None) -> TestClient:
            app = app if app is not None else erstelle_app(datenquelle=datenquelle)
            return stapel.enter_context(TestClient(app, base_url="https://testserver"))

        yield starten


_HASHES: dict[str, str] = {}


@pytest.fixture
def kunden(monkeypatch):
    """ENERGIE_KUNDEN setzen: kunden({"muster": ("passwort", ["NE=1"])}); Hash wie `python -m energie.auth`."""

    def setzen(eintraege: dict[str, tuple[str, list[str]]]) -> None:
        daten = {}
        for benutzer, (passwort, anlagen) in eintraege.items():
            if passwort not in _HASHES:
                _HASHES[passwort] = auth.passwort_hash_erzeugen(passwort)
            daten[benutzer] = {"name": f"Kunde {benutzer}", "passwort_hash": _HASHES[passwort], "anlagen": anlagen}
        monkeypatch.setattr(config, "KUNDEN_JSON", json.dumps(daten))

    return setzen


def anmelden(client: TestClient, benutzer: str = "demo", passwort: str = "demo"):
    antwort = client.post("/api/login", json={"benutzer": benutzer, "passwort": passwort})
    assert antwort.status_code == 200, antwort.text
    return antwort


@pytest.fixture
def angemeldet():
    """Funktion: TestClient anmelden (Standard demo/demo), liefert die Login-Antwort."""
    return anmelden


async def hintergrund_abwarten() -> None:
    """Alle anderen laufenden asyncio-Aufgaben zu Ende laufen lassen (z. B. Abrufe im Hintergrund),
    samt den Rückrufen erledigter Aufgaben (add_done_callback, laufen erst in der nächsten Runde)."""
    for _ in range(10):
        for _ in range(3):
            await asyncio.sleep(0)
        andere = [a for a in asyncio.all_tasks() if a is not asyncio.current_task() and not a.done()]
        if not andere:
            return
        await asyncio.gather(*andere, return_exceptions=True)


@pytest.fixture
def hintergrund():
    return hintergrund_abwarten
