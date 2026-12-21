"""energie/demo.py: DemoDatenquelle (Beispieldaten) gegen Vertrag und Physik.

Die Zeit der Datenquelle wird über DemoDatenquelle(jetzt=...) fest eingestellt. Für Tests, die
viele Zeitpunkte durchgehen, teilt sich eine Datenquelle die Uhr (die SoC-Kette bleibt dann im
Speicher, sonst wird jeder Tag vom Vormonat an neu gerechnet).
"""
import asyncio
from datetime import date, datetime, time, timedelta, timezone

import pytest

import vertrag
from energie.datenquelle import Datenquelle
from energie.demo import DemoDatenquelle

WIEN = vertrag.WIEN
ID = "demo-1"
JETZT = datetime(2026, 6, 17, 13, 7, 30, tzinfo=WIEN)        # Mittwoch, Sommer
SPAETER = datetime(2026, 12, 14, 12, 0, tzinfo=WIEN)          # alle untersuchten Tage liegen davor
STUNDEN_JE_PUNKT = 5 / 60
ENERGIE_TOLERANZ = 1e-6


class Uhr:
    def __init__(self, jetzt: datetime) -> None:
        self.jetzt = jetzt

    def __call__(self) -> datetime:
        return self.jetzt


def quelle(jetzt: datetime = JETZT) -> tuple[DemoDatenquelle, Uhr]:
    uhr = Uhr(jetzt)
    return DemoDatenquelle(jetzt=uhr), uhr


def json_daten(modell) -> dict:
    return modell.model_dump(mode="json")


