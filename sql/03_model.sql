/*
    03_model.sql
    Master data (dim) and cleaned facts (core) with proper types, primary keys
    and foreign keys.

    - Static master data (countries, marketplaces, sales channels) is kept in sync
      here with MERGE. dim.product and dim.shipping_rate are loaded by etl from stg.
    - dim.date is a calendar from 2025-12-01 to 2026-12-31 (gap check, month reports).
    - core tables are filled by the etl procedures (milestone 2, B4).
    Idempotent: tables are created only if missing; MERGE and the calendar fill
    only add or update what differs.
*/

USE DatenCockpit;
GO

/* ------------------------------------------------------------------ dim */

-- One row = one delivery country with its VAT rate.
IF OBJECT_ID(N'dim.country', N'U') IS NULL
CREATE TABLE dim.country (
    country_code char(2)      NOT NULL CONSTRAINT PK_dim_country PRIMARY KEY,
    country_name nvarchar(50) NOT NULL,
    vat_rate     decimal(5, 4) NOT NULL CONSTRAINT CK_dim_country_vat_rate CHECK (vat_rate >= 0 AND vat_rate < 1)
);
GO

-- One row = one marketplace. fulfillment_model: who ships (marketplace = fee in the
-- settlement, seller = flat rate per parcel from dim.shipping_rate).
-- ad_vat_country: VAT country for net ad sales (Amazon campaigns run on amazon.de).
IF OBJECT_ID(N'dim.marketplace', N'U') IS NULL
CREATE TABLE dim.marketplace (
    marketplace_code  varchar(10)  NOT NULL CONSTRAINT PK_dim_marketplace PRIMARY KEY,
    marketplace_name  nvarchar(50) NOT NULL,
    fulfillment_model varchar(20)  NOT NULL
        CONSTRAINT CK_dim_marketplace_fulfillment_model CHECK (fulfillment_model IN ('marketplace', 'seller')),
    ad_vat_country    char(2)      NOT NULL
        CONSTRAINT FK_dim_marketplace_ad_vat_country REFERENCES dim.country (country_code)
);
GO

-- One row = one allowed combination of marketplace and delivery country (country = delivery country).
IF OBJECT_ID(N'dim.sales_channel', N'U') IS NULL
CREATE TABLE dim.sales_channel (
    marketplace_code varchar(10)  NOT NULL CONSTRAINT FK_dim_sales_channel_marketplace REFERENCES dim.marketplace (marketplace_code),
    country_code     char(2)      NOT NULL CONSTRAINT FK_dim_sales_channel_country REFERENCES dim.country (country_code),
    site             nvarchar(50) NOT NULL,
    CONSTRAINT PK_dim_sales_channel PRIMARY KEY (marketplace_code, country_code)
);
GO

-- One row = one product (SKU). Loaded by etl from stg.products.
IF OBJECT_ID(N'dim.product', N'U') IS NULL
CREATE TABLE dim.product (
    sku                varchar(20)    NOT NULL CONSTRAINT PK_dim_product PRIMARY KEY,
    product_name       nvarchar(100)  NOT NULL,
    product_group      nvarchar(50)   NOT NULL,
    size               nvarchar(20)   NOT NULL,
    material           nvarchar(50)   NOT NULL,
    purchase_price_net decimal(18, 2) NOT NULL,
    list_price_gross   decimal(18, 2) NOT NULL,
    lead_time_days     int            NOT NULL,
    parcel_class       varchar(10)    NOT NULL
        CONSTRAINT CK_dim_product_parcel_class CHECK (parcel_class IN ('standard', 'bulky'))
);
GO

