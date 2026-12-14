"""Abrufbegrenzung (Drossel) für die Huawei Northbound API.

Huawei begrenzt die Zugriffe je API-Konto und Schnittstelle pro Minute; wer zu oft fragt,
bekommt failCode 407 ("access frequency is too high"). Die Drossel sorgt dafür, dass jede
Schnittstelle frühestens `mindestabstand` Sekunden nach dem Ende des letzten Aufrufs wieder
aufgerufen wird. Wer wartet, steht je Schnittstelle in einer Warteschlange und kommt in der
Reihenfolge des Eintreffens dran. Verschiedene Schnittstellen laufen unabhängig voneinander.

    drossel = Drossel(mindestabstand=60)
    async with drossel.aufruf("getDevRealKpi"):
        antwort = await http.post(...)

Quellen zur Begrenzung:
- Huawei, "Communicate with FusionSolar through an openAPI account" (Anleitung als PDF,
  u. a. im Rust-Paket huawei_client auf docs.rs): Aufrufe sind durch eine
  "one-minute access frequency" je Northbound-Schnittstelle begrenzt.
- github.com/tijsverkoyen/HomeAssistant-FusionSolar, README: "the API only allows 1 call per
  minute to each endpoint"; die Integration ruft getDevRealKpi deshalb nur alle 63 s auf,
  auch für verschiedene Gerätetypen nicht öfter.
- Dieselbe Integration (sensor.py): getKpiStationDay erlaubt nur "Roundup(plants / 100) + 24
  calls a day". Solche Tagesgrenzen beachtet die Datenquelle über ihre Zwischenspeicher,
  nicht die Drossel.

Der Abstand wird ab dem Ende eines Aufrufs gemessen, nicht ab dem Beginn: Huawei zählt die
Ankunft der Anfrage, und Antwortzeiten schwanken. So bleibt ein Sicherheitsabstand.

Abstand und Sperre sind zweierlei: Auf den Abstand wird gewartet (höchstens eine Minute je
Aufruf in der Schlange). Eine Sperre setzt der Client, nachdem Huawei abgelehnt hat (z. B.
failCode 407); solange sie gilt, wartet niemand, sondern `aufruf()` wirft sofort `Gesperrt`,
auch für schon Wartende. Sonst hinge eine Anfrage der App minutenlang an einer Sperre fest.
"""
import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager


class Gesperrt(Exception):
    """Die Schnittstelle ist nach einer Ablehnung noch `rest` Sekunden gesperrt."""

    def __init__(self, schnittstelle: str, rest: float) -> None:
        super().__init__(f"{schnittstelle} noch {rest:.0f} s gesperrt")
        self.schnittstelle = schnittstelle
        self.rest = rest


class Drossel:
    """Mindestabstand zwischen zwei Aufrufen derselben Schnittstelle, mit Warteschlange.

    mindestabstand: Sekunden zwischen zwei Aufrufen je Schnittstelle (Huawei: 60).
    abstaende:      abweichende Abstände je Schnittstelle, z. B. {"getKpiStationDay": 120}.
    uhr, schlafen:  austauschbar für Tests (Standard: time.monotonic, asyncio.sleep).
    """

    def __init__(
        self,
        mindestabstand: float = 60.0,
        *,
        abstaende: dict[str, float] | None = None,
        uhr: Callable[[], float] = time.monotonic,
        schlafen: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        if mindestabstand < 0 or any(a < 0 for a in (abstaende or {}).values()):
            raise ValueError("Abstände dürfen nicht negativ sein")
        self.mindestabstand = mindestabstand
        self.abstaende = dict(abstaende or {})
        self._uhr = uhr
        self._schlafen = schlafen
        self._frei_ab: dict[str, float] = {}        # Ende des Mindestabstands
        self._gesperrt_bis: dict[str, float] = {}   # Ende einer Sperre nach Ablehnung
        self._schlangen: dict[str, asyncio.Lock] = {}  # asyncio.Lock weckt Wartende in FIFO-Reihenfolge

    def abstand(self, schnittstelle: str) -> float:
        return self.abstaende.get(schnittstelle, self.mindestabstand)

    def _rest(self, bis: float | None) -> float:
        return 0.0 if bis is None else max(0.0, bis - self._uhr())

    def gesperrt_fuer(self, schnittstelle: str) -> float:
        """Sekunden, die eine Sperre nach Ablehnung noch gilt (0 = keine Sperre)."""
        return self._rest(self._gesperrt_bis.get(schnittstelle))

    def wartezeit(self, schnittstelle: str) -> float:
        """Sekunden, bis die Schnittstelle wieder aufgerufen werden darf (0 = sofort), Abstand
        und Sperre zusammen. Wer schon in der Warteschlange steht, ist nicht eingerechnet."""
        return max(self._rest(self._frei_ab.get(schnittstelle)), self.gesperrt_fuer(schnittstelle))

    def sperren(self, schnittstelle: str, sekunden: float) -> None:
        """Schnittstelle ab jetzt für `sekunden` sperren, z. B. nach failCode 407. Eine längere
        bestehende Sperre bleibt bestehen. Während der Sperre wirft `aufruf()` sofort `Gesperrt`."""
        bis = self._uhr() + sekunden
        self._gesperrt_bis[schnittstelle] = max(self._gesperrt_bis.get(schnittstelle, bis), bis)

    @asynccontextmanager
    async def aufruf(self, schnittstelle: str) -> AsyncIterator[None]:
        """Wartet, bis `schnittstelle` an der Reihe ist und ihr Mindestabstand abgelaufen ist; der
        Aufruf gehört in den with-Block. Danach gilt wieder der Mindestabstand, auch wenn der Aufruf
        mit einem Fehler endete (Huawei hat ihn dann meist trotzdem gezählt). Ist die Schnittstelle
        gesperrt (siehe `sperren`), wirft der Aufruf sofort `Gesperrt`, statt zu warten."""
        schlange = self._schlangen.setdefault(schnittstelle, asyncio.Lock())
        async with schlange:
            while True:
                if (sperre := self.gesperrt_fuer(schnittstelle)) > 0:
                    raise Gesperrt(schnittstelle, sperre)
                if (rest := self._rest(self._frei_ab.get(schnittstelle))) <= 0:
                    break
                await self._schlafen(rest)
            try:
                yield
            finally:
                self._frei_ab[schnittstelle] = self._uhr() + self.abstand(schnittstelle)
