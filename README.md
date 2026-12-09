# Daten-Cockpit

**E-Commerce-Controlling für Amazon, Otto und bol.com**

> [!IMPORTANT]
> **Alle Daten sind synthetisch – Demo Living GmbH (fiktiv).**
> Es gibt keinen Bezug zu einem echten Unternehmen, echten Kunden oder echten Umsätzen.

## Worum es geht

TODO

## Live-Demo

TODO

## Welche Frage beantwortet jede Seite?

TODO

## Kennzahlenlogik

TODO

## Plausibilitätsprüfungen

TODO

## Architektur

TODO

## Figma-Mockup

TODO

## So habe ich Claude Code eingesetzt

TODO

## Lokales Setup

**Voraussetzungen:** Docker Desktop und [uv](https://docs.astral.sh/uv/) (verwaltet Python 3.12 und alle Pakete projektbezogen). Auf Macs mit Apple Silicon läuft SQL Server über die Rosetta-Emulation von Docker Desktop.

1. **Konfiguration anlegen:** Vorlage kopieren und in `.env` bei `MSSQL_SA_PASSWORD` und `DB_PASSWORD` dasselbe starke Passwort eintragen (mind. 8 Zeichen mit Groß- und Kleinbuchstaben, Ziffern und Sonderzeichen). Die Datei `.env` wird nicht committet.
   ```bash
   cp .env.example .env
   ```
2. **Datenbank starten:** SQL Server 2022 Developer Edition läuft in Docker, erreichbar nur unter `127.0.0.1:1433`. Der erste Start dauert etwas; warten, bis `docker compose ps` den Status `(healthy)` zeigt.
   ```bash
   docker compose up -d
   docker compose ps
   ```
3. **Datenbank und Schemas anlegen:** Führt alle Skripte `sql/NN_*.sql` der Reihe nach aus – Schemas, Tabellen, etl-Prozeduren, die Kennzahlen-Views (`rpt`, Formeln in `docs/KENNZAHLEN.md`) und die Prüf-Views (`qa`, siehe `docs/PRUEFUNGEN.md`). `sql/90_reader_user.sql` (Lese-User für Azure) ändert lokal nichts, weil kein Passwort übergeben wird. Das Skript kann beliebig oft wiederholt werden.
   ```bash
   ./scripts/db-init.sh
   ```
4. **ODBC-Treiber installieren (einmalig):** Python verbindet sich über `pyodbc` und den *Microsoft ODBC Driver 18 for SQL Server*. Auf macOS mit Homebrew (`HOMEBREW_ACCEPT_EULA=Y` bestätigt die Lizenz von Microsoft):
   ```bash
   brew tap microsoft/mssql-release https://github.com/Microsoft/homebrew-mssql-release
   HOMEBREW_ACCEPT_EULA=Y brew install msodbcsql18
   ```
   Für Linux und Windows: [Installationsanleitung von Microsoft](https://learn.microsoft.com/de-de/sql/connect/odbc/download-odbc-driver-for-sql-server).
5. **Python-Umgebung anlegen und Tests ausführen:** `uv sync` legt `.venv/` mit Python 3.12 und allen Paketen aus `uv.lock` an. Die Tests prüfen unter anderem, ob Datenbank, Schemas und Recovery-Modell stimmen. Ohne ODBC-Treiber werden die Datenbank-Tests mit einem Hinweis übersprungen.
   ```bash
   uv sync
   uv run pytest
   ```
6. **Synthetische Testdaten erzeugen:** Schreibt die Rohdaten des fiktiven Shops (Stammdaten mit Versandpauschalen, Bestellungen, Abrechnungen, Lager, Werbung, Retouren, Buchhaltung, Plan) als CSV nach `generator/output/`, inklusive bewusst eingebauter Datenfehler (`injected_errors.json`). Fester Zufalls-Seed: Jeder Lauf erzeugt exakt dieselben Daten.
   ```bash
   uv run python -m generator
   ```
7. **Rohdaten in die Datenbank laden:** Lädt jede CSV unverändert als Text in die passende `stg`-Tabelle. Jede Tabelle wird vorher geleert, ein zweiter Lauf erzeugt also keine zusätzlichen Duplikate.
   ```bash
   uv run python -m loader
   ```
8. **Bereinigen (etl):** Die Stored Procedures typisieren die Rohdaten, entfernen Duplikate, korrigieren den Preis-Ausreißer, rechnen brutto in netto um und schreiben das Ergebnis nach `dim`/`core`. Jeder Schritt steht im Protokoll `etl.load_log`.
   ```bash
   docker compose exec -T sqlserver sh -c 'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -d DatenCockpit -Q "EXEC etl.usp_run_all"'
   ```
9. **Snapshot für das Dashboard exportieren:** Schreibt jede `rpt`- und `qa`-View als JSON-Datei nach `frontend/public/data/` (plus `meta.json` mit Datenstand). Das Dashboard liest standardmäßig diesen Snapshot; der Ordner wird mit committet. Format: Abschnitt „Datenvertrag“ in `docs/DATENMODELL.md`.
   ```bash
   uv run python -m loader.export_snapshot
   ```
   Schritte 3 und 6–9 auf einmal (Generator → Datenbankobjekte → Loader → etl → Snapshot):
   ```bash
   ./scripts/run-all.sh
   ```

**API (lesend, für „Live laden“):** liegt in `api/` (Azure Functions, Python) und liefert je View dasselbe JSON wie der Snapshot (`GET /api/views/rpt.v_kpi_month`, `GET /api/health`). Getestet wird sie lokal ohne Azure-Werkzeuge mit `uv run pytest tests/test_api.py`. Details: `api/README.md`.

**Deployment nach Azure:** Static Web App (Dashboard + API) und Azure SQL Database im Free Offer, Kosten 0 €. Ablauf, Sicherheit und Kosten: `docs/DEPLOY.md`. Die Datenbank befüllt `./scripts/deploy-azure-db.sh` (Ziel aus `.env.azure`, Vorlage `.env.azure.example`), Frontend und API deployt `.github/workflows/deploy.yml` bei jedem Push auf `main`.

**Tests in GitHub Actions:** Der Workflow baut das Frontend und führt die Frontend-Tests (`vitest`) aus. Die Python-Tests (Loader, etl, Kennzahlen, Prüfungen, API) brauchen den lokalen SQL Server und laufen deshalb **nicht** in GitHub Actions, sondern nur lokal mit `uv run pytest`.

**Datenbank stoppen:** `./scripts/db-stop.sh` statt `docker compose stop`. Das Skript fährt SQL Server per T-SQL-Befehl `SHUTDOWN` sauber herunter; `docker compose stop` würde SQL Server in diesem Container hart beenden, und beim nächsten Start müsste die Datenbank erst wiederhergestellt werden.

Komplett zurücksetzen, inklusive aller Daten: `docker compose down -v`.
