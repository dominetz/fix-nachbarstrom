"""Huawei-Kontingent: Aufrufe je Eigentümer und Tag (OAuth) und Kapazität des API-Kontos.

VERTRAG-GEMEINSCHAFT.md 4.6 und 5.6. Zwei Zugangsarten mit verschiedenen Grenzen:

- **OAuth Connect** (Freigabe je Eigentümer, oauth.py): Huawei zählt je Eigentümer und Tag getrennt
  nach Art, Basis-Schnittstellen 1000, Steuer-Schnittstellen 100 [H26 4.1]. Steuerbefehle (Speicher,
  Wallbox, Wirkleistung) gibt es laut Huawei Austria (17.12.2026) nur so und nur für Wohnanlagen.
  `Kontingent` zählt diese Aufrufe dauerhaft in SQLite (Tabelle `kontingent`, datenbank.py), damit ein
  Neustart nichts vergisst. Ohne Vorrang darf die App nur bis `grenze − reserve`; der Rest bleibt für
  Vorrang-Aufrufe: Sicherheitsbefehle (z. B. Speicher zurück auf Eigenverbrauch) bzw. Abrufe für einen
  wartenden Kunden. Hintergrund (Vorwärmen, Wochenlauf) und Wallbox-Änderungen haben keinen Vorrang.
  Zähltag ist der UTC-Kalendertag (Annahme des Vertrags 0.2 Nr. 13; bei Huawei offen).
- **API-Konto** (ein Konto für alle Anlagen, client.py): Grenzen je angefangene 100 Anlagen bzw.
  Geräte [H26 4.2], umgesetzt in drossel.Abrufgrenzen. `kapazitaet_api_konto` rechnet mit genau
  diesen Grenzen (keine Zahlen doppelt), wie weit die Abrufintervalle der Datenquelle reichen.

Übersicht auf der Kommandozeile (Zähler von heute, dann die Kapazitätstabellen; ohne Tokens):

    python -m energie.huawei.kontingent [--anlagen N] [--geraete TYP=ANZAHL …] [--live-minuten M] [--alte-regel]
"""
from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .. import config, datenbank
from .client import MAX_ANLAGEN, MAX_GERAETE
from .datenquelle import (ALARME_FRISCH, ECHTZEIT_FRISCH, NETZ_TYPEN, SPEICHER_TYPEN, STAMMDATEN_GUELTIG,
                          TAGESWERTE_GUELTIG, VERLAUF_HEUTE_FRISCH, WECHSELRICHTER_TYPEN)
from .drossel import TAG, VERLAUF, Abrufgrenzen, Grenze

Art = Literal["basis", "steuerung"]
ARTEN: tuple[str, ...] = ("basis", "steuerung")
AUFBEWAHREN_TAGE = 30    # Zähler älter als 30 Tage löscht das tägliche Aufräumen (Vertrag 3)

SCHEMA = """
CREATE TABLE IF NOT EXISTS kontingent (eigentuemer TEXT NOT NULL, art TEXT NOT NULL CHECK (art IN ('basis','steuerung')),
  tag TEXT NOT NULL, verbraucht INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (eigentuemer, art, tag));
"""
_MERKER_AUFGERAEUMT = "kontingent.aufgeraeumt"


class KontingentStand(BaseModel):
    """Stand einer Art für einen Eigentümer am laufenden UTC-Tag."""
    art: Art
    grenze: int
    reserve: int
    verbraucht: int
    rest: int           # max(grenze − reserve − verbraucht, 0): was die App ohne Vorrang noch darf
    neu_ab: datetime    # Beginn des nächsten UTC-Tages, in Europe/Vienna


class TagesgrenzeErreicht(Exception):
    """Ohne (bzw. mit) Vorrang ist für heute nichts mehr frei; gezählt wurde nichts."""

    def __init__(self, stand: KontingentStand) -> None:
        super().__init__(f"Tagesgrenze {stand.art} erreicht ({stand.verbraucht} von {stand.grenze}, "
                         f"Reserve {stand.reserve}), neu ab {stand.neu_ab.isoformat()}")
        self.stand = stand


def _grenze_und_reserve(art: str) -> tuple[int, int]:
    """Grenze und Reserve aus config (zur Laufzeit, in Tests änderbar); Reserve höchstens die Grenze."""
    if art == "basis":
        grenze, reserve = config.KONTINGENT_BASIS_TAG, config.KONTINGENT_BASIS_RESERVE
    elif art == "steuerung":
        grenze, reserve = config.KONTINGENT_STEUERUNG_TAG, config.KONTINGENT_STEUERUNG_RESERVE
    else:
        raise ValueError(f"Unbekannte Kontingent-Art {art!r} (erlaubt: basis, steuerung)")
    return int(grenze), min(int(reserve), int(grenze))


