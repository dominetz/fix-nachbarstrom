"""Zwischenspeicher mit TTL je Abfrageart.

Huawei begrenzt die Abrufe der Northbound API, deshalb geht keine App-Anfrage direkt an
die Datenquelle, sondern immer über `DatenquelleMitCache`. Gleichzeitige Anfragen nach
demselben Schlüssel lösen nur einen Abruf aus (Sperre je Schlüssel). Scheitert dieser,
bekommen die Wartenden denselben Fehler, statt nacheinander selbst abzurufen.
Fehler werden nicht gespeichert: die nächste neue Anfrage versucht es wieder.

Einblicke und Jahresrückblick (VERTRAG-WOW.md) brauchen bis zu 24 Monate. Damit das im
Huawei-Modus nicht bei jedem Aufruf Abrufe kostet, gilt zusätzlich:
- Ergebnisse werden wie alles andere gespeichert (Einblicke 10 min, Jahr laufend 1 h, vergangen
  24 h); vorläufige (Monate fehlen noch) nur TTL_VORLAEUFIG.
- Abgeschlossene Monate (ab ARCHIV_NACH_TAGEN Tage nach Monatsende) liegen TTL_MONAT_ARCHIV im
  Monatsarchiv, gepackt (zlib-JSON, rund 1,6 KB je Monat statt rund 36 KB als Objekte). Die
  Monatsansicht (/monat) bleibt beim Vertragswert 1 h.
- `monate()` lädt fehlende Monate nacheinander, je App höchstens einen zugleich, und wartet
  höchstens `zeitbudget` Sekunden; der Rest lädt im Hintergrund weiter. Je Anlage und Monatsliste
  läuft höchstens ein solches Nachladen: Weitere Anfragen warten auf dasselbe, statt bei jedem
  Aufruf eine weitere Aufgabe einzureihen (Sicherheit: sonst wüchse die Warteschlange mit der Zahl
  der Anfragen). Das Nachladen legt die Monate nur ab; `monate()` liest sie danach aus den Speichern.
- Mit `monate_je_tag` (Huawei, config.VERLAUF_MONATE_JE_TAG) holt dieses Nachladen höchstens so
  viele verschiedene Monate in 24 h von der Datenquelle und übernimmt jeden geholten Monat gleich
  für alle Anlagen ins Archiv: Huawei liefert einen Monat mit einem Abruf für bis zu 100 Anlagen
  und hält ihn 24 h. Nach einem Neustart ist der Verlauf so nach wenigen Tagen für alle Anlagen
  vollständig, danach kostet er im Mittel weniger als einen Abruf am Tag.
  Das gilt nur für die FENSTER_MONATE, die jede Anlage braucht. Ältere Monate (Rückblick auf ein
  altes Jahr, nur per URL erreichbar) kommen nur für die gefragte Anlage ins Archiv und dürfen
  höchstens die Hälfte des Tagesbudgets nutzen: Sonst könnte ein einzelner Kunde mit alten Jahren
  das Archiv der anderen verdrängen und ihr Nachladen tagelang aufhalten.
"""
import asyncio
import calendar
import inspect
import logging
import time
import zlib
from collections.abc import Awaitable, Callable, Hashable, Iterable
from datetime import date, datetime, timedelta, timezone
from typing import Any, TypeVar

from . import config
from . import einblicke as auswertung
from .datenquelle import Datenquelle
from .modelle import (VERALTET_NACH, Anlage, Einblicke, Jahresrueckblick, LiveWerte, Meldung, Monatsverlauf,
                      Tagesverlauf, bilanz_summe)

T = TypeVar("T")
log = logging.getLogger(__name__)

MINUTE = 60
STUNDE = 60 * MINUTE
TAG = 24 * STUNDE

