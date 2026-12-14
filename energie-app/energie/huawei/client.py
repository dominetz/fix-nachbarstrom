"""Asynchroner Client für die Huawei FusionSolar Northbound API (SmartPVMS, Pfad /thirdData).

Ablauf: POST /thirdData/login mit {"userName", "systemCode"} (systemCode = Passwort des
Northbound-Kontos, das der Installateur unter "Northbound Management" anlegt). Huawei schickt
das Token im Antwort-Header `xsrf-token` (und als Cookie XSRF-TOKEN); jede weitere Anfrage
schickt es im Header `XSRF-TOKEN`. Alle Schnittstellen sind POST mit JSON; die Antwort hat
{"success", "failCode", "message", "data", "params"}, die Methoden liefern "data".

Quellen (Stand der Recherche Dezember 2026), im Code als [Kürzel] angegeben:
[H1]  Huawei, SmartPVMS 24.2.0 Northbound API Reference, Kapitel "Monitoring":
      https://support.huawei.com/enterprise/en/doc/EDOC1100358266/b9df65c2/monitoring
      getStationRealKpi, getDevRealKpi, getDevHistoryKpi mit Feldern und Einheiten.
[H2]  Huawei, SmartPVMS 25.1.0 Northbound API Reference, Änderungsverlauf:
      https://support.huawei.com/enterprise/en/doc/EDOC1100465337
      24.5.0: PVYield/inverterYield in getKpiStationHour/Day/Month/Year; 24.7.0: active_power
      des Netzzählers (devTypeId 17) in W statt kW, rated_capacity für Speicher (39).
[H3]  Huawei, SmartPVMS 25.2.0 Northbound API Reference, Änderungsverlauf:
      https://support.huawei.com/enterprise/en/doc/EDOC1100492747
      /thirdData/stations ersetzt getStationList, getDevHistoryKpi ersetzt getDevFiveMinutes.
[HA]  github.com/tijsverkoyen/HomeAssistant-FusionSolar (v3.7.0): fusion_solar/openapi/openapi_api.py,
      fusion_solar/const.py, sensor.py, docs/postman_collection.json: Login, Token, failCodes
      305/401/407, devTypeIds, Feldnamen, Abrufgrenzen.
[IO]  github.com/KornSW/ioBroker.fusionsolar, main.js: echte Beispielantworten (login, stations,
      getDevList, getDevRealKpi), HTTP 403 "Request is rejected by api quotaControl".
[PY]  github.com/guillaumeblanc/pyhfs (nach Huawei "iMaster NetEco V600R023C00 Northbound
      Interface Reference-V6", Kapitel "Error Code List"): failCodes, getAlarmList, Sprachen.

Huawei begrenzt die Abrufe je Schnittstelle pro Minute ([HA], Huawei-Anleitung). Jeder Aufruf
läuft deshalb über die Drossel (drossel.py). Zugangsdaten kommen immer von außen (config.py),
gehen nur über HTTPS mit Zertifikatsprüfung und stehen nie in Meldungen oder Logs.
"""
import asyncio
import logging
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from .drossel import Drossel, Gesperrt

log = logging.getLogger(__name__)

# failCodes laut Huawei "Error Code List" (über [PY]; 305/401/407 auch [HA], [IO])
NICHT_ANGEMELDET = 305            # "USER_MUST_RELOGIN": Token abgelaufen
KEINE_BERECHTIGUNG = 401          # Schnittstelle für das Northbound-Konto nicht freigeschaltet
FREQUENZ_ZU_HOCH = 407            # "access frequency is too high"
TAGESGRENZE = 20618               # höchste Zahl an Aufrufen je Benutzer und Tag erreicht
ANMELDEFEHLER = {
    20001,   # Drittsystem-ID existiert nicht
    20002,   # Drittsystem gesperrt
    20003,   # Drittsystem abgelaufen
    20400,   # Benutzer/Passwort falsch, Benutzer gesperrt, Passwort abgelaufen oder zu viele Sitzungen
    30029,   # Authentifizierung fehlgeschlagen
}

# Höchstzahl je Anfrage: 100 Anlagen bzw. 100 Geräte [H1]; Verlauf: 10 Geräte, höchstens 3 Tage [H1]
MAX_ANLAGEN = 100
MAX_GERAETE = 100
MAX_GERAETE_VERLAUF = 10


