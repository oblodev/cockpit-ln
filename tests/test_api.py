"""API tests without Azure Functions Core Tools: the registered handlers of
api/function_app.py are called directly with a func.HttpRequest.

The view response must be exactly the snapshot content (except generated_at).
"""

import json
import sys
from pathlib import Path

import pytest

func = pytest.importorskip("azure.functions")

API_DIR = Path(__file__).resolve().parent.parent / "api"
# appended, not prepended: cockpit_db must come from the repo, not from a build copy in api/
sys.path.append(str(API_DIR))

import function_app  # noqa: E402

from cockpit_db import get_connection  # noqa: E402
from loader.export_snapshot import export_snapshot  # noqa: E402
from loader.load import load_all  # noqa: E402


# Built once: get_functions() may only be called once per app (it rejects a second build).
FUNCTIONS = {f.get_function_name(): f for f in function_app.app.get_functions()}


def handler(name: str):
    """The user function registered under this function name (as the Functions host calls it)."""
    return FUNCTIONS[name].get_user_function()


def get(route: str, **route_params) -> func.HttpResponse:
    req = func.HttpRequest(method="GET", url=f"/api/{route}", body=b"", route_params=route_params)
    return handler("view" if route.startswith("views/") else "health")(req)


def body(resp) -> dict:
    assert resp.mimetype == "application/json"
    return json.loads(resp.get_body().decode("utf-8"))


@pytest.fixture(scope="module")
def snapshot(db_connection, generated_dir, tmp_path_factory):
    """Fresh data, one etl run and a snapshot export to compare with."""
    load_all(generated_dir)
    c = get_connection(autocommit=True)
    c.cursor().execute("EXEC etl.usp_run_all").fetchall()
    c.close()
    out = tmp_path_factory.mktemp("snapshot")
    export_snapshot(out)
    return out


def test_routes_are_registered():
    routes = {}
    for f in FUNCTIONS.values():
        trigger = next(b for b in f.get_bindings() if b.type == "httpTrigger")
        routes[f.get_function_name()] = (trigger.route, [str(m) for m in trigger.methods])
    assert routes["health"][0] == "health"
    assert routes["view"][0] == "views/{name}"
    assert all(any("GET" in m for m in methods) and len(methods) == 1 for _, methods in routes.values())


def test_health_without_database(monkeypatch):
    # must answer even if the database settings are missing
    monkeypatch.setattr(function_app, "get_connection", lambda **_: pytest.fail("health must not use the DB"))
    resp = get("health")
    assert resp.status_code == 200
    assert body(resp) == {"status": "ok"}


@pytest.mark.parametrize("name", ["rpt.v_kpi_month", "rpt.v_recommendations", "qa.v_check_summary",
                                  "rpt.v_contribution_margin"])
def test_view_equals_snapshot(snapshot, name):
    resp = get(f"views/{name}", name=name)
    assert resp.status_code == 200
    assert resp.headers.get("Cache-Control") == "no-store"
    live = body(resp)
    stored = json.loads((snapshot / f"{name}.json").read_text(encoding="utf-8"))
    assert live.pop("generated_at") and stored.pop("generated_at")
    assert live == stored


def test_every_snapshot_view_is_served(snapshot):
    meta = json.loads((snapshot / "meta.json").read_text(encoding="utf-8"))
    for name in meta["views"]:
        assert get(f"views/{name}", name=name).status_code == 200, name


@pytest.mark.parametrize("name", ["rpt.v_unknown", "core.order_line", "stg.products", "sys.objects",
                                  "rpt.v_kpi_month;DROP TABLE core.order_line", "rpt.v_kpi_month;DROP",
                                  "rpt.v_kpi_month'--", "rpt.[v_kpi_month]", "", "rpt.", "v_kpi_month"])
def test_unknown_or_malicious_names_are_404(snapshot, name):
    resp = get(f"views/{name}", name=name)
    assert resp.status_code == 404
    assert body(resp)["error"] == "unknown_view"


