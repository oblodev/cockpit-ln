"""rpt view tests: after loading the data and running the etl, the KPI views show
the built-in insights of the data set.

The tests only read the views - they do not re-calculate any KPI. The SKUs are
stable (fixed seed, generator/config.py):
  BK-BA    = Brotkasten Bambus
  TF-ES-750 = Trinkflasche Edelstahl 750 ml
"""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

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
        "       MIN(CAST(above_target AS int)) AS all_above "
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


def test_recommendations_hit_the_built_in_insights(conn):
    # the three rules find the three insights of the data set (none of them is hard-coded)
    rows = conn.cursor().execute(
        "SELECT [rank], area, month_start, title, [text], metric_value, metric_unit, sku, campaign_name, "
        "marketplace_code FROM rpt.v_recommendations ORDER BY [rank]").fetchall()
    assert [(r.rank, r.area) for r in rows] == [(1, "Deckungsbeitrag"), (2, "Lager"), (3, "Werbung")]
    as_of = scalar(conn, "SELECT MAX(as_of_date) FROM rpt.v_stock_coverage")
    assert all(r.month_start == as_of.replace(day=1) for r in rows)

    margin, stock, ads = rows
    assert (margin.sku, margin.marketplace_code, margin.metric_unit) == ("BK-BA", "BOL", "EUR")
    assert margin.metric_value < 0
    assert margin.title == "Brotkasten Bambus auf bol.com prüfen"
    assert "Negativer Deckungsbeitrag (−" in margin.text and "Retourenquote" in margin.text

    coverage, lead_time, stockout = conn.cursor().execute(
        "SELECT coverage_days, lead_time_days, stockout_date FROM rpt.v_stock_coverage WHERE sku = ?",
        "TF-ES-750").fetchone()
    assert (stock.sku, stock.metric_unit, stock.metric_value) == ("TF-ES-750", "Tage", coverage)
    # coverage below lead time: a normal order cannot prevent the gap any more
    assert coverage < lead_time
    assert stock.title == "Trinkflasche Edelstahl 750 ml sofort bestellen, Expresslieferung prüfen"
    arrival = as_of + dt.timedelta(days=lead_time)  # normal order on the Stichtag
    gap = (arrival - stockout).days
    assert gap > 0
    assert stock.text == (
        f"Reichweite nur noch {coverage:.0f} Tage, Lieferzeit {lead_time} Tage: "
        f"ausverkauft ab {stockout:%d.%m.%Y}. Eine normale Bestellung am Stichtag käme frühestens am "
        f"{arrival:%d.%m.%Y} – rund {gap} Tage ohne Ware, jeder weitere Tag ohne Bestellung verlängert "
        "die Lücke. Sofort bestellen und Expresslieferung prüfen.")
    assert "droht" not in stock.text  # no longer "can still be prevented"

    assert (ads.campaign_name, ads.marketplace_code, ads.metric_unit) == ("Thermobecher Herbst", "AMAZON", "Quote")
    assert ads.metric_value > Decimal("0.25")
    assert ads.title == "Kampagne „Thermobecher Herbst“ auf Amazon drosseln"


def test_kpi_month_totals_match_core(conn):
    # Totals for the overview tiles. Expected values from core (plan, units, returns
    # by order month, ad spend by report month, revenue after refunds by order month);
    # Python only recalculates for control.
    def by_month(sql):
        return {r[0]: r[1] for r in conn.cursor().execute(sql).fetchall()}

    month = "DATEFROMPARTS(YEAR({0}), MONTH({0}), 1)"
    plan_rev = by_month("SELECT month_start, SUM(planned_net_revenue) FROM core.sales_plan GROUP BY month_start")
    plan_cm = by_month("SELECT month_start, SUM(planned_contribution_margin) FROM core.sales_plan GROUP BY month_start")
    sold = by_month(f"SELECT {month.format('order_date')}, SUM(quantity) FROM core.order_line "
                    f"GROUP BY {month.format('order_date')}")
    revenue = by_month(f"SELECT {month.format('order_date')}, SUM(revenue_net) FROM core.order_line "
                       f"GROUP BY {month.format('order_date')}")
    returned = by_month(f"SELECT {month.format('o.order_date')}, SUM(r.quantity) FROM core.return_line r "
                        "JOIN core.order_line o ON o.order_id = r.order_id AND o.sku = r.sku "
                        f"GROUP BY {month.format('o.order_date')}")
    refunds = by_month(f"SELECT {month.format('o.order_date')}, SUM(r.refund_net) FROM core.return_line r "
                       "JOIN core.order_line o ON o.order_id = r.order_id AND o.sku = r.sku "
                       f"GROUP BY {month.format('o.order_date')}")
    spend = by_month(f"SELECT {month.format('report_date')}, SUM(spend) FROM core.ad_daily "
                     f"GROUP BY {month.format('report_date')}")

    def ratio(a, b):
        return (Decimal(a) / Decimal(b)).quantize(Decimal("0.0001"), ROUND_HALF_UP)

    def close(actual, expected):
        return abs(actual - expected) <= Decimal("0.0001")

    rows = conn.cursor().execute("SELECT * FROM rpt.v_kpi_month ORDER BY month_start").fetchall()
    assert len(rows) == 12
    previous_rate = None
    for r in rows:
        m = r.month_start
        net = revenue[m] - refunds.get(m, 0)
        rate = ratio(returned.get(m, 0), sold[m])
        assert r.net_revenue == net, m
        assert (r.planned_revenue, r.planned_cm) == (plan_rev[m], plan_cm[m]), m
        assert close(r.revenue_vs_plan_pct, ratio(net - plan_rev[m], plan_rev[m])), m
        assert close(r.cm_vs_plan_pct, ratio(r.contribution_margin - plan_cm[m], plan_cm[m])), m
        assert close(r.tacos, ratio(spend[m], net)), m
        assert r.units_sold == sold[m] and r.returned_units == returned.get(m, 0), m
        assert r.return_rate == rate, m
        assert r.return_rate_prev_month == previous_rate, m
        if previous_rate is None:
            assert r.return_rate_change_pp is None
        else:
            assert r.return_rate_change_pp == rate - previous_rate, m
        assert close(r.cm_margin, ratio(r.contribution_margin, net)), m
        previous_rate = rate

    november = rows[-1]
    assert str(november.month_start) == "2026-11-01"
    assert Decimal("0.08") <= november.tacos <= Decimal("0.09")
    assert november.cm_vs_plan_pct < Decimal("-0.10")  # Black Friday and the Thermobecher campaign


