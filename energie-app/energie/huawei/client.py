"""Asynchroner Client für die Huawei FusionSolar Northbound API (SmartPVMS), API-Konto-Modus.

Ablauf [H26 3.2.2, 3.2.3, 7.1]: POST /thirdData/login mit {"userName", "systemCode"} (systemCode =
Passwort des API-Kontos, das der Installateur unter "Northbound Management" anlegt). Das Token kommt
im Antwort-Header `xsrf-token` (ältere Server: Cookie XSRF-TOKEN); jede weitere Anfrage schickt es im
Header `XSRF-TOKEN`. Alle Schnittstellen sind POST mit JSON; die Antwort hat {"success", "failCode",
"message", "data", "params"}, die Methoden liefern "data". Das Token gilt 30 Minuten und verlängert
sich bei jeder Nutzung; ein Konto hat nur eine Sitzung, jeder Login macht das alte Token ungültig
[H26 3.2.2.1, 8.2.4]. Deshalb: ein API-Konto je laufender App (auch die Abrufgrenzen gelten je Konto).

Nur die Basis-Schnittstellen [H26 3, 5.1] im API-Konto-Modus (Plattform eines Installateurs). OAuth
Connect (Fremdplattformen, laut Huawei zur Erprobung) ist nicht eingebaut. Jede Anlage muss für das
API-Konto freigegeben sein; wo der Eigentümer zustimmen muss, in seiner App unter "Set Permissions"
-> "API Access". Fehlt die Freigabe, fehlt die Anlage in der Anlagenliste oder liefert keine Daten
[H26 3.2, 8.3, 8.9].

Quellen, im Code als [Kürzel] mit Kapitel angegeben:
[H26] Huawei, SmartPVMS 26.2.0 Northbound API Reference, von Huawei Austria am 17.12.2026 erhalten
      (vertraulich, nicht im Repository).
[IO]  github.com/KornSW/ioBroker.fusionsolar, main.js: echte Beispielantworten (login, stations,
      getDevList, getDevRealKpi), HTTP 403 "Request is rejected by api quotaControl".
[HA]  github.com/tijsverkoyen/HomeAssistant-FusionSolar (v3.7.0), openapi_api.py und
      docs/postman_collection.json: Abmelden mit {"xsrfToken"}.
[PY]  github.com/guillaumeblanc/pyhfs: falsche Zugangsdaten liefern teils HTTP 200 ohne JSON.

Jeder Aufruf läuft über die Drossel (drossel.py) mit den Abrufgrenzen aus [H26 4.2]. Zugangsdaten
kommen immer von außen (config.py), gehen nur über HTTPS mit Zertifikatsprüfung und stehen nie in
Meldungen oder Logs.
"""
import asyncio
import logging
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

from .drossel import VERLAUF, Drossel, Gesperrt, KontingentErschoepft

log = logging.getLogger(__name__)

# failCodes [H26 6.1]; 429 [H26 4, 8.21] kommt als failCode oder als HTTP-Status
NICHT_ANGEMELDET = 305            # Token abgelaufen oder durch einen neuen Login ungültig
KEINE_BERECHTIGUNG = 401          # Schnittstelle für das API-Konto nicht freigeschaltet [H26 8.2.5]
FREQUENZ_ZU_HOCH = 407            # Abrufgrenze des Kontos überschritten [H26 4, 4.2]
SYSTEM_UEBERLASTET = 429          # Grenze des ganzen Systems: mindestens 1 min warten [H26 4]
SYSTEM_BESCHAEFTIGT = 20200       # "später erneut versuchen"
TAGESGRENZE = 20618               # höchste Zahl an Aufrufen je Konto und Tag erreicht
ABRUFGRENZE = {FREQUENZ_ZU_HOCH, SYSTEM_UEBERLASTET, SYSTEM_BESCHAEFTIGT, TAGESGRENZE}
ANMELDEFEHLER = {
    20002,   # API-Konto deaktiviert
    20003,   # API-Konto abgelaufen
    20400,   # Name/Passwort falsch, Parametername falsch, Konto gesperrt, Passwort abgelaufen, zu viele Sitzungen
}
# Anlage oder Gerät nicht (mehr) für das Konto freigegeben, meist fehlt die Zustimmung des Eigentümers
FREIGABE_FEHLT = {
    20007,   # gewünschte Anlagen nicht vorhanden
    20045,   # nicht freigegebene Anlagen in der Anfrage
    20046,   # nicht freigegebene Geräte in der Anfrage
    20056,   # Ressourcen ohne Freigabe des Eigentümers
    20621,   # Ressource vom Eigentümer nicht freigegeben
    20622,   # Anlagen-DN ungültig oder keine Berechtigung für die Anlage
    30029,   # Anlage oder Gerät in der Anfrage ungültig (Authentifizierung fehlgeschlagen)
}

