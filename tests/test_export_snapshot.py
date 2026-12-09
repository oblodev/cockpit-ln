"""Snapshot export tests: one JSON file per rpt/qa view according to the data contract.

The export goes to a temporary directory (not into frontend/public/data). The
expected values come from the database itself (INFORMATION_SCHEMA, COUNT(*)).
"""

import datetime as dt
import json
import re

import pytest

from cockpit_db import get_connection
from cockpit_db.views import UnknownViewError, list_views, read_view, to_json_value
from loader.export_snapshot import export_snapshot
from loader.load import load_all

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NUMBER_TYPES = {"decimal", "numeric", "int", "bigint", "smallint", "tinyint", "float", "real", "money"}
TEXT_TYPES = {"varchar", "nvarchar", "char", "nchar"}


@pytest.fixture(scope="module")
def conn(db_connection, generated_dir):
    """Fresh data and one etl run, so the views are filled."""
    load_all(generated_dir)
    c = get_connection(autocommit=True)
    c.cursor().execute("EXEC etl.usp_run_all").fetchall()
    yield c
    c.close()


@pytest.fixture(scope="module")
def snapshot(conn, tmp_path_factory):
    out = tmp_path_factory.mktemp("snapshot")
    (out / "rpt.v_dropped_view.json").write_text("{}", encoding="utf-8")  # stale file of a dropped view
    written = export_snapshot(out)
    return out, written


def view_columns(conn) -> dict[str, list[tuple[str, str]]]:
    rows = conn.cursor().execute(
        "SELECT TABLE_SCHEMA + '.' + TABLE_NAME, COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA IN ('rpt', 'qa') ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION").fetchall()
    columns: dict[str, list[tuple[str, str]]] = {}
    for view, column, data_type in rows:
        columns.setdefault(view, []).append((column, data_type))
    return columns


def test_one_file_per_view_and_nothing_else(conn, snapshot):
    out, _ = snapshot
    views = list_views(conn)
    assert len(views) >= 17  # 9 rpt + 8 qa at the time of writing; new views are picked up automatically
    assert {"rpt.v_recommendations", "qa.v_check_summary"} <= set(views)
    files = {p.name for p in out.glob("*.json")}
    assert files == {f"{v}.json" for v in views} | {"meta.json"}  # stale file was removed


def test_row_counts_and_column_names_match_the_views(conn, snapshot):
    out, _ = snapshot
    columns = view_columns(conn)
    for view in list_views(conn):
        content = json.loads((out / f"{view}.json").read_text(encoding="utf-8"))
        assert content["view"] == view
        expected = conn.cursor().execute(f"SELECT COUNT(*) FROM {view}").fetchone()[0]
        assert len(content["rows"]) == expected, view
        names = [c for c, _ in columns[view]]
        assert all(list(row) == names for row in content["rows"]), view


def test_values_have_the_contract_types(conn, snapshot):
    out, _ = snapshot
    for view, cols in view_columns(conn).items():
        rows = json.loads((out / f"{view}.json").read_text(encoding="utf-8"))["rows"]
        for name, data_type in cols:
            for value in (row[name] for row in rows):
                if value is None:
                    continue
                if data_type in NUMBER_TYPES:
                    assert isinstance(value, (int, float)) and not isinstance(value, bool), (view, name)
                elif data_type == "bit":
                    assert isinstance(value, bool), (view, name)
                elif data_type == "date":
                    assert DATE.match(value), (view, name, value)
                elif data_type.startswith("datetime"):
                    dt.datetime.fromisoformat(value)
                else:
                    assert data_type in TEXT_TYPES and isinstance(value, str), (view, name, data_type)


def test_all_flag_columns_are_bool(conn, snapshot):
    # Flags (yes/no columns) must be bit in the view, so they arrive as true/false.
    # A flag is a column named is_*, has_*, *_complete, *_mature or above_*/below_*.
    out, _ = snapshot
    flag = re.compile(r"^(is|has)_|_(complete|mature)$|^(above|below)_")
    flags = [(view, name, data_type) for view, cols in view_columns(conn).items()
             for name, data_type in cols if flag.search(name)]
    assert len(flags) >= 10
    assert [f for f in flags if f[2] != "bit"] == []
    for view, name, _ in flags:
        rows = json.loads((out / f"{view}.json").read_text(encoding="utf-8"))["rows"]
        assert all(isinstance(r[name], bool) or r[name] is None for r in rows), (view, name)
    # and the other way round: every bit column is a flag by name
    bits = [(view, name) for view, cols in view_columns(conn).items() for name, t in cols if t == "bit"]
    assert sorted(bits) == sorted((v, n) for v, n, _ in flags)


def test_bit_and_decimal_examples(snapshot):
    out, _ = snapshot
    rows = json.loads((out / "rpt.v_kpi_month.json").read_text(encoding="utf-8"))["rows"]
    november = next(r for r in rows if r["month_start"] == "2026-11-01")
    assert november["ad_data_complete"] is False  # bol.com ad data ends on 27.11.
    assert november["ad_data_until"] == "2026-11-27"
    assert isinstance(november["net_revenue"], float)


def test_meta_json(conn, snapshot):
    out, _ = snapshot
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert set(meta) == {"generated_at", "data_as_of", "views", "synthetic", "shop"}
    assert meta["views"] == list_views(conn)
    assert meta["data_as_of"] == str(conn.cursor().execute(
        "SELECT MAX(as_of_date) FROM rpt.v_stock_coverage").fetchone()[0])
    assert meta["synthetic"] is True
    assert meta["shop"] == "Demo Living GmbH (fiktiv)"
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", meta["generated_at"])
    # all files of one export carry the same time
    first = json.loads((out / f"{meta['views'][0]}.json").read_text(encoding="utf-8"))
    assert first["generated_at"] == meta["generated_at"]


def test_snapshot_size_is_reported(snapshot):
    _, written = snapshot
    total = sum(size for _, _, size in written)
    assert total < 5 * 1024 * 1024, f"Snapshot ist {total / 1024 / 1024:.2f} MB groß (Ziel < 5 MB)"


@pytest.mark.parametrize("name", ["rpt.v_kpi_month; DROP TABLE core.order_line", "core.order_line",
                                  "rpt.V_KPI_MONTH ", "sys.objects", "rpt.v_unknown", ""])
def test_read_view_accepts_only_whitelisted_names(conn, name):
    with pytest.raises(UnknownViewError):
        read_view(conn, name)


def test_to_json_value_types():
    from decimal import Decimal

    assert to_json_value(Decimal("12.50")) == 12.5
    assert to_json_value(Decimal("7")) == 7 and isinstance(to_json_value(Decimal("7")), int)
    assert to_json_value(dt.date(2026, 11, 30)) == "2026-11-30"
    assert to_json_value(dt.datetime(2026, 12, 9, 12, 0, 5)) == "2026-12-09T12:00:05"
    assert to_json_value(True) is True
    with pytest.raises(TypeError):
        to_json_value(b"bytes")
