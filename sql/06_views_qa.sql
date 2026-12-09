/*
    06_views_qa.sql
    Data quality checks as views in the schema qa (milestone 3, C1).

    Seven checks, each in its own detail view that returns ONLY the conspicuous
    rows (one status column per row: 'gelb' / 'rot'). qa.v_check_summary rolls
    them up into one row per check ('gruen' if the detail view is empty).

    Layer rules (M2 spec): cross checks (revenue, payout, stock movement) run on
    the cleaned data in core - the raw errors (duplicates, outlier price) must not
    show up there twice. Source checks (duplicates, snapshot gaps, price outliers)
    run on the raw data in stg. The freshness check runs per source, ads even per
    marketplace, directly on the business tables - etl.load_log.data_until is not
    precise enough for that (finding of the B4 review).

    The reference date of the freshness check is the Stichtag of the data (the
    last day of the daily sources), not the current time - otherwise the demo
    would turn red after one day.
*/

USE DatenCockpit;
GO

/* ------------------------------------------------------------------ revenue reconciliation */

-- Marketplace net revenue per month and marketplace vs. accounting.
-- Same rule as accounting: sales by order month minus refunds by return month.
-- Only rows above the tolerance are returned: gelb above 0.5 %, rot above 1 %.
CREATE OR ALTER VIEW qa.v_revenue_reconciliation
AS
WITH sales AS (
    SELECT d.month_start, o.marketplace_code, SUM(o.revenue_net) AS revenue_net
    FROM core.order_line AS o
    INNER JOIN dim.date AS d ON d.calendar_date = o.order_date
    GROUP BY d.month_start, o.marketplace_code
),
refunds AS (
    SELECT d.month_start, r.marketplace_code, SUM(r.refund_net) AS refund_net
    FROM core.return_line AS r
    INNER JOIN dim.date AS d ON d.calendar_date = r.return_date
    GROUP BY d.month_start, r.marketplace_code
),
actual AS (
    SELECT COALESCE(s.month_start, f.month_start) AS month_start,
           COALESCE(s.marketplace_code, f.marketplace_code) AS marketplace_code,
           ISNULL(s.revenue_net, 0) - ISNULL(f.refund_net, 0) AS marketplace_net_revenue
    FROM sales AS s
    FULL OUTER JOIN refunds AS f
        ON f.month_start = s.month_start AND f.marketplace_code = s.marketplace_code
),
compared AS (
    SELECT a.month_start, a.marketplace_code, a.marketplace_net_revenue,
           acc.net_revenue AS accounting_net_revenue,
           a.marketplace_net_revenue - acc.net_revenue AS difference_amount,
           CAST((a.marketplace_net_revenue - acc.net_revenue) / NULLIF(acc.net_revenue, 0) AS decimal(10, 4)) AS deviation
    FROM actual AS a
    FULL OUTER JOIN core.accounting_revenue AS acc
        ON acc.month_start = a.month_start AND acc.marketplace_code = a.marketplace_code
)
SELECT month_start, marketplace_code, marketplace_net_revenue, accounting_net_revenue,
       difference_amount, deviation,
       CASE WHEN deviation IS NULL OR ABS(deviation) > 0.01 THEN 'rot' ELSE 'gelb' END AS status
FROM compared
WHERE deviation IS NULL OR ABS(deviation) > 0.005;
GO

/* ------------------------------------------------------------------ payout reconciliation */

