"""Sicherheit und Datenschutz der WOW-Runde (Einblicke, Jahresrückblick, Monatsarchiv, Frontend-Module).

Prüft:
- Zugriff nur auf eigene Anlagen, auch wenn Zwischenspeicher und Monatsarchiv schon Werte der fremden
  Anlage halten (das Archiv übernimmt Monate "für alle Anlagen").
- Eingabe jahr: 422 ohne Echo und ohne Berechnung; Fehlertexte ohne interne Details; Protokoll ohne
  Namen, Orte oder Benutzernamen.
- Kosten: Nachladen je Anlage und Monatsliste nur einmal zugleich (keine wachsende Warteschlange bei
  wiederholten Anfragen), alte Jahre (nur per URL erreichbar) nicht für alle Anlagen archiviert und
  höchstens mit dem halben Tagesbudget, Huawei-Rohdaten vergangener Monate nicht unbegrenzt.
- NACHBARSTROM_URL nur https:// ohne Zugangsdaten; Sicherheits-Header der neuen Endpunkte.
- Frontend (statisch bzw. mit Node): kein innerHTML & Co. in den Modulen, keine Inline-Skripte oder
  <style>-Elemente in index.html, Service Worker beantwortet /api nie selbst, Teilbild ohne Anlagendaten.
- Design-Runde: Monatsansicht übernimmt nur den heutigen Tagesverlauf derselben Anlage (kein fremder,
  kein gestriger, kein Abruf), Jahresrueckblick.tage begrenzt und nur für eigene Anlagen; app.js setzt
  HTML nur aus eigenen Symbolen, Schrift selbst gehostet mit Lizenz, keine fremden Adressen in CSS/HTML,
  Service Worker speichert nur statische Dateien, Teilbild-Kennzahlen nehmen von der Anlage nur die
  Inbetriebnahme.
Zeit fest: Dienstag, 15.12.2026, 13:07 (Wien), also in der Rückblick-Zeit.
"""
import asyncio
import calendar
import json
import logging
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from energie import config
from energie.cache import DatenquelleMitCache, Zwischenspeicher
from energie.einblicke import VerlaufUnvollstaendig
from energie.huawei.datenquelle import HuaweiDatenquelle
from energie.main import NICHT_ERREICHBAR, erstelle_app
from energie.modelle import Anlage, LiveWerte, Monatsverlauf, Tagesverlauf, bilanz_berechnen, bilanz_summe
from huawei_beispiele import ANLAGE as HUAWEI_ANLAGE
from huawei_beispiele import BASIS, WIEN
from test_huawei_datenquelle import FalscherClient, Szenario, juni_und_mai

JETZT = datetime(2026, 12, 15, 13, 7, tzinfo=WIEN)
HEUTE = JETZT.date()
TAG = 86400
STATIC = Path(__file__).resolve().parent.parent / "static"
PASSWORT = {"anna": "anna-geheim-1", "bert": "bert-geheim-2", "intern": "intern-geheim-3"}


