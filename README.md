# Daten-Cockpit

**E-Commerce-Controlling für Amazon, Otto und bol.com**

> [!IMPORTANT]
> **Alle Daten sind synthetisch – Demo Living GmbH (fiktiv).**
> Es gibt keinen Bezug zu einem echten Unternehmen, echten Kunden oder echten Umsätzen.

## Worum es geht

Ein Online-Händler verkauft Küchen- und Alltagsprodukte über Amazon, Otto und bol.com und bekommt von jedem Marktplatz andere Berichte: Bestellungen, Abrechnungen, Lager, Werbung, Retouren. Das Daten-Cockpit führt diese Quellen in einer Datenbank zusammen, prüft sie auf Fehler und rechnet daraus einheitliche Kennzahlen wie Deckungsbeitrag, Werbekostenquote und Lagerreichweite. Ein Dashboard zeigt auf sechs Seiten, wo der Shop Geld verdient, wo er Geld verliert und was als Nächstes zu tun ist.

Alle Daten sind synthetisch: erzeugt mit festem Zufalls-Seed für den fiktiven Shop **Demo Living GmbH (fiktiv)**, Zeitraum Dezember 2025 bis November 2026, Datenstand 30.11.2026. Ein Banner auf jeder Seite des Dashboards weist darauf hin.

Kurzfassung der Ergebnisse für Nicht-Techniker: [`docs/MANAGEMENT-SUMMARY.md`](docs/MANAGEMENT-SUMMARY.md).

## Live-Demo

**https://delightful-pebble-016fbb90f.3.azurestaticapps.net**

- **Standard: Snapshot.** Das Dashboard öffnet sofort mit einem Snapshot der Datenbank (JSON-Dateien, mit dem Code ausgeliefert). Oben auf jeder Seite steht „Snapshot vom …“.
- **„Live laden“** holt dieselben Zahlen direkt aus der Azure SQL Database. Die Datenbank läuft im kostenlosen Free Offer und pausiert, wenn sie nicht gebraucht wird. Beim ersten Klick muss sie aufwachen: meist 5–15 s, selten bis etwa eine Minute. Währenddessen zeigt das Dashboard „Datenbank startet …“ mit Fortschritt; dauert es zu lange oder geht etwas schief, bleibt der Snapshot sichtbar, mit der Bitte, es erneut zu versuchen. Kommen nur einzelne Views nicht live, zeigt das Dashboard für diese den Snapshot und kennzeichnet die Quelle als „Gemischt“.

## Welche Frage beantwortet jede Seite?

| Seite | Frage | Was man sieht |
|---|---|---|
| Überblick | Wie läuft es diesen Monat? | Kacheln für Umsatz, Deckungsbeitrag, Werbekosten, Retourenquote mit Vormonat und Plan, Umsatz und Deckungsbeitrag je Monat und die drei Empfehlungen des Monats. |
| Deckungsbeitrag | Womit verdienen wir wirklich Geld? | Ein Wasserfall vom Umsatz bis zum Deckungsbeitrag und eine Tabelle je Produkt, Marktplatz und Land, filterbar nach Monat oder Gesamtzeitraum. |
| Lager | Was geht bald aus, was liegt zu lange? | Bestand, Lagerwert und Reichweite in Tagen je Produkt zum Stichtag, mit Ausverkaufsdatum und Ampel gegen die Lieferzeit. |
| Werbung | Lohnt sich die Werbung? | Werbekosten und Werbekostenquote (TACoS) je Marktplatz, die Werbeeffizienz (ACoS) je Monat und alle Kampagnen mit Kennzeichen „über Ziel“. |
| Retouren | Wo kommen Retouren her? | Retourenquote gesamt und je Marktplatz, je Produkt und Marktplatz sowie die Rückgabegründe mit Anteil. |
| Datenqualität | Können wir den Zahlen trauen? | Sieben Prüfungen mit Ampel und Befund in einem Satz; per Klick die betroffenen Datenzeilen. |

<details>
<summary><b>Screenshots aller Seiten</b> (Snapshot, November 2026)</summary>