-- Per order line: the settlement rows that must exist and their amounts.
-- Missing rows (e.g. no Commission) and wrong amounts (ItemPrice must match the
-- order revenue) are returned as one row per finding.
CREATE OR ALTER VIEW qa.v_payout_reconciliation
AS
WITH order_expectation AS (
    SELECT o.order_id, o.sku, o.marketplace_code, o.order_date, o.revenue_gross,
           m.fulfillment_model
    FROM core.order_line AS o
    INNER JOIN dim.marketplace AS m ON m.marketplace_code = o.marketplace_code
),
return_expectation AS (
    SELECT r.order_id, r.sku, r.return_id, r.refund_gross
    FROM core.return_line AS r
),
findings AS (
    SELECT e.order_id, e.sku, e.marketplace_code, e.order_date,
           'Commission' AS amount_type,
           N'Provision fehlt im Settlement' AS issue,
           CAST(NULL AS decimal(18, 2)) AS expected_amount,
           CAST(NULL AS decimal(18, 2)) AS settlement_amount
    FROM order_expectation AS e
    WHERE NOT EXISTS (SELECT 1 FROM core.settlement_line AS s
                      WHERE s.order_id = e.order_id AND s.transaction_type = 'Order'
                        AND s.amount_type = 'Commission')
    UNION ALL
    SELECT e.order_id, e.sku, e.marketplace_code, e.order_date,
           'ItemPrice', N'Artikelpreis fehlt im Settlement', NULL, NULL
    FROM order_expectation AS e
    WHERE NOT EXISTS (SELECT 1 FROM core.settlement_line AS s
                      WHERE s.order_id = e.order_id AND s.transaction_type = 'Order'
                        AND s.amount_type = 'ItemPrice')
    UNION ALL
    SELECT e.order_id, e.sku, e.marketplace_code, e.order_date,
           'FulfillmentFee', N'Fulfillment-Gebühr fehlt im Settlement', NULL, NULL
    FROM order_expectation AS e
    WHERE e.fulfillment_model = 'marketplace'
      AND NOT EXISTS (SELECT 1 FROM core.settlement_line AS s
                      WHERE s.order_id = e.order_id AND s.transaction_type = 'Order'
                        AND s.amount_type = 'FulfillmentFee')
    UNION ALL
    SELECT e.order_id, e.sku, e.marketplace_code, e.order_date,
           'ItemPrice', N'Artikelpreis weicht von der Bestellung ab', e.revenue_gross, s.amount
    FROM order_expectation AS e
    INNER JOIN core.settlement_line AS s
        ON s.order_id = e.order_id AND s.transaction_type = 'Order' AND s.amount_type = 'ItemPrice'
    WHERE ABS(s.amount - e.revenue_gross) > 0.01
    UNION ALL
    SELECT r.order_id, r.sku, o.marketplace_code, o.order_date,
           'ItemPrice', N'Erstattung fehlt im Settlement', -r.refund_gross,
           CAST(NULL AS decimal(18, 2))
    FROM return_expectation AS r
    INNER JOIN core.order_line AS o ON o.order_id = r.order_id AND o.sku = r.sku
    WHERE NOT EXISTS (SELECT 1 FROM core.settlement_line AS s
                      WHERE s.order_id = r.order_id AND s.transaction_type = 'Refund'
                        AND s.amount_type = 'ItemPrice')
    UNION ALL
    SELECT r.order_id, r.sku, o.marketplace_code, o.order_date,
           'ItemPrice', N'Erstatteter Betrag weicht von der Retoure ab', -r.refund_gross, s.amount
    FROM return_expectation AS r
    INNER JOIN core.order_line AS o ON o.order_id = r.order_id AND o.sku = r.sku
    INNER JOIN core.settlement_line AS s
        ON s.order_id = r.order_id AND s.transaction_type = 'Refund' AND s.amount_type = 'ItemPrice'
    WHERE ABS(s.amount + r.refund_gross) > 0.01
    UNION ALL
    SELECT r.order_id, r.sku, o.marketplace_code, o.order_date,
           'Commission', N'Erstattete Provision fehlt im Settlement', NULL, NULL
    FROM return_expectation AS r
    INNER JOIN core.order_line AS o ON o.order_id = r.order_id AND o.sku = r.sku
    WHERE NOT EXISTS (SELECT 1 FROM core.settlement_line AS s
                      WHERE s.order_id = r.order_id AND s.transaction_type = 'Refund'
                        AND s.amount_type = 'Commission')
)
SELECT f.order_id, f.sku, f.marketplace_code, f.order_date, f.amount_type, f.issue,
       f.expected_amount, f.settlement_amount, 'rot' AS status
FROM findings AS f;
GO

