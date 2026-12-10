# API (Azure Functions, Python)

Nur lesende HTTP-API für das Dashboard („Live laden“). Programmiermodell v2, alles in `function_app.py`. Alle Daten sind synthetisch (Demo Living GmbH, fiktiv).

| Aufruf | Antwort |
|---|---|
| `GET /api/health` | `{"status": "ok"}`, ohne Datenbankzugriff |
| `GET /api/views/{name}` | dieselbe JSON-Struktur wie die Snapshot-Datei `frontend/public/data/{name}.json` (Datenvertrag in `docs/DATENMODELL.md`), z. B. `/api/views/rpt.v_kpi_month` |

- **Nur `rpt.*` und `qa.*`:** Der Name muss wie `rpt.v_…` bzw. `qa.v_…` aussehen und in der Liste der vorhandenen Views (`INFORMATION_SCHEMA.VIEWS`) stehen. Alles andere ergibt `404` mit `{"error": "unknown_view", …}`. SQL wird nie aus der Anfrage zusammengesetzt.
- **Datenbank nicht erreichbar** (z. B. Azure SQL Serverless pausiert und wacht gerade auf): `503` mit `{"error": "database_unavailable", "message": "…bitte in etwa einer Minute erneut versuchen…"}`. Fehlen die Einstellungen: `503` mit `database_not_configured`. Details landen nur im Log, nie in der Antwort.
- **Einstellungen** kommen aus den App Settings bzw. Umgebungsvariablen, mit denselben Namen wie in `.env.example`: `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_TRUST_SERVER_CERTIFICATE` (gegen Azure SQL `no`), optional `DB_ODBC_DRIVER`. In Azure meldet sich die API als Lese-User `cockpit_reader` an (nur `SELECT` auf `rpt` und `qa`, siehe `docs/DEPLOY.md`).
- **Zeitlimits:** Static Web Apps brechen einen API-Aufruf nach 45 s ab. Die API bleibt mit Absicht darunter, damit eine aufwachende Datenbank eine `503` mit Hinweis ergibt statt eines Gateway-Timeouts: höchstens 10 s für die Anmeldung und 8 s je Abfrage, bei 3 Abfragen je Aufruf (View-Liste, Spaltenzahl, Daten) also höchstens 34 s. Das Gesamtbudget liegt bei 35 s, die restlichen 10 s bleiben für Kaltstart und Übertragung. Ein Test zählt die Abfragen eines echten Aufrufs und prüft das Budget.
- **Python und Treiber:** läuft ab Python 3.10 (`platform.apiRuntime` = `python:3.11`); nimmt den ODBC Driver 18, sonst automatisch 17. Im Repo steht kein Passwort; Vorlage für lokale Einstellungen: `local.settings.example.json` (die echte `local.settings.json` ist per `.gitignore` ausgeschlossen).
- **`cockpit_db`:** Die API nutzt dasselbe Paket wie Loader und Export (`cockpit_db.views.read_view`). Für das Deployment kopiert `./scripts/build-api.sh` es nach `api/cockpit_db/` (gitignored), weil nur der Ordner `api/` hochgeladen wird. Lokal ist das nicht nötig.

**Testen ohne Azure Functions Core Tools:** `tests/test_api.py` ruft die registrierten Handler direkt mit `func.HttpRequest` auf und vergleicht die Antwort mit einem frischen Snapshot:

```bash
uv run pytest tests/test_api.py
```

Deployment: GitHub-Workflow `.github/workflows/deploy.yml` nach Azure Static Web Apps, Ablauf in `docs/DEPLOY.md`.