def _rows(conn, sql: str) -> dict:
    """First columns = key, last column = value."""
    return {tuple(r[:-1]): r[-1] for r in conn.cursor().execute(sql).fetchall()}


def _rate(returned, sold) -> Decimal:
    return (Decimal(returned) / Decimal(sold)).quantize(Decimal("0.0001"), ROUND_HALF_UP)


ORDER_MONTH = "DATEFROMPARTS(YEAR(o.order_date), MONTH(o.order_date), 1)"


def test_contribution_margin_return_rate_per_row(conn):
    # Expected from core: returned / sold units per order month x marketplace x country x SKU.
    key = f"{ORDER_MONTH}, o.marketplace_code, o.country_code, o.sku"
    sold = _rows(conn, f"SELECT {key}, SUM(o.quantity) FROM core.order_line o GROUP BY {key}")
    returned = _rows(conn, f"SELECT {key}, SUM(r.quantity) FROM core.return_line r "
                           f"JOIN core.order_line o ON o.order_id = r.order_id AND o.sku = r.sku GROUP BY {key}")
    view = _rows(conn, "SELECT month_start, marketplace_code, country_code, sku, return_rate "
                       "FROM rpt.v_contribution_margin")
    assert view.keys() == sold.keys()
    assert all(view[k] == _rate(returned.get(k, 0), sold[k]) for k in sold)


