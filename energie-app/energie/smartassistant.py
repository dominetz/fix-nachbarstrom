"""Huawei SmartAssistant (ehemals EMMA): Karte in den Einblicken und Heizstab-Schätzung
(VERTRAG-GEMEINSCHAFT.md 5.4, Texte 7.3 nach [SA 5.1], [SA 5.2], [SA 5.4] und [SA 5.6]).

Die Karte hat drei Arten:
- `vorhanden`: die Anlage hat einen SmartAssistant (Huawei: Gerät mit devTypeId 23070 in der Geräteliste).
- `heizstab`: ohne Gerät, mit einer Spanne, wie viel der bisherigen Einspeisung ein Heizstab im Boiler
  über den SmartAssistant im Haus nutzen könnte. Die Anlage erzeugt dadurch nicht mehr Strom.
- `ohne_zahl`: GEA-Anlagen (ihr Überschuss geht schon an die Wohnungen), unter 330 Tagen Daten oder eine
  Untergrenze unter 300 kWh im Jahr.
Ist unbekannt, ob ein Gerät da ist (`hat_smartassistant` None), gibt es keine Karte.

Heizstab nach [SA 4.2] und [SA 4.6], SCHÄTZUNG aus Tageswerten der letzten 365 Tage:
- Boiler 200 l, die bisherige Heizung hält ihn auf 55 °C, der Heizstab heizt mit Überschuss bis 70 °C:
  Band Q = 200 l × 1,163 Wh/(l·K) × 15 K = 3,49 kWh je Tag. Bedarf W = 2 Personen × 2,5 kWh, damit ist das
  Band jeden Morgen wieder leer.
- Obergrenze (geregelter Heizstab): nutzbar ist die ganze Einspeisung des Tages, R = min(E, Q).
- Untergrenze (Heizstab 3 kW, der nur ein- und ausschaltet): Er läuft nur, wenn der Überschuss die ganze
  Leistung deckt. Der Überschuss eines Tages verteilt sich wie ein Halbsinus über T = 0,6 × Tageslänge
  (Breite der Anlage, sonst 47,3°): Spitze S = π·E / (2·T); über P liegt er P·T·(1 − 2/π·arcsin(P/S)) kWh.
- Ein vorhandener Speicher steckt schon in der gemessenen Einspeisung (er wird zuerst geladen).
- Summen über die Tage mit Daten, ohne Hochrechnung; beides auf 10 kWh gerundet, Euro aus den gerundeten
  kWh mal (Bezugspreis − Einspeisevergütung), auf 10 € gerundet. Euro gelten nur, wenn das Warmwasser
  heute mit Strom erwärmt wird; die App fragt das und zeigt sonst den Hinweis.
"""
import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from . import config
from .einblicke import _cent, _zahl, runden
from .modelle import Anlage, SmartAssistantKarte, Tagesbilanz

BOILER_LITER = 200.0
T_MIN_GRAD, T_MAX_GRAD = 55.0, 70.0
WAERME_WH_JE_LITER_UND_K = 1.163
Q_BAND_KWH = BOILER_LITER * WAERME_WH_JE_LITER_UND_K * (T_MAX_GRAD - T_MIN_GRAD) / 1000   # 3,489 kWh
PERSONEN = 2
WARMWASSER_KWH_JE_PERSON = 2.5
BEDARF_KWH = PERSONEN * WARMWASSER_KWH_JE_PERSON        # W = 5 kWh je Tag
HEIZSTAB_KW = 3.0
UEBERSCHUSS_ANTEIL_TAG = 0.6                             # T = 0,6 × Tageslänge
BREITE_STANDARD = 47.3
TAGE = 365
MINDESTTAGE = 330
MINDEST_KWH = 300.0                                      # darunter Karte ohne Zahl

# Texte (7.3)
TITEL_VORHANDEN = "Ihr SmartAssistant"
ZEILEN_VORHANDEN = (
    ("Ihr Huawei SmartAssistant misst am Netzanschluss und steuert die eingebundenen Geräte nach Sonne und "
     "Strompreis."),
    "Welche Geräte Vorrang haben und wann sie laufen, stellen Sie in der FusionSolar-App ein.",
)
BERATUNG_VORHANDEN = "Ich möchte weitere Geräte in meinen Huawei SmartAssistant einbinden."
TITEL_OHNE_ZAHL = "Sonnenstrom gezielt im Haus nutzen"
ZEILE_STEUERT = ("Der Huawei SmartAssistant steuert Speicher, Wallbox, Wärmepumpe oder Heizstab nach Sonne und "
                 "Strompreis.")
