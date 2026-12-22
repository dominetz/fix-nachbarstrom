"""Dauerhafter Speicher der App: eine SQLite-Datei in `config.DATEN_ORDNER` (VERTRAG-GEMEINSCHAFT 3).

Darin liegen nur Daten, die die App selbst erzeugt: Einstellungen und Freunde (einstellungen.py,
freunde.py), Kontingent-Zähler und Huawei-Tokens (huawei/kontingent.py, huawei/oauth.py). Messwerte
von Huawei kommen nie hierher, sie bleiben im Zwischenspeicher (cache.py).

- Ordner 0700 (wird bei Bedarf angelegt; einen vorhandenen Ordner ändert die App nicht, sie warnt
  nur, wenn andere ihn lesen dürfen), Datei 0600. SQLite legt `-wal` und `-shm` mit denselben
  Rechten wie die Datei an.
- Eine Verbindung je Prozess, geschützt durch eine prozessweite Sperre (RLock). Die App läuft mit
  genau einem uvicorn-Prozess (Dockerfile); WAL und busy_timeout schützen zusätzlich, wenn ein
  Werkzeug wie `python -m energie.huawei.kontingent` daneben liest.
- `transaktion()` beginnt mit BEGIN IMMEDIATE (Schreibsperre sofort, kein Hochstufen mitten in
  der Transaktion) und schreibt am Ende fest oder rollt zurück. Verschachtelt wird ein SAVEPOINT.
  **Nie innerhalb einer Transaktion `await`en:** Die Sperre gilt je Thread, eine zweite Aufgabe in
  derselben Ereignisschleife käme sonst in die laufende Transaktion.
- Jedes Modul legt seine Tabellen mit `datenbank().schema(SQL)` vor dem ersten Zugriff an
  (idempotent, je Instanz und Text nur einmal ausgeführt).
- `secure_delete` überschreibt Gelöschtes mit Nullen; `wal_leeren()` nach Löschungen bringt das auch
  in die Hauptdatei und kürzt das WAL, damit gelöschte Daten nirgends in der Datei liegen bleiben.

Tests: `zuruecksetzen()` schließt die Instanz; `datenbank()` öffnet danach neu, auch für einen anderen
Ordner (tests/conftest.py setzt `config.DATEN_ORDNER` je Test auf einen Ordner in `tmp_path`).
"""
from __future__ import annotations

import logging
import os
import sqlite3
import stat
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import config

log = logging.getLogger(__name__)

DATEI = "energie.db"
ORDNER_RECHTE = 0o700
DATEI_RECHTE = 0o600
WARTEN_MS = 5000    # busy_timeout: so lange wartet SQLite auf eine Sperre eines anderen Prozesses


def _anweisungen(sql: str) -> list[str]:
    """Zerlegt ein SQL-Skript in einzelne Anweisungen (Semikolons in Texten und Triggern bleiben heil)."""
    anweisungen: list[str] = []
    puffer = ""
    for teil in sql.split(";"):
        puffer += teil + ";"
        if sqlite3.complete_statement(puffer):
            if puffer.strip(" \t\r\n;"):
                anweisungen.append(puffer.strip())
            puffer = ""
    if puffer.strip(" \t\r\n;"):
        raise ValueError("Unvollständige SQL-Anweisung im Schema.")
    return anweisungen


