"""Shared fixtures. DB tests are skipped with a clear message if ODBC is not available."""

import pytest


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
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def generated_dir(tmp_path_factory):
    """Freshly generated CSV files (fixed seed), shared by the loader and etl tests."""
    from generator.generate import generate

    out = tmp_path_factory.mktemp("generated")
    generate(out)
    return out
