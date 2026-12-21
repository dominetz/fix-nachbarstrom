"""Beispieldaten für die Kunden-App (DATENQUELLE=demo). Keine echten Kunden.

Drei erfundene Anlagen, alle sieht der Demo-Kunde (demo/demo):
- "demo-1" (Familie Muster, Rankweil): 9,9 kWp nach Süden, Speicher 10 kWh, Wallbox,
  Huawei SmartAssistant.
- "demo-2" (Familie Beispiel, Feldkirch): 7,2 kWp nach Südwesten, ohne Speicher und ohne
  Wallbox, damit sich "Speicher nachrüsten" vorführen lässt. Andere Lastkurve: Familie mit
  Homeoffice (tagsüber mehr Grundlast, Kochen zu Mittag, mehr Wäsche).
- "demo-3" (Haus Sonnenhof, Götzis): 19,8 kWp nach Süden auf einem Mehrparteienhaus, Speicher
  15 kWh, hinter dem Allgemeinzähler. Der Überschuss geht über eine Gemeinschaftliche
  Erzeugungsanlage (GEA) an 6 Wohnungen; die Werte dazu erfindet gea.GeaDemo
  (VERTRAG-GEMEINSCHAFT.md 5.3 und 9.1). Last ist der Allgemeinstrom des Hauses.
Koordinaten der Anlagen nur auf Ortsebene. Alle Orte liegen im Rheintal, höchstens 6 km
auseinander, und teilen sich deshalb das Wetter des Tages (gleicher Zufallsgenerator).

Die Werte sind ausgedacht, aber plausibel und reproduzierbar: Jeder Tag kommt aus einem
Zufallsgenerator, dessen Startwert aus Anlage und Datum gebildet wird. Derselbe Tag liefert
also immer dieselben Werte, auch nach einem Neustart.

Modell je 5-Minuten-Schritt:
- PV: Sonnenstand am Ort der Anlage, Modulneigung und -ausrichtung je Anlage, Einstrahlung bei
  klarem Himmel, dazu das Wetter des Tages (klar, heiter, wechselhaft, bedeckt, Nebel,
  Regen/Schnee) mit ziehenden Wolken. Im Winter wenig, im Sommer viel.
- Haus: Grundlast, Spitzen am Morgen, zu Mittag und am Abend, Geräte (Waschmaschine,
  Geschirrspüler, Trockner, Backofen, Wasserkocher …), im Winter mehr Licht.
- Wallbox (nur demo-1): an manchen Abenden lädt das Auto mit 11 kW.
- Speicher (demo-1 und demo-3): lädt mit Überschuss, entlädt für das Haus, SoC zwischen 10 und 100 %.
  Annahme: Die Wallbox wird nicht aus dem Speicher versorgt (übliche Einstellung, sonst
  wäre der Speicher nach einer halben Stunde Autoladen leer).
- Netz: was fehlt, kommt aus dem Netz; was übrig bleibt, wird eingespeist.

In jedem Schritt gilt pv + entladen + bezug = haus + wallbox + laden + einspeisung
(Werte auf W gerundet). Die Tagesbilanz ist die Summe der 5-Minuten-Werte × 5/60 h,
ausgewertet mit modelle.bilanz_berechnen (Formeln in VERTRAG.md). Den Verbrauch kann man aus
den Punkten nachrechnen, wenn man wallbox_kw mitzählt (verbrauch = haus + wallbox).
Dazu die optionalen Tageswerte aus VERTRAG-GEMEINSCHAFT.md 4.1: Speicher laden und entladen
(ohne Speicher 0), Wallbox und davon Sonnenstrom Σ max(wallbox − bezug; 0) × 5/60 h (nur mit
Wallbox, sonst None: Netzbezug zählt zuerst für das Auto).

Rechenzeit: Ein Tag kostet einige Millisekunden. Einblicke und Jahresrückblick brauchen bis zu
24 Monate; deshalb merkt sich die Datenquelle die Bilanz jedes vergangenen Tages (die ändert
sich nicht mehr), und die Speicher-Rechenkette übernimmt den eben gerechneten Tag.
"""
import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from . import config
from .modelle import (Anlage, LiveWerte, Meldung, Monatsverlauf, Tagesbilanz, Tagesverlauf, Zeitpunkt,
                      bilanz_berechnen, bilanz_summe)

ZEITZONE = config.ZEITZONE   # Europe/Vienna
SCHRITT = timedelta(minutes=5)
STUNDEN_JE_SCHRITT = 5 / 60

ANLAGE = Anlage(
    id="demo-1",
    name="Familie Muster, Rankweil",
    ort="Rankweil",
    leistung_kwp=9.9,
    speicher_kwh=10.0,
    hat_wallbox=True,
    inbetriebnahme=date(2025, 4, 23),
    breitengrad=47.27,
    laengengrad=9.64,
    hat_smartassistant=True,     # Gemeinschaft (B1): VERTRAG-GEMEINSCHAFT.md 9.1
    hat_ladestation=True,
)
ANLAGE_2 = Anlage(
    id="demo-2",
    name="Familie Beispiel, Feldkirch",
    ort="Feldkirch",
    leistung_kwp=7.2,
    speicher_kwh=None,
    hat_wallbox=False,
    inbetriebnahme=date(2024, 9, 3),
    breitengrad=47.24,
    laengengrad=9.60,
    hat_smartassistant=False,
    hat_ladestation=False,
)
# Gemeinschaft (B1): Mehrparteienhaus mit GEA, der Kunde ist Betreiber (VERTRAG-GEMEINSCHAFT.md 9.1)
ANLAGE_3 = Anlage(
    id="demo-3",
    name="Haus Sonnenhof, Götzis",
    ort="Götzis",
    leistung_kwp=19.8,
    speicher_kwh=15.0,
    hat_wallbox=False,
    inbetriebnahme=date(2025, 2, 14),
    breitengrad=47.33,
    laengengrad=9.63,
    hat_smartassistant=False,
    hat_ladestation=False,
)