-- One row = flat shipping cost per parcel for one marketplace and parcel class
-- (seller-fulfilled marketplaces only). Loaded by etl from stg.shipping_rates.
IF OBJECT_ID(N'dim.shipping_rate', N'U') IS NULL
CREATE TABLE dim.shipping_rate (
    marketplace_code         varchar(10)    NOT NULL
        CONSTRAINT FK_dim_shipping_rate_marketplace REFERENCES dim.marketplace (marketplace_code),
    parcel_class             varchar(10)    NOT NULL
        CONSTRAINT CK_dim_shipping_rate_parcel_class CHECK (parcel_class IN ('standard', 'bulky')),
    shipping_cost_per_parcel decimal(18, 2) NOT NULL,
    CONSTRAINT PK_dim_shipping_rate PRIMARY KEY (marketplace_code, parcel_class)
);
GO

-- One row = one calendar day.
IF OBJECT_ID(N'dim.date', N'U') IS NULL
CREATE TABLE dim.date (
    calendar_date  date        NOT NULL CONSTRAINT PK_dim_date PRIMARY KEY,
    year_number    smallint    NOT NULL,
    quarter_number tinyint     NOT NULL,
    month_number   tinyint     NOT NULL,
    month_key      char(7)     NOT NULL,  -- 'YYYY-MM'
    month_start    date        NOT NULL,
    day_of_month   tinyint     NOT NULL,
    iso_weekday    tinyint     NOT NULL,  -- 1 = Monday ... 7 = Sunday
    weekday_name   nvarchar(10) NOT NULL,
    is_weekend     bit         NOT NULL
);
GO

/* ------------------------------------------------------------------ static master data */

MERGE dim.country AS target
USING (VALUES
    ('DE', N'Deutschland', 0.1900),
    ('AT', N'Österreich',  0.2000),
    ('NL', N'Niederlande', 0.2100)
) AS source (country_code, country_name, vat_rate)
ON target.country_code = source.country_code
WHEN MATCHED AND (target.country_name <> source.country_name OR target.vat_rate <> source.vat_rate) THEN
    UPDATE SET country_name = source.country_name, vat_rate = source.vat_rate
WHEN NOT MATCHED BY TARGET THEN
    INSERT (country_code, country_name, vat_rate) VALUES (source.country_code, source.country_name, source.vat_rate)
WHEN NOT MATCHED BY SOURCE THEN
    DELETE;
GO

MERGE dim.marketplace AS target
USING (VALUES
    ('AMAZON', N'Amazon',  'marketplace', 'DE'),
    ('OTTO',   N'Otto',    'seller',      'DE'),
    ('BOL',    N'bol.com', 'marketplace', 'NL')
) AS source (marketplace_code, marketplace_name, fulfillment_model, ad_vat_country)
ON target.marketplace_code = source.marketplace_code
WHEN MATCHED AND (target.marketplace_name <> source.marketplace_name
                  OR target.fulfillment_model <> source.fulfillment_model
                  OR target.ad_vat_country <> source.ad_vat_country) THEN
    UPDATE SET marketplace_name = source.marketplace_name,
               fulfillment_model = source.fulfillment_model,
               ad_vat_country = source.ad_vat_country
WHEN NOT MATCHED BY TARGET THEN
    INSERT (marketplace_code, marketplace_name, fulfillment_model, ad_vat_country)
    VALUES (source.marketplace_code, source.marketplace_name, source.fulfillment_model, source.ad_vat_country)
WHEN NOT MATCHED BY SOURCE THEN
    DELETE;
GO

MERGE dim.sales_channel AS target
USING (VALUES
    ('AMAZON', 'DE', N'amazon.de'),
    ('AMAZON', 'AT', N'amazon.de'),
    ('AMAZON', 'NL', N'amazon.nl'),
    ('OTTO',   'DE', N'otto.de'),
    ('BOL',    'NL', N'bol.com')
) AS source (marketplace_code, country_code, site)
ON target.marketplace_code = source.marketplace_code AND target.country_code = source.country_code
WHEN MATCHED AND target.site <> source.site THEN
    UPDATE SET site = source.site
WHEN NOT MATCHED BY TARGET THEN
    INSERT (marketplace_code, country_code, site) VALUES (source.marketplace_code, source.country_code, source.site)
WHEN NOT MATCHED BY SOURCE THEN
    DELETE;