**Überblick**

![Überblick](docs/screenshots/01-ueberblick.png)

**Deckungsbeitrag**

![Deckungsbeitrag](docs/screenshots/02-deckungsbeitrag.png)

**Lager**

![Lager](docs/screenshots/03-lager.png)

**Werbung**

![Werbung](docs/screenshots/04-werbung.png)

**Retouren**

![Retouren](docs/screenshots/05-retouren.png)

**Datenqualität**

![Datenqualität](docs/screenshots/06-datenqualitaet.png)

**Handy (390 px)**

<img src="docs/screenshots/mobil-ueberblick.png" alt="Überblick auf dem Handy" width="320">

</details>

## Kennzahlenlogik

Alle Kennzahlen entstehen in der Datenbank (T-SQL-Views im Schema `rpt`). Umsätze sind netto, also ohne Umsatzsteuer und nach Abzug der Erstattungen für Retouren. Quoten sind Anteile am jeweiligen Umsatz bzw. an der Stückzahl.

- **Deckungsbeitrag (DB):** DB = Umsatz − Einkaufspreis − Marktplatzgebühren − Versand/Fulfillment − Werbekosten − Retourenkosten. **DB-Quote** = DB ÷ Umsatz.
- **TACoS** (Werbekosten im Verhältnis zum Gesamtumsatz) = Werbekosten ÷ Umsatz netto, je Monat und Marktplatz.
- **ACoS** (Werbekosten im Verhältnis zum Umsatz, den die Werbung gebracht hat) = Werbekosten ÷ Werbeumsatz netto, je Kampagne. Ziel: 25 %.
- **Retourenquote** = retournierte Stück ÷ verkaufte Stück. Ein Bestellmonat gilt erst 30 Tage nach Monatsende als vollständig, deshalb ist die Quote des letzten Monats (November) noch zu niedrig und entsprechend gekennzeichnet.
- **Lagerreichweite** = Bestand am Stichtag ÷ durchschnittlicher Absatz je Tag der letzten 30 Tage. Ist die Reichweite kürzer als die Lieferzeit, lässt sich ein Engpass mit einer normalen Bestellung nicht mehr verhindern: Die Ware käme erst nach dem Ausverkauf an.
- **Soll-Ist** = (Ist − Plan) ÷ Plan, je Monat und Marktplatz, für Umsatz und Deckungsbeitrag.

Alle Formeln mit Annahmen und Rechenbeispielen: [`docs/KENNZAHLEN.md`](docs/KENNZAHLEN.md).

## Plausibilitätsprüfungen

Sieben Prüfungen (Schema `qa`) laufen über die Daten. **Rot** heißt: Abweichung in den Daten, Kennzahlen können falsch sein, bitte klären. **Gelb** heißt: Die Lieferung war fehlerhaft, die Bereinigung hat es behoben. **Grün** heißt: ohne Befund. Ergebnis in den Demo-Daten (Datenstand 30.11.2026):

| # | Prüfung | Ampel | Befund |
|---|---|---|---|
| 1 | Umsatzabgleich (Marktplatz gegen Buchhaltung) | 🔴 rot | Otto 08/2026 weicht +4,2 % von der Buchhaltung ab |
| 2 | Auszahlungsabgleich (Bestellungen gegen Settlement) | 🔴 rot | Amazon-Bestellung 302-0048593-0501621: Provision fehlt im Settlement |
| 3 | Lagerbewegung (Bestandsrückgang gegen Verkäufe) | 🔴 rot | Pfeffermühle Keramik am 17.09.2026: 40 Stück ohne Verkauf verschwunden |
| 4 | Doppelte Bestellpositionen | 🟡 gelb | 3 doppelt gelieferte Bestellpositionen, im ETL entfernt |
| 5 | Snapshot-Lücken (fehlende Lagertage) | 🟡 gelb | 2 Tage ohne Lager-Snapshot (14.03.2026, 22.07.2026), Bestand fortgeschrieben |
| 6 | Preis-Ausreißer | 🟡 gelb | Stückpreis 1.999,00 € bei Listenpreis 19,99 €, im ETL korrigiert |
| 7 | Aktualität der Quellen | 🔴 rot | Werbung bol.com: Stand 27.11.2026, 3 Tage hinter dem Stichtag |

