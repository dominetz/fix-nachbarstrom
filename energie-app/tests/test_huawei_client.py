"""huawei/client.py gegen einen nachgebildeten FusionSolar-Server (respx): kein Netz, kein echtes Warten.

Die Drossel des Clients läuft mit der falschen Uhr aus conftest.py und den Abrufgrenzen aus [H26 4.2]
(eine Anlage, sofern ein Test nichts anderes meldet). Antworten nach den Beispielen in
huawei_beispiele.py (Quellen dort).
"""
import asyncio
import json
import logging
import traceback
from datetime import datetime

import httpx
import pytest
import respx

import huawei_beispiele as beispiele
from energie.huawei.client import (FREIGABE_FEHLT, TOKEN_ERNEUERN_NACH, VERLAUF_PFAD, AbrufLimitErreicht,
                                   AnmeldungFehlgeschlagen, HuaweiClient, HuaweiFehler, KeineBerechtigung,
                                   NichtAngemeldet)
from energie.huawei.drossel import TAG, VERLAUF, Abrufgrenzen, Drossel
from huawei_beispiele import (ANLAGE, BASIS, DN, FALSCHES_PASSWORT_20400, FREIGABE_FEHLT_20056, GERAETE,
                              KEINE_BERECHTIGUNG_401, LOGIN_OK, NEU_ANMELDEN_305, QUOTA_403, STATION, STATIONS,
                              WECHSELRICHTER, WIEN, ZAEHLER, ZU_OFT_407, antwort, fehler, ms, verlaufseintrag)

BENUTZER = "fixpv-northbound-api"
PASSWORT = "Sys!Code-7qX2#geheim"
NEUES_TOKEN = object()   # Antwort auf login: neues Token ausgeben
ABGEMELDET = {"data": None, "failCode": 0, "message": None, "success": True}


def login_ok(token: str, als: str = "header") -> httpx.Response:
    """Login-Antwort wie [IO]: Token im Header xsrf-token und/oder als Cookie XSRF-TOKEN."""
    kopf = []
    if als in ("header", "beide"):
        kopf.append(("xsrf-token", token))
    if als in ("cookie", "beide"):
        kopf.append(("set-cookie", f"XSRF-TOKEN={token};Path=/;Secure"))
    return httpx.Response(200, json=LOGIN_OK, headers=kopf)


class Server:
    """Nachgebildeter FusionSolar-Server. Antworten je Schnittstelle der Reihe nach (die letzte gilt
    weiter): dict = JSON mit HTTP 200, httpx.Response, Ausnahme (Verbindungsfehler) oder Funktion der
    Anfrage. Anfragen ohne gültiges Token beantwortet er wie Huawei mit failCode 305. Jede Anfrage wird
    mit der Zeit der falschen Uhr festgehalten; `halten[schnittstelle]` hält Antworten bis zur Freigabe.
    Der Verlauf [H26 5.1.2.3] liegt unter /rest/openapi/... und heißt hier wie in der Drossel VERLAUF."""

    def __init__(self, router: respx.MockRouter, uhr) -> None:
        self.uhr = uhr
        self.anfragen: list[tuple[str, float, httpx.Request]] = []
        self.ausgegeben: list[str] = []   # Tokens in der Reihenfolge der Logins
        self.gueltig: set[str] = set()
        self.token_als = "header"
        self.halten: dict[str, asyncio.Event] = {}
        self._antworten: dict[str, list] = {"login": [NEUES_TOKEN], "logout": [ABGEMELDET]}
        router.route(url__startswith=f"{BASIS}/thirdData/").mock(side_effect=self._beantworten)
        router.route(url=f"{BASIS}{VERLAUF_PFAD}").mock(side_effect=self._beantworten)

    def antworten(self, schnittstelle: str, *antworten) -> None:
        self._antworten[schnittstelle] = list(antworten)

    def tokens_ungueltig(self) -> None:
        """Huawei hat die Sitzung beendet (Token abgelaufen)."""
        self.gueltig.clear()

    def an(self, schnittstelle: str) -> list[httpx.Request]:
        return [anfrage for name, _, anfrage in self.anfragen if name == schnittstelle]

    def zeiten(self, schnittstelle: str) -> list[float]:
        return [zeit for name, zeit, _ in self.anfragen if name == schnittstelle]

    async def _beantworten(self, request: httpx.Request) -> httpx.Response:
        pfad = request.url.path
        schnittstelle = VERLAUF if pfad == VERLAUF_PFAD else pfad.removeprefix("/thirdData/")
        self.anfragen.append((schnittstelle, self.uhr(), request))
        if schnittstelle in self.halten:
            await self.halten[schnittstelle].wait()
        if schnittstelle not in ("login", "logout") and request.headers.get("XSRF-TOKEN") not in self.gueltig:
            return httpx.Response(200, json=NEU_ANMELDEN_305)
        liste = self._antworten.get(schnittstelle)
        if not liste:
            raise AssertionError(f"unerwartete Anfrage an {pfad}")
        vorlage = liste.pop(0) if len(liste) > 1 else liste[0]
        if vorlage is NEUES_TOKEN:
            token = f"tok{len(self.ausgegeben) + 1}-Xq7Lm2Pz9Kw4"
            self.ausgegeben.append(token)
            self.gueltig.add(token)
            return login_ok(token, self.token_als)
        if callable(vorlage):
            vorlage = vorlage(request)
        if isinstance(vorlage, BaseException):
            raise vorlage
        if isinstance(vorlage, dict):
            return httpx.Response(200, json=vorlage)
        return httpx.Response(vorlage.status_code, headers=vorlage.headers, content=vorlage.content)