class Quelle:
    """Datenquelle mit je Anlage verschiedenen Tageswerten (PV = 10 + Nummer der Anlage, also a: 11,
    b: 12 kWh), damit eine Verwechslung auffiele. Zählt tag- und monat-Abrufe.
    `angehalten`: Vormonate warten auf dieses Ereignis (langsame Huawei-Abrufe); `kaputt`: diese
    Monate scheitern."""

    def __init__(self, anlagen: dict[str, date], jetzt: datetime = JETZT) -> None:
        self.liste = [Anlage(id=a, name=f"Familie {a.upper()}xyz", ort=f"Ortschaft {a.upper()}xyz", leistung_kwp=10.0,
                             speicher_kwh=None, hat_wallbox=False, inbetriebnahme=seit, breitengrad=47.27,
                             laengengrad=9.64)
                      for a, seit in anlagen.items()]
        self.nummer = {a.id: i + 1 for i, a in enumerate(self.liste)}
        self.jetzt = jetzt
        self.abrufe: list[tuple] = []
        self.angehalten: asyncio.Event | None = None
        self.kaputt: set[tuple[int, int]] = set()

    def _anlage(self, anlage_id: str) -> Anlage:
        for anlage in self.liste:
            if anlage.id == anlage_id:
                return anlage
        raise KeyError(anlage_id)

    def _bilanz(self, anlage_id: str, tag: date):
        n = self.nummer[anlage_id]
        return bilanz_berechnen(tag, 10.0 + n, 8.0, 2.0, 4.0 + n)

    async def anlagen(self):
        return list(self.liste)

    async def live(self, anlage_id):
        self._anlage(anlage_id)
        return LiveWerte(zeitpunkt=self.jetzt, pv_kw=1.0, haus_kw=0.5, netz_bezug_kw=0.0, netz_einspeisung_kw=0.5,
                         speicher_laden_kw=0.0, speicher_entladen_kw=0.0, speicher_soc=None, wallbox_kw=None,
                         veraltet=False)

    async def tag(self, anlage_id, datum):
        anlage = self._anlage(anlage_id)
        self.abrufe.append(("tag", anlage_id, datum))
        leer = bilanz_berechnen(datum, 0, 0, 0, 0)
        return Tagesverlauf(datum=datum, punkte=[],
                            bilanz=self._bilanz(anlage_id, datum) if datum >= anlage.inbetriebnahme else leer)

    async def monat(self, anlage_id, jahr, monat):
        anlage = self._anlage(anlage_id)
        self.abrufe.append(("monat", anlage_id, jahr, monat))
        heute = self.jetzt.date()
        await asyncio.sleep(0)
        if self.angehalten is not None and (jahr, monat) != (heute.year, heute.month):
            await self.angehalten.wait()
        if (jahr, monat) in self.kaputt:
            raise RuntimeError("Datenquelle gestört")
        erster = date(jahr, monat, 1)
        letzter = min(date(jahr, monat, calendar.monthrange(jahr, monat)[1]), heute)
        tage = [self._bilanz(anlage_id, erster + timedelta(days=i)) for i in range((letzter - erster).days + 1)
                if erster + timedelta(days=i) >= anlage.inbetriebnahme]
        return Monatsverlauf(jahr=jahr, monat=monat, tage=tage, summe=bilanz_summe(erster, tage))

    async def meldungen(self, anlage_id):
        self._anlage(anlage_id)
        return []

    def monatsabrufe(self, anlage_id: str | None = None) -> list[tuple[int, int]]:
        return [a[2:] for a in self.abrufe if a[0] == "monat" and (anlage_id is None or a[1] == anlage_id)]


def mit_cache(quelle: Quelle, uhr, **optionen) -> DatenquelleMitCache:
    return DatenquelleMitCache(quelle, Zwischenspeicher(uhr=uhr), jetzt=lambda: quelle.jetzt, **optionen)


def offene_aufgaben() -> list[asyncio.Task]:
    return [a for a in asyncio.all_tasks() if a is not asyncio.current_task() and not a.done()]


def im_archiv(cache: DatenquelleMitCache, anlage_id: str) -> set[tuple[int, int]]:
    return {s[2:] for s in cache.archiv._eintraege if s[1] == anlage_id}


# ------------------------------------------------------------------ App mit zwei Kunden

@pytest.fixture
def betrieb(feste_zeit, kunden, starten, monkeypatch):
    """App wie im Huawei-Betrieb (Nachladen mit Tagesbudget, Monate für alle Anlagen ins Archiv):
    Anlage a gehört anna, b gehört bert, intern sieht alle ("*"). `als(benutzer)` meldet an."""
    feste_zeit(JETZT)
    monkeypatch.setattr(config, "VERLAUF_MONATE_JE_TAG", 100)
    kunden({name: (passwort, {"anna": ["a"], "bert": ["b"], "intern": ["*"]}[name])
            for name, passwort in PASSWORT.items()})
    quelle = Quelle({"a": date(2023, 3, 1), "b": date(2024, 5, 1)})
    client = starten(app=erstelle_app(datenquelle=quelle))

    def als(benutzer: str):
        antwort = client.post("/api/login", json={"benutzer": benutzer, "passwort": PASSWORT[benutzer]})
        assert antwort.status_code == 200, antwort.text
        return client

    return quelle, als


@pytest.mark.parametrize("pfad", ["einblicke", "jahr", "jahr?jahr=2025"])
def test_fremde_anlage_404_auch_wenn_speicher_und_archiv_sie_halten(betrieb, pfad):
    quelle, als = betrieb
    intern = als("intern")
    fremd_werte = intern.get(f"/api/anlagen/b/{pfad}")
    assert fremd_werte.status_code == 200
    assert quelle.monatsabrufe("b") and quelle.monatsabrufe("a"), "Archiv sollte beide Anlagen halten"

    anna = als("anna")
    fremd = anna.get(f"/api/anlagen/b/{pfad}")
    unbekannt = anna.get(f"/api/anlagen/zz/{pfad}")
    assert fremd.status_code == unbekannt.status_code == 404 and fremd.json() == unbekannt.json()
    for variante in ("B", "b%20", "%62", "%2A", "*", "a%2Cb", "b%2F..%2Fa", "a%00"):
        antwort = anna.get(f"/api/anlagen/{variante}/{pfad}")
        assert antwort.status_code == 404, variante

    eigene = anna.get(f"/api/anlagen/a/{pfad}")
    assert eigene.status_code == 200
    assert "12.0" not in eigene.text and "Familie" not in eigene.text, "Werte oder Name der Anlage b"
    if pfad == "einblicke":
        assert eigene.json()["rekord_tag"]["pv_kwh"] == 11.0 and fremd_werte.json()["rekord_tag"]["pv_kwh"] == 12.0
    else:
        assert eigene.json()["bester_tag"]["pv_kwh"] == 11.0 and fremd_werte.json()["bester_tag"]["pv_kwh"] == 12.0


