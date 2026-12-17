"""Abrufbegrenzung (Drossel) für die Huawei Northbound API im API-Konto-Modus.

Quelle [H26] wie in client.py. Huawei begrenzt die Aufrufe je API-Konto und Schnittstelle in
Zeitfenstern, die mit der Zahl der Anlagen (P) und der Geräte je Gerätetyp (N_t) des Kontos
wachsen [H26 4.2]. Roundup(x/100) heißt "je angefangene 100":

    stations                          Roundup(P/100) × 10 + 24          je Tag
    getDevList                        Roundup(P/100) + 24               je Tag
    getStationRealKpi                 Roundup(P/100)                    je 5 Minuten
    getDevRealKpi                     Σ_t Roundup(N_t/100)              je 5 Minuten
    Verlauf (device/history)          Σ_t N_t / 60 / 10                 je Sekunde, also einer je 600/N s
    getAlarmList                      MAX(Roundup(P/100), Σ_t Roundup(N_t/100))   je 30 Minuten
    getKpiStationHour/Day/Month/Year  je Roundup(P/100) + 24            je Tag
    login, logout                     je 5 in 10 Minuten [H26 3.2.2.1, 3.2.2.2]

Darüber lehnt Huawei mit failCode 407 ab (Grenze des Kontos); 429 heißt, das ganze System ist
überlastet [H26 4, 8.21]. Ältere Konten können noch die alte Regel mit festen Grenzen je Minute
haben (u. a. Verlauf 1/min) [H26 6.2, 8.2.2]; Abrufgrenzen(alte_regel=True) hält beide ein.

Die Drossel zählt jeden Aufruf in gleitenden Fenstern und lässt einen neuen erst zu, wenn er in
jedem Fenster Platz hat. Gleitende Fenster sind mindestens so streng wie feste (ob Huawei den Tag
um Mitternacht oder gleitend zählt, steht nicht in der Doku). Gezählt wird ab dem Ende eines
Aufrufs, nicht ab dem Beginn: Huawei zählt die Ankunft der Anfrage, und die liegt irgendwo
dazwischen. Gescheiterte Aufrufe zählen mit (Huawei hat sie meist schon gezählt).

getDevRealKpi zählt je Gerätetyp (Schlüssel "getDevRealKpi:<devTypeId>", je Typ Roundup(N_t/100)
in 5 Minuten): Die Summe bleibt so unter der Grenze, und ein Typ verbraucht nie den Platz eines
anderen. Gezählt werden nur Geräte der Typen, die die Schnittstelle laut Doku kennt; zählt Huawei
mehr, sind unsere Grenzen strenger als nötig, nie lockerer.

Warten: Wer einen Aufruf anmeldet, bekommt den nächsten freien Platz (je Zähler in der Reihenfolge
des Eintreffens) und wartet darauf, wenn er höchstens `hoechstens_warten` Sekunden entfernt ist.
Liegt er weiter weg (z. B. Tagesgrenze erreicht), wirft `aufruf()` sofort KontingentErschoepft,
ohne Huawei zu fragen. Nach einer Ablehnung durch Huawei sperrt der Client die Schnittstelle
(`sperren`); solange wirft `aufruf()` sofort Gesperrt, auch für schon Wartende.

    drossel = Drossel(Abrufgrenzen(anlagen=12, geraete={38: 12, 47: 12, 39: 5}))
    async with drossel.aufruf("getDevRealKpi:38"):
        antwort = await http.post(...)
"""
import asyncio
import itertools
import math
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass

MINUTE = 60.0
FUENF_MINUTEN = 5 * MINUTE
HALBE_STUNDE = 30 * MINUTE
TAG = 24 * 60 * MINUTE

VERLAUF = "device/history"   # Schlüssel der Verlaufsschnittstelle 5.1.2.3 (Pfad in client.py)

# Abrufgrenzen je API-Konto, neue Regel [H26 4.2]
JE_EINHEIT = 100                     # Roundup(Anzahl/100): je angefangene 100 Anlagen bzw. Geräte eines Typs
TAGESSOCKEL = 24                     # das "+ 24" der Tagesgrenzen
STATIONS_JE_EINHEIT = 10             # stations: Roundup(P/100) × 10 + 24 am Tag
VERLAUF_SEKUNDEN_JE_GERAET = 600.0   # Verlauf: N/60/10 Aufrufe je Sekunde = einer je 600/N Sekunden
TAGESBERICHTE = ("getKpiStationHour", "getKpiStationDay", "getKpiStationMonth", "getKpiStationYear")
# Gerätetypen, die getDevRealKpi [H26 5.1.2.2] bzw. der Verlauf [H26 5.1.2.3] abfragen können; nur
# sie zählen für N_t (weniger Geräte als bei Huawei gezählt ergibt strengere Grenzen, nie lockerere).
ECHTZEIT_TYPEN = frozenset({1, 10, 17, 38, 39, 41, 47, 23070, 23093})
VERLAUF_TYPEN = frozenset({1, 10, 17, 38, 39, 41, 47, 63, 60001, 60003, 60043, 60014, 60010, 23070, 23093})