ZEILE_PRUEFEN = "Wir prüfen gern, was bei Ihrer Anlage möglich ist."
ZEILEN_OHNE_ZAHL = (ZEILE_STEUERT, "So bleibt mehr von Ihrem Sonnenstrom im Haus, statt ins Netz zu gehen.",
                    ZEILE_PRUEFEN)
ZEILE_SG_READY = ("Bei einer Wärmepumpe mit SG Ready kann er Überschuss gezielt für Heizung und Warmwasser "
                  "einsetzen.")
ZEILEN_WAERMEPUMPE = (ZEILE_STEUERT, ZEILE_SG_READY, ZEILE_PRUEFEN)
BERATUNG_OHNE_ZAHL = "Ich interessiere mich für den Huawei SmartAssistant."
TITEL_HEIZSTAB = "Überschuss für Warmwasser nutzen"
EUR_HINWEIS = "Der Wert in Euro hängt davon ab, wie Ihr Warmwasser heute erwärmt wird."


# ------------------------------------------------------------------ Heizstab

def tageslaenge(tag: date, breite: float) -> float:
    """Stunden zwischen Sonnenauf- und -untergang (geometrisch), Deklination wie in demo.py."""
    deklination = math.radians(23.44 * math.sin(2 * math.pi * (284 + tag.timetuple().tm_yday) / 365))
    x = -math.tan(math.radians(breite)) * math.tan(deklination)
    return 24 / math.pi * math.acos(min(max(x, -1.0), 1.0))


def heizstab_ein_aus_kwh(einspeisung: float, tag: date, breite: float) -> float:
    """Überschuss über der Stableistung (Halbsinus über 0,6 × Tageslänge), vor dem Boilerband."""
    dauer = UEBERSCHUSS_ANTEIL_TAG * tageslaenge(tag, breite)
    if einspeisung <= 0 or dauer <= 0:
        return 0.0
    spitze = math.pi * einspeisung / (2 * dauer)
    if spitze <= HEIZSTAB_KW:
        return 0.0
    return HEIZSTAB_KW * dauer * (1 - 2 / math.pi * math.asin(HEIZSTAB_KW / spitze))


@dataclass(frozen=True)
class HeizstabTag:
    datum: date
    ein_aus_kwh: float      # Untergrenze
    geregelt_kwh: float     # Obergrenze


def heizstab_tage(tage: Iterable[Tagesbilanz], breite: float | None) -> list[HeizstabTag]:
    """Heizstab-Energie je Tag (in Datumsfolge), mit Übertrag der Wärme im Band (bei 2 Personen 0)."""
    breite = BREITE_STANDARD if breite is None else breite
    ergebnis = []
    rest_ein_aus = rest_geregelt = 0.0
    for t in sorted(tage, key=lambda t: t.datum):
        e = max(t.einspeisung_kwh, 0.0)
        r_ein_aus = min(heizstab_ein_aus_kwh(e, t.datum, breite), max(Q_BAND_KWH - rest_ein_aus, 0.0))
        r_geregelt = min(e, max(Q_BAND_KWH - rest_geregelt, 0.0))
        rest_ein_aus = max(rest_ein_aus + r_ein_aus - BEDARF_KWH, 0.0)
        rest_geregelt = max(rest_geregelt + r_geregelt - BEDARF_KWH, 0.0)
        ergebnis.append(HeizstabTag(t.datum, r_ein_aus, r_geregelt))
    return ergebnis


@dataclass(frozen=True)
class HeizstabJahr:
    tage: int               # Tage mit Daten in den letzten 365 Tagen
    einspeisung_kwh: float
    ein_aus_kwh: float      # ungerundet
    geregelt_kwh: float


def letzte_tage(alle: Iterable[Tagesbilanz], heute: date, anzahl: int = TAGE) -> list[Tagesbilanz]:
    """Tage von heute − `anzahl` bis gestern, in Datumsfolge."""
    seit = heute - timedelta(days=anzahl)
    return sorted((t for t in alle if seit <= t.datum < heute), key=lambda t: t.datum)


def heizstab_jahr(anlage: Anlage, alle: Iterable[Tagesbilanz], heute: date) -> HeizstabJahr:
    tage = letzte_tage(alle, heute)
    stab = heizstab_tage(tage, anlage.breitengrad)
    return HeizstabJahr(tage=len(tage), einspeisung_kwh=sum(max(t.einspeisung_kwh, 0.0) for t in tage),
                        ein_aus_kwh=sum(s.ein_aus_kwh for s in stab), geregelt_kwh=sum(s.geregelt_kwh for s in stab))


# ------------------------------------------------------------------ Karte

