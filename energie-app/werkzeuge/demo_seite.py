#!/usr/bin/env python3
"""Baut die klickbare Demo der Energie-App: eine statische Seite, die ohne Server läuft.

Die Demo zeigt die echte App (Dateien aus static/) mit den Antworten des Demo-Servers
(DATENQUELLE=demo, Anlagen demo-1 bis demo-3, Zugang demo/demo). Dieses Skript nimmt die
Antworten über die echte API auf (TestClient, gleiche Wege wie im Betrieb) und legt sie neben
die App. demo/demo-api.js beantwortet dann die Abrufe der App (/api/…) aus diesen Aufnahmen.
Ändern (Einstellungen, Einladungen, Freunde entfernen, Wallbox) spielt demo-api.js im Browser
nach, ab jedem Laden neu; die Datenbank der Aufnahme liegt in einem temporären Ordner.

Zeit: Die Uhr der Seite beginnt beim Öffnen an einem festen Zeitpunkt (Szenario „Mittag“ oder
„Abend“ am gewählten Tag) und läuft von dort weiter. Aufgenommen wird FENSTER_MINUTEN lang
minutengenau wie bei einem laufenden Server samt Zwischenspeicher; danach startet die Seite neu.
Vergangene Tage, Monate und Jahre sind fest (alle Tage seit der Inbetriebnahme, je Monat eine
Datei, die die Seite erst lädt, wenn sie gebraucht wird).

Nur erfundene Demo-Werte, keine Kundendaten, keine Zugangsdaten (der Sitzungsschlüssel ist zufällig
und verlässt das Skript nicht).

Aufruf im Ordner energie-app:
    python werkzeuge/demo_seite.py --ziel /tmp/fixpv-demo [--datum 2026-12-21]
Das Ergebnis ist ein Ordner mit index.html (Vorschau im Handy-Rahmen) und app.html (die App).
Zum Ansehen genügt jeder Dateiserver, z. B. `python -m http.server -d /tmp/fixpv-demo`.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

APP = Path(__file__).resolve().parent.parent          # energie-app
STATIC = APP / "static"
VORLAGEN = Path(__file__).resolve().parent / "demo"   # index.html und demo-api.js der Demo
sys.path.insert(0, str(APP))

# Wie in tests/conftest.py: Einstellungen aus der Shell (z. B. DATENQUELLE=huawei, echte Kunden)
# dürfen die Aufnahme nicht verfälschen. Vor dem ersten Import von `energie` entfernen.
_EINSTELLUNGEN = ("DATENQUELLE", "HUAWEI_BASIS_URL", "HUAWEI_BENUTZER", "HUAWEI_PASSWORT", "ENERGIE_SECRET",
                  "COOKIE_SECURE", "SITZUNG_TAGE", "ENERGIE_KUNDEN", "ZEITZONE",
                  "BEZUGSPREIS_EUR_KWH", "EINSPEISEVERGUETUNG_EUR_KWH", "CO2_KG_KWH", "CO2_QUELLE",
                  "NACHBARSTROM_URL", "VERLAUF_MONATE_JE_TAG",
                  # Gemeinschaft (B2): Namen aus VERTRAG-GEMEINSCHAFT.md Abschnitt 2
                  "DATEN_ORDNER", "VERGLEICH_STANDARD", "GEA_QUELLE", "GEA_ZUORDNUNG", "GEA_ORDNER", "GEA_URL",
                  "GEA_TOKEN", "SMARTASSISTANT_FOERDERUNG_TEXT", "SMARTASSISTANT_FOERDERUNG_QUELLE",
                  "SMARTASSISTANT_FOERDERUNG_BIS", "KONTINGENT_BASIS_TAG", "KONTINGENT_STEUERUNG_TAG",
                  "KONTINGENT_BASIS_RESERVE", "KONTINGENT_STEUERUNG_RESERVE", "TOKEN_SCHLUESSEL",
                  "HUAWEI_OAUTH_CLIENT_ID", "HUAWEI_OAUTH_CLIENT_SECRET", "HUAWEI_OAUTH_AUTORISIERUNG_URL",
                  "HUAWEI_OAUTH_TOKEN_URL", "HUAWEI_OAUTH_RUECKRUF_URL")
for _name in list(os.environ):
    if _name in _EINSTELLUNGEN or _name.startswith("KONTAKT_"):
        del os.environ[_name]

from fastapi.testclient import TestClient  # noqa: E402

from energie import config, datenbank  # noqa: E402
from energie.cache import DatenquelleMitCache, Zwischenspeicher  # noqa: E402
from energie.demo import DemoDatenquelle  # noqa: E402
from energie.main import erstelle_app  # noqa: E402

WIEN = config.ZEITZONE
DEMO = {"benutzer": "demo", "passwort": "demo"}
SZENARIEN = {"mittag": (13, 30), "abend": (19, 30)}
FENSTER_MINUTEN = 180
# Was die App zu einer Anlage laufend abfragt (der Tag und der Monat sind die von heute)
LAUFEND = ("live", "tag", "monat", "einblicke", "meldungen", "jahr")
# Gemeinschaft (B2): feste Antworten ohne Anlage; dazu je Anlage mit Ladestation die Zeitleiste <id>/wallbox
FEST = ("/api/ich", "/api/anlagen", "/api/kontakt", "/api/gesundheit", "/api/einstellungen", "/api/freunde",
        "/api/huawei/verbindung")
# Spalten eines Tagesverlaufs in der Reihenfolge des Servers (modelle.Zeitpunkt)
PUNKT_FELDER = ("pv_kw", "haus_kw", "netz_bezug_kw", "netz_einspeisung_kw", "speicher_soc", "wallbox_kw")
# Bilder, die app.html, die Story und index.html brauchen (die übrigen gehören zum Manifest)
ICONS = ("favicon-32.png", "favicon-64.png", "apple-touch-icon.png", "logo-dunkel.png")


class Fehler(SystemExit):
    pass


# ============================================================================ Server und Uhr

class Uhr:
    """Virtuelle Zeit für App, Demo-Datenquelle und Zwischenspeicher (wie ein laufender Server)."""

    def __init__(self, jetzt: datetime) -> None:
        self.jetzt = jetzt

    def __call__(self) -> datetime:
        return self.jetzt

    def sekunden(self) -> float:
        return self.jetzt.timestamp()


def einstellen() -> None:
    config.DATENQUELLE = "demo"
    config.KUNDEN_JSON = ""
    config.COOKIE_SECURE = True
    config.ENERGIE_SECRET = secrets.token_urlsafe(48)   # nur für diese Aufnahme
    # Gemeinschaft (B2): Datenbank der Aufnahme (Demo-Freunde, Kontingent) in einem temporären Ordner, nie
    # ./daten im Repo; am Ende geschlossen und gelöscht (atexit: zuletzt angemeldet, zuerst ausgeführt)
    ordner = Path(tempfile.mkdtemp(prefix="fixpv-demo-daten-"))
    config.DATEN_ORDNER = ordner / "daten"
    datenbank.zuruecksetzen()
    atexit.register(shutil.rmtree, ordner, ignore_errors=True)
    atexit.register(datenbank.zuruecksetzen)


def server(uhr: Uhr, quelle: DemoDatenquelle) -> TestClient:
    """App wie im Betrieb, aber Zwischenspeicher und Datenquelle laufen auf der virtuellen Uhr."""
    config.jetzt = uhr
    app = erstelle_app(datenquelle=quelle)
    app.state.quelle = DatenquelleMitCache(quelle, speicher=Zwischenspeicher(uhr=uhr.sekunden),
                                           monate_je_tag=config.VERLAUF_MONATE_JE_TAG)
    return TestClient(app, base_url="https://testserver")   # Sitzungs-Cookie ist "Secure"


def hole(client: TestClient, pfad: str, status: int = 200):
    antwort = client.get(pfad)
    if antwort.status_code != status:
        raise Fehler(f"{pfad}: erwartet {status}, bekommen {antwort.status_code} {antwort.text[:300]}")
    return antwort.json()


def anmelden(client: TestClient) -> dict:
    antwort = client.post("/api/login", json=DEMO)
    if antwort.status_code != 200:
        raise Fehler(f"Anmeldung: {antwort.status_code} {antwort.text[:300]}")
    return antwort.json()


def pfad(anlage: str, art: str, heute: date | None = None) -> str:
    if art == "tag":
        return f"/api/anlagen/{anlage}/tag?datum={heute.isoformat()}"
    if art == "monat":
        return f"/api/anlagen/{anlage}/monat?jahr={heute.year}&monat={heute.month}"
    if art == "jahr":
        return f"/api/anlagen/{anlage}/jahr?jahr={heute.year}"
    return f"/api/anlagen/{anlage}/{art}"


# ============================================================================ Verdichten
# Die Seite lädt die Aufnahmen als JSON. Zwei verlustfreie Formen halten sie klein; demo-api.js
# packt sie wieder aus, und dieses Skript prüft jede Aufnahme gegen das Original.

ZEILEN, SCHLUESSEL = "§z", "§k"


def verdichten(wert):
    """Listen gleich gebauter Objekte als Tabelle: {"§k": [Schlüssel], "§z": [[Werte] …]}."""
    if isinstance(wert, list):
        if len(wert) >= 3 and all(isinstance(x, dict) for x in wert):
            schluessel = list(wert[0])
            if all(list(x) == schluessel for x in wert):
                return {SCHLUESSEL: schluessel, ZEILEN: [[verdichten(x[k]) for k in schluessel] for x in wert]}
        return [verdichten(x) for x in wert]
    if isinstance(wert, dict):
        return {k: verdichten(v) for k, v in wert.items()}
    return wert


def entpacken(wert):
    """Gegenstück zu verdichten() (wie in demo-api.js)."""
    if isinstance(wert, list):
        return [entpacken(x) for x in wert]
    if isinstance(wert, dict):
        if SCHLUESSEL in wert:
            return [dict(zip(wert[SCHLUESSEL], (entpacken(x) for x in zeile))) for zeile in wert[ZEILEN]]
        return {k: entpacken(v) for k, v in wert.items()}
    return wert


def _stellen(werte: list) -> int:
    """Kleinste Zahl von Nachkommastellen, mit der alle Werte als ganze Zahlen exakt zurückkommen."""
    zahlen = [w for w in werte if w is not None]
    for stellen in range(7):
        faktor = 10 ** stellen
        if all(round(w * faktor) / faktor == w for w in zahlen):
            return stellen
    raise Fehler("Werte mit mehr als 6 Nachkommastellen, Tagesverlauf lässt sich nicht verdichten")


def zeit_wien(sekunden: int) -> str:
    """Zeitpunkt wie der Server ihn schreibt (Wiener Ortszeit mit Versatz), wie zeitWien() in demo-api.js."""
    return datetime.fromtimestamp(sekunden, WIEN).isoformat()


def tag_verdichten(tag: dict) -> dict:
    """Tagesverlauf mit Zeitachse (Beginn, Schritt, Anzahl) und ganzzahligen Spalten."""
    punkte = tag["punkte"]
    if any(list(p) != ["zeit", *PUNKT_FELDER] for p in punkte):
        raise Fehler(f"Tagesverlauf {tag['datum']}: unerwartete Felder")
    sekunden = [int(datetime.fromisoformat(p["zeit"]).timestamp()) for p in punkte]
    schritt = sekunden[1] - sekunden[0] if len(sekunden) > 1 else 300
    if all(b - a == schritt for a, b in zip(sekunden, sekunden[1:])):
        zeit = {"achse": [sekunden[0] if sekunden else 0, schritt, len(sekunden)]}   # Beginn, Schritt, Anzahl
    else:
        zeit = {"zeiten": sekunden}
    spalten = {}
    for feld in PUNKT_FELDER:
        werte = [p[feld] for p in punkte]
        if all(w is None for w in werte):
            spalten[feld] = None
            continue
        stellen = _stellen(werte)
        spalten[feld] = [stellen, [None if w is None else round(w * 10 ** stellen) for w in werte]]
    return {"datum": tag["datum"], **zeit, "spalten": spalten, "bilanz": tag["bilanz"]}


def tag_entpacken(kompakt: dict, anzahl: int | None = None) -> dict:
    """Gegenstück zu tag_verdichten() (wie tagAus() in demo-api.js); `anzahl`: nur die ersten Punkte."""
    if "achse" in kompakt:
        beginn, schritt, n = kompakt["achse"]
        sekunden = [beginn + i * schritt for i in range(n)]
    else:
        sekunden = kompakt["zeiten"]
    if anzahl is not None:
        sekunden = sekunden[:anzahl]
    punkte = []
    for i, s in enumerate(sekunden):
        punkt = {"zeit": zeit_wien(s)}
        for feld in PUNKT_FELDER:
            spalte = kompakt["spalten"][feld]
            if spalte is None:
                punkt[feld] = None
            else:
                roh = spalte[1][i]
                punkt[feld] = None if roh is None else roh / 10 ** spalte[0]
        punkte.append(punkt)
    return {"datum": kompakt["datum"], "punkte": punkte, "bilanz": kompakt["bilanz"]}


def gleich(a, b) -> bool:
    """Gleich wie JSON (1 und 1.0 sind dieselbe Zahl)."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True) or a == b