def _eigentuemer_pruefen(eigentuemer: str) -> str:
    if not isinstance(eigentuemer, str) or not eigentuemer or len(eigentuemer) > 200:
        raise ValueError("Eigentümer fehlt oder ist zu lang")
    return eigentuemer


def _anzahl_pruefen(anzahl: int) -> int:
    if isinstance(anzahl, bool) or not isinstance(anzahl, int) or anzahl < 0:
        raise ValueError("anzahl muss eine ganze Zahl ab 0 sein")
    return anzahl


class Kontingent:
    """Zähler je (Eigentümer, Art, UTC-Tag) in SQLite.

    db:    Datenbank; None = `datenbank.datenbank()` bei jedem Zugriff (folgt config.DATEN_ORDNER).
    jetzt: Uhr mit Zeitzone; None = `config.jetzt` zur Laufzeit (Tests: Fixture `feste_zeit`).
    `verbrauchen` ist atomar: eine Transaktion (BEGIN IMMEDIATE) mit einem bedingten UPDATE, auch
    über Threads und Prozesse hinweg.
    """

    def __init__(self, db: datenbank.Datenbank | None = None, *,
                 jetzt: Callable[[], datetime] | None = None) -> None:
        self._db = db
        self._jetzt = jetzt

    def __repr__(self) -> str:
        return f"Kontingent(db={self._db!r})"

    # --- Hilfen -------------------------------------------------------------------

    def _datenbank(self) -> datenbank.Datenbank:
        db = self._db if self._db is not None else datenbank.datenbank()
        db.schema(SCHEMA)
        return db

    def _zeit(self) -> datetime:
        jetzt = (self._jetzt or config.jetzt)()
        if jetzt.tzinfo is None:
            raise ValueError("Die Uhr des Kontingents braucht eine Zeitzone")
        return jetzt

    @staticmethod
    def _tag(jetzt: datetime) -> date:
        """Zähltag: UTC-Kalendertag (Vertrag 0.2 Nr. 13, offen bei Huawei)."""
        return jetzt.astimezone(timezone.utc).date()

    @staticmethod
    def _neu_ab(tag: date) -> datetime:
        return datetime.combine(tag + timedelta(days=1), time(0), tzinfo=timezone.utc).astimezone(config.ZEITZONE)

    @classmethod
    def _stand(cls, art: str, verbraucht: int, tag: date) -> KontingentStand:
        grenze, reserve = _grenze_und_reserve(art)
        return KontingentStand(art=art, grenze=grenze, reserve=reserve, verbraucht=verbraucht,
                               rest=max(grenze - reserve - verbraucht, 0), neu_ab=cls._neu_ab(tag))

    @staticmethod
    def _verbraucht(verbindung: sqlite3.Connection, eigentuemer: str, art: str, tag: date) -> int:
        zeile = verbindung.execute("SELECT verbraucht FROM kontingent WHERE eigentuemer = ? AND art = ? AND tag = ?",
                                   (eigentuemer, art, tag.isoformat())).fetchone()
        return int(zeile[0]) if zeile else 0

    @staticmethod
    def _aufraeumen(db: datenbank.Datenbank, verbindung: sqlite3.Connection, tag: date) -> None:
        """Einmal am Tag beim ersten Schreibzugriff (auch gleich nach dem Start): alte Zähler weg."""
        if db.merker.get(_MERKER_AUFGERAEUMT) == tag:
            return
        grenze = (tag - timedelta(days=AUFBEWAHREN_TAGE)).isoformat()
        verbindung.execute("DELETE FROM kontingent WHERE tag < ?", (grenze,))
        db.merker[_MERKER_AUFGERAEUMT] = tag

    # --- Öffentlich ---------------------------------------------------------------

    def stand(self, eigentuemer: str, art: str) -> KontingentStand:
        """Heutiger Stand, ohne etwas zu zählen."""
        eigentuemer = _eigentuemer_pruefen(eigentuemer)
        _grenze_und_reserve(art)
        tag = self._tag(self._zeit())
        with self._datenbank().transaktion() as verbindung:
            verbraucht = self._verbraucht(verbindung, eigentuemer, art, tag)
        return self._stand(art, verbraucht, tag)

    def verbrauchen(self, eigentuemer: str, art: str, anzahl: int = 1, *, vorrang: bool = False) -> KontingentStand:
        """Zählt `anzahl` Aufrufe, wenn sie heute noch Platz haben: ohne Vorrang bis `grenze − reserve`,
        mit Vorrang bis `grenze`. Sonst TagesgrenzeErreicht, und es zählt nichts. anzahl 0 zählt nichts."""
        eigentuemer = _eigentuemer_pruefen(eigentuemer)
        anzahl = _anzahl_pruefen(anzahl)
        grenze, reserve = _grenze_und_reserve(art)
        tag = self._tag(self._zeit())
        if anzahl == 0:
            return self.stand(eigentuemer, art)
        obergrenze = grenze if vorrang else grenze - reserve
        db = self._datenbank()
        with db.transaktion() as verbindung:
            self._aufraeumen(db, verbindung, tag)
            verbindung.execute("INSERT INTO kontingent (eigentuemer, art, tag, verbraucht) VALUES (?, ?, ?, 0) "
                               "ON CONFLICT (eigentuemer, art, tag) DO NOTHING", (eigentuemer, art, tag.isoformat()))
            gezaehlt = verbindung.execute(
                "UPDATE kontingent SET verbraucht = verbraucht + ? "
                "WHERE eigentuemer = ? AND art = ? AND tag = ? AND verbraucht + ? <= ?",
                (anzahl, eigentuemer, art, tag.isoformat(), anzahl, obergrenze)).rowcount == 1
            verbraucht = self._verbraucht(verbindung, eigentuemer, art, tag)
        stand = self._stand(art, verbraucht, tag)
        if not gezaehlt:
            raise TagesgrenzeErreicht(stand)
        return stand

    def erstatten(self, eigentuemer: str, art: str, anzahl: int = 1) -> KontingentStand:
        """Bucht gezählte Aufrufe zurück, die Huawei nie erreicht haben (z. B. Befehl scheiterte vor dem
        Senden). Gilt für den laufenden UTC-Tag, nie unter 0."""
        eigentuemer = _eigentuemer_pruefen(eigentuemer)
        anzahl = _anzahl_pruefen(anzahl)
        _grenze_und_reserve(art)
        tag = self._tag(self._zeit())
        with self._datenbank().transaktion() as verbindung:
            verbindung.execute("UPDATE kontingent SET verbraucht = MAX(verbraucht - ?, 0) "
                               "WHERE eigentuemer = ? AND art = ? AND tag = ?",
                               (anzahl, eigentuemer, art, tag.isoformat()))
            verbraucht = self._verbraucht(verbindung, eigentuemer, art, tag)
        return self._stand(art, verbraucht, tag)

    def heute(self) -> list[tuple[str, KontingentStand]]:
        """Alle Zähler des laufenden UTC-Tages, nach Eigentümer und Art sortiert (Kommandozeile)."""
        tag = self._tag(self._zeit())
        with self._datenbank().transaktion() as verbindung:
            zeilen = verbindung.execute("SELECT eigentuemer, art, verbraucht FROM kontingent WHERE tag = ? "
                                        "ORDER BY eigentuemer, art", (tag.isoformat(),)).fetchall()
        return [(str(e), self._stand(str(a), int(v), tag)) for e, a, v in zeilen if a in ARTEN]


