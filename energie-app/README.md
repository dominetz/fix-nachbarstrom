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

## Huawei OAuth und Kontingent

<!-- Gemeinschaft (B3): Abschnitt nach VERTRAG-GEMEINSCHAFT.md 1 -->
[H26 x.y] meint Kapitel x.y der Referenz 26.2.0 (siehe „Umstellen auf Huawei“; vertraulich, nicht im Repo).

**Zwei Zugänge.** Alle Anzeigen holt die App weiter über das API-Konto von FIX PV. Die Freigabe je
Eigentümer (OAuth Connect) braucht sie für Steuerbefehle: Speichermodus, Lade- und Entladeaufträge und
Wirkleistung gibt es laut Huawei nur über OAuth, nur für Wohnanlagen, und jeder Eigentümer gibt einzeln
frei (Huawei-Mail vom 17.12.2026). Für Wallboxen gibt es keine Schnittstelle (`energie/wallbox.py`). In
dieser Runde stellt die App die Verbindung her und zählt das Kontingent; Steuerbefehle über OAuth sendet
sie noch nicht.

| | API-Konto (Northbound) | OAuth Connect |
|---|---|---|
| Freigabe | FIX PV bindet die Anlage an das API-Konto, mit Zustimmung des Eigentümers [H26 3.2] | der Eigentümer selbst, mit seinem FusionSolar-Login [H26 3.1.2] |
| in der App | alle Anzeigen (Live, Tag, Monat, Meldungen, Einblicke, Jahresrückblick) | Steuerbefehle, sobald die App sie anbietet |
| Grenzen | je Schnittstelle, wachsen je angefangene 100 Anlagen oder Geräte; `energie/huawei/drossel.py` [H26 4.2] | je Eigentümer und Tag 1000 Basis-Aufrufe und 100 Steuerbefehle [H26 4.1] |
| Zugangsdaten | Benutzer und Passwort in `.env` | Tokens je Eigentümer, verschlüsselt in `daten/energie.db` |

**Kapazität** (`python -m energie.huawei.kontingent`, Grenzen nur aus `drossel.Abrufgrenzen`; je Anlage
Wechselrichter, Speicher und Zähler; Live alle 5 min, laufender Monat alle 2 h, 1 Vormonat am Tag):

| API-Konto | engste Schnittstelle | Folge |
|---|---|---|
| 100 Anlagen | `getKpiStationDay` 13 von 25 Aufrufen am Tag (52 %) | passt |
| 250 Anlagen | `getKpiStationDay` 39 von 27 (144 %) | laufender Monat höchstens alle 3 h |
| 1000 Anlagen | `getKpiStationDay` 130 von 34 (382 %) | laufender Monat höchstens alle 10 h |

Live-Werte, Tagesverlauf und Meldungen lasten ihre Grenzen bei allen drei Größen zu 100 % aus und passen,
weil diese Grenzen mitwachsen. `getKpiStationDay` reicht in diesem Takt für höchstens 200 Anlagen; darüber
bremst die Drossel, und die Monatswerte werden älter. Mit der alten Regel (feste Grenzen je Minute
[H26 6.2]) reicht der Tagesverlauf im 10-min-Takt nur für 3 Anlagen. Holte die App die Daten eines
Eigentümers über OAuth, bräuchte sie im selben Takt 1029 Basis-Aufrufe am Tag (Live 864, Meldungen 144,
Tageswerte 13, Verlauf 6, Stammdaten 2), mehr als die erlaubten 1000; mit Live alle 6 min wären es 885,
alle 10 min 597. Darum bleiben die Anzeigen beim API-Konto.

**Kein Huawei-Abruf je Seitenaufruf.** Eine Seite der App liest nur den Zwischenspeicher des Servers
(„Abrufgrenzen und Zwischenspeicher“). Der Server fragt höchstens in dessen Takt, ein Aufruf deckt bis zu
100 Anlagen ab, und alle Kunden teilen ihn. Öffnen viele Kunden gleichzeitig die App oder laden neu, kostet
das keinen Aufruf mehr. Je Seitenaufruf abgefragt, wären die Grenzen in Minuten verbraucht: Live-Werte
erlauben je Gerätetyp und angefangene 100 Geräte einen Aufruf in 5 Minuten [H26 4.2], und einem
Eigentümer reichen seine 1000 OAuth-Aufrufe nicht einmal für den Hintergrund.