# Cache-Zeiten laut Vertrag, in Sekunden
TTL_LIVE = 5 * MINUTE
TTL_TAG_HEUTE = 15 * MINUTE
TTL_TAG_VERGANGEN = 24 * STUNDE
TTL_MONAT = STUNDE
TTL_MELDUNGEN = 10 * MINUTE
TTL_ANLAGEN = 24 * STUNDE
# VERTRAG-WOW
TTL_EINBLICKE = 10 * MINUTE
TTL_JAHR_LAUFEND = STUNDE
TTL_JAHR_VERGANGEN = 24 * STUNDE
# Intern, für sparsame Huawei-Abrufe (siehe oben)
TTL_VORLAEUFIG = MINUTE
TTL_MONAT_ARCHIV = 90 * TAG    # abgeschlossene Monate ändern sich nicht mehr; Nachträge spätestens dann
ARCHIV_NACH_TAGEN = 7          # bis dahin können noch Nachträge kommen (z. B. Datenlogger offline)
ARCHIV_MAX_EINTRAEGE = 20_000  # gepackt höchstens rund 32 MB, z. B. 800 Anlagen × 24 Monate
ZEITBUDGET_VERLAUF = 5.0       # Sekunden, die Einblicke/Jahresrückblick auf fehlende Monate warten
# Monate, die jede Anlage braucht: Einblicke (laufender Monat und 23 davor) und der Jahresrückblick
# im Jänner samt Vorjahr (bis 24 Monate zurück). Nur sie gehen für alle Anlagen ins Archiv und nur
# sie dürfen das ganze Tagesbudget (monate_je_tag) nutzen, ältere höchstens die Hälfte.
FENSTER_MONATE = 25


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

    def enthaelt(self, schluessel: Hashable) -> bool:
        """Liegt ein gültiger Wert vor? Lädt nichts."""
        return self._frisch(schluessel)[0]

    def gemerkt(self, schluessel: Hashable) -> Any:
        """Gültigen Wert liefern, sonst None. Lädt nichts."""
        return self._frisch(schluessel)[1]

    def _frisch(self, schluessel: Hashable) -> tuple[bool, Any]:
        eintrag = self._eintraege.get(schluessel)
        if eintrag is not None and eintrag[0] > self._uhr():
            return True, eintrag[1]
        return False, None

    async def hole(self, schluessel: Hashable, ttl: float | Callable[[T], float],
                   laden: Callable[[], Awaitable[T]]) -> T:
        """Gültigen Wert liefern oder über `laden()` holen und `ttl` Sekunden lang merken.
        `ttl` darf vom geladenen Wert abhängen (Funktion Wert → Sekunden)."""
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
                self._speichern(schluessel, wert, ttl(wert) if callable(ttl) else ttl)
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
    """Datenquelle mit vorgeschaltetem Zwischenspeicher, gleiche Methoden wie `Datenquelle`,
    dazu Einblicke und Jahresrückblick (berechnet in einblicke.py) und das Monatsarchiv.

    `jetzt` liefert die aktuelle Zeit (Standard: config.jetzt), in Tests ersetzbar.
    `archiv`: Speicher für abgeschlossene Monate (Standard: eigener, gleiche Uhr wie `speicher`).
    `zeitbudget`: so viele Sekunden warten Einblicke/Jahresrückblick auf fehlende Monate.
    `monate_je_tag`: höchstens so viele verschiedene Monate holt das Nachladen in 24 h von der
    Datenquelle, und jeder geholte Monat kommt für alle Anlagen ins Archiv (siehe oben);
    None = unbegrenzt und nur für die gefragte Anlage (Demo, Tests).
    """

    def __init__(self, quelle: Datenquelle, speicher: Zwischenspeicher | None = None,
                 jetzt: Callable[[], datetime] | None = None, *, archiv: Zwischenspeicher | None = None,
                 zeitbudget: float = ZEITBUDGET_VERLAUF, monate_je_tag: int | None = None) -> None:
        self.quelle = quelle
        self.speicher = speicher if speicher is not None else Zwischenspeicher()
        self.archiv = archiv if archiv is not None else Zwischenspeicher(uhr=self.speicher._uhr,
                                                                         max_eintraege=ARCHIV_MAX_EINTRAEGE)
        self.zeitbudget = zeitbudget
        self.monate_je_tag = monate_je_tag
        self._jetzt = jetzt
        self._nachladen = asyncio.Lock()           # je App nur ein fehlender Monat zugleich
        self._geholt: dict[tuple[int, int], float] = {}   # Monat -> Uhrzeit (speicher-Uhr) des Abrufs
        self._hintergrund: set[asyncio.Task] = set()
        # laufendes Nachladen je (Anlage, Monatsliste): weitere Anfragen warten darauf (siehe monate())
        self._laeufe: dict[tuple[str, tuple[tuple[int, int], ...]], "asyncio.Future[None]"] = {}

    def jetzt(self) -> datetime:
        return self._jetzt() if self._jetzt is not None else config.jetzt()

    async def anlage(self, anlage_id: str) -> Anlage:
        """Eine Anlage aus der (24 h gespeicherten) Anlagenliste; unbekannt → KeyError."""
        for anlage in await self.anlagen():
            if anlage.id == anlage_id:
                return anlage
        raise KeyError(anlage_id)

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
        verlauf = await self.speicher.hole(("monat", anlage_id, jahr, monat), TTL_MONAT,
                                           lambda: self.quelle.monat(anlage_id, jahr, monat))
        return self._heute_wie_im_tag(anlage_id, verlauf)

    def _heute_wie_im_tag(self, anlage_id: str, verlauf: Monatsverlauf) -> Monatsverlauf:
        """Heute zeigt die Monatsansicht dieselbe Bilanz wie die Tagesansicht. Der laufende Monat liegt
        bis zu TTL_MONAT im Speicher, der heutige Tag nur TTL_TAG_HEUTE; liegt der heutige Tagesverlauf
        frisch vor, ersetzt seine Bilanz den Monatswert und die Summe wird neu berechnet.
        Kein zusätzlicher Abruf bei der Datenquelle. Nur eine Bilanz mit dem heutigen Datum: Hält sich
        eine Datenquelle nicht an den Vertrag, bleibt der Monat, wie er ist (kein doppelter oder
        fremder Tag, kein Fehler in Monatsansicht und Nachladen)."""
        heute = self.jetzt().date()
        if (verlauf.jahr, verlauf.monat) != (heute.year, heute.month):
            return verlauf
        tag = self.speicher.gemerkt(("tag", anlage_id, heute))
        bilanz = tag.bilanz if isinstance(tag, Tagesverlauf) else None
        if bilanz is None or bilanz.datum != heute:
            return verlauf
        tage = sorted([t for t in verlauf.tage if t.datum != heute] + [bilanz], key=lambda t: t.datum)
        if tage == verlauf.tage:
            return verlauf
        erster = date(verlauf.jahr, verlauf.monat, 1)
        return verlauf.model_copy(update={"tage": tage, "summe": bilanz_summe(erster, tage)})

    async def meldungen(self, anlage_id: str) -> list[Meldung]:
        return await self.speicher.hole(("meldungen", anlage_id), TTL_MELDUNGEN,
                                        lambda: self.quelle.meldungen(anlage_id))

    # --- Einblicke und Jahresrückblick (VERTRAG-WOW.md) ---------------------------

    async def einblicke(self, anlage_id: str) -> Einblicke:
        """Einblicke von heute; unbekannte Anlage → KeyError. Gleichzeitige Anfragen teilen sich
        eine Berechnung, das Ergebnis gilt TTL_EINBLICKE (vorläufig: TTL_VORLAEUFIG)."""
        anlage = await self.anlage(anlage_id)
        heute = self.jetzt().date()
        ergebnis, _ = await self.speicher.hole(("einblicke", anlage_id, heute), _ttl(TTL_EINBLICKE),
                                               lambda: auswertung.einblicke_berechnen(self, anlage))
        return ergebnis

    async def jahresrueckblick(self, anlage_id: str, jahr: int) -> Jahresrueckblick:
        """Rückblick auf `jahr`: laufendes Jahr TTL_JAHR_LAUFEND, vergangene TTL_JAHR_VERGANGEN.
        Fehlen Monate des Jahres noch → einblicke.VerlaufUnvollstaendig (wird nicht gespeichert)."""
        anlage = await self.anlage(anlage_id)
        ttl = TTL_JAHR_LAUFEND if jahr >= self.jetzt().year else TTL_JAHR_VERGANGEN
        ergebnis, _ = await self.speicher.hole(("jahr", anlage_id, jahr), _ttl(ttl),
                                               lambda: auswertung.jahresrueckblick_berechnen(self, anlage, jahr))
        return ergebnis

    def _abgeschlossen(self, jahr: int, monat: int) -> bool:
        folgemonat = date(jahr + 1, 1, 1) if monat == 12 else date(jahr, monat + 1, 1)
        return self.jetzt().date() >= folgemonat + timedelta(days=ARCHIV_NACH_TAGEN)

    def _im_fenster(self, jahr: int, monat: int) -> bool:
        """Gehört der Monat zu den FENSTER_MONATE bis heute, die jede Anlage braucht?"""
        heute = self.jetzt().date()
        return (heute.year * 12 + heute.month) - (jahr * 12 + monat) < FENSTER_MONATE

    async def monat_archiv(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf:
        """Wie monat(), aber abgeschlossene Monate TTL_MONAT_ARCHIV lang (für lange Zeiträume)."""
        if not self._abgeschlossen(jahr, monat):
            return await self.monat(anlage_id, jahr, monat)
        return _auspacken(await self._archivieren(anlage_id, jahr, monat))

    async def _archivieren(self, anlage_id: str, jahr: int, monat: int) -> bytes:
        """Abgeschlossenen Monat gepackt aus dem Archiv, sonst über monat() holen und archivieren."""
        async def laden() -> bytes:
            return _packen(await self.monat(anlage_id, jahr, monat))

        return await self.archiv.hole(("monat", anlage_id, jahr, monat), TTL_MONAT_ARCHIV, laden)

    async def _sichern(self, anlage_id: str, jahr: int, monat: int) -> None:
        """Monat in den Speichern ablegen (abgeschlossen ins Archiv, sonst 1 h), ohne ihn zu entpacken."""
        if self._abgeschlossen(jahr, monat):
            await self._archivieren(anlage_id, jahr, monat)
        else:
            await self.monat(anlage_id, jahr, monat)

    def _monat_gespeichert(self, anlage_id: str, jahr: int, monat: int) -> bool:
        schluessel = ("monat", anlage_id, jahr, monat)
        if self._abgeschlossen(jahr, monat) and self.archiv.enthaelt(schluessel):
            return True
        return self.speicher.enthaelt(schluessel)

    def _gespeichert(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf | None:
        """Gespeicherten Monat liefern, ohne etwas zu laden (abgeschlossen aus dem Archiv)."""
        schluessel = ("monat", anlage_id, jahr, monat)
        if self._abgeschlossen(jahr, monat):
            gefunden, gepackt = self.archiv._frisch(schluessel)
            if gefunden:
                return _auspacken(gepackt)
        gefunden, verlauf = self.speicher._frisch(schluessel)
        return verlauf if gefunden else None

    async def monate(self, anlage_id: str, monate: Iterable[tuple[int, int]],
                     zeitbudget: float | None = None) -> dict[tuple[int, int], Monatsverlauf]:
        """Mehrere Monate (jahr, monat) für Auswertungen; das Ergebnis enthält nur die geladenen.

        Gespeicherte kommen sofort. Fehlende werden nacheinander geladen, je App höchstens einer
        zugleich: Im Huawei-Modus kostet jeder einen getKpiStationDay-Abruf, und davon erlaubt Huawei
        nur Roundup(Anlagen/100) + 24 am Tag (huawei/drossel.py). Gleichzeitig angestoßen stünden sie alle in der Warteschlange,
        und die Monatsansicht anderer Kunden müsste dahinter warten. Nach `zeitbudget` Sekunden
        (Standard self.zeitbudget) kommt zurück, was da ist; der Rest lädt im Hintergrund weiter
        und liegt beim nächsten Aufruf bereit. Scheitert ein Monat oder ist `monate_je_tag`
        erreicht, endet das Nachladen (der nächste Aufruf versucht es wieder), damit eine gestörte
        Datenquelle nicht alle durchprobiert. Läuft für dieselbe Anlage und Monatsliste schon ein
        Nachladen, wartet dieser Aufruf darauf, statt ein weiteres einzureihen.
        """
        liste = list(dict.fromkeys(monate))
        if not liste:
            return {}
        schluessel = (anlage_id, tuple(liste))
        lauf = self._laeufe.get(schluessel)
        if lauf is None or lauf.done():
            lauf = self._laeufe[schluessel] = self._starten(self._monate_laden(anlage_id, liste))
            lauf.add_done_callback(lambda fertig: self._lauf_fertig(schluessel, fertig))
        await asyncio.wait({lauf}, timeout=self.zeitbudget if zeitbudget is None else zeitbudget)
        geladen = {}
        for jahr, monat in liste:
            verlauf = self._gespeichert(anlage_id, jahr, monat)
            if verlauf is not None:
                geladen[(jahr, monat)] = verlauf
        return geladen

    def _lauf_fertig(self, schluessel: tuple, lauf: "asyncio.Future[None]") -> None:
        if self._laeufe.get(schluessel) is lauf:
            del self._laeufe[schluessel]

    async def hoechstens(self, aufruf: Awaitable[T], zeitbudget: float | None = None) -> T:
        """Auf `aufruf` höchstens `zeitbudget` Sekunden (Standard self.zeitbudget) warten, sonst
        TimeoutError. Der Abruf läuft dann im Hintergrund weiter und füllt den Zwischenspeicher."""
        aufgabe = self._starten(aufruf)
        return await asyncio.wait_for(asyncio.shield(aufgabe), self.zeitbudget if zeitbudget is None else zeitbudget)

    def _starten(self, aufruf: Awaitable[T]) -> "asyncio.Future[T]":
        aufgabe = asyncio.ensure_future(aufruf)
        self._hintergrund.add(aufgabe)
        aufgabe.add_done_callback(self._hintergrund_fertig)
        return aufgabe

    def _hintergrund_fertig(self, aufgabe: "asyncio.Future[Any]") -> None:
        self._hintergrund.discard(aufgabe)
        if not aufgabe.cancelled() and aufgabe.exception() is not None:   # sonst "never retrieved"
            log.info("Abruf im Hintergrund gescheitert: %s", type(aufgabe.exception()).__name__)

    def _abruf_erlaubt(self, monat: tuple[int, int]) -> bool:
        """Darf das Nachladen `monat` jetzt von der Datenquelle holen? Mit `monate_je_tag` zählt
        jeder Monat einmal je 24 h: so lange liefert ihn die Huawei-Schicht für alle Anlagen ohne
        neuen Abruf (TAGESWERTE_ABGESCHLOSSEN in huawei/datenquelle.py). Monate vor dem
        FENSTER_MONATE (nur Rückblicke auf alte Jahre) bekommen höchstens die Hälfte davon."""
        if self.monate_je_tag is None:
            return True
        jetzt = self.speicher._uhr()
        for alt in [m for m, zeit in self._geholt.items() if zeit <= jetzt - TAG]:
            del self._geholt[alt]
        if monat in self._geholt:
            return True
        if len(self._geholt) >= self.monate_je_tag:
            return False
        if not self._im_fenster(*monat):
            alte = sum(1 for m in self._geholt if not self._im_fenster(*m))
            if alte >= max(1, self.monate_je_tag // 2):
                return False
        self._geholt[monat] = jetzt   # vor dem Abruf zählen: auch ein abgelehnter kann Kontingent kosten
        return True

    async def _monate_laden(self, anlage_id: str, monate: list[tuple[int, int]]) -> None:
        """Fehlende Monate nacheinander in die Speicher holen (siehe monate()). Hält selbst keine
        entpackten Monate, damit wartendes Nachladen kaum Speicher braucht."""
        fehlend = []
        for jahr, monat in monate:   # gespeicherte zuerst: kostet nichts und wartet auf niemanden
            if self._monat_gespeichert(anlage_id, jahr, monat):
                try:
                    await self._sichern(anlage_id, jahr, monat)   # abgeschlossen: aus dem 1-h-Speicher ins Archiv
                    continue
                except Exception:   # gerade abgelaufen und Abruf gescheitert: unten noch einmal
                    pass
            fehlend.append((jahr, monat))
        for jahr, monat in fehlend:
            async with self._nachladen:
                # Während des Wartens kann ein anderer Aufruf den Monat schon geholt haben.
                neu = not self._monat_gespeichert(anlage_id, jahr, monat)
                if neu and not self._abruf_erlaubt((jahr, monat)):
                    log.info("Verlauf: %d Monate in 24 h geholt (VERLAUF_MONATE_JE_TAG), %s wartet auf morgen",
                             len(self._geholt), anlage_id)
                    return
                try:
                    await self._sichern(anlage_id, jahr, monat)
                except Exception as fehler:
                    log.warning("Monat %d-%02d für %s nicht geladen, Nachladen beendet: %s",
                                jahr, monat, anlage_id, type(fehler).__name__)
                    return
                if neu and self.monate_je_tag is not None:
                    await self._fuer_alle_archivieren(jahr, monat)

    async def _fuer_alle_archivieren(self, jahr: int, monat: int) -> None:
        """Einen eben geholten, abgeschlossenen Monat für alle übrigen Anlagen ins Archiv übernehmen.
        Die Huawei-Schicht hat ihn mit demselben Abruf für alle Anlagen geholt, das kostet also
        keinen weiteren; später einzeln gefragt, wäre er nach 24 h wieder ein eigener Abruf.
        Nur Monate im FENSTER_MONATE: Ältere braucht nur, wer ein altes Jahr ansieht."""
        if not self._abgeschlossen(jahr, monat) or not self._im_fenster(jahr, monat):
            return
        letzter_tag = date(jahr, monat, calendar.monthrange(jahr, monat)[1])
        try:
            for anlage in await self.anlagen():
                schluessel = ("monat", anlage.id, jahr, monat)
                if anlage.inbetriebnahme > letzter_tag or self.archiv.enthaelt(schluessel):
                    continue

                async def laden(anlage_id: str = anlage.id) -> bytes:
                    # direkt bei der Datenquelle, am 1-h-Speicher vorbei: der soll nicht volllaufen
                    return _packen(await self.quelle.monat(anlage_id, jahr, monat))

                await self.archiv.hole(schluessel, TTL_MONAT_ARCHIV, laden)
        except Exception as fehler:   # nur ein Vorgriff: dann holt jede Anlage den Monat später selbst
            log.info("Monat %d-%02d nicht für alle Anlagen übernommen: %s", jahr, monat, type(fehler).__name__)

    async def schliessen(self) -> None:
        """Hintergrund-Nachladen beenden, Verbindungen der Datenquelle freigeben, falls sie welche
        hält (z. B. httpx-Client)."""
        aufgaben = [a for a in self._hintergrund if not a.done()]
        for aufgabe in aufgaben:
            aufgabe.cancel()
        await asyncio.gather(*aufgaben, return_exceptions=True)
        for name in ("aclose", "schliessen", "close"):
            methode = getattr(self.quelle, name, None)
            if callable(methode):
                ergebnis = methode()
                if inspect.isawaitable(ergebnis):
                    await ergebnis
                return


def _packen(verlauf: Monatsverlauf) -> bytes:
    return zlib.compress(verlauf.model_dump_json().encode(), 6)


def _auspacken(gepackt: bytes) -> Monatsverlauf:
    return Monatsverlauf.model_validate_json(zlib.decompress(gepackt))


def _ttl(voll: float) -> Callable[[tuple[Any, bool]], float]:
    """Für (Ergebnis, vollständig): vollständige Ergebnisse `voll` Sekunden, vorläufige nur kurz."""
    return lambda ergebnis: voll if ergebnis[1] else TTL_VORLAEUFIG