class HuaweiFehler(Exception):
    """Fehler der Northbound API oder der Verbindung dorthin."""

    def __init__(self, nachricht: str, fail_code: int | None = None, schnittstelle: str | None = None) -> None:
        super().__init__(nachricht)
        self.fail_code = fail_code
        self.schnittstelle = schnittstelle


class AnmeldungFehlgeschlagen(HuaweiFehler):
    """Login abgelehnt: Benutzer/Passwort des Northbound-Kontos prüfen."""


class NichtAngemeldet(HuaweiFehler):
    """failCode 305 auch nach erneutem Login."""


class KeineBerechtigung(HuaweiFehler):
    """failCode 401: Schnittstelle im Northbound-Konto nicht freigeschaltet."""


class AbrufLimitErreicht(HuaweiFehler):
    """Huawei lehnt wegen zu vieler Abrufe ab (failCode 407, Tagesgrenze 20618 oder HTTP 403
    "quotaControl" [IO]). Später erneut versuchen, nicht sofort wiederholen."""


def _ms(zeit: int | float | datetime) -> int:
    """Zeitpunkt als Millisekunden seit 1970 (UTC), wie Huawei ihn erwartet."""
    if isinstance(zeit, datetime):
        if zeit.tzinfo is None:
            raise ValueError("Zeitpunkt braucht eine Zeitzone")
        return int(zeit.timestamp() * 1000)
    return int(zeit)


# Hosts, die es im Internet nie gibt (Loopback, RFC 6761): nur dort ist http erlaubt, z. B. für Testserver.
_LOKALE_HOSTS = ("localhost", "127.0.0.1", "::1")
_LOKALE_ENDUNGEN = (".localhost", ".test", ".example", ".invalid")


def _basis_url_pruefen(url: str) -> None:
    """Login und Token gehen an diese Adresse: nur über HTTPS, ohne Zugangsdaten in der URL.
    Die Meldung nennt die URL bewusst nicht (falls doch Zugangsdaten darin stehen)."""
    teile = urlsplit(url)
    host = (teile.hostname or "").lower()
    if teile.username or teile.password:
        raise ValueError("HUAWEI_BASIS_URL darf keine Zugangsdaten enthalten (HUAWEI_BENUTZER/HUAWEI_PASSWORT nutzen)")
    if not host:
        raise ValueError("HUAWEI_BASIS_URL braucht die Form https://<Server>, z. B. https://eu5.fusionsolar.huawei.com")
    lokal = host in _LOKALE_HOSTS or host.endswith(_LOKALE_ENDUNGEN)
    if teile.scheme != "https" and not (teile.scheme == "http" and lokal):
        raise ValueError("HUAWEI_BASIS_URL muss mit https:// beginnen: Zugangsdaten nie unverschlüsselt senden")


def _kommaliste(werte: str | int | Iterable[str | int], hoechstens: int, was: str) -> str:
    """Huawei erwartet mehrere Codes/IDs als einen String mit Kommas."""
    liste = [werte] if isinstance(werte, (str, int)) else list(werte)
    liste = [str(w).strip() for w in liste if str(w).strip()]
    if not liste:
        raise ValueError(f"keine {was} angegeben")
    if len(liste) > hoechstens:
        raise ValueError(f"höchstens {hoechstens} {was} je Anfrage (Huawei-Grenze)")
    return ",".join(liste)


