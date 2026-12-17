"""Beispielantworten der Huawei FusionSolar Northbound API für die Tests.

Quellen:
[H26] Huawei, SmartPVMS 26.2.0 Northbound API Reference, von Huawei Austria am 17.12.2026 erhalten:
      Feldnamen, Einheiten und Aufbau der Antworten (Kapitel jeweils angegeben). Die Werte hier sind
      eigene, die Doku ist vertraulich und nicht im Repository.
[IO]  github.com/KornSW/ioBroker.fusionsolar, main.js (Branch master, abgerufen am 14.12.2026): Kommentare
      mit echten Antworten für stations (gen-2), getDevList, getDevRealKpi (Wechselrichter Typ 1, Zähler
      Typ 47, Speicher Typ 39, Dongle Typ 62), getStationRealKpi, Fehler 305 und HTTP 403 "quotaControl".
[HA]  github.com/tijsverkoyen/HomeAssistant-FusionSolar (Branch master): openapi_api.py (bei 407 steht
      die Meldung in "data").

"wörtlich [IO]" heißt: Aufbau und Werte aus der Quelle übernommen (bei langen Antworten ein Auszug
der Felder). Alles andere ist nach [H26] gebaut (gleiche Felder und Einheiten, eigene Werte), vor allem
Verlauf (device/history), getKpiStationDay und getAlarmList.
"""
from collections.abc import Iterable
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from energie.huawei import datenquelle as hd
from energie.huawei.drossel import Abrufgrenzen

WIEN = ZoneInfo("Europe/Vienna")
BASIS = "https://eu5.fusionsolar.huawei.com"

ANLAGE = "NE=35436844"                  # wörtlich [IO] (getStationRealKpi, getDevList)
DONGLE = "1000000035436845"
WECHSELRICHTER = "1000000035436846"
ZAEHLER = "1000000035436847"
SPEICHER = "1000000035436848"


def ms(zeit: datetime) -> int:
    return int(zeit.timestamp() * 1000)


def antwort(daten, **params) -> dict:
    """Rahmen jeder erfolgreichen Antwort, wörtlich [IO]: data, failCode 0, message, params, success."""
    return {"data": daten, "failCode": 0, "message": None,
            "params": {"currentTime": 1663862283173, **params}, "success": True}


# Login: Rahmen wie [IO] (das Token kommt im Header xsrf-token bzw. als Cookie, nicht im Körper)
LOGIN_OK = {"data": None, "failCode": 0, "message": None, "params": {"currentTime": 1663861121280},
            "success": True}
NEU_ANMELDEN_305 = {"failCode": 305, "immediately": True, "message": "USER_MUST_RELOGIN"}       # wörtlich [IO]
ZU_OFT_407 = {"data": "ACCESS_FREQUENCY_IS_TOO_HIGH", "failCode": 407, "message": None,          # nach [HA]
              "params": {"currentTime": 1663862283173}, "success": False}
QUOTA_403 = {"errorCode": "49401021002",                                                          # wörtlich [IO]
             "exceptionInfo": "Request is rejected by api quotaControl. api:ies_PVMSNbiService_thirdData_1.0.78, "
                              "key:/getStationList_POST"}
# gebaut nach [H26 3.2.2.1, 6.1]; Meldungstexte ausgedacht


def fehler(code: int, meldung: str = "") -> dict:
    """Abgelehnte Anfrage: success false und failCode [H26 6.1]."""
    return {"data": None, "failCode": code, "message": meldung or None,
            "params": {"currentTime": 1663861121280}, "success": False}


FALSCHES_PASSWORT_20400 = fehler(20400, "user.login.user_or_value_invalid")
KEINE_BERECHTIGUNG_401 = fehler(401, "INVALID_ACCESS_TO_CURRENT_INTERFACE")
FREIGABE_FEHLT_20056 = fehler(20056, "Resources that are not authorized by the owner exist.")

# stations (gen-2), wörtlich [IO]; plantCode, plantName, plantAddress sind dort geschwärzt und hier ergänzt
STATION = {
    "capacity": 18,
    "contactMethod": None,
    "contactPerson": None,
    "gridConnectionDate": "2023-03-31T09:56:55+01:00",
    "latitude": "",
    "longitude": "",
    "plantAddress": "Musterweg 1, 6830 Rankweil",
    "plantCode": ANLAGE,
    "plantName": "Familie Beispiel",
}
STATIONS = {"data": {"list": [STATION], "pageCount": 1, "pageNo": 1, "pageSize": 100, "total": 1},
            "failCode": 0, "message": "get plant list success", "success": True}

