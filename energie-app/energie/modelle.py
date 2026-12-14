"""Datenmodell der Energie-App (verbindlich laut VERTRAG.md).

Einheiten: Leistung in kW, Energie in kWh, Prozent 0–100, Zeit als zeitzonenbewusstes
datetime (Europe/Vienna). Alle Leistungen positiv, die Richtung steckt im Feldnamen.
"""
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel

# LiveWerte.veraltet ist True, wenn die Werte älter sind als das.
VERALTET_NACH = timedelta(minutes=15)


class Anlage(BaseModel):
    id: str                 # interne ID, Demo: "demo-1"
    name: str               # "Familie Muster, Rankweil"
    ort: str
    leistung_kwp: float
    speicher_kwh: float | None
    hat_wallbox: bool
    inbetriebnahme: date


class LiveWerte(BaseModel):
    zeitpunkt: datetime
    pv_kw: float
    haus_kw: float          # Hausverbrauch ohne Wallbox
    netz_bezug_kw: float
    netz_einspeisung_kw: float
    speicher_laden_kw: float
    speicher_entladen_kw: float
    speicher_soc: float | None
    wallbox_kw: float | None
    veraltet: bool          # True, wenn Werte älter als 15 min


class Zeitpunkt(BaseModel):   # ein 5-Minuten- oder Stundenwert
    zeit: datetime
    pv_kw: float
    haus_kw: float
    netz_bezug_kw: float
    netz_einspeisung_kw: float
    speicher_soc: float | None
    wallbox_kw: float | None = None   # None: keine Wallbox oder Quelle liefert keine Werte


class Tagesbilanz(BaseModel):
    datum: date
    pv_kwh: float
    verbrauch_kwh: float      # Haus + Wallbox
    netz_bezug_kwh: float
    einspeisung_kwh: float
    eigenverbrauch_kwh: float  # pv - einspeisung
    autarkie_prozent: float   # (verbrauch - bezug)/verbrauch*100
    eigenverbrauch_prozent: float  # eigenverbrauch/pv*100


class Tagesverlauf(BaseModel):
    datum: date
    punkte: list[Zeitpunkt]
    bilanz: Tagesbilanz


class Monatsverlauf(BaseModel):  # jahr, monat; tage = Tagesbilanz je Tag bis heute
    jahr: int
    monat: int
    tage: list[Tagesbilanz]
    summe: Tagesbilanz        # datum = 1. des Monats


class Meldung(BaseModel):
    id: str
    zeit: datetime
    stufe: Literal["info", "warnung", "stoerung"]
    titel: str
    text: str
    erledigt: bool


# ------------------------------------------------- Hilfen für die Datenquellen (optional)

def bilanz_berechnen(datum: date, pv_kwh: float, verbrauch_kwh: float,
                     netz_bezug_kwh: float, einspeisung_kwh: float) -> Tagesbilanz:
    """Tagesbilanz aus den vier Grundwerten, abgeleitete Werte nach den Formeln oben.

    Ohne PV-Ertrag bzw. ohne Verbrauch sind die Quoten 0. Messungenauigkeiten
    (z. B. Einspeisung > PV) ergeben keine negativen Werte und nie über 100 %.
    """
    eigenverbrauch = max(pv_kwh - einspeisung_kwh, 0.0)
    autarkie = (verbrauch_kwh - netz_bezug_kwh) / verbrauch_kwh * 100 if verbrauch_kwh > 0 else 0.0
    eigenquote = eigenverbrauch / pv_kwh * 100 if pv_kwh > 0 else 0.0
    return Tagesbilanz(
        datum=datum, pv_kwh=pv_kwh, verbrauch_kwh=verbrauch_kwh,
        netz_bezug_kwh=netz_bezug_kwh, einspeisung_kwh=einspeisung_kwh,
        eigenverbrauch_kwh=eigenverbrauch,
        autarkie_prozent=min(max(autarkie, 0.0), 100.0),
        eigenverbrauch_prozent=min(max(eigenquote, 0.0), 100.0),
    )


def bilanz_summe(datum: date, tage: list[Tagesbilanz]) -> Tagesbilanz:
    """Summe mehrerer Tage (z. B. Monatsverlauf.summe mit datum = 1. des Monats), Quoten neu berechnet."""
    return bilanz_berechnen(
        datum,
        pv_kwh=sum(t.pv_kwh for t in tage),
        verbrauch_kwh=sum(t.verbrauch_kwh for t in tage),
        netz_bezug_kwh=sum(t.netz_bezug_kwh for t in tage),
        einspeisung_kwh=sum(t.einspeisung_kwh for t in tage),
    )
