# FIX PV Energie-App

Kunden-App für Huawei-PV-Anlagen: Live-Werte, Tages- und Monatsverlauf, Meldungen und
Kontakt zu FIX PV. FastAPI-Backend und statische PWA (mobil zuerst, ohne Build-Schritt).
Schnittstellen und Zuständigkeiten: [VERTRAG.md](VERTRAG.md).

## Stand

- **Prototyp mit Beispieldaten** (`DATENQUELLE=demo`): eine erfundene Anlage, Demo-Login
  Benutzer `demo`, Passwort `demo` (nur in diesem Modus).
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
   **System → Company Management → Northbound Management → Add** [3].
   - Eigener Benutzer nur für diese App. Der Name darf nicht der FusionSolar-Login sein,
     Passwort 8 bis 32 Zeichen [3].
   - *Associated user*: ein Benutzer, der unter *User Management* für die Anlagen
     berechtigt ist [3].
   - *Deadline* ist das Ende der Datenbereitstellung [3]: Datum notieren.
   - *Basic APIs* einschalten [3].
   - **Nur die benötigten Anlagen freigeben.** Die Auswahl „ganze Firma“ umfasst auch alle
     künftigen Anlagen [3].
2. **Einstellungen setzen** (`.env`):
   - `DATENQUELLE=huawei`, `HUAWEI_BENUTZER`, `HUAWEI_PASSWORT`.
   - `HUAWEI_BASIS_URL` nur ändern, wenn die Anlagen nicht auf dem EU-Server liegen.
     Huawei schreibt die API-Adressen als `https://<Domain des Managementsystems>/thirdData/...` [2],
     das EU-Portal ist `https://eu5.fusionsolar.huawei.com` [1] (Standardwert).
     *Annahme:* Die Anlagen von FIX PV liegen dort. Prüfen: Adresszeile nach dem Login.
   - `ENERGIE_SECRET` setzen, sonst gelten Anmeldungen nur bis zum nächsten Neustart.
   - `ENERGIE_KUNDEN`: Kunden mit Passwort-Hash und Anlagen-IDs. Hash erzeugen mit
     `python -m energie.auth` (oder `docker run --rm -it fixpv-energie python -m energie.auth`).
     Der Demo-Zugang entfällt im Huawei-Modus.
3. **Neu starten und prüfen:** `GET /api/gesundheit` meldet `"datenquelle": "huawei"`.

Anlagen-IDs aus `/api/anlagen` übernehmen (mit einem internen Zugang `"anlagen": ["*"]`),
nicht aus dem Portal: Die Huawei-Doku hat FAQ dazu, warum die ID der Anlagenliste von der
im Portal abweicht und je API-Konto verschieden sein kann [2].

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
| Monat | 1 h |
| Meldungen | 10 min |
| Anlagen | 24 h |

Gleichzeitige Anfragen nach demselben Wert lösen nur einen Abruf aus; zusätzlich bremst
`energie/huawei/drossel.py` die Abrufe. Zwischenspeicher und Bremse liegen im Arbeitsspeicher
eines Prozesses: **genau einen Prozess starten** (kein `--workers`, ein Container). Nach
einem Neustart wird neu abgerufen.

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
