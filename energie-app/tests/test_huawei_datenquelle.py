"""huawei/datenquelle.py mit gefälschtem Client: Abbildung der Huawei-Antworten auf das Datenmodell
des Vertrags, gemeinsame Abrufe für alle Anlagen, letzter bekannter Stand bei Abrufgrenzen, fehlende
Freigaben, Tagesverlauf im Hintergrund.

Der gefälschte Client ersetzt nur `anfrage()` (HTTP); die Nutzdaten bauen die echten Methoden von
HuaweiClient. Seine Drossel lässt alles durch (nur Sperren gelten), außer ein Test gibt eine mit den
Grenzen aus [H26 4.2] mit. Antworten aus huawei_beispiele.py (wörtliche Beispiele aus [IO], sonst nach
[H26] gebaut). Am Ende Durchstiche über HTTP (respx), einer davon mit den echten Abrufgrenzen, und
einer über die App-API im Huawei-Betrieb.
"""
import asyncio
import json
from datetime import date, datetime, time, timedelta, timezone

import httpx
import pytest
import respx

import vertrag
from energie import config
from energie.huawei import datenquelle as hd
from energie.huawei.client import VERLAUF_PFAD, AbrufLimitErreicht, HuaweiClient, HuaweiFehler, KeineBerechtigung
from energie.huawei.datenquelle import HuaweiDatenquelle
from energie.huawei.drossel import VERLAUF, Abrufgrenzen, Drossel, Grenze
from huawei_beispiele import (ABEND, ANLAGE, BASIS, DN, ECHTZEIT_WOERTLICH, EMMA, GERAETE, LOGIN_OK, MITTAG,
                              PV_SPEICHER, SPEICHER, STATION, TAG_MIT_PVYIELD, TAG_MIT_SPEICHER, WECHSELRICHTER, WIEN,
                              ZAEHLER, alarm, antwort, emma_geraet, emma_kw, grenzen_eingehalten, lage, ms,
                              pv_speicher_geraet, speicher_w, tageswerte, verlaufseintrag)

JETZT = datetime(2026, 6, 17, 13, 7, 30, tzinfo=WIEN)
HEUTE = JETZT.date()
GESTERN = HEUTE - timedelta(days=1)

# Zweite Anlage: Wechselrichter Typ 38 ("Residential inverter"), Zähler, kein Speicher (Aufbau wie [IO])
ANLAGE_2 = "NE=51234567"
WR_2, ZAEHLER_2 = "1000000051234568", "1000000051234569"
STATION_2 = {**STATION, "plantCode": ANLAGE_2, "plantName": "Familie Berger", "plantAddress": "Dorfstraße 7, 6830 Rankweil",
             "capacity": 6.12, "gridConnectionDate": "2025-05-02T11:20:00+02:00"}
GERAETE_2 = [
    {"devName": "Inverter-1", "devTypeId": 38, "esnCode": "HV2350011111", "id": int(WR_2), "invType": "SUN2000-6KTL-L1",
     "latitude": 47.27, "longitude": 9.64, "optimizerNumber": 0, "softwareVersion": "V200R001C00SPC119",
     "stationCode": ANLAGE_2, "devDn": "NE=51234568"},
    {"devName": "Meter-1", "devTypeId": 47, "esnCode": None, "id": int(ZAEHLER_2), "invType": None, "latitude": 47.27,
     "longitude": 9.64, "optimizerNumber": None, "softwareVersion": None, "stationCode": ANLAGE_2,
     "devDn": "NE=51234569"},
]


# ------------------------------------------------------------------ Tagesablauf (5-Minuten-Werte)

NACHT = lage(pv_dc_kw=0.0, wr_ac_kw=0.388, entladen_kw=0.4, bezug_kw=0.03, soc=30.0)
MORGEN = lage(pv_dc_kw=2.0, wr_ac_kw=1.94, einspeisung_kw=0.5, soc=31.0)
# Erwartete Werte je Phase: (pv, haus, bezug, einspeisung, soc); haus = Wechselstrom - Zählerleistung
PHASEN = [
    (time(0), NACHT, (0.0, 0.418, 0.03, 0.0, 30.0)),
    (time(6), MORGEN, (2.0, 1.44, 0.0, 0.5, 31.0)),
    (time(10), MITTAG, (6.4, 2.75, 0.0, 1.5, 54.0)),
    (time(18), ABEND, (0.0, 1.464, 0.3, 0.0, 38.0)),
    (time(21), NACHT, (0.0, 0.418, 0.03, 0.0, 30.0)),
]


def phase(uhrzeit: time) -> tuple[dict, tuple]:
    return [(werte, erwartet) for beginn, werte, erwartet in PHASEN if uhrzeit >= beginn][-1]


def schritte(tag: date) -> list[datetime]:
    """Alle 5-Minuten-Zeitpunkte eines Wiener Tages (in UTC gezählt: 23, 24 oder 25 Stunden)."""
    zeit = datetime.combine(tag, time(0), tzinfo=WIEN).astimezone(timezone.utc)
    ende = datetime.combine(tag + timedelta(days=1), time(0), tzinfo=WIEN).astimezone(timezone.utc)
    ergebnis = []
    while zeit < ende:
        ergebnis.append(zeit.astimezone(WIEN))
        zeit += timedelta(minutes=5)
    return ergebnis


def tagesdaten(tag: date) -> dict[str, list[dict]]:
    """Verlaufseinträge {"devDn", "collectTime", "dataItems"} [H26 5.1.2.3] je Gerät für einen Tag."""
    eintraege: dict[str, list[dict]] = {}
    for zeit in schritte(tag):
        for geraete in phase(zeit.time())[0].values():
            for dev_id, karte in geraete.items():
                eintraege.setdefault(DN[dev_id], []).append(verlaufseintrag(DN[dev_id], zeit, karte))
    return eintraege


# ------------------------------------------------------------------ gefälschter Huawei-Zugang