# Standort und Dach von demo-1 (die Simulation rechnet seit jeher mit 47,3° N; die Anlage zeigt
# die Koordinaten des Ortes). demo-2 siehe _PROFIL_2.
BREITE = 47.3          # Grad Nord
LAENGE = 9.64          # Grad Ost
NEIGUNG = 30.0         # Dachneigung in Grad
AUSRICHTUNG = 180.0    # Azimut der Module in Grad (180 = Süd)
ALBEDO = 0.2           # Rückstrahlung des Bodens
# Verluste von Modul bis Netzanschluss (Leitungen, Verschmutzung, Wechselrichter).
# So gewählt, dass ein Jahr etwa 1.050 kWh je kWp ergibt (wie im Haupt-Repo angenommen).
WIRKUNGSGRAD = 0.88
WECHSELRICHTER_KW = 10.0

# Speicher (z. B. LUNA2000-10, bei demo-3 LUNA2000-15 mit derselben Leistung) und Wallbox von demo-1
SPEICHER_KW = 5.0      # höchste Lade- und Entladeleistung
SOC_MIN = 10.0
SOC_MAX = 100.0
SOC_ANFANG = 30.0      # Startwert der Rechenkette, siehe DemoDatenquelle._kette
WIRKUNGSGRAD_LADEN = 0.95
WIRKUNGSGRAD_ENTLADEN = 0.95
WALLBOX_KW = 11.0

# Wetterlagen: (Wolkenneigung, Lichtdurchlass einer Wolke). Je größer die Neigung,
# desto öfter steht eine Wolke vor der Sonne (logistische Funktion, siehe _durchlass).
WETTERLAGEN = {
    "klar": (-4.0, 0.35),
    "heiter": (-1.2, 0.35),
    "wechselhaft": (0.3, 0.30),
    "bedeckt": (6.0, 0.22),
    "nebel": (-3.0, 0.35),       # am Vormittag Nebel (siehe _Wetter.nebel_bis), danach klar
    "regen": (9.0, 0.10),        # im Winter Schnee: Module bleiben fast dunkel
}
# Häufigkeit der Wetterlagen je Monat in der Reihenfolge von WETTERLAGEN.
# Annahme, grob nach dem Klima im Rheintal (Hochnebel im Herbst und Winter).
HAEUFIGKEIT = {
    1: (20, 11, 15, 25, 15, 14),
    2: (25, 16, 18, 22, 8, 11),
    3: (24, 22, 25, 16, 3, 10),
    4: (24, 30, 27, 11, 0, 8),
    5: (18, 31, 30, 10, 0, 11),
    6: (22, 34, 27, 7, 0, 10),
    7: (27, 36, 24, 5, 0, 8),
    8: (26, 34, 24, 7, 0, 9),
    9: (27, 27, 20, 10, 7, 9),
    10: (20, 16, 18, 18, 17, 11),
    11: (15, 11, 15, 27, 18, 14),
    12: (15, 10, 15, 30, 15, 15),
}
# Monatsmittel der Lufttemperatur in Rankweil, °C (gerundet, für die Modultemperatur)
TEMPERATUR = {1: -0.5, 2: 0.8, 3: 5.0, 4: 9.0, 5: 13.5, 6: 17.0,
              7: 19.0, 8: 18.5, 9: 14.5, 10: 10.0, 11: 4.5, 12: 0.8}
WOLKEN_ERINNERUNG = 0.85   # wie stark die Bewölkung von einem 5-Minuten-Schritt zum nächsten nachwirkt


# ---------------------------------------------------------------------------
# Sonne und Wetter
# ---------------------------------------------------------------------------

def _utc(zeit: datetime) -> datetime:
    """Für Vergleiche: Bei gleicher tzinfo vergleicht Python sonst die Wanduhrzeit,
    das ist in der Nacht der Umstellung auf Winterzeit falsch."""
    return zeit.astimezone(timezone.utc)


@dataclass(frozen=True)
class _Wetter:
    art: str
    klarheit: float               # Klarheit der Luft an diesem Tag (Faktor um 1)
    nebel_bis: float | None       # Ortszeit in Stunden, bis dahin Nebel


def _wetter(rng: random.Random, datum: date) -> _Wetter:
    """Wetterlage des Tages. Muss als Erstes aus dem Wetter-Zufallsgenerator ziehen,
    damit meldungen() dieselbe Wetterlage wie die Simulation sieht."""
    art = rng.choices(list(WETTERLAGEN), weights=HAEUFIGKEIT[datum.month])[0]
    klarheit = rng.uniform(0.93, 1.02)
    nebel_bis = rng.uniform(10.5, 13.5) if art == "nebel" else None
    if art == "regen" and datum.month in (12, 1, 2):
        art = "schnee"
    return _Wetter(art, klarheit, nebel_bis)


def _durchlass(wetter: _Wetter, wolke: float, ortsstunde: float) -> float:
    """Anteil des Klarhimmel-Lichts, der durchkommt (0..1). `wolke` ist ein normalverteiltes,
    zeitlich träges Rauschen; je nach Wetterlage schiebt es öfter oder seltener eine Wolke vor."""
    if wetter.art == "schnee":
        return 0.04
    if wetter.nebel_bis is not None and ortsstunde < wetter.nebel_bis:
        return 0.12
    neigung, wolken_durchlass = WETTERLAGEN[wetter.art]
    bedeckung = 1 / (1 + math.exp(-(3 * wolke + neigung)))
    return 1 - bedeckung * (1 - wolken_durchlass)


