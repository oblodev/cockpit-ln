/*
    04_procedures.sql
    etl procedures: load stg (text "as delivered") into dim and core (clean, typed).

    Every load procedure works the same way:
      1. Type every column. Empty strings become NULL first (NULLIF(TRIM(x), N'')),
         because TRY_CONVERT would silently turn '' into 0 or 1900-01-01.
      2. Check every row. A row that cannot be converted or does not match the
         master data is rejected with a reason - never dropped silently: the
         count and the reasons go to etl.load_log.
      3. Remove duplicates per business key (ROW_NUMBER, the first delivered row stays).
      4. Full reload of the target in one transaction (core: TRUNCATE + INSERT,
         dim: MERGE, so the foreign keys from core stay valid).
      5. Log read / written / rejected / duplicate / corrected / imputed rows.
    On an error the transaction is rolled back, the log row gets status 'error'
    and the error is raised again (THROW).

    etl.usp_run_all runs all steps in a sensible order under one run_id.
    Idempotent: CREATE OR ALTER.
*/

USE DatenCockpit;
GO

/* ------------------------------------------------------------------ logging */

CREATE OR ALTER PROCEDURE etl.usp_log_start
    @run_id       int OUTPUT,
    @step_name    nvarchar(128),
    @target_table nvarchar(128),
    @log_id       int OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    IF @run_id IS NULL  -- procedure called on its own: new run
        SET @run_id = NEXT VALUE FOR etl.seq_run_id;
    INSERT INTO etl.load_log (run_id, step_name, target_table, started_at, status)
    VALUES (@run_id, @step_name, @target_table, SYSUTCDATETIME(), 'running');
    SET @log_id = CAST(SCOPE_IDENTITY() AS int);
END;
GO

CREATE OR ALTER PROCEDURE etl.usp_log_finish
    @log_id         int,
    @status         varchar(10),
    @rows_read      int = NULL,
    @rows_written   int = NULL,
    @rows_rejected  int = NULL,
    @rows_duplicate int = NULL,
    @rows_corrected int = NULL,
    @rows_imputed   int = NULL,
    @data_until     date = NULL,
    @message        nvarchar(2000) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE etl.load_log
    SET finished_at = SYSUTCDATETIME(), status = @status,
        rows_read = @rows_read, rows_written = @rows_written, rows_rejected = @rows_rejected,
        rows_duplicate = @rows_duplicate, rows_corrected = @rows_corrected, rows_imputed = @rows_imputed,
        data_until = @data_until, message = @message
    WHERE log_id = @log_id;
END;
GO

/* ------------------------------------------------------------------ dim.product */

