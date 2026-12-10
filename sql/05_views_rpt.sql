/*
    05_views_rpt.sql
    KPI views on dim/core for the API and the dashboard (milestone 2, B5).

    Views only - no tables, no logic outside T-SQL. All views are idempotent
    (CREATE OR ALTER) and read only from dim.* and core.* (or from other rpt views).

    Grain and rules (documented in detail in docs/KENNZAHLEN.md):
    - v_contribution_margin: month x marketplace x delivery country x SKU.
      Everything is attributed to the month of the order: refunds, purchase cost,
      marketplace fees and seller shipping belong to the sale they came from.
      Ad spend is reported per campaign/SKU/marketplace without a country, so it is
      distributed to the delivery countries by their share of the net sales of that
      SKU/marketplace/month.
    - v_stock_coverage: one row per SKU at the latest inventory snapshot date
      (Stichtag, derived from the data, not hard-coded).
    - Ad data freshness: a marketplace's ad report can end before the month ends
      (bol.com in the demo data ends on 27 Nov). The gap is not filled or
      extrapolated; v_contribution_margin, v_plan_actual, v_ad_efficiency,
      v_ad_tacos and v_kpi_month show
      ad_data_until (latest report_date of the marketplace) and
      ad_data_complete (1 = ad data reaches the end of the month).
*/

USE DatenCockpit;
GO

/* ------------------------------------------------------------------ contribution margin */

