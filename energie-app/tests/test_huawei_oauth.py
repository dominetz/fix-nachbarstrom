"""energie/huawei/oauth.py: FusionSolar-Freigabe je Eigentümer (VERTRAG-GEMEINSCHAFT 5.6, 6.1 Nr. 14 bis 17).

Huawei wird nur mit respx nachgebildet (Ablauf nach [H26 3.1.2]); es gibt keine echten Zugangsdaten.
Alle Werte unten sind erfunden und nur für diese Tests da.
"""
import asyncio
import base64
import hashlib
import logging
import sqlite3
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient

from energie import config, datenbank
from energie.demo import DemoDatenquelle
from energie.huawei import oauth
from energie.huawei.kontingent import kontingent
from energie.main import erstelle_app

WIEN = ZoneInfo("Europe/Vienna")
JETZT = datetime(2026, 12, 21, 19, 30, tzinfo=WIEN)
SCHLUESSEL = bytes(range(32))                                    # nur für Tests
SCHLUESSEL_TEXT = base64.urlsafe_b64encode(SCHLUESSEL).decode().rstrip("=")
CLIENT_ID = "123456789"
SECRET = "nur-test-secret-Zx81"
AUTORISIERUNG = "https://oauth.example.invalid/freigabe"
TOKEN = "https://oauth.example.invalid/token"
RUECKRUF = "https://energie.example.invalid/api/huawei/verbindung/rueckruf"
ZUGANG_1, ERNEUERUNG_1 = "AT-test-erstes-zugangstoken-7f3a", "RT-test-erstes-erneuerungstoken-c2d9"
ZUGANG_2, ERNEUERUNG_2 = "AT-test-zweites-zugangstoken-91be", "RT-test-zweites-erneuerungstoken-44e0"
CODE = "CODE-test-autorisierung-5k2p"


def tokens(zugang=ZUGANG_1, erneuerung=ERNEUERUNG_1, **weitere):
    return {"access_token": zugang, "refresh_token": erneuerung, "expires_in": 3600,
            "scope": "pvms.openapi.basic pvms.openapi.control", "token_type": "Bearer", **weitere}


@pytest.fixture
def zeit(feste_zeit):
    return feste_zeit(JETZT)


