"""energie/huawei/drossel.py: Abrufgrenzen je API-Konto [H26 4.2], gleitende Fenster, Warteschlange,
sofortige Absage bei erschöpftem Kontingent und Sperre nach Ablehnung.

[H26] = Huawei, SmartPVMS 26.2.0 Northbound API Reference (Kapitel 4.2: Beispiele mit 20 bzw. 120
Anlagen und Geräten; 6.2: alte Regel). Falsche Uhr (Fixture `uhr`): `schlafen` stellt die Uhr vor,
statt zu warten; für mehrere gleichzeitig Wartende der Zeitraffer unten.
"""
import asyncio
import heapq
import itertools

import pytest

from energie.huawei.drossel import (ANMELDUNG, FUENF_MINUTEN, HALBE_STUNDE, MINUTE, TAG, VERLAUF, Abrufgrenzen,
                                    Drossel, Gesperrt, Grenze, KontingentErschoepft)


def drossel(uhr, anlagen=1, geraete=None, **weitere) -> Drossel:
    return Drossel(Abrufgrenzen(anlagen, geraete or {}), uhr=uhr, schlafen=uhr.schlafen, **weitere)


async def aufrufen(d: Drossel, schluessel: str, uhr, dauer: float = 0.0, **optionen) -> float:
    """Ein Aufruf durch die Drossel; liefert, wie lange vorher gewartet wurde."""
    vorher = len(uhr.geschlafen)
    async with d.aufruf(schluessel, **optionen):
        if dauer:
            uhr.vor(dauer)        # so lange "dauert" die Anfrage an Huawei
    return sum(uhr.geschlafen[vorher:])


async def ruhe(runden: int = 20) -> None:
    """Andere Aufgaben laufen lassen, bis sie schlafen oder warten."""
    for _ in range(runden):
        await asyncio.sleep(0)


class Zeitraffer:
    """Uhr für mehrere gleichzeitig Wartende (die Fixture `uhr` stellt bei jedem Schlafen die eine
    gemeinsame Uhr vor und taugt daher nur für einen Wartenden): `schlafen` wartet auf seinen
    Weckzeitpunkt, `ablaufen` springt jeweils zum nächsten, sobald alle Aufgaben schlafen."""

    def __init__(self, start: float = 1000.0) -> None:
        self.zeit = start
        self._wecker: list[tuple[float, int, asyncio.Future]] = []
        self._folge = itertools.count()

    def __call__(self) -> float:
        return self.zeit

    async def schlafen(self, sekunden: float) -> None:
        wecker = asyncio.get_running_loop().create_future()
        heapq.heappush(self._wecker, (self.zeit + sekunden, next(self._folge), wecker))
        await wecker

    async def ablaufen(self, *aufgaben: asyncio.Task) -> None:
        while True:
            await ruhe()
            if all(a.done() for a in aufgaben) or not self._wecker:
                break
            zeit, _, wecker = heapq.heappop(self._wecker)
            self.zeit = max(self.zeit, zeit)
            if not wecker.done():
                wecker.set_result(None)
        assert all(a.done() for a in aufgaben), "Aufgaben warten auf etwas anderes als die Uhr"
        for a in aufgaben:
            a.result()


def grenze(grenzen: Abrufgrenzen, schluessel: str) -> Grenze:
    """Die (erste) Grenze für `schluessel` nach der neuen Regel."""
    return grenzen.regeln(schluessel)[0][1]


# ------------------------------------------------------------------ Grenzen laut [H26 4.2]

@pytest.mark.parametrize("anlagen, stations, getdevlist, echtzeit_anlagen, berichte", [
    (20, 34, 25, 1, 25),       # Beispiele mit 20 Anlagen
    (120, 44, 26, 2, 26),      # Beispiele mit 120 Anlagen
    (100, 34, 25, 1, 25),      # "je angefangene 100"
    (101, 44, 26, 2, 26),
])
def test_grenzen_nach_anlagenzahl(anlagen, stations, getdevlist, echtzeit_anlagen, berichte):
    g = Abrufgrenzen(anlagen)
    assert grenze(g, "stations") == Grenze(stations, TAG)
    assert grenze(g, "getDevList") == Grenze(getdevlist, TAG)
    assert grenze(g, "getStationRealKpi") == Grenze(echtzeit_anlagen, FUENF_MINUTEN)
    for name in ("getKpiStationHour", "getKpiStationDay", "getKpiStationMonth", "getKpiStationYear"):
        assert grenze(g, name) == Grenze(berichte, TAG)


