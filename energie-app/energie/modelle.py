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
    # Gemeinschaft (B1): Huawei SmartAssistant vorhanden (Huawei: devTypeId 23070 in der Geräteliste);
    # None = Geräteliste unbekannt
    hat_smartassistant: bool | None = None
    # Gemeinschaft (B1): Ladestation bekannt, zeigt den Tab Wallbox (Huawei: devTypeId 45577 oder 45578).
    # hat_wallbox bleibt „Ladewerte vorhanden“.
    hat_ladestation: bool | None = None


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
    # Gemeinschaft (B1), optional, None = unbekannt: in den Speicher geladen bzw. aus ihm entladen
    # (Huawei chargeCap/dischargeCap), Ladeenergie der Wallbox und davon Sonnenstrom (Netzbezug zählt
    # zuerst fürs Auto: Σ max(wallbox − bezug; 0)·Δt)
    speicher_laden_kwh: float | None = None
    speicher_entladen_kwh: float | None = None
    wallbox_kwh: float | None = None
    wallbox_sonne_kwh: float | None = None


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
    # Gemeinschaft (B1): „Damit wäre 2026 Gold erreichbar gewesen, geschätzt.“, nur wenn die Untergrenze
    # des Speicher-Hebels eine höhere Stufe der Unabhängigkeit erreicht
    stufen_zeile: str | None = None


# ------------------------------------------------- Gemeinschaft (B1): Stufen, Vergleich (VERTRAG-GEMEINSCHAFT 4.2)

KategorieSchluessel = Literal["unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft", "lebensleistung",
                              "solar_laden"]
StufenSchluessel = Literal["bronze", "silber", "gold", "platin", "diamant"]


class Vergleichsband(BaseModel):
    gruppe: Literal["mit_speicher", "ohne_speicher", "alle"]
    text: str | None = None             # "Top 20 % aller Anlagen" | "Obere Hälfte der Anlagen mit Speicher" | None
    band_prozent: int | None = None     # 1, 2, 5, 10, 15, 20, 25, 30, 40, sonst None
    obere_haelfte: bool = False         # 40 < r ≤ 50
    median_text: str | None = None      # nur unter dem Median, nur im Detail
    gruppe_gerundet: int                # Anlagen der Gruppe, auf 10 gerundet
    stand: date                         # Montag der Quantil-Tabelle
    erklaerung: str                     # Satz fürs „i“


class Hebel(BaseModel):
    art: Literal["verhalten", "speicher", "smartassistant", "nachbarstrom"]
    produkt: bool                       # True: entfällt, wenn der Kunde „Hinweise auf Angebote“ aus hat
    text: str                           # fertiger Satz
    von: float | None = None            # Untergrenze der Schätzung (Einheit der Kategorie)
    bis: float | None = None
    stufe: StufenSchluessel | None = None   # Stufe der Untergrenze; None = nur Prozent
    annahmen: str | None = None         # Satz fürs „i“
    aktion: Literal["beratung", "nachbarstrom", "wallbox"] | None = None
    beratung_text: str | None = None    # vorbefüllter, sichtbarer Text fürs Kontaktformular


class Jahreswert(BaseModel):
    zeitraum: str                       # "2025" | "2025-26"
    zeitraum_text: str                  # "2025" | "Winter 2025/26"
    stufe: StufenSchluessel | None = None
    wert_text: str | None = None        # "61,6 %"