@pytest.mark.parametrize("endpunkt", ["einblicke", "jahr"])
def test_ohne_anmeldung_401_und_abgemeldet_wieder_401(betrieb, endpunkt):
    quelle, als = betrieb
    client = als("anna")
    assert client.get(f"/api/anlagen/a/{endpunkt}").status_code == 200
    assert client.post("/api/logout").status_code == 200
    assert client.get(f"/api/anlagen/a/{endpunkt}").status_code == 401
    client.cookies.set("energie_sitzung", "gefaelscht.abc", domain="testserver")
    assert client.get(f"/api/anlagen/a/{endpunkt}").status_code == 401


@pytest.mark.parametrize("wert", ["abc", "1e3", "2025.5", "-1", "0", "1999", "2101", "9" * 40, "2025;1", "2027",
                                  "2022"])
def test_jahr_ungueltig_422_ohne_echo_und_ohne_abruf(betrieb, wert):
    quelle, als = betrieb
    anna = als("anna")
    vorher = len(quelle.abrufe)
    antwort = anna.get("/api/anlagen/a/jahr", params={"jahr": wert})
    assert antwort.status_code == 422
    assert '"input"' not in antwort.text and (len(wert) < 3 or wert not in antwort.text)   # "0" steht in "2000"
    assert quelle.abrufe[vorher:] == [], "ungültiges Jahr hat Abrufe ausgelöst"


def test_verlauf_unvollstaendig_503_ohne_interna_und_protokoll_ohne_kundendaten(betrieb, caplog):
    quelle, als = betrieb
    quelle.kaputt = {(2025, 6)}
    anna = als("anna")
    with caplog.at_level(logging.DEBUG):
        antwort = anna.get("/api/anlagen/a/jahr", params={"jahr": 2025})
        einblicke = anna.get("/api/anlagen/a/einblicke")
    assert antwort.status_code == 503 and antwort.json() == {"detail": NICHT_ERREICHBAR}
    assert einblicke.status_code == 200          # Einblicke kommen trotzdem, nur vorläufig
    protokoll = "\n".join(f"{r.getMessage()} {r.exc_text or ''}" for r in caplog.records)
    assert "noch nicht geladen" in protokoll or "nicht geladen" in protokoll
    for geheim in ("Familie", "Ortschaft", "anna", PASSWORT["anna"]):
        assert geheim not in protokoll, geheim


@pytest.mark.parametrize("pfad", ["/api/anlagen/a/einblicke", "/api/anlagen/a/jahr"])
def test_neue_endpunkte_mit_sicherheits_headern_und_ohne_cache(betrieb, pfad):
    quelle, als = betrieb
    antwort = als("anna").get(pfad)
    assert antwort.status_code == 200
    koepfe = antwort.headers
    assert koepfe["cache-control"] == "no-store"
    assert koepfe["x-content-type-options"] == "nosniff"
    csp = koepfe["content-security-policy"]
    for regel in ("script-src 'self'", "img-src 'self'", "connect-src 'self'", "object-src 'none'",
                  "frame-ancestors 'none'"):
        assert regel in csp
    assert "unsafe-eval" not in csp and "blob:" not in csp and "data:" not in csp


# ------------------------------------------------------------------ Kosten und Speicher (Zwischenspeicher)

async def test_wiederholte_anfragen_starten_kein_weiteres_nachladen(uhr, hintergrund):
    """Solange ein Monat lädt (Huawei-Drossel), legt jede neue Anfrage für dieselben Monate kein
    weiteres Nachladen an; sonst wüchse die Warteschlange mit der Zahl der Anfragen."""
    quelle = Quelle({"a": date(2024, 1, 1)})
    quelle.angehalten = asyncio.Event()
    cache = mit_cache(quelle, uhr, zeitbudget=0.001)
    for _ in range(25):
        with pytest.raises(VerlaufUnvollstaendig):
            await cache.jahresrueckblick("a", 2025)
    for _ in range(5):
        await cache.einblicke("a")
        uhr.vor(61)                                   # vorläufige Einblicke gelten nur kurz
    assert len(offene_aufgaben()) <= 3, "Nachladen je Anfrage statt je Anlage und Monatsliste"
    quelle.angehalten.set()
    await hintergrund()
    ergebnis = await cache.jahresrueckblick("a", 2025)
    assert ergebnis.tage_mit_daten == 365 and ergebnis.bester_tag.pv_kwh == 11.0
    assert len(quelle.monatsabrufe()) == len(set(quelle.monatsabrufe())), "ein Monat mehrfach geholt"
    await cache.schliessen()
    assert offene_aufgaben() == []