def annahmen_satz(mit_speicher: bool) -> str:
    """[SA 5.6] mit den Preisen aus config.py; den Satz zum Speicher nur, wenn die Anlage einen hat."""
    satz = ("Geschätzt aus Ihren Tageswerten der letzten 12 Monate: Boiler 200 Liter, Erwärmung mit Überschuss "
            "von 55 auf 70 °C, Heizstab 3 kW; untere Zahl bei einem Heizstab, der nur ein- und ausschaltet, "
            "obere bei einem geregelten.")
    if mit_speicher:
        satz += " Ihr Speicher wird zuerst geladen."
    satz += (f" Euro mit {_cent(config.BEZUGSPREIS_EUR_KWH)} Bezugspreis und "
             f"{_cent(config.EINSPEISEVERGUETUNG_EUR_KWH)} Einspeisevergütung je kWh")
    if config.PREISE_SIND_BEISPIELWERTE:
        satz += " (Beispielwerte)"
    return satz + "."


def foerderung(heute: date) -> str | None:
    """Optionale Förderzeile [SA 5.5]: nur mit Text, Quelle und Enddatum, bis einschließlich zum Enddatum."""
    text, quelle, bis = (config.SMARTASSISTANT_FOERDERUNG_TEXT, config.SMARTASSISTANT_FOERDERUNG_QUELLE,
                         config.SMARTASSISTANT_FOERDERUNG_BIS)
    if not text or not quelle or bis is None or heute > bis:
        return None
    return f"{text.rstrip('.')}. Quelle: {quelle.rstrip('.')}."


def _mit_speicher(anlage: Anlage, tage: list[Tagesbilanz]) -> bool:
    return bool(anlage.speicher_kwh and anlage.speicher_kwh > 0) or any(
        (t.speicher_laden_kwh or 0.0) > 0.05 for t in tage)


def karte(anlage: Anlage, alle: Iterable[Tagesbilanz], heute: date, *, gea: bool) -> SmartAssistantKarte | None:
    """Karte nach 5.4; `gea`: die Anlage gehört zu einer Gemeinschaftlichen Erzeugungsanlage."""
    if anlage.hat_smartassistant is None:
        return None
    if anlage.hat_smartassistant:
        return SmartAssistantKarte(art="vorhanden", titel=TITEL_VORHANDEN, zeilen=list(ZEILEN_VORHANDEN),
                                   beratung_text=BERATUNG_VORHANDEN)
    alle = list(alle)
    jahr = heizstab_jahr(anlage, alle, heute)
    von = runden(jahr.ein_aus_kwh, -1)
    bis = runden(jahr.geregelt_kwh, -1)
    if gea or jahr.tage < MINDESTTAGE or von < MINDEST_KWH:
        return SmartAssistantKarte(art="ohne_zahl", titel=TITEL_OHNE_ZAHL, zeilen=list(ZEILEN_OHNE_ZAHL),
                                   foerderung=foerderung(heute), beratung_text=BERATUNG_OHNE_ZAHL)
    eingespeist = (f"In den letzten 12 Monaten haben Sie {_zahl(runden(jahr.einspeisung_kwh, -1))} kWh "
                   "Sonnenstrom ins Netz eingespeist.")
    differenz = config.BEZUGSPREIS_EUR_KWH - config.EINSPEISEVERGUETUNG_EUR_KWH
    eur_zeile = None
    if differenz > 0:
        eur_zeile = (f"Wird Ihr Warmwasser heute mit Strom erwärmt, sind das geschätzt "
                     f"{_zahl(runden(von * differenz, -1))} bis {_zahl(runden(bis * differenz, -1))} € im Jahr.")
    tage = letzte_tage(alle, heute)
    return SmartAssistantKarte(
        art="heizstab", titel=TITEL_HEIZSTAB,
        zeilen=[eingespeist,
                (f"Mit dem Huawei SmartAssistant und einem Heizstab im Boiler könnten Sie davon geschätzt "
                 f"{_zahl(von)} bis {_zahl(bis)} kWh pro Jahr für Warmwasser nutzen."),
                "Ihre Anlage erzeugt dadurch nicht mehr Strom, Sie nutzen aber mehr davon selbst."],
        zeilen_waermepumpe=list(ZEILEN_WAERMEPUMPE),
        von_kwh=von, bis_kwh=bis,
        eur_zeile=eur_zeile, eur_hinweis=EUR_HINWEIS if eur_zeile else None,
        foerderung=foerderung(heute),
        annahmen=annahmen_satz(_mit_speicher(anlage, tage)),
        beratung_text=(f"Ich interessiere mich für den Huawei SmartAssistant mit Heizstab. Laut Energie-App wären "
                       f"geschätzt {_zahl(von)} bis {_zahl(bis)} kWh im Jahr für Warmwasser nutzbar."),
    )