_KONTINGENT = Kontingent()


def kontingent() -> Kontingent:
    """Das Kontingent der App (Datenbank in config.DATEN_ORDNER, Uhr config.jetzt)."""
    return _KONTINGENT


# ------------------------------------------------------------------ Kapazität

@dataclass(frozen=True)
class Zeile:
    """Eine Zeile der Kapazitätstabellen.

    grenze, bedarf:  Aufrufe je `fenster` (Grenze von Huawei bzw. Bedarf bei den Intervallen der App)
    passt:           None = einzeln nicht bewertet (OAuth: Huawei zählt die Basis-Schnittstellen zusammen)
    hoechstens_anlagen: API-Konto: größte Anlagenzahl (gleiche Geräte je Anlage), bei der es noch passt;
                     None = wächst mit (passt bei jeder Zahl) bzw. nicht anwendbar (OAuth)
    kuerzestes_intervall_s: kürzester Abstand der regelmäßigen Abrufe, der noch passt (math.inf: keiner)
    """
    schnittstelle: str
    fenster: str
    grenze: float
    bedarf: float
    intervall: str
    auslastung: float
    passt: bool | None
    hoechstens_anlagen: int | None = None
    kuerzestes_intervall_s: float | None = None


@dataclass(frozen=True)
class _Anteil:
    schluessel: str          # Schlüssel der Drossel, z. B. "getDevRealKpi:38"
    je_takt: float           # Aufrufe je Takt der Zeile
    fest_je_s: float = 0.0   # weitere Aufrufe je Sekunde, unabhängig vom Takt (z. B. Vormonate)