Diese Fehler sind bewusst in die synthetischen Daten eingebaut, damit die Prüfungen etwas zu finden haben. Toleranzen und Logik je Prüfung: [`docs/PRUEFUNGEN.md`](docs/PRUEFUNGEN.md).

## Architektur

```mermaid
flowchart LR
    gen["Generator (Python)<br/>synthetische CSV-Dateien"] -->|Loader, Python| stg

    subgraph sql["Azure SQL Database"]
        stg["stg<br/>Rohdaten, unverändert"] --> etl["etl<br/>Stored Procedures:<br/>typisieren, bereinigen"]
        etl --> core["dim / core<br/>bereinigte Daten"]
        core --> views["rpt / qa<br/>Views: Kennzahlen und Prüfungen"]
    end

    views -->|Lese-User cockpit_reader| api["Python-API<br/>(Azure Functions)"]
    views -->|Export, Python| snap["Snapshot-JSON<br/>(im Repo)"]

    subgraph swa["Azure Static Web Apps"]
        app["React-Dashboard"]
    end

    snap --> app
    api -->|„Live laden“| app
```

- **Geschäftslogik nur in T-SQL:** Bereinigung (Stored Procedures im Schema `etl`), Kennzahlen (Views in `rpt`) und Prüfungen (Views in `qa`) liegen in der Datenbank. Python lädt nur Daten hinein und exportiert sie wieder, JavaScript zeigt nur an.
- **Snapshot und API liefern dasselbe Format:** eine JSON-Datei bzw. Antwort je View. Das Dashboard funktioniert deshalb auch dann, wenn die Datenbank pausiert.
- **Sicherheit:** Die API meldet sich als Lese-User `cockpit_reader` an. Er darf nur die Views in `rpt` und `qa` lesen, keine Tabellen und nichts schreiben. Passwörter stehen nie im Repo.
- **CI/CD:** GitHub Actions baut und testet das Frontend bei jedem Push auf `main` und deployt Dashboard und API nach Azure Static Web Apps. Die Datenbank befüllt ein eigenes Skript.
- **Kosten 0 €:** Azure SQL Database im Free Offer (pausiert automatisch, Kontingent je Monat) und Static Web Apps im Free-Plan.

Mehr dazu: [`docs/DEPLOY.md`](docs/DEPLOY.md) (Azure, Kosten, Sicherheit), [`docs/DATENMODELL.md`](docs/DATENMODELL.md) (Tabellen und Datenvertrag), [`docs/ENTSCHEIDUNGEN.md`](docs/ENTSCHEIDUNGEN.md) (Entscheidungen mit Begründung).

## Mockup

Vor der Umsetzung habe ich alle sechs Seiten als HTML-Entwurf gestaltet: Aufbau, Fragen je Seite, Kacheln, Diagrammtypen und Farben. Die Zahlen im Mockup sind Beispielwerte. Das fertige Dashboard folgt dem Entwurf eng. Abweichungen gibt es dort, wo die echten Daten mehr verlangten, etwa Hinweise auf unvollständige Werbe- und Retourendaten oder eine siebte Prüfung (Aktualität).

| Mockup | Umsetzung |
|---|---|
| ![Mockup Überblick](docs/mockup/01-ueberblick.png) | ![Überblick](docs/screenshots/01-ueberblick.png) |
| ![Mockup Deckungsbeitrag](docs/mockup/02-deckungsbeitrag.png) | ![Deckungsbeitrag](docs/screenshots/02-deckungsbeitrag.png) |
| ![Mockup Lager](docs/mockup/03-lager.png) | ![Lager](docs/screenshots/03-lager.png) |
| ![Mockup Werbung](docs/mockup/04-werbung.png) | ![Werbung](docs/screenshots/04-werbung.png) |
| ![Mockup Retouren](docs/mockup/05-retouren.png) | ![Retouren](docs/screenshots/05-retouren.png) |
| ![Mockup Datenqualität](docs/mockup/06-datenqualitaet.png) | ![Datenqualität](docs/screenshots/06-datenqualitaet.png) |

