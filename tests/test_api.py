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
    """Wraps a pyodbc connection; records for every new cursor the query timeout it gets
    (pyodbc fixes it at cursor creation) and the time already used by then."""

    def __init__(self, conn, counter, started):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_counter", counter)
        object.__setattr__(self, "_started", started)

    def cursor(self):
        self._counter["cursors"].append((function_app._clock() - self._started, self._conn.timeout))
        return CountingCursor(self._conn.cursor(), self._counter)

    def __getattr__(self, attr):
        return getattr(self._conn, attr)

    def __setattr__(self, attr, value):
        setattr(self._conn, attr, value)


@pytest.fixture(autouse=True)
def fresh_catalog():
    # every test starts without the cached whitelist
    function_app.forget_catalog()
    yield
    function_app.forget_catalog()


@pytest.fixture
def counting(monkeypatch):
    """Counts queries and records the timeouts of the next API calls."""
    counter = {"queries": 0, "cursors": []}
    real = function_app.get_connection

    def connect(**kwargs):
        counter.update(kwargs)
        return CountingConnection(real(**kwargs), counter, counter["started"])

    monkeypatch.setattr(function_app, "get_connection", connect)
    return counter


def call(counter, name):
    counter.update(queries=0, cursors=[], started=function_app._clock())
    return get(f"views/{name}", name=name)


@pytest.mark.parametrize("name", ["rpt.v_kpi_month", "qa.v_check_summary"])
def test_whole_call_stays_within_the_time_budget(counting, snapshot, name):
    # Static Web Apps end an API call after 45 s. Login and every query must end
    # within the budget of 35 s, measured from the start of the call.
    assert call(counting, name).status_code == 200
    assert counting["autocommit"] is True
    assert counting["login_timeout"] == function_app.LOGIN_TIMEOUT_SECONDS < function_app.CALL_BUDGET_SECONDS
    assert counting["cursors"]
    for used, timeout in counting["cursors"]:
        assert timeout >= function_app.MIN_QUERY_SECONDS  # 0 would mean: no limit at all
        assert used + timeout <= function_app.CALL_BUDGET_SECONDS
    assert function_app.CALL_BUDGET_SECONDS <= 45 - 10  # 10 s left for cold start and transfer


def test_whitelist_is_cached_so_a_warm_call_needs_one_query(counting, snapshot):
    assert call(counting, "rpt.v_kpi_month").status_code == 200
    assert counting["queries"] == 2  # whitelist with column counts + data
    assert call(counting, "qa.v_check_summary").status_code == 200
    assert counting["queries"] == 1  # only the data
    assert call(counting, "rpt.v_not_there").status_code == 404
    assert counting["queries"] == 0  # unknown name: answered from the cached list


def test_unknown_view_with_valid_cache_is_404_without_connecting(monkeypatch, counting, snapshot):
    # a valid cached whitelist answers an unknown name without connecting: a paused
    # database is not woken up by a request for a view that does not exist
    assert call(counting, "rpt.v_kpi_month").status_code == 200  # fills the cache
    connects = []
    monkeypatch.setattr(function_app, "get_connection", lambda **kw: connects.append(kw) or 1 / 0)
    resp = get("views/rpt.v_gibtsnicht", name="rpt.v_gibtsnicht")
    assert resp.status_code == 404 and body(resp)["error"] == "unknown_view"
    assert connects == []


def test_unknown_view_without_valid_cache_still_connects(monkeypatch, counting, snapshot):
    # no or an expired cache: as before, the name is checked against the database
    now = [1000.0]
    monkeypatch.setattr(function_app, "_clock", lambda: now[0])
    assert call(counting, "rpt.v_gibtsnicht").status_code == 404
    assert counting["queries"] == 1  # whitelist read from the database
    now[0] += function_app.CATALOG_TTL_SECONDS + 1
    assert call(counting, "rpt.v_gibtsnicht").status_code == 404
    assert counting["queries"] == 1  # expired: read again


def test_whitelist_is_read_again_after_ttl(monkeypatch, counting, snapshot):
    now = [1000.0]
    monkeypatch.setattr(function_app, "_clock", lambda: now[0])
    assert call(counting, "rpt.v_kpi_month").status_code == 200
    now[0] += function_app.CATALOG_TTL_SECONDS + 1
    assert call(counting, "rpt.v_kpi_month").status_code == 200
    assert counting["queries"] == 2


def test_slow_login_leaves_the_rest_of_the_budget_to_the_query(monkeypatch, counting, snapshot):
    # the login used 30 s of the 35 s budget: the queries get only the 5 s that are left
    now = [1000.0]
    monkeypatch.setattr(function_app, "_clock", lambda: now[0])
    real = function_app.get_connection

    def slow_login(**kwargs):
        conn = real(**kwargs)
        now[0] += 30
        return conn

    monkeypatch.setattr(function_app, "get_connection", slow_login)
    assert call(counting, "rpt.v_kpi_month").status_code == 200
    assert [timeout for _, timeout in counting["cursors"]] == [5, 5]


def test_budget_used_up_is_503_without_query(monkeypatch, counting, snapshot):
    now = [1000.0]
    monkeypatch.setattr(function_app, "_clock", lambda: now[0])
    real = function_app.get_connection

    def very_slow_login(**kwargs):
        conn = real(**kwargs)
        now[0] += function_app.CALL_BUDGET_SECONDS - function_app.MIN_QUERY_SECONDS + 0.5
        return conn

    monkeypatch.setattr(function_app, "get_connection", very_slow_login)
    resp = call(counting, "rpt.v_kpi_month")
    assert resp.status_code == 503 and body(resp)["error"] == "database_unavailable"
    assert counting["queries"] == 0


def test_heavy_view_is_not_cut_off_by_a_fixed_limit(counting, snapshot):
    # qa.v_check_summary takes seconds on a freshly woken database; its query gets
    # the rest of the budget instead of a short fixed limit
    assert call(counting, "qa.v_check_summary").status_code == 200
    data_timeout = counting["cursors"][-1][1]
    assert data_timeout >= function_app.CALL_BUDGET_SECONDS - function_app.LOGIN_TIMEOUT_SECONDS


def test_database_error_drops_the_cached_whitelist(monkeypatch, counting, snapshot):
    assert call(counting, "rpt.v_kpi_month").status_code == 200

    def broken(*args, **kwargs):
        raise RuntimeError("query failed")

    monkeypatch.setattr(function_app, "read_view", broken)
    assert call(counting, "rpt.v_kpi_month").status_code == 503
    monkeypatch.undo()
    counter = {"queries": 0, "cursors": []}
    real = function_app.get_connection
    monkeypatch.setattr(function_app, "get_connection",
                        lambda **kw: CountingConnection(real(**kw), counter, function_app._clock()))
    assert get("views/rpt.v_kpi_month", name="rpt.v_kpi_month").status_code == 200
    assert counter["queries"] == 2  # whitelist read again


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