@dataclass(frozen=True)
class _Abruf:
    schnittstelle: str
    takt_s: float            # Abstand der regelmäßigen Abrufe
    intervall: str
    anteile: tuple[_Anteil, ...]


# Gerätetypen, die die Datenquelle abfragt (Rollen in datenquelle.py); Netz: höchstens ein Gerät je Anlage
_LIVE_TYPEN = frozenset(WECHSELRICHTER_TYPEN) | frozenset(SPEICHER_TYPEN) | frozenset(NETZ_TYPEN)
_HOECHSTENS_EINHEITEN = 1000     # Suche bis 100 000 Anlagen; passt es dann noch, gilt "wächst mit"
_ANZEIGE_VERLAUF_S = 600.0       # Verlaufsgrenze "N/60/10 je Sekunde" zeigen als N Aufrufe in 10 min


def standard_geraete(anlagen: int) -> dict[int, int]:
    """Annahme ohne Geräteliste: je Anlage ein Wechselrichter (38), ein Zähler (47), ein Speicher (39)."""
    return {38: anlagen, 47: anlagen, 39: anlagen}


def _vormonate(monate_je_tag: int | None) -> int:
    """Vormonate, die cache.py am Tag nachlädt (config.VERLAUF_MONATE_JE_TAG; ohne Huawei-Betrieb 1)."""
    if monate_je_tag is None:
        monate_je_tag = config.VERLAUF_MONATE_JE_TAG or 1
    if monate_je_tag < 0:
        raise ValueError("monate_je_tag darf nicht negativ sein")
    return int(monate_je_tag)


def _minuten(sekunden: float) -> str:
    if sekunden >= 3600 and sekunden % 3600 == 0:
        return f"{sekunden / 3600:g} h"
    return f"{sekunden / 60:g} min"


def _mehrzahl(anzahl: int, einzahl: str, mehrzahl: str) -> str:
    return f"{anzahl} {einzahl if anzahl == 1 else mehrzahl}"


def _abrufe_api_konto(anlagen: int, geraete: Mapping[int, int], live_s: float, vormonate: int) -> list[_Abruf]:
    """Abrufe der HuaweiDatenquelle im API-Konto-Modus (Intervalle aus datenquelle.py)."""
    einheiten = math.ceil(anlagen / MAX_ANLAGEN)             # 100 Anlagen je Aufruf
    stamm = STAMMDATEN_GUELTIG.total_seconds()
    live = tuple(_Anteil(f"getDevRealKpi:{typ}", math.ceil(n / MAX_GERAETE))
                 for typ, n in sorted(geraete.items()) if typ in _LIVE_TYPEN and n > 0)
    netz = min(anlagen, sum(n for typ, n in geraete.items() if typ in NETZ_TYPEN))
    verlauf = sum(n for typ, n in geraete.items() if typ in set(WECHSELRICHTER_TYPEN) | set(SPEICHER_TYPEN)) + netz
    return [
        _Abruf("stations", stamm, f"einmal am Tag, {_mehrzahl(einheiten, 'Seite', 'Seiten')}",
               (_Anteil("stations", einheiten),)),
        _Abruf("getDevList", stamm, "einmal am Tag", (_Anteil("getDevList", einheiten),)),
        _Abruf("getDevRealKpi", live_s, f"alle {_minuten(live_s)} je Gerätetyp", live),
        _Abruf(VERLAUF, VERLAUF_HEUTE_FRISCH.total_seconds(),
               f"Tagesverlauf heute je Anlage höchstens alle {_minuten(VERLAUF_HEUTE_FRISCH.total_seconds())} "
               "(Obergrenze)", (_Anteil(VERLAUF, max(verlauf, 0)),)),
        _Abruf("getKpiStationDay", TAGESWERTE_GUELTIG.total_seconds(),
               f"laufender Monat alle {_minuten(TAGESWERTE_GUELTIG.total_seconds())}, "
               f"{_mehrzahl(vormonate, 'Vormonat', 'Vormonate')} am Tag",
               (_Anteil("getKpiStationDay", einheiten, fest_je_s=einheiten * vormonate / TAG),)),
        _Abruf("getAlarmList", ALARME_FRISCH.total_seconds(), f"alle {_minuten(ALARME_FRISCH.total_seconds())}",
               (_Anteil("getAlarmList", einheiten),)),
    ]


