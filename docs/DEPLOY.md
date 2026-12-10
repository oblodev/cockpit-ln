# Deployment nach Azure

Das Dashboard läuft in Azure als Static Web App mit eingebauter API, die Daten liegen in einer Azure SQL Database. Alle Daten sind synthetisch (Demo Living GmbH, fiktiv). Die Ressourcen legt Dawid im Azure-Portal an; aus dem Repo heraus wird nichts in Azure erzeugt.

## Architektur

```
Browser ──► Static Web App (Free) ──► /            React-Dashboard (dist/)
                                  ├─► /data/*.json  Snapshot aus dem Repo (Standard)
                                  └─► /api/*        Managed Functions (Python) ──► Azure SQL Database (serverless)
                                                    „Live laden“                  Login cockpit_reader: nur SELECT auf rpt, qa
```

- **Snapshot zuerst:** Das Dashboard zeigt immer den Snapshot aus `frontend/public/data/`. Die Datenbank wird nur bei „Live laden“ gefragt.
- **API:** `api/function_app.py`, liefert je View dasselbe JSON wie der Snapshot (Details: `api/README.md`).

## Was angelegt wird

| Ressource | Einstellung |
|---|---|
| Azure SQL Database `DatenCockpit` | Free Offer, serverless, Auto-Pause, „bis zum nächsten Monat pausieren“, wenn das Kontingent aufgebraucht ist; Region Germany West Central |
| SQL-Server (logisch) | Admin-Login nur für das Deployment; Firewall: „Azure-Diensten Zugriff erlauben“ + vorübergehend die eigene IP zum Laden |
| Static Web App | Free-Plan, Deployment-Quelle „Other“ (kein automatisch erzeugter Workflow) |
| GitHub-Secret | `AZURE_STATIC_WEB_APPS_API_TOKEN` = Deploy-Token der Static Web App |
| App Settings der Static Web App | `DB_HOST`, `DB_PORT` (1433), `DB_NAME`, `DB_USER` = `cockpit_reader`, `DB_PASSWORD` = Lese-Passwort, `DB_TRUST_SERVER_CERTIFICATE` = `no` |

## Kosten: 0 €

- **Azure SQL Free Offer:** 100.000 vCore-Sekunden Rechenzeit und 32 GB Speicher je Monat kostenlos. Mit der Einstellung „pausieren bis zum nächsten Monat“ entstehen keine Kosten. Ist das Kontingent aufgebraucht, wird die Datenbank bis zum Monatsanfang gesperrt.
- **Auto-Pause:** Ohne Abfragen pausiert die Datenbank und verbraucht keine Rechenzeit. Weil das Dashboard den Snapshot zeigt, weckt nur „Live laden“ die Datenbank auf.
- **Static Web Apps Free:** Hosting, eingebaute Functions und SSL kostenlos.
- **Sparsam deployen:** Das Datenbank-Deployment lädt einmal alles und misst die Laufzeit je Schritt. Für ein neues Lese-Passwort reicht `--only-reader` ohne neues Laden.

## Sicherheit

- **Lese-User für die API:** `cockpit_reader` darf nur `SELECT` auf die Schemas `rpt` und `qa` – keine Tabellen in `stg`/`dim`/`core`, nichts schreiben, keine Prozeduren. Die Views lesen ihre Tabellen über die Besitzerkette (alles gehört `dbo`). Das Deployment prüft die Rechte am Ende und bricht ab, wenn es mehr sind. Auf Azure ist es ein Datenbank-User mit Passwort (contained user), ohne Login im `master`.
- **Warum kein Managed Identity:** Die eingebauten Functions einer Static Web App unterstützen keine Managed Identity. Deshalb Benutzer und Passwort, gespeichert nur in den App Settings.
- **Firewall-Kompromiss:** „Azure-Diensten Zugriff erlauben“ öffnet den Server für alle Azure-IP-Adressen, auch für fremde Azure-Kunden. Die eingebauten Functions haben aber keine festen IP-Adressen, die man freigeben könnte. Abgesichert wird über die Anmeldung (nur Lesen, starkes Passwort) und die verschlüsselte Verbindung mit Zertifikatsprüfung. Die eigene IP wird nur zum Laden freigegeben und danach wieder entfernt.
- **Keine Secrets im Repo:** Passwörter stehen nur in `.env.azure` (lokal, gitignored), in den App Settings und im GitHub-Secret.
- **Sicherheits-Header** (`frontend/public/staticwebapp.config.json`): Content-Security-Policy ohne fremde Quellen (Schrift und ECharts kommen aus dem eigenen Build), `X-Content-Type-Options: nosniff`, `Referrer-Policy`, kein Einbetten in fremde Seiten.

