"""FIX PV Energie-App: HTTP-API (siehe VERTRAG.md) und Auslieferung der App (PWA).

Start im Ordner energie-app:  uvicorn energie.main:app
Alle /api/anlagen…-Endpunkte brauchen eine Anmeldung (auth.py), sonst 401.
Fremde oder unbekannte Anlage → 404, Datum, Monat oder Jahr in der Zukunft → 422,
Datenquelle gestört → 503. Die Datenquelle wird nur über den Zwischenspeicher gefragt.
Einblicke und Jahresrückblick (VERTRAG-WOW.md) rechnet energie/einblicke.py.

Schutz (Abschnitt "Sicherheit" unten): Sicherheits-Header mit CSP für alle Antworten,
ändernde Anfragen fremder Seiten → 403, Anfrage-Körper über 16 KiB → 413, 422 ohne Echo der
Eingabe. API-Doku (/docs, /redoc, /openapi.json) nur im Demo-Modus.
"""
import asyncio
import contextlib
import logging
import mimetypes
from collections.abc import Awaitable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders

from . import auth, config
from . import datenbank, einstellungen, freunde, wallbox  # Gemeinschaft (B2): Speicher, Einstellungen, Freunde, Wallbox
from .huawei import oauth  # Gemeinschaft (B3): FusionSolar-Freigabe je Eigentümer (OAuth)
from .cache import DatenquelleMitCache
from .datenquelle import Datenquelle, datenquelle_aus_config
from .einblicke import VerlaufUnvollstaendig
from .einblicke import einblicke_filtern, rueckblick_filtern  # Gemeinschaft (B1): Filter je Kunde (6.3)
from . import vergleich  # Gemeinschaft (B1): Wochenlauf des anonymen Vergleichs (5.2 Nr. 4)
from .modelle import Anlage, Einblicke, Jahresrueckblick, LiveWerte, Meldung, Monatsverlauf, Tagesverlauf

STATIC = Path(__file__).resolve().parent.parent / "static"

NICHT_GEFUNDEN = "Diese Anlage wurde nicht gefunden."
NICHT_ERREICHBAR = "Die Anlagendaten sind gerade nicht abrufbar. Bitte versuchen Sie es später noch einmal."
FREMDE_SEITE = "Anfrage von einer fremden Seite abgelehnt."
ZU_GROSS = "Die Anfrage ist zu groß."

# Mit "nosniff" (unten) führt der Browser Skripte und Stile nur mit passendem Typ aus. Python nimmt
# die Typen teils vom System (unter Windows aus der Registry, dort mitunter .js -> text/plain).
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/manifest+json", ".webmanifest")

log = logging.getLogger(__name__)
T = TypeVar("T")


# ------------------------------------------------------------------ Abhängigkeiten

def _mit_cache(datenquelle: Datenquelle) -> DatenquelleMitCache:
    """Zwischenspeicher vor der Datenquelle; im Huawei-Modus holt er Vormonate sparsam nach."""
    return DatenquelleMitCache(datenquelle, monate_je_tag=config.VERLAUF_MONATE_JE_TAG)


async def _quelle(request: Request) -> DatenquelleMitCache:
    """Datenquelle samt Zwischenspeicher. Entsteht beim Start, ohne Lifespan (Tests) beim ersten Aufruf."""
    quelle = request.app.state.quelle
    if quelle is None:
        quelle = request.app.state.quelle = _mit_cache(datenquelle_aus_config())
    return quelle


Quelle = Annotated[DatenquelleMitCache, Depends(_quelle)]
AngemeldeterKunde = Annotated[auth.Kunde, Depends(auth.angemeldeter_kunde)]


async def _eigene_anlage(anlage_id: str, kunde: AngemeldeterKunde) -> str:
    # Fremde Anlagen wie unbekannte behandeln: von außen nicht erkennbar, ob es sie gibt.
    if not kunde.sieht(anlage_id):
        raise HTTPException(404, NICHT_GEFUNDEN)
    return anlage_id


EigeneAnlage = Annotated[str, Depends(_eigene_anlage)]