@dataclass(frozen=True)
class _Bewertung:
    zaehler: str
    grenze: Grenze
    je_s: float           # Bedarf in Aufrufen je Sekunde
    auslastung: float     # Prozent
    kuerzest_s: float     # kürzester Takt, der unter dieser Grenze passt


def _bewerten(abruf: _Abruf, grenzen: Abrufgrenzen) -> list[_Bewertung]:
    """Bedarf je Zähler und Grenze; Anteile auf demselben Zähler (alte Regel: getDevRealKpi aller Typen)
    zählen zusammen. Verglichen werden Raten: Wartende Aufrufe verteilt die Drossel im Fenster."""
    lasten: dict[tuple[str, Grenze], list[float]] = {}
    for anteil in abruf.anteile:
        for zaehler, grenze in grenzen.regeln(anteil.schluessel):
            last = lasten.setdefault((zaehler, grenze), [0.0, 0.0])
            last[0] += anteil.je_takt
            last[1] += anteil.fest_je_s
    bewertungen = []
    for (zaehler, grenze), (je_takt, fest) in lasten.items():
        je_s = je_takt / abruf.takt_s + fest
        frei_je_s = grenze.anzahl / grenze.fenster - fest
        if je_takt == 0:
            kuerzest = 0.0
        else:
            kuerzest = je_takt / frei_je_s if frei_je_s > 0 else math.inf
        bewertungen.append(_Bewertung(zaehler, grenze, je_s, je_s * grenze.fenster / grenze.anzahl * 100, kuerzest))
    return bewertungen


def _passt(bewertungen: Iterable[_Bewertung]) -> bool:
    return all(b.auslastung <= 100 + 1e-9 for b in bewertungen)


def _fenster_text(sekunden: float) -> str:
    if sekunden == TAG:
        return "Tag"
    if sekunden >= 60 and sekunden % 60 == 0:
        return f"{sekunden / 60:g} min"
    return f"{sekunden:g} s"


def _geraete_pruefen(anlagen: int, geraete: Mapping[int, int] | None) -> dict[int, int]:
    if isinstance(anlagen, bool) or not isinstance(anlagen, int) or anlagen < 1:
        raise ValueError("anlagen muss eine ganze Zahl ab 1 sein")
    geraete = standard_geraete(anlagen) if geraete is None else {int(t): int(n) for t, n in geraete.items()}
    if any(n < 0 for n in geraete.values()):
        raise ValueError("Gerätezahlen dürfen nicht negativ sein")
    return geraete


def kapazitaet_api_konto(anlagen: int, geraete: dict[int, int] | None = None, live_minuten: int = 5,
                         alte_regel: bool = False, *, monate_je_tag: int | None = None) -> list[Zeile]:
    """Je Schnittstelle der Datenquelle: Grenze des API-Kontos (drossel.Abrufgrenzen [H26 4.2]) gegen den
    Bedarf bei den Abrufintervallen von datenquelle.py, die bindende Grenze je Zeile.

    anlagen:       Anlagen des API-Kontos
    geraete:       Geräte je devTypeId; None = standard_geraete(anlagen)
    live_minuten:  Abstand der Echtzeitabrufe (Standard wie ECHTZEIT_FRISCH)
    alte_regel:    zusätzlich die Minutengrenzen älterer Konten [H26 6.2]
    monate_je_tag: Vormonate, die cache.py am Tag nachlädt (None: config.VERLAUF_MONATE_JE_TAG, sonst 1)
    """
    geraete = _geraete_pruefen(anlagen, geraete)
    if live_minuten < 1:
        raise ValueError("live_minuten muss mindestens 1 sein")
    live_s = 60.0 * live_minuten
    vormonate = _vormonate(monate_je_tag)
    grenzen = Abrufgrenzen(anlagen, geraete, alte_regel=alte_regel)
    abrufe = _abrufe_api_konto(anlagen, geraete, live_s, vormonate)
    hoechstens = _hoechstens_anlagen(anlagen, geraete, live_s, vormonate, alte_regel)
    zeilen = []
    for abruf in abrufe:
        bewertungen = _bewerten(abruf, grenzen)
        if not bewertungen:   # z. B. keine abfragbaren Geräte: kein Bedarf
            zeilen.append(Zeile(abruf.schnittstelle, "–", 0, 0, abruf.intervall, 0.0, True, None, None))
            continue
        bindend = max(bewertungen, key=lambda b: b.auslastung)
        fenster = bindend.grenze.fenster
        grenze: float = bindend.grenze.anzahl
        if abruf.schnittstelle == VERLAUF:   # "1 Aufruf je 600/N s" als "N Aufrufe in 10 min" zeigen
            grenze, fenster = grenze * _ANZEIGE_VERLAUF_S / fenster, _ANZEIGE_VERLAUF_S
        zeilen.append(Zeile(
            schnittstelle=abruf.schnittstelle,
            fenster=_fenster_text(fenster),
            grenze=round(grenze, 6),
            bedarf=round(bindend.je_s * fenster, 6),
            intervall=abruf.intervall,
            auslastung=round(bindend.auslastung, 1),
            passt=_passt(bewertungen),
            hoechstens_anlagen=hoechstens[abruf.schnittstelle],
            kuerzestes_intervall_s=max(b.kuerzest_s for b in bewertungen),
        ))
    return zeilen