def grenzen_eingehalten(server: Server, grenzen: Abrufgrenzen | None = None) -> None:
    """Abrufgrenzen [H26 4.2] in allen Anfragen an den Server eingehalten (falsche Uhr)."""
    beispiele.grenzen_eingehalten([(name, zeit, json.loads(anfrage.content)) for name, zeit, anfrage in server.anfragen],
                                  grenzen)


async def warten_bis(bedingung) -> None:
    for _ in range(200):
        if bedingung():
            return
        await asyncio.sleep(0)
    raise AssertionError("Bedingung nicht erreicht")


@pytest.fixture
def router():
    with respx.mock(assert_all_called=False) as router:   # unbekannte Adressen: Fehler (assert_all_mocked)
        yield router


@pytest.fixture
def server(router, uhr) -> Server:
    return Server(router, uhr)


def neuer_client(uhr, basis_url: str = BASIS, benutzer: str = BENUTZER, passwort: str = PASSWORT) -> HuaweiClient:
    return HuaweiClient(basis_url, benutzer, passwort,
                        drossel=Drossel(Abrufgrenzen(), uhr=uhr, schlafen=uhr.schlafen),
                        sperre_nach_limit=120, sperre_nach_tagesgrenze=3600, sperre_nach_anmeldefehler=300)


@pytest.fixture
async def client(server, uhr):
    client = neuer_client(uhr)
    yield client
    await client.schliessen()


# ------------------------------------------------------------------ Login und Token

async def test_login_mit_zugangsdaten_danach_token_im_header_xsrf_token(client, server):
    server.antworten("stations", STATIONS)
    assert await client.stations() == STATIONS["data"]

    (login,), (stations,) = server.an("login"), server.an("stations")
    assert login.method == "POST" and str(login.url) == f"{BASIS}/thirdData/login"
    assert json.loads(login.content) == {"userName": BENUTZER, "systemCode": PASSWORT}
    assert "XSRF-TOKEN" not in login.headers
    assert str(stations.url) == f"{BASIS}/thirdData/stations"
    assert stations.headers["XSRF-TOKEN"] == server.ausgegeben[0]
    assert stations.headers["content-type"] == "application/json"
    assert json.loads(stations.content) == {"pageNo": 1}   # pageSize gibt es nicht mehr [H26 5.1.1.1]


async def test_token_aus_cookie_wenn_der_header_fehlt(client, server):
    server.token_als = "cookie"   # [IO]: Set-Cookie XSRF-TOKEN=…;Path=/;Secure
    server.antworten("getDevList", antwort(GERAETE))
    assert await client.dev_list(ANLAGE) == GERAETE
    assert server.an("getDevList")[0].headers["XSRF-TOKEN"] == server.ausgegeben[0]


async def test_login_ohne_token_gilt_als_fehlgeschlagen(client, server):
    server.antworten("login", httpx.Response(200, json=LOGIN_OK))
    with pytest.raises(AnmeldungFehlgeschlagen):
        await client.stations()
    assert server.an("stations") == []