async def test_alte_jahre_nicht_fuer_alle_anlagen_ins_archiv(uhr, hintergrund):
    """Rückblick auf ein altes Jahr (per URL): die Monate kommen nur für die gefragte Anlage ins
    Archiv. Sonst kostete jeder alte Monat einen Archiveintrag je Anlage und verdrängte (Archiv
    begrenzt, die ältesten fliegen zuerst) die Monate, die alle Anlagen für Einblicke brauchen."""
    quelle = Quelle({f"x{i}": date(2016, 1, 1) for i in range(12)})
    cache = mit_cache(quelle, uhr, monate_je_tag=100)
    await cache.jahresrueckblick("x0", 2019)
    await hintergrund()
    assert im_archiv(cache, "x0") >= {(2019, m) for m in range(1, 13)}
    assert im_archiv(cache, "x1") == set(), "alte Monate für alle Anlagen archiviert"
    await cache.einblicke("x0")                       # die letzten 24 Monate weiterhin für alle
    await hintergrund()
    assert {(2025, 1), (2025, 12), (2026, 11)} <= im_archiv(cache, "x1")
    await cache.schliessen()


async def test_alte_jahre_hoechstens_halbes_tagesbudget(uhr, hintergrund):
    """Alte Jahre dürfen das gemeinsame Tagesbudget (VERLAUF_MONATE_JE_TAG) nicht aufbrauchen:
    Einblicke aller Kunden brauchen die letzten 24 Monate."""
    quelle = Quelle({"a": date(2016, 1, 1)})
    cache = mit_cache(quelle, uhr, monate_je_tag=10)
    for jahr in (2018, 2019):
        with pytest.raises(VerlaufUnvollstaendig):
            await cache.jahresrueckblick("a", jahr)
        await hintergrund()
    alt = [m for m in quelle.monatsabrufe() if m < (2024, 11)]
    assert len(alt) == 5, alt
    await cache.einblicke("a")
    await hintergrund()
    neu = [m for m in quelle.monatsabrufe() if (2024, 12) <= m < (HEUTE.year, HEUTE.month)]
    assert len(neu) == 5, neu
    await cache.schliessen()


async def test_huawei_tageswerte_vergangener_monate_nicht_unbegrenzt(feste_zeit):
    """Die Huawei-Schicht holt einen Monat für alle Anlagen zugleich (rund 30 KB je Anlage) und
    verwirft vergangene Monate nach zwei Tagen; der laufende Monat bleibt (letzter Stand)."""
    zeit = feste_zeit(datetime(2026, 6, 17, 13, 7, 30, tzinfo=WIEN))
    szenario = Szenario()
    szenario.zweite_anlage()
    szenario.tageswerte[HUAWEI_ANLAGE] = juni_und_mai()
    quelle = HuaweiDatenquelle(BASIS, "", "", client=FalscherClient(szenario))
    try:
        await quelle.monat(HUAWEI_ANLAGE, 2026, 5)
        await quelle.monat(HUAWEI_ANLAGE, 2026, 6)
        assert {s[1:] for s in quelle._tageswerte} == {(2026, 5), (2026, 6)}
        zeit.vor(hours=49)
        await quelle.monat(HUAWEI_ANLAGE, 2026, 6)          # laufender Monat neu geholt: räumt auf
        assert {s[1:] for s in quelle._tageswerte} == {(2026, 6)}
        assert (await quelle.monat(HUAWEI_ANLAGE, 2026, 5)).tage    # bei Bedarf neu geholt
    finally:
        await quelle.schliessen()


# ------------------------------------------------------------------ Einstellungen

