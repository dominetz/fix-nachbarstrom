"""energie/cache.py: Zwischenspeicher mit TTL je Abfrageart (Zeiten laut VERTRAG.md).

Zeit läuft nur über die falsche Uhr (Fixture `uhr`) bzw. einen festen Zeitpunkt; kein Test schläft.
"""
import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest

from energie.cache import DatenquelleMitCache, Zwischenspeicher
from energie.modelle import (Anlage, LiveWerte, Meldung, Monatsverlauf, Tagesverlauf, bilanz_berechnen,
                             bilanz_summe)
from vertrag import WIEN

JETZT = datetime(2026, 6, 17, 13, 7, tzinfo=WIEN)
MINUTE, STUNDE = 60, 3600


class ZaehlendeQuelle:
    """Datenquelle, die jeden Abruf zählt; Live-Werte mit einstellbarem Zeitpunkt."""

    def __init__(self) -> None:
        self.abrufe: list[tuple] = []
        self.live_zeitpunkt = JETZT

    async def anlagen(self):
        self.abrufe.append(("anlagen",))
        return [Anlage(id="a", name="A", ort="X", leistung_kwp=5, speicher_kwh=None, hat_wallbox=False,
                       inbetriebnahme=date(2024, 1, 1))]

    async def live(self, anlage_id):
        self.abrufe.append(("live", anlage_id))
        return LiveWerte(zeitpunkt=self.live_zeitpunkt, pv_kw=1, haus_kw=1, netz_bezug_kw=0, netz_einspeisung_kw=0,
                         speicher_laden_kw=0, speicher_entladen_kw=0, speicher_soc=None, wallbox_kw=None,
                         veraltet=False)

    async def tag(self, anlage_id, datum):
        self.abrufe.append(("tag", anlage_id, datum))
        return Tagesverlauf(datum=datum, punkte=[], bilanz=bilanz_berechnen(datum, 0, 0, 0, 0))

    async def monat(self, anlage_id, jahr, monat):
        self.abrufe.append(("monat", anlage_id, jahr, monat))
        erster = date(jahr, monat, 1)
        return Monatsverlauf(jahr=jahr, monat=monat, tage=[], summe=bilanz_berechnen(erster, 0, 0, 0, 0))

    async def meldungen(self, anlage_id):
        self.abrufe.append(("meldungen", anlage_id))
        return [Meldung(id="m1", zeit=JETZT, stufe="info", titel="t", text="x", erledigt=True)]


class Zeit:
    def __init__(self, jetzt):
        self.jetzt = jetzt

    def __call__(self):
        return self.jetzt


def mit_cache(uhr, quelle=None, jetzt=JETZT):
    zeit = Zeit(jetzt)
    quelle = quelle or ZaehlendeQuelle()
    return DatenquelleMitCache(quelle, Zwischenspeicher(uhr=uhr), jetzt=zeit), quelle, zeit


# ------------------------------------------------------------------ Zwischenspeicher

async def test_wert_gilt_bis_zum_ablauf_der_ttl(uhr):
    speicher = Zwischenspeicher(uhr=uhr)
    abrufe = []

    async def laden():
        abrufe.append(uhr())
        return f"wert-{len(abrufe)}"

    assert await speicher.hole("k", 60, laden) == "wert-1"
    uhr.vor(59)
    assert await speicher.hole("k", 60, laden) == "wert-1"
    uhr.vor(2)
    assert await speicher.hole("k", 60, laden) == "wert-2"
    assert len(abrufe) == 2


async def test_parallele_anfragen_loesen_nur_einen_abruf_aus(uhr):
    speicher = Zwischenspeicher(uhr=uhr)
    freigabe = asyncio.Event()
    abrufe = 0

    async def laden():
        nonlocal abrufe
        abrufe += 1
        await freigabe.wait()
        return object()

    aufgaben = [asyncio.create_task(speicher.hole("k", 60, laden)) for _ in range(20)]
    await asyncio.sleep(0)
    freigabe.set()
    werte = await asyncio.gather(*aufgaben)
    assert abrufe == 1
    assert all(w is werte[0] for w in werte)