def _sonne(profil: "_Profil", zeit_utc: datetime, deklination: float,
           zeitgleichung_min: float) -> tuple[float, float]:
    """Sonnenhöhe (Sinus) und Azimut (Bogenmaß, von Nord über Ost) am Ort der Anlage."""
    stunden = zeit_utc.hour + zeit_utc.minute / 60 + zeit_utc.second / 3600
    sonnenzeit = stunden + profil.laenge / 15 + zeitgleichung_min / 60
    stundenwinkel = math.radians(15 * (sonnenzeit - 12))
    breite = math.radians(profil.breite)
    sin_hoehe = (math.sin(breite) * math.sin(deklination)
                 + math.cos(breite) * math.cos(deklination) * math.cos(stundenwinkel))
    nord = math.sin(deklination) * math.cos(breite) - math.cos(deklination) * math.sin(breite) * math.cos(stundenwinkel)
    ost = -math.cos(deklination) * math.sin(stundenwinkel)
    return sin_hoehe, math.atan2(ost, nord)


def _einstrahlung_klar(profil: "_Profil", sin_hoehe: float, azimut: float) -> tuple[float, float]:
    """Einstrahlung bei klarem Himmel in W/m²: (auf die Modulebene, waagrecht).
    Direktstrahlung nach Meinel, Luftmasse nach Kasten/Young, Diffuslicht pauschal 10 %."""
    hoehe = math.degrees(math.asin(sin_hoehe))
    luftmasse = 1 / (sin_hoehe + 0.50572 * (hoehe + 6.07995) ** -1.6364)
    direkt = 1361 * 0.7 ** (luftmasse ** 0.678)
    diffus = 0.1 * direkt
    waagrecht = direkt * sin_hoehe + diffus
    neigung = math.radians(profil.neigung)
    cos_einfall = (sin_hoehe * math.cos(neigung)
                   + math.cos(math.asin(sin_hoehe)) * math.sin(neigung) * math.cos(azimut - math.radians(profil.ausrichtung)))
    modul = (direkt * max(cos_einfall, 0.0)
             + diffus * (1 + math.cos(neigung)) / 2
             + waagrecht * ALBEDO * (1 - math.cos(neigung)) / 2)
    return modul, waagrecht


@dataclass(frozen=True)
class _Sonnentag:
    """Was für alle Schritte eines Tages gleich ist."""
    deklination: float
    zeitgleichung: float     # Minuten
    temperatur: float        # Monatsmittel der Luft, °C

    @classmethod
    def fuer(cls, datum: date) -> "_Sonnentag":
        tag_im_jahr = datum.timetuple().tm_yday
        deklination = math.radians(23.44 * math.sin(2 * math.pi * (284 + tag_im_jahr) / 365))
        b = 2 * math.pi * (tag_im_jahr - 81) / 364
        zeitgleichung = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
        return cls(deklination, zeitgleichung, TEMPERATUR[datum.month])


def _pv_kw(profil: "_Profil", sonnentag: _Sonnentag, wetter: _Wetter, zeit_utc: datetime,
           ortsstunde: float, wolke: float) -> float:
    """PV-Leistung (kW) im Schritt ab `zeit_utc`, Sonnenstand in der Mitte des Schritts."""
    sin_hoehe, azimut = _sonne(profil, zeit_utc + SCHRITT / 2, sonnentag.deklination, sonnentag.zeitgleichung)
    if sin_hoehe <= 0.01:
        return 0.0
    modul_klar, waagrecht_klar = _einstrahlung_klar(profil, sin_hoehe, azimut)
    durchlass = _durchlass(wetter, wolke, ortsstunde)
    # Bei Wolken fehlt die Direktstrahlung, dann bringt die Dachneigung keinen Gewinn mehr
    direktanteil = min(max((durchlass - 0.3) / 0.7, 0.0), 1.0)
    modul = wetter.klarheit * durchlass * (direktanteil * modul_klar
                                           + (1 - direktanteil) * 0.95 * waagrecht_klar)
    luft = sonnentag.temperatur + 4 * math.sin(math.pi * (ortsstunde - 9) / 12)
    zelle = luft + 0.03 * modul
    pv = profil.anlage.leistung_kwp * modul / 1000 * profil.wirkungsgrad * (1 - 0.0037 * (zelle - 25))
    return min(max(pv, 0.0), profil.wechselrichter_kw)


# ---------------------------------------------------------------------------
# Haushalt und Wallbox
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Haushalt:
    grundlast: float
    spitzen: tuple[tuple[float, float, float], ...]        # (Mitte h, Breite h, Höhe kW)
    geraete: tuple[tuple[float, float, float], ...]        # (Beginn h, Ende h, kW), Ortszeit
    wallbox: tuple[float, float] | None                    # (Beginn h, Energie kWh)


def _winteranteil(datum: date) -> float:
    """1 Mitte Jänner, 0 Mitte Juli."""
    return (1 + math.cos(2 * math.pi * (datum.timetuple().tm_yday - 15) / 365.25)) / 2


class _Geraete:
    """Sammelt Geräteläufe als (Beginn, Ende, kW), Phasen nacheinander."""

    def __init__(self) -> None:
        self.liste: list[tuple[float, float, float]] = []

    def __call__(self, beginn: float, phasen: list[tuple[float, float]]) -> None:
        for minuten, kw in phasen:
            self.liste.append((beginn, beginn + minuten / 60, kw))
            beginn += minuten / 60