## So habe ich Claude Code eingesetzt

Ich habe das Projekt mit einem kleinen Team aus KI-Agenten gebaut. Konzept, Entscheidungen und Freigaben lagen bei mir. Die Agenten liefen nebeneinander im Terminal-Multiplexer Herdr:

| Rolle | Aufgabe |
|---|---|
| **Leitung** (Claude Code, Modell Opus 5.5) | zerlegt jeden Meilenstein in kleine Aufgaben, verteilt sie, committet nur nach grünem Test, fasst jeden Meilenstein für mich zusammen |
| **Entwickler** (Claude Code, Modell Opus 5.5) | Datenmodell, T-SQL, Loader, API; übernimmt Korrekturen |
| **vibe** (Mistral Vibe, Modell GLM 5.3, Stufe „high“) | baut Frontend-Aufgaben |
| **Tester** (Claude Code, Modell Opus 5.5) | prüft jede Abgabe unabhängig und meldet **GRÜN** oder **ROT** mit Befund |

**Ablauf je Aufgabe:** Auftrag als kurze Spezifikation → Umsetzung → unabhängige Prüfung (pytest, vitest, Browser-Test) → bei ROT Korrektur und neue Prüfung → Commit. Gepusht, in Azure angelegt oder am Konzept geändert wurde nur nach meiner ausdrücklichen Freigabe. Jede größere Entscheidung steht mit Begründung in [docs/ENTSCHEIDUNGEN.md](docs/ENTSCHEIDUNGEN.md).

**Was ich selbst gemacht habe:** Konzept und Datenszenario, das Mockup, alle Freigaben nach jedem Meilenstein, das Anlegen der Azure-Ressourcen im Portal und die Durchsicht der Ergebnisse.

**Drei Beispiele, bei denen sich der Ablauf ausgezahlt hat:**
- **Hängende Tests:** Ein Testlauf blieb stehen. Die Ursache war keine Abfrage, sondern ein Sperrkonflikt. Gefunden haben wir sie über `sys.dm_exec_requests`: Eine wiederverwendete pyodbc-Verbindung hatte eine Transaktion offen gelassen. Wir haben die Ursache in `cockpit_db` behoben, statt das Symptom mit einem `COMMIT` zu überdecken.
- **Live-Test ROT:** Online lief zunächst alles, nur „Live laden“ fiel durch. 20 gleichzeitige Abfragen überliefen das Zeitlimit, und eine gescheiterte View leerte die Seite ohne Hinweis. Die Korrektur: höchstens vier Abfragen gleichzeitig, ein Zeitbudget je Aufruf und bei Teilausfall Snapshot-Daten mit ehrlichem Hinweis.
- **Azure-Einrichtung:** Das Hochschul-Abonnement scheiterte an zentralen Azure Policies. Viele Regionen waren für neue Abonnements gesperrt. Statt zu raten, haben wir die Regionen über die Capabilities-Abfrage der Azure-REST-API geprüft (Entscheidung 37).

**Was ich daraus mitnehme:** KI-Agenten schreiben schnell Code, aber nicht automatisch richtigen Code. Erst die unabhängige Prüfung, kleine Schritte und klare Regeln machen das Ergebnis verlässlich. Die Regeln waren: Geschäftslogik nur in T-SQL, keine Secrets im Repo, Kosten 0 €.

## Lokales Setup