@pytest.mark.parametrize("wert, gueltig", [
    ("https://fix-pv.com/nachbarstrom", True),
    ("  https://fix-pv.com/x?y=1#z  ", True),
    ("javascript:alert(1)", False),
    ("JavaScript://fix-pv.com/%0Aalert(1)", False),
    ("data:text/html,<script>alert(1)</script>", False),
    ("vbscript:msgbox(1)", False),
    ("http://fix-pv.com", False),
    ("//fix-pv.com", False),
    ("https:fix-pv.com", False),
    ("https://", False),
    ("https://kunde@fix-pv.com", False),
    ("https://fix-pv.com@boese.example", False),
    ("https://boese.example\\@fix-pv.com", False),
    ("https://:geheim@fix-pv.com", False),
])
def test_nachbarstrom_url_nur_https_ohne_zugangsdaten(monkeypatch, wert, gueltig):
    monkeypatch.setenv("NACHBARSTROM_URL_PRUEFUNG", wert)
    if gueltig:
        assert config._https_adresse("NACHBARSTROM_URL_PRUEFUNG") == wert.strip()
    else:
        with pytest.raises(RuntimeError):
            config._https_adresse("NACHBARSTROM_URL_PRUEFUNG")


# ------------------------------------------------------------------ Frontend (statisch)

HTML_SENKEN = re.compile(r"\.(?:innerHTML|outerHTML)\s*[+]?=|insertAdjacentHTML\s*\(|document\.write(?:ln)?\s*\("
                         r"|\beval\s*\(|new\s+Function\s*\(|setTimeout\s*\(\s*['\"`]|setInterval\s*\(\s*['\"`]")


@pytest.mark.parametrize("datei", sorted(p.name for p in (STATIC / "js").glob("*.js")))
def test_module_ohne_html_senken_und_eval(datei):
    text = (STATIC / "js" / datei).read_text(encoding="utf-8")
    treffer = [z for z in text.splitlines() if HTML_SENKEN.search(z)]
    assert treffer == [], f"{datei}: {treffer}"


def test_index_ohne_inline_skripte_styles_und_handler():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for skript in re.finditer(r"<script\b([^>]*)>(.*?)</script>", html, re.S | re.I):
        assert "src=" in skript.group(1) and not skript.group(2).strip(), skript.group(0)[:80]
    assert not re.search(r"<style\b", html, re.I)
    assert not re.search(r"\son[a-z]+\s*=", html, re.I)
    assert "javascript:" not in html.lower()


def _funktion(text: str, kopf: str) -> str:
    """Quelltext einer JS-Funktion bzw. Methode ab `kopf` bis zur passenden schließenden Klammer."""
    beginn = text.index(kopf)
    tiefe, i = 0, text.index("{", beginn)
    while True:
        if text[i] == "{":
            tiefe += 1
        elif text[i] == "}":
            tiefe -= 1
            if tiefe == 0:
                return text[beginn:i + 1]
        i += 1


def test_teilbild_und_geteilte_daten_ohne_anlagendaten():
    """Das Teilbild (Canvas) und die Daten für navigator.share enthalten weder Anlagenname noch Ort
    noch Anlagen-ID: Ein geteiltes Bild soll keinen Haushalt verraten."""
    text = (STATIC / "js" / "rueckblick.js").read_text(encoding="utf-8")
    teilbild = _funktion(text, "async function zeichneTeilbild(")
    teilen = _funktion(text, "async teilen(")
    for teil, name in ((teilbild, "zeichneTeilbild"), (teilen, "teilen")):
        assert not re.search(r"\banlage\b|\bort\b|breitengrad|laengengrad", teil), name


def test_service_worker_beantwortet_api_nie_selbst(tmp_path):
    """sw.js in Node mit nachgebauter Service-Worker-Umgebung: /api-Anfragen bekommen kein
    respondWith (gehen direkt ans Netz, nichts wird gespeichert), App-Dateien schon."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node fehlt")
    skript = tmp_path / "sw_pruefen.js"
    skript.write_text(r"""