CREATE OR ALTER PROCEDURE etl.usp_load_product
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_product', N'dim.product', @log_id OUTPUT;
    BEGIN TRY
        -- 1. type
        SELECT s.stg_id, t.sku, t.product_name, t.product_group, t.size, t.material, t.parcel_class,
               TRY_CONVERT(decimal(18, 2), t.purchase_price_net) AS purchase_price_net,
               TRY_CONVERT(decimal(18, 2), t.list_price_gross)   AS list_price_gross,
               TRY_CONVERT(int, t.lead_time_days)                AS lead_time_days
        INTO #typed
        FROM stg.products AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.sku), N'')                AS sku,
                            NULLIF(TRIM(s.product_name), N'')       AS product_name,
                            NULLIF(TRIM(s.product_group), N'')      AS product_group,
                            NULLIF(TRIM(s.size), N'')               AS size,
                            NULLIF(TRIM(s.material), N'')           AS material,
                            LOWER(NULLIF(TRIM(s.parcel_class), N'')) AS parcel_class,
                            NULLIF(TRIM(s.purchase_price_net), N'') AS purchase_price_net,
                            NULLIF(TRIM(s.list_price_gross), N'')   AS list_price_gross,
                            NULLIF(TRIM(s.lead_time_days), N'')     AS lead_time_days) AS t;

        -- 2. check
        SELECT ty.*,
               CASE WHEN ty.sku IS NULL OR LEN(ty.sku) > 20                         THEN N'SKU fehlt oder zu lang'
                    WHEN ty.product_name IS NULL OR LEN(ty.product_name) > 100      THEN N'Produktname fehlt oder zu lang'
                    WHEN ty.product_group IS NULL OR LEN(ty.product_group) > 50     THEN N'Produktgruppe fehlt oder zu lang'
                    WHEN ty.size IS NULL OR LEN(ty.size) > 20                       THEN N'Größe fehlt oder zu lang'
                    WHEN ty.material IS NULL OR LEN(ty.material) > 50               THEN N'Material fehlt oder zu lang'
                    WHEN ty.purchase_price_net IS NULL OR ty.purchase_price_net < 0 THEN N'Einkaufspreis ungültig'
                    WHEN ty.list_price_gross IS NULL OR ty.list_price_gross <= 0    THEN N'Listenpreis ungültig'
                    WHEN ty.lead_time_days IS NULL OR ty.lead_time_days < 0         THEN N'Lieferzeit ungültig'
                    WHEN ty.parcel_class IS NULL OR ty.parcel_class NOT IN ('standard', 'bulky') THEN N'Paketklasse ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty;

        -- 3. deduplicate per SKU
        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.sku ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        -- 4. load (MERGE: keeps the products that core rows refer to)
        BEGIN TRANSACTION;
        MERGE dim.product AS target
        USING (SELECT * FROM #valid WHERE rn = 1) AS source
        ON target.sku = source.sku
        WHEN MATCHED THEN
            UPDATE SET product_name = source.product_name, product_group = source.product_group,
                       size = source.size, material = source.material,
                       purchase_price_net = source.purchase_price_net, list_price_gross = source.list_price_gross,
                       lead_time_days = source.lead_time_days, parcel_class = source.parcel_class
        WHEN NOT MATCHED BY TARGET THEN
            INSERT (sku, product_name, product_group, size, material, purchase_price_net, list_price_gross,
                    lead_time_days, parcel_class)
            VALUES (source.sku, source.product_name, source.product_group, source.size, source.material,
                    source.purchase_price_net, source.list_price_gross, source.lead_time_days, source.parcel_class)
        WHEN NOT MATCHED BY SOURCE THEN
            DELETE;
        COMMIT TRANSACTION;

        -- 5. log
        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*) FROM dim.product;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, NULL, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ dim.shipping_rate */

CREATE OR ALTER PROCEDURE etl.usp_load_shipping_rate
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_shipping_rate', N'dim.shipping_rate', @log_id OUTPUT;
    BEGIN TRY
        SELECT s.stg_id, t.marketplace_code, t.parcel_class,
               TRY_CONVERT(decimal(18, 2), t.cost) AS shipping_cost_per_parcel
        INTO #typed
        FROM stg.shipping_rates AS s
        CROSS APPLY (SELECT UPPER(NULLIF(TRIM(s.marketplace), N''))  AS marketplace_code,
                            LOWER(NULLIF(TRIM(s.parcel_class), N'')) AS parcel_class,
                            NULLIF(TRIM(s.shipping_cost_per_parcel), N'') AS cost) AS t;

        SELECT ty.*,
               CASE WHEN m.marketplace_code IS NULL                                     THEN N'Marktplatz unbekannt'
                    WHEN ty.parcel_class IS NULL OR ty.parcel_class NOT IN ('standard', 'bulky') THEN N'Paketklasse ungültig'
                    WHEN ty.shipping_cost_per_parcel IS NULL OR ty.shipping_cost_per_parcel < 0 THEN N'Pauschale ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.marketplace AS m ON m.marketplace_code = ty.marketplace_code;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.marketplace_code, c.parcel_class ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        BEGIN TRANSACTION;
        MERGE dim.shipping_rate AS target
        USING (SELECT * FROM #valid WHERE rn = 1) AS source
        ON target.marketplace_code = source.marketplace_code AND target.parcel_class = source.parcel_class
        WHEN MATCHED THEN
            UPDATE SET shipping_cost_per_parcel = source.shipping_cost_per_parcel
        WHEN NOT MATCHED BY TARGET THEN
            INSERT (marketplace_code, parcel_class, shipping_cost_per_parcel)
            VALUES (source.marketplace_code, source.parcel_class, source.shipping_cost_per_parcel)
        WHEN NOT MATCHED BY SOURCE THEN
            DELETE;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*) FROM dim.shipping_rate;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, NULL, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.order_line */