class Kategorie(BaseModel):
    schluessel: KategorieSchluessel
    name: str
    untertitel: str
    erklaerung: str                     # fürs „i“: Erklärung, Schwellen, Datenstand
    zeitraum: str                       # "laufend" | "2026" | "2025-26" | "gesamt"
    zeitraum_text: str                  # "Letzte 12 Monate" | "2026" | "Winter 2025/26" | "Seit April 2025"
    einheit: Literal["%", "Sonnenjahre"]
    wert: float | None = None           # 1 Nachkommastelle, 2 an der Schwelle; None = kein Wert
    wert_text: str | None = None        # "62,6 %" | "1,8 Sonnenjahre"
    stufe: StufenSchluessel | None = None   # None = noch keine Stufe
    stufe_nummer: int = 0               # 0 bis 5
    vorlaeufig: bool = False
    naechste: StufenSchluessel | None = None
    abstand: float | None = None        # Schwelle der nächsten Stufe minus angezeigter Wert
    fortschritt_text: str | None = None
    zustand_text: str | None = None
    zusatz_text: str | None = None
    hoechste: StufenSchluessel | None = None    # nur wenn höher als stufe (laufend gesunken)
    hoechste_seit: date | None = None
    skala: list[float] = []             # die 5 Schwellen
    skala_position: float | None = None     # 0 bis 6
    vergleich: list[Vergleichsband] = []    # [0] = Gruppe der Übersicht, [1] = "alle" fürs Detail
    vergleich_hinweis: str | None = None
    hebel: list[Hebel] = []             # höchstens 2, davon höchstens 1 mit produkt=True
    verlauf: list[Jahreswert] = []      # abgeschlossene Jahre bzw. Saisons, neueste zuerst


class Stufen(BaseModel):
    stand: date                         # letzter Tag der Daten (gestern)
    kategorien: list[Kategorie]         # Reihenfolge wie KategorieSchluessel; solar_laden nur mit Ladewerten


class VergleichFolie(BaseModel):
    kategorie: KategorieSchluessel | None = None    # None bei der gemeinsamen Leistung
    gross: str                          # "Top 20 %" | "2,7 GWh"
    zeile: str
    klein: str


# ------------------------------------------------- Gemeinschaft (B1): GEA (VERTRAG-GEMEINSCHAFT 4.3)

class GeaDatenstand(BaseModel):
    daten_bis: date | None = None       # letzter Tag mit vollständigen Werten aller Zählpunkte
    werte_bis: date | None = None       # letzter Tag mit irgendeinem Wert
    endgueltig_bis: date | None = None  # letztes endgültiges Monatsende
    quelle: Literal["energiedatenreport", "viertelstundenexport", "monatsreport", "ecprofiledata", "demo"]
    eingelesen_am: datetime
    hinweis: str | None = None          # z. B. "Dezember noch vorläufig."


class Gea(BaseModel):
    name: str                           # vom Betreiber freigegebener Anzeigename, nie der EDA-Gemeinschaftsname
    aktiv_seit: date
    wohnungen: int
    aufteilung: Literal["dynamisch", "statisch"]
    messkonzept: Literal["huawei_hinter_allgemeinzaehler", "huawei_im_vorzaehlerfeld", "unbekannt"]
    rolle: Literal["betreiber"] = "betreiber"   # diese Runde nur Betreibersicht
    datenstand: GeaDatenstand


class GeaBilanz(BaseModel):             # ein Monat oder ein Jahr, alle Werte laut Netzbetreiber (EDA)
    von: date
    bis: date                           # einschließlich; im laufenden Zeitraum = werte_bis
    abgegeben_kwh: float
    abgegeben_geschaetzt: bool = False
    im_haus_genutzt_kwh: float
    ins_netz_kwh: float
    genutzt_prozent: float | None = None        # im_haus / abgegeben × 100, 1 Nachkommastelle
    verbrauch_wohnungen_kwh: float | None = None    # None bei weniger als 3 Wohnungen
    deckung_prozent: float | None = None        # im_haus / verbrauch_wohnungen × 100
    tage_mit_daten: int
    vollstaendig: bool


class GeaFakt(BaseModel):
    id: str
    text: str
    quelle: str
    url: str


class GeaJahr(BaseModel):
    jahr: int
    gea: Gea
    summe: GeaBilanz                    # 1.1. bis 31.12. bzw. bis werte_bis
    monate: list[GeaBilanz]             # je Kalendermonat mit Daten
    bester_monat: GeaBilanz | None = None   # nach im_haus_genutzt_kwh
    fakten: list[GeaFakt] = []          # nur die, die für `jahr` gelten
    fusszeile: str


# ------------------------------------------------- Gemeinschaft (B1): SmartAssistant (VERTRAG-GEMEINSCHAFT 4.4)

