"""Zwischenspeicher mit TTL je Abfrageart.

Huawei begrenzt die Abrufe der Northbound API, deshalb geht keine App-Anfrage direkt an
die Datenquelle, sondern immer über `DatenquelleMitCache`. Gleichzeitige Anfragen nach
demselben Schlüssel lösen nur einen Abruf aus (Sperre je Schlüssel). Scheitert dieser,
bekommen die Wartenden denselben Fehler, statt nacheinander selbst abzurufen.
Fehler werden nicht gespeichert: die nächste neue Anfrage versucht es wieder.
"""
import asyncio
import inspect
import time
from collections.abc import Awaitable, Callable, Hashable
from datetime import date, datetime, timedelta, timezone
from typing import Any, TypeVar

from . import config
from .datenquelle import Datenquelle
from .modelle import VERALTET_NACH, Anlage, LiveWerte, Meldung, Monatsverlauf, Tagesverlauf

T = TypeVar("T")

MINUTE = 60
STUNDE = 60 * MINUTE

# Cache-Zeiten laut Vertrag, in Sekunden
TTL_LIVE = 5 * MINUTE
TTL_TAG_HEUTE = 15 * MINUTE
TTL_TAG_VERGANGEN = 24 * STUNDE
TTL_MONAT = STUNDE
TTL_MELDUNGEN = 10 * MINUTE
TTL_ANLAGEN = 24 * STUNDE


def ttl_tag(datum: date, heute: date) -> int:
    """Der laufende Tag ändert sich noch, vergangene Tage nicht mehr."""
    return TTL_TAG_HEUTE if datum >= heute else TTL_TAG_VERGANGEN


class _Schluesselzustand:
    """Sperre je Schlüssel und Ausgang des letzten Abrufs; lebt nur, solange jemand wartet."""

    __slots__ = ("sperre", "nutzer", "abrufe", "fehler", "fehler_tb")

    def __init__(self) -> None:
        self.sperre = asyncio.Lock()
        self.nutzer = 0     # Anfragen, die gerade auf diesen Schlüssel warten oder abrufen
        self.abrufe = 0     # abgeschlossene Abrufe (Erfolg oder Fehler)
        self.fehler: Exception | None = None  # Fehler des letzten Abrufs
        self.fehler_tb: Any = None


class Zwischenspeicher:
    """Asynchroner TTL-Cache für ein Event-Loop-basiertes Programm (nicht threadsicher).

    `uhr` liefert Sekunden (monoton) und ist in Tests ersetzbar. Abgelaufene Einträge werden
    spätestens alle `aufraeumen_alle` Sekunden entfernt; mehr als `max_eintraege` hält der
    Speicher nie (die ältesten fliegen zuerst).
    """

    def __init__(self, uhr: Callable[[], float] = time.monotonic, max_eintraege: int = 2000,
                 aufraeumen_alle: float = 60.0) -> None:
        self._uhr = uhr
        self._max = max_eintraege
        self._aufraeumen_alle = aufraeumen_alle
        self._naechstes_aufraeumen = 0.0
        self._eintraege: dict[Hashable, tuple[float, Any]] = {}   # Schlüssel -> (gültig bis, Wert)
        self._zustaende: dict[Hashable, _Schluesselzustand] = {}

    def __len__(self) -> int:
        return len(self._eintraege)

    def leeren(self) -> None:
        self._eintraege.clear()

    def _frisch(self, schluessel: Hashable) -> tuple[bool, Any]:
        eintrag = self._eintraege.get(schluessel)
        if eintrag is not None and eintrag[0] > self._uhr():
            return True, eintrag[1]
        return False, None

    async def hole(self, schluessel: Hashable, ttl: float, laden: Callable[[], Awaitable[T]]) -> T:
        """Gültigen Wert liefern oder über `laden()` holen und `ttl` Sekunden lang merken."""
        gefunden, wert = self._frisch(schluessel)
        if gefunden:
            return wert
        zustand = self._zustaende.get(schluessel)
        if zustand is None:
            zustand = self._zustaende[schluessel] = _Schluesselzustand()
        zustand.nutzer += 1
        abrufe_vorher = zustand.abrufe
        try:
            async with zustand.sperre:
                # Wer gewartet hat, findet den Wert meist schon vor.
                gefunden, wert = self._frisch(schluessel)
                if gefunden:
                    return wert
                if zustand.abrufe != abrufe_vorher and zustand.fehler is not None:
                    # Der Abruf, auf den wir gewartet haben, ist gescheitert: nicht gleich nochmal fragen.
                    raise zustand.fehler.with_traceback(zustand.fehler_tb)
                try:
                    wert = await laden()
                except Exception as fehler:
                    zustand.abrufe += 1
                    zustand.fehler, zustand.fehler_tb = fehler, fehler.__traceback__
                    raise
                zustand.abrufe += 1
                zustand.fehler = zustand.fehler_tb = None
                self._speichern(schluessel, wert, ttl)
                return wert
        finally:
            zustand.nutzer -= 1
            if zustand.nutzer == 0 and self._zustaende.get(schluessel) is zustand:
                del self._zustaende[schluessel]

    def _speichern(self, schluessel: Hashable, wert: Any, ttl: float) -> None:
        if ttl <= 0:
            return
        jetzt = self._uhr()
        self._eintraege.pop(schluessel, None)   # neu einreihen: Reihenfolge = Alter
        self._eintraege[schluessel] = (jetzt + ttl, wert)
        if jetzt >= self._naechstes_aufraeumen or len(self._eintraege) > self._max:
            self._aufraeumen(jetzt)

    def _aufraeumen(self, jetzt: float) -> None:
        self._naechstes_aufraeumen = jetzt + self._aufraeumen_alle
        for schluessel in [s for s, (bis, _) in self._eintraege.items() if bis <= jetzt]:
            del self._eintraege[schluessel]
        while len(self._eintraege) > self._max:
            del self._eintraege[next(iter(self._eintraege))]