@pytest.fixture
def eingerichtet(monkeypatch, kunden, zeit):
    """Huawei-Betrieb mit OAuth; Kunden anna (NE=1) und bert (NE=2)."""
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    monkeypatch.setattr(config, "HUAWEI_OAUTH_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(config, "HUAWEI_OAUTH_CLIENT_SECRET", SECRET)
    monkeypatch.setattr(config, "TOKEN_SCHLUESSEL", SCHLUESSEL_TEXT)
    monkeypatch.setattr(config, "HUAWEI_OAUTH_AUTORISIERUNG_URL", AUTORISIERUNG)
    monkeypatch.setattr(config, "HUAWEI_OAUTH_TOKEN_URL", TOKEN)
    monkeypatch.setattr(config, "HUAWEI_OAUTH_RUECKRUF_URL", RUECKRUF)
    kunden({"anna": ("pw-anna", ["NE=1"]), "bert": ("pw-bert", ["NE=2"])})
    return zeit


@pytest.fixture
def huawei():
    """Nachgebildeter OAuth-Dienst; nicht nachgebildete Adressen scheitern (kein echtes Netz)."""
    with respx.mock(assert_all_called=False) as nachbildung:
        yield nachbildung


def client(benutzer=None, passwort=None, app=None) -> TestClient:
    """App ohne Lebenszyklus (Datenquelle fest), optional angemeldet."""
    c = TestClient(app or erstelle_app(datenquelle=DemoDatenquelle()), base_url="https://testserver",
                   follow_redirects=False)
    if benutzer:
        assert c.post("/api/login", json={"benutzer": benutzer, "passwort": passwort}).status_code == 200
    return c


def adresse_holen(c: TestClient) -> dict[str, list[str]]:
    antwort = c.post("/api/huawei/verbindung/start")
    assert antwort.status_code == 200, antwort.text
    teile = urlsplit(antwort.json()["adresse"])
    assert f"{teile.scheme}://{teile.netloc}{teile.path}" == AUTORISIERUNG
    return parse_qs(teile.query, strict_parsing=True)


def verbinden(c: TestClient, huawei, antwort=None) -> str:
    """Kompletter Ablauf bis zum Rückruf; liefert den Zustand."""
    zustand = adresse_holen(c)["state"][0]
    huawei.post(TOKEN).mock(return_value=antwort or httpx.Response(200, json=tokens()))
    r = c.get("/api/huawei/verbindung/rueckruf", params={"code": CODE, "state": zustand})
    assert (r.status_code, r.headers["location"]) == (303, "/#huawei/verbunden")
    return zustand


def zeilen(tabelle: str) -> list[tuple]:
    pfad = config.DATEN_ORDNER / datenbank.DATEI
    with sqlite3.connect(pfad) as roh:
        return roh.execute(f"SELECT * FROM {tabelle}").fetchall()


def speichern(benutzer: str, ablauf: datetime, zugang=ZUGANG_1, erneuerung=ERNEUERUNG_1) -> None:
    oauth._neu_speichern(benutzer, oauth._Tokens(zugang=zugang, erneuerung=erneuerung, ablauf=ablauf, seit=JETZT))


# ------------------------------------------------------------------ Demo und Anmeldung

def test_demo_nicht_verfuegbar(starten, angemeldet):
    c = starten()
    angemeldet(c)
    antwort = c.get("/api/huawei/verbindung")
    assert antwort.json() == {"verfuegbar": False, "verbunden": False, "seit": None, "basis": None,
                              "steuerung": None}                                     # Beispiel Vertrag 6.5 Nr. 14
    assert antwort.headers["cache-control"] == "no-store"
    start = c.post("/api/huawei/verbindung/start")
    assert (start.status_code, start.json()) == (409, {"detail": "Die Verbindung mit FusionSolar ist hier nicht eingerichtet."})
    assert c.delete("/api/huawei/verbindung").status_code == 204
    r = c.get("/api/huawei/verbindung/rueckruf?code=x&state=y", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, "/#huawei/fehler")


def test_ohne_anmeldung(eingerichtet, huawei):
    c = client()
    for methode, pfad in (("GET", "/api/huawei/verbindung"), ("POST", "/api/huawei/verbindung/start"),
                          ("DELETE", "/api/huawei/verbindung")):
        antwort = c.request(methode, pfad)
        assert (antwort.status_code, antwort.json()) == (401, {"detail": "Bitte melden Sie sich an."})
    r = c.get("/api/huawei/verbindung/rueckruf", params={"code": CODE, "state": "a" * 64})
    assert (r.status_code, r.headers["location"]) == (303, "/#huawei/fehler")
    assert not huawei.calls


def test_fremde_seite_abgelehnt(eingerichtet):
    c = client("anna", "pw-anna")
    for methode, pfad in (("POST", "/api/huawei/verbindung/start"), ("DELETE", "/api/huawei/verbindung")):
        antwort = c.request(methode, pfad, headers={"Sec-Fetch-Site": "cross-site"})
        assert (antwort.status_code, antwort.json()) == (403, {"detail": "Anfrage von einer fremden Seite abgelehnt."})


# ------------------------------------------------------------------ Adresse und Zustand

def test_adresse_mit_allen_parametern(eingerichtet):
    c = client("anna", "pw-anna")
    parameter = adresse_holen(c)
    assert {k: v for k, v in parameter.items() if k != "state"} == {
        "response_type": ["code"], "client_id": [CLIENT_ID], "redirect_uri": [RUECKRUF]}
    zustand = parameter["state"][0]
    assert len(zustand) == 64 and zustand.isalnum()        # nur Buchstaben und Ziffern [H26 3.1.2.2]
    assert "redirect_uri=https%3A%2F%2Fenergie.example.invalid%2F" in c.post("/api/huawei/verbindung/start").json()["adresse"]
    # gespeichert nur der SHA-256, an anna gebunden, 10 Minuten gültig
    gespeichert = {h: (b, a) for h, b, a in zeilen("oauth_zustand")}
    assert gespeichert[hashlib.sha256(zustand.encode()).hexdigest()] == ("anna", "2026-12-21T19:40:00+01:00")
    assert all(zustand not in str(z) for z in zeilen("oauth_zustand"))


def test_zustand_einmalig_gebunden_und_befristet(eingerichtet, huawei):
    anna, bert = client("anna", "pw-anna"), client("bert", "pw-bert")
    route = huawei.post(TOKEN).mock(return_value=httpx.Response(200, json=tokens()))

    def rueckruf(c, zustand):
        return c.get("/api/huawei/verbindung/rueckruf", params={"code": CODE, "state": zustand}).headers["location"]

    zustand = adresse_holen(anna)["state"][0]
    assert rueckruf(bert, zustand) == "/#huawei/fehler"         # fremder Benutzer
    assert rueckruf(anna, zustand) == "/#huawei/fehler"         # dabei verbraucht
    zustand = adresse_holen(anna)["state"][0]
    eingerichtet.vor(minutes=10)
    assert rueckruf(anna, zustand) == "/#huawei/fehler"         # nach 10 Minuten abgelaufen
    zustand = adresse_holen(anna)["state"][0]
    assert rueckruf(anna, "x" * 64) == "/#huawei/fehler"        # unbekannt
    assert not route.called
    eingerichtet.vor(minutes=9, seconds=59)
    assert rueckruf(anna, zustand) == "/#huawei/verbunden"
    assert route.call_count == 1
    assert rueckruf(anna, zustand) == "/#huawei/fehler"         # nur einmal
    assert route.call_count == 1
    # abgelaufene Zustände räumt der nächste Start auf
    adresse_holen(bert)
    eingerichtet.vor(minutes=11)
    adresse_holen(bert)
    assert len(zeilen("oauth_zustand")) == 1


def test_rueckruf_tauscht_code_und_speichert(eingerichtet, huawei):
    c = client("anna", "pw-anna")
    verbinden(c, huawei)
    anfrage = huawei.calls.last.request
    assert anfrage.headers["content-type"] == "application/x-www-form-urlencoded"
    assert parse_qs(anfrage.content.decode()) == {"grant_type": ["authorization_code"], "code": [CODE],
                                                  "redirect_uri": [RUECKRUF], "client_id": [CLIENT_ID],
                                                  "client_secret": [SECRET]}
    stand = c.get("/api/huawei/verbindung").json()
    assert {k: stand[k] for k in ("verfuegbar", "verbunden", "seit")} == {"verfuegbar": True, "verbunden": True,
                                                                          "seit": "2026-12-21"}
    assert stand["steuerung"] == {"art": "steuerung", "grenze": 100, "reserve": 10, "verbraucht": 0, "rest": 90,
                                  "neu_ab": "2026-12-22T01:00:00+01:00"}
    assert stand["basis"]["grenze"] == 1000
    benutzer, _, _, ablauf, seit, erneuert = zeilen("huawei_token")[0]
    assert (benutzer, ablauf, seit, erneuert) == ("anna", "2026-12-21T20:30:00+01:00", "2026-12-21T19:30:00+01:00", None)
    assert client("bert", "pw-bert").get("/api/huawei/verbindung").json()["verbunden"] is False


@pytest.mark.parametrize("parameter, ziel", [
    ({"error": "10002", "error_description": "access_is_denied"}, "abgebrochen"),   # Eigentümer lehnt ab
    ({"error": "access_denied"}, "abgebrochen"),
    ({"error": "10007", "error_description": "only_owner_role_is_supported"}, "fehler"),
    ({"error": "invalid_scope"}, "fehler"),
    ({"code": CODE}, "fehler"),                                                     # ohne Zustand
    ({}, "fehler"),
])
def test_weiterleitungen(eingerichtet, huawei, parameter, ziel):
    c = client("anna", "pw-anna")
    zustand = adresse_holen(c)["state"][0]
    if "error" in parameter:
        parameter = {**parameter, "state": zustand}
    r = c.get("/api/huawei/verbindung/rueckruf", params=parameter)
    assert (r.status_code, r.headers["location"], r.content) == (303, f"/#huawei/{ziel}", b"")
    assert not huawei.calls
    if "error" in parameter:
        assert zeilen("oauth_zustand") == []      # auch beim Abbruch verbraucht


@pytest.mark.parametrize("antwort", [
    httpx.Response(400, json={"error": "1110", "error_description": "invalid_grant"}),   # Code abgelaufen
    httpx.Response(401, json={"error": "invalid_client"}),
    httpx.Response(500, text="Fehler"),
    httpx.Response(200, json={"access_token": ZUGANG_1, "expires_in": 3600}),             # ohne Erneuerungs-Token
    httpx.Response(200, json=tokens(token_type="mac")),
    httpx.Response(200, text="<html>"),
    httpx.ConnectError("keine Verbindung"),
])
def test_tausch_scheitert(eingerichtet, huawei, antwort):
    c = client("anna", "pw-anna")
    zustand = adresse_holen(c)["state"][0]
    route = huawei.post(TOKEN)
    route.mock(side_effect=antwort) if isinstance(antwort, Exception) else route.mock(return_value=antwort)
    r = c.get("/api/huawei/verbindung/rueckruf", params={"code": CODE, "state": zustand})
    assert (r.status_code, r.headers["location"]) == (303, "/#huawei/fehler")
    assert zeilen("huawei_token") == []


def test_rueckruf_aus_zugriffsprotokoll(eingerichtet, huawei):
    """uvicorn schreibt die Protokollzeile aus dem Scope: Code und Zustand sind dann schon weg."""
    app = erstelle_app(datenquelle=DemoDatenquelle())
    scopes = []

    async def huelle(scope, receive, send):
        scopes.append(scope)
        await app(scope, receive, send)

    c = client("anna", "pw-anna", app=huelle)
    verbinden(c, huawei)
    rueckruf = [s for s in scopes if s.get("path") == "/api/huawei/verbindung/rueckruf"]
    assert rueckruf and rueckruf[0]["query_string"] == b""


# ------------------------------------------------------------------ Bremse und Trennen

def test_start_gebremst(eingerichtet):
    c = client("anna", "pw-anna")
    for _ in range(10):
        assert c.post("/api/huawei/verbindung/start").status_code == 200
    antwort = c.post("/api/huawei/verbindung/start")
    assert (antwort.status_code, antwort.json()) == (429, {"detail": "Zu viele Versuche. Bitte warten Sie einige Minuten."})
    assert int(antwort.headers["retry-after"]) > 0
    assert client("bert", "pw-bert").post("/api/huawei/verbindung/start").status_code == 200   # je Kunde


def test_trennen(eingerichtet, huawei):
    c = client("anna", "pw-anna")
    verbinden(c, huawei)
    adresse_holen(c)
    assert c.delete("/api/huawei/verbindung").status_code == 204
    assert zeilen("huawei_token") == [] and zeilen("oauth_zustand") == []
    assert c.get("/api/huawei/verbindung").json()["verbunden"] is False
    assert c.delete("/api/huawei/verbindung").status_code == 204     # noch einmal: nichts mehr da


# ------------------------------------------------------------------ Verschlüsselung

def test_tokens_nicht_im_klartext(eingerichtet, huawei):
    verbinden(client("anna", "pw-anna"), huawei)
    roh = (config.DATEN_ORDNER / datenbank.DATEI).read_bytes()
    for geheim in (ZUGANG_1, ERNEUERUNG_1, CODE):
        assert geheim.encode() not in roh
    _, zugang, erneuerung, *_ = zeilen("huawei_token")[0]
    assert len(zugang) == 12 + len(ZUGANG_1) + 16                    # Nonce + Geheimtext + Prüfwert
    aes = AESGCM(SCHLUESSEL)
    assert aes.decrypt(zugang[:12], zugang[12:], b"anna|zugang") == ZUGANG_1.encode()
    assert aes.decrypt(erneuerung[:12], erneuerung[12:], b"anna|erneuerung") == ERNEUERUNG_1.encode()
    speichern("bert", JETZT + timedelta(hours=1), ZUGANG_2, ERNEUERUNG_2)
    _, zugang_b, erneuerung_b, *_ = [z for z in zeilen("huawei_token") if z[0] == "bert"][0]
    assert zugang[:12] != zugang_b[:12]                              # Nonce je Wert


@pytest.mark.parametrize("tausch", ["zwischen_benutzern", "innerhalb_der_zeile"])
async def test_vertauschte_zeilen_scheitern(eingerichtet, tausch, caplog):
    speichern("anna", JETZT + timedelta(hours=1))
    speichern("bert", JETZT + timedelta(hours=1), ZUGANG_2, ERNEUERUNG_2)
    with datenbank.datenbank().transaktion() as v:
        (za, ea), (zb, eb) = (v.execute("SELECT zugang, erneuerung FROM huawei_token WHERE benutzer = ?", (b,)).fetchone()
                              for b in ("anna", "bert"))
        if tausch == "zwischen_benutzern":
            v.execute("UPDATE huawei_token SET zugang = ?, erneuerung = ? WHERE benutzer = 'anna'", (zb, eb))
        else:
            v.execute("UPDATE huawei_token SET zugang = ?, erneuerung = ? WHERE benutzer = 'anna'", (ea, za))
    with pytest.raises(oauth.NichtVerbunden):
        await oauth.zugangstoken("anna")
    assert oauth.status("anna").verbunden is False
    assert await oauth.zugangstoken("bert") == ZUGANG_2
    assert ZUGANG_2 not in caplog.text


async def test_anderer_schluessel_liest_nichts(eingerichtet, monkeypatch):
    speichern("anna", JETZT + timedelta(hours=1))
    monkeypatch.setattr(config, "TOKEN_SCHLUESSEL", base64.urlsafe_b64encode(bytes(32)).decode())
    with pytest.raises(oauth.NichtVerbunden):
        await oauth.zugangstoken("anna")


# ------------------------------------------------------------------ Erneuerung

async def test_erneuerung_nur_bei_ablauf_in_300_s(eingerichtet, huawei):
    speichern("anna", JETZT + timedelta(hours=1))                    # Ablauf 20:30
    route = huawei.post(TOKEN).mock(return_value=httpx.Response(200, json=tokens(ZUGANG_2, ERNEUERUNG_2)))
    eingerichtet.jetzt = JETZT + timedelta(minutes=54, seconds=59)   # noch 301 s
    assert await oauth.zugangstoken("anna") == ZUGANG_1
    assert not route.called
    eingerichtet.jetzt = JETZT + timedelta(minutes=55)               # noch 300 s
    assert await oauth.zugangstoken("anna") == ZUGANG_2
    assert route.call_count == 1
    assert parse_qs(route.calls.last.request.content.decode()) == {
        "grant_type": ["refresh_token"], "refresh_token": [ERNEUERUNG_1], "client_id": [CLIENT_ID],
        "client_secret": [SECRET]}
    _, _, _, ablauf, seit, erneuert = zeilen("huawei_token")[0]
    assert (ablauf, seit, erneuert) == ("2026-12-21T21:25:00+01:00", "2026-12-21T19:30:00+01:00",
                                        "2026-12-21T20:25:00+01:00")
    assert await oauth.zugangstoken("anna") == ZUGANG_2              # gespeichert: keine zweite Erneuerung
    assert route.call_count == 1
    assert oauth.status("anna").seit == date(2026, 12, 21)


async def test_erneuerung_ohne_neues_erneuerungs_token(eingerichtet, huawei):
    speichern("anna", JETZT - timedelta(seconds=1))                  # abgelaufen
    huawei.post(TOKEN).mock(return_value=httpx.Response(200, json={"access_token": ZUGANG_2, "expires_in": 3600}))
    assert await oauth.zugangstoken("anna") == ZUGANG_2
    assert oauth._laden("anna").erneuerung == ERNEUERUNG_1


async def test_zehn_gleichzeitig_eine_erneuerung(eingerichtet, huawei):
    speichern("anna", JETZT - timedelta(minutes=5))

    async def langsam(request):
        await asyncio.sleep(0.05)       # die anderen Aufrufer kommen in der Zwischenzeit an
        return httpx.Response(200, json=tokens(ZUGANG_2, ERNEUERUNG_2))

    route = huawei.post(TOKEN).mock(side_effect=langsam)
    ergebnisse = await asyncio.gather(*(oauth.zugangstoken("anna") for _ in range(10)))
    assert ergebnisse == [ZUGANG_2] * 10
    assert route.call_count == 1


async def test_abgelehnte_erneuerung_trennt(eingerichtet, huawei, caplog):
    speichern("anna", JETZT - timedelta(minutes=1))
    route = huawei.post(TOKEN).mock(return_value=httpx.Response(400, json={"error": "1110",
                                                                           "error_description": "invalid_grant"}))
    with pytest.raises(oauth.NichtVerbunden):
        await oauth.zugangstoken("anna")
    assert zeilen("huawei_token") == []
    assert oauth.status("anna").verbunden is False
    with pytest.raises(oauth.NichtVerbunden):
        await oauth.zugangstoken("anna")
    assert route.call_count == 1
    assert "getrennt" in caplog.text


@pytest.mark.parametrize("antwort", [httpx.Response(503, text="Wartung"), httpx.Response(401, json={"error": "invalid_client"}),
                                     httpx.ReadTimeout("zu langsam")])
async def test_voruebergehender_fehler_trennt_nicht(eingerichtet, huawei, antwort):
    speichern("anna", JETZT - timedelta(minutes=1))
    route = huawei.post(TOKEN)
    route.mock(side_effect=antwort) if isinstance(antwort, Exception) else route.mock(return_value=antwort)
    with pytest.raises(oauth.OAuthFehler):
        await oauth.zugangstoken("anna")
    assert len(zeilen("huawei_token")) == 1
    assert oauth.status("anna").verbunden is True


async def test_zugangstoken_ohne_verbindung_oder_einrichtung(eingerichtet, monkeypatch):
    with pytest.raises(oauth.NichtVerbunden):
        await oauth.zugangstoken("anna")
    speichern("anna", JETZT + timedelta(hours=1))
    monkeypatch.setattr(config, "HUAWEI_OAUTH_CLIENT_ID", "")
    with pytest.raises(oauth.NichtVerbunden):
        await oauth.zugangstoken("anna")
    assert oauth.status("anna").verfuegbar is False


async def test_status_zeigt_zaehler_des_eigentuemers(eingerichtet):
    speichern("anna", JETZT + timedelta(hours=1))
    kontingent().verbrauchen("anna", "steuerung", 3)
    stand = oauth.status("anna")
    assert (stand.steuerung.verbraucht, stand.steuerung.rest, stand.basis.verbraucht) == (3, 87, 0)


# ------------------------------------------------------------------ Geheimnisse

def test_keine_geheimnisse_in_protokoll_antwort_und_repr(eingerichtet, huawei, caplog):
    caplog.set_level(logging.DEBUG)
    c = client("anna", "pw-anna")
    antworten = [c.post("/api/huawei/verbindung/start")]
    zustand = parse_qs(urlsplit(antworten[0].json()["adresse"]).query)["state"][0]
    huawei.post(TOKEN).mock(side_effect=[httpx.Response(200, json=tokens()),
                                         httpx.Response(400, json={"error": "1110", "error_description": "invalid_grant"})])
    antworten.append(c.get("/api/huawei/verbindung/rueckruf", params={"code": CODE, "state": zustand}))
    antworten.append(c.get("/api/huawei/verbindung"))
    tokens_jetzt = oauth._laden("anna")
    eingerichtet.vor(hours=2)
    with pytest.raises(oauth.NichtVerbunden) as fehler:
        asyncio.run(oauth.zugangstoken("anna"))
    antworten.append(c.get("/api/huawei/verbindung"))
    # Protokoll des Servers; die Zeilen des TestClient über https://testserver/ sind die Seite des Browsers
    protokoll = "\n".join(r.getMessage() for r in caplog.records if "https://testserver/" not in r.getMessage())
    assert "FusionSolar-Freigabe gespeichert" in protokoll
    geheim = (ZUGANG_1, ERNEUERUNG_1, CODE, SECRET, SCHLUESSEL_TEXT)
    texte = [protokoll, repr(tokens_jetzt), str(tokens_jetzt), str(fehler.value), repr(fehler.value),
             *(a.text + str(a.headers) for a in antworten)]
    for text in texte:
        for wert in geheim:
            assert wert not in text
    assert zustand not in protokoll and all(zustand not in a.text for a in antworten[1:])


# ------------------------------------------------------------------ Startprüfung

@pytest.mark.parametrize("name, wert, meldung", [
    ("TOKEN_SCHLUESSEL", "", "TOKEN_SCHLUESSEL fehlt"),
    ("TOKEN_SCHLUESSEL", "kein base64!", "kein base64url"),
    ("TOKEN_SCHLUESSEL", base64.urlsafe_b64encode(bytes(16)).decode(), "genau 32 Byte"),
    ("HUAWEI_OAUTH_CLIENT_SECRET", "", "HUAWEI_OAUTH_CLIENT_SECRET fehlt"),
    ("HUAWEI_OAUTH_TOKEN_URL", None, "HUAWEI_OAUTH_TOKEN_URL fehlt"),
    ("HUAWEI_OAUTH_TOKEN_URL", "http://oauth.example.invalid/token", "https://"),
    ("HUAWEI_OAUTH_TOKEN_URL", TOKEN + "?params=1", "keine Parameter"),
    ("HUAWEI_OAUTH_AUTORISIERUNG_URL", "https://nutzer:pw@oauth.example.invalid/a", "ohne Zugangsdaten"),
    ("HUAWEI_OAUTH_RUECKRUF_URL", "https://energie.example.invalid/zurueck", "/api/huawei/verbindung/rueckruf"),
    ("HUAWEI_OAUTH_RUECKRUF_URL", "https://localhost/api/huawei/verbindung/rueckruf", "localhost"),
])
def test_startpruefung(eingerichtet, monkeypatch, name, wert, meldung):
    oauth.einstellungen_pruefen()                                   # vollständig: in Ordnung
    monkeypatch.setattr(config, name, wert)
    with pytest.raises(RuntimeError) as fehler:
        oauth.einstellungen_pruefen()
    assert meldung in str(fehler.value)
    assert SECRET not in str(fehler.value) and SCHLUESSEL_TEXT not in str(fehler.value)


def test_startpruefung_schluessel_mit_auffuellung(eingerichtet, monkeypatch):
    monkeypatch.setattr(config, "TOKEN_SCHLUESSEL", base64.urlsafe_b64encode(SCHLUESSEL).decode())   # mit "="
    oauth.einstellungen_pruefen()


def test_ohne_client_id_keine_pruefung(monkeypatch):
    monkeypatch.setattr(config, "TOKEN_SCHLUESSEL", "kaputt")
    oauth.einstellungen_pruefen()


def test_app_startet_nicht_ohne_schluessel(monkeypatch, starten):
    monkeypatch.setattr(config, "HUAWEI_OAUTH_CLIENT_ID", CLIENT_ID)
    with pytest.raises(RuntimeError, match="TOKEN_SCHLUESSEL"):
        starten()