/* ------------------------------------------------------------------ stock movement */

-- Stock drop between two directly consecutive real snapshot days that is larger
-- than the units sold that day minus the resellable returns that came back.
-- Pairs with imputed days are skipped (the carried-forward stock would produce
-- phantom drops, finding of the B4 review). Damaged returns do not go back to
-- stock, only resellable ones reduce the expected drop.
CREATE OR ALTER VIEW qa.v_stock_movement
AS
WITH pairs AS (
    SELECT a.sku, a.snapshot_date AS previous_date, a.quantity_on_hand AS stock_before,
           b.snapshot_date AS snapshot_date, b.quantity_on_hand AS stock_after
    FROM core.inventory_snapshot AS a
    INNER JOIN core.inventory_snapshot AS b
        ON b.sku = a.sku AND b.snapshot_date = DATEADD(DAY, 1, a.snapshot_date)
    WHERE a.is_imputed = 0 AND b.is_imputed = 0
),
sold AS (
    SELECT sku, order_date, SUM(quantity) AS units_sold
    FROM core.order_line
    GROUP BY sku, order_date
),
resellable AS (
    SELECT sku, return_date, SUM(quantity) AS units_returned
    FROM core.return_line
    WHERE item_condition = 'resellable'
    GROUP BY sku, return_date
)
SELECT p.sku, pr.product_name, p.snapshot_date, p.stock_before, p.stock_after,
       ISNULL(s.units_sold, 0) AS units_sold,
       ISNULL(r.units_returned, 0) AS units_resellable_returned,
       ISNULL(s.units_sold, 0) - ISNULL(r.units_returned, 0) AS expected_drop,
       p.stock_before - p.stock_after AS actual_drop,
       p.stock_before - p.stock_after - (ISNULL(s.units_sold, 0) - ISNULL(r.units_returned, 0)) AS unexplained_units,
       'rot' AS status
FROM pairs AS p
INNER JOIN dim.product AS pr ON pr.sku = p.sku
LEFT JOIN sold AS s ON s.sku = p.sku AND s.order_date = p.snapshot_date
LEFT JOIN resellable AS r ON r.sku = p.sku AND r.return_date = p.snapshot_date
WHERE p.stock_before - p.stock_after > ISNULL(s.units_sold, 0) - ISNULL(r.units_returned, 0);
GO

/* ------------------------------------------------------------------ duplicates */

-- Order lines (order number + SKU) delivered more than once in the raw order report.
CREATE OR ALTER VIEW qa.v_duplicate_orders
AS
SELECT order_id, sku, MAX(marketplace) AS marketplace, COUNT(*) AS delivered_count,
       'rot' AS status
FROM stg.marketplace_orders
GROUP BY order_id, sku
HAVING COUNT(*) > 1;
GO

/* ------------------------------------------------------------------ snapshot gaps */

-- Calendar days in the data period without any inventory snapshot (raw data:
-- a day is only missing if no SKU at all was delivered for it).
CREATE OR ALTER VIEW qa.v_snapshot_gaps
AS
WITH bounds AS (
    SELECT MIN(TRY_CONVERT(date, snapshot_date, 23)) AS first_day,
           MAX(TRY_CONVERT(date, snapshot_date, 23)) AS last_day
    FROM stg.inventory_snapshots
)
SELECT d.calendar_date AS missing_date, 'rot' AS status
FROM dim.date AS d
CROSS JOIN bounds AS b
WHERE d.calendar_date BETWEEN b.first_day AND b.last_day
  AND NOT EXISTS (SELECT 1 FROM stg.inventory_snapshots AS i
                  WHERE TRY_CONVERT(date, i.snapshot_date, 23) = d.calendar_date);
GO

/* ------------------------------------------------------------------ price outliers */