def pruefe(original, wieder, was: str) -> None:
    if not gleich(original, wieder):
        raise Fehler(f"{was}: verdichtete Fassung weicht vom Original ab")


# ============================================================================ Aufnahmen

def nimm_vergangenes_auf(heute: date) -> tuple[dict, dict, dict]:
    """Alles vor heute: Tagesverläufe (je Anlage und Monat), Monate bis zum Vormonat, Vorjahre.

    Je Monat ein frischer Zwischenspeicher, sonst hielte der Speicher alle Tagesverläufe zugleich.
    """
    uhr = Uhr(datetime(heute.year, heute.month, heute.day, 12, 0, tzinfo=WIEN))
    quelle = DemoDatenquelle()
    erster = server(uhr, quelle)
    anmelden(erster)
    anlagen = hole(erster, "/api/anlagen")
    tage: dict[str, dict] = {}       # "demo-1/2026-11" -> {datum: kompakter Tag}
    monate: dict[str, dict] = {}     # "demo-1" -> {"2026-11": Monat}
    jahre: dict[str, dict] = {}      # "demo-1" -> {"2025": Rückblick}
    for anlage in anlagen:
        aid = anlage["id"]
        seit = date.fromisoformat(anlage["inbetriebnahme"])
        monate[aid], jahre[aid] = {}, {}
        jahr, monat = seit.year, seit.month
        while (jahr, monat) <= (heute.year, heute.month):
            client = server(uhr, quelle)
            client.cookies = erster.cookies
            kennung = f"{jahr}-{monat:02d}"
            tag = max(seit, date(jahr, monat, 1))
            datei: dict[str, dict] = {}
            while tag < heute and (tag.year, tag.month) == (jahr, monat):
                verlauf = hole(client, f"/api/anlagen/{aid}/tag?datum={tag.isoformat()}")
                kompakt = tag_verdichten(verlauf)
                pruefe(verlauf, tag_entpacken(kompakt), f"{aid} {tag}")
                datei[tag.isoformat()] = kompakt
                tag += timedelta(days=1)
            if datei:
                tage[f"{aid}/{kennung}"] = datei
            if (jahr, monat) < (heute.year, heute.month):
                verlauf = hole(client, f"/api/anlagen/{aid}/monat?jahr={jahr}&monat={monat}")
                monate[aid][kennung] = verdichten(verlauf)
                pruefe(verlauf, entpacken(monate[aid][kennung]), f"{aid} Monat {kennung}")
            jahr, monat = (jahr + 1, 1) if monat == 12 else (jahr, monat + 1)
        for j in range(seit.year, heute.year):
            rueckblick = hole(erster, f"/api/anlagen/{aid}/jahr?jahr={j}")
            jahre[aid][str(j)] = verdichten(rueckblick)
            pruefe(rueckblick, entpacken(jahre[aid][str(j)]), f"{aid} Jahr {j}")
        print(f"  {aid}: {sum(len(v) for k, v in tage.items() if k.startswith(aid + '/'))} Tage, "
              f"{len(monate[aid])} Monate, {len(jahre[aid])} Vorjahre", flush=True)
    return tage, monate, jahre