GO

-- Calendar 2025-12-01 .. 2026-12-31: insert missing days only.
-- iso_weekday does not depend on SET DATEFIRST (1900-01-01 was a Monday).
INSERT INTO dim.date (calendar_date, year_number, quarter_number, month_number, month_key, month_start,
                      day_of_month, iso_weekday, weekday_name, is_weekend)
SELECT d.calendar_date,
       YEAR(d.calendar_date),
       DATEPART(QUARTER, d.calendar_date),
       MONTH(d.calendar_date),
       CONVERT(char(7), d.calendar_date, 126),
       DATEFROMPARTS(YEAR(d.calendar_date), MONTH(d.calendar_date), 1),
       DAY(d.calendar_date),
       w.iso_weekday,
       CHOOSE(w.iso_weekday, N'Montag', N'Dienstag', N'Mittwoch', N'Donnerstag', N'Freitag', N'Samstag', N'Sonntag'),
       CASE WHEN w.iso_weekday >= 6 THEN 1 ELSE 0 END
FROM (
    SELECT DATEADD(DAY, s.value, CAST('2025-12-01' AS date)) AS calendar_date
    FROM GENERATE_SERIES(0, DATEDIFF(DAY, '2025-12-01', '2026-12-31')) AS s
) AS d
CROSS APPLY (SELECT DATEDIFF(DAY, '1900-01-01', d.calendar_date) % 7 + 1 AS iso_weekday) AS w
WHERE NOT EXISTS (SELECT 1 FROM dim.date AS existing WHERE existing.calendar_date = d.calendar_date);
GO

/* ------------------------------------------------------------------ core */

-- One row = one order line (one SKU in one order), without duplicates, price checked.
-- price_corrected = 1 if etl corrected an outlier price (e.g. 1999 instead of 19.99).
IF OBJECT_ID(N'core.order_line', N'U') IS NULL
CREATE TABLE core.order_line (
    order_id         varchar(30)    NOT NULL,
    sku              varchar(20)    NOT NULL CONSTRAINT FK_core_order_line_product REFERENCES dim.product (sku),
    order_date       date           NOT NULL CONSTRAINT FK_core_order_line_date REFERENCES dim.date (calendar_date),
    marketplace_code varchar(10)    NOT NULL,
    country_code     char(2)        NOT NULL,
    quantity         int            NOT NULL CONSTRAINT CK_core_order_line_quantity CHECK (quantity > 0),
    unit_price_gross decimal(18, 2) NOT NULL,
    vat_rate         decimal(5, 4)  NOT NULL,
    revenue_gross    decimal(18, 2) NOT NULL,
    revenue_net      decimal(18, 2) NOT NULL,
    currency         char(3)        NOT NULL,
    price_corrected  bit            NOT NULL CONSTRAINT DF_core_order_line_price_corrected DEFAULT 0,
    loaded_at        datetime2(3)   NOT NULL CONSTRAINT DF_core_order_line_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_core_order_line PRIMARY KEY (order_id, sku),
    CONSTRAINT FK_core_order_line_sales_channel FOREIGN KEY (marketplace_code, country_code)
        REFERENCES dim.sales_channel (marketplace_code, country_code)
);
GO

-- One row = one amount of one transaction in a marketplace settlement
-- (e.g. ItemPrice, Commission or FulfillmentFee of an order or refund).
IF OBJECT_ID(N'core.settlement_line', N'U') IS NULL
CREATE TABLE core.settlement_line (
    settlement_id    varchar(30)    NOT NULL,
    order_id         varchar(30)    NOT NULL,
    transaction_type varchar(10)    NOT NULL
        CONSTRAINT CK_core_settlement_line_transaction_type CHECK (transaction_type IN ('Order', 'Refund')),
    amount_type      varchar(30)    NOT NULL,
    marketplace_code varchar(10)    NOT NULL
        CONSTRAINT FK_core_settlement_line_marketplace REFERENCES dim.marketplace (marketplace_code),
    posted_date      date           NOT NULL CONSTRAINT FK_core_settlement_line_date REFERENCES dim.date (calendar_date),
    amount           decimal(18, 2) NOT NULL,
    loaded_at        datetime2(3)   NOT NULL CONSTRAINT DF_core_settlement_line_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_core_settlement_line PRIMARY KEY (settlement_id, order_id, transaction_type, amount_type)
);
GO

