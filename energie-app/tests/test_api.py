"""Anmeldung (energie/auth.py) und HTTP-API (energie/main.py) gegen VERTRAG.md.

TestClient über https://testserver (das Sitzungs-Cookie ist "Secure"), App-Zeit fest auf JETZT.
Demo-Betrieb mit einer gemeinsamen DemoDatenquelle (liest die Zeit aus config.jetzt); für
Fehlerfälle und den Huawei-Betrieb eine einfache Datenquelle mit Huawei-artigen IDs.
"""
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie

import pytest

import vertrag
from energie import auth, config
from energie.demo import DemoDatenquelle
from energie.huawei import AbrufLimitErreicht
from energie.main import erstelle_app
from energie.modelle import Anlage, LiveWerte, Monatsverlauf, Tagesverlauf, bilanz_berechnen

WIEN = vertrag.WIEN
JETZT = datetime(2026, 6, 17, 13, 7, 30, tzinfo=WIEN)
COOKIE = "energie_sitzung"
DEMO = {"benutzer": "demo", "passwort": "demo"}
DEMO_QUELLE = DemoDatenquelle()          # Zeit aus config.jetzt, im Test fest
GESCHUETZT = ["/api/anlagen", "/api/anlagen/demo-1/live", "/api/anlagen/demo-1/tag",
              "/api/anlagen/demo-1/monat", "/api/anlagen/demo-1/meldungen", "/api/ich"]
ANLAGEN_ENDPUNKTE = ["live", "tag", "monat", "meldungen"]


class Quelle:
    """Datenquelle wie im Huawei-Betrieb (IDs "NE=…"); `fehler` lässt jeden Abruf scheitern."""

    def __init__(self, ids=("NE=1", "NE=2"), fehler: Exception | None = None) -> None:
        self.ids = list(ids)
        self.fehler = fehler

    def _pruefen(self, anlage_id=None):
        if self.fehler is not None:
            raise self.fehler
        if anlage_id is not None and anlage_id not in self.ids:
            raise KeyError(anlage_id)

    async def anlagen(self):
        self._pruefen()
        return [Anlage(id=i, name=f"Anlage {i}", ort="Feldkirch", leistung_kwp=8.2, speicher_kwh=None,
                       hat_wallbox=False, inbetriebnahme=date(2024, 5, 2)) for i in self.ids]

    async def live(self, anlage_id):
        self._pruefen(anlage_id)
        return LiveWerte(zeitpunkt=config.jetzt(), pv_kw=3.2, haus_kw=0.8, netz_bezug_kw=0.0,
                         netz_einspeisung_kw=2.4, speicher_laden_kw=0.0, speicher_entladen_kw=0.0,
                         speicher_soc=None, wallbox_kw=None, veraltet=False)

    async def tag(self, anlage_id, datum):
        self._pruefen(anlage_id)
        return Tagesverlauf(datum=datum, punkte=[], bilanz=bilanz_berechnen(datum, 0, 0, 0, 0))

    async def monat(self, anlage_id, jahr, monat):
        self._pruefen(anlage_id)
        erster = date(jahr, monat, 1)
        return Monatsverlauf(jahr=jahr, monat=monat, tage=[], summe=bilanz_berechnen(erster, 0, 0, 0, 0))

    async def meldungen(self, anlage_id):
        self._pruefen(anlage_id)
        return []


def anmelden(client, benutzer="demo", passwort="demo"):
    antwort = client.post("/api/login", json={"benutzer": benutzer, "passwort": passwort})
    assert antwort.status_code == 200, antwort.text
    return antwort


def gesetztes_cookie(antwort, name=COOKIE):
    """Das Set-Cookie der Antwort für `name` (Morsel mit Attributen) oder None."""
    for kopf in antwort.headers.get_list("set-cookie"):
        keks = SimpleCookie()
        keks.load(kopf)
        if name in keks:
            return keks[name]
    return None


def mit_cookie(client, pfad, wert):
    """Anfrage nur mit diesem Cookie-Wert (ein ausdrücklicher Cookie-Header ersetzt die Cookies des Clients)."""
    return client.get(pfad, headers={"cookie": f"{COOKIE}={wert}"})