def nimm_festes_auf(heute: date) -> dict:
    """Antworten, die nicht von der Uhrzeit abhängen, und die Fehlertexte des Servers."""
    uhr = Uhr(datetime(heute.year, heute.month, heute.day, 12, 0, tzinfo=WIEN))
    client = server(uhr, DemoDatenquelle())
    texte = {
        "nichtAngemeldet": hole(client, "/api/ich", 401)["detail"],
        "falscheAnmeldung": client.post("/api/login", json={"benutzer": "demo", "passwort": "falsch"}).json()["detail"],
    }
    login = anmelden(client)
    morgen = heute + timedelta(days=1)
    naechster = (heute.year + 1, 1) if heute.month == 12 else (heute.year, heute.month + 1)
    texte |= {
        "nichtGefunden": hole(client, "/api/anlagen/gibt-es-nicht/live", 404)["detail"],
        "tagZukunft": hole(client, f"/api/anlagen/demo-1/tag?datum={morgen}", 422)["detail"],
        "tagFrueh": hole(client, "/api/anlagen/demo-1/tag?datum=2001-01-01", 422)["detail"],
        "monatZukunft": hole(client, f"/api/anlagen/demo-1/monat?jahr={naechster[0]}&monat={naechster[1]}", 422)["detail"],
        "monatFrueh": hole(client, "/api/anlagen/demo-1/monat?jahr=2001&monat=1", 422)["detail"],
        "jahrZukunft": hole(client, f"/api/anlagen/demo-1/jahr?jahr={heute.year + 1}", 422)["detail"],
        "jahrFrueh": hole(client, "/api/anlagen/demo-1/jahr?jahr=2001", 422)["detail"],
    }
    texte |= gemeinschaft_texte(client)
    abmelden = client.post("/api/logout").json()
    hole(client, "/api/ich", 401)   # nach dem Abmelden wieder abgemeldet
    return {"login": login, "logout": abmelden, "texte": texte}