-- Delivered unit price more than 50 % away from the list price. Action discounts
-- (about -15 %) and the bol.com 1 EUR discount stay far below the threshold;
-- a lost decimal point (1999 instead of 19.99) does not.
CREATE OR ALTER VIEW qa.v_price_outliers
AS
WITH typed AS (
    SELECT s.order_id, s.sku, s.marketplace, s.ship_country,
           TRY_CONVERT(decimal(18, 2), NULLIF(TRIM(s.item_price_gross), '')) AS delivered_price,
           TRY_CONVERT(decimal(18, 2), NULLIF(TRIM(p.list_price_gross), '')) AS list_price
    FROM stg.marketplace_orders AS s
    INNER JOIN stg.products AS p ON p.sku = s.sku
),
with_deviation AS (
    SELECT t.*, CAST(t.delivered_price / NULLIF(t.list_price, 0) - 1 AS decimal(10, 4)) AS deviation
    FROM typed AS t
    WHERE t.delivered_price IS NOT NULL AND t.list_price IS NOT NULL
)
SELECT order_id, sku, marketplace, ship_country, delivered_price, list_price,
       deviation, 'rot' AS status
FROM with_deviation
WHERE ABS(deviation) > 0.5;
GO

/* ------------------------------------------------------------------ data freshness */

-- Data freshness of every source (ads per marketplace) against the Stichtag of
-- the data. The Stichtag is the last day of the daily sources, not the current
-- time. Daily sources: rot if older than one day before the Stichtag, gelb if
-- exactly one day behind. Monthly sources (accounting, plan): rot only if the
-- Stichtag month is missing. A source (or ad marketplace) without any data is
-- rot. The last load time is shown for information.
CREATE OR ALTER VIEW qa.v_data_freshness
AS
WITH source_state AS (
    SELECT N'Bestellungen' AS source_name, CAST(NULL AS varchar(10)) AS marketplace_code,
           MAX(order_date) AS last_date, MAX(loaded_at) AS loaded_at, 0 AS is_monthly
    FROM core.order_line
    UNION ALL
    SELECT N'Abrechnungen', NULL, MAX(posted_date), MAX(loaded_at), 0
    FROM core.settlement_line
    UNION ALL
    SELECT N'Lagerbestand', NULL, MAX(TRY_CONVERT(date, snapshot_date, 23)), MAX(loaded_at), 0
    FROM stg.inventory_snapshots
    UNION ALL
    SELECT N'Retouren', NULL, MAX(return_date), MAX(loaded_at), 0
    FROM core.return_line
    UNION ALL
    -- every marketplace from the master data, so one without any ad data shows up
    SELECT N'Werbung', m.marketplace_code, MAX(a.report_date), MAX(a.loaded_at), 0
    FROM dim.marketplace AS m
    LEFT JOIN core.ad_daily AS a ON a.marketplace_code = m.marketplace_code
    GROUP BY m.marketplace_code
    UNION ALL
    SELECT N'Buchhaltung', NULL, MAX(month_start), MAX(loaded_at), 1
    FROM core.accounting_revenue
    UNION ALL
    SELECT N'Plan', NULL, MAX(month_start), MAX(loaded_at), 1
    FROM core.sales_plan
),
stichtag AS (
    SELECT MAX(last_date) AS as_of_date
    FROM source_state
    WHERE source_name IN (N'Bestellungen', N'Abrechnungen', N'Lagerbestand', N'Retouren', N'Werbung')
),
rated AS (
    SELECT ss.source_name, ss.marketplace_code, s.as_of_date, ss.last_date, ss.loaded_at,
           CASE WHEN ss.is_monthly = 1 THEN NULL
                ELSE DATEDIFF(DAY, ss.last_date, s.as_of_date) END AS days_behind,
           CASE WHEN ss.is_monthly = 1 THEN
                    CASE WHEN ss.last_date >= DATEFROMPARTS(YEAR(s.as_of_date), MONTH(s.as_of_date), 1)
                         THEN 'gruen' ELSE 'rot' END
                WHEN ss.last_date IS NULL THEN 'rot'  -- source delivered no data at all
                WHEN ss.last_date < DATEADD(DAY, -1, s.as_of_date) THEN 'rot'
                WHEN ss.last_date < s.as_of_date THEN 'gelb'
                ELSE 'gruen'
           END AS status
    FROM source_state AS ss
    CROSS JOIN stichtag AS s
)
SELECT source_name, marketplace_code, as_of_date, last_date, days_behind, loaded_at, status
FROM rated
WHERE status <> 'gruen';
GO