async def test_fehler_wird_nicht_gespeichert(uhr):
    speicher = Zwischenspeicher(uhr=uhr)
    versuche = 0

    async def laden():
        nonlocal versuche
        versuche += 1
        if versuche == 1:
            raise RuntimeError("Huawei gerade nicht erreichbar")
        return "wert"

    with pytest.raises(RuntimeError):
        await speicher.hole("k", 60, laden)
    assert await speicher.hole("k", 60, laden) == "wert"      # ohne dass die Zeit weiterläuft
    assert versuche == 2
    assert await speicher.hole("k", 60, laden) == "wert"
    assert versuche == 2


async def test_gescheiterter_abruf_trifft_alle_wartenden_aber_nicht_die_naechste_anfrage(uhr):
    speicher = Zwischenspeicher(uhr=uhr)
    freigabe = asyncio.Event()
    versuche = 0

    async def laden():
        nonlocal versuche
        versuche += 1
        if versuche == 1:
            await freigabe.wait()
            raise RuntimeError("abgelehnt")
        return "wert"

    aufgaben = [asyncio.create_task(speicher.hole("k", 60, laden)) for _ in range(5)]
    await asyncio.sleep(0)
    freigabe.set()
    ergebnisse = await asyncio.gather(*aufgaben, return_exceptions=True)
    assert all(isinstance(e, RuntimeError) for e in ergebnisse)
    assert versuche == 1, "Wartende dürfen nach einem Fehler nicht nacheinander selbst abrufen"
    assert await speicher.hole("k", 60, laden) == "wert"
    assert versuche == 2


async def test_schluessel_sind_unabhaengig(uhr):
    speicher = Zwischenspeicher(uhr=uhr)

    async def laden_a():
        return "a"

    async def laden_b():
        return "b"

    assert await speicher.hole(("live", "x"), 60, laden_a) == "a"
    assert await speicher.hole(("live", "y"), 60, laden_b) == "b"
    assert await speicher.hole(("live", "x"), 60, laden_b) == "a"


async def test_speicher_waechst_nicht_ueber_die_hoechstzahl(uhr):
    speicher = Zwischenspeicher(uhr=uhr, max_eintraege=3)
    for i in range(10):
        async def laden(i=i):
            return i
        await speicher.hole(i, 3600, laden)
    assert len(speicher) <= 3

    async def nie():
        raise AssertionError("der neueste Eintrag muss noch im Speicher sein")

    assert await speicher.hole(9, 3600, nie) == 9


# ------------------------------------------------------------------ Cache-Zeiten laut Vertrag

CACHE_ZEITEN = [
    ("live", lambda q: q.live("a"), 5 * MINUTE),
    ("tag heute", lambda q: q.tag("a", JETZT.date()), 15 * MINUTE),
    ("tag vergangen", lambda q: q.tag("a", JETZT.date() - timedelta(days=1)), 24 * STUNDE),
    ("monat", lambda q: q.monat("a", 2026, 6), STUNDE),
    ("meldungen", lambda q: q.meldungen("a"), 10 * MINUTE),
    ("anlagen", lambda q: q.anlagen(), 24 * STUNDE),
]


@pytest.mark.parametrize("art, abfrage, ttl", CACHE_ZEITEN, ids=[c[0] for c in CACHE_ZEITEN])
async def test_cache_zeiten_laut_vertrag(uhr, art, abfrage, ttl):
    cache, quelle, _ = mit_cache(uhr)
    erstes = await abfrage(cache)
    uhr.vor(ttl - 5)
    assert await abfrage(cache) == erstes
    assert len(quelle.abrufe) == 1, f"{art}: vor Ablauf von {ttl} s erneut abgerufen"
    uhr.vor(10)
    await abfrage(cache)
    assert len(quelle.abrufe) == 2, f"{art}: nach {ttl} s nicht neu abgerufen"