def gemeinschaft_texte(client: TestClient) -> dict:
    """Gemeinschaft (B2): Fehlertexte für Einstellungen, Freunde, Wallbox und FusionSolar (VERTRAG-GEMEINSCHAFT
    7.7), gemessen am Server. Die Einladungen dafür werden wieder gelöscht, Wallbox-Versuche zählen nicht."""
    def detail(methode: str, ziel: str, status: int, koerper=None) -> str:
        antwort = client.request(methode, ziel, json=koerper)
        if antwort.status_code != status:
            raise Fehler(f"{methode} {ziel}: erwartet {status}, bekommen {antwort.status_code} {antwort.text[:300]}")
        return antwort.json()["detail"]

    einstellungen = hole(client, "/api/einstellungen")
    texte = {
        "anzeigename": detail("PUT", "/api/einstellungen", 422, einstellungen | {"anzeigename": "x"}),
        "fremdeAnlage": detail("PUT", "/api/einstellungen", 422, einstellungen | {"freunde_anlagen": ["gibt-es-nicht"]}),
        "einladungUngueltig": detail("POST", "/api/freunde/einladung/pruefen", 404, {"code": "A" * 24}),
        "einladungWeg": detail("DELETE", "/api/freunde/einladungen/000000000000", 404),
        "freundschaftWeg": detail("DELETE", "/api/freunde/gibt-es-nicht", 404),
    }
    neu = [client.post("/api/freunde/einladungen") for _ in range(10)]
    if any(antwort.status_code != 201 for antwort in neu):
        raise Fehler(f"Einladungen: {[antwort.status_code for antwort in neu]}")
    texte["einladungenVoll"] = detail("POST", "/api/freunde/einladungen", 409)
    texte["eigeneEinladung"] = detail("POST", "/api/freunde/einladung/pruefen", 422, {"code": neu[0].json()["code"]})
    for antwort in neu:
        if client.delete(f"/api/freunde/einladungen/{antwort.json()['id']}").status_code != 204:
            raise Fehler("Einladung ließ sich nicht löschen")
    if hole(client, "/api/freunde")["einladungen"] or hole(client, "/api/einstellungen") != einstellungen:
        raise Fehler("Messen der Fehlertexte hat Spuren hinterlassen")

    anlagen = hole(client, "/api/anlagen")
    mit = next(a["id"] for a in anlagen if a.get("hat_ladestation"))
    ohne = next(a["id"] for a in anlagen if not a.get("hat_ladestation"))
    nenn = hole(client, f"/api/anlagen/{mit}/wallbox")["nennleistung_kw"]
    ziel = f"/api/anlagen/{mit}/wallbox/einstellungen"
    texte |= {
        "keineWallbox": detail("GET", f"/api/anlagen/{ohne}/wallbox", 404),
        "wallboxLademodus": detail("PUT", ziel, 422, {"modus": "turbo", "max_leistung_kw": nenn}),
        "wallboxHoechstleistung": detail("PUT", ziel, 422, {"modus": "sofort", "max_leistung_kw": 0}),
        "wallboxMindestleistung": detail("PUT", ziel, 422, {"modus": "sonne_netz", "max_leistung_kw": nenn,
                                                             "min_leistung_kw": 0}),
        "wallboxViertelstunde": detail("PUT", ziel, 422, {"modus": "zeitplan", "max_leistung_kw": nenn,
                                                           "zeitplan_beginn": "22:10", "zeitplan_ende": "06:00"}),
        "wallboxGleicheZeit": detail("PUT", ziel, 422, {"modus": "zeitplan", "max_leistung_kw": nenn,
                                                         "zeitplan_beginn": "22:00", "zeitplan_ende": "22:00"}),
        "wallboxZielenergie": detail("PUT", ziel, 422, {"modus": "sofort", "max_leistung_kw": nenn, "ziel_kwh": 0}),
        "huaweiNichtEingerichtet": detail("POST", "/api/huawei/verbindung/start", 409),
    }
    # 429 ohne Verbrauch: einen Augenblick lang ist die Grenze gleich der Reserve (für die App bleibt nichts)
    grenze = config.KONTINGENT_STEUERUNG_TAG
    config.KONTINGENT_STEUERUNG_TAG = config.KONTINGENT_STEUERUNG_RESERVE
    try:
        texte["wallboxKeineAenderung"] = detail("PUT", ziel, 429, {"modus": "sonne", "max_leistung_kw": nenn})
    finally:
        config.KONTINGENT_STEUERUNG_TAG = grenze
    if hole(client, f"/api/anlagen/{mit}/wallbox")["kontingent"]["verbraucht"] != 0:
        raise Fehler("Messen der Wallbox-Texte hat das Kontingent verbraucht")
    return texte


