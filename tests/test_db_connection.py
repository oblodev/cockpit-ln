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


def test_pooled_connection_gets_autocommit_back(db_connection):
    # pyodbc pools connections: a physical connection whose autocommit was switched
    # off by an earlier user must not leave the next autocommit=True connection
    # inside an implicit transaction that is never committed and blocks others.
    import uuid

    import pyodbc

    from cockpit_db import get_connection

    probe = f"##autocommit_probe_{uuid.uuid4().hex}"
    first = get_connection(autocommit=False)
    first.cursor().execute("SELECT 1").fetchall()
    first.close()

    conn = get_connection(autocommit=True)
    other = get_connection(autocommit=True)
    other.timeout = 5
    try:
        assert conn.autocommit
        conn.cursor().execute(f"CREATE TABLE {probe} (id int); INSERT INTO {probe} VALUES (1);")
        assert conn.cursor().execute("SELECT @@TRANCOUNT").fetchone()[0] == 0

        # a second connection reads the table without being blocked
        assert other.cursor().execute(f"SELECT COUNT(*) FROM {probe}").fetchone()[0] == 1

        # an autocommit=False connection that is closed without commit is rolled back
        uncommitted = get_connection(autocommit=False)
        uncommitted.cursor().execute(f"INSERT INTO {probe} VALUES (2)")
        uncommitted.close()
        assert other.cursor().execute(f"SELECT COUNT(*) FROM {probe}").fetchone()[0] == 1
    except pyodbc.OperationalError as exc:  # query timeout = blocked by an open transaction
        raise AssertionError(f"Zweite Verbindung blockiert: {exc}") from None
    finally:
        try:
            conn.cursor().execute(f"IF OBJECT_ID('tempdb..{probe}') IS NOT NULL DROP TABLE {probe}")
        finally:
            other.close()
            conn.close()
