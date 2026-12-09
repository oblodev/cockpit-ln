"""etl tests: after etl.usp_run_all the core tables contain the cleaned data.

The tests load freshly generated data (fixed seed) into stg, run the etl twice
and only read the results from the database; Python recalculates single values
for control only.
"""

import json
from decimal import ROUND_HALF_UP, Decimal

import pytest

from cockpit_db import get_connection
from loader.load import load_all

STEPS = ["etl.usp_run_all", "etl.usp_load_product", "etl.usp_load_shipping_rate", "etl.usp_load_order_line",
         "etl.usp_load_settlement_line", "etl.usp_load_inventory_snapshot", "etl.usp_load_ad_daily",
         "etl.usp_load_return_line", "etl.usp_load_accounting_revenue", "etl.usp_load_sales_plan"]
CORE_TABLES = ["dim.product", "dim.shipping_rate", "core.order_line", "core.settlement_line",
               "core.inventory_snapshot", "core.ad_daily", "core.return_line", "core.accounting_revenue",
               "core.sales_plan"]
COUNT_COLUMNS = ["step_name", "status", "rows_read", "rows_written", "rows_rejected", "rows_duplicate",
                 "rows_corrected", "rows_imputed", "data_until"]


@pytest.fixture(scope="module")
def etl_conn(db_connection):
    """Own connection in autocommit mode: the procedures manage their transactions themselves."""
    conn = get_connection(autocommit=True)
    yield conn
    conn.close()


def run_etl(conn) -> int:
    rows = conn.cursor().execute("EXEC etl.usp_run_all").fetchall()
    return rows[0].run_id


def log_rows(conn, run_id: int) -> list[dict]:
    cur = conn.cursor()
    rows = cur.execute("SELECT * FROM etl.load_log WHERE run_id = ? ORDER BY log_id", run_id).fetchall()
    columns = [c[0] for c in cur.description]
    return [dict(zip(columns, row)) for row in rows]


def table_counts(conn) -> dict[str, int]:
    cur = conn.cursor()
    return {t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in CORE_TABLES}


@pytest.fixture(scope="module")
def runs(etl_conn, generated_dir):
    load_all(generated_dir)
    first = run_etl(etl_conn)
    counts_first = table_counts(etl_conn)
    second = run_etl(etl_conn)
    counts_second = table_counts(etl_conn)
    return {"first": first, "second": second, "counts_first": counts_first, "counts_second": counts_second}


@pytest.fixture(scope="module")
def errors(generated_dir):
    data = json.loads((generated_dir / "injected_errors.json").read_text(encoding="utf-8"))
    return {e["check"]: e for e in data["errors"]}


def scalar(conn, sql: str, *params):
    return conn.cursor().execute(sql, *params).fetchone()[0]


def test_order_lines_are_staging_minus_three_duplicates(runs, etl_conn, errors):
    stg = scalar(etl_conn, "SELECT COUNT(*) FROM stg.marketplace_orders")
    assert runs["counts_first"]["core.order_line"] == stg - 3
    dup_ids = errors["duplicates"]["order_ids"]
    rows = etl_conn.cursor().execute(
        f"SELECT order_id, COUNT(*) AS n FROM core.order_line WHERE order_id IN ({','.join('?' * len(dup_ids))}) "
        "GROUP BY order_id", *dup_ids).fetchall()
    assert {r.order_id: r.n for r in rows} == {order_id: 1 for order_id in dup_ids}


def test_price_outlier_is_corrected_and_marked(runs, etl_conn, errors):
    outlier = errors["price_outlier"]
    rows = etl_conn.cursor().execute(
        "SELECT order_id, unit_price_gross, revenue_gross FROM core.order_line WHERE price_corrected = 1").fetchall()
    assert [(r.order_id, r.unit_price_gross) for r in rows] == [(outlier["order_id"], Decimal("19.99"))]
    assert scalar(etl_conn, "SELECT MAX(unit_price_gross / p.list_price_gross) FROM core.order_line o "
                            "JOIN dim.product p ON p.sku = o.sku") < 2


