"""Anbindung an Huawei FusionSolar über die Northbound API (SmartPVMS, /thirdData).

- client.py:      HTTP-Client mit Login, Token und Fehlerbehandlung
- drossel.py:     Abrufbegrenzung je Schnittstelle (Huawei: ein Aufruf pro Minute), Sperre nach Ablehnung
- datenquelle.py: HuaweiDatenquelle, Abbildung auf energie/modelle.py, fragt für alle Anlagen zusammen

Für Tests: HuaweiDatenquelle(..., mindestabstand=0) bzw. Drossel(0) schaltet das Warten ab;
Drossel(60, uhr=..., schlafen=...) mit falscher Uhr prüft Abstände und Sperren ohne echtes Warten.
"""
from .client import (AbrufLimitErreicht, AnmeldungFehlgeschlagen, HuaweiClient, HuaweiFehler,
                     KeineBerechtigung, NichtAngemeldet)
from .datenquelle import HuaweiDatenquelle
from .drossel import Drossel, Gesperrt

__all__ = [
    "AbrufLimitErreicht",
    "AnmeldungFehlgeschlagen",
    "Drossel",
    "Gesperrt",
    "HuaweiClient",
    "HuaweiDatenquelle",
    "HuaweiFehler",
    "KeineBerechtigung",
    "NichtAngemeldet",
]