**Kontingent je Eigentümer** (`energie/huawei/kontingent.py`): Zähler je Eigentümer, Art (`basis`,
`steuerung`) und Tag in der Tabelle `kontingent` von `daten/energie.db`; ein Neustart verliert nichts,
Einträge nach 30 Tagen löscht die App. Ohne Vorrang zählt sie bis 900 Basis-Aufrufe und 90 Steuerbefehle,
die letzten 100 bzw. 10 bleiben für Abrufe für einen wartenden Kunden und für Sicherheitsbefehle (zum
Beispiel Speicher zurück auf Eigenverbrauch). Ist die Grenze erreicht, lehnt die App ab, ohne Huawei zu
fragen. Der Tag ist der UTC-Tag (Annahme): In Wien beginnt er um 1 Uhr, im Sommer um 2 Uhr. Grenzen und
Reserven: `KONTINGENT_*` in `.env.beispiel`. `python -m energie.huawei.kontingent` zeigt die Zähler von
heute und die Kapazität; `--anlagen N`, `--geraete TYP=ANZAHL …`, `--live-minuten M` und `--alte-regel`
rechnen andere Fälle.

**Einrichten (FIX PV, einmalig):**

1. Bei Huawei einen OAuth-2.0-Client beantragen (Vorlage und Kontakt für Europa in [H26 3.1.1.1]; mit dem
   Antrag gilt das „Agreement on Use of Huawei APIs“). App-Name nur aus Buchstaben, Ziffern, `-` und `_`,
   Eigentümer sehen ihn in FusionSolar. Rückruf-Adresse `https://<host>/api/huawei/verbindung/rueckruf`
   (höchstens 255 Zeichen, nicht `localhost`). Huawei schickt Client-ID und Secret.
2. `.env`: `HUAWEI_OAUTH_CLIENT_ID`, `HUAWEI_OAUTH_CLIENT_SECRET`, `HUAWEI_OAUTH_AUTORISIERUNG_URL` und
   `HUAWEI_OAUTH_TOKEN_URL` (Adressen nach [H26 3.1.2.2, 3.1.2.3]), `HUAWEI_OAUTH_RUECKRUF_URL` (genau wie
   beantragt) und `TOKEN_SCHLUESSEL`, erzeugt mit
   `python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`.
   Fehlt etwas oder ist eine Adresse nicht https, startet die App nicht und nennt die Einstellung. Die
   Verbindung gibt es nur mit `DATENQUELLE=huawei`.
3. Den Schlüssel getrennt von Sicherungen der Datenbank aufbewahren. Geht er verloren oder ändert er sich,
   kann die App die Tokens nicht mehr lesen: Jeder Eigentümer gilt dann als getrennt und verbindet sich neu.
4. Huawei schickt Code und Zustand als Parameter an die Rückruf-Adresse. Die App lässt sie in ihrem
   Zugriffsprotokoll weg; schreibt der Reverse-Proxy ein eigenes, dort für diese Adresse ebenso. Der Code
   gilt nur 5 Minuten [H26 3.1.2.1], gehört aber trotzdem in kein Protokoll.

**Freigeben (Eigentümer):**

1. In der App die Anlagen-Info öffnen und „Mit FusionSolar verbinden“ wählen.
2. Auf der FusionSolar-Seite mit dem eigenen Eigentümer-Konto anmelden, nicht mit einem Konto von FIX PV,
   und die Rechte bestätigen: Basis-Schnittstellen und, für Steuerbefehle, Steuer-Schnittstellen
   [H26 3.1.2.2]. Ein Konto, dem die Anlage nicht gehört, lehnt Huawei ab.
3. Zurück in der App steht „FusionSolar ist verbunden.“ Der Ablauf muss innerhalb von 10 Minuten fertig
   sein, sonst neu starten (höchstens 10 Starts je Stunde).