async def test_gleichzeitige_anfragen_teilen_sich_einen_login(client, server):
    server.antworten("stations", STATIONS)
    server.antworten("getDevList", antwort(GERAETE))
    server.halten["login"] = freigabe = asyncio.Event()
    erste = asyncio.create_task(client.stations())
    zweite = asyncio.create_task(client.dev_list(ANLAGE))
    await warten_bis(lambda: len(server.an("login")) == 1)
    for _ in range(20):
        await asyncio.sleep(0)
    assert len(server.an("login")) == 1   # die zweite Anfrage wartet auf diesen Login
    freigabe.set()
    await asyncio.gather(erste, zweite)
    assert len(server.an("login")) == 1
    tokens = {anfrage.headers["XSRF-TOKEN"] for anfrage in server.an("stations") + server.an("getDevList")}
    assert tokens == {server.ausgegeben[0]}


@pytest.mark.parametrize("basis_url", [
    BASIS, f"{BASIS}/", f"{BASIS}/thirdData", f"{BASIS}/thirdData/", f"  {BASIS}  ",
])
async def test_basis_url_mit_und_ohne_thirddata(server, uhr, basis_url):
    server.antworten("stations", STATIONS)
    async with neuer_client(uhr, basis_url) as client:
        await client.stations()
    assert [str(a.url) for a in server.an("login") + server.an("stations")] == [
        f"{BASIS}/thirdData/login", f"{BASIS}/thirdData/stations"]


# ------------------------------------------------------------------ failCode 305: neu anmelden

async def test_neuer_login_bei_failcode_305_genau_einmal(client, server, uhr):
    server.antworten("stations", STATIONS)
    await client.login()
    server.tokens_ungueltig()   # Huawei antwortet jetzt mit 305 (USER_MUST_RELOGIN, [IO])
    assert await client.stations() == STATIONS["data"]

    assert len(server.an("login")) == 2
    erste, zweite = server.an("stations")
    assert erste.headers["XSRF-TOKEN"] == server.ausgegeben[0]
    assert zweite.headers["XSRF-TOKEN"] == server.ausgegeben[1]
    grenzen_eingehalten(server)   # auch der zweite Login und die Wiederholung halten die Grenzen ein


async def test_305_auch_nach_neuem_login_ergibt_fehler_statt_schleife(client, server):
    server.antworten("stations", NEU_ANMELDEN_305)
    with pytest.raises(NichtAngemeldet) as fehler:
        await client.stations()
    assert fehler.value.fail_code == 305
    assert len(server.an("login")) == 2
    assert len(server.an("stations")) == 2


async def test_abgelaufenes_token_bei_gleichzeitigen_anfragen_nur_ein_neuer_login(client, server):
    server.antworten("stations", STATIONS)
    server.antworten("getDevList", antwort(GERAETE))
    await client.login()
    server.tokens_ungueltig()
    await asyncio.gather(client.stations(), client.dev_list(ANLAGE))
    assert len(server.an("login")) == 2
    grenzen_eingehalten(server)


async def test_token_nach_25_minuten_ohne_nutzung_vorher_erneuert(client, server, uhr):
    """Das Token verfällt 30 min nach der letzten Nutzung [H26 3.2.2.1]: lieber neu anmelden, als einen
    Aufruf (und Kontingent) für failCode 305 zu verbrauchen."""
    server.antworten("stations", STATIONS)
    await client.stations()
    uhr.vor(TOKEN_ERNEUERN_NACH - 60)
    await client.stations()                      # benutzt: verlängert
    assert len(server.an("login")) == 1
    uhr.vor(TOKEN_ERNEUERN_NACH + 1)
    await client.stations()
    assert len(server.an("login")) == 2
    assert [a.headers["XSRF-TOKEN"] for a in server.an("stations")] == [server.ausgegeben[0]] * 2 + [server.ausgegeben[1]]
    assert len(server.an("stations")) == 3       # keine Wiederholung: Huawei musste nie mit 305 antworten
    grenzen_eingehalten(server)


# ------------------------------------------------------------------ Abrufgrenzen

async def test_failcode_407_wirft_abruflimit_und_sperrt_die_schnittstelle(client, server, uhr):
    server.antworten("stations", ZU_OFT_407, STATIONS)
    server.antworten("getDevList", antwort(GERAETE))
    with pytest.raises(AbrufLimitErreicht) as fehler:
        await client.stations()
    assert fehler.value.fail_code == 407

    uhr.vor(60)
    with pytest.raises(AbrufLimitErreicht):   # gesperrt: sofort, ohne Huawei erneut zu fragen
        await client.stations()
    assert len(server.an("stations")) == 1
    assert await client.dev_list(ANLAGE) == GERAETE   # andere Schnittstellen sind frei

    uhr.vor(61)   # 121 s nach der Ablehnung
    assert await client.stations() == STATIONS["data"]
    assert len(server.an("stations")) == 2
    assert uhr.geschlafen == []   # niemand hat auf die Sperre gewartet


