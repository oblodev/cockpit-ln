"""Integration test: connects to the local database and checks the base setup.

Requires the running Docker container (docker compose up -d, scripts/db-init.sh)
and the Microsoft ODBC Driver 18 for SQL Server. Without the driver the tests
are skipped with a clear message instead of failing (see conftest.py).
"""

EXPECTED_SCHEMAS = {"stg", "dim", "etl", "core", "rpt", "qa"}


def test_database_exists(db_connection):
    row = db_connection.cursor().execute("SELECT DB_NAME()").fetchone()
    assert row[0] == "DatenCockpit"


def test_layer_schemas_exist(db_connection):
    rows = db_connection.cursor().execute("SELECT name FROM sys.schemas").fetchall()
    present = {row.name for row in rows}
    missing = EXPECTED_SCHEMAS - present
    assert not missing, f"Fehlende Schemas: {sorted(missing)} – scripts/db-init.sh ausführen."


def test_recovery_model_is_simple(db_connection):
    row = db_connection.cursor().execute(
        "SELECT recovery_model_desc FROM sys.databases WHERE name = DB_NAME()"
    ).fetchone()
    assert row.recovery_model_desc == "SIMPLE"