-- Building blocks of the contribution margin per month, marketplace, delivery
-- country and SKU, with return_rate and return_data_mature (see v_kpi_month).
-- The dashboard draws the waterfall from the single blocks:
-- DB = revenue - purchase cost - marketplace fees - fulfillment/shipping
--      - ad spend - return costs
CREATE OR ALTER VIEW rpt.v_contribution_margin
AS
WITH order_base AS (
    -- One row = one order line, with its business month and the number of lines of
    -- the order (fees and the Otto parcel flat rate are per order and are split
    -- evenly over the lines of that order).
    SELECT o.order_id, o.sku, o.marketplace_code, o.country_code, d.month_start,
           o.quantity, o.revenue_net,
           COUNT(*) OVER (PARTITION BY o.order_id) AS lines_per_order
    FROM core.order_line AS o
    INNER JOIN dim.date AS d ON d.calendar_date = o.order_date
),
refunds AS (
    -- Refunds of an order line, attributed to the month/marketplace/country/SKU of
    -- the sale. Damaged returns are written off at the purchase price.
    SELECT o.order_id, o.sku, o.month_start, o.marketplace_code, o.country_code,
           SUM(r.refund_net) AS refund_net,
           SUM(r.quantity) AS units_returned,
           SUM(r.return_shipping_cost) AS return_shipping_cost,
           SUM(CASE WHEN r.item_condition = 'damaged' THEN r.quantity * p.purchase_price_net ELSE 0 END) AS damaged_write_off
    FROM core.return_line AS r
    INNER JOIN order_base AS o ON o.order_id = r.order_id AND o.sku = r.sku
    INNER JOIN dim.product AS p ON p.sku = r.sku
    GROUP BY o.order_id, o.sku, o.month_start, o.marketplace_code, o.country_code
),
fees AS (
    -- Marketplace fees from the settlements, per order line. Commission and
    -- fulfillment fee keep their sign (a refunded commission reduces the cost).
    SELECT o.order_id, o.sku, o.month_start, o.marketplace_code, o.country_code,
           SUM(CASE WHEN s.amount_type = 'Commission' THEN -s.amount ELSE 0 END) / o.lines_per_order AS marketplace_fee,
           SUM(CASE WHEN s.amount_type = 'FulfillmentFee' THEN -s.amount ELSE 0 END) / o.lines_per_order AS fulfillment_fee
    FROM core.settlement_line AS s
    INNER JOIN order_base AS o ON o.order_id = s.order_id AND o.marketplace_code = s.marketplace_code
    WHERE s.amount_type IN ('Commission', 'FulfillmentFee')
    GROUP BY o.order_id, o.sku, o.month_start, o.marketplace_code, o.country_code, o.lines_per_order
),
seller_shipping AS (
    -- Seller-fulfilled marketplaces (Otto): flat shipping rate per parcel, one
    -- parcel per order, split over the lines of the order by parcel class.
    SELECT o.order_id, o.sku, o.month_start, o.marketplace_code, o.country_code,
           sr.shipping_cost_per_parcel / o.lines_per_order AS seller_shipping_cost
    FROM order_base AS o
    INNER JOIN dim.marketplace AS m ON m.marketplace_code = o.marketplace_code AND m.fulfillment_model = 'seller'
    INNER JOIN dim.product AS p ON p.sku = o.sku
    INNER JOIN dim.shipping_rate AS sr ON sr.marketplace_code = o.marketplace_code AND sr.parcel_class = p.parcel_class
),
line_costs AS (
    -- All cost blocks per order line, then aggregated to the view grain.
    SELECT o.month_start, o.marketplace_code, o.country_code, o.sku,
           SUM(o.revenue_net) AS revenue_net,
           SUM(ISNULL(r.refund_net, 0)) AS refund_net,
           SUM(o.revenue_net - ISNULL(r.refund_net, 0)) AS revenue_net_after_refunds,
           SUM(o.quantity) AS units_sold,
           SUM(ISNULL(r.units_returned, 0)) AS units_returned,
           SUM(o.quantity - ISNULL(r.units_returned, 0)) AS units_kept,
           SUM(p.purchase_price_net * (o.quantity - ISNULL(r.units_returned, 0))) AS purchase_cost,
           SUM(ISNULL(f.marketplace_fee, 0)) AS marketplace_fee,
           SUM(ISNULL(f.fulfillment_fee, 0) + ISNULL(ss.seller_shipping_cost, 0)) AS fulfillment_shipping_cost,
           SUM(ISNULL(r.return_shipping_cost, 0) + ISNULL(r.damaged_write_off, 0)) AS return_cost
    FROM order_base AS o
    INNER JOIN dim.product AS p ON p.sku = o.sku
    LEFT JOIN refunds AS r ON r.order_id = o.order_id AND r.sku = o.sku
    LEFT JOIN fees AS f ON f.order_id = o.order_id AND f.sku = o.sku
    LEFT JOIN seller_shipping AS ss ON ss.order_id = o.order_id AND ss.sku = o.sku
    GROUP BY o.month_start, o.marketplace_code, o.country_code, o.sku
),
ad_status AS (
    -- Freshness of the ad report per marketplace (see header).
    SELECT marketplace_code, MAX(report_date) AS ad_data_until
    FROM core.ad_daily
    GROUP BY marketplace_code
),
ad_spend AS (
    -- Ad spend per month, marketplace and SKU (the report has no delivery country).
    SELECT d.month_start, a.marketplace_code, a.sku, CAST(SUM(a.spend) AS decimal(18, 2)) AS ad_spend
    FROM core.ad_daily AS a
    INNER JOIN dim.date AS d ON d.calendar_date = a.report_date
    GROUP BY d.month_start, a.marketplace_code, a.sku
),
with_ad_share AS (
    SELECT lc.*,
           SUM(lc.revenue_net) OVER (PARTITION BY lc.month_start, lc.marketplace_code, lc.sku) AS revenue_for_ad_key
    FROM line_costs AS lc
),
with_ad_rounded AS (
    -- Share of the ad spend, rounded to the cent. The country with the largest revenue
    -- (tie: country code) is rank 1 and later takes the rounding remainder.
    SELECT was.*, ad.ad_spend,
           CAST(ROUND(ad.ad_spend * was.revenue_net / NULLIF(was.revenue_for_ad_key, 0), 2) AS decimal(18, 2)) AS ad_cost_rounded,
           ROW_NUMBER() OVER (PARTITION BY was.month_start, was.marketplace_code, was.sku
                              ORDER BY was.revenue_net DESC, was.country_code) AS ad_rank
    FROM with_ad_share AS was
    LEFT JOIN ad_spend AS ad
        ON ad.month_start = was.month_start AND ad.marketplace_code = was.marketplace_code AND ad.sku = was.sku
),
with_ad_cost AS (
    -- Rounding remainder (a few cents at most) added to rank 1, so the distributed
    -- ad cost adds up exactly to core.ad_daily for every month/marketplace/SKU.
    SELECT war.month_start, war.marketplace_code, war.country_code, war.sku,
           war.revenue_net, war.refund_net, war.revenue_net_after_refunds,
           war.units_sold, war.units_returned, war.units_kept,
           war.purchase_cost, war.marketplace_fee, war.fulfillment_shipping_cost,
           CAST(ISNULL(war.ad_cost_rounded
                       + CASE WHEN war.ad_rank = 1
                              THEN war.ad_spend - SUM(war.ad_cost_rounded) OVER (PARTITION BY war.month_start,
                                                                                     war.marketplace_code, war.sku)
                              ELSE 0 END, 0) AS decimal(18, 2)) AS ad_cost,
           war.return_cost
    FROM with_ad_rounded AS war
)
SELECT w.month_start, w.marketplace_code, w.country_code, w.sku, p.product_name,
       w.revenue_net, w.refund_net, w.revenue_net_after_refunds,
       w.units_sold, w.units_returned, w.units_kept,
       w.purchase_cost, w.marketplace_fee, w.fulfillment_shipping_cost, w.ad_cost, w.return_cost,
       w.revenue_net_after_refunds - w.purchase_cost - w.marketplace_fee
           - w.fulfillment_shipping_cost - w.ad_cost - w.return_cost AS contribution_margin,
       CASE WHEN w.revenue_net_after_refunds <> 0
            THEN (w.revenue_net_after_refunds - w.purchase_cost - w.marketplace_fee
                  - w.fulfillment_shipping_cost - w.ad_cost - w.return_cost) / w.revenue_net_after_refunds
       END AS contribution_margin_ratio,
       -- returned / sold units of the orders of this row (order month)
       CAST(CAST(w.units_returned AS decimal(18, 4)) / NULLIF(w.units_sold, 0) AS decimal(10, 4)) AS return_rate,
       -- 0: the return period (30 days) after the end of the order month has not passed
       -- at the Stichtag yet -> returns still missing, return rate too low
       CAST(CASE WHEN DATEADD(DAY, 30, EOMONTH(w.month_start)) <= sd.as_of_date THEN 1 ELSE 0 END AS bit)
           AS return_data_mature,
       st.ad_data_until,
       -- 0: ad data of the marketplace ends before the month ends -> ad_cost too low, margin too high
       CAST(CASE WHEN st.ad_data_until >= EOMONTH(w.month_start) THEN 1 ELSE 0 END AS bit) AS ad_data_complete