4. Rechte später ergänzen oder entziehen: in der FusionSolar-App unter *Me → Settings → Account security →
   Authorization Management* [H26 3.1.4, 3.1.5.1]. „Verbindung trennen“ in der App löscht die Tokens auf
   dem Server; einen Widerruf bei Huawei [H26 3.1.5.2] sendet die App in dieser Runde nicht.

**Tokens:** Zugangs-Token (60 Minuten) und Erneuerungs-Token liegen mit AES-GCM verschlüsselt in der
Tabelle `huawei_token`, jeder Wert an Benutzer und Art gebunden. Die App erneuert erst, wenn das Token
abgelaufen ist oder in höchstens 5 Minuten abläuft, und je Eigentümer nur einmal zur selben Zeit, weil eine
Erneuerung das alte Token ungültig macht [H26 3.1.2.1]. Lehnt Huawei die Erneuerung ab, löscht die App die
Verbindung, und der Eigentümer verbindet sich neu. Tokens, Codes und Zustände stehen nie in Protokollen,
Antworten oder Fehlermeldungen. Die Sperre gilt je Prozess: genau einen Prozess starten.

Schnittstellen ([VERTRAG-GEMEINSCHAFT.md](VERTRAG-GEMEINSCHAFT.md), 6): `GET /api/huawei/verbindung`
(Status mit Kontingent), `POST /api/huawei/verbindung/start` (Adresse bei Huawei), `GET …/rueckruf`
(leitet auf `/#huawei/verbunden`, `/#huawei/fehler` oder `/#huawei/abgebrochen` weiter) und
`DELETE /api/huawei/verbindung`. Ohne Einrichtung meldet der Status `"verfuegbar": false`, und der Start
antwortet mit 409.

Offen bei Huawei: auf welchen Tag (Zeitzone) sich die Zählung bezieht, ob sie je Eigentümer oder je App
gilt, wie lange ein Erneuerungs-Token gilt und ob jede Erneuerung ein neues liefert (sonst behält die App
das alte), wann Steuerbefehle für Wallboxen kommen.

## Freunde, Einstellungen und Wallbox

<!-- Gemeinschaft (B2): Daten-Ordner, Einstellungen, Freunde, Wallbox -->

**Daten-Ordner.** Der Server speichert seit dieser Runde Daten in `energie.db` (SQLite) im Ordner
`DATEN_ORDNER` (Standard `./daten`, im Image `/app/daten`): Einstellungen und Anzeigenamen der Kunden,
Freundschaften, Einladungen (nur die SHA-256-Prüfsumme des Codes), den Stand der Stufen, den Freunde sehen,
die Zähler des Kontingents und mit OAuth die verschlüsselten Huawei-Tokens. Die App legt Ordner und Datei
mit den Rechten 0700 und 0600 an; ist ein vorhandener Ordner für andere lesbar, warnt sie im Protokoll.
`daten/` steht in `.gitignore`. Mit Docker den Ordner als Volume einbinden, sonst ist er mit jedem neuen
Container leer:

```bash
docker run -d --name fixpv-energie --restart unless-stopped \
  -p 8000:8000 --env-file .env -v fixpv-daten:/app/daten fixpv-energie
```

Ein benanntes Volume übernimmt Besitzer und Rechte aus dem Image (Nutzer 10001, 0700). Für einen Ordner des
Hosts vorher `sudo install -d -m 700 -o 10001 -g 10001 /srv/fixpv/daten` und `-v /srv/fixpv/daten:/app/daten`.
Sichern bei laufender App (WAL-Modus, ein einfaches Kopieren kann eine halbe Änderung erwischen):

```bash
docker exec fixpv-energie python -c "import sqlite3; sqlite3.connect('/app/daten/energie.db').backup(sqlite3.connect('/app/daten/sicherung.db'))"
docker cp fixpv-energie:/app/daten/sicherung.db . && docker exec fixpv-energie rm /app/daten/sicherung.db
```

Die Sicherung enthält personenbezogene Daten; `TOKEN_SCHLUESSEL` getrennt davon aufbewahren.

