#!/usr/bin/env python3
"""Demo-Flotte für den anonymen Vergleich (VERTRAG-GEMEINSCHAFT.md 5.2 Nr. 6 und 9.2).

300 erfundene Einfamilienhäuser mit der Physik aus energie/demo.py (Sonnenstand, Wetter der Demo,
Haushalte) und festem Startwert: Familie 60 %, Paar 40 %; Wärmepumpe 35 %; E-Auto 25 %; 4,5 bis
15 kWp; Speicher 0, 5, 7, 10 oder 15 kWh (55 / 8 / 10 / 17 / 10 %); Ausrichtung Süd 30°, Südwest 25°,
Südost 25°, Ost-West 15°, Süd 45°. Simuliert wird der 1.11.2024 bis 31.12.2025 in 5-Minuten-Schritten.

Gerechnet wird mit denselben Formeln wie in der App (energie/stufen.py): Unabhängigkeit und
Direktnutzung im Jahr 2025, Winter 2024/25, Solar laden 2025 (nur Häuser mit E-Auto). Geschrieben
werden nur Quantil-Tabellen mit dem Zeitraum „*“ und die gemeinsame Erzeugung, gekennzeichnet als
Beispieldaten, nach energie/demo_flotte.json. Keine Kundendaten, keine Einzelwerte in der Datei.

Aufruf im Ordner energie-app (rund 40 Sekunden mit 4 Prozessen, nicht in den Tests):
    python werkzeuge/demo_flotte.py [--anzahl 300] [--ziel energie/demo_flotte.json]
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from datetime import date, timedelta
from multiprocessing import Pool
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # energie-app
sys.path.insert(0, str(APP))

from energie import demo, stufen, vergleich
from energie.modelle import Anlage, Tagesbilanz, bilanz_berechnen

STARTWERT = "fixpv-flotte-2025"
ANZAHL = 300
JAHR = 2025
SAISON = 2024                                          # Winter 2024/25
START, ENDE = date(2024, 11, 1), date(2025, 12, 31)
TAGE = [START + timedelta(days=i) for i in range((ENDE - START).days + 1)]
DT = demo.STUNDEN_JE_SCHRITT
W = demo.WOLKEN_ERINNERUNG
ZIEL = APP / "energie" / "demo_flotte.json"

AUSRICHTUNGEN = {   # Name: [(Neigung, Azimut, Anteil der Fläche)]
    "S30": [(30, 180, 1.0)],
    "SW25": [(25, 215, 1.0)],
    "SO25": [(25, 145, 1.0)],
    "OW15": [(15, 90, 0.5), (15, 270, 0.5)],
    "S45": [(45, 180, 1.0)],
}


def _profil(neigung: float, azimut: float) -> demo._Profil:
    anlage = Anlage(id="flotte", name="Flotte", ort="Rheintal", leistung_kwp=1.0, speicher_kwh=None,
                    hat_wallbox=False, inbetriebnahme=date(2020, 1, 1))
    return demo._Profil(anlage, demo.BREITE, demo.LAENGE, float(neigung), float(azimut), 0.88, 99.0,
                        demo._haushalt, wetter_saat="demo-1", meldung_praefix="flotte")


def pv_normiert() -> tuple[dict[str, list[list[float]]], list[list[float]]]:
    """kW je kWp in jedem 5-Minuten-Schritt, je Ausrichtung und Tag (gleiches Wetter wie die Demo)."""
    profile = {n: [(_profil(ng, az), a) for ng, az, a in teile] for n, teile in AUSRICHTUNGEN.items()}
    ergebnis: dict[str, list[list[float]]] = {n: [] for n in AUSRICHTUNGEN}
    stunden_je_tag = []
    for datum in TAGE:
        rng_wetter = random.Random(f"demo-1|{datum.isoformat()}|wetter")
        wetter = demo._wetter(rng_wetter, datum)
        sonnentag = demo._Sonnentag.fuer(datum)
        wolke = rng_wetter.gauss(0, 1)
        zeiten = demo._schrittzeiten(datum)
        wolken, stunden = [], []
        for zeit_utc in zeiten:
            zeit = zeit_utc.astimezone(demo.ZEITZONE)
            wolke = W * wolke + math.sqrt(1 - W ** 2) * rng_wetter.gauss(0, 1)
            wolken.append(wolke)
            stunden.append(zeit.hour + zeit.minute / 60)
        stunden_je_tag.append(stunden)
        for name, teile in profile.items():
            ergebnis[name].append([sum(a * demo._pv_kw(p, sonnentag, wetter, z, h, wo) for p, a in teile)
                                   for z, h, wo in zip(zeiten, stunden, wolken, strict=True)])
    return ergebnis, stunden_je_tag


def flotte(anzahl: int) -> list[dict]:
    rng = random.Random(STARTWERT)
    liste = []
    for i in range(anzahl):
        haushalt = rng.choices(["familie", "paar"], weights=[60, 40])[0]
        waermepumpe = rng.random() < 0.35
        eauto = rng.random() < 0.25
        last = math.exp(rng.gauss(0, 0.25))
        if haushalt == "paar":
            last *= 1.15   # der Paar-Haushalt der Demo ist kleiner als die Familie
        kwp = rng.choices([4.5, 6.0, 8.0, 10.0, 12.0, 15.0], weights=[10, 18, 24, 22, 15, 11])[0]
        speicher = rng.choices([0, 5, 7, 10, 15], weights=[55, 8, 10, 17, 10])[0]
        ausrichtung = rng.choices(list(AUSRICHTUNGEN), weights=[35, 15, 15, 25, 10])[0]
        wp_k = rng.uniform(1.2, 1.8) if waermepumpe else 0.0
        liste.append({"id": i, "haushalt": haushalt, "wp_k": wp_k, "eauto": eauto, "last": last,
                      "kwp": kwp, "speicher": speicher, "ausrichtung": ausrichtung})
    return liste


def _ladung(rng: random.Random, datum: date) -> tuple[float, float] | None:
    """E-Auto: an 35 % der Werktage und 15 % der Wochenendtage ab dem Abend 8 bis 22 kWh."""
    wochenende = datum.weekday() >= 5
    if rng.random() < (0.15 if wochenende else 0.35):
        return round(rng.uniform(17.25, 19.75) * 12) / 12, rng.uniform(8.0, 22.0)
    return None


_PV: dict[str, list[list[float]]] = {}
_STUNDEN: list[list[float]] = []


def _vorbereiten(pv: dict[str, list[list[float]]], stunden: list[list[float]]) -> None:
    _PV.update(pv)
    _STUNDEN[:] = stunden


def simulieren(haus: dict) -> list[Tagesbilanz]:
    """Tagesbilanzen eines Hauses; PV versorgt zuerst Haus und Wärmepumpe, dann die Wallbox, dann den
    Speicher. Der Speicher versorgt nur das Haus (wie in der Demo)."""
    kennung = f"{STARTWERT}|{haus['id']}"
    kapazitaet = float(haus["speicher"])
    leistung = 2.5 if kapazitaet <= 5 else (3.5 if kapazitaet <= 7 else 5.0)
    soc = 30.0
    tage = []
    for index, datum in enumerate(TAGE):
        rng_haus = random.Random(f"{kennung}|{datum.isoformat()}|haus")
        haushalt = (demo._haushalt_2 if haus["haushalt"] == "familie" else demo._haushalt)(rng_haus, datum)
        sitzung = _ladung(random.Random(f"{kennung}|{datum.isoformat()}|auto"), datum) if haus["eauto"] else None
        rest_auto = sitzung[1] if sitzung else 0.0
        # Wärmepumpe: Tagesenergie nach Gradtagen, 70 % gleichmäßig, 30 % am Morgen 5 bis 8 Uhr
        wp_tag = 0.0
        if haus["wp_k"] > 0:
            rng_wp = random.Random(f"{kennung}|{datum.isoformat()}|wp")
            wp_tag = (haus["wp_k"] * max(0.0, 15.0 - demo.TEMPERATUR[datum.month]) + 2.0) * rng_wp.uniform(0.85, 1.15)
        stunden = _STUNDEN[index]
        n = len(stunden)
        pv = [haus["kwp"] * x for x in _PV[haus["ausrichtung"]][index]]
        morgen = [1.0 if 5.0 <= h < 8.0 else 0.0 for h in stunden]
        summe_morgen = sum(morgen) or 1.0
        s_pv = s_v = s_b = s_e = s_laden = s_entladen = s_auto = s_auto_sonne = 0.0
        for i, h in enumerate(stunden):
            last = (demo._hauslast(haushalt, h, rng_haus.uniform(-0.03, 0.03)) * haus["last"]
                    + wp_tag * (0.7 / n + 0.3 * morgen[i] / summe_morgen) / DT)
            auto = 0.0
            if sitzung and h >= sitzung[0] and rest_auto > 1e-9:
                auto = min(demo.WALLBOX_KW, rest_auto / DT)
                rest_auto -= auto * DT
            p = pv[i]
            laden = entladen = 0.0
            if p >= last:
                rest = p - last
                auto_sonne = min(auto, rest)
                rest -= auto_sonne
                if kapazitaet > 0:
                    platz = (100.0 - soc) / 100 * kapazitaet / (0.95 * DT)
                    laden = min(rest, leistung, max(platz, 0.0))
                    soc += laden * 0.95 * DT / kapazitaet * 100
                einspeisung = rest - laden
                bezug = auto - auto_sonne
            else:
                fehlt = last - p
                if kapazitaet > 0:
                    vorrat = (soc - 10.0) / 100 * kapazitaet * 0.95 / DT
                    entladen = min(fehlt, leistung, max(vorrat, 0.0))
                    soc -= entladen / 0.95 * DT / kapazitaet * 100
                einspeisung = 0.0
                bezug = fehlt - entladen + auto
            soc = min(max(soc, 10.0), 100.0)
            s_pv += p * DT
            s_v += (last + auto) * DT
            s_b += bezug * DT
            s_e += einspeisung * DT
            s_laden += laden * DT
            s_entladen += entladen * DT
            s_auto += auto * DT
            s_auto_sonne += max(auto - bezug, 0.0) * DT
        tage.append(bilanz_berechnen(datum, s_pv, s_v, s_b, s_e, speicher_laden=s_laden, speicher_entladen=s_entladen,
                                     wallbox=s_auto if haus["eauto"] else None,
                                     wallbox_sonne=s_auto_sonne if haus["eauto"] else None))
    return tage


def kennzahlen(haus: dict) -> dict:
    """Werte eines Hauses mit den Formeln der App; nur für die Tabellen, nicht in der Datei."""
    tage = simulieren(haus)
    jahr = stufen.im_zeitraum(tage, date(JAHR, 1, 1), date(JAHR, 12, 31))
    winter = stufen.im_zeitraum(tage, *stufen.saison_tage(SAISON))
    mit_speicher = haus["speicher"] > 0
    return {
        "gruppe": "mit_speicher" if mit_speicher else "ohne_speicher",
        "unabhaengigkeit": stufen.unabhaengigkeit(jahr).wert,
        "direktnutzung": stufen.direktnutzung(jahr, mit_speicher).wert,
        "winter": stufen.unabhaengigkeit(winter).wert,
        "solar_laden": stufen.solar_laden(jahr).wert if haus["eauto"] else None,
        "pv_kwh": sum(t.pv_kwh for t in jahr),
    }


def tabellen(werte: list[dict]) -> dict[str, dict]:
    """Quantil-Tabellen `<kategorie>|*|<gruppe>`; Gruppen unter 20 Anlagen entfallen (5.2 Nr. 2)."""
    ergebnis: dict[str, dict] = {}
    for kategorie, mit_gruppen in (("unabhaengigkeit", True), ("direktnutzung", False), ("winter", True),
                                   ("solar_laden", False)):
        gruppen = ["mit_speicher", "ohne_speicher", "alle"] if mit_gruppen else ["alle"]
        for gruppe in gruppen:
            liste = [w[kategorie] for w in werte
                     if w[kategorie] is not None and (gruppe == "alle" or w["gruppe"] == gruppe)]
            if len(liste) >= vergleich.MINDEST_GRUPPE:
                ergebnis[f"{kategorie}|*|{gruppe}"] = vergleich.quantil_tabelle(liste)
    return ergebnis


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--anzahl", type=int, default=ANZAHL)
    parser.add_argument("--ziel", type=Path, default=ZIEL)
    parser.add_argument("--prozesse", type=int, default=4)
    args = parser.parse_args()
    pv, stunden = pv_normiert()
    haeuser = flotte(args.anzahl)
    with Pool(args.prozesse, initializer=_vorbereiten, initargs=(pv, stunden)) as pool:
        werte = pool.map(kennzahlen, haeuser, chunksize=4)
    montag = ENDE + timedelta(days=(7 - ENDE.weekday()) % 7)
    daten = {
        "version": vergleich.VERSION,
        "beispieldaten": True,
        "stand": montag.isoformat(),
        "tabellen": tabellen(werte),
        "gemeinsam": {"jahr": JAHR, "haushalte": len(werte), "pv_mwh": round(sum(w["pv_kwh"] for w in werte) / 1000, 1)},
    }
    text = json.dumps(daten, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    args.ziel.write_text(text, encoding="utf-8")
    groessen = {k: v["n"] for k, v in daten["tabellen"].items()}
    print(f"{args.ziel}: {len(text) // 1024} KB, {len(werte)} Häuser, Tabellen {groessen}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
