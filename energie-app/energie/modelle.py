"""Datenmodell der Energie-App (verbindlich laut VERTRAG.md und VERTRAG-WOW.md).

Einheiten: Leistung in kW, Energie in kWh, Prozent 0–100, Zeit als zeitzonenbewusstes
datetime (Europe/Vienna). Alle Leistungen positiv, die Richtung steckt im Feldnamen.
Geldbeträge in Euro, CO2 in kg (Einblicke, Jahresrückblick: alles Schätzungen, siehe Annahmen).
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
    # VERTRAG-WOW: Standort nur auf Ortsebene (für Sonnenstand und Szene), None = unbekannt
    breitengrad: float | None = None
    laengengrad: float | None = None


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


# ------------------------------------------------- Einblicke und Jahresrückblick (VERTRAG-WOW.md)

class Annahmen(BaseModel):
    bezugspreis_eur_kwh: float          # z. B. 0.30
    einspeiseverguetung_eur_kwh: float  # z. B. 0.08
    co2_kg_kwh: float | None            # None: kein belegter Faktor → CO2 wird nicht gezeigt
    co2_quelle: str | None              # Kurzquelle mit Jahr, z. B. "Umweltbundesamt 2025"
    hinweis: str                        # ein Satz für die UI


class Abzeichen(BaseModel):
    id: str
    titel: str                  # "Erste Megawattstunde"
    text: str                   # was man dafür tut / getan hat
    icon: Literal["sonne", "blitz", "haus", "batterie", "auto", "krone", "flamme", "blatt", "stern", "schneeflocke"]
    erreicht: bool
    erreicht_am: date | None
    fortschritt: float          # 0..1


class Tipp(BaseModel):
    id: str
    art: Literal["jetzt_verbrauchen", "speicher_voll", "speicher_abends", "speicher_nachruesten", "nachbarstrom", "info"]
    titel: str
    text: str
    link: str | None = None     # z. B. Nachbarstrom-Anmeldung
    link_text: str | None = None


class SpeicherPotenzial(BaseModel):     # nur für Anlagen ohne Speicher
    groesse_kwh: float                  # vorgeschlagene Größe
    zeitraum_tage: int                  # ausgewertete Tage
    mehr_eigenverbrauch_kwh_jahr: float  # hochgerechnet
    ersparnis_eur_jahr: float           # mehr_eigenverbrauch × (bezugspreis − einspeisevergütung)
    autarkie_vorher_prozent: float
    autarkie_nachher_prozent: float


class Einblicke(BaseModel):
    datum: date
    vorteil_heute_eur: float            # eigenverbrauch × bezugspreis + einspeisung × vergütung
    vorteil_monat_eur: float
    vorteil_jahr_eur: float             # laufendes Kalenderjahr
    co2_heute_kg: float | None          # pv × co2_kg_kwh
    co2_jahr_kg: float | None
    rekord_tag: Tagesbilanz | None      # bester PV-Tag (seit Inbetriebnahme, höchstens 24 Monate zurück)
    heute_ist_rekord: bool
    serie_tage: int                     # Tage in Folge bis gestern mit Autarkie ≥ 50 %
    abzeichen: list[Abzeichen]
    tipps: list[Tipp]                   # 0–3, wichtigster zuerst
    speicher_potenzial: SpeicherPotenzial | None
    annahmen: Annahmen


class Jahresrueckblick(BaseModel):
    jahr: int
    bis: date                           # letzter berücksichtigter Tag
    tage_mit_daten: int
    summe: Tagesbilanz                  # datum = 1.1.
    monate: list[Tagesbilanz]           # je Monat mit Daten, datum = 1. des Monats
    # Design-Runde: PV-Ertrag (kWh, 2 Nachkommastellen) je Kalendertag vom 1.1. bis `bis`, genau ein Wert
    # je Tag in Datumsfolge (tage[i] = 1.1. + i Tage); None = keine Daten (vor der Inbetriebnahme, fehlend)
    tage: list[float | None]
    bester_tag: Tagesbilanz | None      # höchster PV-Ertrag
    bester_monat: Tagesbilanz | None
    autarkster_tag: Tagesbilanz | None
    vorteil_eur: float
    co2_kg: float | None
    vorjahr_pv_kwh: float | None        # nur wenn das Vorjahr vollständig vorliegt
    annahmen: Annahmen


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