class SmartAssistantKarte(BaseModel):
    art: Literal["vorhanden", "heizstab", "ohne_zahl"]
    titel: str
    zeilen: list[str]                   # fertige Sätze
    zeilen_waermepumpe: list[str] = []  # nur art "heizstab": ersetzt `zeilen` bei „Mit Wärmepumpe“
    von_kwh: float | None = None        # Heizstab ein/aus, auf 10 kWh gerundet
    bis_kwh: float | None = None        # Heizstab geregelt
    eur_zeile: str | None = None        # erst zeigen, wenn der Kunde „Mit Strom“ gewählt hat
    eur_hinweis: str | None = None      # solange er nichts gewählt hat
    foerderung: str | None = None       # nur mit Text, Quelle und gültigem Enddatum
    annahmen: str | None = None
    beratung_text: str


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
    # Gemeinschaft (B1), optional: Stufen (None, solange die Einblicke vorläufig sind), SmartAssistant-Karte,
    # GEA des laufenden Kalenderjahres
    stufen: Stufen | None = None
    smartassistant: SmartAssistantKarte | None = None
    gea: GeaJahr | None = None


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
    # Gemeinschaft (B1), optional: Stufen des Kalenderjahres (Winter: Saison, die im Jahr endete), Hinweis
    # solange das Jahr läuft, höchstens eine Schätzzeile, Vergleichsfolie (Band oder gemeinsame Leistung), GEA
    stufen: list[Kategorie] = []
    stufen_hinweis: str | None = None
    stufen_schaetzung: str | None = None
    vergleich_band: VergleichFolie | None = None
    vergleich_gemeinsam: VergleichFolie | None = None
    gea: GeaJahr | None = None


# ------------------------------------------------- Hilfen für die Datenquellen (optional)

def bilanz_berechnen(datum: date, pv_kwh: float, verbrauch_kwh: float,
                     netz_bezug_kwh: float, einspeisung_kwh: float, *,
                     speicher_laden: float | None = None, speicher_entladen: float | None = None,
                     wallbox: float | None = None, wallbox_sonne: float | None = None) -> Tagesbilanz:
    """Tagesbilanz aus den vier Grundwerten, abgeleitete Werte nach den Formeln oben.

    Ohne PV-Ertrag bzw. ohne Verbrauch sind die Quoten 0. Messungenauigkeiten
    (z. B. Einspeisung > PV) ergeben keine negativen Werte und nie über 100 %.
    Die vier optionalen Werte (Gemeinschaft, B1) werden unverändert übernommen, negative als 0.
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
        speicher_laden_kwh=_nicht_negativ(speicher_laden),
        speicher_entladen_kwh=_nicht_negativ(speicher_entladen),
        wallbox_kwh=_nicht_negativ(wallbox),
        wallbox_sonne_kwh=_nicht_negativ(wallbox_sonne),
    )


def _nicht_negativ(wert: float | None) -> float | None:
    return None if wert is None else max(wert, 0.0)


def _summe_oder_none(tage: list[Tagesbilanz], feld: str) -> float | None:
    """Summe eines optionalen Feldes, nur wenn jeder Tag einen Wert hat (sonst und ohne Tage None)."""
    werte = [getattr(t, feld) for t in tage]
    if not werte or any(w is None for w in werte):
        return None
    return sum(werte)


def bilanz_summe(datum: date, tage: list[Tagesbilanz]) -> Tagesbilanz:
    """Summe mehrerer Tage (z. B. Monatsverlauf.summe mit datum = 1. des Monats), Quoten neu berechnet."""
    return bilanz_berechnen(
        datum,
        pv_kwh=sum(t.pv_kwh for t in tage),
        verbrauch_kwh=sum(t.verbrauch_kwh for t in tage),
        netz_bezug_kwh=sum(t.netz_bezug_kwh for t in tage),
        einspeisung_kwh=sum(t.einspeisung_kwh for t in tage),
        speicher_laden=_summe_oder_none(tage, "speicher_laden_kwh"),
        speicher_entladen=_summe_oder_none(tage, "speicher_entladen_kwh"),
        wallbox=_summe_oder_none(tage, "wallbox_kwh"),
        wallbox_sonne=_summe_oder_none(tage, "wallbox_sonne_kwh"),
    )
