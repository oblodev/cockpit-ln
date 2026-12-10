"""Database connection to SQL Server / Azure SQL via pyodbc.

Settings come from environment variables. Locally they are read from the .env
file in the repo root; in Azure they come from the app settings, and an existing
environment variable always wins over .env.

The password is never logged and never included in error messages.

Runs on Python 3.10 and newer (Azure Functions in Static Web Apps). The ODBC
driver is "ODBC Driver 18 for SQL Server"; if it is not installed, version 17
is used automatically. DB_ODBC_DRIVER selects a driver explicitly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from dotenv import load_dotenv

if TYPE_CHECKING:
    import pyodbc

DRIVER = "ODBC Driver 18 for SQL Server"
# Preferred first; 17 is the fallback (older Azure Functions images only have 17).
SUPPORTED_DRIVERS = (DRIVER, "ODBC Driver 17 for SQL Server")
LOGIN_TIMEOUT_SECONDS = 15

_REQUIRED_VARS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
_TRUE_VALUES = {"yes", "true", "1"}
_FALSE_VALUES = {"no", "false", "0", ""}


class DatabaseConfigError(RuntimeError):
    """A required setting is missing or invalid."""


class DatabaseConnectionError(RuntimeError):
    """The connection to the database could not be established."""


@dataclass(frozen=True)
class DbSettings:
    host: str
    port: int
    database: str
    user: str
    # repr=False keeps the password out of repr(), logs and tracebacks.
    password: str = field(repr=False)
    trust_server_certificate: bool = False
    # None = automatic choice (18, else 17), see resolve_driver()
    odbc_driver: str | None = None


def _parse_bool(name: str, value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise DatabaseConfigError(f"{name} muss 'yes' oder 'no' sein, ist aber '{value}'.")


def load_settings(env_file: str | os.PathLike[str] | None = None) -> DbSettings:
    """Read the connection settings from the environment (and .env, if present)."""
    # Without a path, python-dotenv searches upwards from this file and finds the
    # .env in the repo root. override=False: real environment variables win.
    load_dotenv(dotenv_path=env_file, override=False)

    missing = [name for name in _REQUIRED_VARS if not os.environ.get(name)]
    if missing:
        raise DatabaseConfigError(
            "Fehlende Einstellungen: " + ", ".join(missing)
            + ". Bitte .env aus .env.example anlegen (siehe README, Lokales Setup)."
        )

    port_text = os.environ["DB_PORT"]
    if not port_text.isdigit():
        raise DatabaseConfigError(f"DB_PORT muss eine Zahl sein, ist aber '{port_text}'.")

    return DbSettings(
        host=os.environ["DB_HOST"],
        port=int(port_text),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        trust_server_certificate=_parse_bool(
            "DB_TRUST_SERVER_CERTIFICATE", os.environ.get("DB_TRUST_SERVER_CERTIFICATE", "no")
        ),
        odbc_driver=os.environ.get("DB_ODBC_DRIVER") or None,
    )


# Host names of Azure SQL Database (public cloud and the sovereign clouds).
AZURE_SQL_HOST_SUFFIXES = (".database.windows.net", ".database.usgovcloudapi.net", ".database.chinacloudapi.cn")


def is_azure_sql_host(host: str) -> bool:
    """True if host names an Azure SQL server, also in the forms tcp:name and name,port."""
    name = host.strip().lower()
    if name.startswith("tcp:"):
        name = name[4:]
    name = name.split(",", 1)[0].rstrip(".")
    return name.endswith(AZURE_SQL_HOST_SUFFIXES)


def resolve_driver(configured: str | None, installed: list[str]) -> str:
    """The ODBC driver to use: the configured one, else 18, else 17."""
    if configured:
        if configured in installed:
            return configured
        raise DatabaseConnectionError(
            f"Der in DB_ODBC_DRIVER eingestellte Treiber '{configured}' ist nicht installiert. "
            f"Installiert: {', '.join(installed) or 'keiner'}."
        )
    for driver in SUPPORTED_DRIVERS:
        if driver in installed:
            return driver
    raise DatabaseConnectionError(
        f"Weder '{SUPPORTED_DRIVERS[0]}' noch '{SUPPORTED_DRIVERS[1]}' ist installiert. "
        "Installation: siehe README, Lokales Setup."
    )


def _odbc_value(value: str) -> str:
    """Quote a value for an ODBC connection string, so ';' or '}' cannot break it."""
    return "{" + value.replace("}", "}}") + "}"


def build_connection_string(settings: DbSettings, driver: str | None = None) -> str:
    """Build the ODBC connection string. Contains the password: never log it.

    Always encrypted; the server certificate is checked unless
    DB_TRUST_SERVER_CERTIFICATE=yes (only for the local container)."""
    return ";".join(
        [
            f"DRIVER={{{driver or settings.odbc_driver or DRIVER}}}",
            f"SERVER=tcp:{settings.host},{settings.port}",
            f"DATABASE={_odbc_value(settings.database)}",
            f"UID={_odbc_value(settings.user)}",
            f"PWD={_odbc_value(settings.password)}",
            "Encrypt=yes",
            f"TrustServerCertificate={'yes' if settings.trust_server_certificate else 'no'}",
        ]
    )


def get_connection(settings: DbSettings | None = None, *, autocommit: bool = False,
                   login_timeout: int | None = None) -> pyodbc.Connection:
    """Open and return a pyodbc connection to the configured database.

    login_timeout: seconds for establishing the connection (default
    LOGIN_TIMEOUT_SECONDS). The API uses a shorter one, so that a paused Azure
    database that is waking up gives a clear 503 instead of a gateway timeout."""
    import pyodbc  # imported here so that loading the settings works without ODBC installed

    if settings is None:
        settings = load_settings()

    driver = resolve_driver(settings.odbc_driver, pyodbc.drivers())

    try:
        # The connection string is passed directly and not kept in a local
        # variable, so it cannot show up in tracebacks with local variables.
        conn = pyodbc.connect(
            build_connection_string(settings, driver),
            autocommit=autocommit,
            timeout=login_timeout if login_timeout is not None else LOGIN_TIMEOUT_SECONDS,
        )
    except pyodbc.Error as exc:
        message = " ".join(str(part) for part in exc.args)
        if settings.password:
            message = message.replace(settings.password, "***")
        # "from None" drops the original exception from the traceback.
        raise DatabaseConnectionError(
            f"Verbindung zu {settings.host}:{settings.port}, Datenbank {settings.database}, "
            f"Benutzer {settings.user} fehlgeschlagen: {message}"
        ) from None

    # ODBC connection pooling (pyodbc.pooling, on by default) can hand out a
    # physical connection whose autocommit an earlier user switched off.
    # pyodbc.connect(autocommit=True) does not switch it on again, so the session
    # would silently run in an implicit transaction that is never committed.
    # Setting the attribute explicitly fixes the state in both directions.
    try:
        conn.autocommit = autocommit
    except pyodbc.Error:
        conn.close()
        raise
    return conn