class Szenario:
    """Was Huawei liefert: Anlage NE=35436844 mit Wechselrichter, Speicher, Zähler und Dongle wie [IO].
    `entzogen`: Anlagen, deren Eigentümer die Freigabe zurückgenommen hat [H26 8.3, 8.9]: Sie fehlen
    in der Anlagenliste, und jede Anfrage mit ihnen oder ihren Geräten scheitert mit failCode 20056."""

    def __init__(self) -> None:
        self.stationen = [dict(STATION)]
        self.geraete = {ANLAGE: [dict(g) for g in GERAETE]}
        self.echtzeit: dict[int, dict[str, dict]] = {typ: dict(werte) for typ, werte in MITTAG.items()}
        self.verlauf: dict[str, list[dict]] = {}   # devDn -> Einträge
        self.tageswerte: dict[str, list[dict]] = {}
        self.alarme: dict[str, list[dict]] = {}
        self.entzogen: set[str] = set()

    def zweite_anlage(self) -> None:
        self.stationen.append(dict(STATION_2))
        self.geraete[ANLAGE_2] = [dict(g) for g in GERAETE_2]
        self.echtzeit.setdefault(38, {})[WR_2] = {"mppt_power": 3.0, "active_power": 2.9, "run_state": 1}
        self.echtzeit[47][ZAEHLER_2] = {"active_power": -500.0 if hd.ZAEHLER_POSITIV_IST_EINSPEISUNG else 500.0}

    def tag_dazu(self, tag: date) -> None:
        for dn, eintraege in tagesdaten(tag).items():
            self.verlauf.setdefault(dn, []).extend(eintraege)

    def _freigabe_pruefen(self, schnittstelle: str, nutzdaten: dict) -> None:
        codes = set(str(nutzdaten.get("stationCodes", "")).split(","))
        ids = set(str(nutzdaten.get("devIds", "")).split(","))
        for code in self.entzogen:
            geraete = self.geraete.get(code, [])
            if (code in codes or ids & {str(g["id"]) for g in geraete}
                    or nutzdaten.get("devDn") in {g["devDn"] for g in geraete}):
                raise KeineBerechtigung(f"Huawei {schnittstelle}: failCode 20056", 20056, schnittstelle)

    def beantworten(self, schnittstelle: str, nutzdaten: dict):
        self._freigabe_pruefen(schnittstelle, nutzdaten)
        codes = str(nutzdaten.get("stationCodes", "")).split(",")
        if schnittstelle == "stations":
            stationen = [s for s in self.stationen if s["plantCode"] not in self.entzogen]
            return {"list": stationen, "pageCount": 1, "pageNo": 1, "pageSize": 100, "total": len(stationen)}
        if schnittstelle == "getDevList":
            return [g for code in codes for g in self.geraete.get(code, [])]
        if schnittstelle == "getDevRealKpi":
            werte = self.echtzeit.get(nutzdaten["devTypeId"], {})
            return [{"devId": int(i), "sn": "", "dataItemMap": werte[i]} for i in nutzdaten["devIds"].split(",")
                    if i in werte]
        if schnittstelle == VERLAUF:
            (typ,) = {g["devTypeId"] for liste in self.geraete.values() for g in liste if g["devDn"] == nutzdaten["devDn"]}
            assert nutzdaten["devTypeId"] == typ and nutzdaten["endTime"] - nutzdaten["startTime"] <= 24 * 3600_000
            # ob Huawei den Endzeitpunkt mitliefert, ist offen: hier ja (doppelte Werte an Fenstergrenzen)
            return [e for e in self.verlauf.get(nutzdaten["devDn"], [])
                    if nutzdaten["startTime"] <= e["collectTime"] <= nutzdaten["endTime"]]
        if schnittstelle == "getKpiStationDay":
            monat = datetime.fromtimestamp(nutzdaten["collectTime"] / 1000, WIEN)
            return [e for code in codes for e in self.tageswerte.get(code, [])
                    if datetime.fromtimestamp(e["collectTime"] / 1000, WIEN).strftime("%Y%m") == monat.strftime("%Y%m")]
        if schnittstelle == "getAlarmList":
            return [a for code in codes for a in self.alarme.get(code, [])
                    if nutzdaten["beginTime"] <= a["raiseTime"] <= nutzdaten["endTime"]]
        raise AssertionError(f"unerwartete Schnittstelle {schnittstelle}")


class FalscherClient(HuaweiClient):
    """HuaweiClient ohne HTTP. `limit`: Schnittstellen, an denen Huawei gerade ablehnt (failCode 407);
    `halten[schnittstelle]`: Antworten warten auf die Freigabe (wie ein Aufruf, der auf seinen Platz in
    der Drossel wartet). Ohne `drossel` lässt die Drossel alles durch (nur Sperren gelten)."""

    def __init__(self, szenario: Szenario, drossel: Drossel | None = None) -> None:
        super().__init__(BASIS, "nb-test", "nb-test-passwort", drossel=drossel or Drossel(unbegrenzt=True))
        self.szenario = szenario
        self.aufrufe: list[tuple[str, dict]] = []
        self.optionen: list[tuple[str, dict]] = []
        self.limit: set[str] = set()
        self.halten: dict[str, asyncio.Event] = {}

    async def anfrage(self, schnittstelle: str, nutzdaten: dict, **optionen):
        self.aufrufe.append((schnittstelle, nutzdaten))
        self.optionen.append((schnittstelle, optionen))
        await asyncio.sleep(0)
        if schnittstelle in self.halten:
            await self.halten[schnittstelle].wait()
        if schnittstelle in self.limit:
            raise AbrufLimitErreicht(f"Huawei {schnittstelle}: failCode 407", 407, schnittstelle)
        return json.loads(json.dumps(self.szenario.beantworten(schnittstelle, nutzdaten)))   # wie über HTTP

    def anzahl(self, schnittstelle: str, **gleich) -> int:
        return len(self.nutzdaten(schnittstelle, **gleich))

    def nutzdaten(self, schnittstelle: str, **gleich) -> list[dict]:
        return [n for s, n in self.aufrufe if s == schnittstelle and all(n.get(k) == v for k, v in gleich.items())]


def juni_und_mai(code: str = ANLAGE) -> list[dict]:
    """getKpiStationDay-Zeilen für Mai und Juni 2026. Am 3.6. fehlen die Ertragsfelder (Datenlücke),
    am 5.6. liefert Huawei PVYield [H26 5.1.4.2]; Zeilen nach heute prüfen die Grenze "bis heute"."""
    zeilen = []
    for tag in [date(2026, 5, 1) + timedelta(days=i) for i in range(61)]:
        if tag == date(2026, 6, 3):
            zeilen.append(tageswerte(tag, power_profit=0.0))
        elif tag == date(2026, 6, 5):
            zeilen.append(tageswerte(tag, **TAG_MIT_PVYIELD))
        else:
            zeilen.append(tageswerte(tag, **TAG_MIT_SPEICHER))
    for zeile in zeilen:
        zeile["stationCode"] = code
    return zeilen


@pytest.fixture
def zeit(feste_zeit):
    return feste_zeit(JETZT)


@pytest.fixture
def szenario() -> Szenario:
    return Szenario()


@pytest.fixture
def client(szenario) -> FalscherClient:
    return FalscherClient(szenario)


@pytest.fixture
async def quelle(client, zeit):
    quelle = HuaweiDatenquelle(BASIS, "", "", client=client)   # Uhrzeit: config.jetzt (feste_zeit)
    yield quelle
    await quelle.schliessen()


def json_von(modell):
    return modell.model_dump(mode="json")


def leistungsbilanz(werte) -> float:
    """Zufluss - Abfluss (kW) = Umwandlungsverluste von Wechselrichter und Speicher, also >= 0 und klein."""
    return (werte.pv_kw + werte.speicher_entladen_kw + werte.netz_bezug_kw
            - werte.haus_kw - werte.speicher_laden_kw - werte.netz_einspeisung_kw)


# ------------------------------------------------------------------ Anlagen

async def test_anlage_aus_stationsliste(quelle):
    (anlage,) = await quelle.anlagen()
    vertrag.anlage(json_von(anlage))
    assert anlage.id == ANLAGE and anlage.name == "Familie Beispiel"
    assert anlage.ort == "Musterweg 1, 6830 Rankweil"
    assert anlage.leistung_kwp == 18.0                       # capacity 18 [IO]
    assert anlage.inbetriebnahme == date(2023, 3, 31)        # gridConnectionDate "2023-03-31T09:56:55+01:00" [IO]
    assert anlage.hat_wallbox is False                       # die API kennt keine Wallbox


