"""Datenmodell und Formeln laut VERTRAG.md, für die Tests unabhängig von energie/modelle.py nachgebaut.

Geprüft wird das JSON, wie es die App bekommt (für Modell-Objekte: `model_dump(mode="json")`):
genau die Felder aus dem Vertrag, Einheiten und Wertebereiche (Leistungen und Energien nie negativ,
Prozent 0–100), Zeiten zeitzonenbewusst in Europe/Vienna, und die Formeln der Tagesbilanz.
"""
import math
from datetime import date, datetime
from zoneinfo import ZoneInfo

WIEN = ZoneInfo("Europe/Vienna")
TOLERANZ = 1e-6


def _zahl(wert) -> bool:
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert)


def text(wert, pfad):
    assert isinstance(wert, str), f"{pfad}: Text erwartet, nicht {wert!r}"


def wahrheitswert(wert, pfad):
    assert isinstance(wert, bool), f"{pfad}: true/false erwartet, nicht {wert!r}"


def ganzzahl(wert, pfad):
    assert isinstance(wert, int) and not isinstance(wert, bool), f"{pfad}: Ganzzahl erwartet, nicht {wert!r}"


def nicht_negativ(wert, pfad):
    """Leistung (kW) oder Energie (kWh): Zahl >= 0, die Richtung steckt im Feldnamen."""
    assert _zahl(wert), f"{pfad}: Zahl erwartet, nicht {wert!r}"
    assert wert >= 0, f"{pfad}: negativ ({wert})"


def nicht_negativ_oder_none(wert, pfad):
    if wert is not None:
        nicht_negativ(wert, pfad)


def prozent(wert, pfad):
    assert _zahl(wert), f"{pfad}: Zahl erwartet, nicht {wert!r}"
    assert 0 <= wert <= 100, f"{pfad}: außerhalb 0–100 ({wert})"


def prozent_oder_none(wert, pfad):
    if wert is not None:
        prozent(wert, pfad)


def datum(wert, pfad) -> date:
    assert isinstance(wert, str) and len(wert) == 10, f"{pfad}: Datum YYYY-MM-DD erwartet, nicht {wert!r}"
    return date.fromisoformat(wert)


def zeit(wert, pfad) -> datetime:
    """ISO-Zeitpunkt mit Zeitzone, und zwar der Wiener (+01:00 bzw. +02:00 je nach Sommerzeit)."""
    assert isinstance(wert, str), f"{pfad}: Zeitpunkt als Text erwartet, nicht {wert!r}"
    zeitpunkt = datetime.fromisoformat(wert)
    assert zeitpunkt.tzinfo is not None, f"{pfad}: Zeitpunkt ohne Zeitzone ({wert})"
    assert zeitpunkt.utcoffset() == zeitpunkt.astimezone(WIEN).utcoffset(), \
        f"{pfad}: Zeitpunkt nicht in Europe/Vienna ({wert})"
    return zeitpunkt


def stufe(wert, pfad):
    assert wert in ("info", "warnung", "stoerung"), f"{pfad}: unbekannte Stufe {wert!r}"


ANLAGE = {
    "id": text, "name": text, "ort": text, "leistung_kwp": nicht_negativ,
    "speicher_kwh": nicht_negativ_oder_none, "hat_wallbox": wahrheitswert, "inbetriebnahme": datum,
}
LIVEWERTE = {
    "zeitpunkt": zeit, "pv_kw": nicht_negativ, "haus_kw": nicht_negativ, "netz_bezug_kw": nicht_negativ,
    "netz_einspeisung_kw": nicht_negativ, "speicher_laden_kw": nicht_negativ,
    "speicher_entladen_kw": nicht_negativ, "speicher_soc": prozent_oder_none,
    "wallbox_kw": nicht_negativ_oder_none, "veraltet": wahrheitswert,
}
ZEITPUNKT = {
    "zeit": zeit, "pv_kw": nicht_negativ, "haus_kw": nicht_negativ, "netz_bezug_kw": nicht_negativ,
    "netz_einspeisung_kw": nicht_negativ, "speicher_soc": prozent_oder_none,
    "wallbox_kw": nicht_negativ_oder_none,
}
TAGESBILANZ = {
    "datum": datum, "pv_kwh": nicht_negativ, "verbrauch_kwh": nicht_negativ, "netz_bezug_kwh": nicht_negativ,
    "einspeisung_kwh": nicht_negativ, "eigenverbrauch_kwh": nicht_negativ, "autarkie_prozent": prozent,
    "eigenverbrauch_prozent": prozent,
}
MELDUNG = {"id": text, "zeit": zeit, "stufe": stufe, "titel": text, "text": text, "erledigt": wahrheitswert}
KONTAKT = {"firma": text, "telefon": text, "email": text, "web": text}
ICH = {"benutzer": text, "name": text}


def felder(objekt, schema: dict, pfad: str) -> None:
    """Genau die Felder des Vertrags (keine fehlenden, keine zusätzlichen), jedes Feld gültig."""
    assert isinstance(objekt, dict), f"{pfad}: Objekt erwartet, nicht {type(objekt).__name__}"
    assert set(objekt) == set(schema), (
        f"{pfad}: Felder weichen vom Vertrag ab, fehlen {sorted(set(schema) - set(objekt))}, "
        f"zu viel {sorted(set(objekt) - set(schema))}")
    for name, pruefen in schema.items():
        pruefen(objekt[name], f"{pfad}.{name}")


def _ungefaehr(ist, soll, pfad, toleranz=1e-6):
    assert math.isclose(ist, soll, rel_tol=1e-9, abs_tol=toleranz), f"{pfad}: {ist} statt {soll}"