def test_echtzeit_je_geraetetyp():
    """Σ Roundup(N_t/100) in 5 Minuten, gezählt je Typ: 120 Wechselrichter 2, 20 Zähler 1."""
    g = Abrufgrenzen(20, {38: 120, 47: 20})
    assert g.regeln("getDevRealKpi:38") == [("getDevRealKpi:38", Grenze(2, FUENF_MINUTEN))]
    assert g.regeln("getDevRealKpi:47") == [("getDevRealKpi:47", Grenze(1, FUENF_MINUTEN))]
    assert grenze(g, "getDevRealKpi:39") == Grenze(1, FUENF_MINUTEN)   # unbekannter Bestand: mindestens 1


@pytest.mark.parametrize("geraete, abstand", [
    ({38: 20, 47: 10}, 20.0),            # Beispiel: 0,05 Aufrufe je Sekunde, also alle 20 s
    ({38: 600, 47: 600}, 0.5),           # Beispiel: 2 je Sekunde
    ({1: 1, 39: 1, 47: 1}, 200.0),       # eine Wohnhausanlage
    ({1: 1, 39: 1, 47: 1, 62: 1}, 200.0),  # Dongle (62) kennt der Verlauf nicht: zählt nicht
    ({}, 600.0),                          # noch kein Bestand: ein Gerät
])
def test_verlauf_ein_aufruf_je_600_durch_n_sekunden(geraete, abstand):
    assert grenze(Abrufgrenzen(1, geraete), VERLAUF) == Grenze(1, abstand)


@pytest.mark.parametrize("anlagen, geraete, erlaubt", [
    (20, {38: 20, 47: 20}, 2),           # Beispiel: MAX(1, 1 + 1)
    (120, {38: 120, 47: 120}, 4),        # Beispiel: MAX(2, 2 + 2)
    (250, {38: 20}, 3),                  # mehr Anlagen als Geräte: Roundup(250/100)
    (1, {38: 1, 62: 1}, 1),              # Dongle kennt getDevRealKpi nicht: zählt nicht
])
def test_alarme_je_halbe_stunde(anlagen, geraete, erlaubt):
    assert grenze(Abrufgrenzen(anlagen, geraete), "getAlarmList") == Grenze(erlaubt, HALBE_STUNDE)


def test_anmeldung_und_unbekannte_schnittstellen():
    g = Abrufgrenzen()
    assert g.regeln("login") == [("login", ANMELDUNG)] and ANMELDUNG == Grenze(5, 10 * MINUTE)
    assert g.regeln("logout") == [("logout", ANMELDUNG)]
    # nicht beschrieben (hier: Geräte-Tageswerte): so streng wie die strengsten beschriebenen
    assert g.regeln("getDevKpiDay") == [("getDevKpiDay", Grenze(1, MINUTE)), ("getDevKpiDay", Grenze(24, TAG))]


def test_alte_regel_zusaetzlich_je_minute():
    """[H26 6.2]: Verlauf 1/min, getDevRealKpi 10/min über alle Typen zusammen."""
    g = Abrufgrenzen(120, {38: 600, 47: 600}, alte_regel=True)
    assert g.regeln(VERLAUF) == [(VERLAUF, Grenze(1, 0.5)), (VERLAUF, Grenze(1, MINUTE))]
    assert g.regeln("getDevRealKpi:38") == [("getDevRealKpi:38", Grenze(6, FUENF_MINUTEN)),
                                            ("getDevRealKpi", Grenze(10, MINUTE))]
    assert ("getStationRealKpi", Grenze(30, MINUTE)) in g.regeln("getStationRealKpi")
    assert g.regeln("login") == [("login", ANMELDUNG)]   # Login: eigene Grenze, keine aus 6.2


def test_ungueltige_angaben():
    with pytest.raises(ValueError):
        Grenze(0, 60)
    with pytest.raises(ValueError):
        Grenze(1, 0)
    with pytest.raises(ValueError):
        Abrufgrenzen(-1)
    with pytest.raises(ValueError):
        Abrufgrenzen(1, {38: -2})
    with pytest.raises(ValueError):
        Drossel(hoechstens_warten=-1)


# ------------------------------------------------------------------ Fenster, Warten, Absage

