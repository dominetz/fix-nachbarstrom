# Datenschutz: Kurzbewertung der Energie-App (DSGVO)

Stand 21.12.2026 (mit WOW-Runde: Live-Szene, Einblicke, Jahresrückblick; Huawei-API-Vertrag in
Abschnitt 4; neu: Gemeinschafts-Runde mit Datenbank, Freunden, Einstellungen, Vergleich, GEA, Wallbox und
Huawei OAuth in Abschnitt 5), Grundlage: Code in diesem Ordner und die Huawei-Unterlagen vom 17.12.2026
(nicht im Repo). Nur Fakten und offene Punkte, **keine Rechtsberatung**. Annahmen sind als *Annahme*
gekennzeichnet, Punkte für die Juristin mit **juristisch prüfen**. Vor dem Echtbetrieb rechtlich prüfen
lassen. Der Demo-Modus verarbeitet keine echten Kundendaten (erfundene Anlagen `demo-1` bis `demo-3`,
erfundene Freunde und Vergleichsanlagen).

## 1. Welche personenbezogenen Daten die App verarbeitet

Messwerte einer Anlage gehören zu einem Haushalt und sind damit personenbezogen. In 5-Minuten-Auflösung
zeigen sie den Tagesablauf (wann jemand zu Hause ist, Urlaub, Autoladen).