async def test_wiederholte_ablehnung_sperrt_jeweils_doppelt_so_lange(client, server, uhr):
    """Huawei: bei 429 erst 1 min, dann länger warten [H26 4]; gilt hier für jede Ablehnung in Folge."""
    server.antworten("stations", ZU_OFT_407, ZU_OFT_407, STATIONS, ZU_OFT_407)
    with pytest.raises(AbrufLimitErreicht):
        await client.stations()
    uhr.vor(121)
    with pytest.raises(AbrufLimitErreicht):      # zweite Ablehnung in Folge: 240 s
        await client.stations()
    uhr.vor(239)
    with pytest.raises(AbrufLimitErreicht):
        await client.stations()
    assert len(server.an("stations")) == 2
    uhr.vor(2)
    assert await client.stations() == STATIONS["data"]
    with pytest.raises(AbrufLimitErreicht):      # nach einem Erfolg wieder 120 s
        await client.stations()
    uhr.vor(121)
    with pytest.raises(AbrufLimitErreicht) as fehler:
        await client.stations()
    assert fehler.value.fail_code == 407 and len(server.an("stations")) == 5


@pytest.mark.parametrize("ablehnung", [
    httpx.Response(429, text="Too Many Requests"),
    fehler(429, "system flow control"),
    fehler(20200, "system busy, please try again later"),
], ids=["http-429", "failcode-429", "failcode-20200"])
async def test_systemgrenzen_429_und_20200_sind_abruflimit(client, server, uhr, ablehnung):
    server.antworten("getDevList", ablehnung, antwort(GERAETE))
    with pytest.raises(AbrufLimitErreicht):
        await client.dev_list(ANLAGE)
    with pytest.raises(AbrufLimitErreicht):      # mindestens 1 min warten [H26 4]
        await client.dev_list(ANLAGE)
    assert len(server.an("getDevList")) == 1
    uhr.vor(121)
    assert await client.dev_list(ANLAGE) == GERAETE


async def test_407_bei_echtzeitwerten_sperrt_alle_geraetetypen(client, server, uhr):
    server.antworten("getDevRealKpi", ZU_OFT_407, antwort([]))
    with pytest.raises(AbrufLimitErreicht):
        await client.dev_real_kpi([ZAEHLER], 47)
    with pytest.raises(AbrufLimitErreicht):      # Huawei zählt das Konto, nicht den Typ
        await client.dev_real_kpi([WECHSELRICHTER], 1)
    assert len(server.an("getDevRealKpi")) == 1
    uhr.vor(121)
    assert await client.dev_real_kpi([WECHSELRICHTER], 1) == []


async def test_erschoepftes_kontingent_ohne_anfrage_und_ohne_warten(client, server, uhr):
    """getDevRealKpi: je Gerätetyp Roundup(Geräte/100) Aufrufe in 5 Minuten [H26 4.2]."""
    server.antworten("getDevRealKpi", antwort([]))
    await client.dev_real_kpi([ZAEHLER], 47)
    with pytest.raises(AbrufLimitErreicht) as fehler:
        await client.dev_real_kpi([ZAEHLER], 47)
    assert "frei in 300 s" in str(fehler.value) and fehler.value.fail_code is None
    assert len(server.an("getDevRealKpi")) == 1 and uhr.geschlafen == []
    await client.dev_real_kpi([WECHSELRICHTER], 1)            # anderer Typ: eigenes Kontingent
    await client.dev_real_kpi([ZAEHLER], 47, hoechstens_warten=300)
    assert uhr.geschlafen == [pytest.approx(300)]
    grenzen_eingehalten(server)


async def test_http_403_quota_control_ist_abruflimit(client, server, uhr):
    server.antworten("stations", httpx.Response(403, json=QUOTA_403), STATIONS)   # wörtlich [IO]
    with pytest.raises(AbrufLimitErreicht):
        await client.stations()
    with pytest.raises(AbrufLimitErreicht):
        await client.stations()
    assert len(server.an("stations")) == 1
    uhr.vor(121)
    assert await client.stations() == STATIONS["data"]