-- One row = stock of one SKU at the end of one day. is_imputed = 1: the day was
-- missing in the source and etl carried the previous day's stock forward.
IF OBJECT_ID(N'core.inventory_snapshot', N'U') IS NULL
CREATE TABLE core.inventory_snapshot (
    snapshot_date    date         NOT NULL CONSTRAINT FK_core_inventory_snapshot_date REFERENCES dim.date (calendar_date),
    sku              varchar(20)  NOT NULL CONSTRAINT FK_core_inventory_snapshot_product REFERENCES dim.product (sku),
    quantity_on_hand int          NOT NULL CONSTRAINT CK_core_inventory_snapshot_quantity CHECK (quantity_on_hand >= 0),
    is_imputed       bit          NOT NULL CONSTRAINT DF_core_inventory_snapshot_is_imputed DEFAULT 0,
    loaded_at        datetime2(3) NOT NULL CONSTRAINT DF_core_inventory_snapshot_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_core_inventory_snapshot PRIMARY KEY (snapshot_date, sku)
);
GO

-- Upgrade for databases created before is_imputed existed (B2).
IF COL_LENGTH(N'core.inventory_snapshot', N'is_imputed') IS NULL
    ALTER TABLE core.inventory_snapshot
        ADD is_imputed bit NOT NULL CONSTRAINT DF_core_inventory_snapshot_is_imputed DEFAULT 0;
GO

-- One row = advertising of one campaign for one SKU on one day.
IF OBJECT_ID(N'core.ad_daily', N'U') IS NULL
CREATE TABLE core.ad_daily (
    report_date      date           NOT NULL CONSTRAINT FK_core_ad_daily_date REFERENCES dim.date (calendar_date),
    marketplace_code varchar(10)    NOT NULL CONSTRAINT FK_core_ad_daily_marketplace REFERENCES dim.marketplace (marketplace_code),
    campaign_name    nvarchar(100)  NOT NULL,
    sku              varchar(20)    NOT NULL CONSTRAINT FK_core_ad_daily_product REFERENCES dim.product (sku),
    impressions      int            NOT NULL,
    clicks           int            NOT NULL,
    spend            decimal(18, 2) NOT NULL,
    ad_sales_gross   decimal(18, 2) NOT NULL,
    vat_rate         decimal(5, 4)  NOT NULL,
    ad_sales_net     decimal(18, 2) NOT NULL,
    loaded_at        datetime2(3)   NOT NULL CONSTRAINT DF_core_ad_daily_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_core_ad_daily PRIMARY KEY (report_date, marketplace_code, campaign_name, sku)
);
GO

-- One row = one return (one SKU of one order). Refund amounts and the delivery
-- country are taken from the order line by etl.
IF OBJECT_ID(N'core.return_line', N'U') IS NULL
CREATE TABLE core.return_line (
    return_id            varchar(30)    NOT NULL CONSTRAINT PK_core_return_line PRIMARY KEY,
    order_id             varchar(30)    NOT NULL,
    return_date          date           NOT NULL CONSTRAINT FK_core_return_line_date REFERENCES dim.date (calendar_date),
    marketplace_code     varchar(10)    NOT NULL,
    country_code         char(2)        NOT NULL,
    sku                  varchar(20)    NOT NULL CONSTRAINT FK_core_return_line_product REFERENCES dim.product (sku),
    quantity             int            NOT NULL CONSTRAINT CK_core_return_line_quantity CHECK (quantity > 0),
    reason               nvarchar(100)  NOT NULL,
    item_condition       varchar(20)    NOT NULL
        CONSTRAINT CK_core_return_line_item_condition CHECK (item_condition IN ('resellable', 'damaged')),
    return_shipping_cost decimal(18, 2) NOT NULL,
    vat_rate             decimal(5, 4)  NOT NULL,
    refund_gross         decimal(18, 2) NOT NULL,
    refund_net           decimal(18, 2) NOT NULL,
    loaded_at            datetime2(3)   NOT NULL CONSTRAINT DF_core_return_line_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT FK_core_return_line_sales_channel FOREIGN KEY (marketplace_code, country_code)
        REFERENCES dim.sales_channel (marketplace_code, country_code)
);
GO

