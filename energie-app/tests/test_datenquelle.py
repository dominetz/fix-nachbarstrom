"""Auswahl der Datenquelle aus der Konfiguration (energie/datenquelle.py)."""
import pytest

from energie import config
from energie.datenquelle import Datenquelle, datenquelle_aus_config
from energie.demo import DemoDatenquelle
from energie.huawei.datenquelle import HuaweiDatenquelle


@pytest.fixture
def huawei(monkeypatch):
    def setzen(benutzer="northbound-test", passwort="Nb-Passwort-geheim-1", basis_url="https://eu5.fusionsolar.huawei.com"):
        monkeypatch.setattr(config, "DATENQUELLE", "huawei")
        monkeypatch.setattr(config, "HUAWEI_BENUTZER", benutzer)
        monkeypatch.setattr(config, "HUAWEI_PASSWORT", passwort)
        monkeypatch.setattr(config, "HUAWEI_BASIS_URL", basis_url)

    return setzen


def test_demo():
    quelle = datenquelle_aus_config()
    assert isinstance(quelle, DemoDatenquelle)
    assert isinstance(quelle, Datenquelle)


async def test_huawei_mit_zugangsdaten(huawei):
    huawei()
    quelle = datenquelle_aus_config()
    try:
        assert isinstance(quelle, HuaweiDatenquelle)
        assert isinstance(quelle, Datenquelle)
    finally:
        await quelle.schliessen()   # ohne Anmeldung keine Anfrage an Huawei


@pytest.mark.parametrize("benutzer, passwort", [("", ""), ("northbound-test", ""), ("", "Nb-Passwort-geheim-1")])
def test_huawei_ohne_zugangsdaten(huawei, benutzer, passwort):
    huawei(benutzer, passwort)
    with pytest.raises(RuntimeError) as fehler:
        datenquelle_aus_config()
    assert "Nb-Passwort-geheim-1" not in str(fehler.value)


def test_huawei_nur_ueber_https(huawei):
    huawei(basis_url="http://eu5.fusionsolar.huawei.com")
    with pytest.raises(ValueError):
        datenquelle_aus_config()


def test_unbekannte_datenquelle(monkeypatch):
    monkeypatch.setattr(config, "DATENQUELLE", "excel")
    with pytest.raises(ValueError):
        datenquelle_aus_config()


def test_app_startet_nicht_ohne_huawei_zugangsdaten(huawei, starten):
    """Konfigurationsfehler zeigen sich beim Start, nicht erst beim ersten Kunden."""
    huawei("", "")
    with pytest.raises(RuntimeError):
        starten()