**Einstellungen** (`GET` und `PUT /api/einstellungen`, `energie/einstellungen.py`): Anzeigename für Freunde
(2 bis 40 Zeichen, Standard: Name aus `ENERGIE_KUNDEN`), Vergleich mit anderen Anlagen (Standard
`VERGLEICH_STANDARD`, an; ein Widerspruch nimmt die Anlagen aus dem Vergleich), Hinweise auf Angebote (an),
Werte für Freunde (aus) und welche eigenen Anlagen Freunde sehen (alle; neue Anlagen kommen dazu, solange
der Kunde nicht eingeschränkt hat). Wer nur den Standard bestätigt, folgt einer späteren Änderung von
`VERGLEICH_STANDARD`, eine ausdrückliche Wahl bleibt. Höchstens 60 Änderungen je Stunde.

**Freunde** (`/api/freunde…`, `energie/freunde.py`): Ein Kunde erstellt eine Einladung und schickt den Link
`https://<host>/#einladung/<code>` selbst weiter; die App teilt nichts von sich aus und verbindet sich mit
keinem sozialen Netzwerk. Der Code steht nur im Anker der Adresse und im Körper von POST-Anfragen, nie im
Pfad, also in keinem Zugriffsprotokoll. Er gilt 7 Tage und einmal. Grenzen: 10 offene Einladungen und
50 Freunde je Konto, 20 neue Einladungen am Tag, 20 Prüfungen eines Codes je Stunde. Freunde sehen den
Anzeigenamen, seit wann man befreundet ist und je freigegebener Anlage „Anlage“ bzw. „Anlage 1, 2 …“ mit den
Stufen aller Kategorien außer Gemeinschaft; Werte nur mit Freigabe, nie Namen, Orte, Anlagen-IDs oder
GEA-Zahlen. Den Stand der Stufen speichert der Abruf der Einblicke, nur solange die Anlage mit einem Freund
geteilt ist. Konten mit `"*"` haben keine Freunde. Im Demo-Modus kommen bei jedem Start vier erfundene
Freunde dazu (Kennung `beispiel0001` bis `beispiel0004`); ein entfernter fehlt bis zum nächsten Start.

**Kunde entfernen:** Fehlt ein Benutzer in `ENERGIE_KUNDEN`, sehen ihn seine Freunde sofort nicht mehr und
seine Einladungen gelten nicht. Seine gespeicherten Daten (Einstellungen, Einladungen, Freundschaften, nicht
mehr geteilte Stände) löscht `python -m energie.freunde --loeschen <benutzer>`, mit Docker über
`docker exec fixpv-energie python -m energie.freunde --loeschen <benutzer>`. Einmal am Tag löscht die App
Einladungen 30 Tage nach Ablauf oder Annahme und Stände, die niemand mehr sieht.

**Wallbox** (`GET /api/anlagen/{id}/wallbox`, `PUT …/wallbox/einstellungen`, `energie/wallbox.py`): nur für
Anlagen mit Ladestation (`hat_ladestation`). Im Demo-Modus gelten Lademodus, Leistungen, Zeitplan und
Zielenergie je Anlage für den Wiener Tag (Standard „Sofort“ mit 11 kW, nur im Arbeitsspeicher) und ändern
die simulierten Messwerte nicht. Jedes Übernehmen ist ein Steuerbefehl und zählt im Kontingent des
angemeldeten Kunden (90 am Tag, siehe oben), gleiche Werte zählen nicht. Mit `DATENQUELLE=huawei` meldet der
Status `"unterstuetzt": false` mit dem Hinweis auf die FusionSolar-App und Ändern antwortet 409, ohne
Huawei-Abruf: Huawei bietet für Wallboxen keine Schnittstelle an (Auskunft vom 17.12.2026, [H26 8.10]).
Kommt eine, braucht es nur eine weitere `WallboxSteuerung` (`status`, `befehle`, `anwenden`).

## Stufen, Vergleich, GEA und SmartAssistant