| Daten | Herkunft | Wo und wie lange | Zweck |
|---|---|---|---|
| Benutzername, Name („Familie …“), Passwort-Hash (PBKDF2), Anlagen-Zuordnung | `ENERGIE_KUNDEN` (später CRM) | Umgebung des Servers, bis zur Änderung | Anmeldung, Zugriff nur auf eigene Anlagen |
| Anlagenname (enthält oft den Kundennamen), Adresse (`plantAddress` → `ort`), Leistung, Speicher, Inbetriebnahme | Huawei, Anlagenliste | Arbeitsspeicher, bis 24 h | Anzeige |
| Messwerte: PV, Verbrauch, Netzbezug, Einspeisung, Speicher | Huawei | Arbeitsspeicher, 5 min bis 24 h; Tagesbilanzen abgeschlossener Monate gepackt bis 90 Tage (Monatsarchiv), Huawei-Rohdaten vergangener Monate bis 48 h. Im Huawei-Betrieb auch von Anlagen ohne App-Zugang (ein Abruf liefert bis zu 100 Anlagen; die letzten 25 Monate gehen für alle ins Archiv, siehe 3.8; ohne Zustimmung des Eigentümers nicht gedeckt, Abschnitt 4, Nr. 3) | Anzeige, Einblicke |
| Meldungen: Alarmtext, Gerätename, Seriennummer | Huawei | Arbeitsspeicher, 10 min | Anzeige |
| Koordinaten der Anlage, auf 2 Nachkommastellen gerundet (ca. 1 km, Ortsebene) | Huawei, Anlagenliste | Arbeitsspeicher, bis 24 h; **an die App** (`breitengrad`/`laengengrad`) | Sonnenstand und Himmel in der Live-Szene |
| Weitere Felder der Anlagenliste: Kontaktperson, Kontaktweg, genaue Koordinaten (laut Beispielantwort, Quelle [IO] in `huawei/client.py`) | Huawei | Arbeitsspeicher, 24 h, **nicht** an die App | keiner (siehe 3.8) |
| Abgeleitete Einblicke: geschätzter Vorteil in €, CO2, Rekorde, Serie, Abzeichen, Tipps, Speicher-Potenzial, Jahresrückblick (bis 24 Monate bzw. jedes Jahr seit der Inbetriebnahme) | aus den Messwerten berechnet | Arbeitsspeicher, 1 min bis 24 h | Anzeige; Tipps mit Angeboten siehe 3.12 |
| Merker der App: gesehene Abzeichen, ausgeblendete Tipps, gezeigte Rekord-Feier (`fixpv.abzeichen.*`, `fixpv.tipp.*`, `fixpv.feier.*`: Anlagen-ID, Abzeichen- bzw. Tipp-ID, Datum; keine Messwerte); seit der Gemeinschafts-Runde auch die zuletzt gesehene Stufe je Anlage und Kategorie (`fixpv.stufe.*`), ausgeblendete Produkt-Hebel und SmartAssistant-Karte mit Datum (`fixpv.hebel.*`, `fixpv.angebot.*`) und die Antwort auf die Warmwasser-Frage (`fixpv.warmwasser.*`: Strom, Wärmepumpe oder anders; geht nie an den Server) | App | `localStorage` des Geräts: Tipp und Feier bis zum Folgetag, Hebel und SmartAssistant-Karte bis zum gemerkten Datum (höchstens 12 Monate), Abzeichen, Stufen und Warmwasser-Antwort bis zum Abmelden; Abmelden und Ablauf der Sitzung löschen sie (`vergissMerker` in `static/app.js`) | Anzeige nicht wiederholen, Schätzung der SmartAssistant-Karte |
| Einladungscode aus einem geöffneten Link (`#einladung/<code>`) | Link eines Freundes | `sessionStorage` des Tabs (`fixpv.einladung`), bis die App die Einladung nach der Anmeldung öffnet; Abmelden und Schließen des Tabs löschen ihn auch. Die Adresse zeigt ihn gleich nach dem Öffnen nicht mehr (`#live`); im Browserverlauf kann der Link bleiben, der Code gilt aber nur einmal und 7 Tage | Einladung nach der Anmeldung öffnen (5.2) |
| Benutzername und Zeitpunkte von Änderungen (Bremsen): Einstellungen speichern, Einladungen erstellen, Codes prüfen oder annehmen, FusionSolar verbinden | jede dieser Anfragen | Arbeitsspeicher, 1 h (Einladungen erstellen: 24 h); ein Neustart leert ihn; nicht ins Log | Schutz vor Missbrauch und Durchprobieren von Codes |
| Sitzungs-Cookie: Benutzername und Ablauf, signiert, nicht verschlüsselt | Server → Browser | Browser, 30 Tage (`SITZUNG_TAGE`) | Anmeldung |
| IP-Adresse, Zeit, Pfad mit Anlagen-ID und Datum, Statuscode | jede Anfrage | Zugriffsprotokoll von uvicorn → Docker-Log; **ohne Rotation unbegrenzt** | Betrieb, Fehlersuche, Sicherheit |
| IP-Adresse und eingegebener Benutzername bei Anmeldeversuchen | Login | Arbeitsspeicher, 15 min nach dem letzten Versuch (gelöscht beim nächsten Anmeldeversuch danach); ins Log nur die IP, wenn die Bremse greift | Schutz vor Durchprobieren |
| Gewählte Anlagen-ID (`fixpv.anlage`) | App | `localStorage` des Geräts, bis zum Abmelden oder Ablauf der Sitzung | Auswahl merken |
| Einstellungen je Kunde: Benutzername, zufällige Kennung (12 Zeichen, für Freundschaften), Anzeigename (nur wenn vom Namen in `ENERGIE_KUNDEN` abweichend), Wahl zu Vergleich und Angeboten, Werte für Freunde, für Freunde freigegebene Anlagen-IDs, Zeit der Änderung | Kunde; die Zeile entsteht beim ersten Aufruf von Einstellungen oder Freunden | `energie.db`, Tabelle `kunden`, bis zur Löschung (5.7) | Freunde, Widerspruch zum Vergleich, Abwahl der Angebote (5.2, 5.3) |
| Freundschaften: die zwei Benutzernamen, seit wann | Annahme einer Einladung | `energie.db`, `freundschaften`, bis einer der beiden sie beendet oder gelöscht wird; fehlt ein Konto in `ENERGIE_KUNDEN`, ist sie sofort unsichtbar | Anzeige bei Freunden (5.2) |
| Einladungen: zufällige ID, SHA-256 des Codes (nie der Code), einladender und annehmender Benutzer, Zeiten | Kunde | `energie.db`, `einladungen`; gilt 7 Tage, gelöscht 30 Tage nach Ablauf oder Annahme | Einmal-Code prüfen, Grenzen (5.2) |
| Stand der Stufen je Anlage für Freunde: Datum, Stufe je Kategorie außer Gemeinschaft, Werte wie „62,6 %“ | beim Abruf der eigenen Einblicke berechnet | `energie.db`, `stufen_stand`, nur solange die Anlage mit mindestens einem Freund geteilt ist (sonst sofort bzw. beim täglichen Aufräumen gelöscht); Werte sehen Freunde nur mit Freigabe | Anzeige bei Freunden ohne Huawei-Abruf (5.2) |
| Kontingent-Zähler: Benutzer, Art (Basis, Steuerung), UTC-Tag, Anzahl | App (Wallbox-Änderungen, Abrufe über OAuth) | `energie.db`, `kontingent`, 30 Tage | Grenzen von Huawei je Eigentümer einhalten (5.5) |
| Huawei-Tokens je Eigentümer (Zugang, Erneuerung) mit Ablauf und „verbunden seit“; offene Anmelde-Zustände nur als Hash | Huawei OAuth nach Freigabe durch den Eigentümer | `energie.db`, `huawei_token` mit AES-GCM verschlüsselt (Schlüssel `TOKEN_SCHLUESSEL` nur in der Server-Umgebung), bis „Verbindung trennen“, abgelehnter Erneuerung oder Löschung; Zustände 10 min | Steuerbefehle, in dieser Runde noch keine (5.5) |
| Vergleichstabellen `vergleich.json`: Quantile P1 bis P99, Median und Anzahl je Kategorie, Zeitraum und Gruppe (ab 20 Anlagen), Summen über alle Anlagen; keine Einzelwerte | wöchentlich aus den Messwerten aller Anlagen ohne Widerspruch (nur Huawei-Betrieb) | `DATEN_ORDNER`, bis zum nächsten Lauf (überschrieben) | Vergleichsbänder wie „Top 20 %“ (5.3) |
| GEA-Summen je Monat und Jahr (abgegeben, im Haus genutzt, ins Netz, Verbrauch der Wohnungen nur ab 3 Wohnungen), Name der GEA, Datenstand | Nachbarstrom-Plattform (`GEA_URL`) oder Datei (`GEA_ORDNER`), Werte des Netzbetreibers (EDA) | Arbeitsspeicher: laufendes Jahr 24 h, Vorjahre 7 Tage; Dateien legt FIX PV selbst ab; keine Datenbank | Anzeige für den Betreiber der GEA (5.4) |