FROM with_ad_cost AS w
INNER JOIN dim.product AS p ON p.sku = w.sku
LEFT JOIN ad_status AS st ON st.marketplace_code = w.marketplace_code
CROSS JOIN (SELECT MAX(snapshot_date) AS as_of_date FROM core.inventory_snapshot) AS sd;  -- Stichtag
GO

-- Same building blocks over the whole period per marketplace, delivery country and
-- SKU (dashboard filter "Gesamtzeitraum"). Additive columns are summed from
-- v_contribution_margin, the ratios are recalculated from the sums. Column names as
-- in v_contribution_margin. ad_data_complete = 0 if the ad data of the marketplace
-- is incomplete in any month of the period.
CREATE OR ALTER VIEW rpt.v_contribution_margin_total
AS
WITH totals AS (
    SELECT marketplace_code, country_code, sku, product_name,
           MIN(month_start) AS period_start, EOMONTH(MAX(month_start)) AS period_end,
           SUM(revenue_net) AS revenue_net, SUM(refund_net) AS refund_net,
           SUM(revenue_net_after_refunds) AS revenue_net_after_refunds,
           SUM(units_sold) AS units_sold, SUM(units_returned) AS units_returned, SUM(units_kept) AS units_kept,
           SUM(purchase_cost) AS purchase_cost, SUM(marketplace_fee) AS marketplace_fee,
           SUM(fulfillment_shipping_cost) AS fulfillment_shipping_cost, SUM(ad_cost) AS ad_cost,
           SUM(return_cost) AS return_cost, SUM(contribution_margin) AS contribution_margin,
           MAX(ad_data_until) AS ad_data_until,
           CAST(MIN(CAST(ad_data_complete AS int)) AS bit) AS ad_data_complete
    FROM rpt.v_contribution_margin
    GROUP BY marketplace_code, country_code, sku, product_name
)
SELECT marketplace_code, country_code, sku, product_name, period_start, period_end,
       revenue_net, refund_net, revenue_net_after_refunds,
       units_sold, units_returned, units_kept,
       purchase_cost, marketplace_fee, fulfillment_shipping_cost, ad_cost, return_cost,
       contribution_margin,
       CAST(contribution_margin / NULLIF(revenue_net_after_refunds, 0) AS decimal(10, 4)) AS contribution_margin_ratio,
       CAST(CAST(units_returned AS decimal(18, 4)) / NULLIF(units_sold, 0) AS decimal(10, 4)) AS return_rate,
       ad_data_until, ad_data_complete
FROM totals;
GO

/* ------------------------------------------------------------------ stock coverage */

-- One row = one SKU at the Stichtag (latest snapshot day in the data).
-- Coverage = stock / average daily sales of the last 30 days.
-- stock_value_purchase = stock x net purchase price (stock value at purchase prices).
CREATE OR ALTER VIEW rpt.v_stock_coverage
AS
WITH latest AS (
    SELECT MAX(snapshot_date) AS as_of_date FROM core.inventory_snapshot
),
stock AS (
    SELECT i.sku, l.as_of_date, i.quantity_on_hand
    FROM core.inventory_snapshot AS i
    CROSS JOIN latest AS l
    WHERE i.snapshot_date = l.as_of_date
),
sold AS (
    -- Units sold per SKU in the 30 days ending at the Stichtag (all marketplaces:
    -- there is only one warehouse).
    SELECT o.sku, SUM(o.quantity) AS units_sold
    FROM core.order_line AS o
    CROSS JOIN latest AS l
    WHERE o.order_date > DATEADD(DAY, -30, l.as_of_date) AND o.order_date <= l.as_of_date
    GROUP BY o.sku
),
coverage AS (
    -- Average daily sales of the last 30 days (window includes the Stichtag) and the
    -- resulting coverage in days. A SKU without sales gets NULL coverage (the stock never runs out).
    SELECT st.sku, st.as_of_date, st.quantity_on_hand,
           CAST(ISNULL(so.units_sold, 0) / 30.0 AS decimal(18, 2)) AS avg_daily_sales,
           CAST(st.quantity_on_hand / NULLIF(ISNULL(so.units_sold, 0) / 30.0, 0) AS decimal(10, 1)) AS coverage_days
    FROM stock AS st
    LEFT JOIN sold AS so ON so.sku = st.sku
)
SELECT c.sku, p.product_name, c.as_of_date, c.quantity_on_hand,
       CAST(c.quantity_on_hand * p.purchase_price_net AS decimal(18, 2)) AS stock_value_purchase,
       c.avg_daily_sales, c.coverage_days, p.lead_time_days,
       CASE WHEN c.coverage_days IS NULL THEN NULL
            ELSE DATEADD(DAY, CAST(FLOOR(c.coverage_days) AS int), c.as_of_date)
       END AS stockout_date,
       CASE WHEN c.coverage_days IS NULL AND c.quantity_on_hand > 0 THEN N'überbestand'  -- stock, but no sales
            WHEN c.coverage_days IS NULL THEN N'unbekannt'                                -- no stock, no sales
            WHEN c.coverage_days < p.lead_time_days THEN N'kritisch'
            WHEN c.coverage_days < 30 THEN N'warnung'
            WHEN c.coverage_days > 180 THEN N'überbestand'
            ELSE N'ok'
       END AS status