# getDevList, wörtlich [IO]; devDn (für den Verlauf) ergänzt wie in [H26 5.1.1.2], [IO] ist älter
GERAETE = [
    {"devName": "Dongle-1", "devTypeId": 62, "esnCode": "HV2240085917", "id": 1000000035436845, "invType": None,
     "latitude": 47.0, "longitude": 9.0, "optimizerNumber": None, "softwareVersion": "V100R001C00SPC125",
     "stationCode": ANLAGE, "devDn": "NE=35436845"},
    {"devName": "Inverter-1", "devTypeId": 1, "esnCode": "HV2240468303", "id": 1000000035436846,
     "invType": "SUN2000-10KTL-M1", "latitude": 47.0, "longitude": 9.0, "optimizerNumber": 0,
     "softwareVersion": "V100R001C00SPC141", "stationCode": ANLAGE, "devDn": "NE=35436846"},
    {"devName": "Battery-1", "devTypeId": 39, "esnCode": None, "id": 1000000035436848, "invType": None,
     "latitude": 47.0, "longitude": 9.0, "optimizerNumber": None, "softwareVersion": None,
     "stationCode": ANLAGE, "devDn": "NE=35436848"},
    {"devName": "Meter-1", "devTypeId": 47, "esnCode": None, "id": 1000000035436847, "invType": None,
     "latitude": 47.0, "longitude": 9.0, "optimizerNumber": None, "softwareVersion": None,
     "stationCode": ANLAGE, "devDn": "NE=35436847"},
]
DN = {str(g["id"]): g["devDn"] for g in GERAETE}   # devId -> devDn

# getDevRealKpi, dataItemMap je Gerätetyp, wörtlich [IO] (Wechselrichter: Auszug der Felder)
ECHT_WECHSELRICHTER = {
    "pv1_u": 429.2, "pv1_i": 0.3, "pv2_u": 350.4, "pv2_i": 0.26, "mppt_power": 0.18, "active_power": 0.18,
    "reactive_power": 0.0, "power_factor": 1.0, "efficiency": 100.0, "temperature": 45.0, "elec_freq": 50.01,
    "day_cap": 1.48, "total_cap": 1380.5, "mppt_total_cap": 1501.37, "mppt_1_cap": 897.77, "mppt_2_cap": 603.6,
    "run_state": 1, "inverter_state": 512.0, "open_time": 1665642954000, "close_time": "N/A",
    "a_u": 227.8, "b_u": 227.4, "c_u": 229.4, "a_i": 0.307, "b_i": 0.308, "c_i": 0.3,
}
ECHT_ZAEHLER = {
    "meter_status": 1, "active_cap": 322.32, "meter_i": 2.21, "reverse_active_cap": 583.08, "reactive_power": 380,
    "power_factor": -0.916, "active_power": 1537, "run_state": 1, "meter_u": 226.8, "grid_frequency": 49.99,
}
ECHT_SPEICHER = {
    "max_discharge_power": 5000, "max_charge_power": 5000, "battery_soh": 0, "busbar_u": 782.7, "discharge_cap": 2.23,
    "ch_discharge_power": 0, "run_state": 1, "battery_soc": 100, "ch_discharge_model": 4, "charge_cap": 10.81,
    "battery_status": 2,
}
ECHTZEIT_WOERTLICH = {1: {WECHSELRICHTER: ECHT_WECHSELRICHTER}, 39: {SPEICHER: ECHT_SPEICHER},
                      47: {ZAEHLER: ECHT_ZAEHLER}, 62: {DONGLE: {}}}


# ------------------------------------------------------------------ gebaute Lagen (eigene Werte)

def zaehler_w(einspeisung_kw: float = 0.0, bezug_kw: float = 0.0) -> float:
    """Zählerleistung in W im Vorzeichen, das die Datenquelle annimmt (Konstante in huawei/datenquelle.py)."""
    netz = einspeisung_kw - bezug_kw
    return round((netz if hd.ZAEHLER_POSITIV_IST_EINSPEISUNG else -netz) * 1000, 1)


def speicher_w(laden_kw: float = 0.0, entladen_kw: float = 0.0) -> float:
    """ch_discharge_power in W im Vorzeichen, das die Datenquelle annimmt."""
    fluss = laden_kw - entladen_kw
    return round((fluss if hd.SPEICHER_POSITIV_IST_LADEN else -fluss) * 1000, 1)


def lage(pv_dc_kw, wr_ac_kw, laden_kw=0.0, entladen_kw=0.0, einspeisung_kw=0.0, bezug_kw=0.0, soc=50.0,
         run_state=1):
    """dataItemMaps (Wechselrichter, Speicher, Zähler) eines Zeitpunkts, Felder und Einheiten wie [IO]."""
    return {
        1: {WECHSELRICHTER: {**ECHT_WECHSELRICHTER, "mppt_power": pv_dc_kw, "active_power": wr_ac_kw,
                             "run_state": run_state}},
        39: {SPEICHER: {**ECHT_SPEICHER, "ch_discharge_power": speicher_w(laden_kw, entladen_kw),
                        "battery_soc": soc}},
        47: {ZAEHLER: {**ECHT_ZAEHLER, "active_power": zaehler_w(einspeisung_kw, bezug_kw)}},
        62: {DONGLE: {}},
    }


# Mittag: 6,4 kW von den Modulen, 2 kW in den Speicher, 4,25 kW Wechselstrom (Rest Verluste),
# 1,5 kW Einspeisung, also 2,75 kW im Haus.
MITTAG = lage(pv_dc_kw=6.4, wr_ac_kw=4.25, laden_kw=2.0, einspeisung_kw=1.5, soc=54.0)
# Abend: keine Sonne, Speicher liefert 1,2 kW (1,164 kW Wechselstrom), 0,3 kW aus dem Netz: Haus 1,464 kW.
ABEND = lage(pv_dc_kw=0.0, wr_ac_kw=1.164, entladen_kw=1.2, bezug_kw=0.3, soc=38.0)