Dateien auf dem Server gibt es seit der Gemeinschafts-Runde, aber nur im Ordner `DATEN_ORDNER` (Standard
`./daten`, im Image `/app/daten` als Volume; Rechte 0700): die SQLite-Datei `energie.db` (0600, daneben
`-wal` und `-shm`) mit den Tabellen oben und `vergleich.json`. Messwerte, Meldungen und GEA-Werte hält der
Server weiter nur im Arbeitsspeicher. Die Datenbank selbst ist nicht verschlüsselt (nur die Tokens darin):
Datenträger beim Hoster verschlüsseln, Sicherungen wie die Datenbank schützen und mit denselben Fristen
löschen (**juristisch prüfen**: Frist für Sicherungen). Nicht verarbeitet (geprüft): keine Tracker, keine
Analyse, keine Verbindung zu sozialen Netzwerken (Einladungslinks gibt der Kunde selbst weiter), keine
Anfragen an fremde Server aus der App (CSP erlaubt nur die eigene Adresse). Der Service Worker speichert
nur App-Dateien, keine Messwerte. Ins Log kommen keine Passwörter, Tokens, Einladungscodes, Anzeigenamen
oder Messwerte, Benutzernamen nur beim Verbinden und Trennen der FusionSolar-Freigabe, auch wenn die App
selbst trennt, weil Huawei die Erneuerung ablehnt oder die gespeicherte Freigabe nicht mehr lesbar ist
(5.5). Bei Fehlern stehen dort Anlagen-IDs (Einblicke, Stufen für Freunde, Wallbox) bzw. GEA-Schlüssel und
Jahr mit der Art des Fehlers, ohne Werte.
Huawei-Zugangsdaten und `GEA_TOKEN` stehen nur in der Server-Umgebung.

## 2. Empfänger und Orte

- **Huawei FusionSolar** als Datenquelle: laut README [1] Digital Power Technologies B.V. (NL),
  Speicherort Open Telekom Cloud. Dieselbe Gesellschaft ist Vertragspartner des API-Vertrags
  (Vertrag 1.1). Rolle: Huawei und FIX PV sind unabhängige Verantwortliche, FIX PV für die über die
  API bezogenen Daten (Vertrag 6.1b, Abschnitt 4, Nr. 1). Huawei darf die Nutzung der API
  überwachen (Vertrag 3.1).
- **Hoster** des Servers (noch nicht entschieden, Vorschlag: EU): sieht Arbeitsspeicher, Logs und `.env`.
- **FIX PV intern:** Zugänge mit `"anlagen": ["*"]` sehen alle Anlagen aller Kunden.
- **E-Mail an FIX PV** (Link in der App): übergibt Anlagenname und -ID an das Mailprogramm des
  Kunden, die Speicher-Beratung zusätzlich die geschätzten Speicherwerte. Der Kunde löst das selbst aus.
- **Teilen** (Rekord, Meilenstein, Bild „Mein Solarjahr“): nur auf Knopfdruck, über das Teilen-Menü
  des Geräts oder als Bilddatei. Inhalt: Kennzahlen, Annahmen, Logo und Webadresse von FIX PV; kein
  Anlagenname, kein Ort, keine Anlagen-ID (Test: `tests/test_sicherheit_wow.py`). Das Jahresbild zeigt
  zusätzlich den Ring der Tageserträge, das Datum des besten Tages und den Zeitraum; im ersten Jahr
  beginnt der Zeitraum mit dem Tag der Inbetriebnahme.
- **Nachbarstrom-Seite** (`NACHBARSTROM_URL`, nur https): Link in einem Tipp. Beim Öffnen sieht diese
  Seite die IP-Adresse; die App gibt keine Daten mit (kein Referrer, keine Parameter).
- **Freunde** (erst nach angenommener Einladung): Anzeigename, „Freunde seit“, je freigegebener Anlage
  „Anlage“ bzw. „Anlage 1, 2 …“ mit den Stufen außer Gemeinschaft und dem Datum ihres Stands, Werte nur
  mit Freigabe; nie Ort, Anlagenname, Anlagen-ID, Vergleich oder GEA-Zahlen. Das Datum zeigt ungefähr, wann
  jemand mit Zugang zur Anlage zuletzt die Einblicke geöffnet hat. Standard-Anzeigename ist der Name aus
  `ENERGIE_KUNDEN` (oft „Familie …“), änderbar in den Einstellungen (5.2).
- **Andere Kunden** sehen im Vergleich nur Bänder („Top 20 %“) über mindestens 20 Anlagen, nie Werte,
  Ränge oder Namen einzelner (5.3).
- **Nachbarstrom-Plattform** (`GEA_URL`, nur https): Der Server holt dort die GEA-Summen; in der Anfrage
  stehen nur GEA-Schlüssel, Jahr und das Token von FIX PV, keine Kundendaten (5.4).

## 3. Was für den Echtbetrieb fehlt

1. **Datenschutzerklärung** (Art. 13): fehlt, in der App gibt es keinen Link dazu. Inhalt u. a. Zweck,
   Rechtsgrundlage, Empfänger (Huawei, Hoster), Speicherdauer (Tabelle oben), Rechte, Kontakt.
   Im Anmeldebildschirm und auf der Seite „Meldungen“ verlinken. Pflicht auch nach Vertrag 6.3: gut
   sichtbar, mit Erhebung, Nutzung und Weitergabe an Huawei und Dritte, ausdrücklich auch für Werbung
   (3.12); Huawei als Datenquelle und eigener Verantwortlicher (Abschnitt 4, Nr. 1).
2. **Rechtsgrundlage:** *Annahme:* Vertrag (Art. 6 Abs. 1 lit. b), wenn die App zur Leistung von
   FIX PV gehört; sonst Einwilligung. Geklärt: Unabhängig davon verlangt Huawei vor dem Abruf die
   Zustimmung des Eigentümers, auch im API-Konto-Modus (Referenz 3.2, Huawei-Mail vom 17.12.2026,
   Antworten 5 und 8; Vertrag 6.1a lässt daneben eine andere Rechtsgrundlage zu); Ablauf in
   Abschnitt 4, Nr. 2. Welche Rechtsgrundlage trägt und ob die Zustimmung die Anforderungen an eine
   Einwilligung (Art. 7) erfüllen muss: Juristin.
   *Annahme:* Sitzungs-Cookie und `localStorage` sind technisch erforderlich (§ 165 Abs. 3 TKG 2021),
   ein Einwilligungsbanner ist dann nicht nötig (Vertrag 6.3 verlangt für Cookies eine Einwilligung
   oder eine andere Rechtsgrundlage).