-- One row = net revenue booked by accounting for one month and marketplace.
IF OBJECT_ID(N'core.accounting_revenue', N'U') IS NULL
CREATE TABLE core.accounting_revenue (
    month_start      date           NOT NULL CONSTRAINT FK_core_accounting_revenue_date REFERENCES dim.date (calendar_date),
    marketplace_code varchar(10)    NOT NULL
        CONSTRAINT FK_core_accounting_revenue_marketplace REFERENCES dim.marketplace (marketplace_code),
    net_revenue      decimal(18, 2) NOT NULL,
    loaded_at        datetime2(3)   NOT NULL CONSTRAINT DF_core_accounting_revenue_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_core_accounting_revenue PRIMARY KEY (month_start, marketplace_code),
    CONSTRAINT CK_core_accounting_revenue_month_start CHECK (DAY(month_start) = 1)
);
GO

-- One row = planned net revenue and contribution margin for one month and marketplace.
IF OBJECT_ID(N'core.sales_plan', N'U') IS NULL
CREATE TABLE core.sales_plan (
    month_start                 date           NOT NULL CONSTRAINT FK_core_sales_plan_date REFERENCES dim.date (calendar_date),
    marketplace_code            varchar(10)    NOT NULL
        CONSTRAINT FK_core_sales_plan_marketplace REFERENCES dim.marketplace (marketplace_code),
    planned_net_revenue         decimal(18, 2) NOT NULL,
    planned_contribution_margin decimal(18, 2) NOT NULL,
    loaded_at                   datetime2(3)   NOT NULL CONSTRAINT DF_core_sales_plan_loaded_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_core_sales_plan PRIMARY KEY (month_start, marketplace_code),
    CONSTRAINT CK_core_sales_plan_month_start CHECK (DAY(month_start) = 1)
);
GO

/* ------------------------------------------------------------------ etl */

-- Run number shared by all steps of one etl run.
IF OBJECT_ID(N'etl.seq_run_id', N'SO') IS NULL
    CREATE SEQUENCE etl.seq_run_id AS int START WITH 1 INCREMENT BY 1;
GO

-- One row = one step of one etl run (one procedure call), written by etl.usp_log_start / usp_log_finish.
-- rows_written = rows in the target after the step; rows_read - rows_rejected - rows_duplicate
-- + rows_imputed = rows_written for the core tables. data_until = latest business date in the target
-- (basis for the freshness check in qa).
IF OBJECT_ID(N'etl.load_log', N'U') IS NULL
CREATE TABLE etl.load_log (
    log_id         int IDENTITY(1, 1) NOT NULL CONSTRAINT PK_etl_load_log PRIMARY KEY,
    run_id         int            NOT NULL,
    step_name      nvarchar(128)  NOT NULL,
    target_table   nvarchar(128)  NULL,
    started_at     datetime2(3)   NOT NULL,
    finished_at    datetime2(3)   NULL,
    status         varchar(10)    NOT NULL
        CONSTRAINT CK_etl_load_log_status CHECK (status IN ('running', 'success', 'error')),
    rows_read      int            NULL,
    rows_written   int            NULL,
    rows_rejected  int            NULL,
    rows_duplicate int            NULL,
    rows_corrected int            NULL,
    rows_imputed   int            NULL,
    data_until     date           NULL,
    message        nvarchar(2000) NULL
);
GO