def tageswerte(tag: date, **felder) -> dict:
    """Ein Tag aus getKpiStationDay: {"stationCode", "collectTime" (Tagesbeginn, ms), "dataItemMap"}
    (Feldnamen [H26 5.1.4.2], Energie in kWh)."""
    return {"stationCode": ANLAGE, "collectTime": ms(datetime.combine(tag, time(0), tzinfo=WIEN)),
            "dataItemMap": felder}


# Ein ganzer Tag mit Speicher, ohne PVYield (ältere Server): day_power des Tages 31,81 kWh wörtlich [IO]
# (getStationRealKpi); PV = inverter_power + Laden - Entladen = 32,21; Verbrauch = 32,21 - 18,2 - 0,4 + 4,1.
TAG_MIT_SPEICHER = dict(inverter_power=31.81, ongrid_power=18.2, use_power=17.71, buyPower=4.1,
                        selfUsePower=13.61, chargeCap=6.3, dischargeCap=5.9, power_profit=3.83)
# Mit PVYield [H26 5.1.4.2], ohne Speicher
TAG_MIT_PVYIELD = dict(PVYield=12.4, inverterYield=12.1, inverter_power=12.1, ongrid_power=7.0, use_power=9.0,
                       buyPower=3.6, power_profit=1.2)


def alarm(alarm_id: int, name: str, ursache: str, lev: int, zeit: datetime) -> dict:
    """getAlarmList-Eintrag, Felder laut [H26 5.1.3.1] (eigene Werte)."""
    return {"alarmId": alarm_id, "alarmName": name, "alarmCause": ursache, "devName": "Inverter-1", "devTypeId": 1,
            "esnCode": "HV2240468303", "lev": lev, "raiseTime": ms(zeit), "repairSuggestion": "",
            "stationCode": ANLAGE, "stationName": "Familie Beispiel", "status": 1}


def verlaufseintrag(dn: str, zeit: datetime, karte: dict) -> dict:
    """Ein 5-Minuten-Wert aus dem Verlauf (device/history): {"devDn", "collectTime", "dataItems"} [H26 5.1.2.3]."""
    return {"devDn": dn, "collectTime": ms(zeit), "dataItems": karte}


# EMMA (SmartAssistant, devTypeId 23070) und PV&ESS (23093), Felder und Einheiten [H26 5.1.2.2]
EMMA = "1000000035436849"
PV_SPEICHER = "1000000035436850"


def emma_kw(einspeisung_kw: float = 0.0, bezug_kw: float = 0.0) -> float:
    """active_power der EMMA in kW im Vorzeichen, das die Datenquelle annimmt."""
    netz = einspeisung_kw - bezug_kw
    return round(netz if hd.EMMA_POSITIV_IST_EINSPEISUNG else -netz, 3)


def emma_geraet(station: str = ANLAGE) -> dict:
    return {"devName": "EMMA-1", "devTypeId": 23070, "esnCode": "HV2350099999", "id": int(EMMA),
            "devDn": "NE=35436849", "model": "EMMA-A02", "invType": None, "latitude": None, "longitude": None,
            "optimizerNumber": None, "softwareVersion": "V100R024C00", "stationCode": station}


def pv_speicher_geraet(station: str = ANLAGE) -> dict:
    return {"devName": "PV-ESS-1", "devTypeId": 23093, "esnCode": "HV2350088888", "id": int(PV_SPEICHER),
            "devDn": "NE=35436850", "model": None, "invType": None, "latitude": None, "longitude": None,
            "optimizerNumber": None, "softwareVersion": "V100R025C00", "stationCode": station}


def grenzen_eingehalten(aufrufe: Iterable[tuple[str, float, dict]], grenzen: Abrufgrenzen | None = None) -> None:
    """Keine Schnittstelle öfter als nach [H26 4.2] erlaubt, in keinem Fenster. aufrufe: (Schnittstelle,
    Zeit der Drossel-Uhr, Nutzdaten); getDevRealKpi zählt je Gerätetyp. Gezählt wird ab Beginn der
    Anfrage, die Drossel zählt ab ihrem Ende: Bei sofortigen Antworten (Tests) ist das dasselbe."""
    grenzen = grenzen or Abrufgrenzen()
    zeiten: dict[tuple, list[float]] = {}
    for name, zeit, nutzdaten in aufrufe:
        schluessel = f"{name}:{nutzdaten['devTypeId']}" if name == "getDevRealKpi" else name
        for regel in grenzen.regeln(schluessel):
            zeiten.setdefault(regel, []).append(zeit)
    for (zaehler, grenze), liste in zeiten.items():
        liste.sort()
        for i, beginn in enumerate(liste):
            im_fenster = [z for z in liste[i:] if z < beginn + grenze.fenster]
            assert len(im_fenster) <= grenze.anzahl, (zaehler, grenze, liste)
