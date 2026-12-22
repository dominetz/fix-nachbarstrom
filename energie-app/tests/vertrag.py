"""Datenmodell und Formeln laut VERTRAG.md und VERTRAG-WOW.md, für die Tests unabhängig von
energie/modelle.py nachgebaut.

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


def wahrheitswert_oder_none(wert, pfad):
    if wert is not None:
        wahrheitswert(wert, pfad)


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


def koordinate(grenze: float):
    """Breiten- bzw. Längengrad: None oder eine Zahl zwischen -grenze und grenze."""
    def pruefen(wert, pfad):
        if wert is not None:
            assert _zahl(wert) and -grenze <= wert <= grenze, f"{pfad}: keine Koordinate ({wert!r})"
    return pruefen


def text_oder_none(wert, pfad):
    if wert is not None:
        text(wert, pfad)


def datum_oder_none(wert, pfad):
    if wert is not None:
        datum(wert, pfad)


def anteil(wert, pfad):
    assert _zahl(wert) and 0 <= wert <= 1, f"{pfad}: Anteil 0..1 erwartet, nicht {wert!r}"


ANLAGE = {
    "id": text, "name": text, "ort": text, "leistung_kwp": nicht_negativ,
    "speicher_kwh": nicht_negativ_oder_none, "hat_wallbox": wahrheitswert, "inbetriebnahme": datum,
    "breitengrad": koordinate(90), "laengengrad": koordinate(180),     # VERTRAG-WOW, optional
    # VERTRAG-GEMEINSCHAFT 4.1, optional (None = Geräteliste unbekannt)
    "hat_smartassistant": wahrheitswert_oder_none, "hat_ladestation": wahrheitswert_oder_none,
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
    # VERTRAG-GEMEINSCHAFT 4.1, optional (None = unbekannt)
    "speicher_laden_kwh": nicht_negativ_oder_none, "speicher_entladen_kwh": nicht_negativ_oder_none,
    "wallbox_kwh": nicht_negativ_oder_none, "wallbox_sonne_kwh": nicht_negativ_oder_none,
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
    if objekt["wallbox_kwh"] is not None and objekt["wallbox_sonne_kwh"] is not None:
        assert objekt["wallbox_sonne_kwh"] <= objekt["wallbox_kwh"] + 1e-6, \
            f"{pfad}: wallbox_sonne_kwh größer als wallbox_kwh"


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


# ------------------------------------------------------------------ VERTRAG-WOW.md

ICONS = {"sonne", "blitz", "haus", "batterie", "auto", "krone", "flamme", "blatt", "stern", "schneeflocke"}
TIPP_ARTEN = {"jetzt_verbrauchen", "speicher_voll", "speicher_abends", "speicher_nachruesten", "nachbarstrom", "info"}


def icon(wert, pfad):
    assert wert in ICONS, f"{pfad}: unbekanntes Icon {wert!r}"


def tipp_art(wert, pfad):
    assert wert in TIPP_ARTEN, f"{pfad}: unbekannte Art {wert!r}"


ANNAHMEN = {
    "bezugspreis_eur_kwh": nicht_negativ, "einspeiseverguetung_eur_kwh": nicht_negativ,
    "co2_kg_kwh": nicht_negativ_oder_none, "co2_quelle": text_oder_none, "hinweis": text,
}
ABZEICHEN = {
    "id": text, "titel": text, "text": text, "icon": icon, "erreicht": wahrheitswert,
    "erreicht_am": datum_oder_none, "fortschritt": anteil,
}
TIPP = {"id": text, "art": tipp_art, "titel": text, "text": text, "link": text_oder_none, "link_text": text_oder_none}
SPEICHER_POTENZIAL = {
    "groesse_kwh": nicht_negativ, "zeitraum_tage": ganzzahl, "mehr_eigenverbrauch_kwh_jahr": nicht_negativ,
    "ersparnis_eur_jahr": nicht_negativ, "autarkie_vorher_prozent": prozent, "autarkie_nachher_prozent": prozent,
    "stufen_zeile": text_oder_none,     # VERTRAG-GEMEINSCHAFT 4.1
}


def _liste(pruefen):
    def liste(wert, pfad):
        assert isinstance(wert, list), f"{pfad}: Liste erwartet"
        for i, eintrag in enumerate(wert):
            pruefen(eintrag, f"{pfad}[{i}]")
    return liste


def _oder_none(pruefen):
    def oder_none(wert, pfad):
        if wert is not None:
            pruefen(wert, pfad)
    return oder_none


def annahmen(objekt, pfad="annahmen"):
    """CO2-Faktor nur zusammen mit einer Quelle; der Hinweis ist ein Satz für die UI."""
    felder(objekt, ANNAHMEN, pfad)
    assert (objekt["co2_kg_kwh"] is None) == (objekt["co2_quelle"] is None), \
        f"{pfad}: CO2-Faktor und Quelle nur zusammen"
    assert objekt["co2_kg_kwh"] is None or objekt["co2_kg_kwh"] > 0, f"{pfad}.co2_kg_kwh: 0 statt None"
    assert objekt["hinweis"].strip(), f"{pfad}.hinweis: leer"


def abzeichen(objekt, pfad="abzeichen"):
    felder(objekt, ABZEICHEN, pfad)
    if objekt["erreicht"]:
        assert objekt["fortschritt"] == 1, f"{pfad}: erreicht, aber Fortschritt {objekt['fortschritt']}"
    else:
        assert objekt["fortschritt"] < 1, f"{pfad}: Fortschritt 1 ohne erreicht"
        assert objekt["erreicht_am"] is None, f"{pfad}: Datum ohne erreicht"


def tipp(objekt, pfad="tipp"):
    felder(objekt, TIPP, pfad)
    if objekt["link"] is not None:
        assert objekt["link"].startswith("https://"), f"{pfad}.link: nur https ({objekt['link']!r})"
        assert objekt["link_text"], f"{pfad}: Link ohne Text"


def speicher_potenzial(objekt, pfad="speicher_potenzial"):
    felder(objekt, SPEICHER_POTENZIAL, pfad)
    assert objekt["zeitraum_tage"] > 0, f"{pfad}.zeitraum_tage: {objekt['zeitraum_tage']}"
    assert objekt["autarkie_nachher_prozent"] >= objekt["autarkie_vorher_prozent"], \
        f"{pfad}: Autarkie sinkt mit Speicher"


# ------------------------------------------------------------------ VERTRAG-GEMEINSCHAFT.md (B1)

KATEGORIE_SCHLUESSEL = ("unabhaengigkeit", "direktnutzung", "winter", "gemeinschaft", "lebensleistung",
                        "solar_laden")
STUFEN_SCHLUESSEL = ("bronze", "silber", "gold", "platin", "diamant")
BAENDER = (1, 2, 5, 10, 15, 20, 25, 30, 40)
# Wörter, die auf Kundentexten nie stehen dürfen (VERTRAG-GEMEINSCHAFT 7.3)
VERBOTENE_WORTE = ("höhere Erträge", "mehr Ertrag", "+10 %", "kostenlos", "förderfähig", "!")


def _eins_von(*erlaubt):
    def eins_von(wert, pfad):
        assert wert in erlaubt, f"{pfad}: {wert!r} ist keiner von {erlaubt}"
    return eins_von


def zahl(wert, pfad):
    assert _zahl(wert), f"{pfad}: Zahl erwartet, nicht {wert!r}"


def zahl_oder_none(wert, pfad):
    if wert is not None:
        zahl(wert, pfad)


def https_adresse(wert, pfad):
    text(wert, pfad)
    assert wert.startswith("https://"), f"{pfad}: nur https ({wert!r})"


stufen_schluessel_oder_none = _oder_none(_eins_von(*STUFEN_SCHLUESSEL))
kategorie_schluessel = _eins_von(*KATEGORIE_SCHLUESSEL)


def _texte(wert, pfad):
    assert isinstance(wert, list), f"{pfad}: Liste erwartet"
    for i, eintrag in enumerate(wert):
        text(eintrag, f"{pfad}[{i}]")


def _ohne_verbotene_worte(objekt, pfad):
    """Kundentexte: keine Ausrufezeichen, keine Werbeversprechen (7.3)."""
    if isinstance(objekt, str):
        for wort in VERBOTENE_WORTE:
            assert wort not in objekt, f"{pfad}: {wort!r} in {objekt!r}"
    elif isinstance(objekt, dict):
        for name, wert in objekt.items():
            if name not in ("url", "quelle"):
                _ohne_verbotene_worte(wert, f"{pfad}.{name}")
    elif isinstance(objekt, list):
        for i, wert in enumerate(objekt):
            _ohne_verbotene_worte(wert, f"{pfad}[{i}]")


VERGLEICHSBAND = {
    "gruppe": _eins_von("mit_speicher", "ohne_speicher", "alle"), "text": text_oder_none,
    "band_prozent": _oder_none(_eins_von(*BAENDER)), "obere_haelfte": wahrheitswert, "median_text": text_oder_none,
    "gruppe_gerundet": ganzzahl, "stand": datum, "erklaerung": text,
}
HEBEL = {
    "art": _eins_von("verhalten", "speicher", "smartassistant", "nachbarstrom"), "produkt": wahrheitswert,
    "text": text, "von": zahl_oder_none, "bis": zahl_oder_none, "stufe": stufen_schluessel_oder_none,
    "annahmen": text_oder_none, "aktion": _oder_none(_eins_von("beratung", "nachbarstrom", "wallbox")),
    "beratung_text": text_oder_none,
}
JAHRESWERT = {"zeitraum": text, "zeitraum_text": text, "stufe": stufen_schluessel_oder_none,
              "wert_text": text_oder_none}


def vergleichsband(objekt, pfad="band"):
    """Band nur aus BAENDER, nie Gruppen unter 20; Text nur mit Band oder oberer Hälfte, Median nur darunter."""
    felder(objekt, VERGLEICHSBAND, pfad)
    assert objekt["gruppe_gerundet"] >= 20 and objekt["gruppe_gerundet"] % 10 == 0, \
        f"{pfad}.gruppe_gerundet: {objekt['gruppe_gerundet']}"
    if objekt["band_prozent"] is not None:
        assert objekt["text"] and not objekt["obere_haelfte"] and objekt["median_text"] is None, pfad
    elif objekt["obere_haelfte"]:
        assert objekt["text"] and objekt["median_text"] is None, pfad
    else:
        assert objekt["text"] is None, f"{pfad}: Text unter dem Median"


def hebel(objekt, pfad="hebel"):
    felder(objekt, HEBEL, pfad)
    if objekt["von"] is not None and objekt["bis"] is not None:
        assert objekt["von"] <= objekt["bis"] + 1e-9, f"{pfad}: von > bis"


def jahreswert(objekt, pfad="jahreswert"):
    felder(objekt, JAHRESWERT, pfad)


KATEGORIE = {
    "schluessel": kategorie_schluessel, "name": text, "untertitel": text, "erklaerung": text, "zeitraum": text,
    "zeitraum_text": text, "einheit": _eins_von("%", "Sonnenjahre"), "wert": zahl_oder_none,
    "wert_text": text_oder_none, "stufe": stufen_schluessel_oder_none, "stufe_nummer": ganzzahl,
    "vorlaeufig": wahrheitswert, "naechste": stufen_schluessel_oder_none, "abstand": nicht_negativ_oder_none,
    "fortschritt_text": text_oder_none, "zustand_text": text_oder_none, "zusatz_text": text_oder_none,
    "hoechste": stufen_schluessel_oder_none, "hoechste_seit": datum_oder_none, "skala": _liste(zahl),
    "skala_position": zahl_oder_none, "vergleich": _liste(vergleichsband), "vergleich_hinweis": text_oder_none,
    "hebel": _liste(hebel), "verlauf": _liste(jahreswert),
}


def kategorie(objekt, pfad="kategorie"):
    """Stufe und Nummer passen zusammen, 5 aufsteigende Schwellen, Position 0–6, höchstens 2 Bänder und
    2 Hebel (davon höchstens 1 Produkt), höchste Stufe nur über der laufenden."""
    felder(objekt, KATEGORIE, pfad)
    nummer = 0 if objekt["stufe"] is None else STUFEN_SCHLUESSEL.index(objekt["stufe"]) + 1
    assert objekt["stufe_nummer"] == nummer, f"{pfad}.stufe_nummer {objekt['stufe_nummer']} passt nicht zu {nummer}"
    if objekt["wert"] is None:
        assert objekt["wert_text"] is None, f"{pfad}: Werttext ohne Wert"
    skala = objekt["skala"]
    assert len(skala) == 5 and skala == sorted(skala), f"{pfad}.skala: {skala}"
    if objekt["skala_position"] is not None:
        assert 0 <= objekt["skala_position"] <= 6, f"{pfad}.skala_position: {objekt['skala_position']}"
    if objekt["naechste"] is not None:
        assert STUFEN_SCHLUESSEL.index(objekt["naechste"]) + 1 == nummer + 1, f"{pfad}.naechste"
    if objekt["hoechste"] is not None:
        assert STUFEN_SCHLUESSEL.index(objekt["hoechste"]) + 1 > nummer, f"{pfad}.hoechste nicht höher"
        assert objekt["hoechste_seit"] is not None, f"{pfad}: höchste Stufe ohne Datum"
    assert len(objekt["vergleich"]) <= 2, f"{pfad}.vergleich: mehr als 2 Bänder"
    if objekt["vergleich"]:
        assert objekt["vergleich_hinweis"] is None, f"{pfad}: Bänder und Hinweis zugleich"
    assert len(objekt["hebel"]) <= 2, f"{pfad}.hebel: mehr als 2"
    assert sum(1 for h in objekt["hebel"] if h["produkt"]) <= 1, f"{pfad}.hebel: mehr als 1 Produkt"
    _ohne_verbotene_worte(objekt, pfad)


STUFEN = {"stand": datum, "kategorien": _liste(kategorie)}


def stufen(objekt, pfad="stufen"):
    """Kategorien eindeutig, in der Reihenfolge von KategorieSchluessel."""
    felder(objekt, STUFEN, pfad)
    schluessel = [k["schluessel"] for k in objekt["kategorien"]]
    assert schluessel == sorted(set(schluessel), key=KATEGORIE_SCHLUESSEL.index), f"{pfad}: Reihenfolge {schluessel}"


VERGLEICH_FOLIE = {"kategorie": _oder_none(kategorie_schluessel), "gross": text, "zeile": text, "klein": text}


def vergleich_folie(objekt, pfad="vergleich_folie"):
    felder(objekt, VERGLEICH_FOLIE, pfad)


GEA_DATENSTAND = {
    "daten_bis": datum_oder_none, "werte_bis": datum_oder_none, "endgueltig_bis": datum_oder_none,
    "quelle": _eins_von("energiedatenreport", "viertelstundenexport", "monatsreport", "ecprofiledata", "demo"),
    "eingelesen_am": zeit, "hinweis": text_oder_none,
}
GEA = {
    "name": text, "aktiv_seit": datum, "wohnungen": ganzzahl, "aufteilung": _eins_von("dynamisch", "statisch"),
    "messkonzept": _eins_von("huawei_hinter_allgemeinzaehler", "huawei_im_vorzaehlerfeld", "unbekannt"),
    "rolle": _eins_von("betreiber"), "datenstand": lambda wert, pfad: felder(wert, GEA_DATENSTAND, pfad),
}
GEA_BILANZ = {
    "von": datum, "bis": datum, "abgegeben_kwh": nicht_negativ, "abgegeben_geschaetzt": wahrheitswert,
    "im_haus_genutzt_kwh": nicht_negativ, "ins_netz_kwh": nicht_negativ, "genutzt_prozent": prozent_oder_none,
    "verbrauch_wohnungen_kwh": nicht_negativ_oder_none, "deckung_prozent": prozent_oder_none,
    "tage_mit_daten": ganzzahl, "vollstaendig": wahrheitswert,
}
GEA_FAKT = {"id": text, "text": text, "quelle": text, "url": https_adresse}


def gea_bilanz(objekt, pfad="gea_bilanz"):
    felder(objekt, GEA_BILANZ, pfad)
    assert date.fromisoformat(objekt["von"]) <= date.fromisoformat(objekt["bis"]), f"{pfad}: von > bis"
    assert objekt["im_haus_genutzt_kwh"] <= objekt["abgegeben_kwh"] + 1e-6, f"{pfad}: im Haus > abgegeben"
    assert objekt["tage_mit_daten"] >= 0, f"{pfad}.tage_mit_daten"


GEA_JAHR = {
    "jahr": ganzzahl, "gea": lambda wert, pfad: felder(wert, GEA, pfad), "summe": gea_bilanz,
    "monate": _liste(gea_bilanz), "bester_monat": _oder_none(gea_bilanz),
    "fakten": _liste(lambda wert, pfad: felder(wert, GEA_FAKT, pfad)), "fusszeile": text,
}


def gea_jahr(objekt, pfad="gea"):
    """Schutzregeln: unter 3 Wohnungen kein Verbrauch der Wohnungen und keine Deckung; Monate im Jahr,
    aufsteigend; bester Monat unter den Monaten; Fußzeile nennt den Netzbetreiber."""
    felder(objekt, GEA_JAHR, pfad)
    jahr = objekt["jahr"]
    if objekt["gea"]["wohnungen"] < 3:
        for i, bilanz in enumerate([objekt["summe"], *objekt["monate"]]):
            assert bilanz["verbrauch_wohnungen_kwh"] is None and bilanz["deckung_prozent"] is None, \
                f"{pfad}: Verbrauch der Wohnungen bei weniger als 3 Wohnungen ({i})"
    beginne = [date.fromisoformat(m["von"]) for m in objekt["monate"]]
    assert all(b.year == jahr and b.day == 1 for b in beginne), f"{pfad}.monate: {beginne}"
    assert beginne == sorted(set(beginne)), f"{pfad}.monate nicht aufsteigend"
    if objekt["bester_monat"] is not None:
        assert objekt["bester_monat"] in objekt["monate"], f"{pfad}.bester_monat nicht unter den Monaten"
    assert objekt["fusszeile"].startswith("Werte des Netzbetreibers"), f"{pfad}.fusszeile"
    ids = [f["id"] for f in objekt["fakten"]]
    assert len(ids) == len(set(ids)), f"{pfad}.fakten: doppelte IDs"
    _ohne_verbotene_worte({k: v for k, v in objekt.items() if k != "fakten"}, pfad)


SMARTASSISTANT_KARTE = {
    "art": _eins_von("vorhanden", "heizstab", "ohne_zahl"), "titel": text, "zeilen": _texte,
    "zeilen_waermepumpe": _texte, "von_kwh": nicht_negativ_oder_none, "bis_kwh": nicht_negativ_oder_none,
    "eur_zeile": text_oder_none, "eur_hinweis": text_oder_none, "foerderung": text_oder_none,
    "annahmen": text_oder_none, "beratung_text": text,
}


def smartassistant_karte(objekt, pfad="smartassistant"):
    """Spanne nur bei „heizstab“, auf 10 kWh gerundet, von ≤ bis; keine verbotenen Werbeworte (7.3)."""
    felder(objekt, SMARTASSISTANT_KARTE, pfad)
    assert objekt["zeilen"], f"{pfad}.zeilen: leer"
    if objekt["art"] == "heizstab":
        assert objekt["von_kwh"] is not None and objekt["bis_kwh"] is not None, f"{pfad}: Spanne fehlt"
        assert objekt["von_kwh"] <= objekt["bis_kwh"], f"{pfad}: von > bis"
        for feld in ("von_kwh", "bis_kwh"):
            assert objekt[feld] % 10 == 0, f"{pfad}.{feld}: nicht auf 10 kWh gerundet"
        assert objekt["zeilen_waermepumpe"], f"{pfad}.zeilen_waermepumpe: leer"
    else:
        assert objekt["von_kwh"] is None and objekt["bis_kwh"] is None, f"{pfad}: Spanne ohne Heizstab"
        assert objekt["zeilen_waermepumpe"] == [] and objekt["eur_zeile"] is None, pfad
    _ohne_verbotene_worte(objekt, pfad)


EINBLICKE = {
    "datum": datum, "vorteil_heute_eur": nicht_negativ, "vorteil_monat_eur": nicht_negativ,
    "vorteil_jahr_eur": nicht_negativ, "co2_heute_kg": nicht_negativ_oder_none,
    "co2_jahr_kg": nicht_negativ_oder_none, "rekord_tag": _oder_none(tagesbilanz),
    "heute_ist_rekord": wahrheitswert, "serie_tage": ganzzahl, "abzeichen": _liste(abzeichen),
    "tipps": _liste(tipp), "speicher_potenzial": _oder_none(speicher_potenzial), "annahmen": annahmen,
    # VERTRAG-GEMEINSCHAFT 4.1, optional
    "stufen": _oder_none(stufen), "smartassistant": _oder_none(smartassistant_karte), "gea": _oder_none(gea_jahr),
}
JAHRESRUECKBLICK = {
    "jahr": ganzzahl, "bis": datum, "tage_mit_daten": ganzzahl, "summe": tagesbilanz,
    "monate": _liste(tagesbilanz), "tage": _liste(nicht_negativ_oder_none),     # tage: Design-Runde
    "bester_tag": _oder_none(tagesbilanz), "bester_monat": _oder_none(tagesbilanz),
    "autarkster_tag": _oder_none(tagesbilanz), "vorteil_eur": nicht_negativ, "co2_kg": nicht_negativ_oder_none,
    "vorjahr_pv_kwh": nicht_negativ_oder_none, "annahmen": annahmen,
    # VERTRAG-GEMEINSCHAFT 4.1, optional
    "stufen": _liste(kategorie), "stufen_hinweis": text_oder_none, "stufen_schaetzung": text_oder_none,
    "vergleich_band": _oder_none(vergleich_folie), "vergleich_gemeinsam": _oder_none(vergleich_folie),
    "gea": _oder_none(gea_jahr),
}
TAGESWERT_RUNDUNG = 0.005    # tage: auf 2 Nachkommastellen gerundet


def einblicke(objekt, pfad="einblicke"):
    """Felder und Regeln aus VERTRAG-WOW.md: 0–3 Tipps, Abzeichen mit eindeutigen IDs, CO2 nur mit
    Faktor, Speicher-Potenzial-Ersparnis = mehr × (Bezugspreis − Vergütung), Vorteil heute ≤ Monat ≤ Jahr."""
    felder(objekt, EINBLICKE, pfad)
    tag = datum(objekt["datum"], f"{pfad}.datum")
    assert objekt["serie_tage"] >= 0, f"{pfad}.serie_tage negativ"
    assert len(objekt["tipps"]) <= 3, f"{pfad}.tipps: mehr als 3"
    for name in ("abzeichen", "tipps"):
        ids = [e["id"] for e in objekt[name]]
        assert len(ids) == len(set(ids)), f"{pfad}.{name}: doppelte IDs {ids}"
    ohne_co2 = objekt["annahmen"]["co2_kg_kwh"] is None
    for feld in ("co2_heute_kg", "co2_jahr_kg"):
        assert (objekt[feld] is None) == ohne_co2, f"{pfad}.{feld}: passt nicht zum CO2-Faktor"
    if objekt["rekord_tag"] is not None:
        assert date.fromisoformat(objekt["rekord_tag"]["datum"]) <= tag, f"{pfad}.rekord_tag in der Zukunft"
    if objekt["heute_ist_rekord"]:
        assert objekt["rekord_tag"] is not None and objekt["rekord_tag"]["datum"] == objekt["datum"], \
            f"{pfad}: heute_ist_rekord, aber der Rekordtag ist nicht heute"
    if objekt["speicher_potenzial"] is not None:
        potenzial, annahme = objekt["speicher_potenzial"], objekt["annahmen"]
        differenz = max(annahme["bezugspreis_eur_kwh"] - annahme["einspeiseverguetung_eur_kwh"], 0.0)
        _ungefaehr(potenzial["ersparnis_eur_jahr"], potenzial["mehr_eigenverbrauch_kwh_jahr"] * differenz,
                   f"{pfad}.speicher_potenzial.ersparnis_eur_jahr (mehr × (bezugspreis − vergütung))", 0.006)
    assert objekt["vorteil_heute_eur"] <= objekt["vorteil_monat_eur"] + 0.011, f"{pfad}: heute > Monat"
    assert objekt["vorteil_monat_eur"] <= objekt["vorteil_jahr_eur"] + 0.011, f"{pfad}: Monat > Jahr"


def jahresrueckblick(objekt, pfad="jahr"):
    """Felder, Monate aufsteigend im Jahr (datum = 1. des Monats), Summe = Summe der Monate,
    beste Werte stammen aus dem Jahr bis `bis`."""
    felder(objekt, JAHRESRUECKBLICK, pfad)
    jahr = objekt["jahr"]
    bis = datum(objekt["bis"], f"{pfad}.bis")
    assert bis.year == jahr, f"{pfad}.bis liegt nicht im Jahr"
    assert objekt["summe"]["datum"] == f"{jahr}-01-01", f"{pfad}.summe.datum muss der 1.1. sein"
    monate = [date.fromisoformat(m["datum"]) for m in objekt["monate"]]
    assert all(m.year == jahr and m.day == 1 for m in monate), f"{pfad}.monate: {monate}"
    assert monate == sorted(set(monate)), f"{pfad}.monate nicht aufsteigend oder doppelt"
    assert 0 <= objekt["tage_mit_daten"] <= (bis - date(jahr, 1, 1)).days + 1, f"{pfad}.tage_mit_daten"
    for feld in ("pv_kwh", "verbrauch_kwh", "netz_bezug_kwh", "einspeisung_kwh"):
        _ungefaehr(objekt["summe"][feld], sum(m[feld] for m in objekt["monate"]),
                   f"{pfad}.summe.{feld} (Summe der Monate)", 1e-6)
    for feld in ("bester_tag", "autarkster_tag"):
        if objekt[feld] is not None:
            tag = date.fromisoformat(objekt[feld]["datum"])
            assert tag.year == jahr and tag <= bis, f"{pfad}.{feld}: {tag} nicht im Jahr bis {bis}"
    if objekt["bester_monat"] is not None:
        assert objekt["bester_monat"] in objekt["monate"], f"{pfad}.bester_monat nicht unter den Monaten"
        assert objekt["bester_monat"]["pv_kwh"] == max(m["pv_kwh"] for m in objekt["monate"])
    if objekt["bester_tag"] is not None:
        assert objekt["bester_tag"]["pv_kwh"] <= objekt["summe"]["pv_kwh"] + 1e-9
    _tagesreihe(objekt, date(jahr, 1, 1), bis, pfad)


def _tagesreihe(objekt, erster: date, bis: date, pfad: str) -> None:
    """tage: genau ein Wert je Kalendertag vom 1.1. bis `bis` (Index i = 1.1. + i Tage), PV-Ertrag in kWh
    auf 2 Nachkommastellen, None = keine Daten. Passt zu tage_mit_daten, zur Summe, zu den Monaten und
    zum besten Tag."""
    tage = objekt["tage"]
    soll = (bis - erster).days + 1
    assert len(tage) == soll, f"{pfad}.tage: {len(tage)} Werte statt {soll} (1.1. bis {bis})"
    for i, wert in enumerate(tage):
        assert wert is None or round(wert, 2) == wert, f"{pfad}.tage[{i}]: nicht auf 2 Stellen gerundet ({wert})"
    werte = [w for w in tage if w is not None]
    assert len(werte) == objekt["tage_mit_daten"], \
        f"{pfad}.tage: {len(werte)} Tage mit Wert, aber tage_mit_daten {objekt['tage_mit_daten']}"
    _ungefaehr(sum(werte), objekt["summe"]["pv_kwh"], f"{pfad}.tage (Summe = summe.pv_kwh)",
               TAGESWERT_RUNDUNG * len(werte) + 1e-6)
    for i, monat in enumerate(objekt["monate"]):
        beginn = date.fromisoformat(monat["datum"])
        ende = date(beginn.year + beginn.month // 12, beginn.month % 12 + 1, 1)
        im_monat = [w for w in tage[(beginn - erster).days:(ende - erster).days] if w is not None]
        _ungefaehr(sum(im_monat), monat["pv_kwh"], f"{pfad}.tage (Summe {beginn:%m/%Y} = monate[{i}].pv_kwh)",
                   TAGESWERT_RUNDUNG * len(im_monat) + 1e-6)
    if objekt["bester_tag"] is not None:
        bester = date.fromisoformat(objekt["bester_tag"]["datum"])
        wert = tage[(bester - erster).days]
        assert wert is not None, f"{pfad}.tage: kein Wert am besten Tag {bester}"
        _ungefaehr(wert, objekt["bester_tag"]["pv_kwh"], f"{pfad}.tage am besten Tag {bester}",
                   TAGESWERT_RUNDUNG + 1e-9)
        assert max(werte) == wert, f"{pfad}.tage: höherer Wert als am besten Tag {bester}"
    else:
        assert all(w == 0 for w in werte), f"{pfad}.tage: Ertrag ohne besten Tag"