@pytest.fixture
def jetzt(feste_zeit):
    return feste_zeit(JETZT)


@pytest.fixture
def demo(jetzt, starten):
    """Laufende App im Demo-Betrieb, noch nicht angemeldet."""
    return starten(DEMO_QUELLE)


@pytest.fixture
def huawei_betrieb(jetzt, monkeypatch, kunden):
    """DATENQUELLE=huawei mit zwei Kunden: muster (Anlage NE=1) und intern (alle Anlagen)."""
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    kunden({"muster": ("Sonne-und-Speicher-2026", ["NE=1"]), "intern": ("FIX-PV-intern-2026", ["*"])})
    return {"muster": "Sonne-und-Speicher-2026", "intern": "FIX-PV-intern-2026"}


# ------------------------------------------------------------------ ohne Anmeldung

def test_gesundheit_ohne_anmeldung(demo):
    antwort = demo.get("/api/gesundheit")
    assert antwort.status_code == 200
    assert antwort.json() == {"status": "ok", "datenquelle": "demo"}


@pytest.mark.parametrize("pfad", GESCHUETZT)
def test_ohne_anmeldung_401(demo, pfad):
    antwort = demo.get(pfad)
    assert antwort.status_code == 401
    assert "Familie Muster" not in antwort.text and "pv_kw" not in antwort.text


# ------------------------------------------------------------------ Anmeldung

def test_login_demo_setzt_httponly_cookie_nur_fuer_https(demo):
    antwort = anmelden(demo)
    vertrag.felder(antwort.json(), vertrag.ICH, "login")
    assert antwort.json()["benutzer"] == "demo"
    keks = gesetztes_cookie(antwort)
    assert keks is not None and keks.value
    assert keks["httponly"] and keks["secure"]
    assert keks["samesite"].lower() == "lax"
    assert keks["path"] == "/"
    assert int(keks["max-age"]) == 30 * 86400          # SITZUNG_TAGE
    ich = demo.get("/api/ich")
    assert ich.status_code == 200 and ich.json() == antwort.json()
    assert [a["id"] for a in demo.get("/api/anlagen").json()] == ["demo-1", "demo-2", "demo-3"]


def test_cookie_secure_0_fuer_lokale_tests_ueber_http(demo, monkeypatch):
    monkeypatch.setattr(config, "COOKIE_SECURE", False)
    keks = gesetztes_cookie(anmelden(demo))
    assert keks["httponly"] and not keks["secure"]


def test_falsches_passwort_401_ohne_cookie(demo):
    antwort = demo.post("/api/login", json={"benutzer": "demo", "passwort": "Demo"})
    assert antwort.status_code == 401
    assert gesetztes_cookie(antwort) is None
    assert demo.get("/api/ich").status_code == 401


def test_demo_zugang_nur_im_demo_modus(jetzt, starten, huawei_betrieb, monkeypatch):
    # Cookie aus dem Demo-Betrieb (gleicher Schlüssel) ...
    monkeypatch.setattr(config, "DATENQUELLE", "demo")
    demo_client = starten(DEMO_QUELLE)
    anmelden(demo_client)
    demo_cookie = demo_client.cookies.get(COOKIE)
    # ... gilt im Huawei-Betrieb nicht, und demo/demo meldet sich dort nicht an
    monkeypatch.setattr(config, "DATENQUELLE", "huawei")
    app = starten(Quelle())
    assert app.get("/api/gesundheit").json() == {"status": "ok", "datenquelle": "huawei"}
    assert mit_cookie(app, "/api/ich", demo_cookie).status_code == 401
    antwort = app.post("/api/login", json=DEMO)
    assert antwort.status_code == 401 and gesetztes_cookie(antwort) is None
    anmelden(app, "muster", huawei_betrieb["muster"])
    assert app.get("/api/ich").json()["benutzer"] == "muster"


