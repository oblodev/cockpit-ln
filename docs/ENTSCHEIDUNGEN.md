# Entscheidungsprotokoll

Kurze Begründung der technischen Festlegungen. Neue Entscheidungen werden unten angehängt.

---

## 1. Lokale Entwicklung mit SQL Server in Docker statt direkt in Azure

**Entscheidung:** Entwickelt und getestet wird gegen SQL Server 2022 Developer Edition in einem Docker-Container (`mcr.microsoft.com/mssql/server:2022-latest`). Azure SQL kommt erst am Ende für die Live-Demo dazu.

**Warum:** Die Developer Edition ist kostenlos und hat denselben T-SQL-Funktionsumfang. Die Azure-Gratis-Datenbank hat ein monatliches Kontingent und pausiert automatisch; lokales Arbeiten schont dieses Kontingent und ist schneller. Der Port wird nur an `127.0.0.1` gebunden, damit die Datenbank nicht im Netzwerk erreichbar ist.

## 2. Container als amd64 über Rosetta

**Entscheidung:** Im Docker-Setup wird `platform: linux/amd64` gesetzt.

**Warum:** Der Entwicklungsrechner ist ein Apple-Silicon-Mac (arm64), das SQL-Server-Image gibt es aber nur für amd64. Docker Desktop übersetzt es über Rosetta. Das ist etwas langsamer, reicht für dieses Datenvolumen aber völlig aus.

## 3. pymssql statt pyodbc als Datenbanktreiber

**Entscheidung:** Python spricht die Datenbank über `pymssql` an.

**Warum:** `pyodbc` braucht einen systemweit installierten ODBC-Treiber von Microsoft, also eine globale Änderung am Rechner. `pymssql` bringt alles Nötige im Python-Paket mit und funktioniert lokal genauso wie später in Azure Functions.

## 4. Python 3.12 über uv

**Entscheidung:** Das Projekt nutzt Python 3.12, verwaltet mit `uv` in einer projekteigenen virtuellen Umgebung (`.venv/`).

**Warum:** Das Systempython ist 3.14; dafür gibt es noch nicht für alle benötigten Pakete fertige Wheels. `uv` installiert die passende Python-Version projektbezogen, ohne das System zu verändern, und macht das Setup für andere mit wenigen Befehlen reproduzierbar.

## 5. Datenbank-Schemas als Verarbeitungsschichten

**Entscheidung:** Die Datenbank `DatenCockpit` ist in fünf Schemas gegliedert: `stg` (Rohdaten), `dim` (Stammdaten), `etl` (Aufbereitung per Stored Procedures), `rpt` (Kennzahlen-Views), `qa` (Plausibilitätsprüfungen).

**Warum:** Jede Schicht hat eine klare Aufgabe, und man sieht schon am Objektnamen, wo ein Wert herkommt. Die Geschäftslogik bleibt so vollständig in T-SQL; Python lädt nur und JavaScript zeigt nur an. Rechte und Prüfungen lassen sich pro Schema steuern.
