"""Abrechnung aus dem EDA-Energiedatenreport.

Der Report wird als CSV aus dem EDA-Portal exportiert. Weil die Spalten je
nach Export unterschiedlich heißen können, wird hier ein einfaches Format
erwartet (Trennzeichen ; oder ,):

    zaehlpunkt;von;bis;kwh
    AT00…;2026-10-01;2026-10-31;123,4

"kwh" ist die dem Abnehmer zugeteilte, geteilte Menge im Zeitraum.
Rechnungen werden im Namen des Erzeugers erstellt (Vollmacht).
"""
import csv
import io
from dataclasses import dataclass
from datetime import date, timedelta

from .config import ZAHLUNGSZIEL_TAGE
from .zaehlpunkt import normalisieren


@dataclass
class Zeile:
    zaehlpunkt: str
    von: date
    bis: date
    kwh: float


def _zahl(text: str) -> float:
    text = text.strip().replace(" ", "")
    if "," in text and "." in text:
        text = text.replace(".", "")
    return float(text.replace(",", "."))


def _datum(text: str) -> date:
    text = text.strip()
    if "." in text:
        t, m, j = text.split(".")
        return date(int(j), int(m), int(t))
    return date.fromisoformat(text)


def report_einlesen(inhalt: str) -> list[Zeile]:
    dialekt = ";" if inhalt.count(";") >= inhalt.count(",") / 2 else ","
    leser = csv.DictReader(io.StringIO(inhalt.lstrip("﻿")), delimiter=dialekt)
    spalten = {(s or "").strip().lower(): s for s in (leser.fieldnames or [])}
    fehlend = {"zaehlpunkt", "von", "bis", "kwh"} - spalten.keys()
    if fehlend:
        raise ValueError(f"Spalten fehlen: {', '.join(sorted(fehlend))}")
    zeilen = []
    for nr, z in enumerate(leser, start=2):
        try:
            zeilen.append(Zeile(
                zaehlpunkt=normalisieren(z[spalten["zaehlpunkt"]]),
                von=_datum(z[spalten["von"]]),
                bis=_datum(z[spalten["bis"]]),
                kwh=_zahl(z[spalten["kwh"]]),
            ))
        except (ValueError, KeyError) as e:
            raise ValueError(f"Zeile {nr}: {e}") from e
    return zeilen


@dataclass
class Betrag:
    netto: float
    ust: float
    brutto: float


def berechnen(kwh: float, preis_ct_kwh: float, ust_satz: float) -> Betrag:
    netto = round(kwh * preis_ct_kwh / 100, 2)
    ust = round(netto * ust_satz, 2)
    return Betrag(netto, ust, round(netto + ust, 2))


def faelligkeit(rechnungsdatum: date) -> date:
    return rechnungsdatum + timedelta(days=ZAHLUNGSZIEL_TAGE)


def preis_fuer(g, tag: date) -> float:
    """Preis einer Gruppe, der an einem Tag gilt. Eine angekündigte Änderung gilt ab ihrem Stichtag."""
    if g.preis_neu_ab and g.preis_neu_ct_kwh is not None and tag >= g.preis_neu_ab:
        return g.preis_neu_ct_kwh
    return g.preis_ct_kwh


def rechnungsnummer(gruppe_id: int, abnehmer_id: int, bis: date) -> str:
    return f"NS-{gruppe_id:04d}-{abnehmer_id:05d}-{bis:%Y%m}"


def freie_nummer(s, tabelle, basis: str) -> str:
    """Rechnungsnummer, die es noch nicht gibt: basis, sonst basis-2, basis-3 … (z. B. zwei Teilzeiträume,
    die im selben Monat enden, oder eine Neuausstellung nach einem Storno)."""
    from sqlmodel import select
    nummer, i = basis, 2
    while s.exec(select(tabelle).where(tabelle.nummer == nummer)).first():
        nummer, i = f"{basis}-{i}", i + 1
    return nummer


def zeitraum_text(von: date, bis: date) -> str:
    return f"{von:%d.%m.%Y}–{bis:%d.%m.%Y}"


def storno_snapshot(original: str, nummer: str, datum: date) -> str:
    """Inhalt der Stornorechnung: wie das Original, Mengen und Beträge negativ, mit Bezug."""
    import json
    sn = json.loads(original)
    for pos in sn.get("positionen", []):
        pos["betrag"] = -pos["betrag"]
        if isinstance(pos.get("menge"), (int, float)):
            pos["menge"] = -pos["menge"]
        if pos.get("menge_text"):
            pos["menge_text"] = "-" + pos["menge_text"]
    for feld in ("netto", "ust", "brutto"):
        sn[feld] = -sn[feld]
    sn["storno_zu"] = {"nummer": nummer, "datum": f"{datum:%d.%m.%Y}"}
    return json.dumps(sn, ensure_ascii=False)