FROM coverage AS c
INNER JOIN dim.product AS p ON p.sku = c.sku;
GO

/* ------------------------------------------------------------------ advertising */

-- One row = one campaign on one marketplace in one month.
-- ACoS = spend / net ad sales; target 25 %.
-- ad_data_until / ad_data_complete: freshness of the marketplace's ad report (see header).
CREATE OR ALTER VIEW rpt.v_ad_efficiency
AS
WITH ad_status AS (
    SELECT marketplace_code, MAX(report_date) AS ad_data_until
    FROM core.ad_daily
    GROUP BY marketplace_code
),
campaign_month AS (
    SELECT d.month_start, a.marketplace_code, a.campaign_name,
           SUM(a.spend) AS spend, SUM(a.ad_sales_net) AS ad_sales_net,
           SUM(a.clicks) AS clicks, SUM(a.impressions) AS impressions
    FROM core.ad_daily AS a
    INNER JOIN dim.date AS d ON d.calendar_date = a.report_date
    GROUP BY d.month_start, a.marketplace_code, a.campaign_name
)
SELECT cm.month_start, cm.marketplace_code, cm.campaign_name,
       cm.spend, cm.ad_sales_net, cm.clicks, cm.impressions,
       CAST(CAST(cm.clicks AS decimal(18, 2)) / NULLIF(cm.impressions, 0) AS decimal(10, 4)) AS ctr,
       CAST(cm.spend / NULLIF(cm.ad_sales_net, 0) AS decimal(10, 4)) AS acos,
       CAST(0.25 AS decimal(5, 4)) AS target_acos,
       CAST(CASE WHEN cm.ad_sales_net = 0 THEN NULL
                 WHEN cm.spend / cm.ad_sales_net > 0.25 THEN 1
                 ELSE 0
            END AS bit) AS above_target,  -- flag as bit: true/false in the data contract
       st.ad_data_until,
       CAST(CASE WHEN st.ad_data_until >= EOMONTH(cm.month_start) THEN 1 ELSE 0 END AS bit) AS ad_data_complete
FROM campaign_month AS cm
INNER JOIN ad_status AS st ON st.marketplace_code = cm.marketplace_code;
GO

-- TACoS = ad spend / total net revenue (after refunds) per month and marketplace;
-- ACoS = ad spend / net ad sales of all campaigns of the marketplace.
-- If the ad report of the marketplace ends before the month ends (ad_data_complete = 0),
-- spend and TACoS of that month are too low; the gap is shown, not filled.
CREATE OR ALTER VIEW rpt.v_ad_tacos
AS
WITH ad_status AS (
    SELECT marketplace_code, MAX(report_date) AS ad_data_until
    FROM core.ad_daily
    GROUP BY marketplace_code
),
spend AS (
    SELECT d.month_start, a.marketplace_code, SUM(a.spend) AS spend, SUM(a.ad_sales_net) AS ad_sales_net
    FROM core.ad_daily AS a
    INNER JOIN dim.date AS d ON d.calendar_date = a.report_date
    GROUP BY d.month_start, a.marketplace_code
),
revenue AS (
    SELECT month_start, marketplace_code, SUM(revenue_net_after_refunds) AS net_revenue
    FROM rpt.v_contribution_margin
    GROUP BY month_start, marketplace_code
)
SELECT s.month_start, s.marketplace_code, s.spend, s.ad_sales_net, r.net_revenue,
       CAST(s.spend / NULLIF(s.ad_sales_net, 0) AS decimal(10, 4)) AS acos,
       CAST(s.spend / NULLIF(r.net_revenue, 0) AS decimal(10, 4)) AS tacos,
       st.ad_data_until,
       CAST(CASE WHEN st.ad_data_until >= EOMONTH(s.month_start) THEN 1 ELSE 0 END AS bit) AS ad_data_complete
