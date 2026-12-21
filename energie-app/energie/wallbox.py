"""Wallbox (VERTRAG-GEMEINSCHAFT 4.6, 5.5, 6.4, 7.5): Status und Einstellungen der Ladestation.

GET /api/anlagen/{id}/wallbox und PUT /api/anlagen/{id}/wallbox/einstellungen, nur für eigene Anlagen
mit `hat_ladestation` (sonst 404). Welche Steuerung gilt, entscheidet `config.DATENQUELLE`:

- `DemoWallbox` (demo): Einstellungen im Arbeitsspeicher je Anlage und Wiener Kalendertag (Standard
  „Sofort“ mit 11,0 kW). Die Messwerte kommen unverändert aus der Simulation; die Einstellungen
  ändern sie nicht (die App sagt das dazu).
- `HuaweiWallbox` (huawei): Huawei bietet für Wallboxen keine Schnittstelle an (Auskunft von Huawei
  vom 17.12.2026, [H26 8.10]). Der Status sagt das (`unterstuetzt` False, Hinweis 7.5), Ändern → 409.
  Der Status kostet keinen Huawei-Abruf.

Jedes übernommene Ändern ist ein Steuerbefehl und zählt gegen das Kontingent des Eigentümers
(huawei/kontingent.py, 100 je Tag, 10 davon in Reserve für Sicherheitsbefehle); gleiche Werte zählen
nicht. Eigentümer ist der angemeldete Benutzer (Annahme: ein Kunde ist ein Huawei-Eigentümer).
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
from collections.abc import Awaitable
from datetime import date, datetime
from typing import Annotated, Literal, Protocol, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from . import auth, config
from .cache import DatenquelleMitCache
from .datenquelle import datenquelle_aus_config
from .huawei.kontingent import KontingentStand, TagesgrenzeErreicht, kontingent
from .modelle import Anlage, Tagesverlauf

log = logging.getLogger(__name__)
T = TypeVar("T")

MODI = ("sonne", "sonne_netz", "sofort", "zeitplan")
ART = "steuerung"                       # Art im Kontingent
SCHRITT_H = 5 / 60                      # Abstand der Tagespunkte (5 min)
MIN_LADUNG_KWH = 0.05                   # darunter kein Sonnenanteil
DEMO_NENNLEISTUNG_KW = 11.0
DEMO_MINDESTLEISTUNG_KW = 1.4           # einphasig mit Phasenumschaltung

NICHT_GEFUNDEN = "Diese Anlage wurde nicht gefunden."          # wie main.py
NICHT_ERREICHBAR = "Die Anlagendaten sind gerade nicht abrufbar. Bitte versuchen Sie es später noch einmal."
KEINE_WALLBOX = "Diese Anlage hat keine Wallbox."
NICHT_STEUERBAR = ("Diese Wallbox lässt sich in der App nicht steuern. Einstellungen nehmen Sie in der "
                   "FusionSolar-App vor.")
HINWEIS_HUAWEI = ("Huawei bietet für Wallboxen derzeit keine Schnittstelle an, über die diese App Werte lesen "
                  "oder Einstellungen ändern kann. Lademodus und Ladeleistung stellen Sie in der FusionSolar-App ein.")
LADEMODUS = "Bitte wählen Sie einen Lademodus."
HOECHSTLEISTUNG = "Bitte wählen Sie eine Höchstleistung zwischen {min} und {max} kW."
MINDESTLEISTUNG = "Bitte wählen Sie eine Mindestleistung zwischen {min} kW und der Höchstleistung."
VIERTELSTUNDE = "Bitte geben Sie Beginn und Ende im Viertelstundentakt an, zum Beispiel 22:00."
GLEICHE_ZEIT = "Beginn und Ende dürfen nicht gleich sein."
ZIELENERGIE = "Bitte geben Sie eine Zielenergie zwischen 1 und 100 kWh an."
KEINE_AENDERUNG = "Heute sind keine Änderungen mehr möglich. Ab {uhr} Uhr wieder."

_UHRZEIT = re.compile(r"([01]\d|2[0-3]):(00|15|30|45)(?::00)?")


# ------------------------------------------------------------------ Modelle (4.6)

class WallboxEinstellungen(BaseModel):
    modus: str                          # "sonne" | "sonne_netz" | "sofort" | "zeitplan" (von Hand geprüft, 6.4)
    min_leistung_kw: float | None       # nur sonne_netz
    max_leistung_kw: float
    zeitplan_beginn: str | None         # "HH:MM", Viertelstunden, nur zeitplan; Beginn > Ende = über Mitternacht
    zeitplan_ende: str | None
    ziel_kwh: int | None                # optional, 1–100: Laden endet nach dieser Energie


class WallboxEingabe(BaseModel):
    """PUT-Körper: wie WallboxEinstellungen, aber nachsichtig, damit falsche Werte die Texte aus 7.7
    bekommen statt der Pydantic-Liste. Unbekannte Felder fallen weg."""
    modus: str | None = None
    min_leistung_kw: float | None = None
    max_leistung_kw: float | None = None
    zeitplan_beginn: str | None = None
    zeitplan_ende: str | None = None
    ziel_kwh: float | None = None


class WallboxStatus(BaseModel):
    anlage_id: str
    unterstuetzt: bool
    hinweis: str | None                 # Text 7.5, nur wenn nicht unterstützt
    demo: bool                          # Demo-Hinweis zeigen
    zustand: Literal["laedt", "bereit", "unbekannt"]
    leistung_kw: float | None           # jetzt, 1 Nachkommastelle
    energie_heute_kwh: float | None     # 1 Nachkommastelle
    sonnenanteil_heute_prozent: int | None   # None ohne Ladung heute (unter 0,05 kWh)
    nennleistung_kw: float | None       # Demo 11.0
    mindestleistung_kw: float | None    # Demo 1.4
    einstellungen: WallboxEinstellungen | None
    kontingent: KontingentStand | None  # Steuerbefehle des Eigentümers heute
    zeitpunkt: datetime


class WallboxAntwort(BaseModel):
    geaendert: bool
    status: WallboxStatus


class NichtUnterstuetzt(Exception):
    """Die Steuerung kann keine Einstellungen setzen (Huawei) → 409."""


class BefehlNichtGesendet(Exception):
    """`anwenden` scheiterte, bevor der Befehl hinausging: Das Kontingent wird zurückgebucht → 503."""


class WallboxSteuerung(Protocol):
    async def status(self, anlage: Anlage, eigentuemer: str) -> WallboxStatus: ...
    def befehle(self, alt: WallboxEinstellungen, neu: WallboxEinstellungen) -> int: ...   # Steuerbefehle
    async def anwenden(self, anlage: Anlage, neu: WallboxEinstellungen) -> None: ...


# ------------------------------------------------------------------ Prüfung (6.4)

def _kw(text: float) -> str:
    return f"{text:.1f}".replace(".", ",")


def _gerundet(wert: float | None) -> float | None:
    return round(wert, 1) if wert is not None and math.isfinite(wert) else None


def _uhrzeit(text: str | None) -> str | None:
    treffer = _UHRZEIT.fullmatch(text.strip()) if isinstance(text, str) else None
    return f"{treffer.group(1)}:{treffer.group(2)}" if treffer else None


def einstellungen_pruefen(eingabe: WallboxEingabe, mindestleistung_kw: float,
                          nennleistung_kw: float) -> WallboxEinstellungen:
    """Prüft und normalisiert (6.4): Leistungen auf 0,1 kW gerundet, Zeiten als HH:MM, Felder, die
    zum Modus nicht passen, auf null. Fehler → 422 mit den Texten aus 7.7."""
    modus = eingabe.modus
    if modus not in MODI:
        raise HTTPException(422, LADEMODUS)
    hoechst = _gerundet(eingabe.max_leistung_kw)
    if hoechst is None or not mindestleistung_kw <= hoechst <= nennleistung_kw:
        raise HTTPException(422, HOECHSTLEISTUNG.format(min=_kw(mindestleistung_kw), max=_kw(nennleistung_kw)))
    mindest = None
    if modus == "sonne_netz":
        mindest = _gerundet(eingabe.min_leistung_kw)
        if mindest is None or not mindestleistung_kw <= mindest <= hoechst:
            raise HTTPException(422, MINDESTLEISTUNG.format(min=_kw(mindestleistung_kw)))
    beginn = ende = None
    if modus == "zeitplan":
        beginn, ende = _uhrzeit(eingabe.zeitplan_beginn), _uhrzeit(eingabe.zeitplan_ende)
        if beginn is None or ende is None:
            raise HTTPException(422, VIERTELSTUNDE)
        if beginn == ende:
            raise HTTPException(422, GLEICHE_ZEIT)
    ziel = eingabe.ziel_kwh
    if ziel is not None and not (math.isfinite(ziel) and ziel == int(ziel) and 1 <= ziel <= 100):
        raise HTTPException(422, ZIELENERGIE)
    return WallboxEinstellungen(modus=modus, min_leistung_kw=mindest, max_leistung_kw=hoechst,
                                zeitplan_beginn=beginn, zeitplan_ende=ende,
                                ziel_kwh=None if ziel is None else int(ziel))


# ------------------------------------------------------------------ Steuerungen

def _jetzt() -> datetime:
    return config.jetzt().astimezone(config.ZEITZONE).replace(microsecond=0)


STANDARD_DEMO = WallboxEinstellungen(modus="sofort", min_leistung_kw=None, max_leistung_kw=DEMO_NENNLEISTUNG_KW,
                                     zeitplan_beginn=None, zeitplan_ende=None, ziel_kwh=None)


class DemoWallbox:
    """Demo: Einstellungen im Arbeitsspeicher je (Anlage, Wiener Datum), Messwerte aus der Simulation.

    `speicher` gehört der App (bleibt über Anfragen hinweg), `quelle` ist ihre Datenquelle."""

    def __init__(self, quelle: DatenquelleMitCache, speicher: dict[tuple[str, date], WallboxEinstellungen]) -> None:
        self.quelle = quelle
        self.speicher = speicher

    def _heute(self) -> date:
        return self.quelle.jetzt().astimezone(config.ZEITZONE).date()

    def einstellungen(self, anlage_id: str) -> WallboxEinstellungen:
        return self.speicher.get((anlage_id, self._heute()), STANDARD_DEMO)

    @staticmethod
    def _energie(verlauf: Tagesverlauf) -> tuple[float, float]:
        """(geladen, davon Sonne) in kWh: aus der Tagesbilanz, sonst aus den 5-Minuten-Punkten
        (Netzbezug zählt zuerst für das Auto)."""
        bilanz = verlauf.bilanz
        if bilanz.wallbox_kwh is not None and bilanz.wallbox_sonne_kwh is not None:
            return bilanz.wallbox_kwh, bilanz.wallbox_sonne_kwh
        geladen = sum((p.wallbox_kw or 0.0) for p in verlauf.punkte) * SCHRITT_H
        sonne = sum(max((p.wallbox_kw or 0.0) - p.netz_bezug_kw, 0.0) for p in verlauf.punkte) * SCHRITT_H
        return geladen, sonne

    async def status(self, anlage: Anlage, eigentuemer: str) -> WallboxStatus:
        heute = self._heute()
        live = await self.quelle.live(anlage.id)
        geladen, sonne = self._energie(await self.quelle.tag(anlage.id, heute))
        leistung = _gerundet(live.wallbox_kw)
        if leistung is None:
            zustand = "unbekannt"
        else:
            zustand = "laedt" if leistung > 0 else "bereit"
        anteil = None
        if geladen >= MIN_LADUNG_KWH:
            anteil = min(max(round(sonne / geladen * 100), 0), 100)
        return WallboxStatus(
            anlage_id=anlage.id, unterstuetzt=True, hinweis=None, demo=True, zustand=zustand,
            leistung_kw=leistung, energie_heute_kwh=round(geladen, 1), sonnenanteil_heute_prozent=anteil,
            nennleistung_kw=DEMO_NENNLEISTUNG_KW, mindestleistung_kw=DEMO_MINDESTLEISTUNG_KW,
            einstellungen=self.einstellungen(anlage.id), kontingent=kontingent().stand(eigentuemer, ART),
            # Stand der Messwerte (5-Minuten-Schritt): ändert sich nur mit ihnen
            zeitpunkt=live.zeitpunkt.astimezone(config.ZEITZONE) if not live.veraltet else _jetzt())

    def befehle(self, alt: WallboxEinstellungen, neu: WallboxEinstellungen) -> int:
        return 0 if alt == neu else 1

    async def anwenden(self, anlage: Anlage, neu: WallboxEinstellungen) -> None:
        heute = self._heute()
        for schluessel in [s for s in self.speicher if s[1] != heute]:   # Vortage verfallen
            del self.speicher[schluessel]
        self.speicher[(anlage.id, heute)] = neu


class HuaweiWallbox:
    """Huawei: keine Schnittstelle für Wallboxen. Kein Abruf, kein Steuerbefehl."""

    async def status(self, anlage: Anlage, eigentuemer: str) -> WallboxStatus:
        return WallboxStatus(anlage_id=anlage.id, unterstuetzt=False, hinweis=HINWEIS_HUAWEI, demo=False,
                             zustand="unbekannt", leistung_kw=None, energie_heute_kwh=None,
                             sonnenanteil_heute_prozent=None, nennleistung_kw=None, mindestleistung_kw=None,
                             einstellungen=None, kontingent=None, zeitpunkt=_jetzt())

    def befehle(self, alt: WallboxEinstellungen, neu: WallboxEinstellungen) -> int:
        return 0 if alt == neu else 1

    async def anwenden(self, anlage: Anlage, neu: WallboxEinstellungen) -> None:
        raise NichtUnterstuetzt()


# ------------------------------------------------------------------ Abhängigkeiten

AngemeldeterKunde = Annotated[auth.Kunde, Depends(auth.angemeldeter_kunde)]


async def _quelle(request: Request) -> DatenquelleMitCache:
    """Wie main._quelle: Datenquelle der App; ohne Lebenszyklus (Tests) beim ersten Aufruf angelegt."""
    quelle = getattr(request.app.state, "quelle", None)
    if quelle is None:
        quelle = request.app.state.quelle = DatenquelleMitCache(datenquelle_aus_config(),
                                                                monate_je_tag=config.VERLAUF_MONATE_JE_TAG)
    return quelle


Quelle = Annotated[DatenquelleMitCache, Depends(_quelle)]


async def _abrufen(aufruf: Awaitable[T], anlage_id: str) -> T:
    """Fehler der Datenquelle wie in main.py übersetzen: unbekannt → 404, gestört → 503."""
    try:
        return await aufruf
    except HTTPException:
        raise
    except KeyError:
        raise HTTPException(404, NICHT_GEFUNDEN) from None
    except Exception:
        log.exception("Wallbox: Datenquelle gestört (Anlage %r)", anlage_id)
        raise HTTPException(503, NICHT_ERREICHBAR) from None


async def _ladestation(anlage_id: str, kunde: AngemeldeterKunde, quelle: Quelle) -> Anlage:
    """Eigene Anlage mit Ladestation. Fremde wie unbekannte → 404 (von außen nicht unterscheidbar)."""
    if not kunde.sieht(anlage_id):
        raise HTTPException(404, NICHT_GEFUNDEN)
    anlage = await _abrufen(quelle.anlage(anlage_id), anlage_id)
    if anlage.hat_ladestation is not True:
        raise HTTPException(404, KEINE_WALLBOX)
    return anlage


Ladestation = Annotated[Anlage, Depends(_ladestation)]


async def _steuerung(request: Request, quelle: Quelle) -> WallboxSteuerung:
    if config.DATENQUELLE == "demo":
        speicher = getattr(request.app.state, "wallbox_demo", None)
        if speicher is None:
            speicher = request.app.state.wallbox_demo = {}
        return DemoWallbox(quelle, speicher)
    return HuaweiWallbox()


Steuerung = Annotated[WallboxSteuerung, Depends(_steuerung)]


def _sperre(request: Request, anlage_id: str) -> asyncio.Lock:
    """Ein Lock je Anlage: zwei gleichzeitige Änderungen zählen und wirken nacheinander."""
    sperren = getattr(request.app.state, "wallbox_sperren", None)
    if sperren is None:
        sperren = request.app.state.wallbox_sperren = {}
    return sperren.setdefault(anlage_id, asyncio.Lock())


def _erstatten(benutzer: str, anzahl: int) -> None:
    """Zurückbuchen, wenn der Befehl nicht hinausging; ein Fehler dabei kostet nur Kontingent."""
    try:
        kontingent().erstatten(benutzer, ART, anzahl)
    except Exception:
        log.exception("Wallbox: Kontingent nicht zurückgebucht")


def _ab_uhrzeit(zeitpunkt: datetime) -> str:
    ortszeit = zeitpunkt.astimezone(config.ZEITZONE)
    return f"{ortszeit.hour}:{ortszeit.minute:02d}"


# ------------------------------------------------------------------ API

router = APIRouter(prefix="/api", tags=["Wallbox"])


@router.get("/anlagen/{anlage_id}/wallbox")
async def wallbox_status(anlage: Ladestation, steuerung: Steuerung, kunde: AngemeldeterKunde) -> WallboxStatus:
    return await _abrufen(steuerung.status(anlage, kunde.benutzer), anlage.id)


@router.put("/anlagen/{anlage_id}/wallbox/einstellungen")
async def wallbox_einstellen(eingabe: WallboxEingabe, request: Request, anlage: Ladestation, steuerung: Steuerung,
                             kunde: AngemeldeterKunde) -> WallboxAntwort:
    """Prüfen, bei Gleichheit nichts tun; sonst Kontingent zählen, dann anwenden (ein Befehl je Änderung)."""
    async with _sperre(request, anlage.id):
        status = await _abrufen(steuerung.status(anlage, kunde.benutzer), anlage.id)
        if (not status.unterstuetzt or status.einstellungen is None or status.mindestleistung_kw is None
                or status.nennleistung_kw is None):
            raise HTTPException(409, NICHT_STEUERBAR)
        neu = einstellungen_pruefen(eingabe, status.mindestleistung_kw, status.nennleistung_kw)
        anzahl = steuerung.befehle(status.einstellungen, neu)
        if neu == status.einstellungen or anzahl == 0:
            return WallboxAntwort(geaendert=False, status=status)
        try:
            kontingent().verbrauchen(kunde.benutzer, ART, anzahl)
        except TagesgrenzeErreicht as fehler:
            warten = max(1, math.ceil((fehler.stand.neu_ab - config.jetzt()).total_seconds()))
            raise HTTPException(429, KEINE_AENDERUNG.format(uhr=_ab_uhrzeit(fehler.stand.neu_ab)),
                                headers={"Retry-After": str(warten)}) from None
        except Exception:   # Zähler nicht lesbar: kein Befehl ohne Zählung
            log.exception("Wallbox: Kontingent nicht gezählt (Anlage %r)", anlage.id)
            raise HTTPException(503, NICHT_ERREICHBAR) from None
        try:
            await steuerung.anwenden(anlage, neu)
        except NichtUnterstuetzt:
            _erstatten(kunde.benutzer, anzahl)
            raise HTTPException(409, NICHT_STEUERBAR) from None
        except BefehlNichtGesendet:
            _erstatten(kunde.benutzer, anzahl)
            log.warning("Wallbox: Befehl nicht gesendet (Anlage %r), Kontingent zurückgebucht", anlage.id)
            raise HTTPException(503, NICHT_ERREICHBAR) from None
        except Exception:   # unklar, ob der Befehl hinausging: zählt (vorsichtig gegenüber Huawei)
            log.exception("Wallbox: Befehl gescheitert (Anlage %r)", anlage.id)
            raise HTTPException(503, NICHT_ERREICHBAR) from None
        status = await _abrufen(steuerung.status(anlage, kunde.benutzer), anlage.id)
        return WallboxAntwort(geaendert=True, status=status)