<!-- Gemeinschaft (B1): Abschnitt nach VERTRAG-GEMEINSCHAFT.md 1 -->
Regeln, Texte und Modelle stehen in [VERTRAG-GEMEINSCHAFT.md](VERTRAG-GEMEINSCHAFT.md) (4, 5, 7). Die Einblicke
bekommen `stufen`, `smartassistant` und `gea`, der Jahresrückblick `stufen`, `stufen_hinweis`,
`stufen_schaetzung`, `vergleich_band`, `vergleich_gemeinsam` und `gea`. Alle bisherigen Felder bleiben, wie sie
waren. Was ein Kunde sieht, filtert der Server je Kunde auf einer Kopie der gespeicherten Antwort: Ohne
Vergleich fehlen die Bänder, ohne „Hinweise auf Angebote“ die Produkt-Hebel und die SmartAssistant-Karte (außer
der Kunde hat schon einen); Tipps zum Verhalten bleiben.

**Stufen** (`energie/stufen.py`): Bronze, Silber, Gold, Platin und Diamant in sechs Kategorien, gerechnet
aus den Tageswerten mit Summen, nie aus Tagesprozenten.

| Kategorie | Schwellen | Zeitraum |
|---|---|---|
| Unabhängigkeit | 30 / 40 / 55 / 70 / 85 % | 365 Tage bis gestern, Kalenderjahre ab 2. Jänner |
| Direktnutzung | 35 / 50 / 60 / 70 / 80 % | wie Unabhängigkeit; ohne Ladewerte des Speichers zählt ein Tag nicht |
| Winter | 15 / 25 / 35 / 50 / 65 % | 1. November bis Ende Februar, Abschluss ab 1. März |
| Gemeinschaft | Teilnahme / 15 / 30 / 50 / 70 % | die letzten 12 endgültigen Monate der GEA, Silber erst nach 12 Monaten |
| Lebensleistung | 1 / 3 / 6 / 10 / 20 Sonnenjahre | seit der Inbetriebnahme (kWh je kWp / 1000) |
| Solar laden | 30 / 40 / 55 / 70 / 85 % | nur mit Ladewerten der Wallbox |

Endgültig ist ein Wert ab 330 Tagen mit Daten in 365 Tagen (Winter: 100 von 120), von 30 Tagen an ist er
vorläufig. Stufen erscheinen erst, wenn der Verlauf der letzten 24 Monate geladen ist; im Huawei-Betrieb nach
einem Neustart also nach einigen Tagen („Einblicke und Annahmen“). Neue Stufen und Jahresabschlüsse kommen als
Einträge hinter die bisherigen Meilensteine. Hebel zeigen, was eine höhere Stufe bringen könnte (Geschirrspüler,
Speicher, SmartAssistant mit Heizstab, Nachbarstrom, Lademodus), nur wenn die vorsichtige Untergrenze eine
höhere Stufe erreicht oder mindestens 5 Prozentpunkte bringt. Alle Zahlen dazu sind Schätzungen und so
beschriftet.

**Vergleich** (`energie/vergleich.py`): Jeder sieht nur die eigene Einordnung als Band („Top 20 % aller
Anlagen“, „Obere Hälfte …“, darunter nur den gerundeten Median), nie Werte, Rangplätze oder Namen anderer. Ein
Band braucht mindestens drei Anlagen, eine Gruppe mindestens 20. Grundlage sind Quantil-Tabellen in
`<DATEN_ORDNER>/vergleich.json`, ohne Werte einzelner Anlagen. Sie rechnet der Wochenlauf montags um 3:00
(Wiener Zeit) im laufenden Server, nur mit `DATENQUELLE=huawei`; von Hand:

```bash
docker exec fixpv-energie python -m energie.vergleich
```

Der Wochenlauf nimmt dieselben Monatswerte wie die Einblicke (ein Huawei-Abruf je Monat für bis zu 100
Anlagen) und wartet je Anlage höchstens 2 Minuten auf fehlende Monate. Nicht dabei sind Anlagen eines Kunden,
der den Vergleich ausgeschaltet hat (ab dem nächsten Lauf; die Bänder sieht er sofort nicht mehr), Anlagen mit
weniger als 330 Tagen Daten, Anlagen in `GEA_ZUORDNUNG` und `demo-*`. Ins Protokoll kommen nur Anzahlen. Bis
zum ersten Lauf gibt es keine Bänder. Die Demo vergleicht mit 300 erfundenen Häusern aus
`energie/demo_flotte.json` (als Beispieldaten gekennzeichnet); neu erzeugen mit `python
werkzeuge/demo_flotte.py` (fester Startwert, etwa 20 bis 40 s, nicht in den Tests).