def test_manipuliertes_cookie_401(demo):
    anmelden(demo)
    echt = demo.cookies.get(COOKIE)
    assert mit_cookie(demo, "/api/ich", echt).status_code == 200     # Gegenprobe: der Weg funktioniert
    # Zeichen mitten in einem Block tauschen (am Blockende könnten nur Füllbits kippen)
    mitte = next(i for i in range(len(echt) // 2, len(echt) - 2)
                 if echt[i - 1:i + 2].replace("-", "a").replace("_", "a").isalnum())
    varianten = {
        "erstes Zeichen": ("B" if echt[0] == "A" else "A") + echt[1:],
        "Zeichen in der Mitte": echt[:mitte] + ("B" if echt[mitte] == "A" else "A") + echt[mitte + 1:],
        "gekürzt": echt[:-8],
        "verlängert": echt + "AAAA",
        "ohne Signatur": echt.split(".")[0],
        "erfunden": "WyJkZW1vIiwgOTk5OTk5OTk5OV0.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "leer": "",
    }
    for name, wert in varianten.items():
        assert wert != echt
        assert mit_cookie(demo, "/api/ich", wert).status_code == 401, name
        assert mit_cookie(demo, "/api/anlagen", wert).status_code == 401, name


def test_cookie_mit_fremdem_schluessel_401(demo, monkeypatch):
    richtig = config.ENERGIE_SECRET
    monkeypatch.setattr(config, "ENERGIE_SECRET", "ein-anderer-server-mit-eigenem-schluessel-0123456789")
    anmelden(demo)
    fremd = demo.cookies.get(COOKIE)
    monkeypatch.setattr(config, "ENERGIE_SECRET", richtig)
    assert mit_cookie(demo, "/api/ich", fremd).status_code == 401


def test_abgelaufene_sitzung_401(demo, monkeypatch):
    monkeypatch.setattr(config, "SITZUNG_TAGE", 0)        # Sitzung läuft sofort ab
    wert = gesetztes_cookie(anmelden(demo)).value
    assert mit_cookie(demo, "/api/ich", wert).status_code == 401


def test_sitzung_endet_wenn_der_kunde_entfernt_wird(demo, kunden, monkeypatch):
    kunden({"muster": ("Sonne-und-Speicher-2026", ["demo-1"])})
    anmelden(demo, "muster", "Sonne-und-Speicher-2026")
    assert demo.get("/api/ich").status_code == 200
    monkeypatch.setattr(config, "KUNDEN_JSON", "")
    assert demo.get("/api/ich").status_code == 401


def test_logout_loescht_das_cookie(demo):
    anmelden(demo)
    antwort = demo.post("/api/logout")
    assert antwort.status_code == 200
    assert antwort.json() == {"status": "abgemeldet"}
    keks = gesetztes_cookie(antwort)
    assert keks is not None and keks["path"] == "/"
    abgelaufen = keks["max-age"] == "0" or (
        keks["expires"] and parsedate_to_datetime(keks["expires"]) <= datetime.now(timezone.utc))
    assert abgelaufen, f"Cookie wird nicht gelöscht: {keks.OutputString()}"
    assert demo.get("/api/ich").status_code == 401
    assert demo.get("/api/anlagen").status_code == 401


def test_login_bremse_nach_vielen_fehlversuchen(demo, uhr):
    """Durchprobieren wird gebremst (429 mit Retry-After), auch das richtige Passwort, bis die Zeit um ist."""
    bremse = auth.LoginBremse(uhr=uhr)
    demo.app.dependency_overrides[auth.login_bremse] = lambda: bremse
    falsch = {"benutzer": "demo", "passwort": "falsch"}
    for versuch in range(1, 51):
        antwort = demo.post("/api/login", json=falsch)
        if antwort.status_code == 429:
            break
        assert antwort.status_code == 401
    assert antwort.status_code == 429, "nach 50 Fehlversuchen noch keine Bremse"
    assert versuch > 3, "Bremse greift zu früh (Tippfehler müssen möglich sein)"
    assert int(antwort.headers["retry-after"]) > 0
    gebremst = demo.post("/api/login", json=DEMO)
    assert gebremst.status_code == 429 and gesetztes_cookie(gebremst) is None
    uhr.vor(24 * 3600)
    anmelden(demo)


# ------------------------------------------------------------------ Anlagen und Daten

def test_alle_endpunkte_liefern_das_vertragsschema(demo):
    anmelden(demo)
    anlagen = demo.get("/api/anlagen").json()
    assert len(anlagen) == 3
    for i, anlage in enumerate(anlagen):
        vertrag.anlage(anlage, f"anlagen[{i}]")

    live = demo.get("/api/anlagen/demo-1/live").json()
    vertrag.livewerte(live)
    zeitpunkt = datetime.fromisoformat(live["zeitpunkt"])
    assert JETZT - timedelta(minutes=5) < zeitpunkt <= JETZT and live["veraltet"] is False

    heute = demo.get("/api/anlagen/demo-1/tag").json()          # Standard: heute
    vertrag.tagesverlauf(heute)
    assert heute["datum"] == JETZT.date().isoformat() and heute["punkte"]
    gestern = demo.get("/api/anlagen/demo-1/tag", params={"datum": "2026-06-16"}).json()
    vertrag.tagesverlauf(gestern)
    assert gestern["datum"] == "2026-06-16" and len(gestern["punkte"]) == 288

    monat = demo.get("/api/anlagen/demo-1/monat").json()        # Standard: aktueller Monat
    vertrag.monatsverlauf(monat)
    assert (monat["jahr"], monat["monat"]) == (2026, 6) and len(monat["tage"]) == JETZT.day
    mai = demo.get("/api/anlagen/demo-1/monat", params={"jahr": 2026, "monat": 5}).json()
    vertrag.monatsverlauf(mai)
    assert len(mai["tage"]) == 31

    vertrag.meldungen(demo.get("/api/anlagen/demo-1/meldungen").json())
    kontakt = demo.get("/api/kontakt").json()
    vertrag.felder(kontakt, vertrag.KONTAKT, "kontakt")
    assert kontakt == config.KONTAKT
    vertrag.felder(demo.get("/api/ich").json(), vertrag.ICH, "ich")


MONATE_DE_AT = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
                "November", "Dezember")