@pytest.mark.parametrize("feld, wert, erwartet", [
    ("rated_capacity", 10.0, 10.0),       # Speicher-Echtzeitwert in kWh [H26 5.1.2.2]
    ("model", "LUNA2000-15-S0", 15.0),    # Modellbezeichnung in der Geräteliste
    (None, None, None),                   # nichts bekannt (Beispiel [IO]): keine Größe
])
async def test_speichergroesse(szenario, quelle, feld, wert, erwartet):
    if feld == "rated_capacity":
        szenario.echtzeit[39][SPEICHER] = {**szenario.echtzeit[39][SPEICHER], feld: wert}
    elif feld == "model":
        next(g for g in szenario.geraete[ANLAGE] if g["devTypeId"] == 39)[feld] = wert
    (anlage,) = await quelle.anlagen()
    assert anlage.speicher_kwh == erwartet


async def test_anlage_ohne_speicher(szenario, quelle):
    szenario.zweite_anlage()
    anlagen = {a.id: a for a in await quelle.anlagen()}
    assert set(anlagen) == {ANLAGE, ANLAGE_2}
    assert anlagen[ANLAGE_2].speicher_kwh is None
    assert anlagen[ANLAGE_2].leistung_kwp == 6.12
    assert anlagen[ANLAGE_2].inbetriebnahme == date(2025, 5, 2)


# ------------------------------------------------------------------ Live-Werte

async def test_live_aus_woertlichen_beispielantworten(szenario, quelle):
    """Einheiten laut [H26 5.1.2.2] (wie [IO]): Wechselrichter kW, Zähler und Speicher W. Die Beispiele stammen nicht
    aus demselben Moment (Zähler 22.09.2022 18:06, Wechselrichter 13.10.2022 09:29), ein Energiefluss
    lässt sich daraus nicht prüfen."""
    szenario.echtzeit = {typ: dict(werte) for typ, werte in ECHTZEIT_WOERTLICH.items()}
    werte = await quelle.live(ANLAGE)
    vertrag.livewerte(json_von(werte))
    assert werte.pv_kw == 0.18                                        # mppt_power 0.18 kW
    assert werte.speicher_soc == 100.0
    assert werte.speicher_laden_kw == werte.speicher_entladen_kw == 0.0   # ch_discharge_power 0
    netz = werte.netz_einspeisung_kw if hd.ZAEHLER_POSITIV_IST_EINSPEISUNG else werte.netz_bezug_kw
    assert netz == 1.537                                              # active_power 1537 W
    assert werte.wallbox_kw is None
    assert werte.zeitpunkt == JETZT and werte.veraltet is False


@pytest.mark.parametrize("zaehler_einspeisung_positiv", [True, False])
@pytest.mark.parametrize("speicher_laden_positiv", [True, False])
@pytest.mark.parametrize("lage_name", ["mittag", "abend", "mittag-ohne-mppt"])
async def test_live_vorzeichen_und_energiefluss(szenario, quelle, monkeypatch, lage_name, zaehler_einspeisung_positiv,
                                               speicher_laden_positiv):
    """Huaweis Vorzeichen (Konstanten in datenquelle.py, ANNAHME) werden in positive Felder je Richtung
    übersetzt; die Konstanten lassen sich umstellen, ohne dass die Werte falsch herauskommen."""
    monkeypatch.setattr(hd, "ZAEHLER_POSITIV_IST_EINSPEISUNG", zaehler_einspeisung_positiv)
    monkeypatch.setattr(hd, "SPEICHER_POSITIV_IST_LADEN", speicher_laden_positiv)
    if lage_name.startswith("mittag"):
        szenario.echtzeit = lage(pv_dc_kw=6.4, wr_ac_kw=4.25, laden_kw=2.0, einspeisung_kw=1.5, soc=54.0)
        erwartet = dict(pv_kw=6.4, haus_kw=2.75, netz_bezug_kw=0.0, netz_einspeisung_kw=1.5,
                        speicher_laden_kw=2.0, speicher_entladen_kw=0.0, speicher_soc=54.0)
    else:
        szenario.echtzeit = lage(pv_dc_kw=0.0, wr_ac_kw=1.164, entladen_kw=1.2, bezug_kw=0.3, soc=38.0)
        erwartet = dict(pv_kw=0.0, haus_kw=1.464, netz_bezug_kw=0.3, netz_einspeisung_kw=0.0,
                        speicher_laden_kw=0.0, speicher_entladen_kw=1.2, speicher_soc=38.0)
    if lage_name == "mittag-ohne-mppt":
        # ohne Gleichstromwert: PV = Wechselstrom + Laden - Entladen (ohne Wechselrichterverluste)
        del szenario.echtzeit[1][WECHSELRICHTER]["mppt_power"]
        erwartet["pv_kw"] = 6.25
    werte = await quelle.live(ANLAGE)
    vertrag.livewerte(json_von(werte))
    assert {feld: getattr(werte, feld) for feld in erwartet} == pytest.approx(erwartet, abs=1e-9)
    assert 0.0 <= leistungsbilanz(werte) <= 0.2   # nur Umwandlungsverluste


async def test_live_ohne_zaehler(szenario, client, quelle):
    szenario.geraete[ANLAGE] = [g for g in GERAETE if g["devTypeId"] != 47]
    werte = await quelle.live(ANLAGE)
    vertrag.livewerte(json_von(werte))
    assert werte.pv_kw == 6.4 and werte.speicher_laden_kw == 2.0 and werte.speicher_soc == 54.0
    assert werte.netz_bezug_kw == werte.netz_einspeisung_kw == 0.0   # ohne Zähler kein Netzwert
    assert client.anzahl("getDevRealKpi", devTypeId=47) == client.anzahl("getDevRealKpi", devTypeId=17) == 0


async def test_live_mit_netzzaehler_typ_17(szenario, quelle):
    """Ohne "Power sensor" (47) gilt der "Grid meter" (17), Leistung in W [H26 5.1.2.2]."""
    for geraet in szenario.geraete[ANLAGE]:
        if geraet["devTypeId"] == 47:
            geraet["devTypeId"] = 17
    szenario.echtzeit[17] = szenario.echtzeit.pop(47)
    werte = await quelle.live(ANLAGE)
    assert werte.netz_einspeisung_kw == 1.5 and werte.haus_kw == 2.75


async def test_live_ohne_werte_vom_speicher(szenario, quelle):
    szenario.echtzeit[39] = {}   # Huawei liefert für den Speicher nichts
    werte = await quelle.live(ANLAGE)
    vertrag.livewerte(json_von(werte))
    assert werte.speicher_soc is None and werte.speicher_laden_kw == werte.speicher_entladen_kw == 0.0


async def test_live_getrennter_wechselrichter_ist_veraltet(szenario, quelle):
    szenario.echtzeit[1][WECHSELRICHTER] = {**szenario.echtzeit[1][WECHSELRICHTER], "run_state": 0}
    assert (await quelle.live(ANLAGE)).veraltet is True