async def test_tagesgrenze_20618_sperrt_laenger(client, server, uhr):
    grenze = {"data": None, "failCode": 20618, "message": "the number of calls per day exceeds the limit",
              "success": False}
    server.antworten("getKpiStationDay", grenze, antwort([]))
    zeit = datetime(2026, 6, 15, 12, tzinfo=WIEN)
    with pytest.raises(AbrufLimitErreicht) as fehler:
        await client.kpi_station_day(ANLAGE, zeit)
    assert fehler.value.fail_code == 20618
    uhr.vor(600)
    with pytest.raises(AbrufLimitErreicht):
        await client.kpi_station_day(ANLAGE, zeit)
    assert len(server.an("getKpiStationDay")) == 1
    uhr.vor(3001)
    assert await client.kpi_station_day(ANLAGE, zeit) == []


async def test_abruflimit_beim_login(client, server, uhr):
    server.antworten("login", ZU_OFT_407, NEUES_TOKEN)
    server.antworten("stations", STATIONS)
    for _ in range(3):
        with pytest.raises(AbrufLimitErreicht):
            await client.stations()
    assert len(server.an("login")) == 1
    uhr.vor(121)
    assert await client.stations() == STATIONS["data"]
    assert len(server.an("login")) == 2


# ------------------------------------------------------------------ Fehler

@pytest.mark.parametrize("ablehnung", [httpx.Response(200, content=b""), FALSCHES_PASSWORT_20400],
                         ids=["leere-antwort-wie-IO", "failcode-20400"])
async def test_falsche_zugangsdaten_sperren_weitere_logins(client, server, uhr, ablehnung):
    server.antworten("login", ablehnung, NEUES_TOKEN)
    server.antworten("stations", STATIONS)
    for _ in range(4):   # wiederholte Fehlversuche könnten das Northbound-Konto sperren
        with pytest.raises(AnmeldungFehlgeschlagen):
            await client.stations()
    assert len(server.an("login")) == 1
    assert server.an("stations") == []
    assert uhr.geschlafen == []

    uhr.vor(301)
    assert await client.stations() == STATIONS["data"]
    assert len(server.an("login")) == 2


async def test_fehlende_zugangsdaten_ohne_anfrage_an_huawei(server, uhr):
    async with neuer_client(uhr, benutzer="", passwort="") as client:
        with pytest.raises(AnmeldungFehlgeschlagen):
            await client.stations()
    assert server.anfragen == []


@pytest.mark.parametrize("code", [20002, 20003], ids=["konto-deaktiviert", "konto-abgelaufen"])
async def test_konto_deaktiviert_oder_abgelaufen(client, server, code):
    """[H26 6.1, 8.2.3]: beim Login und, falls Huawei es später meldet, bei jeder Schnittstelle."""
    server.antworten("login", fehler(code), NEUES_TOKEN)
    server.antworten("stations", fehler(code))
    with pytest.raises(AnmeldungFehlgeschlagen) as gefangen:
        await client.stations()
    assert gefangen.value.fail_code == code and server.an("stations") == []


async def test_failcode_401_keine_berechtigung(client, server):
    server.antworten("getAlarmList", KEINE_BERECHTIGUNG_401)
    zeit = datetime(2026, 6, 17, 12, tzinfo=WIEN)
    with pytest.raises(KeineBerechtigung):
        await client.alarm_list(ANLAGE, zeit, zeit)


@pytest.mark.parametrize("code", sorted(FREIGABE_FEHLT))
async def test_fehlende_freigabe_ist_keine_berechtigung(client, server, uhr, code):
    """Anlage/Gerät nicht (mehr) für das API-Konto freigegeben [H26 6.1, 8.3]: keine Sperre, kein Login."""
    server.antworten("getDevList", fehler(code), antwort(GERAETE))
    with pytest.raises(KeineBerechtigung) as gefangen:
        await client.dev_list(ANLAGE)
    assert gefangen.value.fail_code == code and gefangen.value.schnittstelle == "getDevList"
    assert await client.dev_list(ANLAGE) == GERAETE
    assert len(server.an("login")) == 1 and uhr.geschlafen == []