@pytest.mark.parametrize("zeit", [JETZT, datetime(2026, 12, 15, 13, 30, tzinfo=WIEN),
                                  datetime(2027, 1, 30, 9, 0, tzinfo=WIEN)])
def test_meldungstexte_der_demo_sachlich_und_mit_datum_wie_in_der_app(feste_zeit, starten, zeit):
    """Demo-Meldungen (VERTRAG-DESIGN.md, Sprache und Feinschliff 8): Sie-Form, sachlich, ohne Ausrufezeichen
    und Emojis. Datum und Uhrzeit im Text so, wie die App sie über dem Text zeigt („5. Juni, 14:20“): Tag ohne
    führende Null, Monat als Wort (de-AT „Jänner“), also keine Zahl mit Punkt wie „05.06.“."""
    feste_zeit(zeit)
    client = starten(DemoDatenquelle())
    anmelden(client)
    for anlage_id in ("demo-1", "demo-2"):
        meldungen = client.get(f"/api/anlagen/{anlage_id}/meldungen").json()
        vertrag.meldungen(meldungen)
        for meldung in meldungen:
            for text in (meldung["titel"], meldung["text"]):
                assert text == text.strip() and "!" not in text, text
                assert not any(unicodedata.category(z) in ("So", "Sk") for z in text), f"Symbol oder Emoji: {text!r}"
                assert not re.search(r"\b(du|dich|dir|dein\w*|euch|euer\w*)\b", text, re.IGNORECASE), text
                assert not re.search(r"\d\.\d", text), f"Zahl oder Datum nicht wie in der App: {text!r}"
        verbindung = next(m for m in meldungen if "-verbindung-" in m["id"])
        beginn = datetime.fromisoformat(verbindung["zeit"]).astimezone(WIEN)
        assert verbindung["text"].startswith(
            f"Am {beginn.day}. {MONATE_DE_AT[beginn.month - 1]} war die Anlage von {beginn:%H:%M} bis "), verbindung