3. **Verträge:** Auftragsverarbeitung (Art. 28) mit dem Hoster. Huawei ist laut Vertrag 6.1b kein
   Auftragsverarbeiter, sondern unabhängiger Verantwortlicher. *Annahme:* daher kein Vertrag nach
   Art. 28 oder 26 mit Huawei nötig; Juristin prüfen. Der API-Vertrag gilt laut seiner Präambel mit
   der ersten Nutzung der API als angenommen; Pflichten in Abschnitt 4.
4. **Verzeichnis von Verarbeitungstätigkeiten** (Art. 30) um die App ergänzen, mit dem Abruf über
   die Huawei-API (Quelle, Zustimmung, Speicherdauer).
5. **Löschkonzept:**
   - Vertragsende: Zugang aus `ENERGIE_KUNDEN` (später CRM) entfernen und neu starten (die
     Einstellung wird beim Start gelesen), dazu `python -m energie.freunde --loeschen <benutzer>` (5.7). Danach gelten seine Sitzungen nicht mehr, der Server prüft
     die Kundenliste bei jeder Anfrage. Benutzernamen nicht innerhalb von `SITZUNG_TAGE` neu vergeben,
     sonst gilt ein altes Cookie für den neuen Kunden. Dazu die Anlage vom API-Konto lösen
     (Abschnitt 4, Nr. 2).
   - Logs: Rotation und Frist festlegen, z. B. `docker run --log-opt max-size=10m --log-opt max-file=3`.
     *Annahme:* 14 Tage genügen für Fehlersuche und Angriffserkennung. Nötig auch wegen Vertrag 5.4a
     und 6.3 (Abschnitt 4, Nr. 3).
   - Arbeitsspeicher: flüchtig, ein Neustart leert ihn; `DATEN_ORDNER` bleibt (Fristen in Abschnitt 1).
   - Gerät: Abmelden und Ablauf der Sitzung löschen die Merker `fixpv.*` (gewählte Anlage, Feier,
     Abzeichen, Tipps) außer dem Hinweis `fixpv.ios-hinweis` (`vergissMerker` in `static/app.js`).
     Das Cookie entfernt der Server beim Abmelden aus dem Browser; ohne Netz bleibt es bis zum Ablauf.
   - Daten bei Huawei bleiben dort; sie löscht die App nicht.
   - Ende des Huawei-Vertrags oder des Zugangs zur API: alles Gespeicherte sofort löschen
     (Vertrag 7.2), Ablauf in Abschnitt 4, Nr. 4.
6. **Protokollierung:** Das Zugriffsprotokoll nennt IP und Anlagen-ID, aber keinen Benutzer. Wer mit
   einem internen `"*"`-Zugang welche Anlage angesehen hat, ist damit nicht nachvollziehbar. Falls
   nötig, ein Audit-Log für interne Zugänge ergänzen. Interne Zugänge je Person, nicht geteilt.
7. **Betroffenenrechte:** Ablauf für Auskunft, Berichtigung und Löschung festlegen. Erstes Passwort
   sicher übermitteln. Passwort zurücksetzen geht nur über FIX PV; dabei die Identität prüfen.
8. **Datenminimierung:** Nicht genutzte Felder der Huawei-Anlagenliste (Kontaktperson, Kontaktweg)
   gleich nach dem Abruf verwerfen; Koordinaten nur gerundet weitergeben (umgesetzt). Prüfen, ob
   `ort` die volle Adresse braucht. Im Huawei-Betrieb hält der Server Tageswerte aller Anlagen des Kontos, auch von Kunden ohne
   App-Zugang (Huawei liefert sie gemeinsam; so kostet ein Monat nur einen Abruf). Beschränken:
   Ohne Zustimmung des Eigentümers dürfen wir seine Daten nach Huaweis Vorgaben nicht abrufen
   (Referenz 3.2, Huawei-Mail vom 17.12.2026, Antwort 8; Vertrag 6.1a). Vorschlag in Abschnitt 4,
   Nr. 3.
9. **Technische Maßnahmen** (Art. 32). Umgesetzt: HTTPS-Cookie (HttpOnly, SameSite=Lax), PBKDF2
   mit 600.000 Runden, Zugriff nur auf eigene Anlagen, Login-Bremse, Sicherheits-Header mit CSP,
   keine Daten im Service-Worker-Cache. Offen: einzelne Sitzungen lassen sich nicht widerrufen (nur
   alle, durch ein neues `ENERGIE_SECRET`); keine Zwei-Faktor-Anmeldung für interne `"*"`-Zugänge.
   Vertrag 3.2 verlangt ein Schutzniveau mindestens wie Huaweis Datenschutzstandards und die Meldung
   unbefugter Zugriffe an die Kunden, soweit gesetzlich nötig (Abschnitt 4, Nr. 1).
10. **Datenschutz-Folgenabschätzung** (Art. 35): prüfen lassen, ob sie für feingranulare
    Verbrauchsdaten nötig ist.
11. **Eigentümerwechsel:** Der Zugang gilt je Anlage ohne Beginn-Datum. Ein neuer Eigentümer sähe
    Tages- und Monatswerte, Einblicke (24 Monate) und Jahresrückblicke aus der Zeit des Vorbesitzers.
    Vor dem Echtbetrieb: je Kunde und Anlage ein „sichtbar ab“-Datum (CRM), alle Abfragen darauf
    begrenzen. Die Zustimmung des Vorbesitzers gilt nicht für den neuen Eigentümer: Er stimmt selbst
    zu und gibt *API Access* frei (Abschnitt 4, Nr. 2).