**GEA** (`energie/gea.py`): Für Mehrparteienhäuser mit Gemeinschaftlicher Erzeugungsanlage zeigt die App dem
Betreiber die Werte des Netzbetreibers aus der Plattform EDA: abgegeben, im Haus genutzt, ins Netz, ab 3
Wohnungen auch den Bedarf der Wohnungen und die Deckung. Nur Summen, nie Zählpunkte, die EDA-Gemeinschafts-ID
oder Werte einzelner Wohnungen; die Zahlen kommen in keine Datenbank, nie zu Freunden, nicht ins Teilbild und
nicht ins Protokoll. Nur Anlagen in `GEA_ZUORDNUNG` (`{"<anlagen_id>": "<gea_schlüssel>"}`) haben eine GEA.

| `GEA_QUELLE` | Woher |
|---|---|
| `aus` (Standard im Huawei-Betrieb) | keine GEA-Daten |
| `demo` (Standard im Demo-Modus) | „Haus Sonnenhof“ aus den Tageswerten von demo-3 |
| `datei` | `gea-<schlüssel>-<jahr>.json` in `GEA_ORDNER` (Standard `<DATEN_ORDNER>/gea`) |
| `http` | `GET {GEA_URL}/api/v1/gea/{schlüssel}/jahr/{jahr}` mit `Authorization: Bearer {GEA_TOKEN}`, nur https, 10 s |

Datei und Plattform liefern das Schema aus VERTRAG-GEMEINSCHAFT.md 5.3 Nr. 2 (Version 1); unbekannte Felder
fallen weg. Jeder Fehler (Netz, Status, Schema) gilt als „keine GEA-Daten“: Die Einblicke kommen dann ohne
GEA, nie mit einem Serverfehler, und das Protokoll nennt nur Schlüssel und Fehlerart, nie das Token. Der Server
hält die Antworten im Arbeitsspeicher (laufendes Jahr 24 h, Vorjahre 7 Tage, Fehler 1 h). Ein Monat ist
endgültig, wenn die Werte bis zu seinem letzten Tag reichen und seither 17 Tage vergangen sind; sonst steht
„vorläufig“ in der Fußzeile. Misst Huawei hinter dem Allgemeinzähler, zählt im Vorteil der Strom, den die
Wohnungen genutzt haben, mit dem GEA-Preis statt der Einspeisevergütung (der Hinweis nennt den Preis). Die
Fakten zu Netzentgelt und Abgaben gelten je Jahr: bis 2026 F5, F6 und F7, ab 2027 F6a; die Texte für 2027
Anfang Jänner 2027 erneut prüfen.

**SmartAssistant** (`energie/smartassistant.py`): Die Huawei-Geräteliste zeigt ihn als Gerätetyp 23070
(`hat_smartassistant`), Ladestationen als 45577 oder 45578 (`hat_ladestation`). Mit SmartAssistant zeigt die
Karte, was er tut; ohne schätzt sie aus der Einspeisung der letzten 365 Tage, wie viel ein Heizstab im Boiler
davon nutzen könnte (Boiler 200 l, 55 auf 70 °C, 3 kW; untere Zahl ein/aus, obere geregelt, auf 10 kWh
gerundet). Die Anlage erzeugt dadurch nicht mehr Strom. Für GEA-Anlagen, mit weniger als 330 Tagen Daten oder
unter 300 kWh gibt es die Karte ohne Zahl. Eine Förderzeile erscheint nur mit
`SMARTASSISTANT_FOERDERUNG_TEXT`, `…_QUELLE` und `…_BIS` und nur bis zu diesem Tag.

**Demo:** Der Demo-Zugang sieht drei Anlagen; neu ist demo-3 „Haus Sonnenhof, Götzis“ (19,8 kWp, Speicher
15 kWh, GEA mit 6 Wohnungen, Kunde ist Betreiber).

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