def _hoechstens_anlagen(anlagen: int, geraete: Mapping[int, int], live_s: float, vormonate: int,
                        alte_regel: bool) -> dict[str, int | None]:
    """Größte Anlagenzahl je Schnittstelle, bei der der Bedarf noch passt (Geräte je Anlage wie
    angegeben); None, wenn es bis 100 000 Anlagen passt. Geprüft wird je angefangene 100 am oberen
    Ende (dort ist der Bedarf am größten), im ersten Hunderter, der nicht passt, Anlage für Anlage."""
    anteil = {typ: n / anlagen for typ, n in geraete.items()}

    def passt(zahl: int) -> dict[str, bool]:
        geraete_hier = {typ: math.ceil(a * zahl) for typ, a in anteil.items()}
        grenzen = Abrufgrenzen(zahl, geraete_hier, alte_regel=alte_regel)
        return {a.schnittstelle: _passt(_bewerten(a, grenzen))
                for a in _abrufe_api_konto(zahl, geraete_hier, live_s, vormonate)}

    ergebnis: dict[str, int | None] = {}
    offen: set[str] | None = None
    for einheit in range(1, _HOECHSTENS_EINHEITEN + 1):
        oben = einheit * MAX_ANLAGEN
        stand = passt(oben)
        if offen is None:
            offen = set(stand)
        for name in [n for n in offen if not stand[n]]:
            unten = oben - MAX_ANLAGEN
            ergebnis[name] = next((z for z in range(oben - 1, unten, -1) if passt(z)[name]), unten)
            offen.discard(name)
        if not offen:
            break
    for name in offen or ():
        ergebnis[name] = None
    return ergebnis


def kapazitaet_oauth(live_minuten: int = 5, geraetetypen: int = 2, verlauf_je_tag: int = 2, *,
                     monate_je_tag: int | None = None) -> list[Zeile]:
    """Aufrufe je Eigentümer und Tag im OAuth-Modus gegen config.KONTINGENT_BASIS_TAG [H26 4.1], wenn die
    App alle Daten eines Eigentümers über seine Freigabe holte (je Eigentümer ein Abruf, kein Bündeln
    über Anlagen anderer Eigentümer). Huawei zählt die Basis-Schnittstellen zusammen: Es entscheidet
    die Summenzeile, die Einzelzeilen zeigen ihren Anteil (passt None).

    geraetetypen:   Gerätetypen neben dem Wechselrichter (z. B. Zähler und Speicher), je ein Gerät;
                    Live kostet dann je Abruf 1 + geraetetypen Aufrufe (Vertrag 5.6: 288 · 3 = 864).
    verlauf_je_tag: Tagesverläufe, die der Kunde am Tag ansieht (je Gerät ein Aufruf).
    """
    if live_minuten < 1 or geraetetypen < 0 or verlauf_je_tag < 0:
        raise ValueError("live_minuten ab 1, geraetetypen und verlauf_je_tag ab 0")
    grenze = int(config.KONTINGENT_BASIS_TAG)
    geraete = 1 + geraetetypen
    vormonate = _vormonate(monate_je_tag)

    def je_tag(takt: timedelta) -> int:
        return math.ceil(TAG / takt.total_seconds())

    def live(minuten: int) -> int:
        return geraete * math.ceil(TAG / (60 * minuten))

    posten = [
        ("stations", "einmal am Tag", je_tag(STAMMDATEN_GUELTIG)),
        ("getDevList", "einmal am Tag", je_tag(STAMMDATEN_GUELTIG)),
        ("getDevRealKpi", f"alle {live_minuten} min, {geraete} Gerätetypen", live(live_minuten)),
        (VERLAUF, f"{verlauf_je_tag} Tagesverläufe am Tag, je Gerät ein Aufruf", verlauf_je_tag * geraete),
        ("getKpiStationDay", f"laufender Monat alle {_minuten(TAGESWERTE_GUELTIG.total_seconds())}, "
                             f"{_mehrzahl(vormonate, 'Vormonat', 'Vormonate')} am Tag", je_tag(TAGESWERTE_GUELTIG) + vormonate),
        ("getAlarmList", f"alle {_minuten(ALARME_FRISCH.total_seconds())}", je_tag(ALARME_FRISCH)),
    ]
    summe = sum(bedarf for _, _, bedarf in posten)
    ohne_live = summe - live(live_minuten)
    kuerzest = next((60.0 * m for m in range(1, 24 * 60 + 1) if live(m) + ohne_live <= grenze), math.inf)
    zeilen = [Zeile(name, "Tag", grenze, bedarf, intervall, round(bedarf / grenze * 100, 1), None,
                    kuerzestes_intervall_s=kuerzest if name == "getDevRealKpi" else None)
              for name, intervall, bedarf in posten]
    zeilen.append(Zeile("Summe Basis", "Tag", grenze, summe, "je Eigentümer", round(summe / grenze * 100, 1),
                        summe <= grenze))
    return zeilen