const fs = require('fs'); const vm = require('vm');
const hoerer = {}; const gespeichert = [];
const cache = { put: async (a) => { gespeichert.push(typeof a === 'string' ? a : a.url); }, match: async () => undefined, addAll: async () => {} };
const kontext = {
  self: { addEventListener: (art, f) => { hoerer[art] = f; }, location: { origin: 'https://app.example' },
          skipWaiting: () => {}, clients: { claim: () => {} } },
  caches: { open: async () => cache, keys: async () => [], delete: async () => true },
  fetch: async (a) => ({ ok: true, status: 200, type: 'basic', headers: { get: () => 'text/html' }, clone() { return this; } }),
  URL, Request: class { constructor(url) { this.url = url; } }, Response: class { constructor() {} }, console,
};
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), kontext);
async function anfrage(url, mode = 'cors', method = 'GET') {
  let beantwortet = false; let versprechen = null;
  hoerer.fetch({ request: { url, mode, method }, respondWith(p) { beantwortet = true; versprechen = p; } });
  if (versprechen) await Promise.resolve(versprechen).catch(() => {});
  return beantwortet;
}
(async () => {
  const ergebnis = {};
  for (const [name, url, mode] of [
    ['einblicke', 'https://app.example/api/anlagen/a/einblicke', 'cors'],
    ['jahr', 'https://app.example/api/anlagen/a/jahr?jahr=2026', 'cors'],
    ['api_navigation', 'https://app.example/api/anlagen/a/jahr', 'navigate'],
    ['modul', 'https://app.example/static/js/einblicke.js', 'cors'],
    ['seite', 'https://app.example/', 'navigate'],
  ]) ergebnis[name] = await anfrage(url, mode);
  ergebnis.gespeichert = gespeichert;
  console.log(JSON.stringify(ergebnis));
})();
""", encoding="utf-8")
    lauf = subprocess.run([node, str(skript), str(STATIC / "sw.js")], capture_output=True, text=True, timeout=60)
    assert lauf.returncode == 0, lauf.stderr
    ergebnis = json.loads(lauf.stdout)
    assert ergebnis["einblicke"] is False and ergebnis["jahr"] is False and ergebnis["api_navigation"] is False
    assert ergebnis["modul"] is True and ergebnis["seite"] is True
    assert not [u for u in ergebnis["gespeichert"] if "/api/" in u]


# ------------------------------------------------------------------ Design-Runde: Monat übernimmt den heutigen Tag

class QuelleMitHeute(Quelle):
    """Wie Quelle, aber der Tagesverlauf hat einen eigenen Wert je Anlage (a: 101, b: 102 kWh statt 11/12 im
    Monat), damit eine Übernahme in den Monat und eine Verwechslung der Anlagen auffiele.
    `vertragsbruch`: "datum" liefert die Bilanz mit dem Datum von gestern, "typ" gar keinen Tagesverlauf."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.vertragsbruch: str | None = None

    async def tag(self, anlage_id, datum):
        verlauf = await super().tag(anlage_id, datum)
        if self.vertragsbruch == "typ":
            return {"datum": datum.isoformat(), "bilanz": {"pv_kwh": 999.0}}
        tag = datum - timedelta(days=1) if self.vertragsbruch == "datum" else datum
        bilanz = bilanz_berechnen(tag, 100.0 + self.nummer[anlage_id], 8.0, 2.0, 4.0)
        return verlauf.model_copy(update={"bilanz": bilanz})


def _monatswerte(verlauf: Monatsverlauf) -> dict[date, float]:
    datumsliste = [t.datum for t in verlauf.tage]
    assert len(datumsliste) == len(set(datumsliste)), f"Tag doppelt im Monat: {datumsliste}"
    assert all((d.year, d.month) == (verlauf.jahr, verlauf.monat) for d in datumsliste), "Tag aus fremdem Monat"
    assert verlauf.summe.pv_kwh == pytest.approx(sum(t.pv_kwh for t in verlauf.tage))
    return {t.datum: t.pv_kwh for t in verlauf.tage}


async def test_monat_uebernimmt_nur_den_heutigen_tag_derselben_anlage_ohne_abruf(uhr):
    """Schlüssel ("tag", Anlage, heute): Der Monat von a bekommt nie den Tagesverlauf von b oder von gestern,
    und die Übernahme fragt die Datenquelle nicht (Huawei-Kontingent)."""
    quelle = QuelleMitHeute({"a": date(2024, 1, 1), "b": date(2024, 1, 1)})
    cache = mit_cache(quelle, uhr)
    for anlage in ("a", "b"):
        await cache.monat(anlage, HEUTE.year, HEUTE.month)
    await cache.tag("b", HEUTE)                                   # nur b hat den heutigen Tag im Speicher
    await cache.tag("a", HEUTE - timedelta(days=1))               # a nur gestern
    vorher = len(quelle.abrufe)

    a = _monatswerte(await cache.monat("a", HEUTE.year, HEUTE.month))
    assert set(a.values()) == {11.0}, "Tagesverlauf von b oder von gestern im Monat von a"
    b = _monatswerte(await cache.monat("b", HEUTE.year, HEUTE.month))
    assert b[HEUTE] == 102.0 and [w for d, w in b.items() if d != HEUTE] == [12.0] * (HEUTE.day - 1)
    assert quelle.abrufe[vorher:] == [], "Übernahme hat die Datenquelle gefragt"

    await cache.tag("a", HEUTE)
    a = _monatswerte(await cache.monat("a", HEUTE.year, HEUTE.month))
    assert a[HEUTE] == 101.0 and 102.0 not in a.values()
    vormonat = _monatswerte(await cache.monat("a", 2026, 11))
    assert set(vormonat.values()) == {11.0}, "vergangener Monat verändert"