@pytest.mark.parametrize("endpunkt", ANLAGEN_ENDPUNKTE)
def test_fremde_anlage_404(demo, endpunkt):
    anmelden(demo)
    assert demo.get(f"/api/anlagen/NE%3D35436844/{endpunkt}").status_code == 404
    assert demo.get(f"/api/anlagen/demo-4/{endpunkt}").status_code == 404   # demo-3 gibt es seit Gemeinschaft (B1)


def test_kunde_sieht_nur_eigene_anlagen_fremde_und_unbekannte_gleich_404(starten, huawei_betrieb):
    app = starten(Quelle(ids=("NE=1", "NE=2")))
    anmelden(app, "muster", huawei_betrieb["muster"])
    assert [a["id"] for a in app.get("/api/anlagen").json()] == ["NE=1"]
    assert app.get("/api/anlagen/NE%3D1/live").status_code == 200
    fremd = app.get("/api/anlagen/NE%3D2/live")           # gibt es, gehört aber jemand anderem
    unbekannt = app.get("/api/anlagen/NE%3D999/live")     # gibt es nicht
    assert fremd.status_code == unbekannt.status_code == 404
    assert fremd.json() == unbekannt.json(), "fremde Anlagen dürfen nicht von unbekannten unterscheidbar sein"

    app.cookies.clear()
    anmelden(app, "intern", huawei_betrieb["intern"])      # "*": alle Anlagen
    assert {a["id"] for a in app.get("/api/anlagen").json()} == {"NE=1", "NE=2"}
    assert app.get("/api/anlagen/NE%3D2/monat").status_code == 200
    assert app.get("/api/anlagen/NE%3D999/tag").status_code == 404    # Datenquelle kennt sie nicht


def test_datum_und_monat_in_der_zukunft_422(demo):
    anmelden(demo)
    morgen = (JETZT.date() + timedelta(days=1)).isoformat()
    assert demo.get("/api/anlagen/demo-1/tag", params={"datum": morgen}).status_code == 422
    assert demo.get("/api/anlagen/demo-1/monat", params={"jahr": 2026, "monat": 7}).status_code == 422
    assert demo.get("/api/anlagen/demo-1/monat", params={"jahr": 2027, "monat": 1}).status_code == 422
    assert demo.get("/api/anlagen/demo-1/tag", params={"datum": JETZT.date().isoformat()}).status_code == 200
    assert demo.get("/api/anlagen/demo-1/monat", params={"jahr": 2026, "monat": 6}).status_code == 200


def test_datum_und_monat_vor_der_inbetriebnahme_422(demo):
    """Schützt das Huawei-Abrufkontingent: keine beliebig alten Tage (Demo-Anlage seit 23.04.2025)."""
    anmelden(demo)
    assert demo.get("/api/anlagen/demo-1/tag", params={"datum": "2025-04-22"}).status_code == 422
    assert demo.get("/api/anlagen/demo-1/tag", params={"datum": "1970-01-01"}).status_code == 422
    assert demo.get("/api/anlagen/demo-1/monat", params={"jahr": 2025, "monat": 3}).status_code == 422
    assert demo.get("/api/anlagen/demo-1/tag", params={"datum": "2025-04-23"}).status_code == 200
    assert demo.get("/api/anlagen/demo-1/monat", params={"jahr": 2025, "monat": 4}).status_code == 200


def test_tagesverlauf_enthaelt_wallbox(demo):
    """Zeitpunkt.wallbox_kw: Verbrauch = Haus + Wallbox lässt sich aus den Punkten nachrechnen."""
    anmelden(demo)
    tag = demo.get("/api/anlagen/demo-1/tag", params={"datum": "2026-06-10"}).json()
    assert all(p["wallbox_kw"] is not None for p in tag["punkte"])
    verbrauch = sum(p["haus_kw"] + p["wallbox_kw"] for p in tag["punkte"]) * 5 / 60
    assert verbrauch == pytest.approx(tag["bilanz"]["verbrauch_kwh"], rel=0.01)