# ------------------------------------------------------------------ Kommandozeile

STANDARD_ANLAGEN = (100, 250, 1000)


def _zahl(wert: float) -> str:
    """Deutsche Schreibweise, höchstens eine Nachkommastelle."""
    if wert == math.inf:
        return "keins"
    text = f"{wert:,.1f}" if wert != int(wert) else f"{int(wert):,d}"
    return text.replace(",", "\u00a0").replace(".", ",")


def _dauer(sekunden: float | None) -> str:
    if sekunden is None:
        return "–"
    if sekunden == math.inf:
        return "keins"
    if sekunden < 60:
        return "sofort" if sekunden == 0 else f"{math.ceil(sekunden)} s"
    minuten = math.ceil(sekunden / 60 - 1e-9)
    if minuten < 120:
        return f"{minuten} min"
    return f"{_zahl(math.ceil(minuten / 6) / 10)} h"


def _tabelle(kopf: Sequence[str], zeilen: Iterable[Sequence[str]]) -> str:
    zeilen = [list(kopf), *[list(z) for z in zeilen]]
    breiten = [max(len(z[i]) for z in zeilen) for i in range(len(kopf))]
    return "\n".join("  ".join(wert.ljust(breiten[i]) for i, wert in enumerate(z)).rstrip() for z in zeilen)


def _ja_nein(wert: bool | None) -> str:
    return "–" if wert is None else ("ja" if wert else "nein")


def _uhrzeit(zeit: datetime) -> str:
    return f"{zeit.day}.{zeit.month}.{zeit.year} {zeit.hour}:{zeit.minute:02d} Uhr"


def zaehler_text(ordner: Path | None = None) -> str:
    """(1) Zähler von heute aus SQLite; legt keine Datenbank an, wenn es noch keine gibt."""
    ordner = Path(config.DATEN_ORDNER if ordner is None else ordner)
    if not (ordner / datenbank.DATEI).is_file():
        return f"Zähler von heute: noch keine Datenbank in {ordner}."
    eintraege = Kontingent().heute()
    jetzt = config.jetzt()
    tag = Kontingent._tag(jetzt)
    titel = (f"Zähler von heute (UTC-Tag {tag.isoformat()}, neu ab {_uhrzeit(Kontingent._neu_ab(tag))}), "
             "Huawei OAuth je Eigentümer:")
    if not eintraege:
        return f"{titel}\n  noch keine Aufrufe gezählt."
    return titel + "\n" + _tabelle(
        ("Eigentümer", "Art", "verbraucht", "Grenze", "Reserve", "Rest ohne Vorrang"),
        ((e, s.art, _zahl(s.verbraucht), _zahl(s.grenze), _zahl(s.reserve), _zahl(s.rest)) for e, s in eintraege))