async def _abrufen(aufruf: Awaitable[T], anlage_id: str | None = None) -> T:
    """Fehler der Datenquelle in HTTP-Antworten übersetzen."""
    try:
        return await aufruf
    except KeyError:
        log.warning("Datenquelle kennt die Anlage %r nicht (Kundenzuordnung prüfen)", anlage_id)
        raise HTTPException(404, NICHT_GEFUNDEN) from None
    except HTTPException:
        raise
    except VerlaufUnvollstaendig as fehler:   # erwartet (Monate laden noch im Hintergrund): ohne Stacktrace
        log.warning("Verlauf noch unvollständig (Anlage %r): %s", anlage_id, fehler)
        raise HTTPException(503, NICHT_ERREICHBAR) from None
    except Exception:
        log.exception("Datenquelle gestört (Anlage %r)", anlage_id)
        raise HTTPException(503, NICHT_ERREICHBAR) from None


# ------------------------------------------------------------------ API

api = APIRouter(prefix="/api")


async def _inbetriebnahme(quelle: DatenquelleMitCache, anlage_id: str) -> date:
    """Inbetriebnahme der Anlage (aus dem 24-h-Zwischenspeicher der Anlagenliste)."""
    for anlage in await _abrufen(quelle.anlagen()):
        if anlage.id == anlage_id:
            return anlage.inbetriebnahme
    raise HTTPException(404, NICHT_GEFUNDEN)


@api.get("/anlagen")
async def anlagen(kunde: AngemeldeterKunde, quelle: Quelle) -> list[Anlage]:
    """Nur die Anlagen des angemeldeten Kunden."""
    return [a for a in await _abrufen(quelle.anlagen()) if kunde.sieht(a.id)]


@api.get("/anlagen/{anlage_id}/live")
async def live(anlage_id: EigeneAnlage, quelle: Quelle) -> LiveWerte:
    return await _abrufen(quelle.live(anlage_id), anlage_id)


@api.get("/anlagen/{anlage_id}/tag")
async def tag(anlage_id: EigeneAnlage, quelle: Quelle, datum: date | None = None) -> Tagesverlauf:
    """Tagesverlauf für `datum` (YYYY-MM-DD), Standard heute (Europe/Vienna)."""
    heute = quelle.jetzt().date()
    if datum is None:
        datum = heute
    elif datum > heute:
        raise HTTPException(422, "Das Datum liegt in der Zukunft.")
    elif datum < await _inbetriebnahme(quelle, anlage_id):
        # Schützt auch das Huawei-Abrufkontingent: sonst könnte ein Kunde beliebig alte Tage abfragen.
        raise HTTPException(422, "Für dieses Datum gibt es noch keine Daten.")
    return await _abrufen(quelle.tag(anlage_id, datum), anlage_id)


@api.get("/anlagen/{anlage_id}/monat")
async def monatsverlauf(anlage_id: EigeneAnlage, quelle: Quelle,
                        jahr: Annotated[int | None, Query(ge=2000, le=2100)] = None,
                        monat: Annotated[int | None, Query(ge=1, le=12)] = None) -> Monatsverlauf:
    """Monatsverlauf, Standard aktueller Monat."""
    heute = quelle.jetzt().date()
    jahr = heute.year if jahr is None else jahr
    monat = heute.month if monat is None else monat
    if (jahr, monat) > (heute.year, heute.month):
        raise HTTPException(422, "Der Monat liegt in der Zukunft.")
    start = await _inbetriebnahme(quelle, anlage_id)
    if (jahr, monat) < (start.year, start.month):
        raise HTTPException(422, "Für diesen Monat gibt es noch keine Daten.")
    return await _abrufen(quelle.monat(anlage_id, jahr, monat), anlage_id)


@api.get("/anlagen/{anlage_id}/meldungen")
async def meldungen(anlage_id: EigeneAnlage, quelle: Quelle) -> list[Meldung]:
    return await _abrufen(quelle.meldungen(anlage_id), anlage_id)


@api.get("/anlagen/{anlage_id}/einblicke")
async def einblicke(anlage_id: EigeneAnlage, quelle: Quelle, kunde: AngemeldeterKunde) -> Einblicke:
    """Ersparnis, CO2, Rekord, Serie, Abzeichen, Tipps, Speicher-Potenzial (alles geschätzt, mit Annahmen)."""
    ergebnis = await _abrufen(quelle.einblicke(anlage_id), anlage_id)
    # Gemeinschaft (B1): Stand der Stufen für Freunde merken (6.2), dann je Kunde filtern (6.3)
    try:
        freunde.stufen_merken(anlage_id, ergebnis.stufen)
    except Exception as fehler:  # noqa: BLE001 - die Einblicke kommen trotzdem
        log.warning("Stufen für Freunde nicht gemerkt (%s): %s", anlage_id, type(fehler).__name__)
    wahl = einstellungen.lesen(kunde)
    return einblicke_filtern(ergebnis, vergleich=wahl.vergleich, angebote=wahl.angebote)