@pytest.mark.parametrize("pfad", [
    "/api/anlagen/demo-1/tag?datum=2026-02-30",
    "/api/anlagen/demo-1/tag?datum=gestern",
    "/api/anlagen/demo-1/monat?jahr=2026&monat=13",
    "/api/anlagen/demo-1/monat?jahr=2026&monat=0",
    "/api/anlagen/demo-1/monat?jahr=zwanzig&monat=1",
])
def test_ungueltige_eingaben_422(demo, pfad):
    anmelden(demo)
    assert demo.get(pfad).status_code == 422


def test_heute_ist_der_wiener_tag(feste_zeit, starten):
    """Um 00:30 in Wien ist in UTC noch gestern: maßgeblich ist das Datum in Europe/Vienna."""
    feste_zeit(datetime(2026, 6, 30, 22, 30, tzinfo=timezone.utc).astimezone(WIEN))
    app = starten(DEMO_QUELLE)
    anmelden(app)
    assert app.get("/api/anlagen/demo-1/tag").json()["datum"] == "2026-07-01"
    assert app.get("/api/anlagen/demo-1/tag", params={"datum": "2026-07-01"}).status_code == 200
    assert app.get("/api/anlagen/demo-1/tag", params={"datum": "2026-07-02"}).status_code == 422
    monat = app.get("/api/anlagen/demo-1/monat").json()
    assert (monat["jahr"], monat["monat"]) == (2026, 7)


@pytest.mark.parametrize("fehler", [RuntimeError("Verbindung mit systemCode=GEHEIM-4711 abgebrochen"),
                                    AbrufLimitErreicht("Huawei getDevRealKpi: failCode 407 GEHEIM-4711")],
                         ids=["Ausnahme", "Huawei-Abruflimit"])
@pytest.mark.parametrize("pfad", ["/api/anlagen"] + [f"/api/anlagen/demo-1/{e}" for e in ANLAGEN_ENDPUNKTE])
def test_503_wenn_die_datenquelle_nicht_liefert(jetzt, starten, fehler, pfad):
    quelle = Quelle(ids=("demo-1",), fehler=fehler)     # schon beim Start gestört: nichts im Zwischenspeicher
    app = starten(quelle)
    anmelden(app)
    antwort = app.get(pfad)
    assert antwort.status_code == 503
    assert "GEHEIM-4711" not in antwort.text, "Fehlertext der Datenquelle darf nicht zum Kunden"
    assert isinstance(antwort.json().get("detail"), str)
    quelle.fehler = None
    assert app.get(pfad).status_code == 200, "Fehler darf nicht zwischengespeichert werden"


# ------------------------------------------------------------------ Auslieferung der App

def test_cache_control(demo):
    assert demo.get("/api/gesundheit").headers["cache-control"] == "no-store"
    assert demo.get("/api/anlagen").headers["cache-control"] == "no-store"          # auch bei 401
    anmelden(demo)
    for pfad in GESCHUETZT:
        assert demo.get(pfad).headers["cache-control"] == "no-store", pfad
    for pfad in ("/static/app.js", "/static/app.css", "/static/index.html", "/static/logo.png"):
        antwort = demo.get(pfad)
        assert antwort.status_code == 200
        assert antwort.headers["cache-control"] == "no-cache", pfad
    for pfad in ("/", "/sw.js", "/manifest.webmanifest"):     # nie veraltet aus dem Browser-Cache
        assert demo.get(pfad).headers["cache-control"] in ("no-cache", "no-store"), pfad


def test_app_dateien_erreichbar(demo):
    start = demo.get("/")
    assert start.status_code == 200 and start.headers["content-type"].startswith("text/html")
    assert "/static/app.js" in start.text
    sw = demo.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"]
    manifest = demo.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    daten = manifest.json()
    assert daten["start_url"] == "/" and daten["icons"]

    # alles, worauf Startseite, Manifest und Service Worker (App-Shell, cache.addAll) verweisen
    verweise = set(re.findall(r'(?:href|src|srcset)="(/[^"]+)"', start.text))
    verweise |= {icon["src"] for icon in daten["icons"]}
    verweise |= set(re.findall(r"""['"](/static/[^'"]+)['"]""", sw.text))
    assert len(verweise) > 5
    for pfad in sorted(verweise):
        antwort = demo.get(pfad)
        assert antwort.status_code == 200, f"{pfad}: {antwort.status_code}"
        if pfad.endswith(".png"):
            assert antwort.headers["content-type"] == "image/png"
        if pfad.endswith(".js"):
            assert "javascript" in antwort.headers["content-type"]