def api_konto_text(anlagen: int, geraete: dict[int, int] | None = None, live_minuten: int = 5,
                   alte_regel: bool = False) -> str:
    geraete = _geraete_pruefen(anlagen, geraete)
    zeilen = kapazitaet_api_konto(anlagen, geraete, live_minuten, alte_regel)
    titel = (f"API-Konto mit {_zahl(anlagen)} Anlagen (Geräte "
             + ", ".join(f"{typ}={_zahl(n)}" for typ, n in sorted(geraete.items()))
             + f"; Live alle {live_minuten} min; {'alte und neue Regel' if alte_regel else 'neue Regel'} [H26 4.2]):")
    tabelle = _tabelle(
        ("Schnittstelle", "Fenster", "Grenze", "Bedarf", "Auslastung", "passt", "höchstens Anlagen",
         "kürzester Abstand", "Abrufe der App"),
        ((z.schnittstelle, z.fenster, _zahl(z.grenze), _zahl(z.bedarf), f"{_zahl(z.auslastung)} %", _ja_nein(z.passt),
          "wächst mit" if z.hoechstens_anlagen is None else _zahl(z.hoechstens_anlagen),
          _dauer(z.kuerzestes_intervall_s), z.intervall) for z in zeilen))
    return f"{titel}\n{tabelle}"


def oauth_text(live_minuten: int = 5) -> str:
    zeilen = kapazitaet_oauth(live_minuten)
    basis, basis_reserve = _grenze_und_reserve("basis")
    steuerung, steuerung_reserve = _grenze_und_reserve("steuerung")
    titel = (f"OAuth je Eigentümer und Tag, falls die App alle Daten über seine Freigabe holte "
             f"(Basis {_zahl(basis)}, Steuerung {_zahl(steuerung)} [H26 4.1]):")
    tabelle = _tabelle(
        ("Schnittstelle", "Aufrufe am Tag", "Anteil", "passt", "kürzester Abstand", "Abrufe der App"),
        ((z.schnittstelle, _zahl(z.bedarf), f"{_zahl(z.auslastung)} %", _ja_nein(z.passt),
          _dauer(z.kuerzestes_intervall_s), z.intervall) for z in zeilen))
    hinweis = (f"Ohne Vorrang darf die App {_zahl(basis - basis_reserve)} Basis-Aufrufe nutzen "
               f"({_zahl(basis_reserve)} bleiben für wartende Kunden) und {_zahl(steuerung - steuerung_reserve)} "
               f"Steuerbefehle ({_zahl(steuerung_reserve)} für Sicherheitsbefehle). Holt die App die Daten weiter "
               "über das API-Konto, zählt je Eigentümer fast nur die Steuerung.")
    return f"{titel}\n{tabelle}\n{hinweis}"


def _geraet(text: str) -> tuple[int, int]:
    typ, gleich, anzahl = text.partition("=")
    try:
        if not gleich:
            raise ValueError
        typ_zahl, anzahl_zahl = int(typ), int(anzahl)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r}: erwartet TYP=ANZAHL, z. B. 38=120") from None
    if anzahl_zahl < 0:
        raise argparse.ArgumentTypeError(f"{text!r}: Anzahl darf nicht negativ sein")
    return typ_zahl, anzahl_zahl


def _positiv(text: str) -> int:
    try:
        zahl = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} ist keine ganze Zahl") from None
    if zahl < 1:
        raise argparse.ArgumentTypeError(f"{text!r}: mindestens 1")
    return zahl


def main(argumente: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m energie.huawei.kontingent",
        description="Huawei-Kontingent: Zähler von heute (OAuth, je Eigentümer) und Kapazität der Abrufgrenzen.")
    parser.add_argument("--anlagen", type=_positiv,
                        help=f"Anlagen des API-Kontos (ohne Angabe: {', '.join(map(str, STANDARD_ANLAGEN))})")
    parser.add_argument("--geraete", type=_geraet, nargs="+", metavar="TYP=ANZAHL",
                        help="Geräte je devTypeId, z. B. 38=120 47=120 39=80 (nur mit --anlagen)")
    parser.add_argument("--live-minuten", type=_positiv, default=int(ECHTZEIT_FRISCH.total_seconds() // 60),
                        help="Abstand der Echtzeitabrufe in Minuten (Standard 5)")
    parser.add_argument("--alte-regel", action="store_true", help="auch die Minutengrenzen älterer Konten [H26 6.2]")
    optionen = parser.parse_args(argumente)
    if optionen.geraete and optionen.anlagen is None:
        parser.error("--geraete braucht --anlagen")
    geraete = dict(optionen.geraete) if optionen.geraete else None
    teile = [zaehler_text()]
    for anlagen in ([optionen.anlagen] if optionen.anlagen else STANDARD_ANLAGEN):
        teile.append(api_konto_text(anlagen, geraete, optionen.live_minuten, optionen.alte_regel))
    teile.append(oauth_text(optionen.live_minuten))
    print("\n\n".join(teile))
    return 0


if __name__ == "__main__":
    sys.exit(main())