class Datenbank:
    """Die SQLite-Datei `energie.db` in `ordner`, geöffnet beim Anlegen der Instanz."""

    def __init__(self, ordner: Path) -> None:
        self.ordner = Path(ordner)
        self.pfad = self.ordner / DATEI
        self._ordner_anlegen()
        self._datei_anlegen()
        self._sperre = threading.RLock()
        self._tiefe = 0                       # 0 = keine Transaktion, sonst Verschachtelung
        self._schemata: set[str] = set()
        # Merkzettel der Module je Instanz (z. B. „heute schon aufgeräumt“); fängt mit jeder neuen
        # Instanz leer an, also nach jedem Neustart und in jedem Test.
        self.merker: dict[str, Any] = {}
        verbindung = sqlite3.connect(self.pfad, timeout=WARTEN_MS / 1000, isolation_level=None,
                                     check_same_thread=False)
        try:
            verbindung.execute(f"PRAGMA busy_timeout = {WARTEN_MS}")
            modus = verbindung.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if str(modus).lower() != "wal":
                log.warning("SQLite: WAL-Modus nicht verfügbar (%s), es gilt %s.", self.pfad, modus)
            verbindung.execute("PRAGMA foreign_keys = ON")
            verbindung.execute("PRAGMA synchronous = NORMAL")   # mit WAL sicher bei Absturz der App
            # Sicherheit (Gemeinschaft): Gelöschtes mit Nullen überschreiben, statt es in freien Seiten der
            # Datei liegen zu lassen (Löschung nach Art. 17 DSGVO, Fristen); siehe auch wal_leeren().
            verbindung.execute("PRAGMA secure_delete = ON")
        except BaseException:
            verbindung.close()
            raise
        self._verbindung: sqlite3.Connection | None = verbindung

    # --- Dateien ------------------------------------------------------------------

    def _ordner_anlegen(self) -> None:
        if not self.ordner.exists():
            self.ordner.mkdir(mode=ORDNER_RECHTE, parents=True, exist_ok=True)
            os.chmod(self.ordner, ORDNER_RECHTE)   # mkdir-Rechte hängen von der umask ab
            return
        if not self.ordner.is_dir():
            raise RuntimeError(f"DATEN_ORDNER {str(self.ordner)!r} ist kein Ordner.")
        rechte = stat.S_IMODE(self.ordner.stat().st_mode)
        if rechte & 0o077:
            log.warning("DATEN_ORDNER %r ist für andere lesbar (Rechte %o). Empfohlen: chmod 700.",
                        str(self.ordner), rechte)

    def _datei_anlegen(self) -> None:
        # Vor SQLite anlegen, damit die Datei nie mit den Standardrechten (umask) entsteht.
        deskriptor = os.open(self.pfad, os.O_RDWR | os.O_CREAT, DATEI_RECHTE)
        try:
            if stat.S_IMODE(os.fstat(deskriptor).st_mode) != DATEI_RECHTE:
                os.fchmod(deskriptor, DATEI_RECHTE)
        finally:
            os.close(deskriptor)

    # --- Zugriff ------------------------------------------------------------------

    @contextmanager
    def transaktion(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE … COMMIT, bei einer Ausnahme ROLLBACK. Verschachtelt: SAVEPOINT."""
        with self._sperre:
            verbindung = self._verbindung
            if verbindung is None:
                raise RuntimeError("Die Datenbank ist geschlossen.")
            if self._tiefe == 0:
                verbindung.execute("BEGIN IMMEDIATE")
                ende, zurueck = "COMMIT", ("ROLLBACK",)
            else:
                name = f"stufe_{self._tiefe}"
                verbindung.execute(f"SAVEPOINT {name}")
                ende, zurueck = f"RELEASE {name}", (f"ROLLBACK TO {name}", f"RELEASE {name}")
            self._tiefe += 1
            try:
                yield verbindung
            except BaseException:
                self._tiefe -= 1
                self._zurueckrollen(verbindung, zurueck)
                raise
            self._tiefe -= 1
            try:
                verbindung.execute(ende)
            except BaseException:   # z. B. Platte voll: nichts halb Festgeschriebenes offen lassen
                self._zurueckrollen(verbindung, zurueck)
                raise

    @staticmethod
    def _zurueckrollen(verbindung: sqlite3.Connection, befehle: tuple[str, ...]) -> None:
        for befehl in befehle:
            try:
                verbindung.execute(befehl)
            except sqlite3.Error:   # z. B. hat SQLite die Transaktion schon selbst zurückgerollt
                log.debug("SQLite: %s nach einem Fehler nicht möglich", befehl)

    def schema(self, sql: str) -> None:
        """Idempotentes DDL (CREATE TABLE IF NOT EXISTS …), je Instanz und Text nur einmal."""
        with self._sperre:
            if sql in self._schemata:
                return
            with self.transaktion() as verbindung:
                for anweisung in _anweisungen(sql):
                    verbindung.execute(anweisung)
            self._schemata.add(sql)

    def wal_leeren(self) -> None:
        """Schreibt das WAL in die Datei und kürzt es auf 0 Byte (PRAGMA wal_checkpoint(TRUNCATE)).

        Sicherheit (Gemeinschaft): Erst danach sind gelöschte Zeilen auch aus der Hauptdatei und dem WAL
        verschwunden (secure_delete überschreibt die Seiten beim Übertragen). Aufrufen nach dem Löschen
        eines Kunden, beim Trennen von FusionSolar und nach dem täglichen Aufräumen; nie innerhalb einer
        Transaktion. Liest gerade ein anderer Prozess, bleibt es beim nächsten Mal (nur protokolliert)."""
        with self._sperre:
            if self._verbindung is None or self._tiefe:
                return
            try:
                gesperrt = self._verbindung.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
            except sqlite3.Error as fehler:
                log.warning("SQLite: WAL nicht geleert (%s)", type(fehler).__name__)
                return
            if gesperrt:
                log.info("SQLite: WAL nicht geleert, ein anderer Zugriff läuft noch")

    def schliessen(self) -> None:
        with self._sperre:
            if self._verbindung is not None:
                self._verbindung.close()
                self._verbindung = None

    @property
    def offen(self) -> bool:
        return self._verbindung is not None


# ------------------------------------------------------------------ Instanz des Prozesses

_instanz: Datenbank | None = None
_instanz_sperre = threading.Lock()


def datenbank() -> Datenbank:
    """Die Datenbank in `config.DATEN_ORDNER`. Entsteht beim ersten Zugriff (auch ohne Lebenszyklus,
    etwa in Tests oder werkzeuge/demo_seite.py); zeigt der Ordner woanders hin, neu geöffnet."""
    global _instanz
    ordner = Path(config.DATEN_ORDNER).absolute()
    with _instanz_sperre:
        if _instanz is None or not _instanz.offen or _instanz.ordner != ordner:
            if _instanz is not None:
                _instanz.schliessen()
            _instanz = Datenbank(ordner)
        return _instanz


def zuruecksetzen() -> None:
    """Schließt die Instanz (Tests); der nächste Zugriff öffnet neu."""
    global _instanz
    with _instanz_sperre:
        if _instanz is not None:
            _instanz.schliessen()
        _instanz = None