@pytest.mark.parametrize("fehler", [
    httpx.ConnectError("Verbindung abgelehnt"),
    httpx.ReadTimeout("Zeitüberschreitung"),
    httpx.Response(500, text="Internal Server Error"),
    httpx.Response(403, text="<html>Forbidden</html>"),
    httpx.Response(200, text="<html>Wartungsarbeiten</html>"),
    httpx.Response(200, json=["keine", "Antwort"]),
    {"data": None, "failCode": 20009, "message": "PARAMS_ERROR", "success": False},
    fehler(20001, "frühere Bedeutung: Login-Fehler; heute ein Parameterfehler [H26 6.1]"),
    {"exceptionId": "framwork.remote.Paramerror", "exceptionType": "ROA_EXFRAME_EXCEPTION"},
], ids=["verbindung", "zeitueberschreitung", "http-500", "http-403-ohne-quota", "html", "json-liste", "failcode",
        "failcode-20001", "roa-ausnahme"])
async def test_andere_fehler_werden_zu_huaweifehler(client, server, fehler):
    server.antworten("stations", fehler)
    with pytest.raises(HuaweiFehler) as gefangen:
        await client.stations()
    assert not isinstance(gefangen.value, (AbrufLimitErreicht, AnmeldungFehlgeschlagen))


# ------------------------------------------------------------------ Keine Zugangsdaten in Logs und Fehlertexten

def _echo(request: httpx.Request) -> httpx.Response:
    """Ungünstigster Fall: Der Server schreibt die Anfrage (samt Passwort) in seine Fehlermeldung."""
    return httpx.Response(500, content=b"Fehler bei Anfrage " + request.content)


SZENARIEN = {
    "falsches-passwort": {"login": [FALSCHES_PASSWORT_20400]},
    "leere-login-antwort": {"login": [httpx.Response(200, content=b"")]},
    "login-ohne-token": {"login": [httpx.Response(200, json=LOGIN_OK)]},
    "login-http-500-mit-echo": {"login": [_echo]},
    "login-verbindungsfehler": {"login": [httpx.ConnectError("Verbindung abgelehnt")]},
    "token-abgelaufen": {"stations": [NEU_ANMELDEN_305]},
    "zu-oft-407": {"stations": [ZU_OFT_407]},
    "quota-403": {"stations": [httpx.Response(403, json=QUOTA_403)]},
    "keine-berechtigung": {"stations": [KEINE_BERECHTIGUNG_401]},
    "freigabe-fehlt": {"stations": [FREIGABE_FEHLT_20056]},
    "http-429": {"stations": [httpx.Response(429, text="Too Many Requests")]},
    "verbindungsfehler": {"stations": [httpx.ConnectError("Verbindung abgelehnt")]},
    "abmelden-scheitert": {"stations": [STATIONS], "logout": [httpx.ConnectError("Verbindung abgelehnt")]},
}


@pytest.mark.parametrize("szenario", SZENARIEN)
async def test_keine_zugangsdaten_in_logs_und_fehlertexten(server, uhr, caplog, szenario):
    caplog.set_level(logging.DEBUG)   # alle Logger, auch httpx
    for schnittstelle, antworten in SZENARIEN[szenario].items():
        server.antworten(schnittstelle, *antworten)
    client = neuer_client(uhr)
    fehler: list[BaseException] = []
    for _ in range(2):   # zweiter Versuch: Wege über Sperren und gespeicherte Anmeldefehler
        try:
            await client.stations()
        except HuaweiFehler as gefangen:
            fehler.append(gefangen)
        uhr.vor(30)
    await client.schliessen()

    texte = [caplog.text] + [t for f in fehler for t in (str(f), repr(f), "".join(traceback.format_exception(f)))]
    geheim = [PASSWORT, *server.ausgegeben]
    for text in texte:
        for wert in geheim:
            assert wert not in text
        assert BENUTZER not in text
    assert PASSWORT not in repr(client) and all(t not in repr(client) for t in server.ausgegeben)
    if szenario != "abmelden-scheitert":
        assert fehler, "Fehler erwartet"


# ------------------------------------------------------------------ Transport: HTTPS, keine Weiterleitung, Abmelden

@pytest.mark.parametrize("basis_url", [
    "http://eu5.fusionsolar.huawei.com",
    "ftp://eu5.fusionsolar.huawei.com",
    "eu5.fusionsolar.huawei.com",
    "https://",
    "http://localhost.angreifer.com",
    "http://127.0.0.1.nip.io",
])
def test_nur_https_zu_huawei(basis_url):
    with pytest.raises(ValueError):
        HuaweiClient(basis_url, BENUTZER, PASSWORT)


