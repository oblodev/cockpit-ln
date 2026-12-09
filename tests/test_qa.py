"""qa view tests: each check finds exactly its injected error and nothing else.

The expected values (keys, counts, dates) come from the injected_errors.json of
the generator. The tests only read the views - no KPI is re-calculated. The
negative tests inject an additional error inside a transaction, check that the
view reacts, and roll back; afterwards the database is unchanged again.
"""

import json
from contextlib import contextmanager

import pytest

from cockpit_db import get_connection
from loader.load import load_all

VIEWS = {
    "revenue_reconciliation": "qa.v_revenue_reconciliation",
    "payout_reconciliation": "qa.v_payout_reconciliation",
    "inventory_movement": "qa.v_stock_movement",
    "duplicates": "qa.v_duplicate_orders",
    "snapshot_gaps": "qa.v_snapshot_gaps",
    "price_outlier": "qa.v_price_outliers",
    "freshness": "qa.v_data_freshness",
}


@pytest.fixture(scope="module")
def conn(db_connection, generated_dir):
    """Fresh data in stg and one etl run, so the qa views are filled for the tests."""
    load_all(generated_dir)
    c = get_connection(autocommit=True)
    c.cursor().execute("EXEC etl.usp_run_all").fetchall()
    yield c
    c.close()


@pytest.fixture(scope="module")
def errors(generated_dir):
    data = json.loads((generated_dir / "injected_errors.json").read_text(encoding="utf-8"))
    return {e["check"]: e for e in data["errors"]}


@contextmanager
def tx():
    """Own connection with an open transaction for one negative test.

    The finally block rolls back and closes the connection no matter how the
    test ends (assertion or query error), so no open transaction can leak and
    block later tests or the next etl run. A query timeout turns a blocked
    statement into a clear error instead of hanging."""
    c = get_connection()  # autocommit off
    c.timeout = 10
    try:
        yield c
    finally:
        try:
            c.rollback()
        except Exception:
            pass  # the connection is closed anyway; the server reaps the transaction
        c.close()


def count(conn, view: str) -> int:
    return conn.cursor().execute(f"SELECT COUNT(*) FROM {view}").fetchone()[0]


def test_revenue_reconciliation_finds_accounting_deviation(conn, errors):
    e = errors["revenue_reconciliation"]
    rows = conn.cursor().execute(
        "SELECT month_start, marketplace_code, deviation, status FROM qa.v_revenue_reconciliation").fetchall()
    assert len(rows) == e["expected_findings"]
    assert str(rows[0].month_start) == e["month"] + "-01"
    assert rows[0].marketplace_code == e["marketplace"]
    assert 0.03 < abs(float(rows[0].deviation)) < 0.05
    assert rows[0].status == "rot"


def test_payout_reconciliation_finds_missing_commission(conn, errors):
    e = errors["payout_reconciliation"]
    rows = conn.cursor().execute(
        "SELECT order_id, amount_type, issue, status FROM qa.v_payout_reconciliation").fetchall()
    assert len(rows) == e["expected_findings"]
    assert rows[0].order_id == e["order_id"]
    assert rows[0].amount_type == e["missing_amount_type"]
    assert "Provision" in rows[0].issue
    assert rows[0].status == "rot"


def test_stock_movement_finds_unexplained_loss(conn, errors):
    e = errors["inventory_movement"]
    rows = conn.cursor().execute(
        "SELECT sku, snapshot_date, unexplained_units, status FROM qa.v_stock_movement").fetchall()
    assert len(rows) == e["expected_findings"]
    assert rows[0].sku == e["sku"]
    assert str(rows[0].snapshot_date) == e["date"]
    assert rows[0].unexplained_units == e["unexplained_loss_units"]
    assert rows[0].status == "rot"


def test_duplicate_orders_find_duplicates(conn, errors):
    e = errors["duplicates"]
    rows = conn.cursor().execute(
        "SELECT order_id, delivered_count, status FROM qa.v_duplicate_orders").fetchall()
    assert len(rows) == e["expected_findings"]
    assert {r.order_id for r in rows} == set(e["order_ids"])
    assert all(r.delivered_count == 2 and r.status == "rot" for r in rows)


def test_snapshot_gaps_find_missing_days(conn, errors):
    e = errors["snapshot_gaps"]
    rows = conn.cursor().execute("SELECT missing_date, status FROM qa.v_snapshot_gaps").fetchall()
    assert len(rows) == e["expected_findings"]
    assert {str(r.missing_date) for r in rows} == set(e["dates"])
    assert all(r.status == "rot" for r in rows)


def test_price_outliers_find_outlier(conn, errors):
    e = errors["price_outlier"]
    rows = conn.cursor().execute(
        "SELECT order_id, sku, delivered_price, list_price, deviation, status FROM qa.v_price_outliers").fetchall()
    assert len(rows) == e["expected_findings"]
    assert rows[0].order_id == e["order_id"]
    assert rows[0].sku == e["sku"]
    assert float(rows[0].delivered_price) == float(e["item_price_gross"])
    assert float(rows[0].list_price) == float(e["correct_price"])
    assert rows[0].status == "rot"


def test_data_freshness_finds_stale_ads(conn, errors):
    e = errors["freshness"]
    rows = conn.cursor().execute(
        "SELECT source_name, marketplace_code, last_date, days_behind, status FROM qa.v_data_freshness").fetchall()
    assert len(rows) == e["expected_findings"]
    assert rows[0].source_name == "Werbung"
    assert rows[0].marketplace_code == e["marketplace"]
    assert str(rows[0].last_date) == e["last_date"]
    assert rows[0].days_behind == e["days_behind"]
    assert rows[0].status == "rot"


