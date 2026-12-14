"""Schnittstelle zu den Anlagendaten: Protokoll `Datenquelle` und Fabrik `datenquelle_aus_config()`.

Frontend und HTTP-API kennen nur dieses Protokoll. Ob die Daten aus den Beispieldaten
oder aus der Huawei FusionSolar Northbound API kommen, entscheidet `config.DATENQUELLE`.
Die Datenquelle wird nie direkt pro App-Aufruf gefragt, sondern über den
Zwischenspeicher (cache.py).
"""
from datetime import date
from typing import Protocol, runtime_checkable

from . import config
from .modelle import Anlage, LiveWerte, Meldung, Monatsverlauf, Tagesverlauf


@runtime_checkable
class Datenquelle(Protocol):
    """Unbekannte anlage_id → KeyError."""

    async def anlagen(self) -> list[Anlage]: ...
    async def live(self, anlage_id: str) -> LiveWerte: ...
    async def tag(self, anlage_id: str, datum: date) -> Tagesverlauf: ...
    async def monat(self, anlage_id: str, jahr: int, monat: int) -> Monatsverlauf: ...
    async def meldungen(self, anlage_id: str) -> list[Meldung]: ...


def datenquelle_aus_config() -> Datenquelle:
    """DemoDatenquelle oder HuaweiDatenquelle, je nach config.DATENQUELLE."""
    art = config.DATENQUELLE
    # Importe erst hier: so braucht der Demo-Betrieb den Huawei-Teil nicht und umgekehrt.
    if art == "demo":
        from .demo import DemoDatenquelle
        return DemoDatenquelle()
    if art == "huawei":
        if not (config.HUAWEI_BENUTZER and config.HUAWEI_PASSWORT):
            raise RuntimeError("DATENQUELLE=huawei braucht HUAWEI_BENUTZER und HUAWEI_PASSWORT.")
        from .huawei.datenquelle import HuaweiDatenquelle
        return HuaweiDatenquelle(config.HUAWEI_BASIS_URL, config.HUAWEI_BENUTZER, config.HUAWEI_PASSWORT)
    raise ValueError(f"Unbekannte DATENQUELLE {art!r}, erlaubt sind 'demo' und 'huawei'.")
