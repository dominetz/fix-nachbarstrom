# FIX PV Energie-App

Kunden-App für Huawei-PV-Anlagen: Live-Werte, Tages- und Monatsverlauf, Meldungen und
Kontakt zu FIX PV. FastAPI-Backend und statische PWA (mobil zuerst, ohne Build-Schritt).
Schnittstellen und Zuständigkeiten: [VERTRAG.md](VERTRAG.md).

## Stand

- **Prototyp mit Beispieldaten** (`DATENQUELLE=demo`): zwei erfundene Anlagen (`demo-1` mit
  Speicher und Wallbox, `demo-2` ohne beides), Demo-Login Benutzer `demo`, Passwort `demo`
  (nur in diesem Modus).
- Die Anbindung an die FusionSolar Northbound API (`DATENQUELLE=huawei`) ist vorbereitet,
  aber noch nicht mit einem echten API-Konto getestet. Frontend und API ändern sich beim
  Umstellen nicht.
- Kunden und ihre Anlagen stehen vorerst in der Einstellung `ENERGIE_KUNDEN`, später im CRM.

## Starten

Lokal (Python 3.12 oder neuer; unter Windows zusätzlich `pip install tzdata`):

```bash
cd energie-app
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn energie.main:app --reload
```

Dann `http://localhost:8000` öffnen und mit `demo` / `demo` anmelden. Ohne
Umgebungsvariablen läuft die App mit Beispieldaten. Alle Einstellungen mit Erklärung:
[.env.beispiel](.env.beispiel), lokal mit `export NAME=wert` setzen.

Das Anmelde-Cookie geht standardmäßig nur über HTTPS. Test am Handy im WLAN:
`COOKIE_SECURE=0 uvicorn energie.main:app --host 0.0.0.0`, dann `http://<IP des Rechners>:8000`.
Behält ein Browser auf `http://localhost` die Anmeldung nicht, ebenfalls `COOKIE_SECURE=0`.

Mit Docker:

```bash
cd energie-app
docker build -t fixpv-energie .
docker run --rm -p 8000:8000 fixpv-energie          # Beispieldaten

cp .env.beispiel .env                               # Werte eintragen
docker run -d --name fixpv-energie --restart unless-stopped \
  -p 8000:8000 --env-file .env fixpv-energie
```

Das Image läuft als Nicht-Root-Nutzer auf Port 8000 und prüft sich über `/api/gesundheit`.
`.env` enthält Zugangsdaten: nicht ins Repo, nicht ins Image (`.dockerignore` lässt sie weg).
Werte ohne Anführungszeichen schreiben, `docker --env-file` übernimmt sie sonst wörtlich.

### Klickbare Demo ohne Server

Zum Herzeigen gibt es eine statische Fassung: die echte App im Handy-Rahmen, mit aufgenommenen
Antworten des Demo-Servers statt eines Backends.

```bash
cd energie-app
python werkzeuge/demo_seite.py --ziel /tmp/fixpv-demo --datum 2026-12-21   # rund 40 s
python -m http.server -d /tmp/fixpv-demo 8080                              # http://localhost:8080
```

- Die Uhr startet am gewählten Tag um 13:30 oder 19:30 (Schalter auf der Seite) und läuft drei
  Stunden weiter. Vergangene Tage, Monate und Jahre seit der Inbetriebnahme sind vollständig dabei.
- Der Bau nimmt die Antworten über die echte API auf und prüft jede verdichtete Aufnahme gegen das
  Original. Kein Service Worker, kein Teilen oder Herunterladen (das Teilbild wird angezeigt).
- Vorlagen: `werkzeuge/demo/index.html` (Seite mit Rahmen) und `werkzeuge/demo/demo-api.js`
  (beantwortet `/api/…` im Browser). Nur erfundene Werte, keine Zugangsdaten.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

`python -m pytest` nimmt den Ordner in den Importpfad, damit `import energie` klappt.
Auf GitHub laufen die Tests bei jeder Änderung unter `energie-app/`
(`.github/workflows/energie-app.yml`, Python 3.12).

## Umstellen auf Huawei

1. **Northbound-API-Konto anlegen.** Im FusionSolar-Portal als Firmen-Administrator:
   **System → Company Management → Northbound Management → Add** [3] (Referenz 26.2.0, Kap. 3.2.1).
   - Eigener Benutzer nur für diese App. Der Name darf nicht der FusionSolar-Login sein,
     Passwort 8 bis 32 Zeichen [3].
   - *Associated user*: ein Benutzer, der unter *User Management* für die Anlagen
     berechtigt ist [3].
   - *Deadline* ist das Ende der Datenbereitstellung [3]: Datum notieren.
   - *Basic APIs* einschalten [3].
   - **Nur die benötigten Anlagen freigeben.** Die Auswahl „ganze Firma“ umfasst auch alle
     künftigen Anlagen [3]. Eine Anlage erst binden, wenn Schritt 2 für sie erledigt ist
     (Referenz 26.2.0, Kap. 3.2).