class HuaweiClient:
    """HTTP-Client für die Northbound API, z. B. basis_url="https://eu5.fusionsolar.huawei.com".

    Jeder Aufruf geht durch die Drossel (Standard: 60 s je Schnittstelle). Bei failCode 305
    meldet sich der Client einmal neu an und wiederholt die Anfrage. Bei 407 (oder HTTP 403
    quotaControl) sperrt er die Schnittstelle in der Drossel für `sperre_nach_limit` Sekunden,
    bei der Tagesgrenze 20618 für `sperre_nach_tagesgrenze`, und wirft AbrufLimitErreicht.
    Während einer Sperre wirft jede Anfrage an diese Schnittstelle sofort AbrufLimitErreicht,
    ohne Huawei zu fragen. Nach einem gescheiterten Login sind weitere Logins
    `sperre_nach_anmeldefehler` Sekunden gesperrt (sonst stauen sich Anfragen hinter dem Login,
    und wiederholte Fehlversuche könnten das Konto sperren); so lange kommt der letzte
    Anmeldefehler sofort zurück.
    """

    def __init__(
        self,
        basis_url: str,
        benutzer: str,
        passwort: str,
        *,
        drossel: Drossel | None = None,
        timeout: float = 30.0,
        sperre_nach_limit: float = 120.0,
        sperre_nach_tagesgrenze: float = 3600.0,   # ANNAHME: wann Huawei den Tageszähler zurücksetzt, ist unbekannt
        sperre_nach_anmeldefehler: float = 300.0,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        url = basis_url.strip().rstrip("/")
        if url.endswith("/thirdData"):
            url = url[: -len("/thirdData")]
        _basis_url_pruefen(url)
        self.basis_url = url
        self._benutzer = benutzer
        self._passwort = passwort
        self.drossel = drossel or Drossel()
        self.sperre_nach_limit = sperre_nach_limit
        self.sperre_nach_tagesgrenze = sperre_nach_tagesgrenze
        self.sperre_nach_anmeldefehler = sperre_nach_anmeldefehler
        self._anmeldefehler: HuaweiFehler | None = None
        # Zertifikat immer prüfen; keinen Weiterleitungen folgen (Zugangsdaten nie an einen anderen Server).
        self._http = http or httpx.AsyncClient(timeout=timeout, headers={"Accept": "application/json"},
                                               verify=True, follow_redirects=False)
        self._eigener_http = http is None
        self._token: str | None = None
        self._anmelde_sperre = asyncio.Lock()

    def __repr__(self) -> str:  # ohne Passwort und Token
        return f"HuaweiClient({self.basis_url!r}, benutzer={self._benutzer!r})"

    async def __aenter__(self) -> "HuaweiClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.schliessen()

    # --- Anmeldung --------------------------------------------------------------

    async def login(self) -> None:
        """POST /thirdData/login {"userName", "systemCode"} [HA][IO].

        Token: Antwort-Header `xsrf-token` [HA][IO], sonst Cookie XSRF-TOKEN [IO][PY].
        Falsche Zugangsdaten liefern teils HTTP 200 mit leerer Antwort [IO][PY].
        """
        if not self._benutzer or not self._passwort:
            raise AnmeldungFehlgeschlagen("Zugangsdaten für die Huawei-Schnittstelle fehlen", schnittstelle="login")
        try:
            async with self.drossel.aufruf("login"):
                antwort = await self._post("login", {"userName": self._benutzer, "systemCode": self._passwort}, None)
                self._auswerten("login", antwort)
                token = self._token_aus(antwort)
        except Gesperrt as sperre:
            fehler = self._anmeldefehler or AnmeldungFehlgeschlagen("Login gesperrt", schnittstelle="login")
            raise type(fehler)(f"{fehler} (Login gesperrt, neuer Versuch in {sperre.rest:.0f} s)",
                               fehler.fail_code, "login") from None
        except (AnmeldungFehlgeschlagen, AbrufLimitErreicht) as fehler:
            self._anmeldefehler = fehler
            if isinstance(fehler, AbrufLimitErreicht):
                self.drossel.sperren("login", self._sperrdauer(fehler))
            else:
                self.drossel.sperren("login", self.sperre_nach_anmeldefehler)
            raise
        self._anmeldefehler = None
        self._token = token
        log.info("Huawei-Login erfolgreich (%s)", self.basis_url)

    @staticmethod
    def _token_aus(antwort: httpx.Response) -> str:
        """Token aus dem Header xsrf-token, sonst aus dem Cookie; fehlt es, ist der Login gescheitert."""
        token = antwort.headers.get("xsrf-token")
        if not token:
            for name in ("XSRF-TOKEN", "xsrf-token"):
                try:
                    token = antwort.cookies.get(name)
                except httpx.CookieConflict:
                    token = None
                if token:
                    break
        if not token:
            raise AnmeldungFehlgeschlagen("Login ohne Token (Header xsrf-token fehlt)", schnittstelle="login")
        return token

    def _sperrdauer(self, fehler: AbrufLimitErreicht) -> float:
        return self.sperre_nach_tagesgrenze if fehler.fail_code == TAGESGRENZE else self.sperre_nach_limit

    async def schliessen(self) -> None:
        """Abmelden (POST /thirdData/logout {"xsrfToken"} laut Postman-Sammlung [HA]) und
        Verbindungen schließen. Fehler beim Abmelden werden ignoriert."""
        if self._token:
            try:
                await self._http.post(self._url("logout"), json={"xsrfToken": self._token},
                                      headers={"XSRF-TOKEN": self._token}, timeout=5.0)
            except Exception as fehler:   # Abmelden ist nur höflich, darf das Beenden nie stören
                log.debug("Huawei-Abmeldung fehlgeschlagen: %r", fehler)
            self._token = None
        if self._eigener_http:
            await self._http.aclose()

    # --- Allgemeine Anfrage ------------------------------------------------------

    async def anfrage(self, schnittstelle: str, nutzdaten: dict[str, Any]) -> Any:
        """POST /thirdData/<schnittstelle> über die Drossel; liefert das Feld "data"."""
        for versuch in (1, 2):
            if self._token is None:
                await self._anmelden(None)
            token = self._token
            try:
                async with self.drossel.aufruf(schnittstelle):
                    antwort = await self._post(schnittstelle, nutzdaten, token)
                    try:
                        return self._auswerten(schnittstelle, antwort)
                    except NichtAngemeldet:
                        if versuch == 2:
                            raise
                        log.info("Huawei %s: Token abgelaufen (305), neue Anmeldung", schnittstelle)
                    except AbrufLimitErreicht as fehler:
                        self.drossel.sperren(schnittstelle, self._sperrdauer(fehler))
                        raise
            except Gesperrt as sperre:
                raise AbrufLimitErreicht(f"Huawei {schnittstelle}: nach Abruflimit noch {sperre.rest:.0f} s gesperrt",
                                         schnittstelle=schnittstelle) from None
            await self._anmelden(token)
        raise AssertionError("unerreichbar")

    async def _anmelden(self, altes_token: str | None) -> None:
        """Login, außer eine andere Aufgabe hat das Token inzwischen schon erneuert."""
        async with self._anmelde_sperre:
            if self._token == altes_token:
                await self.login()

    def _url(self, schnittstelle: str) -> str:
        return f"{self.basis_url}/thirdData/{schnittstelle}"

    async def _post(self, schnittstelle: str, nutzdaten: dict[str, Any], token: str | None) -> httpx.Response:
        kopf = {"XSRF-TOKEN": token} if token else {}
        try:
            return await self._http.post(self._url(schnittstelle), json=nutzdaten, headers=kopf)
        except httpx.HTTPError as fehler:
            raise HuaweiFehler(f"Huawei {schnittstelle}: keine Verbindung ({type(fehler).__name__})",
                               schnittstelle=schnittstelle) from fehler

    @staticmethod
    def _auswerten(schnittstelle: str, antwort: httpx.Response) -> Any:
        """Prüft HTTP-Status und failCode und liefert "data"; Fehler werden zu Ausnahmen."""
        if antwort.status_code == 403 and "quotaControl" in antwort.text:   # [IO]
            raise AbrufLimitErreicht(f"Huawei {schnittstelle}: Server-Kontingent erschöpft (HTTP 403)",
                                     schnittstelle=schnittstelle)
        if antwort.status_code >= 400:
            raise HuaweiFehler(f"Huawei {schnittstelle}: HTTP {antwort.status_code}", schnittstelle=schnittstelle)
        try:
            koerper = antwort.json()
        except ValueError:
            koerper = None
        if not isinstance(koerper, dict):
            if schnittstelle == "login":
                raise AnmeldungFehlgeschlagen("Login abgelehnt (leere Antwort): Benutzer/Passwort prüfen",
                                              schnittstelle="login")
            raise HuaweiFehler(f"Huawei {schnittstelle}: Antwort ist kein JSON-Objekt", schnittstelle=schnittstelle)

        try:
            code = int(koerper.get("failCode") or 0)
        except (TypeError, ValueError):
            code = -1
        if code == 0 and koerper.get("success", True) is not False:
            return koerper.get("data")

        nachricht = f"Huawei {schnittstelle}: failCode {code}"
        if koerper.get("message"):
            nachricht += f" ({koerper['message']})"
        log.debug(nachricht)
        if code == FREQUENZ_ZU_HOCH or code == TAGESGRENZE:
            raise AbrufLimitErreicht(nachricht, code, schnittstelle)
        if code == NICHT_ANGEMELDET:
            if schnittstelle == "login":
                raise AnmeldungFehlgeschlagen(nachricht, code, schnittstelle)
            raise NichtAngemeldet(nachricht, code, schnittstelle)
        if code == KEINE_BERECHTIGUNG:
            raise KeineBerechtigung(nachricht, code, schnittstelle)
        if schnittstelle == "login" or code in ANMELDEFEHLER:
            raise AnmeldungFehlgeschlagen(nachricht, code, schnittstelle)
        raise HuaweiFehler(nachricht, code, schnittstelle)

    # --- Schnittstellen ----------------------------------------------------------

    async def stations(self, page_no: int = 1, page_size: int = 100) -> dict[str, Any]:
        """Anlagenliste, eine Seite: POST /thirdData/stations {"pageNo", "pageSize"} [H3][HA][IO][PY].

        data: {"list": [...], "pageCount", "pageNo", "pageSize", "total"} [IO][PY].
        Je Anlage: plantCode (z. B. "NE=35436844", die ID für alle weiteren Abfragen),
        plantName, plantAddress, capacity (installierte Leistung; ANNAHME kWp, Beispiel [IO]: 18),
        gridConnectionDate (ISO mit Zeitzone, z. B. "2023-03-31T09:56:55+01:00"),
        contactPerson, contactMethod, latitude, longitude [IO].
        """
        daten = await self.anfrage("stations", {"pageNo": page_no, "pageSize": page_size})
        return daten or {}

    async def alle_stations(self) -> list[dict[str, Any]]:
        """Alle Seiten der Anlagenliste (je Seite ein Aufruf, also eine Minute Abstand)."""
        anlagen: list[dict[str, Any]] = []
        seite = 1
        while True:
            daten = await self.stations(seite)
            anlagen += daten.get("list") or []
            if seite >= int(daten.get("pageCount") or 1):
                return anlagen
            seite += 1

    async def station_real_kpi(self, codes: str | Iterable[str]) -> list[dict[str, Any]]:
        """Echtzeit-Anlagenwerte: POST /thirdData/getStationRealKpi {"stationCodes"} [H1].

        Je Anlage {"stationCode", "dataItemMap"} mit day_power, month_power, total_power (kWh),
        day_income, total_income (Währung der Anlage), real_health_state
        (1 = getrennt, 2 = Störung, 3 = in Ordnung) [H1]. Keine aktuelle Leistung!
        """
        return await self.anfrage("getStationRealKpi",
                                  {"stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen")}) or []

    async def kpi_station_hour(self, codes: str | Iterable[str], collect_time: int | datetime) -> list[dict[str, Any]]:
        """Stundenwerte des Tages, in dem collect_time liegt: POST /thirdData/getKpiStationHour
        {"stationCodes", "collectTime" (ms)} [HA-Postman][PY].

        Je Stunde {"stationCode", "collectTime" (Beginn, ms), "dataItemMap"}. Felder laut [HA]
        und älterer Huawei-Doku (ANNAHME für die Stundenwerte): inverter_power (Ertrag
        Wechselrichter, kWh), ongrid_power (Einspeisung, kWh), radiation_intensity, theory_power,
        power_profit; ab SmartPVMS 24.5.0 zusätzlich PVYield und inverterYield [H2].
        """
        return await self._anlagenwerte("getKpiStationHour", codes, collect_time)

    async def kpi_station_day(self, codes: str | Iterable[str], collect_time: int | datetime) -> list[dict[str, Any]]:
        """Tageswerte aller Tage des Monats, in dem collect_time liegt: POST
        /thirdData/getKpiStationDay {"stationCodes", "collectTime"} [HA].

        Je Tag {"stationCode", "collectTime" (Tagesbeginn in der Zeitzone der Anlage, ms),
        "dataItemMap"}. Felder (Namen aus [HA] day_plant_data_entity.py, kWh): inverter_power,
        ongrid_power (Einspeisung), use_power (Verbrauch), power_profit; bei neueren Anlagen
        auch buy_power (Netzbezug), self_use_power, charge_cap, discharge_cap [HA];
        ab 24.5.0 PVYield, inverterYield [H2]. Huawei erlaubt nur etwa 24 Aufrufe am Tag [HA].
        """
        return await self._anlagenwerte("getKpiStationDay", codes, collect_time)

    async def kpi_station_month(self, codes: str | Iterable[str], collect_time: int | datetime) -> list[dict[str, Any]]:
        """Monatswerte des Jahres, in dem collect_time liegt: POST /thirdData/getKpiStationMonth
        {"stationCodes", "collectTime"} [HA-Postman]. Felder wie bei kpi_station_day (ANNAHME)."""
        return await self._anlagenwerte("getKpiStationMonth", codes, collect_time)

    async def _anlagenwerte(self, schnittstelle: str, codes: str | Iterable[str],
                            collect_time: int | datetime) -> list[dict[str, Any]]:
        nutzdaten = {"stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen"), "collectTime": _ms(collect_time)}
        return await self.anfrage(schnittstelle, nutzdaten) or []

    async def dev_list(self, codes: str | Iterable[str]) -> list[dict[str, Any]]:
        """Geräteliste: POST /thirdData/getDevList {"stationCodes"} [HA][IO].

        Je Gerät: id (devId, große Zahl), devName, devTypeId, esnCode (Seriennummer),
        invType (Modell, nur Wechselrichter), softwareVersion, stationCode, latitude,
        longitude, optimizerNumber [IO]; ab 24.7.0 zusätzlich ein Modellfeld [H2].
        """
        return await self.anfrage("getDevList", {"stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen")}) or []

    async def dev_real_kpi(self, dev_ids: str | int | Iterable[str | int], dev_type_id: int) -> list[dict[str, Any]]:
        """Echtzeitwerte gleichartiger Geräte: POST /thirdData/getDevRealKpi {"devIds", "devTypeId"}
        [H1][HA]. Je Gerät {"devId", "sn", "dataItemMap"}; Felder je Gerätetyp siehe datenquelle.py."""
        nutzdaten = {"devIds": _kommaliste(dev_ids, MAX_GERAETE, "Geräte"), "devTypeId": int(dev_type_id)}
        return await self.anfrage("getDevRealKpi", nutzdaten) or []

    async def dev_history_kpi(self, dev_ids: str | int | Iterable[str | int], dev_type_id: int,
                              begin: int | datetime, end: int | datetime) -> list[dict[str, Any]]:
        """5-Minuten-Werte gleichartiger Geräte: POST /thirdData/getDevHistoryKpi
        {"devIds", "devTypeId", "startTime", "endTime" (ms)} [H1][H3].

        Höchstens 10 Geräte und 3 Tage je Anfrage [H1]. Je Gerät und Zeitpunkt {"devId", "sn",
        "collectTime" (ms), "dataItemMap"}; Felder ähnlich wie bei dev_real_kpi [H1].
        """
        nutzdaten = {
            "devIds": _kommaliste(dev_ids, MAX_GERAETE_VERLAUF, "Geräte"),
            "devTypeId": int(dev_type_id),
            "startTime": _ms(begin),
            "endTime": _ms(end),
        }
        return await self.anfrage("getDevHistoryKpi", nutzdaten) or []

    async def alarm_list(self, codes: str | Iterable[str], begin: int | datetime, end: int | datetime,
                         sprache: str = "de_DE") -> list[dict[str, Any]]:
        """Aktive Alarme: POST /thirdData/getAlarmList {"stationCodes", "beginTime", "endTime",
        "language"} [PY][HA-Postman]. Sprachen u. a. de_DE, en_US [PY].

        Antwortfelder (ANNAHME, aus der Huawei-Doku V6 nach Erinnerung, nicht nachgeprüft):
        stationCode, stationName, alarmId, alarmName, alarmCause, repairSuggestion, devName,
        devTypeId, esnCode, lev (1 kritisch, 2 schwer, 3 leicht, 4 Hinweis), status,
        raiseTime (ms).
        """
        nutzdaten = {
            "stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen"),
            "beginTime": _ms(begin),
            "endTime": _ms(end),
            "language": sprache,
        }
        return await self.anfrage("getAlarmList", nutzdaten) or []