async def test_fuenf_minuten_je_typ_und_typen_unabhaengig(uhr):
    d = drossel(uhr, geraete={1: 1, 47: 1}, hoechstens_warten=FUENF_MINUTEN)
    assert await aufrufen(d, "getDevRealKpi:1", uhr) == 0
    assert await aufrufen(d, "getDevRealKpi:47", uhr) == 0          # anderer Typ: eigenes Kontingent
    assert d.wartezeit("getDevRealKpi:1") == pytest.approx(300)
    assert await aufrufen(d, "getDevRealKpi:1", uhr) == pytest.approx(300)


async def test_zu_weit_entfernter_platz_sofort_absage_ohne_warten(uhr):
    d = drossel(uhr, geraete={1: 1})                                # Standard: höchstens 60 s warten
    await aufrufen(d, "getDevRealKpi:1", uhr)
    uhr.vor(200)
    with pytest.raises(KontingentErschoepft) as info:
        async with d.aufruf("getDevRealKpi:1"):
            pytest.fail("ohne Platz darf kein Aufruf durchgehen")
    assert info.value.rest == pytest.approx(100)
    assert uhr.geschlafen == []
    uhr.vor(40)                                                     # jetzt nur noch 60 s
    assert await aufrufen(d, "getDevRealKpi:1", uhr) == pytest.approx(60)


async def test_tagesgrenze_im_gleitenden_fenster(uhr):
    d = drossel(uhr)                                                # getKpiStationDay: 25 am Tag
    for _ in range(25):
        assert await aufrufen(d, "getKpiStationDay", uhr) == 0
        uhr.vor(60)
    with pytest.raises(KontingentErschoepft) as info:
        await aufrufen(d, "getKpiStationDay", uhr)
    assert info.value.rest == pytest.approx(TAG - 25 * 60)          # der erste fällt nach 24 h heraus
    uhr.vor(TAG - 25 * 60)
    assert await aufrufen(d, "getKpiStationDay", uhr) == 0
    with pytest.raises(KontingentErschoepft):                       # der zweite erst eine Minute später
        await aufrufen(d, "getKpiStationDay", uhr, hoechstens_warten=30)
    assert await aufrufen(d, "getKpiStationDay", uhr) == pytest.approx(60)


async def test_zaehlt_ab_dem_ende_des_aufrufs_auch_nach_fehler(uhr):
    d = drossel(uhr, geraete={38: 3}, hoechstens_warten=TAG)        # Verlauf: einer je 200 s
    await aufrufen(d, VERLAUF, uhr, dauer=10)                       # Huawei antwortet nach 10 s
    assert d.wartezeit(VERLAUF) == pytest.approx(200)
    with pytest.raises(RuntimeError):
        async with d.aufruf(VERLAUF):                               # nach 200 s, endet mit Fehler
            raise RuntimeError("Huawei hat geantwortet, aber mit Fehler")
    assert await aufrufen(d, VERLAUF, uhr) == pytest.approx(200)    # der gescheiterte zählt mit


async def test_warteschlange_der_reihe_nach():
    uhr = Zeitraffer()
    d = drossel(uhr, geraete={38: 30}, hoechstens_warten=TAG)       # 30 Geräte: einer je 20 s
    beginn = []

    async def kunde(nummer):
        async with d.aufruf(VERLAUF):
            beginn.append((nummer, uhr()))
            await uhr.schlafen(5)                                    # Huawei antwortet nach 5 s

    await uhr.ablaufen(*(asyncio.create_task(kunde(n)) for n in range(4)))
    assert beginn == [(0, 1000), (1, 1025), (2, 1050), (3, 1075)]   # je 20 s nach dem Ende des vorigen


async def test_absage_wenn_die_schlange_zu_lang_ist_abbrecher_zaehlen_nicht():
    """Zwei warten schon (Plätze in 200 und 400 s): der dritte käme erst in 600 s dran."""
    uhr = Zeitraffer()
    d = drossel(uhr, geraete={38: 3}, hoechstens_warten=450)        # Verlauf: einer je 200 s

    async def anfrage():
        async with d.aufruf(VERLAUF):
            pass

    await anfrage()
    erster, zweiter = asyncio.create_task(anfrage()), asyncio.create_task(anfrage())
    await ruhe()
    assert d.wartezeit(VERLAUF) == pytest.approx(600)
    with pytest.raises(KontingentErschoepft) as info:
        await anfrage()
    assert info.value.rest == pytest.approx(600)
    zweiter.cancel()                                                 # wer aufgibt, zählt nicht
    await ruhe()
    assert zweiter.cancelled() and d.wartezeit(VERLAUF) == pytest.approx(400)
    await uhr.ablaufen(erster)
    assert uhr() == pytest.approx(1200)