def nimm_szenario_auf(heute: date, stunde: int, minute: int) -> dict:
    """Ein laufender Server ab dem Startzeitpunkt, FENSTER_MINUTEN lang jede Minute alle Abrufe.

    Gespeichert wird je Abruf nur, wenn sich die Antwort ändert (Zeitleiste [ab Millisekunde, Antwort]).
    Die Tagesverläufe von heute wachsen nur hinten an: Sie verweisen auf eine Reihe je Anlage.
    """
    start = datetime(heute.year, heute.month, heute.day, stunde, minute, tzinfo=WIEN)
    uhr = Uhr(start)
    leisten: dict[str, list] = {}
    heute_voll: dict[str, dict] = {}
    with server(uhr, DemoDatenquelle()) as client:   # mit Lebenszyklus: Vorwärmen wie nach dem Start
        anmelden(client)
        fest = {p: hole(client, p) for p in FEST}
        anlagen = [a["id"] for a in fest["/api/anlagen"]]
        ladestationen = [a["id"] for a in fest["/api/anlagen"] if a.get("hat_ladestation")]
        for schritt in range(FENSTER_MINUTEN + 1):
            uhr.jetzt = start + timedelta(minutes=schritt)
            ms = int(uhr.jetzt.timestamp() * 1000)
            for aid in anlagen:
                arten = LAUFEND + (("wallbox",) if aid in ladestationen else ())
                for art in arten:
                    antwort = hole(client, pfad(aid, art, heute))
                    leiste = leisten.setdefault(f"{aid}/{art}", [])
                    if not leiste or not gleich(leiste[-1][1], antwort):
                        leiste.append([ms, antwort])
    # Tagesverläufe von heute: Reihe bis zum Ende des Fensters, Einträge verweisen auf ihren Anfang
    for aid in anlagen:
        leiste = leisten[f"{aid}/tag"]
        voll = leiste[-1][1]
        heute_voll[aid] = tag_verdichten(voll)
        for eintrag in leiste:
            original = eintrag[1]
            n = len(original["punkte"])
            pruefe(original["punkte"], voll["punkte"][:n], f"{aid} heute ({n} Punkte)")
            eintrag[1] = {"§heute": n, "bilanz": original["bilanz"]}
            pruefe(original, tag_entpacken(heute_voll[aid], n) | {"bilanz": original["bilanz"]}, f"{aid} heute")
        for art in ("monat", "einblicke", "meldungen", "jahr", "live") + (("wallbox",) if aid in ladestationen else ()):
            for eintrag in leisten[f"{aid}/{art}"]:
                kompakt = verdichten(eintrag[1])
                pruefe(eintrag[1], entpacken(kompakt), f"{aid} {art}")
                eintrag[1] = kompakt
    pruefe_einblicke(leisten)
    return {"start": int(start.timestamp() * 1000), "fest": fest, "heute": heute_voll, "leisten": leisten}