@pytest.mark.parametrize("country, vat", [("DE", "0.19"), ("AT", "0.20"), ("NL", "0.21")])
def test_net_revenue_per_delivery_country(runs, etl_conn, country, vat):
    rows = etl_conn.cursor().execute(
        "SELECT TOP 5 vat_rate, revenue_gross, revenue_net, quantity, unit_price_gross FROM core.order_line "
        "WHERE country_code = ? AND quantity > 1 ORDER BY order_id", country).fetchall()
    assert len(rows) == 5
    for r in rows:
        assert r.vat_rate == Decimal(vat)
        assert r.revenue_gross == r.quantity * r.unit_price_gross
        expected = (r.revenue_gross / (1 + Decimal(vat))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        assert r.revenue_net == expected  # control only: the value itself comes from T-SQL


def test_ad_sales_net_uses_vat_of_marketplace_home_country(runs, etl_conn):
    rows = etl_conn.cursor().execute(
        "SELECT marketplace_code, MIN(vat_rate) AS lo, MAX(vat_rate) AS hi FROM core.ad_daily GROUP BY marketplace_code"
    ).fetchall()
    assert {r.marketplace_code: (r.lo, r.hi) for r in rows} == {
        "AMAZON": (Decimal("0.19"), Decimal("0.19")), "OTTO": (Decimal("0.19"), Decimal("0.19")),
        "BOL": (Decimal("0.21"), Decimal("0.21"))}


def test_two_imputed_inventory_days(runs, etl_conn, errors):
    rows = etl_conn.cursor().execute(
        "SELECT snapshot_date, COUNT(*) AS n FROM core.inventory_snapshot WHERE is_imputed = 1 GROUP BY snapshot_date"
    ).fetchall()
    skus = scalar(etl_conn, "SELECT COUNT(*) FROM dim.product")
    assert {str(r.snapshot_date): r.n for r in rows} == {d: skus for d in errors["snapshot_gaps"]["dates"]}
    # carried forward: imputed stock = stock of the previous day
    differs = scalar(etl_conn, """
        SELECT COUNT(*) FROM core.inventory_snapshot i
        JOIN core.inventory_snapshot p ON p.sku = i.sku AND p.snapshot_date = DATEADD(DAY, -1, i.snapshot_date)
        WHERE i.is_imputed = 1 AND i.quantity_on_hand <> p.quantity_on_hand""")
    assert differs == 0


def test_load_log_is_complete_without_errors(runs, etl_conn):
    log = log_rows(etl_conn, runs["first"])
    assert [r["step_name"] for r in log] == STEPS
    assert all(r["status"] == "success" and r["finished_at"] is not None for r in log)
    steps = {r["step_name"]: r for r in log}
    order = steps["etl.usp_load_order_line"]
    assert (order["rows_rejected"], order["rows_duplicate"], order["rows_corrected"]) == (0, 3, 1)
    assert order["rows_read"] - order["rows_duplicate"] == order["rows_written"]
    inventory = steps["etl.usp_load_inventory_snapshot"]
    assert inventory["rows_imputed"] == 40 and inventory["rows_written"] == inventory["rows_read"] + 40
    assert sum(r["rows_rejected"] for r in log[1:]) == 0
    assert str(order["data_until"]) == "2026-11-30"


def test_second_run_gives_the_same_numbers(runs, etl_conn):
    assert runs["counts_second"] == runs["counts_first"]
    first = [{k: r[k] for k in COUNT_COLUMNS} for r in log_rows(etl_conn, runs["first"])]
    second = [{k: r[k] for k in COUNT_COLUMNS} for r in log_rows(etl_conn, runs["second"])]
    assert second == first


def test_injected_rows_timezone_and_rejects(runs, etl_conn):
    # TEST-1/2: an empty date and an empty quantity must not silently become 1900-01-01 / 0.
    # TEST-3: Amazon delivers UTC; 22:30 UTC on 30 June is already 1 July in Germany (summer time).
    cur = etl_conn.cursor()
    cur.execute("INSERT INTO stg.marketplace_orders (order_id, order_date, marketplace, ship_country, sku, quantity, "
                "item_price_gross, currency, source_file) VALUES "
                "('TEST-1', '', 'OTTO', 'DE', 'KM-3', '1', '9.99', 'EUR', 'test'), "
                "('TEST-2', '01.12.2025 10:00', 'OTTO', 'DE', 'KM-3', ' ', '9.99', 'EUR', 'test'), "
                "('TEST-3', '2026-06-30T22:30:00Z', 'AMAZON', 'DE', 'KM-3', '1', '29.99', 'EUR', 'test')")
    try:
        cur.execute("EXEC etl.usp_load_order_line")
        log = cur.execute("SELECT TOP 1 status, rows_rejected, message FROM etl.load_log "
                          "WHERE step_name = 'etl.usp_load_order_line' ORDER BY log_id DESC").fetchone()
        assert (log.status, log.rows_rejected) == ("success", 2)
        assert "Datum fehlt" in log.message and "Menge ungültig" in log.message
        rows = cur.execute("SELECT order_id, order_date FROM core.order_line WHERE order_id LIKE 'TEST-%'").fetchall()
        assert [(r.order_id, str(r.order_date)) for r in rows] == [("TEST-3", "2026-07-01")]
    finally:
        cur.execute("DELETE FROM stg.marketplace_orders WHERE source_file = 'test'")
        cur.execute("EXEC etl.usp_run_all")