async def test_live_zwischenspeicher_und_erneuerung(szenario, client, quelle, zeit, hintergrund):
    await quelle.live(ANLAGE)
    abrufe = client.anzahl("getDevRealKpi")
    assert abrufe == 3   # Wechselrichter, Speicher, Zähler

    zeit.vor(minutes=3)
    assert (await quelle.live(ANLAGE)).pv_kw == 6.4
    assert client.anzahl("getDevRealKpi") == abrufe   # Abrufgrenze: nicht bei jeder Anfrage zu Huawei

    szenario.echtzeit = {typ: dict(werte) for typ, werte in ABEND.items()}
    zeit.vor(minutes=3)
    sofort = await quelle.live(ANLAGE)   # alter Stand (sofort) oder schon der neue
    assert (sofort.zeitpunkt, sofort.pv_kw) in [(JETZT, 6.4), (zeit(), 0.0)]
    assert sofort.veraltet is False
    await hintergrund()
    neu = await quelle.live(ANLAGE)
    assert neu.pv_kw == 0.0 and neu.speicher_entladen_kw == 1.2 and neu.zeitpunkt == zeit()
    assert client.anzahl("getDevRealKpi") == 2 * abrufe
    # im Hintergrund höchstens bis zum nächsten Platz im 5-Minuten-Fenster warten [H26 4.2]
    assert {o["hoechstens_warten"] for s, o in client.optionen if s == "getDevRealKpi"} == {300.0}


async def test_live_letzter_stand_bei_abrufgrenze(client, quelle, zeit, hintergrund, caplog):
    erster = await quelle.live(ANLAGE)
    client.limit = {"getDevRealKpi"}
    zeit.vor(minutes=10)
    werte = await quelle.live(ANLAGE)
    assert werte.pv_kw == erster.pv_kw and werte.zeitpunkt == JETZT
    assert werte.veraltet is False   # 10 min alt
    await hintergrund()
    assert "nicht aktualisiert" in caplog.text   # Fehler im Hintergrund protokolliert, nicht verschluckt

    zeit.vor(minutes=10)
    werte = await quelle.live(ANLAGE)
    assert werte.zeitpunkt == JETZT and werte.veraltet is True   # 20 min alt (Vertrag: ab 15 min veraltet)
    await hintergrund()


async def test_live_ohne_stand_bei_abrufgrenze_fehler(client, quelle):
    client.limit = {"getDevRealKpi"}
    with pytest.raises(AbrufLimitErreicht):
        await quelle.live(ANLAGE)


async def test_live_in_der_umstellungsnacht(client, quelle, zeit, hintergrund):
    zeit.jetzt = datetime(2026, 10, 25, 0, 50, tzinfo=timezone.utc).astimezone(WIEN)   # 02:50 Sommerzeit
    await quelle.live(ANLAGE)
    abrufe = client.anzahl("getDevRealKpi")
    zeit.jetzt = datetime(2026, 10, 25, 1, 10, tzinfo=timezone.utc).astimezone(WIEN)   # 20 min später, 02:10 Winterzeit
    werte = await quelle.live(ANLAGE)
    await hintergrund()
    assert werte.veraltet is True or werte.zeitpunkt == zeit.jetzt
    assert client.anzahl("getDevRealKpi") > abrufe


@pytest.mark.parametrize("lage_name, einspeisung, bezug, haus", [("mittag", 1.5, 0.0, 2.75), ("abend", 0.0, 0.3, 1.464)])
async def test_live_mit_emma_als_netzmessung(szenario, client, quelle, lage_name, einspeisung, bezug, haus):
    """Ohne Zähler 47/17 misst die EMMA (SmartAssistant, 23070) am Netzanschluss: active_power in kW
    [H26 5.1.2.2]. Die Felder ex_* (externer Wandler) bleiben unbenutzt."""
    szenario.echtzeit = {typ: dict(werte) for typ, werte in (MITTAG if lage_name == "mittag" else ABEND).items()}
    szenario.geraete[ANLAGE] = [g for g in GERAETE if g["devTypeId"] != 47] + [emma_geraet()]
    del szenario.echtzeit[47]
    szenario.echtzeit[23070] = {EMMA: {"active_power": emma_kw(einspeisung, bezug), "ex_active_power": 99.0,
                                       "run_state": 1}}
    werte = await quelle.live(ANLAGE)
    vertrag.livewerte(json_von(werte))
    assert (werte.netz_einspeisung_kw, werte.netz_bezug_kw, werte.haus_kw) == pytest.approx((einspeisung, bezug, haus))
    assert client.anzahl("getDevRealKpi", devTypeId=23070) == 1


async def test_live_zaehler_hat_vorrang_vor_emma(szenario, client, quelle):
    szenario.geraete[ANLAGE].append(emma_geraet())
    szenario.echtzeit[23070] = {EMMA: {"active_power": emma_kw(bezug_kw=5.0)}}   # widerspräche dem Zähler
    werte = await quelle.live(ANLAGE)
    assert werte.netz_einspeisung_kw == 1.5 and werte.haus_kw == 2.75
    assert client.anzahl("getDevRealKpi", devTypeId=23070) == 0


async def test_pv_speicher_23093_ist_wechselrichter_und_speicher(szenario, client, quelle):
    """PV&ESS liefert Felder von Wechselrichter und Speicher mit denselben Namen und Einheiten
    [H26 5.1.2.2]: ein Abruf, beide Rollen, Speichergröße aus rated_capacity (kWh)."""
    szenario.geraete[ANLAGE] = [g for g in GERAETE if g["devTypeId"] in (62, 47)] + [pv_speicher_geraet()]
    szenario.echtzeit = {47: dict(MITTAG[47]), 23093: {PV_SPEICHER: {
        "mppt_power": 6.4, "active_power": 4.25, "run_state": 1, "ch_discharge_power": speicher_w(laden_kw=2.0),
        "battery_soc": 54.0, "rated_capacity": 10.0}}}
    werte = await quelle.live(ANLAGE)
    vertrag.livewerte(json_von(werte))
    assert (werte.pv_kw, werte.haus_kw, werte.netz_einspeisung_kw, werte.speicher_laden_kw, werte.speicher_soc) == \
        pytest.approx((6.4, 2.75, 1.5, 2.0, 54.0))
    (anlage,) = await quelle.anlagen()
    assert anlage.speicher_kwh == 10.0
    assert client.anzahl("getDevRealKpi", devTypeId=23093) == 1


# ------------------------------------------------------------------ Tagesverlauf

