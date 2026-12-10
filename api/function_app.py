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
import threading
import time
from typing import Any

import azure.functions as func

from cockpit_db import DatabaseConfigError, DatabaseConnectionError, get_connection
from cockpit_db.views import UnknownViewError, read_view, view_catalog

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

# Cheap check before any database access: schema rpt or qa, then letters, digits, underscore.
VIEW_NAME = re.compile(r"^(rpt|qa)\.[A-Za-z0-9_]{1,128}$")

# Static Web Apps cut an API request off after 45 seconds (gateway timeout without
# our message). A paused Azure SQL serverless database needs up to about a minute to
# wake up, so the API gives up earlier and answers 503 with a hint instead.
# A whole call has a budget of 35 s (10 s of the 45 stay for cold start and transfer):
# - login at most 10 s;
# - every query gets the time that is left of the budget (no fixed limit per query),
#   so a heavy view (qa.v_check_summary needs some seconds on a freshly woken
#   database, mostly for compiling the plan) does not fail early. A query only starts
#   if at least MIN_QUERY_SECONDS are left; otherwise 503 right away.
# pyodbc fixes the query timeout when a cursor is created, so it is set before each one.
CALL_BUDGET_SECONDS = 35
LOGIN_TIMEOUT_SECONDS = 10
MIN_QUERY_SECONDS = 2

# The whitelist (rpt/qa views with their column count) is kept in the process for
# 10 minutes: a warm call then needs only the data query. After a database error the
# list is dropped (e.g. views changed by a redeploy) and read again on the next call.
CATALOG_TTL_SECONDS = 600

_clock = time.monotonic  # replaced in tests
_catalog_lock = threading.Lock()
_catalog: dict[str, int] | None = None
_catalog_loaded_at = 0.0


class BudgetExhausted(Exception):
    """Less than MIN_QUERY_SECONDS of the call budget left."""


def _limit_next_query(conn, started: float) -> None:
    """Give the next cursor the rest of the call budget as query timeout (whole seconds)."""
    remaining = CALL_BUDGET_SECONDS - (_clock() - started)
    if remaining < MIN_QUERY_SECONDS:
        raise BudgetExhausted(f"{remaining:.1f} s left")
    conn.timeout = int(remaining)  # rounded down: stays within the budget; 0 would mean "no limit"


def _cached_catalog() -> dict[str, int] | None:
    """The cached whitelist if it is still valid (younger than CATALOG_TTL_SECONDS), else None."""
    with _catalog_lock:
        if _catalog is not None and _clock() - _catalog_loaded_at < CATALOG_TTL_SECONDS:
            return _catalog
    return None


def _get_catalog(conn, started: float) -> dict[str, int]:
    global _catalog, _catalog_loaded_at
    cached = _cached_catalog()
    if cached is not None:
        return cached
    _limit_next_query(conn, started)
    catalog = view_catalog(conn)
    with _catalog_lock:
        _catalog, _catalog_loaded_at = catalog, _clock()
    return catalog


def forget_catalog() -> None:
    """Drop the cached whitelist; the next call reads it again."""
    global _catalog
    with _catalog_lock:
        _catalog = None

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
    started = _clock()
    name = req.route_params.get("name", "")
    if not VIEW_NAME.match(name):
        return _error(404, "unknown_view", f"Unbekannte View: {name[:140]}")
    # Known to be missing from a valid cached whitelist: answer without connecting,
    # so a request for a view that does not exist never wakes a paused database.
    cached = _cached_catalog()
    if cached is not None and name not in cached:
        return _error(404, "unknown_view", f"Unbekannte View: {name}")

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
        catalog = _get_catalog(conn, started)
        if name not in catalog:
            raise UnknownViewError(name)
        _limit_next_query(conn, started)
        content = read_view(conn, name, allowed=catalog, column_count=catalog[name])
    except UnknownViewError:
        return _error(404, "unknown_view", f"Unbekannte View: {name}")
    except BudgetExhausted as exc:
        log.warning("time budget for view %s used up (%s)", name, exc)
        return _error(503, "database_unavailable", MESSAGE_UNAVAILABLE)
    except Exception:  # pyodbc errors and anything else: log the details, answer generically
        log.exception("reading view %s failed", name)
        forget_catalog()
        return _error(503, "database_unavailable", MESSAGE_UNAVAILABLE)
    finally:
        conn.close()
    return _json(content, 200)
