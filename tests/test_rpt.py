"""rpt view tests: after loading the data and running the etl, the KPI views show
the built-in insights of the data set.

The tests only read the views - they do not re-calculate any KPI. The SKUs are
stable (fixed seed, generator/config.py):
  BK-BA    = Brotkasten Bambus
  TF-ES-750 = Trinkflasche Edelstahl 750 ml
"""

from decimal import Decimal

import pytest

from cockpit_db import get_connection
from loader.load import load_all


@pytest.fixture(scope="module")
def conn(db_connection, generated_dir):
    """Fresh data in stg and one etl run, so the views are filled for the tests."""
    load_all(generated_dir)
    c = get_connection(autocommit=True)
    c.cursor().execute("EXEC etl.usp_run_all").fetchall()
    yield c
    c.close()


def scalar(conn, sql: str, *params):
    return conn.cursor().execute(sql, *params).fetchone()[0]


def test_breadbox_bamboo_bol_has_negative_margin(conn):
    # Insight 1: Brotkasten Bambus loses money on bol.com.
    db = scalar(conn, "SELECT SUM(contribution_margin) FROM rpt.v_contribution_margin "
                     "WHERE sku = ? AND marketplace_code = 'BOL'", "BK-BA")
    assert db < 0


def test_breadbox_bamboo_bol_return_rate_and_top_reason(conn):
    # Insight 1: ~29 % of the bol.com boxes come back, mostly damaged in transit.
    rate, reason = conn.cursor().execute(
        "SELECT return_rate, top_reason FROM rpt.v_return_rate "
        "WHERE sku = ? AND marketplace_code = 'BOL'", "BK-BA").fetchone()
    assert Decimal("0.25") <= rate <= Decimal("0.35")
    assert reason == "Beschädigt angekommen"


def test_breadbox_bamboo_is_positive_on_amazon_and_otto(conn):
    rows = conn.cursor().execute(
        "SELECT marketplace_code, SUM(contribution_margin) FROM rpt.v_contribution_margin "
        "WHERE sku = ? GROUP BY marketplace_code", "BK-BA").fetchall()
    db = {r[0]: r[1] for r in rows}
    assert db["AMAZON"] > 0 and db["OTTO"] > 0


def test_bottle_750_coverage_is_critical(conn):
    # Insight 2: ~12 days of stock left, but the lead time is 21 days.
    coverage, lead_time, status = conn.cursor().execute(
        "SELECT coverage_days, lead_time_days, status FROM rpt.v_stock_coverage "
        "WHERE sku = ?", "TF-ES-750").fetchone()
    assert Decimal("10") <= coverage <= Decimal("14")
    assert coverage < lead_time
    assert status == "kritisch"


def test_at_least_two_skus_with_overstock(conn):
    # Insight: 2-3 SKUs have far too much stock.
    overstock = scalar(conn, "SELECT COUNT(*) FROM rpt.v_stock_coverage WHERE status = N'überbestand'")
    assert overstock >= 2


def test_thermobecher_herbst_acos_above_target(conn):
    # Insight 3: the autumn campaign burns money (Sep-Nov combined ACoS ~47 %).
    rows = conn.cursor().execute(
        "SELECT CAST(SUM(spend) / SUM(ad_sales_net) AS decimal(10, 4)) AS acos, "
        "       MIN(above_target) AS all_above "
        "FROM rpt.v_ad_efficiency "
        "WHERE campaign_name = N'Thermobecher Herbst' AND marketplace_code = 'AMAZON' "
        "AND month_start IN ('2026-09-01', '2026-10-01', '2026-11-01')").fetchone()
    assert Decimal("0.45") <= rows.acos <= Decimal("0.50")
    assert rows.all_above == 1


def test_majority_of_campaigns_within_target(conn):
    rows = conn.cursor().execute(
        "SELECT campaign_name, CAST(SUM(spend) / SUM(ad_sales_net) AS decimal(10, 4)) AS acos "
        "FROM rpt.v_ad_efficiency GROUP BY campaign_name").fetchall()
    within = [r for r in rows if r.acos <= Decimal("0.25")]
    assert len(within) > len(rows) / 2


def test_net_revenue_matches_core(conn):
    # rpt must neither lose nor double revenue: orders net minus refunds net from core.
    from_rpt = scalar(conn, "SELECT SUM(revenue_net_after_refunds) FROM rpt.v_contribution_margin")
    from_core = scalar(conn, "SELECT (SELECT SUM(revenue_net) FROM core.order_line) "
                             "- (SELECT SUM(refund_net) FROM core.return_line)")
    assert from_rpt == from_core