# Höchstzahl je Anfrage: 100 Anlagen [H26 5.1.1.2, 5.1.3.1, 5.1.4] bzw. 100 Geräte eines Typs
# [H26 5.1.2.2]; Verlauf: ein Gerät und höchstens 24 Stunden [H26 5.1.2.3] (sonst failCode 40001)
MAX_ANLAGEN = 100
MAX_GERAETE = 100
VERLAUF_HOECHSTENS = timedelta(hours=24)
VERLAUF_PFAD = "/rest/openapi/pvms/nbi/v1/device/history"   # [H26 5.1.2.3]

# Token 30 min gültig ab der letzten Nutzung [H26 3.2.2.1, 8.2.4]: vorher neu anmelden, statt einen
# Aufruf (und damit Abrufkontingent) für failCode 305 zu verbrauchen.
TOKEN_ERNEUERN_NACH = 25 * 60.0


class HuaweiFehler(Exception):
    """Fehler der Northbound API oder der Verbindung dorthin."""

    def __init__(self, nachricht: str, fail_code: int | None = None, schnittstelle: str | None = None) -> None:
        super().__init__(nachricht)
        self.fail_code = fail_code
        self.schnittstelle = schnittstelle


class AnmeldungFehlgeschlagen(HuaweiFehler):
    """Login abgelehnt: Benutzer/Passwort, Ablaufdatum und Status des API-Kontos prüfen [H26 8.2.3]."""


class NichtAngemeldet(HuaweiFehler):
    """failCode 305 auch nach erneutem Login."""


class KeineBerechtigung(HuaweiFehler):
    """failCode 401: Schnittstelle im API-Konto nicht freigeschaltet [H26 8.2.5]; oder ein failCode aus
    FREIGABE_FEHLT: Anlage/Gerät nicht (mehr) für das Konto freigegeben [H26 8.3]."""