def test_return_data_mature_follows_the_return_period(conn):
    # 30-day return period after the end of the order month must have passed at the Stichtag.
    as_of = scalar(conn, "SELECT MAX(snapshot_date) FROM core.inventory_snapshot")

    def mature(month_start) -> bool:
        next_month = (month_start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        return next_month - dt.timedelta(days=1) + dt.timedelta(days=30) <= as_of

    kpi = _rows(conn, "SELECT month_start, return_data_mature FROM rpt.v_kpi_month")
    assert all(v == mature(k[0]) for k, v in kpi.items())
    assert kpi[(dt.date(2026, 11, 1),)] is False and kpi[(dt.date(2026, 10, 1),)] is True
    cm = conn.cursor().execute(
        "SELECT DISTINCT month_start, return_data_mature FROM rpt.v_contribution_margin").fetchall()
    assert all(r.return_data_mature == mature(r.month_start) for r in cm)
    assert len(cm) == 12  # exactly one value per month


def test_contribution_margin_total_matches_core_and_months(conn):
    key = "o.marketplace_code, o.country_code, o.sku"
    revenue = _rows(conn, f"SELECT {key}, SUM(o.revenue_net) FROM core.order_line o GROUP BY {key}")
    sold = _rows(conn, f"SELECT {key}, SUM(o.quantity) FROM core.order_line o GROUP BY {key}")
    returned = _rows(conn, f"SELECT {key}, SUM(r.quantity) FROM core.return_line r "
                           f"JOIN core.order_line o ON o.order_id = r.order_id AND o.sku = r.sku GROUP BY {key}")
    months = {tuple(r[:3]): r for r in conn.cursor().execute(
        "SELECT marketplace_code, country_code, sku, SUM(contribution_margin), SUM(ad_cost), "
        "SUM(revenue_net_after_refunds) FROM rpt.v_contribution_margin "
        "GROUP BY marketplace_code, country_code, sku").fetchall()}
    rows = conn.cursor().execute("SELECT * FROM rpt.v_contribution_margin_total").fetchall()
    assert len(rows) == len(revenue)
    for r in rows:
        k = (r.marketplace_code, r.country_code, r.sku)
        assert r.revenue_net == revenue[k] and r.units_sold == sold[k], k
        assert r.return_rate == _rate(returned.get(k, 0), sold[k]), k
        m = months[k]
        assert (r.contribution_margin, r.ad_cost) == (m[3], m[4]), k
        assert abs(r.contribution_margin_ratio - m[3] / m[5]) <= Decimal("0.0001"), k
        assert r.ad_data_complete == (r.marketplace_code != "BOL"), k  # bol.com November ad data incomplete
    worst = min(rows, key=lambda r: r.contribution_margin)
    assert (worst.sku, worst.marketplace_code) == ("BK-BA", "BOL")


def test_stock_value_at_purchase_prices(conn):
    expected = _rows(conn, """
        SELECT i.sku, CAST(i.quantity_on_hand * p.purchase_price_net AS decimal(18, 2))
        FROM core.inventory_snapshot i JOIN dim.product p ON p.sku = i.sku
        WHERE i.snapshot_date = (SELECT MAX(snapshot_date) FROM core.inventory_snapshot)""")
    view = _rows(conn, "SELECT sku, stock_value_purchase FROM rpt.v_stock_coverage")
    assert view == expected


def test_ad_tacos_has_acos_per_marketplace_and_month(conn):
    month = "DATEFROMPARTS(YEAR(report_date), MONTH(report_date), 1)"
    spend = _rows(conn, f"SELECT {month}, marketplace_code, SUM(spend) FROM core.ad_daily "
                        f"GROUP BY {month}, marketplace_code")
    sales = _rows(conn, f"SELECT {month}, marketplace_code, SUM(ad_sales_net) FROM core.ad_daily "
                        f"GROUP BY {month}, marketplace_code")
    rows = conn.cursor().execute(
        "SELECT month_start, marketplace_code, ad_sales_net, acos FROM rpt.v_ad_tacos").fetchall()
    assert len(rows) == len(spend)
    for r in rows:
        k = (r.month_start, r.marketplace_code)
        assert r.ad_sales_net == sales[k]
        assert r.acos == _rate(spend[k], sales[k]), k


def test_return_rate_per_marketplace_and_total(conn):
    sold = _rows(conn, "SELECT marketplace_code, SUM(quantity) FROM core.order_line GROUP BY marketplace_code")
    returned = _rows(conn, "SELECT marketplace_code, SUM(quantity) FROM core.return_line GROUP BY marketplace_code")
    rows = {r.marketplace_code: r for r in conn.cursor().execute(
        "SELECT * FROM rpt.v_return_rate_marketplace").fetchall()}
    assert set(rows) == {k[0] for k in sold} | {None}
    for (mp,), units in sold.items():
        assert not rows[mp].is_total
        assert rows[mp].return_rate == _rate(returned.get((mp,), 0), units)
    total = rows[None]
    assert total.is_total and total.marketplace_name == "Gesamt"
    assert total.units_sold == sum(sold.values()) and total.units_returned == sum(returned.values())
    assert total.return_rate == _rate(sum(returned.values()), sum(sold.values()))
    assert rows["BOL"].return_rate == max(r.return_rate for r in rows.values())  # bread box on bol.com


def test_return_reasons_total_per_marketplace_and_total(conn):
    per_mp = _rows(conn, "SELECT marketplace_code, reason, SUM(quantity) FROM core.return_line "
                         "GROUP BY marketplace_code, reason")
    total = _rows(conn, "SELECT reason, SUM(quantity) FROM core.return_line GROUP BY reason")
    rows = conn.cursor().execute("SELECT * FROM rpt.v_return_reasons_total").fetchall()
    assert len(rows) == len(per_mp) + len(total)
    for r in rows:
        if r.is_total:
            assert r.marketplace_code is None
            assert r.units_returned == total[(r.reason,)]
            assert r.share == _rate(r.units_returned, sum(total.values()))
        else:
            assert r.units_returned == per_mp[(r.marketplace_code, r.reason)]
            scope = sum(v for k, v in per_mp.items() if k[0] == r.marketplace_code)
            assert r.share == _rate(r.units_returned, scope)


def test_stock_recommendation_without_critical_sku_names_the_last_order_day(conn):
    # No SKU with coverage below lead time (lead times shortened inside a transaction
    # that is rolled back): the recommendation names the last day to order instead.
    tx = get_connection(autocommit=False)
    try:
        cur = tx.cursor()
        cur.execute("UPDATE dim.product SET lead_time_days = 2")
        row = cur.execute("SELECT title, [text], sku FROM rpt.v_recommendations WHERE [rank] = 2").fetchone()
        coverage, stockout, product = cur.execute(
            "SELECT coverage_days, stockout_date, product_name FROM rpt.v_stock_coverage WHERE sku = ?",
            row.sku).fetchone()
        assert row.title == f"{product}: kleinste Reichweite"
        assert row.text == (
            f"Reichweite {coverage:.0f} Tage bei 2 Tagen Lieferzeit, ausverkauft voraussichtlich am "
            f"{stockout:%d.%m.%Y}. Spätestens am {stockout - dt.timedelta(days=2):%d.%m.%Y} nachbestellen.")
    finally:
        tx.rollback()
        tx.close()