2. **Je Anlage: Zustimmung des Eigentümers und Freigabe „API Access“.** Im API-Konto-Modus holt
   der Firmen-Administrator die Autorisierung des Eigentümers ein, bevor er das API-Konto an
   dessen Anlage bindet (Referenz 26.2.0, Kap. 3.2). Huawei verlangt derzeit die Zustimmung jedes
   einzelnen Eigentümers (Huawei-Mail vom 17.12.2026).
   - Zustimmung nachweisbar einholen. Inhalt und Ablauf „Kunde bekommt App-Zugang“:
     [DATENSCHUTZ.md](DATENSCHUTZ.md), Abschnitt 4, Nr. 2.
   - Freigabe *API Access* je Anlage: durch den Eigentümer in der FusionSolar-App unter
     *Me → Plant management*, Anlage wählen, *Set Permissions*; oder durch FIX PV im Portal unter
     *Plants → Operation*, Dialog *Set Permissions*, nur mit seiner Zustimmung (Kap. 8.3, Schritt 4).
   - Kap. 8.3 nennt die Freigabe für Firmen mit *Configure Owner Authorization*, deren API-Konto
     an die Firma gebunden ist: Fehlt sie dort, liefert die API für die Anlage keine oder nur einen
     Teil der Daten. Die Zustimmung des Eigentümers braucht es in jedem Fall (Kap. 3.2).
   - Widerruf: Der Eigentümer schaltet *API Access* aus oder meldet sich bei FIX PV. Dann den
     App-Zugang entfernen, neu starten und die Anlage vom API-Konto lösen.
3. **Einstellungen setzen** (`.env`):
   - `DATENQUELLE=huawei`, `HUAWEI_BENUTZER`, `HUAWEI_PASSWORT`.
   - `HUAWEI_BASIS_URL` nur ändern, wenn die Anlagen nicht auf dem EU-Server liegen.
     Huawei schreibt die API-Adressen als `https://<Domain des Managementsystems>/thirdData/...` [2],
     das EU-Portal ist `https://eu5.fusionsolar.huawei.com` [1] (Standardwert).
     *Annahme:* Die Anlagen von FIX PV liegen dort. Prüfen: Adresszeile nach dem Login.
   - `ENERGIE_SECRET` setzen, sonst gelten Anmeldungen nur bis zum nächsten Neustart.
   - `ENERGIE_KUNDEN`: Kunden mit Passwort-Hash und Anlagen-IDs (nur Anlagen nach Schritt 2).
     Hash erzeugen mit `python -m energie.auth`
     (oder `docker run --rm -it fixpv-energie python -m energie.auth`).
     Der Demo-Zugang entfällt im Huawei-Modus.
4. **Neu starten und prüfen:** `GET /api/gesundheit` meldet `"datenquelle": "huawei"`.

Anlagen-IDs aus `/api/anlagen` übernehmen (mit einem internen Zugang `"anlagen": ["*"]`),
nicht aus dem Portal: Die Huawei-Doku hat FAQ dazu, warum die ID der Anlagenliste von der
im Portal abweicht und je API-Konto verschieden sein kann [2].

Referenz 26.2.0: Huawei SmartPVMS 26.2.0 NBI Reference, Issue 03 vom 23.10.2026; „Kap.“ meint
deren Kapitel. Sie liegt nicht im Repo; die aktuelle Fassung findet der Firmen-Administrator im
Portal unter *Company Management → Northbound Management → Developer Guide* (Kap. 2).

## Abrufgrenzen und Zwischenspeicher

Belegt:

- Laut Solytic zählt Huawei Abfragen je System bzw. Benutzer und begrenzt sie streng. Wird
  die Grenze überschritten, kommen Daten seltener oder gar nicht [3].
- Die API-Doku hat eigene Kapitel zur Flusskontrolle („Flow Control Using the API Account“,
  „Flow Control Policy in OAuth Connect Mode“) [2]. Die Zahlen daraus sind öffentlich nicht
  lesbar, siehe offene Punkte.

Nicht offiziell bestätigt, aus Open-Source-Integrationen übernommen (Quellen im Kopf von
`energie/huawei/client.py`), Grundlage der Drossel in `energie/huawei/drossel.py`:

- etwa 1 Aufruf pro Minute je Schnittstelle,
- Tageswerte (`getKpiStationDay`): etwa „aufgerundet(Anlagen / 100) + 24“ Aufrufe am Tag,
- höchstens 100 Anlagen bzw. Geräte je Aufruf, Verlauf höchstens 10 Geräte über 3 Tage
  (das steht auch in Huaweis API-Doku 24.2.0).

Tage und Monate vor der Inbetriebnahme beantwortet die App mit 422, damit niemand das
Kontingent mit beliebig alten Abfragen aufbraucht.
- Huawei erfasst dynamische Anlagendaten alle 5 Minuten [1]. Häufiger abfragen bringt keine
  neueren Werte.

Darum fragt nur der Server bei Huawei an, nie die App selbst. Alle Kunden teilen sich diese
Abfragen, und die Zugangsdaten bleiben auf dem Server. Der Zwischenspeicher
(`energie/cache.py`) hält jede Antwort so lange (laut [VERTRAG.md](VERTRAG.md)):

| Abfrage | gilt |
|---|---|
| Live-Werte | 5 min |
| Tag (heute) | 15 min |
| Tag (vergangen) | 24 h |
| Monat | 1 h (der heutige Tag kommt aus dem frischeren Tagesverlauf, wenn er gespeichert ist) |
| Meldungen | 10 min |
| Anlagen | 24 h |
| Einblicke | 10 min (vorläufige 1 min, siehe unten) |
| Jahresrückblick | laufendes Jahr 1 h, vergangene 24 h |
| abgeschlossene Monate für Einblicke und Jahresrückblick | 90 Tage |

Gleichzeitige Anfragen nach demselben Wert lösen nur einen Abruf aus; zusätzlich bremst
`energie/huawei/drossel.py` die Abrufe. Zwischenspeicher und Bremse liegen im Arbeitsspeicher
eines Prozesses: **genau einen Prozess starten** (kein `--workers`, ein Container). Nach
einem Neustart wird neu abgerufen.

## Einblicke und Annahmen

`GET /api/anlagen/{id}/einblicke` und `GET /api/anlagen/{id}/jahr?jahr=YYYY` (Modelle in
[VERTRAG-WOW.md](VERTRAG-WOW.md)) rechnet `energie/einblicke.py` nur aus den vorhandenen Daten
(Monatswerte, heute, Live-Werte für Tipps), im Demo- und im Huawei-Betrieb gleich. Alles sind
Schätzungen. Jede Antwort nennt ihre Annahmen im Feld `annahmen`, mit einem Satz für die App:

| Annahme | Standard | Einstellung |
|---|---|---|
| Bezugspreis | 0,30 €/kWh, **Beispielwert** | `BEZUGSPREIS_EUR_KWH` |
| Einspeisevergütung | 0,08 €/kWh, **Beispielwert** | `EINSPEISEVERGUETUNG_EUR_KWH` |
| CO2 je kWh Netzstrom | 0,123 kg, Umweltbundesamt 2025 [4] | `CO2_KG_KWH` (leer: kein CO2), `CO2_QUELLE` |
| Link zu Nachbarstrom | keiner, dann kein Tipp | `NACHBARSTROM_URL` (nur https) |

- Vorteil = Eigenverbrauch × Bezugspreis + Einspeisung × Vergütung, je Tag. Solange nicht beide
  Preise gesetzt sind, steht „Beispielwerte“ im Hinweis.
- CO2 = PV-Ertrag × Faktor. Verwendet sind die direkten Emissionen der Stromaufbringung in
  Österreich (Inlandserzeugung und Importe), 123 g/kWh, nicht der Wert mit Vorketten (152 g):
  Auch PV hat eine Vorkette (40 g, gleiche Tabelle). Die Stromkennzeichnung der E-Control bildet
  nur Herkunftsnachweise ab und ist deshalb nicht verwendet. Ein eigener Faktor gilt nur mit
  `CO2_QUELLE`; ohne belegten Faktor zeigt die App kein CO2.
- Rekord, Serie und Abzeichen: höchstens 24 Monate zurück, nie vor der Inbetriebnahme. Ist die
  Anlage älter als dieser Zeitraum, bleibt das Datum eines Abzeichens leer (wann es das erste Mal
  war, ist dann unbekannt).
- Speicher-Potenzial (nur ohne Speicher): je Tag zusätzlich min(Einspeisung × 90 %, Netzbezug,
  90 % der Kapazität), über die letzten bis zu 365 Tage, aufs Jahr hochgerechnet; Größe etwa
  1 kWh je kWp (5 bis 15 kWh). Grobe Schätzung aus Tageswerten, kein Angebot.