def anlage(objekt, pfad="anlage"):
    felder(objekt, ANLAGE, pfad)


def livewerte(objekt, pfad="live"):
    felder(objekt, LIVEWERTE, pfad)
    # Laden und Entladen bzw. Bezug und Einspeisung schließen sich aus (Messung je Zeitpunkt)
    assert not (objekt["speicher_laden_kw"] > 0 and objekt["speicher_entladen_kw"] > 0), \
        f"{pfad}: Speicher lädt und entlädt zugleich"
    assert not (objekt["netz_bezug_kw"] > 0 and objekt["netz_einspeisung_kw"] > 0), \
        f"{pfad}: Netzbezug und Einspeisung zugleich"


def tagesbilanz(objekt, pfad="bilanz"):
    """Felder und die Formeln aus dem Vertrag (Quoten ohne Erzeugung bzw. Verbrauch: 0)."""
    felder(objekt, TAGESBILANZ, pfad)
    pv, verbrauch = objekt["pv_kwh"], objekt["verbrauch_kwh"]
    bezug, einspeisung = objekt["netz_bezug_kwh"], objekt["einspeisung_kwh"]
    eigen = objekt["eigenverbrauch_kwh"]
    _ungefaehr(eigen, max(pv - einspeisung, 0.0), f"{pfad}.eigenverbrauch_kwh (pv - einspeisung)")
    autarkie = (verbrauch - bezug) / verbrauch * 100 if verbrauch > 0 else 0.0
    _ungefaehr(objekt["autarkie_prozent"], min(max(autarkie, 0.0), 100.0),
               f"{pfad}.autarkie_prozent ((verbrauch - bezug) / verbrauch * 100)", 1e-6)
    quote = eigen / pv * 100 if pv > 0 else 0.0
    _ungefaehr(objekt["eigenverbrauch_prozent"], min(max(quote, 0.0), 100.0),
               f"{pfad}.eigenverbrauch_prozent (eigenverbrauch / pv * 100)", 1e-6)


def zeitpunkt(objekt, pfad="punkt"):
    felder(objekt, ZEITPUNKT, pfad)
    assert not (objekt["netz_bezug_kw"] > 0 and objekt["netz_einspeisung_kw"] > 0), \
        f"{pfad}: Netzbezug und Einspeisung zugleich"


def tagesverlauf(objekt, pfad="tag"):
    assert isinstance(objekt, dict) and set(objekt) == {"datum", "punkte", "bilanz"}, \
        f"{pfad}: Felder {sorted(objekt) if isinstance(objekt, dict) else objekt!r}"
    tag = datum(objekt["datum"], f"{pfad}.datum")
    assert isinstance(objekt["punkte"], list), f"{pfad}.punkte: Liste erwartet"
    vorher = None
    for i, punkt in enumerate(objekt["punkte"]):
        zeitpunkt(punkt, f"{pfad}.punkte[{i}]")
        moment = zeit(punkt["zeit"], f"{pfad}.punkte[{i}].zeit")
        assert moment.astimezone(WIEN).date() == tag, f"{pfad}.punkte[{i}]: gehört nicht zum Tag {tag}"
        if vorher is not None:
            assert moment > vorher, f"{pfad}.punkte[{i}]: Zeiten nicht aufsteigend"
        vorher = moment
    tagesbilanz(objekt["bilanz"], f"{pfad}.bilanz")
    assert objekt["bilanz"]["datum"] == objekt["datum"], f"{pfad}.bilanz.datum passt nicht zum Tag"


def monatsverlauf(objekt, pfad="monat"):
    assert isinstance(objekt, dict) and set(objekt) == {"jahr", "monat", "tage", "summe"}, \
        f"{pfad}: Felder {sorted(objekt) if isinstance(objekt, dict) else objekt!r}"
    ganzzahl(objekt["jahr"], f"{pfad}.jahr")
    ganzzahl(objekt["monat"], f"{pfad}.monat")
    assert 1 <= objekt["monat"] <= 12, f"{pfad}.monat: {objekt['monat']}"
    erster = date(objekt["jahr"], objekt["monat"], 1)
    vorher = None
    for i, tag in enumerate(objekt["tage"]):
        tagesbilanz(tag, f"{pfad}.tage[{i}]")
        d = date.fromisoformat(tag["datum"])
        assert (d.year, d.month) == (erster.year, erster.month), f"{pfad}.tage[{i}]: {d} liegt nicht im Monat"
        if vorher is not None:
            assert d > vorher, f"{pfad}.tage[{i}]: Tage nicht aufsteigend"
        vorher = d
    tagesbilanz(objekt["summe"], f"{pfad}.summe")
    assert objekt["summe"]["datum"] == erster.isoformat(), f"{pfad}.summe.datum muss der 1. des Monats sein"
    for feld in ("pv_kwh", "verbrauch_kwh", "netz_bezug_kwh", "einspeisung_kwh"):
        _ungefaehr(objekt["summe"][feld], sum(t[feld] for t in objekt["tage"]),
                   f"{pfad}.summe.{feld} (Summe der Tage)", 1e-6)


def meldung(objekt, pfad="meldung"):
    felder(objekt, MELDUNG, pfad)


def meldungen(liste, pfad="meldungen"):
    assert isinstance(liste, list), f"{pfad}: Liste erwartet"
    for i, eintrag in enumerate(liste):
        meldung(eintrag, f"{pfad}[{i}]")
    ids = [m["id"] for m in liste]
    assert len(ids) == len(set(ids)), f"{pfad}: doppelte IDs {ids}"
