# Datenschutz: Kurzbewertung der Energie-App (DSGVO)

Stand 14.12.2026, Grundlage: Code in diesem Ordner. Nur Fakten und offene Punkte, **keine
Rechtsberatung**. Annahmen sind als *Annahme* gekennzeichnet. Vor dem Echtbetrieb rechtlich prüfen
lassen. Der Demo-Modus verarbeitet keine echten Kundendaten (erfundene Anlage `demo-1`).

## 1. Welche personenbezogenen Daten die App verarbeitet

Messwerte einer Anlage gehören zu einem Haushalt und sind damit personenbezogen. In 5-Minuten-Auflösung
zeigen sie den Tagesablauf (wann jemand zu Hause ist, Urlaub, Autoladen).

| Daten | Herkunft | Wo und wie lange | Zweck |
|---|---|---|---|
| Benutzername, Name („Familie …“), Passwort-Hash (PBKDF2), Anlagen-Zuordnung | `ENERGIE_KUNDEN` (später CRM) | Umgebung des Servers, bis zur Änderung | Anmeldung, Zugriff nur auf eigene Anlagen |
| Anlagenname (enthält oft den Kundennamen), Adresse (`plantAddress` → `ort`), Leistung, Speicher, Inbetriebnahme | Huawei, Anlagenliste | Arbeitsspeicher, bis 24 h | Anzeige |
| Messwerte: PV, Verbrauch, Netzbezug, Einspeisung, Speicher | Huawei | Arbeitsspeicher, 5 min bis 24 h | Anzeige |
| Meldungen: Alarmtext, Gerätename, Seriennummer | Huawei | Arbeitsspeicher, 10 min | Anzeige |
| Weitere Felder der Anlagenliste: Kontaktperson, Kontaktweg, Koordinaten (laut Beispielantwort, Quelle [IO] in `huawei/client.py`) | Huawei | Arbeitsspeicher, 24 h, **nicht** an die App | keiner (siehe 3.8) |
| Sitzungs-Cookie: Benutzername und Ablauf, signiert, nicht verschlüsselt | Server → Browser | Browser, 30 Tage (`SITZUNG_TAGE`) | Anmeldung |
| IP-Adresse, Zeit, Pfad mit Anlagen-ID und Datum, Statuscode | jede Anfrage | Zugriffsprotokoll von uvicorn → Docker-Log; **ohne Rotation unbegrenzt** | Betrieb, Fehlersuche, Sicherheit |
| IP-Adresse und eingegebener Benutzername bei Anmeldeversuchen | Login | Arbeitsspeicher, 15 min nach dem letzten Versuch (gelöscht beim nächsten Anmeldeversuch danach); ins Log nur die IP, wenn die Bremse greift | Schutz vor Durchprobieren |
| Gewählte Anlagen-ID (`fixpv.anlage`) | App | `localStorage` des Geräts, **bleibt nach dem Abmelden** | Auswahl merken |

Nicht verarbeitet (geprüft): keine Tracker, keine Analyse, keine Datenbank, keine Dateien auf dem
Server, keine Anfragen an fremde Server aus der App (CSP erlaubt nur die eigene Adresse). Der
Service Worker speichert nur App-Dateien, keine Messwerte. Ins Log kommen keine Passwörter, Tokens,
Benutzernamen oder Messwerte. Huawei-Zugangsdaten stehen nur in der Server-Umgebung.

## 2. Empfänger und Orte

- **Huawei FusionSolar** als Datenquelle: laut README [1] Digital Power Technologies B.V. (NL),
  Speicherort Open Telekom Cloud. Rolle (Verantwortlicher oder Auftragsverarbeiter) offen, siehe
  README „Offene Punkte“ Nr. 5.
- **Hoster** des Servers (noch nicht entschieden, Vorschlag: EU): sieht Arbeitsspeicher, Logs und `.env`.
- **FIX PV intern:** Zugänge mit `"anlagen": ["*"]` sehen alle Anlagen aller Kunden.
- **E-Mail an FIX PV** (Link in der App): übergibt Anlagenname und -ID an das Mailprogramm des
  Kunden. Der Kunde löst das selbst aus.