def pruefe_einblicke(leisten: dict) -> None:
    """Vorläufige Einblicke (ältere Monate fehlen noch) gehören nicht in die Demo."""
    for name, leiste in leisten.items():
        if name.endswith("/einblicke"):
            for _, antwort in leiste:
                hinweis = entpacken(antwort).get("annahmen", {}).get("hinweis", "")
                if "noch geladen" in hinweis:
                    raise Fehler(f"{name}: Einblicke sind vorläufig ({hinweis})")


# ============================================================================ Seite bauen

def ersetze_einmal(text: str, alt: str, neu: str, datei: str) -> str:
    anzahl = text.count(alt)
    if anzahl != 1:
        raise Fehler(f"{datei}: {alt!r} kommt {anzahl}-mal vor (erwartet genau einmal). App geändert? Skript anpassen.")
    return text.replace(alt, neu)


def app_html() -> str:
    """static/index.html als app.html: Pfade relativ, ohne Manifest, Demo-Antworten vor der App."""
    text = (STATIC / "index.html").read_text(encoding="utf-8")
    text = ersetze_einmal(text, '  <link rel="manifest" href="/manifest.webmanifest">\n', "", "index.html")
    text = ersetze_einmal(text, '<script type="module" src="/static/app.js"></script>',
                          '<script src="demo/demo-api.js"></script>\n  '
                          '<script type="module" src="/static/app.js"></script>', "index.html")
    text = text.replace('"/static/', '"')
    rest = re.findall(r'(?:href|src|srcset)="/[^"]*"', text)
    if rest:
        raise Fehler(f"index.html: noch absolute Pfade: {rest}")
    return text


