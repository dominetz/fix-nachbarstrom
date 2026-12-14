"""energie/huawei/drossel.py: Mindestabstand je Schnittstelle und Sperre nach Ablehnung.

Falsche Uhr (Fixture `uhr`): `schlafen` stellt die Uhr vor, statt zu warten.
"""
import asyncio

import pytest

from energie.huawei.drossel import Drossel, Gesperrt


def drossel(uhr, abstand=60.0, **weitere) -> Drossel:
    return Drossel(abstand, uhr=uhr, schlafen=uhr.schlafen, **weitere)


async def aufrufen(d: Drossel, schnittstelle: str, dauer: float = 0.0, uhr=None) -> float:
    """Ein Aufruf durch die Drossel; liefert, wie lange vorher gewartet wurde."""
    vorher = len(uhr.geschlafen)
    async with d.aufruf(schnittstelle):
        if dauer:
            uhr.vor(dauer)        # so lange "dauert" die Anfrage an Huawei
    return sum(uhr.geschlafen[vorher:])


async def test_erster_aufruf_sofort_zweiter_nach_dem_mindestabstand(uhr):
    d = drossel(uhr)
    assert await aufrufen(d, "getDevRealKpi", uhr=uhr) == 0
    beginn = uhr()
    assert await aufrufen(d, "getDevRealKpi", uhr=uhr) == pytest.approx(60)
    assert uhr() - beginn == pytest.approx(60)


async def test_schnittstellen_sind_unabhaengig(uhr):
    d = drossel(uhr)
    await aufrufen(d, "getDevRealKpi", uhr=uhr)
    assert await aufrufen(d, "getKpiStationDay", uhr=uhr) == 0
    assert await aufrufen(d, "getAlarmList", uhr=uhr) == 0
    assert d.wartezeit("getDevRealKpi") == pytest.approx(60)


async def test_abstand_zaehlt_ab_dem_ende_des_aufrufs(uhr):
    d = drossel(uhr)
    await aufrufen(d, "stations", dauer=10, uhr=uhr)       # Huawei antwortet nach 10 s
    assert await aufrufen(d, "stations", uhr=uhr) == pytest.approx(60)


async def test_nach_ablauf_des_abstands_kein_warten(uhr):
    d = drossel(uhr)
    await aufrufen(d, "stations", uhr=uhr)
    uhr.vor(61)
    assert await aufrufen(d, "stations", uhr=uhr) == 0


async def test_abstand_gilt_auch_nach_einem_fehler(uhr):
    d = drossel(uhr)
    with pytest.raises(RuntimeError):
        async with d.aufruf("getDevRealKpi"):
            raise RuntimeError("Huawei hat geantwortet, aber mit Fehler")
    assert await aufrufen(d, "getDevRealKpi", uhr=uhr) == pytest.approx(60)


async def test_eigene_abstaende_je_schnittstelle(uhr):
    d = drossel(uhr, abstaende={"getKpiStationDay": 120})
    await aufrufen(d, "getKpiStationDay", uhr=uhr)
    await aufrufen(d, "getDevRealKpi", uhr=uhr)
    assert await aufrufen(d, "getKpiStationDay", uhr=uhr) == pytest.approx(120)
    assert d.wartezeit("getDevRealKpi") == pytest.approx(0)      # inzwischen 120 s vergangen


async def test_warteschlange_der_reihe_nach_mit_abstand(uhr):
    d = drossel(uhr)
    reihenfolge = []

    async def kunde(nummer):
        async with d.aufruf("getDevRealKpi"):
            reihenfolge.append((nummer, uhr()))

    aufgaben = [asyncio.create_task(kunde(n)) for n in range(4)]
    await asyncio.gather(*aufgaben)
    assert [n for n, _ in reihenfolge] == [0, 1, 2, 3]
    zeiten = [z for _, z in reihenfolge]
    assert all(b - a == pytest.approx(60) for a, b in zip(zeiten, zeiten[1:]))


async def test_sperre_nach_ablehnung_wirft_sofort(uhr):
    d = drossel(uhr)
    d.sperren("getDevRealKpi", 120)
    with pytest.raises(Gesperrt) as info:
        async with d.aufruf("getDevRealKpi"):
            pytest.fail("während der Sperre darf kein Aufruf durchgehen")
    assert info.value.rest == pytest.approx(120)
    assert uhr.geschlafen == [], "bei einer Sperre wird nicht gewartet"
    assert await aufrufen(d, "getKpiStationDay", uhr=uhr) == 0     # andere Schnittstellen laufen weiter
    uhr.vor(121)
    assert await aufrufen(d, "getDevRealKpi", uhr=uhr) == 0


async def test_sperre_trifft_auch_schon_wartende(uhr):
    d = drossel(uhr)
    ergebnisse = []
    freigabe = asyncio.Event()

    async def erster():
        async with d.aufruf("getDevRealKpi"):
            await freigabe.wait()
            d.sperren("getDevRealKpi", 300)        # Huawei hat mit 407 abgelehnt

    async def zweiter():
        try:
            async with d.aufruf("getDevRealKpi"):
                ergebnisse.append("durchgelassen")
        except Gesperrt:
            ergebnisse.append("gesperrt")

    a = asyncio.create_task(erster())
    await asyncio.sleep(0)
    b = asyncio.create_task(zweiter())
    await asyncio.sleep(0)
    freigabe.set()
    await asyncio.gather(a, b)
    assert ergebnisse == ["gesperrt"]
    assert sum(uhr.geschlafen) < 60, "Wartende sollen nicht erst den Abstand absitzen"


async def test_laengere_sperre_bleibt_bestehen(uhr):
    d = drossel(uhr)
    d.sperren("getKpiStationDay", 3600)
    d.sperren("getKpiStationDay", 10)
    assert d.gesperrt_fuer("getKpiStationDay") == pytest.approx(3600)
    assert d.wartezeit("getKpiStationDay") == pytest.approx(3600)


async def test_ohne_abstand_wird_nie_gewartet(uhr):
    d = drossel(uhr, abstand=0)
    for _ in range(5):
        assert await aufrufen(d, "getDevRealKpi", uhr=uhr) == 0


def test_negative_abstaende_sind_ungueltig():
    with pytest.raises(ValueError):
        Drossel(-1)
    with pytest.raises(ValueError):
        Drossel(60, abstaende={"getDevRealKpi": -5})