def _haushalt(rng: random.Random, datum: date) -> _Haushalt:
    """demo-1: Paar mit E-Auto, unter der Woche tagsüber außer Haus."""
    winter = _winteranteil(datum)
    wochenende = datum.weekday() >= 5
    if wochenende:
        spitzen = [(rng.uniform(8.0, 9.0), 0.9, 1.0), (rng.uniform(11.8, 12.5), 0.8, 1.3)]
    else:
        spitzen = [(rng.uniform(6.4, 6.9), 0.55, 0.9), (12.3, 0.6, 0.35)]
    spitzen.append((rng.uniform(18.4, 19.2), 1.3, 0.9 + 0.35 * winter))

    geraet = _Geraete()
    if rng.random() < 0.55:  # Waschmaschine, danach manchmal Trockner
        start = rng.uniform(9.0, 15.0) if wochenende else rng.uniform(8.0, 18.0)
        geraet(start, [(20, 2.0), (70, 0.25), (10, 0.5)])
        if rng.random() < 0.15 + 0.4 * winter:
            geraet(start + 1.8, [(90, 2.1)])
    if rng.random() < 0.8:   # Geschirrspüler am Abend
        geraet(rng.uniform(19.5, 21.5), [(25, 1.9), (65, 0.08), (20, 1.9)])
    if wochenende and rng.random() < 0.5:  # Backofen
        geraet(rng.choice([11.0, 17.5]), [(15, 2.5), (45, 0.9)])
    for _ in range(rng.randint(1, 3)):     # Wasserkocher
        geraet(rng.uniform(6.5, 21.0), [(5, 2.0)])

    wallbox = None
    if rng.random() < (0.15 if wochenende else 0.35):
        beginn = round(rng.uniform(17.25, 19.75) * 12) / 12   # auf 5 Minuten
        wallbox = (beginn, rng.uniform(8.0, 22.0))
    return _Haushalt(0.18 + 0.05 * winter, tuple(spitzen), tuple(geraet.liste), wallbox)


def _haushalt_2(rng: random.Random, datum: date) -> _Haushalt:
    """demo-2: Familie mit zwei Kindern, ein Elternteil im Homeoffice, kein E-Auto, etwa
    4.500 kWh im Jahr. Unter der Woche Computer und ein kleines Mittagessen, der Großteil fällt
    aber am Abend an (Kochen, Licht, Fernsehen, Geschirrspüler, oft auch die Wäsche)."""
    winter = _winteranteil(datum)
    wochenende = datum.weekday() >= 5
    if wochenende:
        spitzen = [(rng.uniform(8.3, 9.3), 0.9, 1.0), (rng.uniform(12.0, 12.6), 0.7, 1.2)]
    else:
        spitzen = [(rng.uniform(6.2, 6.6), 0.5, 0.8), (rng.uniform(12.0, 12.4), 0.4, 0.6)]
    spitzen.append((rng.uniform(18.8, 19.4), 1.5, 0.9 + 0.35 * winter))   # Kochen, Licht, Fernsehen

    geraet = _Geraete()
    if not wochenende:                      # Homeoffice: Computer und Bildschirme
        geraet(rng.uniform(7.8, 8.4), [(rng.uniform(480, 540), 0.1)])
    if rng.random() < 0.55:                 # Waschmaschine, danach manchmal Trockner
        start = rng.uniform(8.5, 11.5) if rng.random() < 0.4 else rng.uniform(17.0, 20.5)
        geraet(start, [(20, 2.0), (80, 0.2), (10, 0.5)])
        if rng.random() < 0.15 + 0.4 * winter:
            geraet(start + 1.9, [(100, 2.0)])
    if rng.random() < 0.85:                 # Geschirrspüler, meist nach dem Abendessen
        start = rng.uniform(13.0, 14.0) if rng.random() < 0.2 else rng.uniform(19.8, 21.5)
        geraet(start, [(25, 1.9), (70, 0.08), (20, 1.9)])
    if rng.random() < (0.5 if wochenende else 0.15):   # Backofen
        geraet(rng.choice([11.2, 17.6]), [(15, 2.5), (45, 0.9)])
    if rng.random() < 0.25:                 # Staubsauger
        geraet(rng.uniform(9.0, 17.0), [(25, 1.4)])
    for _ in range(rng.randint(1, 3)):      # Wasserkocher
        geraet(rng.uniform(6.2, 21.5), [(5, 2.0)])
    return _Haushalt(0.15 + 0.05 * winter, tuple(spitzen), tuple(geraet.liste), None)


# Gemeinschaft (B1): Allgemeinstrom von demo-3 nach VERTRAG-GEMEINSCHAFT.md 9.1
def _haushalt_3(rng: random.Random, datum: date) -> _Haushalt:
    """demo-3: Allgemeinstrom eines Mehrparteienhauses mit 6 Wohnungen (die Wohnungen selbst hängen
    an eigenen Zählern). Lift, Lüftung, Heizungspumpen und Router als Grundlast, im Winter mehr;
    Stiegenhauslicht von 18 bis 22 Uhr, im Winter bis 0,3 kW; in der Waschküche 0 bis 3
    Waschgänge zwischen 8 und 20 Uhr, je Gang wie die Waschmaschine von demo-1."""
    winter = _winteranteil(datum)
    geraet = _Geraete()
    geraet(18.0, [(240, 0.3 * winter)])
    for _ in range(rng.randint(0, 3)):
        geraet(rng.uniform(8.0, 18.3), [(20, 2.0), (70, 0.25), (10, 0.5)])
    return _Haushalt(0.30 + 0.10 * winter, (), tuple(geraet.liste), None)


