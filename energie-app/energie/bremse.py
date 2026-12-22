"""Bremse für Anfragen je Schlüssel (meist der Benutzername) in einem gleitenden Zeitfenster.

VERTRAG-GEMEINSCHAFT 3 und 6.1: höchstens `hoechstens` Versuche in `fenster_s` Sekunden, danach
429 mit Retry-After. Die Zähler liegen im Arbeitsspeicher der App (je Prozess; ein Neustart setzt sie
zurück) und halten höchstens `max_schluessel` Schlüssel; die am längsten ruhenden fallen zuerst weg.
Nutzen: Einstellungen, Einladungen und Einladungscodes (freunde.py, einstellungen.py), der Start
der Huawei-Verbindung (huawei/oauth.py).
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Hashable

from fastapi import HTTPException, Request

MAX_SCHLUESSEL = 10_000
ZU_VIELE_VERSUCHE = "Zu viele Versuche. Bitte warten Sie einige Minuten."


class Bremse:
    """`pruefen(schluessel)` zählt einen Versuch und sagt, ob er erlaubt ist.

    Abgelehnte Versuche zählen nicht mit, sonst verlängerte jedes erneute Probieren die Wartezeit.
    Thread-sicher (Endpunkte mit `def` laufen im Threadpool). `uhr` ist in Tests ersetzbar.
    """

    def __init__(self, fenster_s: float, hoechstens: int, uhr: Callable[[], float] = time.monotonic,
                 max_schluessel: int = MAX_SCHLUESSEL) -> None:
        if fenster_s <= 0 or hoechstens < 1:
            raise ValueError("Bremse braucht ein Fenster über 0 s und mindestens einen Versuch.")
        self.fenster_s = fenster_s
        self.hoechstens = hoechstens
        self._uhr = uhr
        self._max = max_schluessel
        self._sperre = threading.Lock()
        self._versuche: dict[Hashable, deque[float]] = {}   # Reihenfolge = zuletzt aktiv

    def pruefen(self, schluessel: Hashable) -> float | None:
        """Zählt den Versuch. None: erlaubt; sonst Sekunden bis zum nächsten erlaubten Versuch."""
        jetzt = self._uhr()
        with self._sperre:
            self._abgelaufene_entfernen(jetzt)
            zeiten = self._versuche.pop(schluessel, None)
            if zeiten is None:
                zeiten = deque(maxlen=self.hoechstens)
            self._versuche[schluessel] = zeiten   # ans Ende: zuletzt aktiv
            while zeiten and zeiten[0] <= jetzt - self.fenster_s:
                zeiten.popleft()
            if len(zeiten) >= self.hoechstens:
                return max(zeiten[0] + self.fenster_s - jetzt, 0.001)
            zeiten.append(jetzt)
            while len(self._versuche) > self._max:
                del self._versuche[next(iter(self._versuche))]
        return None

    def _abgelaufene_entfernen(self, jetzt: float) -> None:
        """Vorne liegen die am längsten ruhenden Schlüssel: weg, sobald ihr letzter Versuch verfallen ist."""
        while self._versuche:
            aeltester = next(iter(self._versuche))
            zeiten = self._versuche[aeltester]
            if zeiten and zeiten[-1] > jetzt - self.fenster_s:
                break
            del self._versuche[aeltester]

    def __len__(self) -> int:
        return len(self._versuche)


def bremse_der_app(request: Request, name: str, fenster_s: float, hoechstens: int) -> Bremse:
    """Die Bremse `name` der App (je App eine, entsteht beim ersten Gebrauch; Tests: frische App)."""
    bremsen = getattr(request.app.state, "bremsen", None)
    if bremsen is None:
        bremsen = request.app.state.bremsen = {}
    bremse = bremsen.get(name)
    if bremse is None:
        bremse = bremsen.setdefault(name, Bremse(fenster_s, hoechstens))
    return bremse


def bremsen(bremse: Bremse, schluessel: Hashable, text: str = ZU_VIELE_VERSUCHE) -> None:
    """Zählt einen Versuch; zu viele → HTTP 429 mit `text` und Retry-After (ganze Sekunden)."""
    warten = bremse.pruefen(schluessel)
    if warten is not None:
        raise HTTPException(429, text, headers={"Retry-After": str(max(1, math.ceil(warten)))})