CREATE OR ALTER PROCEDURE etl.usp_load_order_line
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @corrected int,
            @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_order_line', N'core.order_line', @log_id OUTPUT;
    BEGIN TRY
        -- 1. type. Each marketplace delivers its own date format; the LIKE pattern checks the
        --    exact format first, because the CONVERT styles also accept other separators.
        --    AMAZON: ISO timestamp in UTC ('2025-12-01T05:01:15Z') -> German local date
        --            (Europe/Berlin incl. daylight saving time), like Otto and bol.com.
        --    OTTO:   'dd.mm.yyyy hh:mi' (style 104), local time.
        --    BOL:    'dd-mm-yyyy' (style 105), local date.
        SELECT s.stg_id, t.order_id, t.sku, t.marketplace_code, t.country_code, t.currency,
               CASE
                   WHEN t.marketplace_code = 'AMAZON'
                        AND t.order_date LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z'
                       THEN CONVERT(date, TRY_CONVERT(datetimeoffset(0), t.order_date, 127)
                                          AT TIME ZONE 'W. Europe Standard Time')
                   WHEN t.marketplace_code = 'OTTO'
                        AND t.order_date LIKE '[0-9][0-9].[0-9][0-9].[0-9][0-9][0-9][0-9] [0-9][0-9]:[0-9][0-9]'
                       THEN TRY_CONVERT(date, t.order_date, 104)
                   WHEN t.marketplace_code = 'BOL'
                        AND t.order_date LIKE '[0-9][0-9]-[0-9][0-9]-[0-9][0-9][0-9][0-9]'
                       THEN TRY_CONVERT(date, t.order_date, 105)
               END AS order_date,
               TRY_CONVERT(int, t.quantity)                 AS quantity,
               TRY_CONVERT(decimal(18, 2), t.price)         AS price_delivered
        INTO #typed
        FROM stg.marketplace_orders AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.order_id), N'')            AS order_id,
                            NULLIF(TRIM(s.sku), N'')                 AS sku,
                            UPPER(NULLIF(TRIM(s.marketplace), N''))  AS marketplace_code,
                            UPPER(NULLIF(TRIM(s.ship_country), N'')) AS country_code,
                            UPPER(NULLIF(TRIM(s.currency), N''))     AS currency,
                            NULLIF(TRIM(s.order_date), N'')          AS order_date,
                            NULLIF(TRIM(s.quantity), N'')            AS quantity,
                            NULLIF(TRIM(s.item_price_gross), N'')    AS price) AS t;

        -- 2. check against master data (country = delivery country, only allowed sales channels)
        SELECT ty.*, p.list_price_gross, c.vat_rate,
               CASE WHEN ty.order_id IS NULL OR LEN(ty.order_id) > 30          THEN N'Bestellnummer fehlt oder zu lang'
                    WHEN ty.order_date IS NULL                                 THEN N'Datum fehlt oder Format passt nicht zum Marktplatz'
                    WHEN d.calendar_date IS NULL                               THEN N'Datum außerhalb des Kalenders'
                    WHEN ch.marketplace_code IS NULL                           THEN N'Marktplatz/Lieferland kein erlaubter Kanal'
                    WHEN p.sku IS NULL                                         THEN N'SKU unbekannt'
                    WHEN ty.quantity IS NULL OR ty.quantity <= 0               THEN N'Menge ungültig'
                    WHEN ty.price_delivered IS NULL OR ty.price_delivered <= 0 THEN N'Preis ungültig'
                    WHEN ty.currency IS NULL OR LEN(ty.currency) <> 3          THEN N'Währung ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.date AS d           ON d.calendar_date = ty.order_date
        LEFT JOIN dim.sales_channel AS ch ON ch.marketplace_code = ty.marketplace_code AND ch.country_code = ty.country_code
        LEFT JOIN dim.country AS c        ON c.country_code = ty.country_code
        LEFT JOIN dim.product AS p        ON p.sku = ty.sku;

        -- 3. duplicates: the same order line delivered twice -> keep the first row
        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.order_id, c.sku ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        -- 4. outlier: a unit price about 100 times the list price is a lost decimal point
        --    (1999.00 instead of 19.99). Rule: if price / 100 lies within +-50 % of the list
        --    price, divide by 100 and mark price_corrected = 1. Real prices (also with event
        --    discounts of about -15 %) are never close to list price / 100, so the rule cannot
        --    hit them. Other deviations are not changed here; qa reports them (milestone 3).
        --    gross -> net with the VAT rate of the delivery country.
        SELECT v.order_id, v.sku, v.order_date, v.marketplace_code, v.country_code, v.quantity, v.currency,
               v.vat_rate, x.unit_price_gross, x.price_corrected,
               CAST(v.quantity * x.unit_price_gross AS decimal(18, 2)) AS revenue_gross
        INTO #clean
        FROM #valid AS v
        CROSS APPLY (SELECT CASE WHEN v.price_delivered / 100 BETWEEN v.list_price_gross * 0.5 AND v.list_price_gross * 1.5
                                 THEN CAST(ROUND(v.price_delivered / 100, 2) AS decimal(18, 2))
                                 ELSE v.price_delivered END AS unit_price_gross,
                            CASE WHEN v.price_delivered / 100 BETWEEN v.list_price_gross * 0.5 AND v.list_price_gross * 1.5
                                 THEN 1 ELSE 0 END AS price_corrected) AS x
        WHERE v.rn = 1;

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.order_line;
        INSERT INTO core.order_line (order_id, sku, order_date, marketplace_code, country_code, quantity,
                                     unit_price_gross, vat_rate, revenue_gross, revenue_net, currency, price_corrected)
        SELECT order_id, sku, order_date, marketplace_code, country_code, quantity,
               unit_price_gross, vat_rate, revenue_gross,
               CAST(ROUND(revenue_gross / (1 + vat_rate), 2) AS decimal(18, 2)),
               currency, price_corrected
        FROM #clean;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*), @corrected = SUM(CAST(price_corrected AS int)), @data_until = MAX(order_date)
        FROM core.order_line;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, @corrected, 0, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.settlement_line */

