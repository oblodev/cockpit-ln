"""Integration test: connects to the local database and checks the base setup.

Requires the running Docker container (docker compose up -d, scripts/db-init.sh)
and the Microsoft ODBC Driver 18 for SQL Server. Without the driver the tests
are skipped with a clear message instead of failing.
"""

import pytest

try:
    import pyodbc
except ImportError as exc:  # e.g. unixODBC missing on macOS
    pytest.skip(
        f"pyodbc kann nicht geladen werden ({exc}). ODBC installieren: siehe README, Lokales Setup.",
        allow_module_level=True,
    )

from cockpit_db import DRIVER, get_connection

if DRIVER not in pyodbc.drivers():
    pytest.skip(
        f"'{DRIVER}' ist nicht installiert – DB-Tests werden übersprungen. "
        "Installation: siehe README, Lokales Setup.",
        allow_module_level=True,
    )

EXPECTED_SCHEMAS = {"stg", "dim", "etl", "rpt", "qa"}


@pytest.fixture(scope="module")
def connection():
    conn = get_connection()
    yield conn
    conn.close()


def test_database_exists(connection):
    row = connection.cursor().execute("SELECT DB_NAME()").fetchone()
    assert row[0] == "DatenCockpit"


def test_layer_schemas_exist(connection):
    rows = connection.cursor().execute("SELECT name FROM sys.schemas").fetchall()
    present = {row.name for row in rows}
    missing = EXPECTED_SCHEMAS - present
    assert not missing, f"Fehlende Schemas: {sorted(missing)} – scripts/db-init.sh ausführen."


def test_recovery_model_is_simple(connection):
    row = connection.cursor().execute(
        "SELECT recovery_model_desc FROM sys.databases WHERE name = DB_NAME()"
    ).fetchone()
    assert row.recovery_model_desc == "SIMPLE"
