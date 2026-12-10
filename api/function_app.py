"""Read-only HTTP API of the Daten-Cockpit (Azure Functions, Python v2 programming model).

    GET /api/health        -> {"status": "ok"}  (no database access)
    GET /api/views/{name}  -> the same JSON as the snapshot file frontend/public/data/{name}.json

Only views of the schemas rpt and qa can be read. A name must look like
"<rpt|qa>.<view>" and must be in the list of existing views from
INFORMATION_SCHEMA.VIEWS (cockpit_db.views); anything else is a 404. No SQL is
built from the request. Database errors become a 503 with a short German
message for the dashboard; details go to the log only, never to the client.

The connection settings come from the app settings / environment variables
(DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_TRUST_SERVER_CERTIFICATE,
optionally DB_ODBC_DRIVER), the same names as in .env.example. In Azure the API
connects as the read-only user cockpit_reader. Runs on Python 3.10 and newer.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import azure.functions as func

from cockpit_db import DatabaseConfigError, DatabaseConnectionError, get_connection
from cockpit_db.views import UnknownViewError, list_views, read_view

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# Cheap check before any database access: schema rpt or qa, then letters, digits, underscore.
VIEW_NAME = re.compile(r"^(rpt|qa)\.[A-Za-z0-9_]{1,128}$")

# Static Web Apps cut an API request off after 45 seconds (gateway timeout without
# our message). A paused Azure SQL serverless database needs up to about a minute to
# wake up, so the API gives up earlier and answers 503 with a hint instead.
# The timeouts apply per step, so the whole call is limited by a budget:
#   login 10 s + 3 queries (view list, column count, data) x 8 s = 34 s at most,
# below CALL_BUDGET_SECONDS = 35, which leaves 10 s of the 45 for cold start and
# transfer. tests/test_api.py counts the queries of a real call against this budget.
LOGIN_TIMEOUT_SECONDS = 10
QUERY_TIMEOUT_SECONDS = 8
QUERIES_PER_CALL = 3
CALL_BUDGET_SECONDS = 35

MESSAGE_UNAVAILABLE = (
    "Die Datenbank ist gerade nicht erreichbar. Sie ist vermutlich pausiert und wacht auf – "
    "bitte in etwa einer Minute erneut versuchen. Bis dahin zeigt das Dashboard den Snapshot."
)
MESSAGE_NOT_CONFIGURED = "Die Datenbankverbindung ist nicht eingerichtet. Bis dahin zeigt das Dashboard den Snapshot."

log = logging.getLogger("daten_cockpit_api")


def _json(body: dict[str, Any], status: int) -> func.HttpResponse:
    return func.HttpResponse(
        json.dumps(body, ensure_ascii=False, separators=(",", ":")),
        status_code=status,
        mimetype="application/json",
        charset="utf-8",
        headers={"Cache-Control": "no-store"},
    )


def _error(status: int, code: str, message: str) -> func.HttpResponse:
    return _json({"error": code, "message": message}, status)


@app.route(route="health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    """Liveness check without database access (the database may be paused)."""
    return _json({"status": "ok"}, 200)


@app.route(route="views/{name}", methods=["GET"])
def view(req: func.HttpRequest) -> func.HttpResponse:
    """One rpt/qa view in the data contract of the snapshot."""
    name = req.route_params.get("name", "")
    if not VIEW_NAME.match(name):
        return _error(404, "unknown_view", f"Unbekannte View: {name[:140]}")

    try:
        # read only, no open transaction
        conn = get_connection(autocommit=True, login_timeout=LOGIN_TIMEOUT_SECONDS)
    except DatabaseConfigError:
        log.exception("database settings missing or invalid")
        return _error(503, "database_not_configured", MESSAGE_NOT_CONFIGURED)
    except DatabaseConnectionError:
        log.exception("database connection failed")
        return _error(503, "database_unavailable", MESSAGE_UNAVAILABLE)

    try:
        conn.timeout = QUERY_TIMEOUT_SECONDS
        content = read_view(conn, name, allowed=list_views(conn))
    except UnknownViewError:
        return _error(404, "unknown_view", f"Unbekannte View: {name}")
    except Exception:  # pyodbc errors and anything else: log the details, answer generically
        log.exception("reading view %s failed", name)
        return _error(503, "database_unavailable", MESSAGE_UNAVAILABLE)
    finally:
        conn.close()
    return _json(content, 200)