CREATE OR ALTER PROCEDURE etl.usp_load_settlement_line
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_settlement_line', N'core.settlement_line', @log_id OUTPUT;
    BEGIN TRY
        -- Amounts keep the sign of the report (payouts positive, fees and refunds negative).
        SELECT s.stg_id, t.settlement_id, t.marketplace_code, t.order_id, t.transaction_type, t.amount_type,
               CASE WHEN t.posted_date LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                    THEN TRY_CONVERT(date, t.posted_date, 23) END AS posted_date,
               TRY_CONVERT(decimal(18, 2), t.amount) AS amount
        INTO #typed
        FROM stg.marketplace_settlements AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.settlement_id), N'')        AS settlement_id,
                            UPPER(NULLIF(TRIM(s.marketplace), N''))   AS marketplace_code,
                            NULLIF(TRIM(s.order_id), N'')             AS order_id,
                            NULLIF(TRIM(s.transaction_type), N'')     AS transaction_type,
                            NULLIF(TRIM(s.amount_type), N'')          AS amount_type,
                            NULLIF(TRIM(s.posted_date), N'')          AS posted_date,
                            NULLIF(TRIM(s.amount), N'')               AS amount) AS t;

        SELECT ty.*,
               CASE WHEN ty.settlement_id IS NULL OR LEN(ty.settlement_id) > 30 THEN N'Abrechnungsnummer fehlt oder zu lang'
                    WHEN ty.order_id IS NULL OR LEN(ty.order_id) > 30           THEN N'Bestellnummer fehlt oder zu lang'
                    WHEN m.marketplace_code IS NULL                             THEN N'Marktplatz unbekannt'
                    WHEN ty.posted_date IS NULL                                 THEN N'Datum fehlt oder ungültig'
                    WHEN d.calendar_date IS NULL                                THEN N'Datum außerhalb des Kalenders'
                    WHEN ty.transaction_type IS NULL OR ty.transaction_type NOT IN ('Order', 'Refund') THEN N'Transaktionstyp ungültig'
                    WHEN ty.amount_type IS NULL OR LEN(ty.amount_type) > 30     THEN N'Betragsart fehlt oder zu lang'
                    WHEN ty.amount IS NULL                                      THEN N'Betrag ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.marketplace AS m ON m.marketplace_code = ty.marketplace_code
        LEFT JOIN dim.date AS d        ON d.calendar_date = ty.posted_date;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.settlement_id, c.order_id, c.transaction_type, c.amount_type
                                       ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.settlement_line;
        INSERT INTO core.settlement_line (settlement_id, order_id, transaction_type, amount_type, marketplace_code,
                                          posted_date, amount)
        SELECT settlement_id, order_id, transaction_type, amount_type, marketplace_code, posted_date, amount
        FROM #valid
        WHERE rn = 1;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*), @data_until = MAX(posted_date) FROM core.settlement_line;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.inventory_snapshot */