12. **Angebote aus Messwerten:** Die Tipps „Speicher nachrüsten“ und „Nachbarstrom“ entstehen aus den
    Verbrauchsdaten des Kunden und werben für Leistungen von FIX PV. Sie bleiben in der App, bis der
    Kunde selbst schreibt. Prüfen, ob dafür Zweck, Rechtsgrundlage und eine Abwahl in der
    Datenschutzerklärung stehen müssen. Vertrag 6.3 verlangt, Werbung in der Datenschutzerklärung zu
    beschreiben, und bindet die Daten an den Zweck. Vorschlag: in der Zustimmung (Abschnitt 4, Nr. 2)
    als eigener, abwählbarer Punkt. Umgesetzt: Schalter „Hinweise auf Angebote“ in den Einstellungen,
    Standard an; aus heißt keine Produkt-Hebel und keine SmartAssistant-Werbekarte. Standard an
    (Werbung): **juristisch prüfen**.

## 4. Huawei-API-Vertrag: Folgen für die App

Grundlagen, gelesen am 17.12.2026: „Agreement on Use of Huawei APIs“, Issue 01 vom 30.04.2024
(„Vertrag“ mit Klauselnummer), Huawei SmartPVMS 26.2.0 NBI Reference, Issue 03 vom 23.10.2026
(„Referenz“ mit Kapitelnummer), und die Antworten von Huawei Austria auf unsere acht Fragen
(Huawei-Mail vom 17.12.2026). Nummern ohne Zusatz wie „3.5“ meinen Abschnitt 3 dieses Dokuments.
Die Unterlagen liegen in der internen Projektablage, nicht im Repo (Nr. 6); hier steht nur
sinngemäß, was die App betrifft. Vertragspartner ist die Digital Power Technologies B.V. (Vertrag
1.1); der Vertrag gilt laut seiner Präambel schon mit der Nutzung der API als angenommen. Keine
Rechtsberatung: Punkte mit „Juristin“ vor dem Start mit Kunden prüfen lassen.

1. **Rollen (Vertrag 6.1).** Für die Daten, die die App über die API bezieht, ist FIX PV
   Verantwortlicher; FIX PV und Huawei sind unabhängige Verantwortliche, jede Seite hält das
   Datenschutzrecht selbst ein (Vertrag 6.1b). FusionSolar speichert die Anlagendaten des
   Eigentümers (Huawei-Mail, Antwort 6); dafür ist Huawei selbst verantwortlich. Folgen für FIX PV:
   - Alle Pflichten des Verantwortlichen für die App (Abschnitt 3). *Annahme:* kein Vertrag nach
     Art. 28 oder 26 mit Huawei nötig (3.3).
   - **Datenschutzerklärung** (Vertrag 6.3): gut sichtbar; sagt, welche Daten die App erhebt, wofür
     und was an Huawei und Dritte geht, auch für Werbung (3.12). Huawei als Datenquelle und eigenen
     Verantwortlichen nennen.
   - **Rechtsgrundlage:** Abruf nur nach vorheriger Autorisierung durch den Nutzer der
     Huawei-Produkte oder auf anderer Rechtsgrundlage (Vertrag 6.1a). Huawei verlangt die Zustimmung
     des Eigentümers (Referenz 3.2; Huawei-Mail, Antworten 5 und 8); wir holen sie also immer ein
     (Nr. 2). Ob sie als Einwilligung nach Art. 7 gestaltet sein muss: Juristin.
   - **Zweckbindung** (Vertrag 6.3): nur die in der Zustimmung genannten Zwecke (Anzeige, Einblicke,
     Jahresrückblick, Service durch FIX PV; Tipps mit Angeboten nur mit eigener Zustimmung). Andere
     Zwecke, z. B. Auswertungen über alle Kunden für den Vertrieb, brauchen eine eigene Grundlage.
   - **Speicherdauer** (Vertrag 6.3: nur so lange wie nötig): Tabelle in Abschnitt 1; offen sind die
     Log-Rotation (3.5) und das Monatsarchiv (Nr. 3).
   - **Sicherheitsniveau** (Vertrag 3.2): wirtschaftlich angemessener Schutz, mindestens so hoch wie
     Huaweis Datenschutzstandards; unbefugte Zugriffe den Kunden melden, soweit gesetzlich nötig.
     Welche Standards gemeint sind, sagt der Vertrag nicht: bei Huawei erfragen. Vor dem Start die
     offenen Punkte aus 3.9 schließen und einen Meldeablauf nach Art. 33 und 34 festlegen.
   - Huawei darf die Nutzung überwachen, auch durch Zugriff auf unseren API-Client (Vertrag 3.1). Ob
     dabei Kundendaten an Huawei gehen können und ob das in die Datenschutzerklärung gehört: Juristin.