FROM spend AS s
INNER JOIN ad_status AS st ON st.marketplace_code = s.marketplace_code
LEFT JOIN revenue AS r ON r.month_start = s.month_start AND r.marketplace_code = s.marketplace_code;
GO

/* ------------------------------------------------------------------ returns */

-- One row = one SKU on one marketplace: sold units, returned units, return rate
-- and the most frequent return reason.
CREATE OR ALTER VIEW rpt.v_return_rate
AS
WITH sold AS (
    SELECT sku, marketplace_code, SUM(quantity) AS units_sold
    FROM core.order_line
    GROUP BY sku, marketplace_code
),
returned AS (
    SELECT sku, marketplace_code, SUM(quantity) AS units_returned
    FROM core.return_line
    GROUP BY sku, marketplace_code
),
top_reason AS (
    SELECT sku, marketplace_code, reason,
           ROW_NUMBER() OVER (PARTITION BY sku, marketplace_code
                              ORDER BY SUM(quantity) DESC, reason) AS rn
    FROM core.return_line
    GROUP BY sku, marketplace_code, reason
)
SELECT s.sku, s.marketplace_code, s.units_sold,
       ISNULL(r.units_returned, 0) AS units_returned,
       CAST(ISNULL(r.units_returned, 0) AS decimal(18, 2)) / NULLIF(s.units_sold, 0) AS return_rate,
       t.reason AS top_reason
FROM sold AS s
LEFT JOIN returned AS r ON r.sku = s.sku AND r.marketplace_code = s.marketplace_code
LEFT JOIN top_reason AS t ON t.sku = s.sku AND t.marketplace_code = s.marketplace_code AND t.rn = 1;
GO

-- One row = one return reason of one SKU on one marketplace: units and share of
-- all returned units of that SKU/marketplace.
CREATE OR ALTER VIEW rpt.v_return_reasons
AS
WITH per_reason AS (
    SELECT sku, marketplace_code, reason, SUM(quantity) AS units_returned
    FROM core.return_line
    GROUP BY sku, marketplace_code, reason
)
SELECT pr.sku, pr.marketplace_code, pr.reason, pr.units_returned,
       CAST(pr.units_returned AS decimal(18, 2))
           / NULLIF(SUM(pr.units_returned) OVER (PARTITION BY pr.sku, pr.marketplace_code), 0) AS share
FROM per_reason AS pr;
GO

-- Return rate per marketplace and in total over the whole period (same rule as
-- v_return_rate: returned / sold units). The total row has marketplace_code NULL
-- and is_total = 1.
CREATE OR ALTER VIEW rpt.v_return_rate_marketplace
AS
WITH per_marketplace AS (
    SELECT s.marketplace_code, s.units_sold, ISNULL(r.units_returned, 0) AS units_returned
    FROM (SELECT marketplace_code, SUM(quantity) AS units_sold
          FROM core.order_line GROUP BY marketplace_code) AS s
    LEFT JOIN (SELECT marketplace_code, SUM(quantity) AS units_returned
               FROM core.return_line GROUP BY marketplace_code) AS r
        ON r.marketplace_code = s.marketplace_code
),
with_total AS (
    SELECT marketplace_code, CAST(0 AS bit) AS is_total, units_sold, units_returned
    FROM per_marketplace
    UNION ALL
    SELECT NULL, CAST(1 AS bit), SUM(units_sold), SUM(units_returned)
    FROM per_marketplace
)
SELECT w.marketplace_code, ISNULL(m.marketplace_name, N'Gesamt') AS marketplace_name, w.is_total,
       w.units_sold, w.units_returned,
       CAST(CAST(w.units_returned AS decimal(18, 4)) / NULLIF(w.units_sold, 0) AS decimal(10, 4)) AS return_rate
FROM with_total AS w
LEFT JOIN dim.marketplace AS m ON m.marketplace_code = w.marketplace_code;
GO

-- Return reasons over the whole period per marketplace and in total (all SKUs):
-- returned units per reason and their share of all returned units of the scope.
-- The total rows have marketplace_code NULL and is_total = 1.
CREATE OR ALTER VIEW rpt.v_return_reasons_total
AS
WITH per_reason AS (
    SELECT marketplace_code, CAST(0 AS bit) AS is_total, reason, SUM(quantity) AS units_returned
    FROM core.return_line
    GROUP BY marketplace_code, reason
    UNION ALL
    SELECT NULL, CAST(1 AS bit), reason, SUM(quantity)
    FROM core.return_line
    GROUP BY reason
)
SELECT marketplace_code, is_total, reason, units_returned,
       CAST(CAST(units_returned AS decimal(18, 4))
            / NULLIF(SUM(units_returned) OVER (PARTITION BY marketplace_code, is_total), 0) AS decimal(10, 4)) AS share