def test_check_summary_has_all_seven_checks(conn, errors):
    rows = conn.cursor().execute(
        "SELECT sort_order, check_code, status, affected_rows FROM qa.v_check_summary").fetchall()
    assert len(rows) == 7
    assert sorted(r.sort_order for r in rows) == list(range(1, 8))
    summary = {r.check_code: (r.status, r.affected_rows) for r in rows}
    for check, view in VIEWS.items():
        code = view.replace("qa.v_", "")
        e = errors[check]
        assert summary[code] == ("rot", e["expected_findings"]), code


def test_negative_duplicate_orders(errors):
    with tx() as c:
        before = count(c, "qa.v_duplicate_orders")
        c.cursor().execute(
            "INSERT INTO stg.marketplace_orders (order_id, order_date, marketplace, ship_country, sku, quantity, "
            "item_price_gross, currency, source_file) "
            "SELECT TOP 1 order_id, order_date, marketplace, ship_country, sku, quantity, "
            "item_price_gross, currency, N'qa-test' FROM stg.marketplace_orders")
        assert count(c, "qa.v_duplicate_orders") == before + 1
        affected = c.cursor().execute(
            "SELECT affected_rows FROM qa.v_check_summary WHERE check_code = 'duplicate_orders'").fetchone()[0]
        assert affected == errors["duplicates"]["expected_findings"] + 1
    with tx() as c:
        assert count(c, "qa.v_duplicate_orders") == before  # rollback restored the database


def test_negative_snapshot_gaps():
    # a day in the middle of the period must appear as a new gap (deleting the last
    # day would only shrink the period - that is a freshness issue, not a gap)
    with tx() as c:
        before = count(c, "qa.v_snapshot_gaps")
        c.cursor().execute("DELETE FROM stg.inventory_snapshots WHERE snapshot_date = '2026-06-15'")
        assert count(c, "qa.v_snapshot_gaps") == before + 1
    with tx() as c:
        assert count(c, "qa.v_snapshot_gaps") == before


def test_negative_price_outliers(errors):
    with tx() as c:
        before = count(c, "qa.v_price_outliers")
        c.cursor().execute("UPDATE stg.marketplace_orders SET item_price_gross = ? WHERE order_id = ?",
                           str(errors["price_outlier"]["correct_price"]), errors["price_outlier"]["order_id"])
        assert count(c, "qa.v_price_outliers") == before - 1
    with tx() as c:
        assert count(c, "qa.v_price_outliers") == before


def test_negative_revenue_reconciliation():
    with tx() as c:
        before = count(c, "qa.v_revenue_reconciliation")
        c.cursor().execute(
            "UPDATE core.accounting_revenue SET net_revenue = ROUND(net_revenue * 1.02, 2) "
            "WHERE month_start = '2026-01-01' AND marketplace_code = 'AMAZON'")
        assert count(c, "qa.v_revenue_reconciliation") == before + 1
    with tx() as c:
        assert count(c, "qa.v_revenue_reconciliation") == before


def test_negative_payout_reconciliation():
    with tx() as c:
        before = count(c, "qa.v_payout_reconciliation")
        c.cursor().execute(
            "DELETE FROM core.settlement_line WHERE order_id = "
            "(SELECT TOP 1 order_id FROM core.order_line WHERE marketplace_code = 'AMAZON' ORDER BY order_id) "
            "AND transaction_type = 'Order' AND amount_type = 'ItemPrice'")
        assert count(c, "qa.v_payout_reconciliation") == before + 1
    with tx() as c:
        assert count(c, "qa.v_payout_reconciliation") == before


def test_negative_stock_movement():
    with tx() as c:
        before = count(c, "qa.v_stock_movement")
        c.cursor().execute(
            "UPDATE core.inventory_snapshot SET quantity_on_hand = quantity_on_hand - 500 "
            "WHERE sku = 'TF-ES-500' AND snapshot_date = '2026-01-15'")
        assert count(c, "qa.v_stock_movement") == before + 1
    with tx() as c:
        assert count(c, "qa.v_stock_movement") == before


def test_negative_data_freshness():
    with tx() as c:
        before = count(c, "qa.v_data_freshness")
        c.cursor().execute(
            "DELETE FROM core.ad_daily WHERE marketplace_code = 'AMAZON' AND report_date >= '2026-11-20'")
        assert count(c, "qa.v_data_freshness") == before + 1
    with tx() as c:
        assert count(c, "qa.v_data_freshness") == before


def test_negative_data_freshness_missing_source():
    # a marketplace without any ad data and a daily source without any row must be
    # rot, not silently missing from the check
    with tx() as c:
        c.cursor().execute("DELETE FROM core.ad_daily WHERE marketplace_code = 'OTTO'")
        c.cursor().execute("DELETE FROM stg.inventory_snapshots")
        rows = c.cursor().execute(
            "SELECT source_name, marketplace_code, last_date, status FROM qa.v_data_freshness").fetchall()
        missing = {(r.source_name, r.marketplace_code): (r.last_date, r.status) for r in rows}
        assert missing[("Werbung", "OTTO")] == (None, "rot")
        assert missing[("Lagerbestand", None)] == (None, "rot")
        status = c.cursor().execute(
            "SELECT status FROM qa.v_check_summary WHERE check_code = 'data_freshness'").fetchone()[0]
        assert status == "rot"
    with tx() as c:
        sources = {(r[0], r[1]) for r in c.cursor().execute(
            "SELECT source_name, marketplace_code FROM qa.v_data_freshness").fetchall()}
        assert ("Werbung", "OTTO") not in sources and ("Lagerbestand", None) not in sources