# Alte Regel: höchstens so viele Aufrufe je Minute und Konto [H26 6.2]. getDevRealKpi zählt dabei
# über alle Gerätetypen zusammen.
ALTE_REGEL_JE_MINUTE = {
    "stations": 10, "getDevList": 10, "getStationRealKpi": 30, "getDevRealKpi": 10, VERLAUF: 1,
    "getAlarmList": 10, **{name: 10 for name in TAGESBERICHTE},
}

HOECHSTENS_WARTEN = 60.0   # so lange wartet ein Aufruf höchstens auf seinen Platz, sonst KontingentErschoepft


@dataclass(frozen=True)
class Grenze:
    """Höchstens `anzahl` Aufrufe in jedem Zeitraum von `fenster` Sekunden."""
    anzahl: int
    fenster: float

    def __post_init__(self) -> None:
        if self.anzahl < 1 or not self.fenster > 0:
            raise ValueError("Grenze braucht anzahl >= 1 und fenster > 0")


ANMELDUNG = Grenze(5, 10 * MINUTE)   # login und logout je 5 in 10 Minuten [H26 3.2.2.1, 3.2.2.2]
# Schnittstellen ohne Angabe hier (z. B. getDevKpiDay): so streng wie die strengsten beschriebenen
SONST = (Grenze(1, MINUTE), Grenze(TAGESSOCKEL, TAG))


def _einheiten(anzahl: int) -> int:
    """Roundup(anzahl/100), mindestens 1 (ohne Anlagen oder Geräte wird nichts abgefragt)."""
    return max(1, math.ceil(anzahl / JE_EINHEIT))


class Abrufgrenzen:
    """Grenzen je Schnittstelle für ein API-Konto mit `anlagen` Anlagen und `geraete` Geräten je
    devTypeId (aus stations und getDevList; `bestand` aktualisiert sie). Ohne Angaben gilt der
    kleinste Bestand (eine Anlage, je Typ ein Gerät), also die strengsten Grenzen.
    alte_regel: zusätzlich die Minutengrenzen der alten Regel [H26 6.2]."""

    def __init__(self, anlagen: int = 1, geraete: Mapping[int, int] | None = None, *,
                 alte_regel: bool = False) -> None:
        self.alte_regel = alte_regel
        self.bestand(anlagen, geraete or {})

    def bestand(self, anlagen: int, geraete: Mapping[int, int]) -> None:
        if anlagen < 0 or any(n < 0 for n in geraete.values()):
            raise ValueError("Anzahlen dürfen nicht negativ sein")
        self.anlagen = int(anlagen)
        self.geraete = {int(typ): int(n) for typ, n in geraete.items() if n > 0}

    def _summe(self, typen: frozenset[int], einzeln: Callable[[int], float]) -> float:
        return sum(einzeln(n) for typ, n in self.geraete.items() if typ in typen)

    def regeln(self, schluessel: str) -> list[tuple[str, Grenze]]:
        """(Zähler, Grenze) für einen Aufruf. Schlüssel = Name der Schnittstelle, bei getDevRealKpi
        "getDevRealKpi:<devTypeId>". Mehrere Grenzen auf einem Zähler gelten alle zugleich."""
        name, _, zusatz = schluessel.partition(":")
        p = _einheiten(self.anlagen)
        if name in ("login", "logout"):
            regeln = [(name, ANMELDUNG)]
        elif name == "stations":
            regeln = [(name, Grenze(p * STATIONS_JE_EINHEIT + TAGESSOCKEL, TAG))]
        elif name == "getDevList" or name in TAGESBERICHTE:
            regeln = [(name, Grenze(p + TAGESSOCKEL, TAG))]
        elif name == "getStationRealKpi":
            regeln = [(name, Grenze(p, FUENF_MINUTEN))]
        elif name == "getDevRealKpi":
            typ = int(zusatz) if zusatz.lstrip("-").isdigit() else None
            regeln = [(schluessel, Grenze(_einheiten(self.geraete.get(typ, 0)), FUENF_MINUTEN))]
        elif name == VERLAUF:
            geraete = max(1.0, self._summe(VERLAUF_TYPEN, float))
            regeln = [(name, Grenze(1, VERLAUF_SEKUNDEN_JE_GERAET / geraete))]
        elif name == "getAlarmList":
            anzahl = max(p, int(self._summe(ECHTZEIT_TYPEN, _einheiten)))
            regeln = [(name, Grenze(anzahl, HALBE_STUNDE))]
        else:
            regeln = [(name, grenze) for grenze in SONST]
        if self.alte_regel and name in ALTE_REGEL_JE_MINUTE:
            regeln.append((name, Grenze(ALTE_REGEL_JE_MINUTE[name], MINUTE)))
        return regeln


