"""Anbindung an Huawei FusionSolar über die Northbound API (SmartPVMS 26.2.0, API-Konto-Modus).

- client.py:      HTTP-Client mit Login, Token und Fehlerbehandlung (failCodes nach [H26 6.1])
- drossel.py:     Abrufgrenzen je API-Konto [H26 4.2] in gleitenden Fenstern, Sperre nach Ablehnung
- datenquelle.py: HuaweiDatenquelle, Abbildung auf energie/modelle.py, fragt für alle Anlagen zusammen

Für Tests: Drossel(unbegrenzt=True) schaltet die Grenzen ab (Sperren gelten weiter);
Drossel(Abrufgrenzen(...), uhr=..., schlafen=...) mit falscher Uhr prüft Fenster und Sperren ohne
echtes Warten.
"""
from .client import (AbrufLimitErreicht, AnmeldungFehlgeschlagen, HuaweiClient, HuaweiFehler,
                     KeineBerechtigung, NichtAngemeldet)
from .datenquelle import HuaweiDatenquelle
from .drossel import Abrufgrenzen, Drossel, Gesperrt, Grenze, KontingentErschoepft

__all__ = [
    "AbrufLimitErreicht",
    "Abrufgrenzen",
    "AnmeldungFehlgeschlagen",
    "Drossel",
    "Gesperrt",
    "Grenze",
    "HuaweiClient",
    "HuaweiDatenquelle",
    "HuaweiFehler",
    "KeineBerechtigung",
    "KontingentErschoepft",
    "NichtAngemeldet",
]