def _hauslast(haushalt: _Haushalt, ortsstunde: float, rauschen: float) -> float:
    mitte = ortsstunde + 2.5 / 60
    last = haushalt.grundlast + rauschen
    for spitze, breite, hoehe in haushalt.spitzen:
        last += hoehe * math.exp(-(((mitte - spitze) / breite) ** 2))
    for beginn, ende, kw in haushalt.geraete:
        if beginn <= ortsstunde < ende:
            last += kw
    return max(last, 0.05)


# ---------------------------------------------------------------------------
# Anlagenprofile
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Profil:
    """Alles, was eine Demo-Anlage für die Simulation ausmacht."""
    anlage: Anlage
    breite: float                 # Grad Nord (Sonnenstand)
    laenge: float                 # Grad Ost
    neigung: float                # Dachneigung in Grad
    ausrichtung: float            # Azimut der Module in Grad (180 = Süd)
    wirkungsgrad: float           # Verluste von Modul bis Netzanschluss
    wechselrichter_kw: float
    haushalt: Callable[[random.Random, date], _Haushalt]
    wetter_saat: str              # Startwert-Teil des Wetters: gleicher Wert = gleiches Wetter
    meldung_praefix: str          # Anfang der Meldungs-IDs


_PROFIL_1 = _Profil(ANLAGE, BREITE, LAENGE, NEIGUNG, AUSRICHTUNG, WIRKUNGSGRAD, WECHSELRICHTER_KW,
                    _haushalt, wetter_saat="demo-1", meldung_praefix="demo")
# Südwestdach mit 25°, Wechselrichter 6 kW (bei 7,2 kWp kappt er an klaren Sommermittagen etwas).
_PROFIL_2 = _Profil(ANLAGE_2, 47.24, 9.60, 25.0, 215.0, 0.87, 6.0,
                    _haushalt_2, wetter_saat="demo-1", meldung_praefix="demo-2")
# Gemeinschaft (B1): Süddach mit 20°, Wechselrichter 17 kW (VERTRAG-GEMEINSCHAFT.md 9.1)
_PROFIL_3 = _Profil(ANLAGE_3, 47.33, 9.63, 20.0, 180.0, 0.87, 17.0,
                    _haushalt_3, wetter_saat="demo-1", meldung_praefix="demo-3")
PROFILE = {p.anlage.id: p for p in (_PROFIL_1, _PROFIL_2, _PROFIL_3)}


# ---------------------------------------------------------------------------
# Simulation eines Tages
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Schritt:
    zeit: datetime          # Beginn des 5-Minuten-Schritts, Europe/Vienna
    pv: float
    haus: float
    wallbox: float
    laden: float
    entladen: float
    bezug: float
    einspeisung: float
    soc: float | None       # am Ende des Schritts; None ohne Speicher


def _schrittzeiten(datum: date) -> list[datetime]:
    """5-Minuten-Raster von Mitternacht bis Mitternacht in UTC (23, 24 oder 25 Stunden)."""
    beginn = datetime.combine(datum, time(0), tzinfo=ZEITZONE).astimezone(timezone.utc)
    ende = datetime.combine(datum + timedelta(days=1), time(0), tzinfo=ZEITZONE).astimezone(timezone.utc)
    zeiten = []
    while beginn < ende:
        zeiten.append(beginn)
        beginn += SCHRITT
    return zeiten


def _simulieren(profil: _Profil, datum: date, soc: float) -> list[_Schritt]:
    """Ganzer Tag einer Anlage mit Speicher (und Wallbox) in 5-Minuten-Schritten, beginnend mit
    Speicherstand `soc` um Mitternacht. Rein vom Datum abhängig: gleiche Eingaben, gleiche Werte."""
    anlage = profil.anlage
    rng_wetter = random.Random(f"{profil.wetter_saat}|{datum.isoformat()}|wetter")
    rng_haus = random.Random(f"{anlage.id}|{datum.isoformat()}|haus")
    wetter = _wetter(rng_wetter, datum)
    haushalt = profil.haushalt(rng_haus, datum)
    sonnentag = _Sonnentag.fuer(datum)
    kapazitaet = anlage.speicher_kwh or 0.0

    wolke = rng_wetter.gauss(0, 1)
    wallbox_rest = haushalt.wallbox[1] if haushalt.wallbox else 0.0
    dt = STUNDEN_JE_SCHRITT
    schritte = []
    for zeit_utc in _schrittzeiten(datum):
        zeit = zeit_utc.astimezone(ZEITZONE)
        ortsstunde = zeit.hour + zeit.minute / 60
        wolke = WOLKEN_ERINNERUNG * wolke + math.sqrt(1 - WOLKEN_ERINNERUNG ** 2) * rng_wetter.gauss(0, 1)
        rauschen = rng_haus.uniform(-0.03, 0.03)
        pv = _pv_kw(profil, sonnentag, wetter, zeit_utc, ortsstunde, wolke)

        haus = _hauslast(haushalt, ortsstunde, rauschen)
        wallbox = 0.0
        if haushalt.wallbox and ortsstunde >= haushalt.wallbox[0] and wallbox_rest > 1e-9:
            wallbox = min(WALLBOX_KW, wallbox_rest / dt)
            wallbox_rest -= wallbox * dt

        # Speicher und Netz: PV versorgt zuerst das Haus, dann die Wallbox, dann den Speicher
        laden = entladen = bezug = einspeisung = 0.0
        ueberschuss = pv - haus - wallbox
        if ueberschuss > 0:
            platz = (SOC_MAX - soc) / 100 * kapazitaet / (WIRKUNGSGRAD_LADEN * dt)
            laden = min(ueberschuss, SPEICHER_KW, max(platz, 0.0))
            soc += laden * WIRKUNGSGRAD_LADEN * dt / kapazitaet * 100 if kapazitaet else 0.0
            einspeisung = ueberschuss - laden
        else:
            fehlt_haus = max(haus - pv, 0.0)
            pv_fuer_wallbox = max(pv - haus, 0.0)
            vorrat = (soc - SOC_MIN) / 100 * kapazitaet * WIRKUNGSGRAD_ENTLADEN / dt
            entladen = min(fehlt_haus, SPEICHER_KW, max(vorrat, 0.0))
            soc -= entladen / WIRKUNGSGRAD_ENTLADEN * dt / kapazitaet * 100 if kapazitaet else 0.0
            bezug = fehlt_haus - entladen + (wallbox - pv_fuer_wallbox)
        soc = min(max(soc, SOC_MIN), SOC_MAX)

        schritte.append(_Schritt(
            zeit=zeit,
            pv=round(pv, 3),
            haus=round(haus, 3),
            wallbox=round(wallbox, 3),
            laden=round(laden, 3),
            entladen=round(entladen, 3),
            bezug=round(bezug, 3),
            einspeisung=round(einspeisung, 3),
            soc=round(soc, 1),
        ))
    return schritte