async def test_tag_heute_aus_5_minuten_werten(szenario, client, quelle):
    szenario.tag_dazu(HEUTE)
    verlauf = await quelle.tag(ANLAGE, HEUTE)
    vertrag.tagesverlauf(json_von(verlauf))

    erwartete_zeiten = [z for z in schritte(HEUTE) if z <= JETZT]
    assert [p.zeit for p in verlauf.punkte] == erwartete_zeiten   # 00:00 bis 13:05, Wiener Zeit
    assert len(verlauf.punkte) == 158
    for punkt in verlauf.punkte:
        pv, haus, bezug, einspeisung, soc = phase(punkt.zeit.time())[1]
        assert (punkt.pv_kw, punkt.haus_kw, punkt.netz_bezug_kw, punkt.netz_einspeisung_kw, punkt.speicher_soc) == \
            pytest.approx((pv, haus, bezug, einspeisung, soc), abs=1e-9), punkt.zeit
        assert punkt.wallbox_kw is None

    # Bilanz von heute aus den Punkten (5 min = 1/12 h)
    summe = {i: sum(phase(z.time())[1][i] for z in erwartete_zeiten) / 12 for i in range(4)}
    assert verlauf.bilanz.pv_kwh == pytest.approx(summe[0], abs=0.01)
    assert verlauf.bilanz.verbrauch_kwh == pytest.approx(summe[1], abs=0.01)
    assert verlauf.bilanz.netz_bezug_kwh == pytest.approx(summe[2], abs=0.01)
    assert verlauf.bilanz.einspeisung_kwh == pytest.approx(summe[3], abs=0.01)

    # Abfrage je Gerät [H26 5.1.2.3] von Wiener Mitternacht bis jetzt, der Dongle nicht
    abfragen = client.nutzdaten(VERLAUF)
    assert sorted((n["devTypeId"], n["devDn"]) for n in abfragen) == [
        (1, DN[WECHSELRICHTER]), (39, DN[SPEICHER]), (47, DN[ZAEHLER])]
    assert {(n["startTime"], n["endTime"]) for n in abfragen} == {(ms(datetime(2026, 6, 17, tzinfo=WIEN)), ms(JETZT))}
    assert {o["hoechstens_warten"] for s, o in client.optionen if s == VERLAUF} == {hd.HINTERGRUND_WARTEN}


async def test_tag_vergangen_bilanz_wie_im_monat(szenario, client, quelle):
    szenario.tag_dazu(GESTERN)
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    verlauf = await quelle.tag(ANLAGE, GESTERN)
    vertrag.tagesverlauf(json_von(verlauf))
    assert len(verlauf.punkte) == 288
    # Tageswerte [HA]: PV = inverter_power + Laden - Entladen = 31,81 + 6,3 - 5,9; Verbrauch = use_power
    bilanz = verlauf.bilanz
    assert (bilanz.pv_kwh, bilanz.einspeisung_kwh, bilanz.netz_bezug_kwh, bilanz.verbrauch_kwh) == \
        pytest.approx((32.21, 18.2, 4.1, 17.71), abs=1e-9)
    monat = await quelle.monat(ANLAGE, 2026, 6)
    assert next(t for t in monat.tage if t.datum == GESTERN) == bilanz
    assert client.anzahl("getKpiStationDay") == 1


async def test_tag_vergangen_ohne_tageswerte_bilanz_aus_punkten(szenario, client, quelle):
    szenario.tag_dazu(GESTERN)
    client.limit = {"getKpiStationDay"}
    verlauf = await quelle.tag(ANLAGE, GESTERN)
    vertrag.tagesverlauf(json_von(verlauf))
    summe_pv = sum(phase(z.time())[1][0] for z in schritte(GESTERN)) / 12
    assert verlauf.bilanz.pv_kwh == pytest.approx(summe_pv, abs=0.01)


@pytest.mark.parametrize("tag, punkte, fenster", [(date(2026, 3, 29), 276, 1), (date(2026, 10, 25), 300, 2)])
async def test_tag_der_zeitumstellung(szenario, client, quelle, zeit, tag, punkte, fenster):
    """25 Stunden brauchen je Gerät zwei Abrufe (höchstens 24 Stunden je Aufruf [H26 5.1.2.3])."""
    zeit.jetzt = datetime.combine(tag + timedelta(days=1), time(12), tzinfo=WIEN)
    szenario.tag_dazu(tag)
    szenario.tag_dazu(tag + timedelta(days=1))   # Werte nach Mitternacht gehören nicht dazu
    verlauf = await quelle.tag(ANLAGE, tag)
    vertrag.tagesverlauf(json_von(verlauf))   # Zeiten mit Offset, streng aufsteigend
    assert len(verlauf.punkte) == punkte
    assert client.anzahl(VERLAUF) == 3 * fenster
    abstaende = {(b.zeit.astimezone(timezone.utc) - a.zeit.astimezone(timezone.utc))
                 for a, b in zip(verlauf.punkte, verlauf.punkte[1:])}
    assert abstaende == {timedelta(minutes=5)}


async def test_tag_mit_emma_und_pv_speicher(szenario, client, quelle):
    """Verlauf mit denselben Feldern und Einheiten wie Echtzeit [H26 5.1.2.3]: EMMA in kW."""
    pv_speicher, emma = pv_speicher_geraet(), emma_geraet()
    szenario.geraete[ANLAGE] = [pv_speicher, emma]
    for i in range(3):
        zeitpunkt = datetime.combine(HEUTE, time(12, 5 * i), tzinfo=WIEN)
        szenario.verlauf.setdefault(pv_speicher["devDn"], []).append(verlaufseintrag(pv_speicher["devDn"], zeitpunkt, {
            "mppt_power": 6.4, "active_power": 4.25, "ch_discharge_power": speicher_w(laden_kw=2.0), "battery_soc": 54.0}))
        szenario.verlauf.setdefault(emma["devDn"], []).append(
            verlaufseintrag(emma["devDn"], zeitpunkt, {"active_power": emma_kw(einspeisung_kw=1.5)}))
    verlauf = await quelle.tag(ANLAGE, HEUTE)
    vertrag.tagesverlauf(json_von(verlauf))
    assert [(p.pv_kw, p.haus_kw, p.netz_einspeisung_kw, p.speicher_soc) for p in verlauf.punkte] == \
        [(6.4, 2.75, 1.5, 54.0)] * 3
    assert sorted(n["devTypeId"] for n in client.nutzdaten(VERLAUF)) == [23070, 23093]   # PV&ESS nur einmal


async def test_tag_wartet_hoechstens_kurz_und_holt_im_hintergrund_fertig(szenario, client, zeit, hintergrund):
    """Ein Tag kostet je Gerät einen Verlaufsaufruf, und die Grenze lässt bei wenigen Geräten nur alle
    paar Minuten einen zu [H26 4.2]: tag() wartet höchstens vordergrund_warten (in der App 503), der
    Abruf läuft im Hintergrund weiter, gleichzeitige Anfragen teilen ihn, die nächste findet den Tag vor."""
    szenario.tag_dazu(GESTERN)
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    client.halten[VERLAUF] = freigabe = asyncio.Event()   # wartet wie auf den nächsten Platz der Drossel
    quelle = HuaweiDatenquelle(BASIS, "", "", client=client, vordergrund_warten=0.05)
    try:
        for _ in range(2):
            with pytest.raises(AbrufLimitErreicht):
                await quelle.tag(ANLAGE, GESTERN)
        assert client.anzahl(VERLAUF) == 1
        freigabe.set()
        await hintergrund()
        verlauf = await quelle.tag(ANLAGE, GESTERN)
        assert len(verlauf.punkte) == 288 and verlauf.bilanz.verbrauch_kwh == 17.71
        assert client.anzahl(VERLAUF) == 3
    finally:
        await quelle.schliessen()