## 3. Was für den Echtbetrieb fehlt

1. **Datenschutzerklärung** (Art. 13): fehlt, in der App gibt es keinen Link dazu. Inhalt u. a. Zweck,
   Rechtsgrundlage, Empfänger (Huawei, Hoster), Speicherdauer (Tabelle oben), Rechte, Kontakt.
   Im Anmeldebildschirm und auf der Seite „Meldungen“ verlinken.
2. **Rechtsgrundlage:** *Annahme:* Vertrag (Art. 6 Abs. 1 lit. b), wenn die App zur Leistung von
   FIX PV gehört; sonst Einwilligung. Dazu klären, ob der Kunde dem Datenabruf bei Huawei zustimmen
   muss (README „Offene Punkte“ Nr. 1, OAuth). *Annahme:* Sitzungs-Cookie und `localStorage` sind
   technisch erforderlich (§ 165 Abs. 3 TKG 2021), ein Einwilligungsbanner ist dann nicht nötig.
3. **Verträge:** Auftragsverarbeitung (Art. 28) mit dem Hoster. Rolle von Huawei und nötige
   Verträge klären (siehe 2.).
4. **Verzeichnis von Verarbeitungstätigkeiten** (Art. 30) um die App ergänzen.
5. **Löschkonzept:**
   - Vertragsende: Zugang aus `ENERGIE_KUNDEN` (später CRM) entfernen und neu starten (die
     Einstellung wird beim Start gelesen). Danach gelten seine Sitzungen nicht mehr, der Server prüft
     die Kundenliste bei jeder Anfrage. Benutzernamen nicht innerhalb von `SITZUNG_TAGE` neu vergeben,
     sonst gilt ein altes Cookie für den neuen Kunden.
   - Logs: Rotation und Frist festlegen, z. B. `docker run --log-opt max-size=10m --log-opt max-file=3`.
     *Annahme:* 14 Tage genügen für Fehlersuche und Angriffserkennung.
   - Arbeitsspeicher: flüchtig, ein Neustart leert alles.
   - Gerät: Abmelden löscht das Cookie, aber nicht `fixpv.anlage` (Frontend, offen).
   - Daten bei Huawei bleiben dort; sie löscht die App nicht.
6. **Protokollierung:** Das Zugriffsprotokoll nennt IP und Anlagen-ID, aber keinen Benutzer. Wer mit
   einem internen `"*"`-Zugang welche Anlage angesehen hat, ist damit nicht nachvollziehbar. Falls
   nötig, ein Audit-Log für interne Zugänge ergänzen. Interne Zugänge je Person, nicht geteilt.
7. **Betroffenenrechte:** Ablauf für Auskunft, Berichtigung und Löschung festlegen. Erstes Passwort
   sicher übermitteln. Passwort zurücksetzen geht nur über FIX PV; dabei die Identität prüfen.
8. **Datenminimierung:** Nicht genutzte Felder der Huawei-Anlagenliste (Kontaktperson, Kontaktweg,
   Koordinaten) gleich nach dem Abruf verwerfen. Prüfen, ob `ort` die volle Adresse braucht.
9. **Technische Maßnahmen** (Art. 32). Umgesetzt: HTTPS-Cookie (HttpOnly, SameSite=Lax), PBKDF2
   mit 600.000 Runden, Zugriff nur auf eigene Anlagen, Login-Bremse, Sicherheits-Header mit CSP,
   keine Daten im Service-Worker-Cache. Offen: einzelne Sitzungen lassen sich nicht widerrufen (nur
   alle, durch ein neues `ENERGIE_SECRET`); keine Zwei-Faktor-Anmeldung für interne `"*"`-Zugänge.
10. **Datenschutz-Folgenabschätzung** (Art. 35): prüfen lassen, ob sie für feingranulare
    Verbrauchsdaten nötig ist.