@api.get("/anlagen/{anlage_id}/jahr")
async def jahresrueckblick(anlage_id: EigeneAnlage, quelle: Quelle, kunde: AngemeldeterKunde,
                           jahr: Annotated[int | None, Query(ge=2000, le=2100)] = None) -> Jahresrueckblick:
    """Jahresrückblick, Standard laufendes Jahr. Zukunft oder vor dem Jahr der Inbetriebnahme → 422."""
    heute = quelle.jetzt().date()
    jahr = heute.year if jahr is None else jahr
    if jahr > heute.year:
        raise HTTPException(422, "Das Jahr liegt in der Zukunft.")
    if jahr < (await _inbetriebnahme(quelle, anlage_id)).year:
        # Schützt wie bei Tag und Monat das Huawei-Abrufkontingent vor beliebig alten Jahren.
        raise HTTPException(422, "Für dieses Jahr gibt es noch keine Daten.")
    rueckblick = await _abrufen(quelle.jahresrueckblick(anlage_id, jahr), anlage_id)
    wahl = einstellungen.lesen(kunde)   # Gemeinschaft (B1): Filter je Kunde (6.3)
    return rueckblick_filtern(rueckblick, vergleich=wahl.vergleich, angebote=wahl.angebote)


@api.get("/kontakt")
async def kontakt() -> dict[str, str]:
    return dict(config.KONTAKT)


@api.get("/gesundheit")
async def gesundheit() -> dict[str, str]:
    return {"status": "ok", "datenquelle": config.DATENQUELLE}


# ------------------------------------------------------------------ App (PWA)

seiten = APIRouter(include_in_schema=False)


def _datei(request: Request, name: str, media_type: str) -> FileResponse:
    pfad = request.app.state.static / name
    if not pfad.is_file():
        raise HTTPException(404, f"{name} fehlt.")
    # no-cache: Browser fragt jedes Mal nach, ob es eine neue Version gibt (304 sonst).
    return FileResponse(pfad, media_type=media_type, headers={"Cache-Control": "no-cache"})


@seiten.get("/")
async def startseite(request: Request) -> FileResponse:
    return _datei(request, "index.html", "text/html")


@seiten.get("/manifest.webmanifest")
async def manifest(request: Request) -> FileResponse:
    return _datei(request, "manifest.webmanifest", "application/manifest+json")


@seiten.get("/sw.js")
async def service_worker(request: Request) -> FileResponse:
    # An der Wurzel, damit der Service Worker die ganze App abdeckt (Scope "/").
    return _datei(request, "sw.js", "text/javascript")