FROM per_reason;
GO

/* ------------------------------------------------------------------ plan vs. actual */

-- One row = one month and marketplace: actual net revenue and actual contribution
-- margin (both from rpt.v_contribution_margin, so the views stay consistent)
-- against the plan (core.sales_plan). ad_data_until / ad_data_complete come from
-- rpt.v_contribution_margin (same value for all rows of one month and marketplace).
CREATE OR ALTER VIEW rpt.v_plan_actual
AS
WITH actual AS (
    SELECT month_start, marketplace_code,
           SUM(revenue_net_after_refunds) AS actual_net_revenue,
           SUM(contribution_margin) AS actual_contribution_margin,
           MAX(ad_data_until) AS ad_data_until,
           CAST(MIN(CAST(ad_data_complete AS int)) AS bit) AS ad_data_complete
    FROM rpt.v_contribution_margin
    GROUP BY month_start, marketplace_code
)
SELECT COALESCE(a.month_start, sp.month_start) AS month_start,
       COALESCE(a.marketplace_code, sp.marketplace_code) AS marketplace_code,
       a.actual_net_revenue, sp.planned_net_revenue,
       CAST((a.actual_net_revenue - sp.planned_net_revenue) / NULLIF(sp.planned_net_revenue, 0) AS decimal(10, 4)) AS revenue_deviation,
       a.actual_contribution_margin, sp.planned_contribution_margin,
       CAST((a.actual_contribution_margin - sp.planned_contribution_margin)
            / NULLIF(sp.planned_contribution_margin, 0) AS decimal(10, 4)) AS margin_deviation,
       a.ad_data_until, a.ad_data_complete
FROM actual AS a
FULL OUTER JOIN core.sales_plan AS sp
    ON sp.month_start = a.month_start AND sp.marketplace_code = a.marketplace_code;
GO

/* ------------------------------------------------------------------ monthly overview */

-- One row = one month (all marketplaces): revenue, contribution margin, ad spend
-- and returns as an overview for the dashboard start page.
-- All revenue and return columns follow one rule: the month of the order
-- (all summed from rpt.v_contribution_margin). Ad spend: month of the ad report.
-- ad_data_until = the earliest ad data state of all marketplaces; ad_data_complete = 1
-- only if the ad data of every marketplace reaches the end of the month.
-- Totals for the KPI tiles (all ratios as fraction, 0.042 = 4.2 %):
-- plan of all marketplaces and deviation (actual - plan) / plan, TACoS = ad spend /
-- net revenue, return rate = returned / sold units (order month), its change to the
-- previous month in percentage points as fraction (0.019 = 1.9 pp), DB margin = DB /
-- net revenue. Without a previous month the previous rate and the change are NULL.
-- return_data_mature = 0: the order month ended less than the return period (30 days)
-- before the Stichtag (latest inventory day) - returns are still missing, so the return
-- rate and its change to the previous month are not comparable yet.
CREATE OR ALTER VIEW rpt.v_kpi_month
AS
WITH actual AS (
    SELECT month_start,
           SUM(revenue_net_after_refunds) AS net_revenue,
           SUM(contribution_margin) AS contribution_margin,
           SUM(units_sold) AS units_sold,
           SUM(units_returned) AS returned_units,
           SUM(refund_net) AS refund_net,
           SUM(return_cost) AS return_cost
    FROM rpt.v_contribution_margin
    GROUP BY month_start
),
ad AS (
    SELECT d.month_start, SUM(a.spend) AS ad_spend
    FROM core.ad_daily AS a
    INNER JOIN dim.date AS d ON d.calendar_date = a.report_date
    GROUP BY d.month_start
),
ad_status AS (
    SELECT MIN(mp.ad_data_until) AS ad_data_until
    FROM (SELECT marketplace_code, MAX(report_date) AS ad_data_until
          FROM core.ad_daily
          GROUP BY marketplace_code) AS mp
),
[plan] AS (
    SELECT month_start, SUM(planned_net_revenue) AS planned_revenue,
           SUM(planned_contribution_margin) AS planned_cm
    FROM core.sales_plan
    GROUP BY month_start
),
with_rates AS (
    SELECT a.*,
           CAST(CAST(a.returned_units AS decimal(18, 4)) / NULLIF(a.units_sold, 0) AS decimal(10, 4)) AS return_rate
    FROM actual AS a
),
with_previous AS (
    SELECT r.*,
           CASE WHEN LAG(r.month_start) OVER (ORDER BY r.month_start) = DATEADD(MONTH, -1, r.month_start)
                THEN LAG(r.return_rate) OVER (ORDER BY r.month_start) END AS return_rate_prev_month
    FROM with_rates AS r
)
SELECT a.month_start, a.net_revenue, a.contribution_margin, ad.ad_spend,
       a.returned_units, a.refund_net, a.return_cost,
       st.ad_data_until,
       CAST(CASE WHEN st.ad_data_until >= EOMONTH(a.month_start) THEN 1 ELSE 0 END AS bit) AS ad_data_complete,
       p.planned_revenue,
       CAST((a.net_revenue - p.planned_revenue) / NULLIF(p.planned_revenue, 0) AS decimal(10, 4)) AS revenue_vs_plan_pct,
       p.planned_cm,
       CAST((a.contribution_margin - p.planned_cm) / NULLIF(p.planned_cm, 0) AS decimal(10, 4)) AS cm_vs_plan_pct,
       CAST(ad.ad_spend / NULLIF(a.net_revenue, 0) AS decimal(10, 4)) AS tacos,
       a.units_sold, a.return_rate, a.return_rate_prev_month,
       CAST(a.return_rate - a.return_rate_prev_month AS decimal(10, 4)) AS return_rate_change_pp,
       CAST(a.contribution_margin / NULLIF(a.net_revenue, 0) AS decimal(10, 4)) AS cm_margin,
       CAST(CASE WHEN DATEADD(DAY, 30, EOMONTH(a.month_start)) <= sd.as_of_date THEN 1 ELSE 0 END AS bit)
           AS return_data_mature