async def test_tag_heute_letzter_stand_sofort_neuer_im_hintergrund(szenario, client, quelle, zeit, hintergrund):
    szenario.tag_dazu(HEUTE)
    erster = await quelle.tag(ANLAGE, HEUTE)
    assert erster.punkte[-1].zeit == datetime(2026, 6, 17, 13, 5, tzinfo=WIEN) and client.anzahl(VERLAUF) == 3
    zeit.vor(minutes=5)
    assert await quelle.tag(ANLAGE, HEUTE) == erster and client.anzahl(VERLAUF) == 3   # frisch genug
    zeit.vor(minutes=6)
    assert await quelle.tag(ANLAGE, HEUTE) == erster   # sofort; der neue Stand kommt im Hintergrund
    await hintergrund()
    neu = await quelle.tag(ANLAGE, HEUTE)
    assert neu.punkte[-1].zeit == datetime(2026, 6, 17, 13, 15, tzinfo=WIEN) and client.anzahl(VERLAUF) == 6


async def test_tag_unvollstaendig_nach_mitternacht_neu_geholt(szenario, client, quelle, zeit):
    szenario.tag_dazu(HEUTE)
    assert len((await quelle.tag(ANLAGE, HEUTE)).punkte) == 158
    zeit.jetzt = datetime(2026, 6, 18, 0, 20, tzinfo=WIEN)
    assert len((await quelle.tag(ANLAGE, HEUTE)).punkte) == 288   # nie unvollständig als vergangener Tag
    assert client.anzahl(VERLAUF) == 6
    await quelle.tag(ANLAGE, HEUTE)
    assert client.anzahl(VERLAUF) == 6


async def test_tag_bei_abrufgrenze_fehler(client, quelle):
    client.limit = {VERLAUF}
    with pytest.raises(HuaweiFehler):   # in der App 503
        await quelle.tag(ANLAGE, HEUTE)


# ------------------------------------------------------------------ Monatsverlauf

async def test_monat_bis_heute(szenario, quelle):
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    monat = await quelle.monat(ANLAGE, 2026, 6)
    vertrag.monatsverlauf(json_von(monat))
    tage = [t.datum.day for t in monat.tage]
    assert tage == [d for d in range(1, 18) if d != 3]   # bis heute; der 3. ohne Ertragsdaten fehlt
    fuenfter = next(t for t in monat.tage if t.datum.day == 5)
    assert (fuenfter.pv_kwh, fuenfter.einspeisung_kwh, fuenfter.netz_bezug_kwh, fuenfter.verbrauch_kwh) == \
        (12.4, 7.0, 3.6, 9.0)   # PVYield statt inverter_power

    mai = await quelle.monat(ANLAGE, 2026, 5)
    vertrag.monatsverlauf(json_von(mai))
    assert len(mai.tage) == 31


async def test_monat_nie_negative_energie(szenario, quelle, zeit):
    zeit.jetzt = datetime(2026, 12, 14, 12, tzinfo=WIEN)
    # Schnee auf den Modulen: kein PV, der Speicher gibt 4,0 kWh ab, davon 3,8 kWh als Wechselstrom
    szenario.tageswerte[ANLAGE] = [tageswerte(date(2026, 12, 13), inverter_power=3.8, ongrid_power=0.0,
                                              use_power=9.8, buyPower=6.0, chargeCap=0.0, dischargeCap=4.0)]
    vertrag.monatsverlauf(json_von(await quelle.monat(ANLAGE, 2026, 12)))


async def test_monat_letzter_stand_bei_abrufgrenze(szenario, client, quelle, zeit):
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    vorher = await quelle.monat(ANLAGE, 2026, 6)
    client.limit = {"getKpiStationDay"}
    zeit.vor(hours=3)
    assert await quelle.monat(ANLAGE, 2026, 6) == vorher
    with pytest.raises(AbrufLimitErreicht):   # Mai noch nie geladen
        await quelle.monat(ANLAGE, 2026, 5)


# ------------------------------------------------------------------ Meldungen

async def test_meldungen(szenario, client, quelle):
    szenario.alarme[ANLAGE] = [
        alarm(2011, "String umgekehrt angeschlossen", "PV-String 2 verpolt", 3, JETZT - timedelta(days=1)),
        alarm(2064, "Lichtbogenfehler", "Lichtbogen an String 1", 1, JETZT - timedelta(minutes=10)),
        alarm(61440, "Hinweis Softwareupdate", "Neue Software verfügbar", 4, JETZT - timedelta(days=3)),
        alarm(2032, "Netzspannung zu hoch", "Die Netzspannung liegt über dem Grenzwert", 2, JETZT - timedelta(hours=2)),
        alarm(2001, "Alter Alarm", "außerhalb des Zeitraums", 2, JETZT - timedelta(days=45)),
    ]
    meldungen = await quelle.meldungen(ANLAGE)
    vertrag.meldungen([json_von(m) for m in meldungen])
    assert [m.titel for m in meldungen] == ["Lichtbogenfehler", "Netzspannung zu hoch",
                                           "String umgekehrt angeschlossen", "Hinweis Softwareupdate"]
    assert [m.stufe for m in meldungen] == ["stoerung", "stoerung", "warnung", "info"]   # lev 1, 2, 3, 4
    assert meldungen[0].zeit == JETZT - timedelta(minutes=10)
    assert "Lichtbogen an String 1" in meldungen[0].text
    assert all(m.erledigt is False for m in meldungen)   # getAlarmList liefert nur aktive Alarme
    (abfrage,) = client.nutzdaten("getAlarmList")
    assert abfrage["endTime"] == ms(JETZT) and abfrage["language"] == "de_DE"


async def test_meldungen_letzter_stand_bei_abrufgrenze(szenario, client, quelle, zeit):
    szenario.alarme[ANLAGE] = [alarm(2032, "Netzspannung zu hoch", "", 2, JETZT - timedelta(hours=2))]
    vorher = await quelle.meldungen(ANLAGE)
    client.limit = {"getAlarmList"}
    zeit.vor(minutes=11)
    assert await quelle.meldungen(ANLAGE) == vorher


async def test_gesperrte_schnittstelle_letzter_stand_ohne_abruf(szenario, client, quelle, zeit):
    """Lässt die Drossel gerade nichts durch (Fenster voll oder Sperre nach 407), gilt der letzte Stand,
    ohne Huawei zu fragen."""
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    szenario.alarme[ANLAGE] = [alarm(2032, "Netzspannung zu hoch", "", 2, JETZT - timedelta(hours=2))]
    monat, meldungen = await quelle.monat(ANLAGE, 2026, 6), await quelle.meldungen(ANLAGE)
    client.drossel.sperren("getKpiStationDay", 6 * 3600)
    client.drossel.sperren("getAlarmList", 6 * 3600)
    zeit.vor(hours=3)
    assert await quelle.monat(ANLAGE, 2026, 6) == monat and await quelle.meldungen(ANLAGE) == meldungen
    assert client.anzahl("getKpiStationDay") == client.anzahl("getAlarmList") == 1


async def test_meldungen_ohne_stand_bei_abrufgrenze_fehler(client, quelle):
    client.limit = {"getAlarmList"}
    with pytest.raises(AbrufLimitErreicht):
        await quelle.meldungen(ANLAGE)


# ------------------------------------------------------------------ Vertrag: unbekannte Anlage, Zukunft

@pytest.mark.parametrize("abruf", [
    lambda q: q.live("NE=999"), lambda q: q.tag("NE=999", HEUTE), lambda q: q.monat("NE=999", 2026, 6),
    lambda q: q.meldungen("NE=999"),
], ids=["live", "tag", "monat", "meldungen"])
async def test_unbekannte_anlage_keyerror(quelle, abruf):
    with pytest.raises(KeyError):
        await abruf(quelle)