class _CacheRegeln:
    """Cache-Control je Bereich.

    /api: no-store, Kundendaten nicht im Browser- oder Proxy-Cache ablegen.
    /static: no-cache, damit nach einem Update keine alte app.js aus dem Browser-Cache kommt
    (der Browser fragt per ETag nach und bekommt sonst 304).
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        pfad = scope.get("path", "") if scope["type"] == "http" else ""
        if pfad.startswith("/api/"):
            regel = "no-store"
        elif pfad.startswith("/static/"):
            regel = "no-cache"
        else:
            await self.app(scope, receive, send)
            return

        async def senden(nachricht) -> None:
            if nachricht["type"] == "http.response.start":
                nachricht.setdefault("headers", [])
                MutableHeaders(scope=nachricht).setdefault("cache-control", regel)
            await send(nachricht)

        await self.app(scope, receive, senden)


# ------------------------------------------------------------------ Sicherheit

# Content-Security-Policy passend zu static/: nur eigene Skripte, Stile, Bilder und Verbindungen,
# kein Inline-Skript (index.html lädt nur /static/app.js). Ausnahme Stil-Attribute: app.js setzt
# Farben und Breiten mit setAttribute("style", "--farbe: …"), das erlaubt style-src-attr; <style>-
# Elemente verbietet style-src-elem. 'unsafe-inline' in style-src greift nur in alten Browsern ohne
# diese beiden Angaben (CSP 3), damit die App dort nicht farblos wird. form-action 'none': Das
# Login-Formular schickt app.js per fetch; ein normales Absenden (Passwort in der URL) bleibt gesperrt.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "style-src-elem 'self'",
    "style-src-attr 'unsafe-inline'",
    "img-src 'self'",
    "connect-src 'self'",
    "manifest-src 'self'",
    "worker-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
])
SICHERHEITSKOEPFE = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",        # keine Adresse an fremde Seiten (z. B. Link zur Website)
    "x-frame-options": "DENY",                # für Browser ohne frame-ancestors
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
}
HSTS = "max-age=31536000"   # nur mit COOKIE_SECURE, also hinter HTTPS
# Swagger-UI und ReDoc laden Skripte von einem CDN und brauchen Inline-Skript: ohne CSP, nur im Demo-Modus.
DOKU_PFADE = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc"})

MAX_KOERPER = 16 * 1024     # Bytes; der größte erlaubte Körper ist das Login-JSON (unter 1 KiB)
SICHERE_METHODEN = frozenset({"GET", "HEAD", "OPTIONS"})


class _Sicherheitskoepfe:
    """Setzt CSP und weitere Sicherheits-Header auf jede Antwort (auch Fehler wie 403/404/413)."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        mit_csp = scope.get("path", "") not in DOKU_PFADE

        async def senden(nachricht) -> None:
            if nachricht["type"] == "http.response.start":
                nachricht.setdefault("headers", [])
                koepfe = MutableHeaders(scope=nachricht)
                for name, wert in SICHERHEITSKOEPFE.items():
                    koepfe.setdefault(name, wert)
                if mit_csp:
                    koepfe.setdefault("content-security-policy", CSP)
                if config.COOKIE_SECURE:
                    koepfe.setdefault("strict-transport-security", HSTS)
            await send(nachricht)

        await self.app(scope, receive, senden)


class _Anfrageschutz:
    """Prüft Anfragen, bevor die App sie sieht.

    CSRF: Ändernde Anfragen (POST …), die ein Browser von einer fremden Seite schickt, lehnt er mit
    403 ab. Erkannt am Header Sec-Fetch-Site, den der Browser selbst setzt (Chrome, Edge, Firefox,
    Safari ab 16.4). Für den Login genügt schon die JSON-Pflicht (siehe auth.login); das hier
    schützt auch POST /api/logout, das ohne Körper auskommt.
    Größe: Körper über MAX_KOERPER → 413. FastAPI liest einen Körper sonst ganz in den Speicher,
    ohne Anmeldung könnte jeder mit einem riesigen Login-Körper den Server lahmlegen.
    """

    def __init__(self, app, max_koerper: int = MAX_KOERPER) -> None:
        self.app = app
        self.max_koerper = max_koerper

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        koepfe = Headers(scope=scope)
        if scope["method"] not in SICHERE_METHODEN and koepfe.get("sec-fetch-site") in ("cross-site", "same-site"):
            await JSONResponse({"detail": FREMDE_SEITE}, status_code=403)(scope, receive, send)
            return
        laenge = koepfe.get("content-length", "")
        if laenge.isdigit() and int(laenge) > self.max_koerper:
            await JSONResponse({"detail": ZU_GROSS}, status_code=413)(scope, receive, send)
            return

        gelesen = 0

        async def empfangen():
            # Auch ohne Content-Length (chunked) mitzählen. FastAPI reicht HTTPException beim
            # Einlesen des Körpers unverändert weiter, daraus wird eine normale 413-Antwort.
            nonlocal gelesen
            nachricht = await receive()
            if nachricht["type"] == "http.request":
                gelesen += len(nachricht.get("body", b""))
                if gelesen > self.max_koerper:
                    raise HTTPException(413, ZU_GROSS)
            return nachricht

        await self.app(scope, empfangen, send)


async def _eingabefehler(request: Request, fehler: RequestValidationError) -> JSONResponse:
    """422 wie bei FastAPI, aber ohne die abgelehnte Eingabe ("input"): Beim Login wäre das z. B.
    ein zu langes Passwort im Klartext, das sonst in der Antwort (und in fremden Logs) stünde."""
    details = [{k: v for k, v in eintrag.items() if k != "input"} for eintrag in fehler.errors()]
    return JSONResponse({"detail": jsonable_encoder(details)}, status_code=422)