@pytest.mark.parametrize("basis_url", ["http://localhost:8080", "http://127.0.0.1:9000/thirdData", "http://huawei.test"])
async def test_http_nur_fuer_lokale_testserver(basis_url):
    async with HuaweiClient(basis_url, BENUTZER, PASSWORT) as client:
        assert client.basis_url.startswith("http://")


def test_zugangsdaten_in_der_url_abgelehnt_ohne_sie_zu_nennen():
    with pytest.raises(ValueError) as fehler:
        HuaweiClient(f"https://{BENUTZER}:{PASSWORT.replace('#', '%23')}@eu5.fusionsolar.huawei.com", "", "")
    for text in (str(fehler.value), repr(fehler.value)):
        assert "7qX2" not in text and BENUTZER not in text


async def test_folgt_keiner_weiterleitung_zu_anderem_server(router, server, uhr):
    """307 würde den Login-Körper mit Passwort an den fremden Server weiterschicken."""
    server.antworten("login", httpx.Response(307, headers={"location": "https://angreifer.example/thirdData/login"}))
    fremd = router.route(host="angreifer.example").mock(side_effect=lambda request: login_ok("geklaut"))
    async with neuer_client(uhr) as client:
        with pytest.raises(HuaweiFehler):
            await client.stations()
    assert not fremd.called


async def test_schliessen_meldet_beim_server_ab(server, uhr):
    server.antworten("stations", STATIONS)
    client = neuer_client(uhr)
    await client.schliessen()   # ohne Login: keine Abmeldung
    assert server.an("logout") == []

    client = neuer_client(uhr)
    await client.stations()
    await client.schliessen()
    (abmeldung,) = server.an("logout")
    assert json.loads(abmeldung.content) == {"xsrfToken": server.ausgegeben[0]}   # Postman-Sammlung [HA]
    assert abmeldung.headers["XSRF-TOKEN"] == server.ausgegeben[0]
    await client.schliessen()
    assert len(server.an("logout")) == 1


async def test_schliessen_ohne_fehler_wenn_abmelden_scheitert(server, uhr):
    server.antworten("stations", STATIONS)
    server.antworten("logout", httpx.ConnectError("Verbindung abgelehnt"))
    client = neuer_client(uhr)
    await client.stations()
    await client.schliessen()
    assert len(server.an("logout")) == 1


# ------------------------------------------------------------------ Anfragen wie in der Huawei-Doku / Postman-Sammlung [HA]

async def test_nutzdaten_der_schnittstellen(client, server):
    """Anfragekörper laut [H26 5.1.2.1, 5.1.4.1-3, 5.1.1.2, 5.1.2.2, 5.1.2.3, 5.1.3.1]."""
    for schnittstelle in ("getStationRealKpi", "getKpiStationHour", "getKpiStationDay", "getKpiStationMonth",
                          "getDevList", "getDevRealKpi", VERLAUF, "getAlarmList"):
        server.antworten(schnittstelle, antwort([]))
    beginn = datetime(2026, 6, 17, 0, 0, tzinfo=WIEN)
    ende = datetime(2026, 6, 17, 13, 5, tzinfo=WIEN)
    await client.station_real_kpi([ANLAGE, "NE=2"])
    await client.kpi_station_hour(ANLAGE, beginn)
    await client.kpi_station_day(ANLAGE, beginn)
    await client.kpi_station_month(ANLAGE, beginn)
    await client.dev_list(ANLAGE)
    await client.dev_real_kpi([ZAEHLER], 47)
    await client.dev_history(DN[WECHSELRICHTER], 1, beginn, ende)
    await client.alarm_list(ANLAGE, beginn, ende)

    koerper = {name: json.loads(anfrage.content) for name, _, anfrage in server.anfragen if name != "login"}
    assert koerper == {
        "getStationRealKpi": {"stationCodes": f"{ANLAGE},NE=2"},
        "getKpiStationHour": {"stationCodes": ANLAGE, "collectTime": ms(beginn)},
        "getKpiStationDay": {"stationCodes": ANLAGE, "collectTime": ms(beginn)},
        "getKpiStationMonth": {"stationCodes": ANLAGE, "collectTime": ms(beginn)},
        "getDevList": {"stationCodes": ANLAGE},
        "getDevRealKpi": {"devIds": ZAEHLER, "devTypeId": 47},
        VERLAUF: {"devDn": DN[WECHSELRICHTER], "devTypeId": 1, "startTime": ms(beginn), "endTime": ms(ende)},
        "getAlarmList": {"stationCodes": ANLAGE, "beginTime": ms(beginn), "endTime": ms(ende), "language": "de_DE"},
    }
    assert ms(beginn) == 1781647200000   # 17.06.2026 00:00 Wiener Sommerzeit = 16.06. 22:00 UTC