2. **Voraussetzung je Kunde: Zustimmung und Freigabe „API Access“.** Im API-Konto-Modus holt der
   Firmen-Administrator die Autorisierung des Eigentümers ein und bindet das API-Konto an dessen
   Anlage (Referenz 3.2, 3.2.1). Ist für die Firma *Configure Owner Authorization* aktiv und das
   API-Konto an die Firma gebunden, braucht jede Anlage zusätzlich die Freigabe *API Access*; fehlt
   sie, liefert die API für die Anlage keine oder nur einen Teil der Daten (Referenz 8.3, Schritt 4).
   Huawei verlangt derzeit eine „individuelle Genehmigung“ und die Zustimmung jedes einzelnen
   Eigentümers (Huawei-Mail, Antwort 8); was mit der Genehmigung gemeint ist, bei Huawei nachfragen.
   Ablauf „Kunde bekommt App-Zugang“:
   1. Eigentümer der Anlage feststellen. Nur er stimmt zu; weitere Personen (z. B. Familie) bekommen
      einen Zugang nur mit seiner Zustimmung. Wohnt er nicht selbst dort (z. B. Vermietung): Juristin.
   2. Zustimmung nachweisbar einholen (Formular mit Datum und Fassung, Ablage im CRM), zusammen mit
      Datenschutzerklärung und Nutzungsbedingungen; diese verpflichten den Kunden, Recht und
      API-Vertrag einzuhalten (Vertrag 2.2). Inhalt: Abruf über das API-Konto von FIX PV bei Huawei,
      Zwecke, Speicherdauer samt Monatsarchiv, Auswertungen und Teilen (Nr. 3), Tipps mit Angeboten
      als eigener, abwählbarer Punkt, Widerruf und seine Folgen.
   3. Freigabe *API Access*: der Eigentümer in der FusionSolar-App (*Me → Plant management*, Anlage,
      *Set Permissions*) oder FIX PV im Portal (*Plants → Operation*, Dialog *Set Permissions*), dort
      erst nach dokumentierter Zustimmung (Referenz 8.3, Schritt 4).
   4. Nur diese Anlage an das API-Konto binden (Referenz 3.2.1, Schritt 4; README „Umstellen auf
      Huawei“).
   5. App-Zugang anlegen: Eintrag in `ENERGIE_KUNDEN` (später CRM) mit der Anlagen-ID aus
      `/api/anlagen` und „sichtbar ab“-Datum (3.11); erstes Passwort sicher übermitteln (3.7).
   6. Prüfen, ob Daten kommen; sonst Referenz 8.3.

   Widerruf oder Vertragsende des Kunden: App-Zugang entfernen und neu starten (leert den
   Arbeitsspeicher, 3.5), Anlage vom API-Konto lösen, *API Access* ausschalten (Eigentümer oder
   FIX PV im Portal).
   Eigentümerwechsel: Zustimmung des neuen Eigentümers (3.11).

3. **Vertrag 5.3 und 5.4 gegen die App.** Nicht öffentliche Inhalte eines Nutzers darf FIX PV
   anderen Nutzern oder Dritten nur mit Rechtsgrundlage zeigen, etwa mit ausdrücklicher Einwilligung
   (Vertrag 5.3). Ohne ausdrückliche Erlaubnis des Inhabers der Inhalte oder des Gesetzes verbietet
   Vertrag 5.4 uns und dem, was wir unseren Nutzern erlauben: Datenbanken, dauerhafte Kopien und
   Zwischenspeicher über die Cache-Vorgaben hinaus
   (a); Kopieren, Ändern, abgeleitete Werke, Verkauf, Verbreitung, öffentliche Anzeige oder
   Unterlizenz an Dritte (b); die Quelle falsch darstellen oder Herkunftshinweise entfernen (c, d).
   Die Referenz nennt keine Cache-Vorgaben (Volltextsuche nach „cache“ ohne Treffer). *Annahme:*
   Inhaber der Inhalte ist der Eigentümer; seine Zustimmung (Nr. 2) soll Zwischenspeicher,
   Auswertungen und Teilen deshalb ausdrücklich erlauben.

   | Funktion | Bewertung | Zustimmung | Ändern |
   |---|---|---|---|
   | Zwischenspeicher 5 min bis 24 h (Abschnitt 1) | *Annahme:* zulässig: kurz, nur im Arbeitsspeicher, keine Datenbank, wegen Huaweis Abrufgrenzen nötig (Vertrag 2.5) | nennen | Beim ersten echten Abruf die Antwort-Header `Cache-Control` und `Expires` prüfen, Zeiten danach richten |
   | Monatsarchiv 90 Tage | Grenzfall: länger als ein kurzer Zwischenspeicher (Vertrag 5.4a); spart Abrufe für 24 Monate Einblicke (`cache.py`) | ja, mit Dauer | Juristin; notfalls kürzen (kostet mehr Abrufe) |
   | Daten von Anlagen ohne Zustimmung (Huawei liefert alle gebundenen Anlagen gemeinsam: Live-Werte, Tageswerte, Monatsarchiv) | nicht gedeckt (Vertrag 6.1a, Referenz 3.2, Huawei-Mail, Antwort 8) | fehlt | API-Konto nur an Anlagen mit Zustimmung binden; im Code nur Anlagen mit App-Zugang behalten und archivieren (`cache.py`, `_fuer_alle_archivieren`; `huawei/datenquelle.py`) |
   | Einblicke, Jahresrückblick | *Annahme:* zulässig: nur der Kunde sieht sie, höchstens 24 h gespeichert. Ob schon die Berechnung ein abgeleitetes Werk ist (Vertrag 5.4b): Juristin | ja, Auswertungen nennen | Jahre vor „sichtbar ab“ sperren (3.11) |
   | Teilbild und Teilen | *Annahme:* zulässig, wenn der Nutzer der Eigentümer oder von ihm berechtigt ist: Er teilt selbst, je Bild auf Knopfdruck (Vertrag 5.3), ohne Name, Ort und ID (Abschnitt 2) | ja, Teilen nennen | Quellenhinweis „Daten: Huawei FusionSolar“ in App und Teilbild erwägen (Vertrag 5.4c, d): Juristin |
   | Zugriffsprotokoll mit Anlagen-ID, ohne Rotation unbegrenzt | nicht gedeckt (Vertrag 5.4a, 6.3) | nein | Rotation vor dem Start (3.5) |
   | E-Mail an FIX PV, interne `"*"`-Zugänge, Hoster | *Annahme:* zulässig: FIX PV selbst bzw. Auftragsverarbeiter mit Vertrag (3.3) | nein | interne Zugänge nur nach Bedarf (3.6) |
   | Stand der Stufen für Freunde (`stufen_stand`) | Grenzfall: dauerhaft gespeicherte Ableitung (Vertrag 5.4a, b), anderen Nutzern gezeigt (5.3); nur Stufen, Werte nur auf Wunsch, nur nach Freigabe je Anlage | ja, Freunde nennen | **juristisch prüfen** (5.2) |
   | Vergleichstabellen (`vergleich.json`) | Grenzfall: dauerhafte Auswertung über alle Anlagen (Vertrag 5.4a, b; Zweck 6.3), nur Quantile ab 20 Anlagen, keine Einzelwerte | ja, Vergleich und Widerspruch nennen | **juristisch prüfen** (5.3); Anlagen ohne App-Zugang nicht einbeziehen |

   Die eigene Marke darf FIX PV nach der Autorisierung durch den Eigentümer laut Huawei ohne
   Einschränkung zeigen (Huawei-Mail, Antwort 5); Vertrag 5.4c und d gelten trotzdem.