@pytest.mark.parametrize("abruf", [
    lambda q: q.tag(ANLAGE, HEUTE + timedelta(days=1)), lambda q: q.monat(ANLAGE, 2026, 7),
    lambda q: q.monat(ANLAGE, 2027, 1),
], ids=["morgen", "naechster-monat", "naechstes-jahr"])
async def test_zukunft_valueerror(quelle, abruf):
    with pytest.raises(ValueError):
        await abruf(quelle)


# ------------------------------------------------------------------ Abrufgrenzen: gemeinsam für alle Anlagen

async def test_ein_abruf_fuer_alle_anlagen(szenario, client, quelle):
    szenario.zweite_anlage()
    szenario.tageswerte = {ANLAGE: juni_und_mai(), ANLAGE_2: juni_und_mai(ANLAGE_2)}
    szenario.alarme = {ANLAGE: [], ANLAGE_2: []}
    eins, zwei = await asyncio.gather(quelle.live(ANLAGE), quelle.live(ANLAGE_2))
    await asyncio.gather(quelle.monat(ANLAGE, 2026, 6), quelle.monat(ANLAGE_2, 2026, 6))
    await asyncio.gather(quelle.meldungen(ANLAGE), quelle.meldungen(ANLAGE_2))
    await quelle.anlagen()

    assert client.anzahl("stations") == 1
    (geraeteliste,) = client.nutzdaten("getDevList")
    assert sorted(geraeteliste["stationCodes"].split(",")) == sorted([ANLAGE, ANLAGE_2])
    (zaehler,) = client.nutzdaten("getDevRealKpi", devTypeId=47)
    assert sorted(zaehler["devIds"].split(",")) == sorted([ZAEHLER, ZAEHLER_2])
    assert client.anzahl("getKpiStationDay") == 1 and client.anzahl("getAlarmList") == 1

    assert (zwei.pv_kw, zwei.netz_bezug_kw, zwei.haus_kw, zwei.speicher_soc) == (3.0, 0.5, 3.4, None)
    assert eins.pv_kw == 6.4


async def test_anlagenliste_letzter_stand_bei_abrufgrenze(client, quelle, zeit):
    vorher = await quelle.anlagen()
    await quelle.live(ANLAGE)
    client.limit = {"stations", "getDevList"}
    zeit.vor(hours=25)
    assert await quelle.anlagen() == vorher
    assert (await quelle.live(ANLAGE)).pv_kw == 6.4


async def test_anlagenliste_ohne_stand_bei_abrufgrenze_fehler(client, quelle):
    client.limit = {"stations"}
    with pytest.raises(AbrufLimitErreicht):
        await quelle.anlagen()


async def test_bestand_an_die_drossel_gemeldet(szenario, uhr, zeit):
    """Die Grenzen wachsen mit Anlagen und Geräten [H26 4.2]; die Datenquelle meldet den Bestand."""
    szenario.zweite_anlage()
    drossel = Drossel(Abrufgrenzen(), uhr=uhr, schlafen=uhr.schlafen)
    quelle = HuaweiDatenquelle(BASIS, "", "", client=FalscherClient(szenario, drossel))
    try:
        await quelle.anlagen()
    finally:
        await quelle.schliessen()
    # 5 Geräte mit Verlauf (1, 39, 47 und 38, 47; der Dongle nicht): ein Verlaufsaufruf je 120 s
    assert drossel.regeln(VERLAUF) == [(VERLAUF, Grenze(1, 120.0))]
    # Alarme: MAX(Roundup(2/100), Σ je Typ Roundup(N/100) = 4) in 30 Minuten
    assert drossel.regeln("getAlarmList") == [("getAlarmList", Grenze(4, 1800.0))]
    assert drossel.regeln("stations") == [("stations", Grenze(34, 86400.0))]


# ------------------------------------------------------------------ Freigabe entzogen [H26 8.3, 8.9]

async def test_entzogene_freigabe_anlage_faellt_weg_ohne_absturz(szenario, client, quelle, zeit, hintergrund, caplog):
    """Nimmt ein Eigentümer die Freigabe zurück, scheitern Sammelabrufe mit seiner Anlage (failCode
    20056). Bis die Anlagenliste neu geladen werden darf, gilt der letzte Stand; danach holt die
    Datenquelle ohne die Anlage, diese ist unbekannt (KeyError, in der App 404), ihre Daten verworfen."""
    szenario.zweite_anlage()
    szenario.tageswerte = {ANLAGE: juni_und_mai(), ANLAGE_2: juni_und_mai(ANLAGE_2)}
    szenario.alarme = {ANLAGE: [], ANLAGE_2: []}
    await quelle.anlagen()
    await asyncio.gather(quelle.live(ANLAGE), quelle.live(ANLAGE_2), quelle.monat(ANLAGE_2, 2026, 6))
    szenario.entzogen.add(ANLAGE_2)

    zeit.vor(minutes=30)   # Anlagenliste erst 30 min alt: noch nicht neu laden
    assert (await quelle.live(ANLAGE)).zeitpunkt == JETZT
    await hintergrund()
    assert "failCode 20056" in caplog.text and client.anzahl("stations") == 1
    assert (await quelle.live(ANLAGE)).zeitpunkt == JETZT

    zeit.vor(hours=2)
    await quelle.live(ANLAGE)
    await hintergrund()
    werte = await quelle.live(ANLAGE)
    assert werte.zeitpunkt == zeit() and werte.pv_kw == 6.4 and client.anzahl("stations") == 2
    with pytest.raises(KeyError):
        await quelle.live(ANLAGE_2)
    assert [a.id for a in await quelle.anlagen()] == [ANLAGE]
    assert (await quelle.monat(ANLAGE, 2026, 6)).tage and await quelle.meldungen(ANLAGE) == []
    assert ANLAGE_2 not in quelle._geraete and all(s[0] != ANLAGE_2 for s in quelle._tageswerte)


async def test_entzogene_freigabe_beim_verlauf(szenario, client, quelle, zeit):
    szenario.zweite_anlage()
    szenario.tag_dazu(HEUTE)
    await quelle.anlagen()
    szenario.entzogen.add(ANLAGE_2)
    zeit.vor(hours=3)
    with pytest.raises(KeineBerechtigung):
        await quelle.tag(ANLAGE_2, HEUTE)
    with pytest.raises(KeyError):          # Anlagenliste neu geladen: die Anlage gibt es nicht mehr
        await quelle.tag(ANLAGE_2, HEUTE)
    assert len((await quelle.tag(ANLAGE, HEUTE)).punkte) > 0


# ------------------------------------------------------------------ Durchstich über HTTP (respx, echter HuaweiClient)

TOKEN = "tok-durchstich-4Fq9"