class QuelleMitMonat(ZaehlendeQuelle):
    """Monat und heutiger Tag aus denselben Werten; `pv_heute` ändert sich im Lauf des Tages."""

    def __init__(self) -> None:
        super().__init__()
        self.pv_heute = 5.0

    async def tag(self, anlage_id, datum):
        self.abrufe.append(("tag", anlage_id, datum))
        return Tagesverlauf(datum=datum, punkte=[], bilanz=bilanz_berechnen(datum, self.pv_heute, 4, 1, 2))

    async def monat(self, anlage_id, jahr, monat):
        self.abrufe.append(("monat", anlage_id, jahr, monat))
        tage = [bilanz_berechnen(date(jahr, monat, 16), 10, 8, 2, 4)]
        if (jahr, monat) == (JETZT.year, JETZT.month):
            tage.append(bilanz_berechnen(JETZT.date(), self.pv_heute, 4, 1, 2))
        return Monatsverlauf(jahr=jahr, monat=monat, tage=tage, summe=bilanz_summe(date(jahr, monat, 1), tage))


async def test_monat_zeigt_heute_dieselbe_bilanz_wie_die_tagesansicht(uhr):
    cache, quelle, _ = mit_cache(uhr, QuelleMitMonat())
    vorher = await cache.monat("a", 2026, 6)              # ohne gespeicherten Tag: unverändert
    assert vorher.tage[-1].pv_kwh == 5.0
    quelle.pv_heute = 7.5
    uhr.vor(20 * MINUTE)                                   # Monat (1 h) noch gültig, Tag wird frisch geholt
    tag = await cache.tag("a", JETZT.date())
    m = await cache.monat("a", 2026, 6)
    assert [a for a in quelle.abrufe if a[0] == "monat"] == [("monat", "a", 2026, 6)], "kein neuer Monatsabruf"
    assert m.tage[-1] == tag.bilanz
    assert m.summe.pv_kwh == pytest.approx(17.5)
    assert m.summe.autarkie_prozent == bilanz_summe(date(2026, 6, 1), m.tage).autarkie_prozent
    assert (await cache.monat("a", 2026, 5)).tage[-1].datum == date(2026, 5, 16), "vergangene Monate unverändert"


async def test_tage_und_anlagen_haben_eigene_eintraege(uhr):
    cache, quelle, _ = mit_cache(uhr)
    gestern = JETZT.date() - timedelta(days=1)
    for _ in range(2):
        await cache.tag("a", gestern)
        await cache.tag("a", gestern - timedelta(days=1))
        await cache.tag("b", gestern)
        await cache.live("a")
        await cache.live("b")
    assert len(quelle.abrufe) == 5


async def test_live_wird_beim_ausliefern_als_veraltet_markiert(uhr):
    """Live-Werte liegen bis zu 5 min im Speicher; 'veraltet' (älter als 15 min) gilt beim Ausliefern."""
    cache, quelle, zeit = mit_cache(uhr)
    quelle.live_zeitpunkt = JETZT - timedelta(minutes=14)
    assert (await cache.live("a")).veraltet is False
    zeit.jetzt += timedelta(minutes=2)
    uhr.vor(2 * MINUTE)
    werte = await cache.live("a")
    assert len(quelle.abrufe) == 1
    assert werte.veraltet is True


async def test_veraltet_auch_in_der_nacht_der_zeitumstellung(uhr):
    zeitpunkt = datetime(2026, 10, 24, 23, 58, tzinfo=timezone.utc).astimezone(WIEN)   # 01:58 Sommerzeit
    jetzt = datetime(2026, 10, 25, 1, 10, tzinfo=timezone.utc).astimezone(WIEN)        # 02:10 Winterzeit
    cache, quelle, _ = mit_cache(uhr, jetzt=jetzt)
    quelle.live_zeitpunkt = zeitpunkt
    assert (await cache.live("a")).veraltet is True      # 72 Minuten alt