FROM with_previous AS a
CROSS JOIN ad_status AS st
CROSS JOIN (SELECT MAX(snapshot_date) AS as_of_date FROM core.inventory_snapshot) AS sd  -- Stichtag
LEFT JOIN ad ON ad.month_start = a.month_start
LEFT JOIN [plan] AS p ON p.month_start = a.month_start;
GO

/* ------------------------------------------------------------------ recommendations */

-- Exactly three management recommendations for the month of the Stichtag (latest
-- inventory snapshot day), one per area. The rules pick the rows from the other
-- rpt views - no SKU, campaign or month is hard-coded (rules: docs/KENNZAHLEN.md):
-- 1 Deckungsbeitrag: SKU x marketplace with the lowest contribution margin of the
--   last 3 months (Stichtag month and the two before), with its return rate.
-- 2 Lager: the most critical SKU - coverage below lead time first, then the
--   smallest coverage - with its stock-out date. Critical (coverage < lead time):
--   a normal order on the Stichtag arrives only at Stichtag + lead time, after the
--   stock-out, so the text names the arrival date and the gap in days (arrival -
--   stock-out) and asks to order at once and check express delivery. Otherwise it
--   names the last order day (stock-out - lead time).
-- 3 Werbung: the campaign with the highest ACoS above target in the Stichtag month.
-- Each area falls back to its weakest row if no row breaks the rule, so there are
-- always three rows; title and text then say so.
CREATE OR ALTER VIEW rpt.v_recommendations
AS
WITH stichtag AS (
    SELECT MAX(as_of_date) AS as_of_date,
           DATEFROMPARTS(YEAR(MAX(as_of_date)), MONTH(MAX(as_of_date)), 1) AS month_start
    FROM rpt.v_stock_coverage
),
margin AS (
    SELECT cm.sku, cm.product_name, cm.marketplace_code,
           SUM(cm.contribution_margin) AS contribution_margin,
           CAST(SUM(cm.units_returned) * 1.0 / NULLIF(SUM(cm.units_sold), 0) AS decimal(10, 4)) AS return_rate,
           ROW_NUMBER() OVER (ORDER BY SUM(cm.contribution_margin), cm.sku, cm.marketplace_code) AS rn
    FROM rpt.v_contribution_margin AS cm
    CROSS JOIN stichtag AS s
    WHERE cm.month_start BETWEEN DATEADD(MONTH, -2, s.month_start) AND s.month_start
    GROUP BY cm.sku, cm.product_name, cm.marketplace_code
),
stock AS (
    SELECT sc.sku, sc.product_name, sc.coverage_days, sc.lead_time_days, sc.stockout_date,
           DATEADD(DAY, sc.lead_time_days, sc.as_of_date) AS earliest_arrival,
           DATEDIFF(DAY, sc.stockout_date, DATEADD(DAY, sc.lead_time_days, sc.as_of_date)) AS gap_days,
           DATEADD(DAY, -sc.lead_time_days, sc.stockout_date) AS last_order_date,
           CASE WHEN sc.coverage_days < sc.lead_time_days THEN 1 ELSE 0 END AS is_critical,
           ROW_NUMBER() OVER (ORDER BY CASE WHEN sc.coverage_days < sc.lead_time_days THEN 0
                                            WHEN sc.coverage_days IS NOT NULL THEN 1 ELSE 2 END,
                                       sc.coverage_days, sc.sku) AS rn
    FROM rpt.v_stock_coverage AS sc
),
ads AS (
    SELECT ae.campaign_name, ae.marketplace_code, ae.acos, ae.target_acos, ae.above_target,
           ae.ad_data_until, ae.ad_data_complete,
           ROW_NUMBER() OVER (ORDER BY ISNULL(ae.above_target, 0) DESC, ae.acos DESC,
                                       ae.campaign_name, ae.marketplace_code) AS rn
    FROM rpt.v_ad_efficiency AS ae
    CROSS JOIN stichtag AS s
    WHERE ae.month_start = s.month_start AND ae.acos IS NOT NULL
)
SELECT 1 AS [rank], N'Deckungsbeitrag' AS area, s.month_start,
       CASE WHEN m.contribution_margin < 0
            THEN CONCAT(m.product_name, N' auf ', mp.marketplace_name, N' prüfen')
            ELSE CONCAT(m.product_name, N' auf ', mp.marketplace_name, N': schwächster Deckungsbeitrag')
       END AS title,
       CASE WHEN m.contribution_margin < 0
            THEN CONCAT(N'Negativer Deckungsbeitrag (', FORMAT(m.contribution_margin, N'#,##0 €;−#,##0 €', 'de-DE'),
                        N') in den letzten 3 Monaten bei ', FORMAT(m.return_rate, N'0 %', 'de-DE'),
                        N' Retourenquote. Preis anheben oder Listung pausieren.')
            ELSE CONCAT(N'Niedrigster Deckungsbeitrag der letzten 3 Monate (',
                        FORMAT(m.contribution_margin, N'#,##0 €;−#,##0 €', 'de-DE'), N') bei ',
                        FORMAT(m.return_rate, N'0 %', 'de-DE'), N' Retourenquote. Preis und Kosten prüfen.')
       END AS [text],
       CAST(m.contribution_margin AS decimal(18, 4)) AS metric_value, N'EUR' AS metric_unit,
       m.sku, CAST(NULL AS nvarchar(200)) AS campaign_name, m.marketplace_code