## Ablauf

### 1. Datenbank befüllen (einmalig, lokal gestartet)

```bash
cp .env.azure.example .env.azure     # Servername, Admin-Login, Admin- und Lese-Passwort eintragen
./scripts/deploy-azure-db.sh         # fragt vor dem Start nach
```

Das Skript (`loader/deploy_azure.py`):
1. wartet, falls die Datenbank pausiert ist und erst aufwacht;
2. führt `sql/01`–`06` aus;
3. erzeugt die synthetischen Daten (fester Seed) und lädt sie;
4. führt `etl.usp_run_all` aus;
5. legt `cockpit_reader` an bzw. setzt dessen Passwort und vergibt die Rechte (`sql/90_reader_user.sql`);
6. gibt einen Bericht aus: Zeilenzahlen, etl-Protokoll, qa-Übersicht und die Laufzeit je Schritt.

Danach die eigene IP in der Firewall wieder entfernen.

### 2. Frontend und API

Jeder Push auf `main` startet `.github/workflows/deploy.yml`:
1. **test:** Frontend bauen (inkl. TypeScript-Prüfung) und `vitest`, ohne Datenbank;
2. **deploy:** baut das Frontend selbst mit Node 22 (`frontend/package.json` verlangt `>=22.12`, wie Vite 7). Der Build-Dienst von Static Web Apps würde sonst eine eigene Node-Version wählen. `scripts/build-api.sh` kopiert `cockpit_db` nach `api/`. Dann lädt `Azure/static-web-apps-deploy` das fertige `frontend/dist` unverändert hoch (`skip_app_build`) und baut die API (`api`) für die Python-Laufzeit.

Solange das Secret `AZURE_STATIC_WEB_APPS_API_TOKEN` fehlt, wird das Deployment bei einem Push mit einer Warnung übersprungen. Ein manueller Start (`workflow_dispatch`) schlägt dann fehl.

Die Python-Tests brauchen den lokalen SQL Server und laufen deshalb nicht in GitHub Actions, sondern lokal (`uv run pytest`).

## Wenn das Kontingent aufgebraucht ist oder die Datenbank schläft

- **Pausiert (Normalfall):** Der erste Klick auf „Live laden“ weckt die Datenbank. Die API wartet höchstens 10 s auf die Anmeldung (und insgesamt höchstens 35 s je Aufruf) und antwortet dann mit `503` und dem Hinweis, es in etwa einer Minute erneut zu versuchen. So kommt kein Gateway-Timeout (Static Web Apps brechen nach 45 s ab). Das Dashboard zeigt weiter den Snapshot.
- **Kontingent aufgebraucht:** Die Datenbank bleibt bis zum Monatsanfang gesperrt. „Live laden“ meldet `503`, das Dashboard funktioniert mit dem Snapshot unverändert weiter. Es entstehen keine Kosten.

## Python-Version der API

`platform.apiRuntime` steht auf `python:3.11`: Die Functions-Images bringen erst ab Python 3.11 sicher den ODBC Driver 18 mit. Falls Static Web Apps 3.11 für eingebaute Functions nicht annimmt, auf `python:3.10` umstellen. Die API läuft dann mit dem ODBC Driver 17, den `cockpit_db` automatisch wählt, wenn 18 fehlt (oder fest über `DB_ODBC_DRIVER`). Der Code läuft ab Python 3.10; ein Test prüft das.
