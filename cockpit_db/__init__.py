"""Shared database access for loader, API and tests. Contains no business logic."""

from cockpit_db.connection import (
    DRIVER,
    DatabaseConfigError,
    DatabaseConnectionError,
    SUPPORTED_DRIVERS,
    DbSettings,
    get_connection,
    is_azure_sql_host,
    load_settings,
    resolve_driver,
)

__all__ = [
    "DRIVER",
    "DatabaseConfigError",
    "DatabaseConnectionError",
    "SUPPORTED_DRIVERS",
    "DbSettings",
    "get_connection",
    "is_azure_sql_host",
    "load_settings",
    "resolve_driver",
]