async def _vorwaermen(quelle: DatenquelleMitCache) -> None:
    """Füllt den Zwischenspeicher nach dem Start, damit der erste Kunde nicht warten muss.

    Wichtig im Huawei-Modus: Dort lassen die Abrufgrenzen je Gerätetyp nur einen Echtzeitabruf
    in 5 Minuten zu (Referenz 26.2.0, Kap. 4.2; siehe huawei/drossel.py), der erste Abruf
    dauert sonst entsprechend lange.
    """
    try:
        for anlage in await quelle.anlagen():
            await quelle.live(anlage.id)
    except asyncio.CancelledError:
        raise
    except Exception:   # nur ein Vorgriff: Fehler zeigen sich ohnehin beim ersten echten Abruf
        log.warning("Vorwärmen des Zwischenspeichers fehlgeschlagen", exc_info=True)


def erstelle_app(datenquelle: Datenquelle | None = None, static_verzeichnis: Path = STATIC) -> FastAPI:
    """Neue App mit eigenem Zwischenspeicher.

    `datenquelle` ist für Tests gedacht; ohne entsteht sie beim Start aus config.DATENQUELLE.
    """

    @asynccontextmanager
    async def lebenszyklus(app: FastAPI):
        auth.einstellungen_pruefen()
        oauth.einstellungen_pruefen()   # Gemeinschaft (B3): mit Client-ID Pflicht: TOKEN_SCHLUESSEL, https-Adressen
        # Gemeinschaft (B2): SQLite öffnen (ein falscher DATEN_ORDNER zeigt sich beim Start), Demo-Freunde
        datenbank.datenbank()
        freunde.demo_freunde_anlegen()
        if app.state.quelle is None:   # Fehler in der Konfiguration zeigen sich so schon beim Start
            app.state.quelle = _mit_cache(datenquelle_aus_config())
        vorwaermen = asyncio.create_task(_vorwaermen(app.state.quelle))
        # Gemeinschaft (B1): Wochenlauf des Vergleichs nur mit echten Anlagen (VERTRAG-GEMEINSCHAFT.md 5.2 Nr. 4)
        wochenlauf = (asyncio.create_task(vergleich.wochenlauf_schleife(app.state.quelle))
                      if config.DATENQUELLE == "huawei" else None)
        yield
        vorwaermen.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await vorwaermen
        if wochenlauf is not None:   # Gemeinschaft (B1)
            wochenlauf.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await wochenlauf
        await app.state.quelle.schliessen()

    # API-Doku nur im Demo-Modus: Swagger-UI lädt Skripte von einem fremden CDN in die eigene Herkunft.
    doku = config.DATENQUELLE == "demo"
    app = FastAPI(title="FIX PV Energie", lifespan=lebenszyklus,
                  docs_url="/docs" if doku else None, redoc_url="/redoc" if doku else None,
                  openapi_url="/openapi.json" if doku else None,
                  # Standard, hier ausdrücklich: Körper ohne Content-Type nie als JSON lesen (CSRF, siehe auth.login)
                  strict_content_type=True)
    app.state.quelle = _mit_cache(datenquelle) if datenquelle is not None else None
    app.state.static = Path(static_verzeichnis)
    app.state.login_bremse = auth.LoginBremse()
    app.add_exception_handler(RequestValidationError, _eingabefehler)
    # Reihenfolge: zuletzt hinzugefügt = außen. Header kommen so auch an 403/413-Antworten.
    app.add_middleware(_Anfrageschutz)
    app.add_middleware(_CacheRegeln)
    app.add_middleware(_Sicherheitskoepfe)
    app.include_router(auth.router)
    app.include_router(api)
    # Gemeinschaft (B2): /api/einstellungen, /api/freunde…, /api/anlagen/{id}/wallbox…
    app.include_router(einstellungen.router)
    app.include_router(freunde.router)
    app.include_router(wallbox.router)
    app.include_router(oauth.router)   # Gemeinschaft (B3): /api/huawei/verbindung…
    app.include_router(seiten)
    app.mount("/static", StaticFiles(directory=static_verzeichnis, check_dir=False), name="static")
    return app


app = erstelle_app()