async def test_monat_nach_mitternacht_und_monatswechsel_ohne_tag_von_gestern(uhr):
    """Der gestern als „heute“ gespeicherte Tagesverlauf (gilt noch bis zu 15 min) landet nach Mitternacht
    weder als neuer Tag noch im Vormonat; ein Tag erscheint nie doppelt."""
    quelle = QuelleMitHeute({"a": date(2024, 1, 1)}, jetzt=datetime(2026, 12, 31, 23, 55, tzinfo=WIEN))
    cache = mit_cache(quelle, uhr)
    silvester = date(2026, 12, 31)
    await cache.tag("a", silvester)
    dezember = _monatswerte(await cache.monat("a", 2026, 12))
    assert dezember[silvester] == 101.0 and len(dezember) == 31

    quelle.jetzt = datetime(2027, 1, 1, 0, 5, tzinfo=WIEN)
    uhr.vor(10 * 60)                                              # Tag und Monat liegen noch im Speicher
    assert cache.speicher.enthaelt(("tag", "a", silvester))
    dezember = _monatswerte(await cache.monat("a", 2026, 12))
    assert sorted(dezember) == [date(2026, 12, t) for t in range(1, 32)]
    jaenner = _monatswerte(await cache.monat("a", 2027, 1))
    assert set(jaenner) <= {date(2027, 1, 1)} and 101.0 not in jaenner.values(), "Silvester als Neujahr übernommen"
    await cache.tag("a", date(2027, 1, 1))
    assert _monatswerte(await cache.monat("a", 2027, 1)) == {date(2027, 1, 1): 101.0}


@pytest.mark.parametrize("vertragsbruch", ["datum", "typ"])
async def test_monat_bleibt_bei_fremdem_tagesverlauf_unveraendert(uhr, vertragsbruch):
    """Liefert die Datenquelle für heute eine Bilanz mit anderem Datum oder keinen Tagesverlauf, bleibt der
    Monat unverändert: kein doppelter Tag, kein Fehler (sonst 503 in der Monatsansicht und im Nachladen)."""
    quelle = QuelleMitHeute({"a": date(2024, 1, 1)})
    quelle.vertragsbruch = vertragsbruch
    cache = mit_cache(quelle, uhr)
    unveraendert = await cache.monat("a", HEUTE.year, HEUTE.month)
    await cache.tag("a", HEUTE)
    verlauf = await cache.monat("a", HEUTE.year, HEUTE.month)
    assert set(_monatswerte(verlauf).values()) == {11.0}
    assert verlauf == unveraendert
    assert (await cache.monat_archiv("a", HEUTE.year, HEUTE.month)) == unveraendert


# ------------------------------------------------------------------ Design-Runde: Jahresrueckblick.tage

def test_jahr_tagesreihe_nur_eigene_werte_begrenzt_und_ohne_zusatzabrufe(betrieb):
    """tage: ein Wert je Kalendertag (höchstens 366), nur Werte der eigenen Anlage, None vor der
    Inbetriebnahme; die Reihe kostet keinen Tages-Abruf bei der Datenquelle."""
    quelle, als = betrieb
    anna = als("anna")
    vorher = len(quelle.abrufe)
    schaltjahr = anna.get("/api/anlagen/a/jahr", params={"jahr": 2024})
    laufend = anna.get("/api/anlagen/a/jahr")
    assert schaltjahr.status_code == laufend.status_code == 200
    assert [a for a in quelle.abrufe[vorher:] if a[0] != "monat"] == [], "Tagesreihe hat Tage abgerufen"
    tage = schaltjahr.json()["tage"]
    assert len(tage) == 366 and set(tage) == {11.0}
    assert len(laufend.json()["tage"]) == HEUTE.timetuple().tm_yday and set(laufend.json()["tage"]) == {11.0}
    assert anna.get("/api/anlagen/b/jahr", params={"jahr": 2024}).status_code == 404

    fremd = als("intern").get("/api/anlagen/b/jahr", params={"jahr": 2024}).json()["tage"]
    seit = (date(2024, 5, 1) - date(2024, 1, 1)).days
    assert fremd[:seit] == [None] * seit and set(fremd[seit:]) == {12.0}


# ------------------------------------------------------------------ Design-Runde: Frontend (statisch)