def test_ad_cost_matches_core_to_the_cent(conn):
    # The split of ad spend to countries is rounded to the cent; the remainder is assigned,
    # so the sum is exact - in total and per month/marketplace/SKU.
    assert scalar(conn, "SELECT SUM(ad_cost) FROM rpt.v_contribution_margin") == \
        scalar(conn, "SELECT SUM(spend) FROM core.ad_daily")
    differing = scalar(conn, """
        SELECT COUNT(*)
        FROM (SELECT d.month_start, a.marketplace_code, a.sku, SUM(a.spend) AS spend
              FROM core.ad_daily a JOIN dim.date d ON d.calendar_date = a.report_date
              GROUP BY d.month_start, a.marketplace_code, a.sku) AS c
        LEFT JOIN (SELECT month_start, marketplace_code, sku, SUM(ad_cost) AS ad_cost
                   FROM rpt.v_contribution_margin GROUP BY month_start, marketplace_code, sku) AS r
            ON r.month_start = c.month_start AND r.marketplace_code = c.marketplace_code AND r.sku = c.sku
        WHERE r.ad_cost IS NULL OR r.ad_cost <> c.spend""")
    assert differing == 0
    scale = scalar(conn, "SELECT MAX(ad_cost * 100 - FLOOR(ad_cost * 100)) FROM rpt.v_contribution_margin")
    assert scale == 0  # whole cents only


def test_bol_november_ad_data_marked_incomplete(conn):
    # The bol.com ad report ends on 27 Nov (built-in error): marked, not filled.
    for view in ("rpt.v_ad_tacos", "rpt.v_ad_efficiency", "rpt.v_contribution_margin", "rpt.v_plan_actual"):
        rows = conn.cursor().execute(
            f"SELECT DISTINCT marketplace_code, month_start FROM {view} WHERE ad_data_complete = 0").fetchall()
        assert [(r.marketplace_code, str(r.month_start)) for r in rows] == [("BOL", "2026-11-01")], view
    for view in ("rpt.v_ad_tacos", "rpt.v_contribution_margin", "rpt.v_plan_actual"):
        until = conn.cursor().execute(
            f"SELECT DISTINCT marketplace_code, ad_data_until FROM {view} ORDER BY marketplace_code").fetchall()
        assert {r.marketplace_code: str(r.ad_data_until) for r in until} == {
            "AMAZON": "2026-11-30", "BOL": "2026-11-27", "OTTO": "2026-11-30"}, view
    rows = conn.cursor().execute(
        "SELECT month_start, ad_data_until FROM rpt.v_kpi_month WHERE ad_data_complete = 0").fetchall()
    assert [(str(r.month_start), str(r.ad_data_until)) for r in rows] == [("2026-11-01", "2026-11-27")]


def test_kpi_month_returns_follow_the_order_month(conn):
    # Refunds and returned units in the overview use the same month rule as the revenue.
    # Expected values straight from core: returns grouped by the month of their order.
    rows = conn.cursor().execute("""
        SELECT k.month_start, k.returned_units, k.refund_net, c.units_returned, c.refund_net AS cm_refund
        FROM rpt.v_kpi_month k
        JOIN (SELECT DATEFROMPARTS(YEAR(o.order_date), MONTH(o.order_date), 1) AS month_start,
                     SUM(r.quantity) AS units_returned, SUM(r.refund_net) AS refund_net
              FROM core.return_line r
              JOIN core.order_line o ON o.order_id = r.order_id AND o.sku = r.sku
              GROUP BY DATEFROMPARTS(YEAR(o.order_date), MONTH(o.order_date), 1)) c
            ON c.month_start = k.month_start""").fetchall()
    assert len(rows) == 12
    assert all(r.returned_units == r.units_returned and r.refund_net == r.cm_refund for r in rows)


def test_overall_margin_ratio(conn):
    ratio = scalar(conn, "SELECT CAST(SUM(contribution_margin) / SUM(revenue_net_after_refunds) "
                         "AS decimal(10, 4)) FROM rpt.v_contribution_margin")
    assert Decimal("0.15") <= ratio <= Decimal("0.25")


def test_overall_tacos(conn):
    tacos = scalar(conn, "SELECT CAST(SUM(spend) / SUM(net_revenue) AS decimal(10, 4)) FROM rpt.v_ad_tacos")
    assert Decimal("0.05") <= tacos <= Decimal("0.09")


def test_return_reason_shares_sum_to_one(conn):
    shares = conn.cursor().execute(
        "SELECT sku, marketplace_code, SUM(share) FROM rpt.v_return_reasons "
        "GROUP BY sku, marketplace_code").fetchall()
    assert shares and all(abs(r[2] - Decimal("1")) < Decimal("0.0001") for r in shares)