def _alter(zeitpunkt: datetime, jetzt: datetime) -> timedelta:
    if zeitpunkt.tzinfo is None:   # sollte nicht vorkommen, Vertrag: zeitzonenbewusst
        zeitpunkt = zeitpunkt.replace(tzinfo=config.ZEITZONE)
    if jetzt.tzinfo is None:
        jetzt = jetzt.replace(tzinfo=config.ZEITZONE)
    # In UTC rechnen: bei gleicher tzinfo rechnet Python sonst mit der Wanduhrzeit
    # (in der Nacht der Umstellung auf Winterzeit um 1 h falsch).
    return jetzt.astimezone(timezone.utc) - zeitpunkt.astimezone(timezone.utc)


class DatenquelleMitCache:
    """Datenquelle mit vorgeschaltetem Zwischenspeicher, gleiche Methoden wie `Datenquelle`.

    `jetzt` liefert die aktuelle Zeit (Standard: config.jetzt), in Tests ersetzbar.
    """

    def __init__(self, quelle: Datenquelle, speicher: Zwischenspeicher | None = None,
                 jetzt: Callable[[], datetime] | None = None) -> None:
        self.quelle = quelle
        self.speicher = speicher if speicher is not None else Zwischenspeicher()
        self._jetzt = jetzt

    def jetzt(self) -> datetime:
        return self._jetzt() if self._jetzt is not None else config.jetzt()

    async def anlagen(self) -> list[Anlage]:
        return await self.speicher.hole(("anlagen",), TTL_ANLAGEN, self.quelle.anlagen)

    async def live(self, anlage_id: str) -> LiveWerte:
        werte = await self.speicher.hole(("live", anlage_id), TTL_LIVE, lambda: self.quelle.live(anlage_id))
        # Werte liegen bis zu 5 min im Speicher, "veraltet" deshalb bei jeder Auslieferung neu prüfen.
        if not werte.veraltet and _alter(werte.zeitpunkt, self.jetzt()) > VERALTET_NACH:
            werte = werte.model_copy(update={"veraltet": True})
        return werte

    async def tag(self, anlage_id: str, datum: date) -> Tagesverlauf:
        ttl = ttl_tag(datum, self.jetzt().date())
        return await self.speicher.hole(("tag", anlage_id, datum), ttl,
                                        lambda: self.quelle.tag(anlage_id, datum))

    async def monat(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf:
        return await self.speicher.hole(("monat", anlage_id, jahr, monat), TTL_MONAT,
                                        lambda: self.quelle.monat(anlage_id, jahr, monat))

    async def meldungen(self, anlage_id: str) -> list[Meldung]:
        return await self.speicher.hole(("meldungen", anlage_id), TTL_MELDUNGEN,
                                        lambda: self.quelle.meldungen(anlage_id))

    async def schliessen(self) -> None:
        """Verbindungen der Datenquelle freigeben, falls sie welche hält (z. B. httpx-Client)."""
        for name in ("aclose", "schliessen", "close"):
            methode = getattr(self.quelle, name, None)
            if callable(methode):
                ergebnis = methode()
                if inspect.isawaitable(ergebnis):
                    await ergebnis
                return