def app_js() -> str:
    text = (STATIC / "app.js").read_text(encoding="utf-8")
    text = ersetze_einmal(text, "const RUECKBLICK_CSS = '/static/css/rueckblick.css';",
                          "const RUECKBLICK_CSS = new URL('css/rueckblick.css', document.baseURI).pathname;", "app.js")
    # Kein Service Worker (in der Vorschau nicht erlaubt) und kein Hinweis „Zum Home-Bildschirm“
    text = ersetze_einmal(text, "async function registriereServiceWorker() {\n",
                          "async function registriereServiceWorker() {\n  return;   // Demo ohne Service Worker\n", "app.js")
    text = ersetze_einmal(text, "function istIosSafari() {\n",
                          "function istIosSafari() {\n  return false;   // Demo: kein Hinweis „Zum Home-Bildschirm“\n", "app.js")
    rest = [z.strip() for z in text.splitlines()
            if ("'/static/" in z or '"/static/' in z) and "sw.js" not in z]   # sw.js: abgeschaltet
    if rest:
        raise Fehler(f"app.js: noch Pfade unter /static/: {rest}")
    return text


def app_css() -> str:
    text = (STATIC / "app.css").read_text(encoding="utf-8")
    text = ersetze_einmal(text, 'url("/static/fonts/inter-variabel.woff2")', 'url("fonts/inter-variabel.woff2")', "app.css")
    return text


def rueckblick_js() -> str:
    # Herunterladen geht in der Vorschau nicht: demo-api.js zeigt das Teilbild stattdessen an.
    text = (STATIC / "js" / "rueckblick.js").read_text(encoding="utf-8")
    text = ersetze_einmal(text, "melde('Bild gespeichert.');", "melde('Bild geöffnet.');", "rueckblick.js")
    # Logo fürs Teilbild mit CORS laden: In einer Sandbox ohne eigenen Ursprung wäre die Leinwand sonst
    # „verschmutzt“ und das Bild ließe sich nicht erzeugen (dort lädt ohnehin alles nur mit CORS).
    return ersetze_einmal(text, "    const bild = new Image();\n",
                          "    const bild = new Image();\n    bild.crossOrigin = 'anonymous';\n", "rueckblick.js")


def schreibe_json(ziel: Path, daten) -> int:
    ziel.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(daten, ensure_ascii=False, separators=(",", ":"))
    ziel.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def datum_lang(tag: date) -> str:
    wochentage = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
    monate = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
              "Oktober", "November", "Dezember")
    return f"{wochentage[tag.weekday()]}, {tag.day}. {monate[tag.month - 1]} {tag.year}"