CREATE OR ALTER PROCEDURE etl.usp_load_inventory_snapshot
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @imputed int, @imputed_days int,
            @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_inventory_snapshot', N'core.inventory_snapshot', @log_id OUTPUT;
    BEGIN TRY
        SELECT s.stg_id, t.sku,
               CASE WHEN t.snapshot_date LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                    THEN TRY_CONVERT(date, t.snapshot_date, 23) END AS snapshot_date,
               TRY_CONVERT(int, t.quantity_on_hand) AS quantity_on_hand
        INTO #typed
        FROM stg.inventory_snapshots AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.sku), N'')              AS sku,
                            NULLIF(TRIM(s.snapshot_date), N'')    AS snapshot_date,
                            NULLIF(TRIM(s.quantity_on_hand), N'') AS quantity_on_hand) AS t;

        SELECT ty.*,
               CASE WHEN ty.snapshot_date IS NULL                                 THEN N'Datum fehlt oder ungültig'
                    WHEN d.calendar_date IS NULL                                  THEN N'Datum außerhalb des Kalenders'
                    WHEN p.sku IS NULL                                            THEN N'SKU unbekannt'
                    WHEN ty.quantity_on_hand IS NULL OR ty.quantity_on_hand < 0   THEN N'Bestand ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.date AS d    ON d.calendar_date = ty.snapshot_date
        LEFT JOIN dim.product AS p ON p.sku = ty.sku;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.snapshot_date, c.sku ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        SELECT snapshot_date, sku, quantity_on_hand
        INTO #clean
        FROM #valid
        WHERE rn = 1;
        CREATE UNIQUE CLUSTERED INDEX ix_clean ON #clean (sku, snapshot_date);

        -- Gaps: a day without a snapshot between the first and the last snapshot of a SKU gets
        -- the stock of the latest earlier day, marked is_imputed = 1 ("Bestand fortgeschrieben").
        -- Days after the last snapshot are not filled: that is missing freshness, not a gap.
        SELECT d.calendar_date AS snapshot_date, r.sku, prev.quantity_on_hand
        INTO #imputed
        FROM (SELECT sku, MIN(snapshot_date) AS first_day, MAX(snapshot_date) AS last_day FROM #clean GROUP BY sku) AS r
        JOIN dim.date AS d ON d.calendar_date > r.first_day AND d.calendar_date < r.last_day
        CROSS APPLY (SELECT TOP (1) c.quantity_on_hand
                     FROM #clean AS c
                     WHERE c.sku = r.sku AND c.snapshot_date < d.calendar_date
                     ORDER BY c.snapshot_date DESC) AS prev
        WHERE NOT EXISTS (SELECT 1 FROM #clean AS c WHERE c.sku = r.sku AND c.snapshot_date = d.calendar_date);

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.inventory_snapshot;
        INSERT INTO core.inventory_snapshot (snapshot_date, sku, quantity_on_hand, is_imputed)
        SELECT snapshot_date, sku, quantity_on_hand, 0 FROM #clean
        UNION ALL
        SELECT snapshot_date, sku, quantity_on_hand, 1 FROM #imputed;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @imputed = COUNT(*), @imputed_days = COUNT(DISTINCT snapshot_date) FROM #imputed;
        SELECT @written = COUNT(*), @data_until = MAX(snapshot_date) FROM core.inventory_snapshot;
        SELECT @message = STRING_AGG(m, N'; ')
        FROM (SELECT CONCAT(N'abgelehnt (', reject_reason, N'): ', COUNT(*)) AS m
              FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason
              UNION ALL
              SELECT CONCAT(N'Bestand fortgeschrieben: ', @imputed_days, N' Tag(e), ', @imputed, N' Zeilen')
              WHERE @imputed > 0) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, @imputed, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.ad_daily */

CREATE OR ALTER PROCEDURE etl.usp_load_ad_daily
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_ad_daily', N'core.ad_daily', @log_id OUTPUT;
    BEGIN TRY
        SELECT s.stg_id, t.marketplace_code, t.campaign_name, t.sku,
               CASE WHEN t.report_date LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                    THEN TRY_CONVERT(date, t.report_date, 23) END AS report_date,
               TRY_CONVERT(int, t.impressions)               AS impressions,
               TRY_CONVERT(int, t.clicks)                    AS clicks,
               TRY_CONVERT(decimal(18, 2), t.spend)          AS spend,
               TRY_CONVERT(decimal(18, 2), t.ad_sales_gross) AS ad_sales_gross
        INTO #typed
        FROM stg.ad_spend AS s
        CROSS APPLY (SELECT UPPER(NULLIF(TRIM(s.marketplace), N'')) AS marketplace_code,
                            NULLIF(TRIM(s.campaign_name), N'')      AS campaign_name,
                            NULLIF(TRIM(s.sku), N'')                AS sku,
                            NULLIF(TRIM(s.report_date), N'')        AS report_date,
                            NULLIF(TRIM(s.impressions), N'')        AS impressions,
                            NULLIF(TRIM(s.clicks), N'')             AS clicks,
                            NULLIF(TRIM(s.spend), N'')              AS spend,
                            NULLIF(TRIM(s.ad_sales_gross), N'')     AS ad_sales_gross) AS t;

        -- Ad sales are reported without delivery country: net with the VAT rate of the
        -- marketplace's home country (dim.marketplace.ad_vat_country: Amazon/Otto DE, bol.com NL).
        SELECT ty.*, c.vat_rate,
               CASE WHEN ty.report_date IS NULL                                  THEN N'Datum fehlt oder ungültig'
                    WHEN d.calendar_date IS NULL                                 THEN N'Datum außerhalb des Kalenders'
                    WHEN m.marketplace_code IS NULL                              THEN N'Marktplatz unbekannt'
                    WHEN ty.campaign_name IS NULL OR LEN(ty.campaign_name) > 100 THEN N'Kampagne fehlt oder zu lang'
                    WHEN p.sku IS NULL                                           THEN N'SKU unbekannt'
                    WHEN ty.impressions IS NULL OR ty.impressions < 0            THEN N'Impressionen ungültig'
                    WHEN ty.clicks IS NULL OR ty.clicks < 0                      THEN N'Klicks ungültig'
                    WHEN ty.spend IS NULL OR ty.spend < 0                        THEN N'Werbekosten ungültig'
                    WHEN ty.ad_sales_gross IS NULL OR ty.ad_sales_gross < 0      THEN N'Werbeumsatz ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.date AS d        ON d.calendar_date = ty.report_date
        LEFT JOIN dim.marketplace AS m ON m.marketplace_code = ty.marketplace_code
        LEFT JOIN dim.country AS c     ON c.country_code = m.ad_vat_country
        LEFT JOIN dim.product AS p     ON p.sku = ty.sku;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.report_date, c.marketplace_code, c.campaign_name, c.sku
                                       ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.ad_daily;
        INSERT INTO core.ad_daily (report_date, marketplace_code, campaign_name, sku, impressions, clicks, spend,
                                   ad_sales_gross, vat_rate, ad_sales_net)
        SELECT report_date, marketplace_code, campaign_name, sku, impressions, clicks, spend,
               ad_sales_gross, vat_rate, CAST(ROUND(ad_sales_gross / (1 + vat_rate), 2) AS decimal(18, 2))
        FROM #valid
        WHERE rn = 1;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*), @data_until = MAX(report_date) FROM core.ad_daily;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.return_line */

CREATE OR ALTER PROCEDURE etl.usp_load_return_line
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_return_line', N'core.return_line', @log_id OUTPUT;
    BEGIN TRY
        SELECT s.stg_id, t.return_id, t.order_id, t.marketplace_code, t.sku, t.reason, t.item_condition,
               CASE WHEN t.return_date LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                    THEN TRY_CONVERT(date, t.return_date, 23) END AS return_date,
               TRY_CONVERT(int, t.quantity)                        AS quantity,
               TRY_CONVERT(decimal(18, 2), t.return_shipping_cost) AS return_shipping_cost
        INTO #typed
        FROM stg.returns AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.return_id), N'')            AS return_id,
                            NULLIF(TRIM(s.order_id), N'')             AS order_id,
                            UPPER(NULLIF(TRIM(s.marketplace), N''))   AS marketplace_code,
                            NULLIF(TRIM(s.sku), N'')                  AS sku,
                            NULLIF(TRIM(s.reason), N'')               AS reason,
                            LOWER(NULLIF(TRIM(s.condition), N''))     AS item_condition,
                            NULLIF(TRIM(s.return_date), N'')          AS return_date,
                            NULLIF(TRIM(s.quantity), N'')             AS quantity,
                            NULLIF(TRIM(s.return_shipping_cost), N'') AS return_shipping_cost) AS t;

        -- The return report has no delivery country and no amount: both come from the cleaned
        -- order line (core.order_line, so the corrected price is used). Refund = returned
        -- quantity x unit price of the order, net with the VAT rate of the delivery country.
        SELECT ty.*, o.country_code, o.vat_rate, o.unit_price_gross,
               CASE WHEN ty.return_id IS NULL OR LEN(ty.return_id) > 30          THEN N'Retourennummer fehlt oder zu lang'
                    WHEN ty.return_date IS NULL                                  THEN N'Datum fehlt oder ungültig'
                    WHEN d.calendar_date IS NULL                                 THEN N'Datum außerhalb des Kalenders'
                    WHEN o.order_id IS NULL                                      THEN N'Bestellung nicht gefunden'
                    WHEN ty.quantity IS NULL OR ty.quantity <= 0                 THEN N'Menge ungültig'
                    WHEN ty.quantity > o.quantity                                THEN N'Menge größer als bestellt'
                    WHEN ty.reason IS NULL OR LEN(ty.reason) > 100               THEN N'Grund fehlt oder zu lang'
                    WHEN ty.item_condition IS NULL OR ty.item_condition NOT IN ('resellable', 'damaged') THEN N'Zustand ungültig'
                    WHEN ty.return_shipping_cost IS NULL OR ty.return_shipping_cost < 0 THEN N'Rücksendekosten ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.date AS d         ON d.calendar_date = ty.return_date
        LEFT JOIN core.order_line AS o  ON o.order_id = ty.order_id AND o.sku = ty.sku
                                       AND o.marketplace_code = ty.marketplace_code;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.return_id ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.return_line;
        INSERT INTO core.return_line (return_id, order_id, return_date, marketplace_code, country_code, sku, quantity,
                                      reason, item_condition, return_shipping_cost, vat_rate, refund_gross, refund_net)
        SELECT v.return_id, v.order_id, v.return_date, v.marketplace_code, v.country_code, v.sku, v.quantity,
               v.reason, v.item_condition, v.return_shipping_cost, v.vat_rate, x.refund_gross,
               CAST(ROUND(x.refund_gross / (1 + v.vat_rate), 2) AS decimal(18, 2))
        FROM #valid AS v
        CROSS APPLY (SELECT CAST(v.quantity * v.unit_price_gross AS decimal(18, 2)) AS refund_gross) AS x
        WHERE v.rn = 1;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*), @data_until = MAX(return_date) FROM core.return_line;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.accounting_revenue */

