"""energie/modelle.py: Datenmodell laut Vertrag und die Bilanz-Hilfen bilanz_berechnen/bilanz_summe."""
from datetime import date, datetime

import pytest
from pydantic import ValidationError

import vertrag
from energie.modelle import Meldung, Tagesbilanz, Zeitpunkt, bilanz_berechnen, bilanz_summe

TAG = date(2026, 6, 17)


def test_normaler_tag_nach_den_formeln_des_vertrags():
    b = bilanz_berechnen(TAG, pv_kwh=20.0, verbrauch_kwh=15.0, netz_bezug_kwh=6.0, einspeisung_kwh=12.0)
    assert b.datum == TAG
    assert (b.pv_kwh, b.verbrauch_kwh, b.netz_bezug_kwh, b.einspeisung_kwh) == (20.0, 15.0, 6.0, 12.0)
    assert b.eigenverbrauch_kwh == pytest.approx(8.0)              # pv - einspeisung
    assert b.autarkie_prozent == pytest.approx(60.0)               # (15 - 6) / 15
    assert b.eigenverbrauch_prozent == pytest.approx(40.0)         # 8 / 20
    vertrag.tagesbilanz(b.model_dump(mode="json"))


def test_alles_null_ergibt_quoten_null_statt_division_durch_null():
    b = bilanz_berechnen(TAG, 0.0, 0.0, 0.0, 0.0)
    assert (b.eigenverbrauch_kwh, b.autarkie_prozent, b.eigenverbrauch_prozent) == (0.0, 0.0, 0.0)
    vertrag.tagesbilanz(b.model_dump(mode="json"))


def test_ohne_pv_kommt_alles_aus_dem_netz():
    b = bilanz_berechnen(TAG, pv_kwh=0.0, verbrauch_kwh=8.0, netz_bezug_kwh=8.0, einspeisung_kwh=0.0)
    assert (b.eigenverbrauch_kwh, b.autarkie_prozent, b.eigenverbrauch_prozent) == (0.0, 0.0, 0.0)


def test_ohne_verbrauch_ist_die_autarkie_null():
    b = bilanz_berechnen(TAG, pv_kwh=5.0, verbrauch_kwh=0.0, netz_bezug_kwh=0.0, einspeisung_kwh=5.0)
    assert b.autarkie_prozent == 0.0
    assert b.eigenverbrauch_kwh == 0.0 and b.eigenverbrauch_prozent == 0.0


def test_einspeisung_groesser_als_pv_ergibt_keine_negativen_werte():
    """Messungenauigkeit: Zähler meldet mehr Einspeisung als die Anlage erzeugt hat."""
    b = bilanz_berechnen(TAG, pv_kwh=10.0, verbrauch_kwh=4.0, netz_bezug_kwh=1.0, einspeisung_kwh=10.4)
    assert b.eigenverbrauch_kwh == 0.0
    assert b.eigenverbrauch_prozent == 0.0
    vertrag.tagesbilanz(b.model_dump(mode="json"))


def test_bezug_groesser_als_verbrauch_ergibt_keine_negative_autarkie():
    b = bilanz_berechnen(TAG, pv_kwh=0.5, verbrauch_kwh=3.0, netz_bezug_kwh=3.2, einspeisung_kwh=0.0)
    assert b.autarkie_prozent == 0.0
    vertrag.tagesbilanz(b.model_dump(mode="json"))


def test_quoten_nie_ueber_hundert_prozent():
    b = bilanz_berechnen(TAG, pv_kwh=12.0, verbrauch_kwh=6.0, netz_bezug_kwh=0.0, einspeisung_kwh=0.0)
    assert b.autarkie_prozent == 100.0
    assert b.eigenverbrauch_prozent == 100.0


def test_summe_mehrerer_tage_rechnet_die_quoten_neu():
    """Monatssumme: Energien addiert, Quoten aus den Summen (nicht der Mittelwert der Tagesquoten)."""
    sonnig = bilanz_berechnen(date(2026, 6, 1), pv_kwh=30.0, verbrauch_kwh=5.0, netz_bezug_kwh=0.0, einspeisung_kwh=24.0)
    trueb = bilanz_berechnen(date(2026, 6, 2), pv_kwh=2.0, verbrauch_kwh=15.0, netz_bezug_kwh=15.0, einspeisung_kwh=0.0)
    summe = bilanz_summe(date(2026, 6, 1), [sonnig, trueb])
    assert summe.datum == date(2026, 6, 1)
    assert (summe.pv_kwh, summe.verbrauch_kwh, summe.netz_bezug_kwh, summe.einspeisung_kwh) == (32.0, 20.0, 15.0, 24.0)
    assert summe.eigenverbrauch_kwh == pytest.approx(8.0)
    assert summe.autarkie_prozent == pytest.approx(25.0)          # Mittelwert der Tage wäre 50 %
    assert summe.eigenverbrauch_prozent == pytest.approx(25.0)
    vertrag.tagesbilanz(summe.model_dump(mode="json"))


def test_summe_ohne_tage_ist_null():
    summe = bilanz_summe(date(2026, 6, 1), [])
    assert summe == Tagesbilanz(datum=date(2026, 6, 1), pv_kwh=0, verbrauch_kwh=0, netz_bezug_kwh=0,
                                einspeisung_kwh=0, eigenverbrauch_kwh=0, autarkie_prozent=0,
                                eigenverbrauch_prozent=0)


def test_zeitpunkt_ohne_wallbox_feld_hat_wallbox_none():
    """wallbox_kw wurde ergänzt; Datenquellen ohne Wallbox lassen das Feld weg."""
    punkt = Zeitpunkt(zeit=datetime(2026, 6, 17, 12, 0, tzinfo=vertrag.WIEN), pv_kw=5.0, haus_kw=1.0,
                      netz_bezug_kw=0.0, netz_einspeisung_kw=4.0, speicher_soc=None)
    assert punkt.wallbox_kw is None
    vertrag.zeitpunkt(punkt.model_dump(mode="json"))


def test_meldung_kennt_nur_drei_stufen():
    zeit = datetime(2026, 6, 17, 12, 0, tzinfo=vertrag.WIEN)
    for stufe in ("info", "warnung", "stoerung"):
        Meldung(id="m", zeit=zeit, stufe=stufe, titel="t", text="x", erledigt=False)
    with pytest.raises(ValidationError):
        Meldung(id="m", zeit=zeit, stufe="kritisch", titel="t", text="x", erledigt=False)