class HttpHuawei:
    """Das Szenario hinter der HTTP-Schnittstelle (respx): Login, Token und Pfade wie [H26 3.2, 5.1].
    Hält jede Anfrage als (Schnittstelle, Zeit der Drossel-Uhr, Nutzdaten) fest."""

    def __init__(self, szenario: Szenario, router: respx.MockRouter, uhr=lambda: 0.0) -> None:
        self.szenario, self.uhr = szenario, uhr
        self.anfragen: list[tuple[str, float, dict]] = []
        router.route(url__startswith=f"{BASIS}/thirdData/").mock(side_effect=self.beantworten)
        router.route(url=f"{BASIS}{VERLAUF_PFAD}").mock(side_effect=self.beantworten)

    def beantworten(self, request: httpx.Request) -> httpx.Response:
        pfad = request.url.path
        schnittstelle = VERLAUF if pfad == VERLAUF_PFAD else pfad.removeprefix("/thirdData/")
        nutzdaten = json.loads(request.content)
        self.anfragen.append((schnittstelle, self.uhr(), nutzdaten))
        if schnittstelle == "login":
            return httpx.Response(200, json=LOGIN_OK, headers={"xsrf-token": TOKEN})
        assert request.headers.get("XSRF-TOKEN") == TOKEN
        if schnittstelle == "logout":
            return httpx.Response(200, json={"data": None, "failCode": 0, "success": True})
        return httpx.Response(200, json=antwort(self.szenario.beantworten(schnittstelle, nutzdaten)))

    def namen(self) -> list[str]:
        return [name for name, _, _ in self.anfragen]

async def test_durchstich_ueber_http(szenario, zeit):
    szenario.tag_dazu(HEUTE)
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    szenario.alarme[ANLAGE] = [alarm(2032, "Netzspannung zu hoch", "Grenzwert", 2, JETZT - timedelta(hours=2))]
    with respx.mock() as router:
        huawei = HttpHuawei(szenario, router)
        quelle = HuaweiDatenquelle(f"{BASIS}/thirdData", "nb-test", "nb-test-passwort", drossel=Drossel(unbegrenzt=True))
        try:
            (anlage,) = await quelle.anlagen()
            vertrag.anlage(json_von(anlage))
            vertrag.livewerte(json_von(await quelle.live(ANLAGE)))
            vertrag.tagesverlauf(json_von(await quelle.tag(ANLAGE, HEUTE)))
            vertrag.monatsverlauf(json_von(await quelle.monat(ANLAGE, 2026, 6)))
            vertrag.meldungen([json_von(m) for m in await quelle.meldungen(ANLAGE)])
        finally:
            await quelle.schliessen()
    namen = huawei.namen()
    assert namen.count("login") == 1 and namen[-1] == "logout" and namen.count(VERLAUF) == 3


async def test_durchstich_mit_echten_abrufgrenzen(szenario, zeit, uhr, hintergrund):
    """Zwei Anlagen, alle Ansichten, drei Runden im Abstand von 7 Minuten, mit den Grenzen aus
    [H26 4.2] (Wartezeiten vergehen auf der falschen Uhr der Drossel): Kein Sammelabruf überschreitet
    eine Grenze, und jede Ansicht kommt nach Vertrag zurück."""
    szenario.zweite_anlage()
    szenario.tag_dazu(GESTERN)
    szenario.tag_dazu(HEUTE)
    szenario.tageswerte = {ANLAGE: juni_und_mai(), ANLAGE_2: juni_und_mai(ANLAGE_2)}
    szenario.alarme = {ANLAGE: [alarm(2032, "Netzspannung zu hoch", "Grenzwert", 2, JETZT - timedelta(hours=2))],
                       ANLAGE_2: []}
    drossel = Drossel(Abrufgrenzen(), uhr=uhr, schlafen=uhr.schlafen)
    with respx.mock() as router:
        huawei = HttpHuawei(szenario, router, uhr)
        quelle = HuaweiDatenquelle(BASIS, "nb-test", "nb-test-passwort", drossel=drossel)
        try:
            for _ in range(3):
                for anlage in await quelle.anlagen():
                    vertrag.anlage(json_von(anlage))
                for code in (ANLAGE, ANLAGE_2):
                    vertrag.livewerte(json_von(await quelle.live(code)))
                    vertrag.monatsverlauf(json_von(await quelle.monat(code, 2026, 6)))
                    vertrag.monatsverlauf(json_von(await quelle.monat(code, 2026, 5)))
                    vertrag.meldungen([json_von(m) for m in await quelle.meldungen(code)])
                for tag in (HEUTE, GESTERN):
                    vertrag.tagesverlauf(json_von(await quelle.tag(ANLAGE, tag)))
                zeit.vor(minutes=7)
                uhr.vor(7 * 60)
            await hintergrund()
        finally:
            await quelle.schliessen()
    grenzen_eingehalten(huawei.anfragen, drossel.grenzen)
    assert sum(uhr.geschlafen) >= 2 * 120   # die Drossel hat die Verlaufsaufrufe verteilt
    namen = huawei.namen()
    assert namen.count("stations") == namen.count("getDevList") == namen.count("login") == 1
    assert namen.count(VERLAUF) == 3 + 3 + 3   # heute, gestern, heute nach 14 Minuten erneut
    assert drossel.regeln(VERLAUF) == [(VERLAUF, Grenze(1, 120.0))]


# ------------------------------------------------------------------ App-API im Huawei-Betrieb

@pytest.fixture
def huawei_app(szenario, client, zeit, starten, kunden, monkeypatch, angemeldet):
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    kunden({"huber": ("Sonnenstrom-Huber-2026", [ANLAGE])})

    def starten_mit(limit: set[str] = frozenset()):
        client.limit = set(limit)
        app = starten(datenquelle=HuaweiDatenquelle(BASIS, "", "", client=client))
        angemeldet(app, "huber", "Sonnenstrom-Huber-2026")
        return app

    return starten_mit


def test_api_im_huawei_betrieb_nach_vertrag(szenario, huawei_app):
    szenario.tag_dazu(GESTERN)
    szenario.tag_dazu(HEUTE)
    szenario.tageswerte[ANLAGE] = juni_und_mai()
    szenario.alarme[ANLAGE] = [alarm(2032, "Netzspannung zu hoch", "Grenzwert", 2, JETZT - timedelta(hours=2))]
    app = huawei_app()
    basis = f"/api/anlagen/{ANLAGE.replace('=', '%3D')}"

    anlagen = app.get("/api/anlagen").json()
    assert [a["id"] for a in anlagen] == [ANLAGE]
    vertrag.anlage(anlagen[0])
    vertrag.livewerte(app.get(f"{basis}/live").json())
    for datum in ("", f"?datum={GESTERN}"):
        vertrag.tagesverlauf(app.get(f"{basis}/tag{datum}").json())
    for monat in ("", "?jahr=2026&monat=5"):
        vertrag.monatsverlauf(app.get(f"{basis}/monat{monat}").json())
    vertrag.meldungen(app.get(f"{basis}/meldungen").json())
    assert app.get(f"{basis}/tag?datum={HEUTE + timedelta(days=1)}").status_code == 422
    assert app.get("/api/anlagen/NE%3D51234567/live").status_code == 404


def test_api_im_huawei_betrieb_503_bei_abrufgrenze(huawei_app):
    app = huawei_app(limit={"getDevRealKpi", "getAlarmList"})
    basis = f"/api/anlagen/{ANLAGE.replace('=', '%3D')}"
    for pfad in (f"{basis}/live", f"{basis}/meldungen"):
        antwort_ = app.get(pfad)
        assert antwort_.status_code == 503
        assert "407" not in antwort_.text and "getDevRealKpi" not in antwort_.text
    assert app.get("/api/anlagen").status_code == 200