CREATE OR ALTER PROCEDURE etl.usp_load_accounting_revenue
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_accounting_revenue', N'core.accounting_revenue', @log_id OUTPUT;
    BEGIN TRY
        -- month 'YYYY-MM' -> first day of the month
        SELECT s.stg_id, t.marketplace_code,
               CASE WHEN t.month_text LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
                    THEN TRY_CONVERT(date, t.month_text + N'-01', 23) END AS month_start,
               TRY_CONVERT(decimal(18, 2), t.net_revenue) AS net_revenue
        INTO #typed
        FROM stg.accounting_revenue AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.[month]), N'')             AS month_text,
                            UPPER(NULLIF(TRIM(s.marketplace), N''))  AS marketplace_code,
                            NULLIF(TRIM(s.net_revenue), N'')         AS net_revenue) AS t;

        SELECT ty.*,
               CASE WHEN ty.month_start IS NULL       THEN N'Monat fehlt oder ungültig'
                    WHEN d.calendar_date IS NULL      THEN N'Monat außerhalb des Kalenders'
                    WHEN m.marketplace_code IS NULL   THEN N'Marktplatz unbekannt'
                    WHEN ty.net_revenue IS NULL       THEN N'Umsatz ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.date AS d        ON d.calendar_date = ty.month_start
        LEFT JOIN dim.marketplace AS m ON m.marketplace_code = ty.marketplace_code;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.month_start, c.marketplace_code ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.accounting_revenue;
        INSERT INTO core.accounting_revenue (month_start, marketplace_code, net_revenue)
        SELECT month_start, marketplace_code, net_revenue FROM #valid WHERE rn = 1;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*), @data_until = MAX(month_start) FROM core.accounting_revenue;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ core.sales_plan */