4. **Vertragsende (Vertrag 7.2, 7.3).** Endet der Vertrag oder der Zugang zu einer API, auch durch
   Huawei (Vertrag 7.1), muss FIX PV die API sofort nicht mehr nutzen und alle
   zwischengespeicherten und gespeicherten Inhalte löschen (Vertrag 7.2). Ablauf: Container stoppen
   oder mit `DATENQUELLE=demo` neu starten (leert Zwischenspeicher, Monatsarchiv und Rohdaten);
   in `DATEN_ORDNER` `vergleich.json`, die Tabelle `stufen_stand` und die Huawei-Tokens löschen (aus
   Huawei-Daten abgeleitet bzw. von Huawei);
   `HUAWEI_BENUTZER` und `HUAWEI_PASSWORT` aus `.env` entfernen; im Portal dem API-Konto alle Anlagen
   entziehen oder es entfernen; Logs mit Anlagen-IDs löschen; Anlagen-IDs bei den App-Zugängen
   entfernen (*Annahme:* sie zählen als über die API bezogene Inhalte); Datum festhalten. Merker auf
   Kundengeräten (Anlagen-ID, keine Messwerte) löscht die App beim Abmelden oder Ablauf der Sitzung.
   Huawei darf unsere Kunden selbst über das Ende informieren (Vertrag 7.2). Vertrag 4.2, 5, 7 und 8
   gelten nach dem Ende weiter (Vertrag 7.3).

5. **Zugangsdaten (Vertrag 4.2a).** Zugangsdaten vertraulich und sicher halten, nie in
   Open-Source-Projekte einbetten. Stand 17.12.2026: Huawei-Zugangsdaten nur in `.env` auf dem
   Server (`.gitignore`, `.dockerignore`), `.env.beispiel` ohne Werte, in der Git-Historie keine
   Werte für `HUAWEI_BENUTZER` oder `HUAWEI_PASSWORT` gefunden; das Token (Referenz 7.1) hält der
   Client nur im Arbeitsspeicher, ins Log kommt es nicht (Abschnitt 1). Das Repo ist öffentlich.
   **Empfehlung:** vor dem Anlegen des API-Kontos auf privat stellen. Gerät ein Passwort doch ins
   Repo, es sofort im Portal ändern; Löschen aus der Historie reicht nicht. Ob ein öffentliches Repo
   als Open-Source-Projekt im Sinn von Vertrag 4.2a gilt: Juristin; privat ist in jedem Fall sicherer.

6. **Vertraulichkeit (Vertrag 4.2b).** Mitteilungen von Huawei und die API-Unterlagen können
   vertrauliche Informationen enthalten; ohne schriftliche Zustimmung Huaweis gehen sie an keine
   Dritten, auch nach Vertragsende. Mail, Vertrag und Referenz (PDF) daher nur in der internen
   Projektablage, nicht im Repo und, solange es öffentlich ist, auch nicht in Issues, Pull Requests
   oder Commit-Nachrichten. Im Repo nur Klausel- und Kapitelnummern mit sinngemäßem Inhalt, keine
   Konditionen aus Mails. Ob schon diese Hinweise unter Vertrag 4.2b fallen: Juristin. Die aktuelle
   Referenz findet der Firmen-Administrator im Portal unter *Company Management → Northbound
   Management → Developer Guide* (Referenz 2).

## 5. Gemeinschaft: Datenbank, Freunde, Einstellungen, Vergleich, GEA, Wallbox, OAuth

Stand 21.12.2026, Grundlage `VERTRAG-GEMEINSCHAFT.md` und der Code (`energie/datenbank.py`,
`einstellungen.py`, `freunde.py`, `wallbox.py`, `vergleich.py`, `gea.py`, `huawei/oauth.py`,
`huawei/kontingent.py`). Was gespeichert wird und wie lange: Tabelle in Abschnitt 1.

1. **Datenbank.** Eine SQLite-Datei `energie.db` in `DATEN_ORDNER` (Ordner 0700, Datei 0600; ein
   vorhandener Ordner mit Rechten für andere ergibt eine Warnung im Protokoll). Die App räumt selbst auf:
   einmal am Tag Einladungen 30 Tage nach Ablauf oder Annahme und Stände der Stufen, die niemand mehr
   sieht; dazu Kontingent-Zähler nach 30 Tagen und abgelaufene Anmelde-Zustände (`huawei/`). Nur der
   Server-Prozess greift zu; Sicherungen enthalten dieselben Daten (Abschnitt 1). Gelöschte Zeilen
   überschreibt SQLite mit Nullen (`secure_delete`); nach dem täglichen Aufräumen, dem Löschen eines Kunden
   (Nr. 7) und dem Trennen von FusionSolar überträgt die App das WAL in die Datei und kürzt es
   (`wal_checkpoint(TRUNCATE)`), damit Gelöschtes auch nicht in freien Seiten oder im `-wal` liegen bleibt.
