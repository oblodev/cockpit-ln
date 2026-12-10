"""Shared fixtures. DB tests are skipped with a clear message if ODBC is not available.

Hard stop against Azure: the tests empty and reload tables (TRUNCATE in stg, etl
runs, test users). They run only against the local container. If DB_HOST (from the
environment or .env) names an Azure SQL server, pytest stops before the first test;
the DB fixture additionally checks the engine edition after connecting (in case a
local alias points to Azure).
"""

import pytest

AZURE_STOP = ("DB-Tests abgebrochen: {what} zeigt auf Azure SQL ({target}). Die Tests leeren und "
              "befüllen Tabellen und laufen nur gegen die lokale Datenbank. Für Azure gilt "
              "scripts/deploy-azure-db.sh mit .env.azure (siehe docs/DEPLOY.md).")


def pytest_sessionstart(session):
    import os

    from cockpit_db import DatabaseConfigError, is_azure_sql_host, load_settings

    try:
        host = load_settings().host
    except DatabaseConfigError:
        host = os.environ.get("DB_HOST", "")  # incomplete settings: still check the host
    if is_azure_sql_host(host):
        pytest.exit(AZURE_STOP.format(what="DB_HOST", target=host), returncode=2)


@pytest.fixture(scope="session")
def db_connection():
    """Connection to the local database (container running, scripts/db-init.sh executed)."""
    try:
        import pyodbc
    except ImportError as exc:  # e.g. unixODBC missing on macOS
        pytest.skip(f"pyodbc kann nicht geladen werden ({exc}). ODBC installieren: siehe README, Lokales Setup.")

    from cockpit_db import SUPPORTED_DRIVERS, get_connection

    if not set(SUPPORTED_DRIVERS) & set(pyodbc.drivers()):
        pytest.skip(f"'{SUPPORTED_DRIVERS[0]}' ist nicht installiert – DB-Tests werden übersprungen. "
                    "Installation: siehe README, Lokales Setup.")
    conn = get_connection()
    edition = conn.cursor().execute("SELECT CAST(SERVERPROPERTY('EngineEdition') AS int)").fetchone()[0]
    if edition == 5:  # Azure SQL Database, even if the host name does not show it
        conn.close()
        pytest.exit(AZURE_STOP.format(what="Die Verbindung", target="EngineEdition 5"), returncode=2)
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def generated_dir(tmp_path_factory):
    """Freshly generated CSV files (fixed seed), shared by the loader and etl tests."""
    from generator.generate import generate

    out = tmp_path_factory.mktemp("generated")
    generate(out)
    return out