CREATE OR ALTER PROCEDURE etl.usp_load_sales_plan
    @run_id int = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @log_id int, @read int, @written int, @rejected int, @duplicate int, @data_until date, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_load_sales_plan', N'core.sales_plan', @log_id OUTPUT;
    BEGIN TRY
        SELECT s.stg_id, t.marketplace_code,
               CASE WHEN t.month_text LIKE '[0-9][0-9][0-9][0-9]-[0-9][0-9]'
                    THEN TRY_CONVERT(date, t.month_text + N'-01', 23) END AS month_start,
               TRY_CONVERT(decimal(18, 2), t.revenue) AS planned_net_revenue,
               TRY_CONVERT(decimal(18, 2), t.margin)  AS planned_contribution_margin
        INTO #typed
        FROM stg.sales_plan AS s
        CROSS APPLY (SELECT NULLIF(TRIM(s.[month]), N'')                       AS month_text,
                            UPPER(NULLIF(TRIM(s.marketplace), N''))            AS marketplace_code,
                            NULLIF(TRIM(s.planned_net_revenue), N'')           AS revenue,
                            NULLIF(TRIM(s.planned_contribution_margin), N'')   AS margin) AS t;

        SELECT ty.*,
               CASE WHEN ty.month_start IS NULL                 THEN N'Monat fehlt oder ungültig'
                    WHEN d.calendar_date IS NULL                THEN N'Monat außerhalb des Kalenders'
                    WHEN m.marketplace_code IS NULL             THEN N'Marktplatz unbekannt'
                    WHEN ty.planned_net_revenue IS NULL         THEN N'Planumsatz ungültig'
                    WHEN ty.planned_contribution_margin IS NULL THEN N'Plan-Deckungsbeitrag ungültig'
               END AS reject_reason
        INTO #checked
        FROM #typed AS ty
        LEFT JOIN dim.date AS d        ON d.calendar_date = ty.month_start
        LEFT JOIN dim.marketplace AS m ON m.marketplace_code = ty.marketplace_code;

        SELECT c.*, ROW_NUMBER() OVER (PARTITION BY c.month_start, c.marketplace_code ORDER BY c.stg_id) AS rn
        INTO #valid
        FROM #checked AS c
        WHERE c.reject_reason IS NULL;

        BEGIN TRANSACTION;
        TRUNCATE TABLE core.sales_plan;
        INSERT INTO core.sales_plan (month_start, marketplace_code, planned_net_revenue, planned_contribution_margin)
        SELECT month_start, marketplace_code, planned_net_revenue, planned_contribution_margin FROM #valid WHERE rn = 1;
        COMMIT TRANSACTION;

        SELECT @read = COUNT(*), @rejected = SUM(CASE WHEN reject_reason IS NOT NULL THEN 1 ELSE 0 END) FROM #checked;
        SELECT @duplicate = COUNT(*) FROM #valid WHERE rn > 1;
        SELECT @written = COUNT(*), @data_until = MAX(month_start) FROM core.sales_plan;
        SELECT @message = STRING_AGG(CONCAT(N'abgelehnt (', reject_reason, N'): ', n), N'; ')
        FROM (SELECT reject_reason, COUNT(*) AS n FROM #checked WHERE reject_reason IS NOT NULL GROUP BY reject_reason) AS r;
        EXEC etl.usp_log_finish @log_id, 'success', @read, @written, @rejected, @duplicate, 0, 0, @data_until, @message;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;
END;
GO

/* ------------------------------------------------------------------ run all */

-- Runs all load steps under one run_id: master data first, then the facts; returns
-- need the cleaned order lines. Stops at the first failing step (its error is raised).
-- Returns the log rows of this run as a result set.
CREATE OR ALTER PROCEDURE etl.usp_run_all
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @run_id int, @log_id int, @message nvarchar(2000);
    EXEC etl.usp_log_start @run_id OUTPUT, N'etl.usp_run_all', NULL, @log_id OUTPUT;
    BEGIN TRY
        EXEC etl.usp_load_product            @run_id = @run_id;
        EXEC etl.usp_load_shipping_rate      @run_id = @run_id;
        EXEC etl.usp_load_order_line         @run_id = @run_id;
        EXEC etl.usp_load_settlement_line    @run_id = @run_id;
        EXEC etl.usp_load_inventory_snapshot @run_id = @run_id;
        EXEC etl.usp_load_ad_daily           @run_id = @run_id;
        EXEC etl.usp_load_return_line        @run_id = @run_id;
        EXEC etl.usp_load_accounting_revenue @run_id = @run_id;
        EXEC etl.usp_load_sales_plan         @run_id = @run_id;
        EXEC etl.usp_log_finish @log_id, 'success', @message = N'9 Schritte erfolgreich';
    END TRY
    BEGIN CATCH
        SET @message = ERROR_MESSAGE();
        EXEC etl.usp_log_finish @log_id, 'error', @message = @message;
        THROW;
    END CATCH;

    SELECT run_id, step_name, status, rows_read, rows_written, rows_rejected, rows_duplicate, rows_corrected, rows_imputed,
           data_until, DATEDIFF(MILLISECOND, started_at, finished_at) AS duration_ms, message
    FROM etl.load_log
    WHERE run_id = @run_id
    ORDER BY log_id;
END;
GO