def baue(ziel: Path, heute: date) -> None:
    if ziel.exists():
        if not (ziel / "app.html").exists() and any(ziel.iterdir()):
            raise Fehler(f"{ziel} ist nicht leer und keine frühere Demo. Bitte anderen Ordner wählen.")
        shutil.rmtree(ziel)
    ziel.mkdir(parents=True)

    print("Vergangene Tage, Monate und Jahre aufnehmen …", flush=True)
    tage, monate, jahre = nimm_vergangenes_auf(heute)
    print("Festes und Fehlertexte aufnehmen …", flush=True)
    fest = nimm_festes_auf(heute)
    szenarien = {}
    for name, (stunde, minute) in SZENARIEN.items():
        print(f"Szenario {name} ({stunde:02d}:{minute:02d}, {FENSTER_MINUTEN} min) aufnehmen …", flush=True)
        szenarien[name] = nimm_szenario_auf(heute, stunde, minute)

    groessen = {}
    erstes = szenarien["mittag"]
    basis = {
        "datum": heute.isoformat(),
        "fensterMs": FENSTER_MINUTEN * 60_000,
        "szenarien": {name: s["start"] for name, s in szenarien.items()},
        "fest": erstes["fest"] | {"login": fest["login"], "logout": fest["logout"]},
        "texte": fest["texte"],
        "monate": monate,
        "jahre": jahre,
        "tage": sorted(tage),            # welche Monatsdateien es gibt
    }
    groessen["demo/basis.json"] = schreibe_json(ziel / "demo" / "basis.json", basis)
    for name, s in szenarien.items():
        if s["fest"] != erstes["fest"]:
            raise Fehler(f"Szenario {name}: feste Antworten weichen ab")
        groessen[f"demo/szenario-{name}.json"] = schreibe_json(
            ziel / "demo" / f"szenario-{name}.json", {"start": s["start"], "heute": s["heute"], "leisten": s["leisten"]})
    tage_gesamt = 0
    for kennung, datei in tage.items():
        aid, monat = kennung.split("/")
        tage_gesamt += schreibe_json(ziel / "demo" / "tage" / f"{aid}-{monat}.json", datei)
    groessen[f"demo/tage/ ({len(tage)} Dateien)"] = tage_gesamt

    # App-Dateien (ohne Service Worker und Manifest)
    for unterordner in ("css", "js", "fonts"):
        shutil.copytree(STATIC / unterordner, ziel / unterordner)
    (ziel / "icons").mkdir()
    for name in ICONS:
        shutil.copy2(STATIC / "icons" / name, ziel / "icons" / name)
    shutil.copy2(STATIC / "logo.png", ziel / "logo.png")
    (ziel / "app.html").write_text(app_html(), encoding="utf-8")
    (ziel / "app.js").write_text(app_js(), encoding="utf-8")
    (ziel / "app.css").write_text(app_css(), encoding="utf-8")
    (ziel / "js" / "rueckblick.js").write_text(rueckblick_js(), encoding="utf-8")
    meta = {"datum": basis["datum"], "fensterMs": basis["fensterMs"], "szenarien": basis["szenarien"]}
    skript = (VORLAGEN / "demo-api.js").read_text(encoding="utf-8")
    skript = ersetze_einmal(skript, "/*@@META@@*/ null", json.dumps(meta), "demo-api.js")
    (ziel / "demo" / "demo-api.js").write_text(skript, encoding="utf-8")
    seite = (VORLAGEN / "index.html").read_text(encoding="utf-8")
    seite = ersetze_einmal(seite, "{{DATUM}}", datum_lang(heute), "Vorlage index.html")
    (ziel / "index.html").write_text(seite, encoding="utf-8")

    print("Fertig:", ziel)
    for name, groesse in groessen.items():
        print(f"  {name}: {groesse / 1024:,.0f} KB")
    gesamt = sum(f.stat().st_size for f in ziel.rglob("*") if f.is_file())
    anzahl = sum(1 for f in ziel.rglob("*") if f.is_file())
    print(f"  insgesamt {anzahl} Dateien, {gesamt / 1024 / 1024:,.1f} MB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--ziel", type=Path, required=True, help="Ausgabeordner (wird neu angelegt)")
    parser.add_argument("--datum", type=date.fromisoformat, default=None,
                        help="Tag der Demo (Standard: heute in Wien)")
    args = parser.parse_args()
    einstellen()
    heute = args.datum or datetime.now(WIEN).date()
    baue(args.ziel.resolve(), heute)


if __name__ == "__main__":
    main()