**Voraussetzungen:** Docker Desktop, [uv](https://docs.astral.sh/uv/) (verwaltet Python 3.12 und alle Pakete projektbezogen), Node.js ab 22.12 und der *Microsoft ODBC Driver 18 for SQL Server*. Auf macOS mit Homebrew (`HOMEBREW_ACCEPT_EULA=Y` bestätigt die Lizenz von Microsoft):

```bash
brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18
```

Für Linux und Windows: [Installationsanleitung von Microsoft](https://learn.microsoft.com/de-de/sql/connect/odbc/download-odbc-driver-for-sql-server). Auf Macs mit Apple Silicon läuft SQL Server über die Rosetta-Emulation von Docker Desktop.

**In wenigen Befehlen zum laufenden Dashboard:**

```bash
cp .env.example .env     # in MSSQL_SA_PASSWORD und DB_PASSWORD dasselbe starke Passwort eintragen
docker compose up -d     # SQL Server 2022 in Docker, nur unter 127.0.0.1:1433; warten, bis "docker compose ps" (healthy) zeigt
uv sync                  # Python-Umgebung mit allen Paketen aus uv.lock
./scripts/run-all.sh     # Daten erzeugen → Datenbank anlegen → laden → bereinigen → Snapshot exportieren
uv run pytest            # Tests (brauchen die laufende Datenbank)
cd frontend && npm ci && npm run dev   # Dashboard unter http://localhost:5173
```

`.env` wird nicht committet. Das Passwort braucht mindestens 8 Zeichen mit Groß- und Kleinbuchstaben, Ziffern und Sonderzeichen.

**Was `run-all.sh` der Reihe nach tut** (jeder Schritt lässt sich einzeln starten und beliebig oft wiederholen):

| Schritt | Befehl | Was passiert |
|---|---|---|
| 1. Daten erzeugen | `uv run python -m generator` | Rohdaten des fiktiven Shops als CSV nach `generator/output/`, mit bewusst eingebauten Datenfehlern (`injected_errors.json`). Fester Seed: jeder Lauf erzeugt dieselben Daten. |
| 2. Datenbank anlegen | `./scripts/db-init.sh` | Führt `sql/NN_*.sql` aus: Schemas, Tabellen, etl-Prozeduren, Views. `sql/90_reader_user.sql` (Lese-User für Azure) ändert lokal nichts. |
| 3. Laden | `uv run python -m loader` | Jede CSV unverändert als Text in ihre `stg`-Tabelle; die Tabelle wird vorher geleert. |
| 4. Bereinigen | `EXEC etl.usp_run_all` (über `run-all.sh`) | Typisieren, Duplikate entfernen, Preis-Ausreißer korrigieren, brutto in netto umrechnen, nach `dim`/`core` schreiben; Protokoll in `etl.load_log`. |
| 5. Snapshot | `uv run python -m loader.export_snapshot` | Jede `rpt`- und `qa`-View als JSON nach `frontend/public/data/` (plus `meta.json`); wird mit committet. Format: „Datenvertrag“ in `docs/DATENMODELL.md`. |

**API (lesend, für „Live laden“):** liegt in `api/` (Azure Functions, Python) und liefert je View dasselbe JSON wie der Snapshot (`GET /api/views/rpt.v_kpi_month`, `GET /api/health`). Getestet wird sie lokal ohne Azure-Werkzeuge mit `uv run pytest tests/test_api.py`. Details: `api/README.md`.

**Deployment nach Azure:** Ablauf, Sicherheit und Kosten in `docs/DEPLOY.md`. Die Datenbank befüllt `./scripts/deploy-azure-db.sh` (Ziel aus `.env.azure`, Vorlage `.env.azure.example`), Frontend und API deployt `.github/workflows/deploy.yml` bei jedem Push auf `main`.

**Tests in GitHub Actions:** Der Workflow baut das Frontend und führt die Frontend-Tests (`vitest`) aus. Die Python-Tests (Loader, etl, Kennzahlen, Prüfungen, API) brauchen den lokalen SQL Server und laufen deshalb **nicht** in GitHub Actions, sondern nur lokal mit `uv run pytest`.

**Datenbank stoppen:** `./scripts/db-stop.sh` statt `docker compose stop`. Das Skript fährt SQL Server sauber herunter (`SHUTDOWN`); `docker compose stop` würde ihn hart beenden, und beim nächsten Start müsste die Datenbank erst wiederhergestellt werden. Komplett zurücksetzen, inklusive aller Daten: `docker compose down -v`.