class Gesperrt(Exception):
    """Die Schnittstelle ist nach einer Ablehnung durch Huawei noch `rest` Sekunden gesperrt."""

    def __init__(self, schnittstelle: str, rest: float) -> None:
        super().__init__(f"{schnittstelle} noch {rest:.0f} s gesperrt")
        self.schnittstelle = schnittstelle
        self.rest = rest


class KontingentErschoepft(Gesperrt):
    """Abrufgrenze ausgeschöpft: Der nächste freie Platz liegt `rest` Sekunden entfernt, weiter als
    der Aufrufer warten darf. Huawei wurde nicht gefragt."""

    def __init__(self, schnittstelle: str, rest: float) -> None:
        Exception.__init__(self, f"{schnittstelle}: Abrufgrenze erreicht, frei in {rest:.0f} s")
        self.schnittstelle = schnittstelle
        self.rest = rest


@dataclass(eq=False)
class _Aufruf:
    folge: int           # Reihenfolge der Anmeldung
    zeit: float          # geplanter Beginn; während des Aufrufs der Beginn; danach das Ende
    laeuft: bool = False
    fertig: bool = False


class Drossel:
    """Abrufgrenzen je Schnittstelle in gleitenden Fenstern, mit Warteschlange und Sperren.

    grenzen:           Abrufgrenzen des Kontos (Standard: neue Regel, kleinster Bestand).
    unbegrenzt:        keine Grenzen, nur Sperren (für Tests mit gefälschtem Huawei).
    hoechstens_warten: Sekunden, die ein Aufruf höchstens auf seinen Platz wartet (je Aufruf änderbar).
    uhr, schlafen:     austauschbar für Tests (Standard: time.monotonic, asyncio.sleep).
    """

    def __init__(
        self,
        grenzen: Abrufgrenzen | None = None,
        *,
        unbegrenzt: bool = False,
        hoechstens_warten: float = HOECHSTENS_WARTEN,
        uhr: Callable[[], float] = time.monotonic,
        schlafen: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        if hoechstens_warten < 0:
            raise ValueError("hoechstens_warten darf nicht negativ sein")
        self.grenzen = None if unbegrenzt else (grenzen if grenzen is not None else Abrufgrenzen())
        self.hoechstens_warten = hoechstens_warten
        self.uhr = uhr
        self._schlafen = schlafen
        self._zaehler: dict[str, list[_Aufruf]] = {}
        self._fenster: dict[str, float] = {}           # längstes Fenster je Zähler (zum Aufräumen)
        self._gesperrt_bis: dict[str, float] = {}      # Ende einer Sperre nach Ablehnung, je Schnittstelle
        self._folge = itertools.count()

    def bestand(self, anlagen: int, geraete: Mapping[int, int]) -> None:
        """Zahl der Anlagen und der Geräte je devTypeId des Kontos melden (ändert die Grenzen)."""
        if self.grenzen is not None:
            self.grenzen.bestand(anlagen, geraete)

    def regeln(self, schluessel: str) -> list[tuple[str, Grenze]]:
        return self.grenzen.regeln(schluessel) if self.grenzen is not None else []

    @staticmethod
    def schnittstelle(schluessel: str) -> str:
        """Name der Schnittstelle zu einem Schlüssel ("getDevRealKpi:38" -> "getDevRealKpi")."""
        return schluessel.partition(":")[0]

    def _rest(self, bis: float | None) -> float:
        return 0.0 if bis is None else max(0.0, bis - self.uhr())

    def gesperrt_fuer(self, schluessel: str) -> float:
        """Sekunden, die eine Sperre nach Ablehnung noch gilt (0 = keine Sperre)."""
        return self._rest(self._gesperrt_bis.get(self.schnittstelle(schluessel)))

    def sperren(self, schluessel: str, sekunden: float) -> None:
        """Schnittstelle (bei getDevRealKpi alle Gerätetypen: Huawei zählt sie zusammen) ab jetzt für
        `sekunden` sperren, z. B. nach failCode 407. Eine längere bestehende Sperre bleibt bestehen."""
        name = self.schnittstelle(schluessel)
        bis = self.uhr() + sekunden
        self._gesperrt_bis[name] = max(self._gesperrt_bis.get(name, bis), bis)

    def wartezeit(self, schluessel: str) -> float:
        """Sekunden, bis ein jetzt angemeldeter Aufruf drankäme (0 = sofort): Grenzen, Warteschlange
        und Sperre zusammen."""
        regeln = self.regeln(schluessel)
        self._aufraeumen(regeln)
        return max(self.gesperrt_fuer(schluessel), self._frei_ab(regeln, None) - self.uhr(), 0.0)

    def _aufraeumen(self, regeln: list[tuple[str, Grenze]]) -> None:
        jetzt = self.uhr()
        for zaehler, grenze in regeln:
            fenster = self._fenster[zaehler] = max(self._fenster.get(zaehler, 0.0), grenze.fenster)
            liste = self._zaehler.get(zaehler)
            if liste:
                liste[:] = [a for a in liste if not (a.fertig and a.zeit <= jetzt - fenster)]

    def _frei_ab(self, regeln: list[tuple[str, Grenze]], aufruf: _Aufruf | None) -> float:
        """Frühester Beginn für `aufruf` (None: für einen neuen) nach allen Regeln. Es zählen nur
        früher angemeldete Aufrufe; laufende so, als endeten sie jetzt (sonst wäre nie Platz)."""
        jetzt = self.uhr()
        frei = jetzt
        for zaehler, grenze in regeln:
            frueher = [a for a in self._zaehler.get(zaehler, []) if aufruf is None or a.folge < aufruf.folge]
            zeiten = sorted(a.zeit if a.fertig else max(a.zeit, jetzt) for a in frueher)
            if len(zeiten) >= grenze.anzahl:
                frei = max(frei, zeiten[-grenze.anzahl] + grenze.fenster)
            geplant = [a.zeit for a in frueher if not a.laeuft and not a.fertig]
            if geplant:   # Reihenfolge des Eintreffens: nicht vor früher angemeldeten Aufrufen
                frei = max(frei, max(geplant))
        return frei

    def _austragen(self, aufruf: _Aufruf) -> None:
        for liste in self._zaehler.values():
            if aufruf in liste:
                liste.remove(aufruf)

    @asynccontextmanager
    async def aufruf(self, schluessel: str, *, hoechstens_warten: float | None = None) -> AsyncIterator[None]:
        """Wartet auf den nächsten freien Platz für `schluessel`; der Aufruf gehört in den with-Block.
        Er zählt ab seinem Ende, auch wenn er mit einem Fehler endete. Liegt der Platz weiter als
        `hoechstens_warten` (Standard: self.hoechstens_warten) entfernt, wirft er sofort
        KontingentErschoepft; ist die Schnittstelle gesperrt (`sperren`), sofort Gesperrt."""
        geduld = self.hoechstens_warten if hoechstens_warten is None else hoechstens_warten
        name = self.schnittstelle(schluessel)
        if (sperre := self.gesperrt_fuer(schluessel)) > 0:
            raise Gesperrt(name, sperre)
        regeln = self.regeln(schluessel)
        self._aufraeumen(regeln)
        if (rest := self._frei_ab(regeln, None) - self.uhr()) > geduld:
            raise KontingentErschoepft(name, rest)
        aufruf = _Aufruf(next(self._folge), self.uhr() + max(rest, 0.0))
        for zaehler in dict.fromkeys(z for z, _ in regeln):
            self._zaehler.setdefault(zaehler, []).append(aufruf)
        try:
            while True:
                if (sperre := self.gesperrt_fuer(schluessel)) > 0:
                    raise Gesperrt(name, sperre)
                frei = self._frei_ab(regeln, aufruf)
                if (rest := frei - self.uhr()) <= 0:
                    break
                if rest > geduld:   # früher Angemeldete dauern länger als geplant
                    raise KontingentErschoepft(name, rest)
                aufruf.zeit = frei
                await self._schlafen(rest)
        except BaseException:
            self._austragen(aufruf)   # nie begonnen: zählt nicht
            raise
        aufruf.laeuft, aufruf.zeit = True, self.uhr()
        try:
            yield
        finally:
            aufruf.laeuft, aufruf.fertig, aufruf.zeit = False, True, self.uhr()