def test_standard_app_aus_der_konfiguration(jetzt, starten):
    from energie import main

    assert main.app is not None
    app = starten(app=erstelle_app())             # Datenquelle entsteht beim Start aus DATENQUELLE=demo
    anmelden(app)
    assert app.get("/api/anlagen/demo-1/live").status_code == 200


def test_kaputte_kundenliste_verhindert_den_start(starten, monkeypatch):
    monkeypatch.setattr(config, "KUNDEN_JSON", '{"muster": {"name": "ohne Hash"}}')
    with pytest.raises((Exception, SystemExit)):
        starten(Quelle())


# ------------------------------------------------------------------ Schutz (Sicherheitsprüfung)

def test_sicherheitskoepfe_mit_csp_ohne_inline_skript(demo):
    for pfad in ("/", "/api/gesundheit", "/static/app.js", "/api/anlagen"):
        antwort = demo.get(pfad)
        assert antwort.headers.get("x-content-type-options") == "nosniff", pfad
        csp = antwort.headers.get("content-security-policy", "")
        direktiven = {teil.split()[0]: teil.split()[1:] for teil in csp.split(";") if teil.strip()}
        skripte = direktiven.get("script-src", direktiven.get("default-src"))
        assert skripte, f"{pfad}: CSP ohne script-src ({csp!r})"
        assert not {"'unsafe-inline'", "'unsafe-eval'", "*"} & set(skripte), f"{pfad}: {skripte}"
        assert direktiven.get("frame-ancestors") == ["'none'"] or antwort.headers.get("x-frame-options") == "DENY"


def test_fremde_seite_kann_nicht_abmelden_oder_anmelden(demo):
    anmelden(demo)
    antwort = demo.post("/api/logout", headers={"sec-fetch-site": "cross-site"})
    assert antwort.status_code == 403 and gesetztes_cookie(antwort) is None
    assert demo.get("/api/ich").status_code == 200
    antwort = demo.post("/api/login", json=DEMO, headers={"sec-fetch-site": "cross-site"})
    assert antwort.status_code == 403 and gesetztes_cookie(antwort) is None
    assert demo.post("/api/logout", headers={"sec-fetch-site": "same-origin"}).status_code == 200


def test_login_nur_als_json(demo):
    """Ein Formular einer fremden Seite (text/plain, ohne CORS-Vorabfrage) darf niemanden anmelden."""
    antwort = demo.post("/api/login", content=json.dumps(DEMO), headers={"content-type": "text/plain"})
    assert 400 <= antwort.status_code < 500 and gesetztes_cookie(antwort) is None


def test_zu_lange_eingabe_ohne_echo_und_riesige_anfrage_413(demo):
    geheim = "Mein-geheimes-Passwort-" + "x" * 300
    antwort = demo.post("/api/login", json={"benutzer": "demo", "passwort": geheim})
    assert antwort.status_code == 422
    assert "Mein-geheimes-Passwort" not in antwort.text
    riesig = demo.post("/api/login", json={"benutzer": "demo", "passwort": "x" * 100_000})
    assert riesig.status_code == 413


def test_huawei_betrieb_ohne_api_doku_und_mit_langem_schluessel(starten, huawei_betrieb, monkeypatch):
    app = starten(Quelle())
    for pfad in ("/docs", "/redoc", "/openapi.json"):
        assert app.get(pfad).status_code == 404, pfad
    monkeypatch.setattr(config, "ENERGIE_SECRET", "zu-kurz")
    with pytest.raises((Exception, SystemExit)):
        starten(Quelle())