class AbrufLimitErreicht(HuaweiFehler):
    """Abrufgrenze: Huawei lehnt ab (failCode 407, 429, 20200, Tagesgrenze 20618, HTTP 429 oder
    HTTP 403 "quotaControl" [IO]), oder die Drossel lässt den Aufruf gar nicht erst zu. Später
    erneut versuchen, nicht sofort wiederholen."""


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

    Jeder Aufruf geht durch die Drossel (Standard: Abrufgrenzen [H26 4.2] für eine Anlage; die
    Datenquelle meldet den echten Bestand). Bei failCode 305 meldet sich der Client einmal neu an und
    wiederholt die Anfrage. Lehnt Huawei wegen einer Abrufgrenze ab (siehe AbrufLimitErreicht), sperrt
    er die Schnittstelle in der Drossel für `sperre_nach_limit` Sekunden, bei jeder weiteren Ablehnung
    in Folge doppelt so lange (höchstens `sperre_nach_tagesgrenze`; Huawei: bei 429 erst 1 min, dann
    länger warten [H26 4]), bei der Tagesgrenze 20618 gleich `sperre_nach_tagesgrenze`, und wirft
    AbrufLimitErreicht. Während einer Sperre wirft jede Anfrage an diese Schnittstelle sofort
    AbrufLimitErreicht, ohne Huawei zu fragen. Nach einem gescheiterten Login sind weitere Logins
    `sperre_nach_anmeldefehler` Sekunden gesperrt (fünf falsche Passwörter in 10 Minuten sperren das
    Konto 30 Minuten [H26 3.2.2.1]); so lange kommt der letzte Anmeldefehler sofort zurück.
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
        sperre_nach_tagesgrenze: float = 3600.0,   # ANNAHME: wann Huawei den Tageszähler zurücksetzt, steht nicht in [H26]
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
        self._ablehnungen: dict[str, int] = {}   # Ablehnungen wegen Abrufgrenze in Folge, je Schnittstelle
        # Zertifikat immer prüfen; keinen Weiterleitungen folgen (Zugangsdaten nie an einen anderen Server).
        self._http = http or httpx.AsyncClient(timeout=timeout, headers={"Accept": "application/json"},
                                               verify=True, follow_redirects=False)
        self._eigener_http = http is None
        self._token: str | None = None
        self._token_benutzt = 0.0   # Drossel-Uhr: letzte Nutzung des Tokens
        self._anmelde_sperre = asyncio.Lock()

    def __repr__(self) -> str:  # ohne Passwort und Token
        return f"HuaweiClient({self.basis_url!r}, benutzer={self._benutzer!r})"

    async def __aenter__(self) -> "HuaweiClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.schliessen()

    # --- Anmeldung --------------------------------------------------------------

    async def login(self) -> None:
        """POST /thirdData/login {"userName", "systemCode"} [H26 3.2.2.1].

        Token: Antwort-Header `xsrf-token` (von Huawei empfohlen), sonst Cookie XSRF-TOKEN (ältere
        Server) [H26 3.2.2.1]. Falsche Zugangsdaten: failCode 20400 [H26 3.2.2.1], teils auch HTTP 200
        ohne JSON [IO][PY]. Höchstens 5 Logins in 10 Minuten [H26 3.2.2.1] (Drossel).
        """
        if not self._benutzer or not self._passwort:
            raise AnmeldungFehlgeschlagen("Zugangsdaten für die Huawei-Schnittstelle fehlen", schnittstelle="login")
        try:
            async with self.drossel.aufruf("login"):
                antwort = await self._post("login", {"userName": self._benutzer, "systemCode": self._passwort}, None)
                self._auswerten("login", antwort)
                token = self._token_aus(antwort)
        except KontingentErschoepft as voll:
            raise AbrufLimitErreicht(f"Huawei login: Abrufgrenze erreicht, frei in {voll.rest:.0f} s",
                                     schnittstelle="login") from None
        except Gesperrt as sperre:
            fehler = self._anmeldefehler or AnmeldungFehlgeschlagen("Login gesperrt", schnittstelle="login")
            raise type(fehler)(f"{fehler} (Login gesperrt, neuer Versuch in {sperre.rest:.0f} s)",
                               fehler.fail_code, "login") from None
        except (AnmeldungFehlgeschlagen, AbrufLimitErreicht) as fehler:
            self._anmeldefehler = fehler
            if isinstance(fehler, AbrufLimitErreicht):
                self.drossel.sperren("login", self._sperrdauer("login", fehler))
            else:
                self.drossel.sperren("login", self.sperre_nach_anmeldefehler)
            raise
        self._anmeldefehler = None
        self._ablehnungen.pop("login", None)
        self._token = token
        self._token_benutzt = self.drossel.uhr()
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

    def _sperrdauer(self, schnittstelle: str, fehler: AbrufLimitErreicht) -> float:
        """Sperre nach einer Ablehnung wegen Abrufgrenze: bei jeder Ablehnung in Folge doppelt so lang."""
        if fehler.fail_code == TAGESGRENZE:
            return self.sperre_nach_tagesgrenze
        folge = self._ablehnungen[schnittstelle] = self._ablehnungen.get(schnittstelle, 0) + 1
        return min(self.sperre_nach_limit * 2 ** min(folge - 1, 16),
                   max(self.sperre_nach_limit, self.sperre_nach_tagesgrenze))

    async def schliessen(self) -> None:
        """Abmelden (POST /thirdData/logout {"xsrfToken"} [H26 3.2.2.2], höchstens 5 in 10 Minuten:
        ist das Kontingent erschöpft, läuft das Token eben nach 30 Minuten ab) und Verbindungen
        schließen. Fehler beim Abmelden werden ignoriert."""
        if self._token:
            try:
                async with self.drossel.aufruf("logout", hoechstens_warten=0):
                    await self._http.post(self._url("logout"), json={"xsrfToken": self._token},
                                          headers={"XSRF-TOKEN": self._token}, timeout=5.0)
            except Exception as fehler:   # Abmelden ist nur höflich, darf das Beenden nie stören
                log.debug("Huawei-Abmeldung fehlgeschlagen: %r", fehler)
            self._token = None
        if self._eigener_http:
            await self._http.aclose()

    # --- Allgemeine Anfrage ------------------------------------------------------

    async def anfrage(self, schnittstelle: str, nutzdaten: dict[str, Any], *, zaehler: str | None = None,
                      hoechstens_warten: float | None = None) -> Any:
        """POST an die Schnittstelle (Pfad siehe _url) über die Drossel; liefert das Feld "data".

        zaehler:           Schlüssel in der Drossel (Standard: die Schnittstelle), z. B. "getDevRealKpi:38".
        hoechstens_warten: Sekunden, die der Aufruf auf einen freien Platz warten darf (Standard: Drossel).
        """
        schluessel = zaehler or schnittstelle
        for versuch in (1, 2):
            if self._token is not None and self.drossel.uhr() - self._token_benutzt > TOKEN_ERNEUERN_NACH:
                log.info("Huawei-Token länger nicht benutzt, neue Anmeldung")
                self._token = None
            if self._token is None:
                await self._anmelden(None)
            token = self._token
            try:
                async with self.drossel.aufruf(schluessel, hoechstens_warten=hoechstens_warten):
                    antwort = await self._post(schnittstelle, nutzdaten, token)
                    try:
                        daten = self._auswerten(schnittstelle, antwort)
                    except NichtAngemeldet:
                        if versuch == 2:
                            raise
                        log.info("Huawei %s: Token abgelaufen (305), neue Anmeldung", schnittstelle)
                    except AbrufLimitErreicht as fehler:
                        self.drossel.sperren(schluessel, self._sperrdauer(Drossel.schnittstelle(schluessel), fehler))
                        raise
                    else:
                        self._token_benutzt = self.drossel.uhr()
                        self._ablehnungen.pop(Drossel.schnittstelle(schluessel), None)
                        return daten
            except KontingentErschoepft as voll:
                raise AbrufLimitErreicht(f"Huawei {schnittstelle}: Abrufgrenze erreicht, frei in {voll.rest:.0f} s",
                                         schnittstelle=schnittstelle) from None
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
        if schnittstelle == VERLAUF:
            return f"{self.basis_url}{VERLAUF_PFAD}"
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
        if antwort.status_code == 429:   # [H26 8.21]
            raise AbrufLimitErreicht(f"Huawei {schnittstelle}: zu viele Anfragen (HTTP 429)", SYSTEM_UEBERLASTET,
                                     schnittstelle)
        if antwort.status_code == 403 and "quotaControl" in antwort.text:   # [IO]
            raise AbrufLimitErreicht(f"Huawei {schnittstelle}: Server-Kontingent erschöpft (HTTP 403)",
                                     schnittstelle=schnittstelle)
        if antwort.status_code >= 400:
            raise HuaweiFehler(f"Huawei {schnittstelle}: HTTP {antwort.status_code}", schnittstelle=schnittstelle)
        try:
            koerper = antwort.json()
        except ValueError:
            koerper = None
        if not isinstance(koerper, dict) or not ({"failCode", "success"} & koerper.keys()):
            # z. B. HTML einer Wartungsseite oder {"exceptionId", ...} bei ungültigen Parametern [H26 5.2]
            if schnittstelle == "login":
                raise AnmeldungFehlgeschlagen("Login abgelehnt (leere Antwort): Benutzer/Passwort prüfen",
                                              schnittstelle="login")
            raise HuaweiFehler(f"Huawei {schnittstelle}: Antwort ohne failCode", schnittstelle=schnittstelle)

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
        if code in ABRUFGRENZE:
            raise AbrufLimitErreicht(nachricht, code, schnittstelle)
        if code == NICHT_ANGEMELDET:
            if schnittstelle == "login":
                raise AnmeldungFehlgeschlagen(nachricht, code, schnittstelle)
            raise NichtAngemeldet(nachricht, code, schnittstelle)
        if schnittstelle == "login" or code in ANMELDEFEHLER:
            raise AnmeldungFehlgeschlagen(nachricht, code, schnittstelle)
        if code == KEINE_BERECHTIGUNG or code in FREIGABE_FEHLT:
            raise KeineBerechtigung(nachricht, code, schnittstelle)
        raise HuaweiFehler(nachricht, code, schnittstelle)

    # --- Schnittstellen ----------------------------------------------------------

    async def stations(self, page_no: int = 1) -> dict[str, Any]:
        """Anlagenliste, eine Seite mit höchstens 100 Anlagen: POST /thirdData/stations {"pageNo"}
        [H26 5.1.1.1] (eine Seitengröße gibt es nicht mehr).

        data: {"list", "pageCount", "pageNo", "pageSize", "total"}. Je Anlage: plantCode (z. B.
        "NE=35436844", die ID für alle weiteren Abfragen), plantName, plantAddress (auch null),
        longitude, latitude (Double, auch null), capacity (kWp), contactPerson, contactMethod,
        gridConnectionDate (mit Zeitzone, z. B. "2023-03-31T09:56:55+01:00") [H26 5.1.1.1].
        """
        daten = await self.anfrage("stations", {"pageNo": page_no})
        return daten or {}

    async def alle_stations(self) -> list[dict[str, Any]]:
        """Alle Seiten der Anlagenliste (je Seite ein Aufruf)."""
        anlagen: list[dict[str, Any]] = []
        seite = 1
        while True:
            daten = await self.stations(seite)
            anlagen += daten.get("list") or []
            if seite >= int(daten.get("pageCount") or 1):
                return anlagen
            seite += 1

    async def station_real_kpi(self, codes: str | Iterable[str]) -> list[dict[str, Any]]:
        """Echtzeit-Anlagenwerte: POST /thirdData/getStationRealKpi {"stationCodes"} [H26 5.1.2.1].

        Je Anlage {"stationCode", "dataItemMap"} mit day_power, month_power, total_power (kWh),
        day_on_grid_energy, day_use_energy (kWh), day_income, total_income, real_health_state
        (1 = getrennt, 2 = Störung, 3 = in Ordnung). Keine aktuelle Leistung!
        """
        return await self.anfrage("getStationRealKpi",
                                  {"stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen")}) or []

    async def kpi_station_hour(self, codes: str | Iterable[str], collect_time: int | datetime) -> list[dict[str, Any]]:
        """Stundenwerte des Tages, in dem collect_time liegt: POST /thirdData/getKpiStationHour
        {"stationCodes", "collectTime" (ms)} [H26 5.1.4.1].

        Je Stunde {"stationCode", "collectTime", "dataItemMap"} mit radiation_intensity, theory_power,
        inverter_power, ongrid_power (Einspeisung), power_profit, chargeCap, dischargeCap,
        selfProvide, PVYield, inverterYield (kWh). Kein Verbrauch und kein Netzbezug je Stunde.
        """
        return await self._anlagenwerte("getKpiStationHour", codes, collect_time)

    async def kpi_station_day(self, codes: str | Iterable[str], collect_time: int | datetime) -> list[dict[str, Any]]:
        """Tageswerte aller Tage des Monats, in dem collect_time liegt: POST /thirdData/getKpiStationDay
        {"stationCodes", "collectTime"} [H26 5.1.4.2].

        Je Tag {"stationCode", "collectTime" (Tagesbeginn in der Zeitzone der Anlage, ms), "dataItemMap"}
        mit (kWh) inverter_power (mehrdeutig, Huawei rät zu PVYield bzw. inverterYield), ongrid_power
        (Einspeisung), use_power (Verbrauch), buyPower (Netzbezug), chargeCap, dischargeCap,
        selfUsePower, selfProvide, PVYield, inverterYield, dazu power_profit u. a. Mehrere Anlagen in
        einem Aufruf rechnet Huawei in der Zeitzone einer davon [H26 5.1.4.2].
        """
        return await self._anlagenwerte("getKpiStationDay", codes, collect_time)

    async def kpi_station_month(self, codes: str | Iterable[str], collect_time: int | datetime) -> list[dict[str, Any]]:
        """Monatswerte des Jahres, in dem collect_time liegt: POST /thirdData/getKpiStationMonth
        {"stationCodes", "collectTime"} [H26 5.1.4.3]."""
        return await self._anlagenwerte("getKpiStationMonth", codes, collect_time)

    async def _anlagenwerte(self, schnittstelle: str, codes: str | Iterable[str],
                            collect_time: int | datetime) -> list[dict[str, Any]]:
        nutzdaten = {"stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen"), "collectTime": _ms(collect_time)}
        return await self.anfrage(schnittstelle, nutzdaten) or []

    async def dev_list(self, codes: str | Iterable[str]) -> list[dict[str, Any]]:
        """Geräteliste: POST /thirdData/getDevList {"stationCodes"} [H26 5.1.1.2].

        Je Gerät: id (Long, auch negativ; für getDevRealKpi), devDn (z. B. "NE=45112560"; für den
        Verlauf), devName, stationCode, esnCode, devTypeId, model (Modell, nur bei den beschriebenen
        Typen), softwareVersion, optimizerNumber, invType (nur Wechselrichter), longitude, latitude.
        Nicht abfragbare Typen (z. B. Ladestation 45577) kommen trotzdem vor [H26 8.10].
        """
        return await self.anfrage("getDevList", {"stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen")}) or []

    async def dev_real_kpi(self, dev_ids: str | int | Iterable[str | int], dev_type_id: int, *,
                           hoechstens_warten: float | None = None) -> list[dict[str, Any]]:
        """Echtzeitwerte gleichartiger Geräte: POST /thirdData/getDevRealKpi {"devIds", "devTypeId"}
        [H26 5.1.2.2], höchstens 100 Geräte eines Typs. Je Gerät {"devId", "sn", "dataItemMap"};
        "N/A" heißt ungültig. Felder je Gerätetyp siehe datenquelle.py. Huawei aktualisiert die Werte
        alle 5 Minuten; die Drossel zählt je Gerätetyp."""
        typ = int(dev_type_id)
        nutzdaten = {"devIds": _kommaliste(dev_ids, MAX_GERAETE, "Geräte"), "devTypeId": typ}
        return await self.anfrage("getDevRealKpi", nutzdaten, zaehler=f"getDevRealKpi:{typ}",
                                  hoechstens_warten=hoechstens_warten) or []

    async def dev_history(self, dev_dn: str, dev_type_id: int, begin: int | datetime, end: int | datetime, *,
                          hoechstens_warten: float | None = None) -> list[dict[str, Any]]:
        """5-Minuten-Werte eines Geräts: POST /rest/openapi/pvms/nbi/v1/device/history
        {"devDn", "devTypeId", "startTime", "endTime" (ms)} [H26 5.1.2.3]. Ersetzt getDevHistoryKpi,
        von dem Huawei abrät [H26 Änderungsverlauf 25.3.0].

        Höchstens ein Gerät und 24 Stunden je Aufruf. data: Liste {"devDn", "collectTime" (ms),
        "dataItems"}; Felder und Einheiten wie bei getDevRealKpi. ANNAHME: Das Token gilt hier wie bei
        /thirdData im Header XSRF-TOKEN (die Doku zeigt den Header nur an /thirdData-Beispielen; die
        Schnittstelle gehört aber zu den Basis-Schnittstellen des API-Kontos [H26 3, 5.1]).
        """
        if not str(dev_dn or "").strip():
            raise ValueError("devDn fehlt (aus getDevList)")
        von, bis = _ms(begin), _ms(end)
        if bis <= von:
            raise ValueError("Ende muss nach dem Beginn liegen")
        if bis - von > VERLAUF_HOECHSTENS.total_seconds() * 1000:
            raise ValueError("höchstens 24 Stunden je Anfrage (Huawei-Grenze)")
        nutzdaten = {"devDn": str(dev_dn).strip(), "devTypeId": int(dev_type_id), "startTime": von, "endTime": bis}
        return await self.anfrage(VERLAUF, nutzdaten, hoechstens_warten=hoechstens_warten) or []

    async def alarm_list(self, codes: str | Iterable[str], begin: int | datetime, end: int | datetime,
                         sprache: str = "de_DE") -> list[dict[str, Any]]:
        """Aktive Alarme: POST /thirdData/getAlarmList {"stationCodes", "beginTime", "endTime",
        "language"} [H26 5.1.3.1]; nur aktive Alarme, keine vergangenen [H26 8.6].

        Je Alarm: stationCode, stationName, alarmId, alarmName, alarmCause, alarmType, causeId,
        repairSuggestion, devName, devTypeId, esnCode, lev (1 kritisch, 2 schwer, 3 leicht,
        4 Warnung), status (1 = aktiv), raiseTime (ms) [H26 5.1.3.1].
        """
        nutzdaten = {
            "stationCodes": _kommaliste(codes, MAX_ANLAGEN, "Anlagen"),
            "beginTime": _ms(begin),
            "endTime": _ms(end),
            "language": sprache,
        }
        return await self.anfrage("getAlarmList", nutzdaten) or []