async def test_mehrere_gleichzeitig_wenn_das_fenster_es_erlaubt(uhr):
    d = drossel(uhr, anlagen=120, geraete={38: 120, 47: 120})       # Alarme: 4 je 30 min
    laufend = asyncio.Event()
    drin = 0

    async def lange():
        nonlocal drin
        async with d.aufruf("getAlarmList"):
            drin += 1
            await laufend.wait()

    aufgaben = [asyncio.create_task(lange()) for _ in range(4)]
    for _ in range(5):
        await asyncio.sleep(0)
    assert drin == 4 and uhr.geschlafen == []
    with pytest.raises(KontingentErschoepft):                       # der fünfte: erst nach 30 min
        await aufrufen(d, "getAlarmList", uhr)
    laufend.set()
    await asyncio.gather(*aufgaben)


async def test_bestand_aendert_die_grenzen(uhr):
    d = drossel(uhr, hoechstens_warten=TAG)
    await aufrufen(d, VERLAUF, uhr)
    assert d.wartezeit(VERLAUF) == pytest.approx(600)               # ohne Bestand: ein Gerät
    d.bestand(10, {38: 10, 47: 10, 39: 10})                         # 30 Geräte: einer je 20 s
    assert d.wartezeit(VERLAUF) == pytest.approx(20)


async def test_unbegrenzt_wartet_nie_sperren_gelten_trotzdem(uhr):
    d = Drossel(unbegrenzt=True, uhr=uhr, schlafen=uhr.schlafen)
    for _ in range(50):
        assert await aufrufen(d, "getKpiStationDay", uhr) == 0
    d.bestand(5, {38: 5})                                           # ohne Wirkung, ohne Fehler
    d.sperren("getKpiStationDay", 60)
    with pytest.raises(Gesperrt):
        await aufrufen(d, "getKpiStationDay", uhr)


# ------------------------------------------------------------------ Sperre nach Ablehnung durch Huawei

async def test_sperre_nach_ablehnung_wirft_sofort(uhr):
    d = drossel(uhr, geraete={1: 1, 47: 1})
    d.sperren("getDevRealKpi:1", 120)
    with pytest.raises(Gesperrt) as info:
        async with d.aufruf("getDevRealKpi:1"):
            pytest.fail("während der Sperre darf kein Aufruf durchgehen")
    assert not isinstance(info.value, KontingentErschoepft)
    assert info.value.rest == pytest.approx(120) and info.value.schnittstelle == "getDevRealKpi"
    with pytest.raises(Gesperrt):                                   # Huawei zählt alle Typen zusammen
        await aufrufen(d, "getDevRealKpi:47", uhr)
    assert uhr.geschlafen == [], "bei einer Sperre wird nicht gewartet"
    assert await aufrufen(d, "getKpiStationDay", uhr) == 0          # andere Schnittstellen laufen weiter
    uhr.vor(121)
    assert await aufrufen(d, "getDevRealKpi:1", uhr) == 0


async def test_sperre_trifft_auch_schon_wartende():
    """Wer schon wartet, ruft nach einer Sperre nicht mehr durch, sondern bekommt Gesperrt."""
    uhr = Zeitraffer()
    d = drossel(uhr, geraete={38: 3}, hoechstens_warten=TAG)
    ergebnisse = []

    async def erster():
        async with d.aufruf(VERLAUF):
            await uhr.schlafen(30)
            d.sperren(VERLAUF, 3000)                                 # Huawei hat mit 407 abgelehnt

    async def zweiter():
        try:
            async with d.aufruf(VERLAUF):
                ergebnisse.append("durchgelassen")
        except Gesperrt as fehler:
            ergebnisse.append(("gesperrt", uhr(), round(fehler.rest)))

    a = asyncio.create_task(erster())
    await ruhe()
    b = asyncio.create_task(zweiter())
    await uhr.ablaufen(a, b)
    assert ergebnisse == [("gesperrt", 1200, 2830)]                  # an seinem Platz, ohne Anfrage


def test_laengere_sperre_bleibt_bestehen(uhr):
    d = drossel(uhr)
    d.sperren("getKpiStationDay", 3600)
    d.sperren("getKpiStationDay", 10)
    assert d.gesperrt_fuer("getKpiStationDay") == pytest.approx(3600)
    assert d.wartezeit("getKpiStationDay") == pytest.approx(3600)