/* ------------------------------------------------------------------ summary */

-- One row per check with the worst status of its detail view ('gruen' without
-- findings) and the number of conspicuous rows.
-- sort_order gives the display order (as in docs/PRUEFUNGEN.md).
CREATE OR ALTER VIEW qa.v_check_summary
AS
WITH stats AS (
    SELECT 'revenue_reconciliation' AS check_code, COUNT(*) AS affected_rows,
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END AS status
    FROM qa.v_revenue_reconciliation
    UNION ALL
    SELECT 'payout_reconciliation', COUNT(*),
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END
    FROM qa.v_payout_reconciliation
    UNION ALL
    SELECT 'stock_movement', COUNT(*),
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END
    FROM qa.v_stock_movement
    UNION ALL
    SELECT 'duplicate_orders', COUNT(*),
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END
    FROM qa.v_duplicate_orders
    UNION ALL
    SELECT 'snapshot_gaps', COUNT(*),
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END
    FROM qa.v_snapshot_gaps
    UNION ALL
    SELECT 'price_outliers', COUNT(*),
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END
    FROM qa.v_price_outliers
    UNION ALL
    SELECT 'data_freshness', COUNT(*),
           CASE WHEN COUNT(*) = 0 THEN 'gruen'
                WHEN SUM(CASE WHEN status = 'rot' THEN 1 ELSE 0 END) > 0 THEN 'rot'
                ELSE 'gelb' END
    FROM qa.v_data_freshness
)
SELECT c.sort_order, c.check_code, c.check_name, c.description, c.data_layer,
       s.status, s.affected_rows, c.tolerance
FROM (VALUES
    (1, 'revenue_reconciliation', N'Umsatzabgleich',
     N'Vergleicht den Marktplatz-Umsatz netto je Monat und Marktplatz mit dem Nettoumsatz der Buchhaltung.',
     'core', N'gelb ab 0,5 %, rot ab 1 % Abweichung'),
    (2, 'payout_reconciliation', N'Auszahlungsabgleich',
     N'Prüft je Bestellung, ob alle erwarteten Settlement-Zeilen da sind und die Beträge zu Bestellung und Retoure passen.',
     'core', N'jede fehlende oder abweichende Settlement-Zeile'),
    (3, 'stock_movement', N'Lagerbewegung',
     N'Prüft Bestandsrückgänge zwischen aufeinanderfolgenden Bestandstagen gegen die verkaufte und die zurückgekommene Menge.',
     'core', N'Rückgang größer als Verkauf minus wiederverkäufliche Retouren'),
    (4, 'duplicate_orders', N'Doppelte Bestellpositionen',
     N'Findet Bestellpositionen (Bestellnummer und SKU), die im Bestellreport mehrfach geliefert wurden.',
     'stg', N'jede doppelt gelieferte Position'),
    (5, 'snapshot_gaps', N'Snapshot-Lücken',
     N'Findet Kalendertage im Datenzeitraum, an denen kein einziger Lagerbestand geliefert wurde.',
     'stg', N'jeder fehlende Kalendertag'),
    (6, 'price_outliers', N'Preis-Ausreißer',
     N'Findet gelieferte Stückpreise, die um mehr als 50 % vom Listenpreis des Produkts abweichen.',
     'stg', N'Abweichung größer als 50 % vom Listenpreis'),
    (7, 'data_freshness', N'Aktualität',
     N'Prüft den Datenstand jeder Quelle gegen den Stichtag der Daten, die Werbung je Marktplatz.',
     N'core/stg', N'Tagesquellen rot ab 2 Tagen hinter dem Stichtag oder ganz ohne Daten, Monatsquellen rot ohne Stichtag-Monat')
) AS c(sort_order, check_code, check_name, description, data_layer, tolerance)
INNER JOIN stats AS s ON s.check_code = c.check_code;
GO