def test_database_unreachable_is_503_without_details(monkeypatch):
    # a closed port on localhost; short login timeout, the driver otherwise retries for 15 s
    import cockpit_db.connection

    monkeypatch.setattr(cockpit_db.connection, "LOGIN_TIMEOUT_SECONDS", 2)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "1")
    monkeypatch.setenv("DB_PASSWORD", "secret-not-in-response")
    resp = get("views/rpt.v_kpi_month", name="rpt.v_kpi_month")
    assert resp.status_code == 503
    content = body(resp)
    assert content["error"] == "database_unavailable"
    assert "erneut versuchen" in content["message"]
    text = resp.get_body().decode("utf-8")
    assert "secret-not-in-response" not in text and "Traceback" not in text and "127.0.0.1" not in text


class CountingCursor:
    """Wraps a pyodbc cursor and counts the statements sent to the database."""

    def __init__(self, cursor, counter):
        self._cursor, self._counter = cursor, counter

    def execute(self, *args):
        self._counter["queries"] += 1
        self._cursor.execute(*args)
        return self

    def __getattr__(self, attr):
        return getattr(self._cursor, attr)

    def __iter__(self):
        return iter(self._cursor)


class CountingConnection:
    """Wraps a pyodbc connection; records the query timeout that is set on it."""

    def __init__(self, conn, counter):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_counter", counter)

    def cursor(self):
        return CountingCursor(self._conn.cursor(), self._counter)

    def __getattr__(self, attr):
        return getattr(self._conn, attr)

    def __setattr__(self, attr, value):
        if attr == "timeout":
            self._counter["query_timeout"] = value
        setattr(self._conn, attr, value)


@pytest.mark.parametrize("name", ["rpt.v_kpi_month", "qa.v_check_summary"])
def test_whole_call_stays_within_the_time_budget(monkeypatch, snapshot, name):
    # Static Web Apps end an API call after 45 s. The timeouts apply per login and per
    # query, so the worst case is login + number of queries x query timeout.
    counter = {"queries": 0}
    real = function_app.get_connection

    def counting(**kwargs):
        counter.update(kwargs)
        return CountingConnection(real(**kwargs), counter)

    monkeypatch.setattr(function_app, "get_connection", counting)
    assert get(f"views/{name}", name=name).status_code == 200

    assert counter["autocommit"] is True
    assert counter["login_timeout"] == function_app.LOGIN_TIMEOUT_SECONDS
    assert counter["query_timeout"] == function_app.QUERY_TIMEOUT_SECONDS > 0
    assert counter["queries"] <= function_app.QUERIES_PER_CALL
    worst_case = counter["login_timeout"] + counter["queries"] * counter["query_timeout"]
    assert worst_case <= function_app.CALL_BUDGET_SECONDS <= 45 - 10  # 10 s left for cold start


def test_api_code_runs_on_python_310():
    # Static Web Apps run managed Python functions on 3.10/3.11 - no newer syntax or APIs.
    import ast

    root = Path(__file__).resolve().parent.parent
    files = [root / "api" / "function_app.py", *sorted((root / "cockpit_db").glob("*.py"))]
    forbidden = ["datetime.UTC", "dt.UTC", "tomllib", "typing.Self", "StrEnum", "except*", "ExceptionGroup"]
    for path in files:
        source = path.read_text(encoding="utf-8")
        ast.parse(source, filename=str(path), feature_version=(3, 10))
        found = [name for name in forbidden if name in source]
        assert not found, (path.name, found)


def test_query_error_is_503(monkeypatch, snapshot):
    def broken(*args, **kwargs):
        raise RuntimeError("query failed: secret detail")

    monkeypatch.setattr(function_app, "read_view", broken)
    resp = get("views/rpt.v_kpi_month", name="rpt.v_kpi_month")
    assert resp.status_code == 503
    assert "secret detail" not in resp.get_body().decode("utf-8")


def test_missing_settings_is_503(monkeypatch):
    from cockpit_db import DatabaseConfigError

    def not_configured(**kwargs):
        raise DatabaseConfigError("Fehlende Einstellungen: DB_PASSWORD")

    monkeypatch.setattr(function_app, "get_connection", not_configured)
    resp = get("views/rpt.v_kpi_month", name="rpt.v_kpi_month")
    assert resp.status_code == 503
    assert body(resp)["error"] == "database_not_configured"