FROM margin AS m
CROSS JOIN stichtag AS s
INNER JOIN dim.marketplace AS mp ON mp.marketplace_code = m.marketplace_code
WHERE m.rn = 1
UNION ALL
SELECT 2, N'Lager', s.month_start,
       CASE WHEN st.is_critical = 1 THEN CONCAT(st.product_name, N' sofort bestellen, Expresslieferung prüfen')
            ELSE CONCAT(st.product_name, N': kleinste Reichweite') END,
       CASE WHEN st.is_critical = 1
            THEN CONCAT(N'Reichweite nur noch ', FORMAT(st.coverage_days, N'0', 'de-DE'), N' Tage, Lieferzeit ',
                        st.lead_time_days, N' Tage: ausverkauft ab ', FORMAT(st.stockout_date, 'dd.MM.yyyy'),
                        N'. Eine normale Bestellung am Stichtag käme frühestens am ',
                        FORMAT(st.earliest_arrival, 'dd.MM.yyyy'), N' – rund ', st.gap_days,
                        CASE WHEN st.gap_days = 1 THEN N' Tag' ELSE N' Tage' END,
                        N' ohne Ware, jeder weitere Tag ohne Bestellung verlängert die Lücke. ',
                        N'Sofort bestellen und Expresslieferung prüfen.')
            ELSE CONCAT(N'Reichweite ', FORMAT(st.coverage_days, N'0', 'de-DE'), N' Tage bei ', st.lead_time_days,
                        N' Tagen Lieferzeit, ausverkauft voraussichtlich am ',
                        FORMAT(st.stockout_date, 'dd.MM.yyyy'), N'. Spätestens am ',
                        FORMAT(st.last_order_date, 'dd.MM.yyyy'), N' nachbestellen.')
       END,
       CAST(st.coverage_days AS decimal(18, 4)), N'Tage',
       st.sku, NULL, NULL
FROM stock AS st
CROSS JOIN stichtag AS s
WHERE st.rn = 1
UNION ALL
SELECT 3, N'Werbung', s.month_start,
       CASE WHEN a.above_target = 1
            THEN CONCAT(N'Kampagne „', a.campaign_name, N'“ auf ', mp.marketplace_name, N' drosseln')
            ELSE CONCAT(N'Kampagne „', a.campaign_name, N'“ auf ', mp.marketplace_name, N' im Blick behalten') END,
       CONCAT(N'ACoS ', FORMAT(a.acos, N'0 %', 'de-DE'), N' bei Ziel ', FORMAT(a.target_acos, N'0 %', 'de-DE'),
              CASE WHEN a.ad_data_complete = 0
                   THEN CONCAT(N' (Werbedaten nur bis ', FORMAT(a.ad_data_until, 'dd.MM.yyyy'), N')') ELSE N'' END,
              CASE WHEN a.above_target = 1 THEN N'. Budget kürzen und Keywords prüfen.'
                   ELSE N'. Alle Kampagnen liegen im Ziel, dies ist die teuerste.' END),
       CAST(a.acos AS decimal(18, 4)), N'Quote',
       NULL, a.campaign_name, a.marketplace_code
FROM ads AS a
CROSS JOIN stichtag AS s
INNER JOIN dim.marketplace AS mp ON mp.marketplace_code = a.marketplace_code
WHERE a.rn = 1;
GO