def schritte_bis(jetzt: datetime) -> int:
    """Zahl der 5-Minuten-Schritte von Mitternacht (Wien) bis einschließlich `jetzt`."""
    beginn = datetime.combine(jetzt.date(), time(0), tzinfo=WIEN).astimezone(timezone.utc)
    return int((jetzt.astimezone(timezone.utc) - beginn) // timedelta(minutes=5)) + 1


# Tage aus vier Monaten (Winter, Sommerzeit-Beginn, Sommer, Sommerzeit-Ende), einmal je Modul gerechnet
MONATE = [(2026, 1), (2026, 3), (2026, 6), (2026, 10)]


@pytest.fixture(scope="module")
def tage() -> dict[date, object]:
    async def rechnen():
        q, _ = quelle(SPAETER)
        ergebnis = {}
        for jahr, monat in MONATE:
            tag = date(jahr, monat, 1) - timedelta(days=1)     # Vortag für den SoC zu Beginn
            ende = date(jahr + monat // 12, monat % 12 + 1, 1)
            while tag < ende:
                ergebnis[tag] = await q.tag(ID, tag)
                tag += timedelta(days=1)
        return ergebnis

    return asyncio.run(rechnen())


def _untersuchte_tage(tage):
    return [t for d, t in sorted(tage.items()) if (d.year, d.month) in MONATE]


# ------------------------------------------------------------------ Grundlagen

async def test_zwei_demo_anlagen_nach_vertrag():
    q, _ = quelle()
    assert isinstance(q, Datenquelle)
    anlagen = await q.anlagen()
    # VERTRAG-WOW: zweite Anlage ohne Speicher und Wallbox; Gemeinschaft (B1): dritte mit GEA
    assert [a.id for a in anlagen] == [ID, "demo-2", "demo-3"]
    for anlage in anlagen:
        vertrag.anlage(json_daten(anlage))
    assert anlagen[0].hat_wallbox and anlagen[0].speicher_kwh
    assert not anlagen[1].hat_wallbox and anlagen[1].speicher_kwh is None
    assert not anlagen[2].hat_wallbox and anlagen[2].speicher_kwh == 15.0


async def test_unbekannte_anlage_wirft_key_error():
    q, _ = quelle()
    for aufruf in (q.live("NE=123"), q.tag("NE=123", date(2026, 6, 1)), q.monat("NE=123", 2026, 6),
                   q.meldungen("NE=123")):
        with pytest.raises(KeyError):
            await aufruf


async def test_zukunft_wirft_value_error():
    q, _ = quelle()
    with pytest.raises(ValueError):
        await q.tag(ID, JETZT.date() + timedelta(days=1))
    with pytest.raises(ValueError):
        await q.monat(ID, 2026, 7)
    with pytest.raises(ValueError):
        await q.monat(ID, 2027, 1)
    # heute und der laufende Monat gehen
    await q.tag(ID, JETZT.date())
    await q.monat(ID, 2026, 6)


async def test_gleiche_eingaben_gleiche_werte_auch_nach_neustart_und_in_anderer_reihenfolge():
    erste, _ = quelle()
    zweite, _ = quelle()                     # "Neustart": frische Datenquelle ohne Zwischenstände
    tage = [date(2026, 6, 16), date(2026, 1, 10), date(2025, 11, 30), JETZT.date()]
    ergebnisse_erste = [await erste.tag(ID, d) for d in tage]
    ergebnisse_zweite = [await zweite.tag(ID, d) for d in reversed(tage)][::-1]
    assert ergebnisse_erste == ergebnisse_zweite
    assert await erste.monat(ID, 2026, 2) == await zweite.monat(ID, 2026, 2)
    assert await erste.live(ID) == await zweite.live(ID)
    assert await erste.meldungen(ID) == await zweite.meldungen(ID)


# ------------------------------------------------------------------ heute und live

async def test_heute_nur_punkte_bis_jetzt():
    q, _ = quelle()
    heute = await q.tag(ID, JETZT.date())
    vertrag.tagesverlauf(json_daten(heute))
    assert heute.punkte, "heute Mittag muss es Punkte geben"
    assert all(p.zeit <= JETZT for p in heute.punkte)
    assert len(heute.punkte) == schritte_bis(JETZT)
    assert JETZT - heute.punkte[-1].zeit < timedelta(minutes=5)


async def test_live_ist_der_letzte_punkt_von_heute():
    q, _ = quelle()
    live = await q.live(ID)
    vertrag.livewerte(json_daten(live))
    letzter = (await q.tag(ID, JETZT.date())).punkte[-1]
    assert live.zeitpunkt == letzter.zeit
    assert live.veraltet is False
    assert (live.pv_kw, live.haus_kw, live.netz_bezug_kw, live.netz_einspeisung_kw, live.speicher_soc,
            live.wallbox_kw) == (letzter.pv_kw, letzter.haus_kw, letzter.netz_bezug_kw,
                                 letzter.netz_einspeisung_kw, letzter.speicher_soc, letzter.wallbox_kw)


async def test_heute_keine_punkte_aus_der_zukunft_bei_umstellung_auf_winterzeit():
    jetzt = datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc)      # 02:30 Sommerzeit, die Uhr springt um 03:00 zurück
    q, _ = quelle(jetzt)
    heute = await q.tag(ID, date(2026, 10, 25))
    zukunft = [p.zeit.isoformat() for p in heute.punkte if p.zeit.astimezone(timezone.utc) > jetzt]
    assert zukunft == []
    live = await q.live(ID)
    assert live.zeitpunkt.astimezone(timezone.utc) <= jetzt


# ------------------------------------------------------------------ Tage und Zeitumstellung

@pytest.mark.parametrize("tag, punkte", [
    (date(2026, 1, 15), 288),
    (date(2026, 3, 29), 276),      # Sommerzeit beginnt: 23 Stunden
    (date(2026, 6, 17), 288),
    (date(2026, 10, 25), 300),     # Sommerzeit endet: 25 Stunden
])
async def test_ganzer_tag_im_5_minuten_raster_auch_bei_zeitumstellung(tag, punkte):
    beginn = datetime.combine(tag, time(0), tzinfo=WIEN)
    ende = datetime.combine(tag + timedelta(days=1), time(0), tzinfo=WIEN)
    stunden = (ende.astimezone(timezone.utc) - beginn.astimezone(timezone.utc)) / timedelta(hours=1)
    assert stunden == punkte / 12, "Testdaten: Tag mit Zeitumstellung falsch gewählt"

    q, _ = quelle(SPAETER)
    verlauf = await q.tag(ID, tag)
    vertrag.tagesverlauf(json_daten(verlauf))
    assert len(verlauf.punkte) == punkte
    utc = [p.zeit.astimezone(timezone.utc) for p in verlauf.punkte]
    assert utc[0] == beginn.astimezone(timezone.utc)
    assert all(b - a == timedelta(minutes=5) for a, b in zip(utc, utc[1:]))
    assert utc[-1] + timedelta(minutes=5) == ende.astimezone(timezone.utc)


async def test_vor_der_inbetriebnahme_keine_werte():
    q, _ = quelle()
    inbetriebnahme = (await q.anlagen())[0].inbetriebnahme
    vorher = await q.tag(ID, inbetriebnahme - timedelta(days=1))
    assert vorher.punkte == []
    vertrag.tagesverlauf(json_daten(vorher))
    assert vorher.bilanz.pv_kwh == 0
    leer = await q.monat(ID, inbetriebnahme.year, inbetriebnahme.month - 1)
    assert leer.tage == [] and leer.summe.pv_kwh == 0
    erster_monat = await q.monat(ID, inbetriebnahme.year, inbetriebnahme.month)
    assert erster_monat.tage[0].datum == inbetriebnahme


# ------------------------------------------------------------------ Energie und Speicher

def test_bilanz_ist_die_summe_der_punkte_inklusive_wallbox(tage):
    for verlauf in _untersuchte_tage(tage):
        punkte, b = verlauf.punkte, verlauf.bilanz
        vertrag.tagesverlauf(json_daten(verlauf))
        assert b.pv_kwh == pytest.approx(sum(p.pv_kw for p in punkte) * STUNDEN_JE_PUNKT, abs=ENERGIE_TOLERANZ)
        assert b.verbrauch_kwh == pytest.approx(
            sum(p.haus_kw + (p.wallbox_kw or 0) for p in punkte) * STUNDEN_JE_PUNKT, abs=ENERGIE_TOLERANZ)
        assert b.netz_bezug_kwh == pytest.approx(sum(p.netz_bezug_kw for p in punkte) * STUNDEN_JE_PUNKT,
                                                 abs=ENERGIE_TOLERANZ)
        assert b.einspeisung_kwh == pytest.approx(sum(p.netz_einspeisung_kw for p in punkte) * STUNDEN_JE_PUNKT,
                                                  abs=ENERGIE_TOLERANZ)


def test_speicher_soc_zwischen_10_und_100_und_ohne_spruenge(tage):
    socs = [p.speicher_soc for v in _untersuchte_tage(tage) for p in v.punkte]
    assert all(s is not None and 10 <= s <= 100 for s in socs)
    assert min(socs) == 10 and max(socs) == 100, "Grenzen sollen im Winter bzw. Sommer erreicht werden"
    # stetig, auch über Mitternacht und den Monatswechsel (Vortag gehört zu einer anderen Rechenkette):
    # höchstens 5 kW × 5 min / 10 kWh / 0,95 ≈ 4,4 Prozentpunkte je Schritt
    for jahr, monat in MONATE:
        folge = [p.speicher_soc for d, v in sorted(tage.items())
                 if d >= date(jahr, monat, 1) - timedelta(days=1) and (d.year, d.month) <= (jahr, monat)
                 for p in v.punkte]
        sprung = max(abs(b - a) for a, b in zip(folge, folge[1:]))
        assert sprung <= 4.5, f"{jahr}-{monat:02d}: SoC springt um {sprung} Prozentpunkte"


def test_energieerhaltung_ueber_den_speicher(tage):
    """pv + bezug - verbrauch - einspeisung fließt in den Speicher (bzw. kommt heraus); der SoC folgt
    dieser Richtung, und gespeichert wird nie mehr, als hineingeflossen ist (Ladeverluste >= 0)."""
    kapazitaet = 10.0
    for vortag in sorted(tage):
        tag = vortag + timedelta(days=1)
        if tag not in tage or (tag.year, tag.month) not in MONATE:
            continue
        soc = tage[vortag].punkte[-1].speicher_soc
        soc_beginn = soc
        for p in tage[tag].punkte:
            fluss = p.pv_kw + p.netz_bezug_kw - p.haus_kw - (p.wallbox_kw or 0) - p.netz_einspeisung_kw
            aenderung = p.speicher_soc - soc
            assert abs(fluss) <= kapazitaet, f"{p.zeit}: {fluss:.3f} kW in/aus dem Speicher"
            if fluss > 0.01:
                assert aenderung >= -0.05, f"{p.zeit}: Speicher lädt ({fluss:.3f} kW), SoC fällt"
            elif fluss < -0.01:
                assert aenderung <= 0.05, f"{p.zeit}: Speicher entlädt ({fluss:.3f} kW), SoC steigt"
            elif abs(fluss) <= 0.002:
                assert abs(aenderung) <= 0.1, f"{p.zeit}: kein Speicherfluss, SoC ändert sich um {aenderung}"
            soc = p.speicher_soc
        b = tage[tag].bilanz
        netto = b.pv_kwh + b.netz_bezug_kwh - b.verbrauch_kwh - b.einspeisung_kwh
        gespeichert = (soc - soc_beginn) / 100 * kapazitaet
        assert -0.02 <= netto - gespeichert <= 2.0, f"{tag}: Speicherverluste {netto - gespeichert:.3f} kWh"


def test_nachts_kein_pv_und_nie_mehr_als_die_anlagenleistung(tage):
    for verlauf in _untersuchte_tage(tage):
        for p in verlauf.punkte:
            assert p.pv_kw <= 9.9 * 1.05, f"{p.zeit}: {p.pv_kw} kW bei 9,9 kWp"
            if p.zeit.astimezone(WIEN).hour < 4 or p.zeit.astimezone(WIEN).hour >= 22:
                assert p.pv_kw == 0, f"{p.zeit}: PV in der Nacht"


async def test_energieerhaltung_je_schritt_aus_den_livewerten():
    """pv + entladen + bezug = haus + wallbox + laden + einspeisung in jedem 5-Minuten-Schritt eines
    Tages mit Autoladen (live() zeigt als einziger Endpunkt alle Flüsse)."""
    q, uhr = quelle(SPAETER)
    tag = None
    for nummer in range(1, 31):     # erster Junitag mit Autoladen
        verlauf = await q.tag(ID, date(2026, 6, nummer))
        if any((p.wallbox_kw or 0) > 0 for p in verlauf.punkte):
            tag = verlauf
            break
    assert tag is not None, "im Juni gibt es keinen Tag mit Autoladen mehr: Test anpassen"

    gesehen = set()
    for punkt in tag.punkte:
        uhr.jetzt = punkt.zeit + timedelta(minutes=2, seconds=30)
        l = await q.live(ID)
        assert l.zeitpunkt == punkt.zeit
        zu = l.pv_kw + l.speicher_entladen_kw + l.netz_bezug_kw
        ab = l.haus_kw + (l.wallbox_kw or 0) + l.speicher_laden_kw + l.netz_einspeisung_kw
        assert zu == pytest.approx(ab, abs=0.005), f"{punkt.zeit}: zu {zu:.3f} kW, ab {ab:.3f} kW"
        assert (l.pv_kw, l.haus_kw, l.netz_bezug_kw, l.netz_einspeisung_kw, l.speicher_soc, l.wallbox_kw) == (
            punkt.pv_kw, punkt.haus_kw, punkt.netz_bezug_kw, punkt.netz_einspeisung_kw, punkt.speicher_soc,
            punkt.wallbox_kw)
        vertrag.livewerte(json_daten(l))
        for name in ("wallbox_kw", "speicher_laden_kw", "speicher_entladen_kw", "netz_bezug_kw",
                     "netz_einspeisung_kw"):
            if getattr(l, name):
                gesehen.add(name)
    assert gesehen == {"wallbox_kw", "speicher_laden_kw", "speicher_entladen_kw", "netz_bezug_kw",
                       "netz_einspeisung_kw"}, "Testtag deckt nicht alle Flüsse ab"


# ------------------------------------------------------------------ Monat und Jahr

async def test_monatssumme_ist_die_summe_der_tage():
    q, _ = quelle()
    mai = await q.monat(ID, 2026, 5)
    vertrag.monatsverlauf(json_daten(mai))
    assert [t.datum for t in mai.tage] == [date(2026, 5, d) for d in range(1, 32)]
    for bilanz in mai.tage[::6]:
        assert bilanz == (await q.tag(ID, bilanz.datum)).bilanz


async def test_laufender_monat_bis_heute_mit_dem_angefangenen_tag():
    q, _ = quelle()
    juni = await q.monat(ID, 2026, 6)
    vertrag.monatsverlauf(json_daten(juni))
    assert [t.datum for t in juni.tage] == [date(2026, 6, d) for d in range(1, JETZT.day + 1)]
    assert juni.tage[-1] == (await q.tag(ID, JETZT.date())).bilanz


async def test_jahresertrag_plausibel():
    q, _ = quelle(datetime(2026, 12, 31, 23, 59, tzinfo=WIEN))
    monate = [await q.monat(ID, 2026, m) for m in range(1, 13)]
    jahr_kwh = sum(m.summe.pv_kwh for m in monate)
    kwp = (await q.anlagen())[0].leistung_kwp
    assert 900 <= jahr_kwh / kwp <= 1200, f"{jahr_kwh / kwp:.0f} kWh/kWp"
    juli, dezember = monate[6].summe.pv_kwh, monate[11].summe.pv_kwh
    assert juli > 3 * dezember


# ------------------------------------------------------------------ Meldungen

async def test_meldungen_nach_vertrag_neueste_zuerst_und_nicht_aus_der_zukunft():
    for jetzt in (JETZT, datetime(2026, 1, 7, 8, 0, tzinfo=WIEN), datetime(2026, 10, 2, 23, 59, tzinfo=WIEN)):
        q, _ = quelle(jetzt)
        liste = await q.meldungen(ID)
        vertrag.meldungen([json_daten(m) for m in liste])
        assert liste, "Demo zeigt immer erledigte Meldungen"
        zeiten = [m.zeit for m in liste]
        assert zeiten == sorted(zeiten, reverse=True)
        assert all(z <= jetzt for z in zeiten)