def _simulieren_ohne_speicher(profil: _Profil, datum: date) -> list[_Schritt]:
    """Ganzer Tag einer Anlage ohne Speicher und ohne Wallbox: Jeder Tag steht für sich (keine
    Rechenkette). Was die Sonne mehr liefert, als das Haus braucht, geht ins Netz, der Rest kommt
    aus dem Netz. Bezug und Einspeisung aus den gerundeten Werten, damit die Bilanz je Schritt aufgeht."""
    anlage = profil.anlage
    rng_wetter = random.Random(f"{profil.wetter_saat}|{datum.isoformat()}|wetter")
    rng_haus = random.Random(f"{anlage.id}|{datum.isoformat()}|haus")
    wetter = _wetter(rng_wetter, datum)
    haushalt = profil.haushalt(rng_haus, datum)
    sonnentag = _Sonnentag.fuer(datum)

    wolke = rng_wetter.gauss(0, 1)
    schritte = []
    for zeit_utc in _schrittzeiten(datum):
        zeit = zeit_utc.astimezone(ZEITZONE)
        ortsstunde = zeit.hour + zeit.minute / 60
        wolke = WOLKEN_ERINNERUNG * wolke + math.sqrt(1 - WOLKEN_ERINNERUNG ** 2) * rng_wetter.gauss(0, 1)
        rauschen = rng_haus.uniform(-0.04, 0.04)
        pv = round(_pv_kw(profil, sonnentag, wetter, zeit_utc, ortsstunde, wolke), 3)
        haus = round(_hauslast(haushalt, ortsstunde, rauschen), 3)
        schritte.append(_Schritt(
            zeit=zeit, pv=pv, haus=haus, wallbox=0.0, laden=0.0, entladen=0.0,
            bezug=round(max(haus - pv, 0.0), 3),
            einspeisung=round(max(pv - haus, 0.0), 3),
            soc=None,
        ))
    return schritte


def _bilanz(datum: date, schritte: list[_Schritt], *, wallbox: bool) -> Tagesbilanz:
    """Tagesbilanz aus den Schritten; `wallbox`: die Anlage hat Ladewerte (sonst wallbox_kwh None)."""
    dt = STUNDEN_JE_SCHRITT
    return bilanz_berechnen(
        datum,
        pv_kwh=sum(s.pv for s in schritte) * dt,
        verbrauch_kwh=sum(s.haus + s.wallbox for s in schritte) * dt,
        netz_bezug_kwh=sum(s.bezug for s in schritte) * dt,
        einspeisung_kwh=sum(s.einspeisung for s in schritte) * dt,
        # Gemeinschaft (B1): optionale Tageswerte, VERTRAG-GEMEINSCHAFT.md 4.1
        speicher_laden=sum(s.laden for s in schritte) * dt,
        speicher_entladen=sum(s.entladen for s in schritte) * dt,
        wallbox=sum(s.wallbox for s in schritte) * dt if wallbox else None,
        wallbox_sonne=sum(max(s.wallbox - s.bezug, 0.0) for s in schritte) * dt if wallbox else None,
    )


def _erster_mittwoch(jahr: int, monat: int) -> date:
    erster = date(jahr, monat, 1)
    return erster + timedelta(days=(2 - erster.weekday()) % 7)


def _vormonat(jahr: int, monat: int) -> tuple[int, int]:
    return (jahr - 1, 12) if monat == 1 else (jahr, monat - 1)


def _folgemonat(jahr: int, monat: int) -> tuple[int, int]:
    return (jahr + 1, 1) if monat == 12 else (jahr, monat + 1)


MONATSNAMEN = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
               "November", "Dezember")


def _datum_text(tag: date) -> str:
    """Datum für Meldungstexte wie in der App über dem Text (Intl de-AT): „5. Juni“, nicht „05.06.“."""
    return f"{tag.day}. {MONATSNAMEN[tag.month - 1]}"


# ---------------------------------------------------------------------------
# Datenquelle
# ---------------------------------------------------------------------------