Huawei-Abrufe: Ein kalter Einblicke-Aufruf kostet selbst einen `getKpiStationDay` (laufender
Monat, derselbe wie in der Monatsansicht) und, falls noch nicht im Zwischenspeicher, bis zu drei
`getDevHistoryKpi` (heute) und drei `getDevRealKpi` (live, nur für Tipps). Die bis zu 23 Vormonate
holt der Server im Hintergrund, einen nach dem anderen und höchstens `VERLAUF_MONATE_JE_TAG`
(Standard 10) verschiedene in 24 Stunden. Ein Abruf liefert einen Monat für bis zu 100 Anlagen,
der Server übernimmt ihn gleich für alle. Bis alles da ist, sind die Einblicke vorläufig (Satz im
Hinweis, nur 1 min gespeichert), und der Jahresrückblick antwortet mit 503, solange Monate des
Jahres fehlen. Nach einem Neustart ist der Verlauf so nach etwa drei Tagen vollständig, danach
kostet er im Mittel weniger als einen Abruf am Tag. Bei mehr als 100 Anlagen kostet ein Monat
mehrere Aufrufe, dann `VERLAUF_MONATE_JE_TAG` senken.

## Offene Punkte für Huawei

1. **Partnervertrag und OAuth für die Kundenfreigabe.** Laut Huawei registriert sich ein
   Dritter als OAuth-Client bei FusionSolar und schließt das „Agreement on Use of Huawei APIs“
   mit HUAWEI Digital Energy. Der Kunde gibt die Anfrage frei und kann sie in der
   FusionSolar-App widerrufen [1]. Die API-Doku nennt das „OAuth Connect“ [2].
   Frage: Reicht für die Kunden-App das Northbound-Konto von FIX PV, oder ist OAuth Connect
   nötig? Bedingungen, Kosten, Dauer?
2. **Genaue Abrufgrenzen** je Konto, Anlage und Schnittstelle, Verhalten bei Überschreitung,
   Unterschied bei OAuth Connect. Ein Konto für alle Anlagen oder eines je Anlage
   (Solytic empfiehlt eines je System [3])?
3. **Wallbox- und EMMA-Datenpunkte.** Seit Version 25.2.0 liefert die API Echtzeit- und
   Verlaufsdaten des EMMA [2]. Wallboxen erwähnt die Änderungshistorie nicht.
   Frage: Gerätetyp und Felder für Wallbox-Leistung und -Energie; welche Version läuft auf
   dem EU-Server?
4. **Eigene Marke.** Darf FIX PV die Daten in einer eigenen App unter eigener Marke ohne
   Huawei-Logo zeigen? Gibt es Vorgaben aus dem API-Vertrag?
5. **DSGVO-Rolle.** Huawei nennt Digital Power Technologies B.V. (Rijswijk, NL) als
   zuständige Gesellschaft für den FusionSolar-Dienst und die Open Telekom Cloud als
   Speicherort [1]. Ob Huawei Verantwortlicher oder Auftragsverarbeiter ist, steht dort
   nicht. Frage: Rollen von Huawei und FIX PV beim Abruf über die API, nötige Verträge.
   Keine Rechtsberatung.

## Hosting (Vorschlag, nicht entschieden)

- Kleiner virtueller Server in der EU (z. B. Österreich oder Deutschland) mit Docker,
  ein Container aus diesem Ordner.
- Davor ein Reverse-Proxy mit HTTPS (z. B. Caddy). Service Worker und das Anmelde-Cookie
  brauchen HTTPS.
- `.env` nur auf dem Server ablegen, lesbar nur für den Betreiber.

## Quellen

Gelesen am 14.12.2026.

1. Huawei Digital Power: EU Data Act. <https://digitalpower.huawei.com/en/eu-data-act>
2. Huawei: SmartPVMS 25.2.0 Northbound API Reference, Änderungshistorie.
   <https://support.huawei.com/enterprise/en/doc/EDOC1100492747>
3. Solytic Knowledge Base: Set up API key Huawei FusionSolar.
   <https://kb.solytic.com/en/knowledge/set-up-api-key-huawei-fusionsolar>
4. Umweltbundesamt (2025): Harmonisierte österreichische direkte und vorgelagerte
   THG-Emissionsfaktoren für relevante Energieträger & Technologien, Report REP-0989, Tabelle 4,
   Zeile „Stromaufbringung Österreich“. Gelesen am 15.12.2026.
   <https://www.umweltbundesamt.at/fileadmin/site/publikationen/rep0989.pdf>