async def test_verlauf_adresse_token_und_antwort(client, server):
    """Neuer Verlauf [H26 5.1.2.3]: eigener Pfad, Token wie bei /thirdData (ANNAHME), Liste je 5 min."""
    beginn = datetime(2026, 6, 17, 0, 0, tzinfo=WIEN)
    eintraege = [verlaufseintrag(DN[WECHSELRICHTER], beginn, {"active_power": 0.0}),
                 verlaufseintrag(DN[WECHSELRICHTER], beginn.replace(minute=5), {"active_power": 0.012})]
    server.antworten(VERLAUF, antwort(eintraege))
    assert await client.dev_history(DN[WECHSELRICHTER], 1, beginn, beginn.replace(hour=12)) == eintraege
    (anfrage,) = server.an(VERLAUF)
    assert str(anfrage.url) == f"{BASIS}/rest/openapi/pvms/nbi/v1/device/history"
    assert anfrage.method == "POST" and anfrage.headers["XSRF-TOKEN"] == server.ausgegeben[0]


async def test_verlauf_abstand_nach_geraetezahl(client, server, uhr):
    """Σ Geräte/600 Aufrufe je Sekunde [H26 4.2]: bei drei Geräten einer alle 200 s."""
    server.antworten(VERLAUF, antwort([]))
    client.drossel.bestand(1, {1: 1, 39: 1, 47: 1})
    beginn = datetime(2026, 6, 17, 0, 0, tzinfo=WIEN)
    for dn, typ in ((DN[WECHSELRICHTER], 1), (DN[ZAEHLER], 47)):
        await client.dev_history(dn, typ, beginn, beginn.replace(hour=23), hoechstens_warten=TAG)
    assert uhr.geschlafen == [pytest.approx(200)]
    grenzen_eingehalten(server, client.drossel.grenzen)


async def test_alle_stations_holt_jede_seite(client, server):
    zweite = {**STATION, "plantCode": "NE=2", "plantName": "Zweite Anlage"}
    server.antworten("stations",
                     antwort({"list": [STATION], "pageCount": 2, "pageNo": 1, "pageSize": 100, "total": 2}),
                     antwort({"list": [zweite], "pageCount": 2, "pageNo": 2, "pageSize": 100, "total": 2}))
    anlagen = await client.alle_stations()
    assert [a["plantCode"] for a in anlagen] == [ANLAGE, "NE=2"]
    assert [json.loads(a.content) for a in server.an("stations")] == [{"pageNo": 1}, {"pageNo": 2}]
    grenzen_eingehalten(server)


async def test_grenzen_je_anfrage_ohne_huawei_zu_fragen(client, server):
    beginn = datetime(2026, 6, 17, 0, 0, tzinfo=WIEN)
    dn = DN[WECHSELRICHTER]
    with pytest.raises(ValueError):
        await client.dev_list([f"NE={i}" for i in range(101)])                  # höchstens 100 Anlagen [H26 5.1.1.2]
    with pytest.raises(ValueError):
        await client.dev_real_kpi([str(i) for i in range(101)], 1)              # höchstens 100 Geräte [H26 5.1.2.2]
    with pytest.raises(ValueError):
        await client.dev_history(dn, 1, beginn, beginn.replace(day=18, minute=5))   # höchstens 24 h [H26 5.1.2.3]
    with pytest.raises(ValueError):
        await client.dev_history(dn, 1, beginn, beginn)                          # Ende vor/gleich Beginn
    with pytest.raises(ValueError):
        await client.dev_history("", 1, beginn, beginn.replace(hour=1))          # ohne devDn
    with pytest.raises(ValueError):
        await client.dev_history(dn, 1, datetime(2026, 6, 17), beginn)          # Zeit ohne Zeitzone
    with pytest.raises(ValueError):
        await client.dev_list([])
    assert server.anfragen == []
    server.antworten(VERLAUF, antwort([]))
    assert await client.dev_history(dn, 1, beginn, beginn.replace(day=18)) == []        # genau 24 h ist erlaubt
    assert len(server.an(VERLAUF)) == 1