2. **Freunde.** Ein Kunde erstellt eine Einladung (Einmal-Code, 7 Tage gültig) und gibt den Link selbst
   weiter; der Code steht nur im Anker der Adresse und im Körper von POST-Anfragen, also in keinem
   Zugriffsprotokoll, und gespeichert ist nur sein SHA-256. Freunde werden beide erst mit der Annahme.
   Jeder kann die Freundschaft beenden (für beide sofort), den Anzeigenamen ändern und je Anlage und für
   die Werte freigeben. Der Anzeigename hat 2 bis 40 sichtbare Zeichen, ohne Steuer-, Richtungs- und
   Füllzeichen, und darf nicht wie „FIX PV“ aussehen, auch nicht mit ähnlichen Zeichen (Schutz vor
   Täuschung im Dialog „Einladung von …“). Konten mit `"*"` haben keine Freunde. Ein weitergeleiteter Link lässt einen
   Fremden Freund werden; der Einladende sieht ihn in der Liste und kann ihn entfernen. *Annahme:*
   Rechtsgrundlage ist die Einwilligung durch Einladen bzw. Annehmen und Freigeben (Art. 6 Abs. 1 lit. a).
   **Juristisch prüfen:** Rechtsgrundlage, Speicherung abgeleiteter Stufen (`stufen_stand`), Löschfristen,
   Anzeigename als personenbezogenes Datum (Standard ist der Name aus `ENERGIE_KUNDEN`) und Vertrag 5.3
   (Inhalte anderen Nutzern zeigen), besonders wenn der App-Nutzer nicht der Eigentümer ist.
3. **Einstellungen und Widerspruch zum Vergleich.** Der Vergleich ist für Kunden ohne eigene Wahl an
   (`VERGLEICH_STANDARD`). *Annahme:* Rechtsgrundlage ist das berechtigte Interesse (Art. 6 Abs. 1 lit. f)
   mit Widerspruch (Art. 21) in den Einstellungen statt einer Einwilligung. Ein Widerspruch wirkt sofort
   für die Anzeige und ab dem nächsten Wochenlauf für die Tabellen; er gilt für alle Anlagen des Kunden,
   ein `"*"`-Konto widerspricht nicht für andere. Anlagen ohne App-Zugang gehen im Huawei-Betrieb in die
   Tabellen ein, ohne dass jemand widersprechen kann. **Juristisch prüfen:** berechtigtes Interesse statt
   Einwilligung, Hinweis auf das Widerspruchsrecht (Art. 21 Abs. 4), Anlagen ohne App-Zugang, Verhältnis
   zu Vertrag 5.3 und 5.4a für die Quantil-Tabellen und `stufen_stand` (Abschnitt 4, Nr. 3). „Hinweise auf
   Angebote“ siehe 3.12.
4. **GEA-Anzeige.** Werte des Netzbetreibers (EDA) über die Nachbarstrom-Plattform oder eine Datei, nur
   Summen; unter 3 Wohnungen ohne den Verbrauch der Wohnungen; nie Zählpunkte, Gemeinschafts-ID, Namen
   oder Werte einzelner Wohnungen; keine Datenbank, nicht an Freunde, nicht ins Teilbild oder Protokoll.
   Nur der Kunde mit der GEA-Anlage sieht sie. **Juristisch prüfen:** GEA-Anzeige als zusätzlicher Zweck
   im Auftragsverarbeitungsvertrag (Art. 28), Schwelle von 3 Wohnungen.
5. **Huawei OAuth und Kontingent.** Verbindet ein Eigentümer FusionSolar, speichert die App seine Tokens
   verschlüsselt (an Benutzer und Art gebunden); „Verbindung trennen“ löscht sie, einen Widerruf bei
   Huawei sendet die App in dieser Runde nicht (in der FusionSolar-App möglich). Das Protokoll nennt beim
   Verbinden und Trennen den Benutzernamen, nie Tokens, Codes oder Zustände. Die Kontingent-Zähler
   enthalten nur Anzahlen. **Juristisch prüfen:** Speicherung der OAuth-Tokens (Zweck, Frist, solange
   keine Steuerbefehle gesendet werden).
6. **Wallbox.** Im Huawei-Betrieb liest und steuert die App keine Wallbox (keine Schnittstelle, Abschnitt
   „Freunde, Einstellungen und Wallbox“ im README) und speichert dazu nichts. Im Demo-Modus sind Werte erfunden, Einstellungen liegen
   nur im Arbeitsspeicher bis zum Tagesende. Jedes Übernehmen zählt im Kontingent (nur Anzahlen).
7. **Löschen und Auskunft.** `python -m energie.freunde --loeschen <benutzer>` löscht Einstellungen,
   Einladungen, Freundschaften, nicht mehr geteilte Stände und die Huawei-Verbindung des Benutzers, auch
   aus freien Seiten und WAL der Datei (Nr. 1; Sicherungen nicht); die
   Kontingent-Zähler (nur Anzahlen) laufen nach 30 Tagen ab. Eine Auskunft (Art. 15) über die Tabellen
   geht heute nur von Hand (`sqlite3`); offen: Export für Auskunft und Übertragbarkeit (Art. 20).