class DemoDatenquelle:
    """Datenquelle mit erfundenen, reproduzierbaren Werten für die Anlagen "demo-1" bis "demo-3".

    `jetzt` liefert die aktuelle Zeit (für Tests einstellbar), Standard: config.jetzt().
    """

    def __init__(self, jetzt: Callable[[], datetime] | None = None) -> None:
        self._jetzt_quelle = jetzt or (lambda: config.jetzt())
        # SoC um Mitternacht je Tag, getrennt nach Anlage und Rechenkette (siehe _kette)
        self._ketten: dict[tuple[str, date], dict[date, float]] = {}
        # Bilanz vergangener Tage (ändert sich nicht mehr): (Anlage, Datum) -> Tagesbilanz
        self._bilanzen: dict[tuple[str, date], Tagesbilanz] = {}

    # --- Protokoll Datenquelle -------------------------------------------------

    async def anlagen(self) -> list[Anlage]:
        return [p.anlage for p in PROFILE.values()]

    async def live(self, anlage_id: str) -> LiveWerte:
        profil = self._profil(anlage_id)
        jetzt = self._jetzt()
        schritte = self._tag_bis_jetzt(profil, jetzt.date(), jetzt)
        if not schritte:  # nur vor der Inbetriebnahme
            return LiveWerte(zeitpunkt=jetzt, pv_kw=0, haus_kw=0, netz_bezug_kw=0, netz_einspeisung_kw=0,
                             speicher_laden_kw=0, speicher_entladen_kw=0, speicher_soc=None,
                             wallbox_kw=None, veraltet=True)
        s = schritte[-1]
        return LiveWerte(
            zeitpunkt=s.zeit,
            pv_kw=s.pv,
            haus_kw=s.haus,
            netz_bezug_kw=s.bezug,
            netz_einspeisung_kw=s.einspeisung,
            speicher_laden_kw=s.laden,
            speicher_entladen_kw=s.entladen,
            speicher_soc=s.soc,
            wallbox_kw=s.wallbox if profil.anlage.hat_wallbox else None,
            veraltet=False,
        )

    async def tag(self, anlage_id: str, datum: date) -> Tagesverlauf:
        profil = self._profil(anlage_id)
        jetzt = self._jetzt()
        if datum > jetzt.date():
            raise ValueError(f"Datum {datum} liegt in der Zukunft")
        schritte = self._tag_bis_jetzt(profil, datum, jetzt)
        wallbox = profil.anlage.hat_wallbox
        punkte = [
            Zeitpunkt(zeit=s.zeit, pv_kw=s.pv, haus_kw=s.haus, netz_bezug_kw=s.bezug,
                      netz_einspeisung_kw=s.einspeisung, speicher_soc=s.soc,
                      wallbox_kw=s.wallbox if wallbox else None)
            for s in schritte
        ]
        bilanz = _bilanz(datum, schritte, wallbox=wallbox)
        if schritte and datum < jetzt.date():
            self._bilanzen[(anlage_id, datum)] = bilanz
        return Tagesverlauf(datum=datum, punkte=punkte, bilanz=bilanz)

    async def monat(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf:
        profil = self._profil(anlage_id)
        jetzt = self._jetzt()
        erster = date(jahr, monat, 1)  # ValueError bei ungültigem Monat
        if erster > jetzt.date():
            raise ValueError(f"Monat {jahr}-{monat:02d} liegt in der Zukunft")
        letzter = min(date(*_folgemonat(jahr, monat), 1) - timedelta(days=1), jetzt.date())
        tage = []
        tag = max(erster, profil.anlage.inbetriebnahme)
        while tag <= letzter:
            tage.append(self._tagesbilanz(profil, tag, jetzt))
            tag += timedelta(days=1)
        return Monatsverlauf(jahr=jahr, monat=monat, tage=tage, summe=bilanz_summe(erster, tage))

    async def meldungen(self, anlage_id: str) -> list[Meldung]:
        profil = self._profil(anlage_id)
        jetzt = self._jetzt()
        meldungen = [self._meldung_update(profil, jetzt), self._meldung_verbindung(profil, jetzt)]
        warnung = self._meldung_warnung(profil, jetzt)
        if warnung:
            meldungen.append(warnung)
        return sorted(meldungen, key=lambda m: m.zeit, reverse=True)

    # --- intern -----------------------------------------------------------------

    def _jetzt(self) -> datetime:
        return self._jetzt_quelle().astimezone(ZEITZONE)

    @staticmethod
    def _profil(anlage_id: str) -> _Profil:
        try:
            return PROFILE[anlage_id]
        except KeyError:
            raise KeyError(anlage_id) from None

    def _tagesbilanz(self, profil: _Profil, datum: date, jetzt: datetime) -> Tagesbilanz:
        """Bilanz eines Tages; vergangene Tage aus dem Gedächtnis, heute bis jetzt."""
        schluessel = (profil.anlage.id, datum)
        if datum < jetzt.date() and schluessel in self._bilanzen:
            return self._bilanzen[schluessel]
        bilanz = _bilanz(datum, self._tag_bis_jetzt(profil, datum, jetzt), wallbox=profil.anlage.hat_wallbox)
        if datum < jetzt.date() and datum >= profil.anlage.inbetriebnahme:
            self._bilanzen[schluessel] = bilanz
        return bilanz

    def _tag_bis_jetzt(self, profil: _Profil, datum: date, jetzt: datetime) -> list[_Schritt]:
        """Schritte des Tages; heute nur bis jetzt, vor der Inbetriebnahme keine."""
        if datum < profil.anlage.inbetriebnahme or datum > jetzt.date():
            return []
        schritte = self._ganzer_tag(profil, datum)
        if datum == jetzt.date():
            schritte = [s for s in schritte if _utc(s.zeit) <= _utc(jetzt)]
        return schritte

    def _ganzer_tag(self, profil: _Profil, datum: date) -> list[_Schritt]:
        if not profil.anlage.speicher_kwh:
            return _simulieren_ohne_speicher(profil, datum)
        kette = self._kette(profil, datum)
        schritte = _simulieren(profil, datum, kette[datum])
        # Derselbe Tag mit demselben Anfangswert: Die Kette muss ihn nicht noch einmal rechnen.
        kette.setdefault(datum + timedelta(days=1), schritte[-1].soc)
        return schritte

    def _kette(self, profil: _Profil, datum: date) -> dict[date, float]:
        """Rechenkette mit dem Speicherstand um Mitternacht, mindestens bis `datum`.

        Damit der SoC über Mitternacht stetig ist, wird Tag für Tag vorwärts gerechnet,
        beginnend am 1. des Vormonats mit SOC_ANFANG. Alle Tage eines Monats hängen so an
        derselben Kette. Am Monatswechsel beginnt eine neue Kette einen Monat früher; weil
        der Speicher in einem Monat mehrfach ganz voll oder leer wird (dann ist der Startwert
        vergessen), passen die Ketten am Übergang zusammen.
        """
        anker = date(*_vormonat(datum.year, datum.month), 1)
        anker = max(anker, profil.anlage.inbetriebnahme)
        kette = self._ketten.setdefault((profil.anlage.id, anker), {anker: SOC_ANFANG})
        tag = max(kette)
        while tag < datum:
            kette[tag + timedelta(days=1)] = _simulieren(profil, tag, kette[tag])[-1].soc
            tag += timedelta(days=1)
        return kette

    def _meldung_update(self, profil: _Profil, jetzt: datetime) -> Meldung:
        """Erledigte Info: Software-Update, jeweils am ersten Mittwoch des Quartals um 2:14 Uhr."""
        jahr, monat = jetzt.year, jetzt.month - (jetzt.month - 1) % 3
        zeit = datetime.combine(_erster_mittwoch(jahr, monat), time(2, 14), tzinfo=ZEITZONE)
        if zeit > jetzt:
            jahr, monat = (jahr - 1, 10) if monat == 1 else (jahr, monat - 3)
            zeit = datetime.combine(_erster_mittwoch(jahr, monat), time(2, 14), tzinfo=ZEITZONE)
        return Meldung(
            id=f"{profil.meldung_praefix}-update-{zeit.date().isoformat()}",
            zeit=zeit,
            stufe="info",
            titel="Software-Update installiert",
            text=("Der Wechselrichter hat in der Nacht automatisch eine neue Software erhalten. "
                  "Die Anlage läuft normal weiter. Sie müssen nichts tun."),
            erledigt=True,
        )

    def _meldung_verbindung(self, profil: _Profil, jetzt: datetime) -> Meldung:
        """Erledigte Störung: Verbindung kurz unterbrochen, einmal im Monat."""
        jahr, monat = jetzt.year, jetzt.month
        for _ in range(2):
            rng = random.Random(f"{profil.anlage.id}|{jahr}-{monat:02d}|verbindung")
            beginn = datetime.combine(date(jahr, monat, rng.randint(3, 25)),
                                      time(rng.randint(8, 19), rng.choice((5, 20, 35, 50))), tzinfo=ZEITZONE)
            ende = beginn + timedelta(minutes=rng.choice((25, 40, 55, 70)))
            if _utc(ende) <= _utc(jetzt):
                break
            jahr, monat = _vormonat(jahr, monat)
        return Meldung(
            id=f"{profil.meldung_praefix}-verbindung-{beginn.date().isoformat()}",
            zeit=beginn,
            stufe="stoerung",
            titel="Verbindung kurz unterbrochen",
            text=(f"Am {_datum_text(beginn)} war die Anlage von {beginn:%H:%M} bis {ende:%H:%M} Uhr nicht mit "
                  "dem Internet verbunden, zum Beispiel wegen eines Neustarts des WLAN-Routers. "
                  "Die Anlage hat normal weiter Strom erzeugt, die Werte wurden nachgeladen."),
            erledigt=True,
        )

    def _meldung_warnung(self, profil: _Profil, jetzt: datetime) -> Meldung | None:
        """Offene Warnung, nur an manchen Tagen (abhängig vom Wetter des Tages)."""
        heute = jetzt.date()
        if heute < profil.anlage.inbetriebnahme:
            return None
        wetter = _wetter(random.Random(f"{profil.wetter_saat}|{heute.isoformat()}|wetter"), heute)
        sommer = 4 <= heute.month <= 9
        if sommer and wetter.art == "klar":
            zeit = datetime.combine(heute, time(12, 40), tzinfo=ZEITZONE)
            titel = "Netzspannung zeitweise zu hoch"
            text = ("Die Spannung im Stromnetz war zur Mittagszeit kurz zu hoch. Der Wechselrichter hat "
                    "die Einspeisung deshalb für einige Minuten gesenkt. Das liegt am Netz, nicht an "
                    "Ihrer Anlage. Kommt das öfter vor, klären wir es mit dem Netzbetreiber.")
        elif not sommer and wetter.art in ("nebel", "schnee"):
            zeit = datetime.combine(heute, time(7, 40), tzinfo=ZEITZONE)
            titel = "Isolationswiderstand niedrig"
            text = ("Der Wechselrichter hat am Morgen einen niedrigen Isolationswiderstand gemessen. "
                    "Das kommt bei Nebel, Tau oder Schnee vor und verschwindet meist von selbst, sobald "
                    "die Module trocken sind. Bleibt die Meldung mehrere Tage, melden wir uns bei Ihnen.")
        else:
            return None
        if zeit > jetzt:
            return None
        return Meldung(id=f"{profil.meldung_praefix}-warnung-{heute.isoformat()}", zeit=zeit, stufe="warnung",
                       titel=titel, text=text, erledigt=False)