def test_app_js_setzt_html_nur_aus_eigenen_symbolen():
    """app.js hat (anders als die Module) innerHTML, aber nur für die eigenen SVG-Symbole: Jede HTML-Senke
    bekommt icon(...), icon() setzt nur PFADE[name] ein, die Pfade sind feste Texte (PUNKT nur mit Zahlen)."""
    text = (STATIC / "app.js").read_text(encoding="utf-8")
    code = [re.sub(r"(^|\s)//.*$", r"\1", z) for z in text.splitlines()]   # Zeilenkommentare weg, URLs bleiben
    for zeile in code:
        for treffer in re.finditer(r"\.(?:innerHTML|outerHTML)\s*\+?=\s*([^;]+)", zeile):
            wert = treffer.group(1).strip()
            assert wert.startswith("icon(") or (wert == "v" and "k === 'html'" in zeile), zeile.strip()
        for treffer in re.finditer(r"\bhtml:\s*([^,}]+)", zeile):
            assert treffer.group(1).strip().startswith("icon("), zeile.strip()
        assert not re.search(r"insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function\s*\(", zeile), zeile.strip()
    icon_funktion = _funktion(text, "function icon(")
    assert re.findall(r"\$\{([^}]*)\}", icon_funktion) == ["PFADE[name] || ''"], icon_funktion
    pfade = _funktion(text, "const PFADE = ")
    assert "${" not in pfade and "`" not in pfade, "Symbolpfade mit eingesetzten Werten"
    for argumente in re.findall(r"PUNKT\(([^)]*)\)", pfade):
        assert re.fullmatch(r"\s*[\d.]+\s*,\s*[\d.]+\s*", argumente), argumente


def _ohne_kommentare(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_schrift_selbst_gehostet_mit_lizenz_und_keine_fremden_adressen():
    """CSP default-src 'self': Schrift unter static/fonts mit OFL, CSS lädt nichts von außen (kein @import,
    url() nur eigene Dateien oder #Verweise), index.html bindet nur eigene Dateien ein."""
    schriften = sorted((STATIC / "fonts").glob("*.woff2"))
    lizenz = STATIC / "fonts" / "OFL.txt"
    assert schriften and lizenz.is_file()
    assert "SIL Open Font License" in lizenz.read_text(encoding="utf-8")
    for css in [STATIC / "app.css", *sorted((STATIC / "css").glob("*.css"))]:
        text = _ohne_kommentare(css.read_text(encoding="utf-8"))
        assert "@import" not in text, css.name
        for ziel in re.findall(r"url\(\s*['\"]?([^'\")\s]*)", text):
            assert ziel.startswith("#") or (ziel.startswith("/static/") and (STATIC / ziel[len("/static/"):]).is_file()), \
                f"{css.name}: url({ziel})"
    html = re.sub(r"<!--.*?-->", "", (STATIC / "index.html").read_text(encoding="utf-8"), flags=re.S)
    for ziel in re.findall(r"\b(?:src|href|srcset)\s*=\s*['\"]([^'\"]+)", html):
        assert ziel.startswith("#") or (ziel.startswith("/") and not ziel.startswith("//")), ziel
    for vorladen in re.findall(r"<link\b[^>]*\brel=\"preload\"[^>]*>", html):
        assert 'as="font"' in vorladen and 'href="/static/fonts/' in vorladen and "use-credentials" not in vorladen


def test_service_worker_speichert_nur_statische_app_dateien():
    """Vorab-Cache nur aus App-Dateien unter /static/ (keine API-Antworten, nichts Kundenbezogenes)."""
    text = (STATIC / "sw.js").read_text(encoding="utf-8")
    shell = re.search(r"const SHELL = \[(.*?)\];", text, re.S)
    assert shell is not None
    pfade = re.findall(r"'([^']+)'", shell.group(1))
    assert pfade and all(p.startswith("/static/") for p in pfade), pfade
    for pfad in pfade:
        assert (STATIC / pfad[len("/static/"):]).is_file(), pfad
    assert re.search(r"const VERSION = 'fixpv-shell-v\d+';", text)


def test_teilbild_kennzahlen_nehmen_von_der_anlage_nur_die_inbetriebnahme():
    """kennzahlen() liefert die Werte für Folien und Teilbild: von der Anlage nur die Inbetriebnahme
    (Zeitraum, Lücke im Sonnenjahr), nie Name, Ort, ID, Leistung oder Koordinaten."""
    text = (STATIC / "js" / "rueckblick.js").read_text(encoding="utf-8")
    kennzahlen = _funktion(text, "function kennzahlen(")
    assert set(re.findall(r"\banlage\??\.(\w+)", kennzahlen)) == {"inbetriebnahme"}
    sonnenjahr = _funktion(text, "function sonnenjahr(")
    assert not re.search(r"\banlage\b|\bname\b|\bort\b|breitengrad|laengengrad", sonnenjahr)
