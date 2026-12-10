"""Read the report views (rpt.*, qa.*) as JSON-ready dicts.

Shared by the snapshot export (loader/export_snapshot.py) and the API, so both
deliver exactly the same data contract (docs/DATENMODELL.md, "Datenvertrag"):

    {"view": "rpt.v_kpi_month", "generated_at": "<ISO-UTC>", "rows": [{column: value}, ...]}

Pure pass-through: the rows come unchanged from the view, Python only converts
the types (decimal -> number, date -> "YYYY-MM-DD", datetime -> ISO string,
bit -> true/false). No KPI is calculated here.

Only views of the schemas rpt and qa can be read. The name is checked against
the list of existing views from INFORMATION_SCHEMA.VIEWS before any query, and
the query uses the quoted name from that list - user input never becomes SQL.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from collections.abc import Collection
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pyodbc

VIEW_SCHEMAS = ("rpt", "qa")
SHOP_NAME = "Demo Living GmbH (fiktiv)"


class UnknownViewError(LookupError):
    """The requested name is not one of the readable rpt/qa views."""


def utc_now_iso() -> str:
    """Current time as ISO string in UTC, e.g. 2026-12-09T12:34:56Z."""
    # timezone.utc instead of the UTC alias (new in 3.11): the API must run on Python 3.10
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def list_views(conn: pyodbc.Connection) -> list[str]:
    """All readable views as 'schema.view', sorted. This list is the whitelist."""
    placeholders = ", ".join("?" for _ in VIEW_SCHEMAS)
    rows = conn.cursor().execute(
        "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.VIEWS "
        f"WHERE TABLE_SCHEMA IN ({placeholders}) ORDER BY TABLE_SCHEMA, TABLE_NAME",
        *VIEW_SCHEMAS,
    ).fetchall()
    return [f"{schema}.{name}" for schema, name in rows]


def view_catalog(conn: pyodbc.Connection) -> dict[str, int]:
    """The whitelist (as list_views) with the column count of each view, in one query.

    The API keeps this in memory, so a call needs only the data query."""
    placeholders = ", ".join("?" for _ in VIEW_SCHEMAS)
    rows = conn.cursor().execute(
        "SELECT v.TABLE_SCHEMA, v.TABLE_NAME, COUNT(*) FROM INFORMATION_SCHEMA.VIEWS AS v "
        "JOIN INFORMATION_SCHEMA.COLUMNS AS c "
        "  ON c.TABLE_SCHEMA = v.TABLE_SCHEMA AND c.TABLE_NAME = v.TABLE_NAME "
        f"WHERE v.TABLE_SCHEMA IN ({placeholders}) "
        "GROUP BY v.TABLE_SCHEMA, v.TABLE_NAME ORDER BY v.TABLE_SCHEMA, v.TABLE_NAME",
        *VIEW_SCHEMAS,
    ).fetchall()
    return {f"{schema}.{name}": count for schema, name, count in rows}


def to_json_value(value: Any) -> Any:
    """Convert one database value to its JSON type according to the data contract."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        # decimal without fraction digits (decimal(p, 0)) stays an integer, others become a float
        return int(value) if value.as_tuple().exponent >= 0 else float(value)
    if isinstance(value, float):
        return value
    if isinstance(value, dt.datetime):  # check before date: datetime is a subclass of date
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    raise TypeError(f"Typ {type(value).__name__} ist im Datenvertrag nicht vorgesehen.")


def read_view(conn: pyodbc.Connection, name: str, *, generated_at: str | None = None,
              allowed: Collection[str] | None = None, column_count: int | None = None) -> dict[str, Any]:
    """Read one view completely and return it as dict of the data contract.

    name must be one of list_views() (or of `allowed`, if the caller already has
    the list); otherwise UnknownViewError. Rows are ordered by all columns, so the
    same data always gives the same file. column_count (from view_catalog) saves
    the query for the number of columns.
    """
    views = allowed if allowed is not None else list_views(conn)
    if name not in views:
        raise UnknownViewError(f"Unbekannte View: {name!r}")
    schema, view = name.split(".", 1)
    quoted = f"[{schema.replace(']', ']]')}].[{view.replace(']', ']]')}]"

    cur = conn.cursor()
    if column_count is None:
        column_count = cur.execute(
            "SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?",
            schema, view,
        ).fetchone()[0]
    order_by = ", ".join(str(i) for i in range(1, column_count + 1))
    cur.execute(f"SELECT * FROM {quoted} ORDER BY {order_by}")
    columns = [c[0] for c in cur.description]
    rows = [{col: to_json_value(val) for col, val in zip(columns, row)} for row in cur.fetchall()]
    return {"view": name, "generated_at": generated_at or utc_now_iso(), "rows": rows}


def data_as_of(conn: pyodbc.Connection) -> str | None:
    """Stichtag of the data: the latest inventory day (as in rpt.v_stock_coverage)."""
    value = conn.cursor().execute("SELECT MAX(as_of_date) FROM rpt.v_stock_coverage").fetchone()[0]
    return to_json_value(value)


def build_meta(conn: pyodbc.Connection, views: list[str], generated_at: str) -> dict[str, Any]:
    """Content of meta.json: when, which Stichtag, which views; always marked synthetic."""
    return {
        "generated_at": generated_at,
        "data_as_of": data_as_of(conn),
        "views": views,
        "synthetic": True,
        "shop": SHOP_NAME,
    }
