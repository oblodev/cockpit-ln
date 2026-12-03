/*
    02_staging.sql
    Staging tables: one table per generator CSV, data exactly "as delivered".

    - All business columns are NVARCHAR: dates and amounts arrive as text in the
      format of each source. Typing and cleaning happen visibly in etl (TRY_CONVERT etc.),
      and a wrong value never makes a load fail.
    - No primary key on business keys: duplicates must be able to arrive, the qa
      checks find them. Only a technical identity key (stg_id).
    - loaded_at and source_file record when and from which file a row was loaded
      (used by the freshness check).
    Idempotent: each table is created only if it does not exist yet, so loaded
    data survives a second run of db-init.sh.
*/

USE DatenCockpit;
GO

-- Product master data (products.csv)
IF OBJECT_ID(N'stg.products', N'U') IS NULL
CREATE TABLE stg.products (
    stg_id             bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_products PRIMARY KEY,
    sku                nvarchar(50)  NULL,
    product_name       nvarchar(200) NULL,
    product_group      nvarchar(100) NULL,
    size               nvarchar(50)  NULL,
    material           nvarchar(100) NULL,
    purchase_price_net nvarchar(50)  NULL,
    list_price_gross   nvarchar(50)  NULL,
    lead_time_days     nvarchar(50)  NULL,
    parcel_class       nvarchar(50)  NULL,
    loaded_at          datetime2(3)  NOT NULL CONSTRAINT DF_stg_products_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file        nvarchar(260) NOT NULL
);
GO

-- Flat shipping cost per parcel for seller-fulfilled marketplaces (shipping_rates.csv)
IF OBJECT_ID(N'stg.shipping_rates', N'U') IS NULL
CREATE TABLE stg.shipping_rates (
    stg_id                   bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_shipping_rates PRIMARY KEY,
    marketplace              nvarchar(50)  NULL,
    parcel_class             nvarchar(50)  NULL,
    shipping_cost_per_parcel nvarchar(50)  NULL,
    loaded_at                datetime2(3)  NOT NULL CONSTRAINT DF_stg_shipping_rates_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file              nvarchar(260) NOT NULL
);
GO

-- Order report lines (marketplace_orders.csv); order_date format differs per marketplace
IF OBJECT_ID(N'stg.marketplace_orders', N'U') IS NULL
CREATE TABLE stg.marketplace_orders (
    stg_id           bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_marketplace_orders PRIMARY KEY,
    order_id         nvarchar(50)  NULL,
    order_date       nvarchar(50)  NULL,
    marketplace      nvarchar(50)  NULL,
    ship_country     nvarchar(50)  NULL,
    sku              nvarchar(50)  NULL,
    quantity         nvarchar(50)  NULL,
    item_price_gross nvarchar(50)  NULL,
    currency         nvarchar(10)  NULL,
    loaded_at        datetime2(3)  NOT NULL CONSTRAINT DF_stg_marketplace_orders_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file      nvarchar(260) NOT NULL
);
GO

-- Settlement report lines (marketplace_settlements.csv); signs as in the report
IF OBJECT_ID(N'stg.marketplace_settlements', N'U') IS NULL
CREATE TABLE stg.marketplace_settlements (
    stg_id           bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_marketplace_settlements PRIMARY KEY,
    settlement_id    nvarchar(50)  NULL,
    marketplace      nvarchar(50)  NULL,
    posted_date      nvarchar(50)  NULL,
    order_id         nvarchar(50)  NULL,
    transaction_type nvarchar(50)  NULL,
    amount_type      nvarchar(50)  NULL,
    amount           nvarchar(50)  NULL,
    loaded_at        datetime2(3)  NOT NULL CONSTRAINT DF_stg_marketplace_settlements_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file      nvarchar(260) NOT NULL
);
GO

-- Daily stock per SKU, one warehouse (inventory_snapshots.csv)
IF OBJECT_ID(N'stg.inventory_snapshots', N'U') IS NULL
CREATE TABLE stg.inventory_snapshots (
    stg_id           bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_inventory_snapshots PRIMARY KEY,
    snapshot_date    nvarchar(50)  NULL,
    sku              nvarchar(50)  NULL,
    quantity_on_hand nvarchar(50)  NULL,
    loaded_at        datetime2(3)  NOT NULL CONSTRAINT DF_stg_inventory_snapshots_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file      nvarchar(260) NOT NULL
);
GO

-- Daily advertising data per campaign and SKU (ad_spend.csv)
IF OBJECT_ID(N'stg.ad_spend', N'U') IS NULL
CREATE TABLE stg.ad_spend (
    stg_id         bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_ad_spend PRIMARY KEY,
    report_date    nvarchar(50)  NULL,
    marketplace    nvarchar(50)  NULL,
    campaign_name  nvarchar(200) NULL,
    sku            nvarchar(50)  NULL,
    impressions    nvarchar(50)  NULL,
    clicks         nvarchar(50)  NULL,
    spend          nvarchar(50)  NULL,
    ad_sales_gross nvarchar(50)  NULL,
    loaded_at      datetime2(3)  NOT NULL CONSTRAINT DF_stg_ad_spend_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file    nvarchar(260) NOT NULL
);
GO

-- Returns (returns.csv)
IF OBJECT_ID(N'stg.returns', N'U') IS NULL
CREATE TABLE stg.returns (
    stg_id               bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_returns PRIMARY KEY,
    return_id            nvarchar(50)  NULL,
    order_id             nvarchar(50)  NULL,
    return_date          nvarchar(50)  NULL,
    marketplace          nvarchar(50)  NULL,
    sku                  nvarchar(50)  NULL,
    quantity             nvarchar(50)  NULL,
    reason               nvarchar(200) NULL,
    condition            nvarchar(50)  NULL,
    return_shipping_cost nvarchar(50)  NULL,
    loaded_at            datetime2(3)  NOT NULL CONSTRAINT DF_stg_returns_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file          nvarchar(260) NOT NULL
);
GO

-- Net revenue per month and marketplace booked by accounting (accounting_revenue.csv)
IF OBJECT_ID(N'stg.accounting_revenue', N'U') IS NULL
CREATE TABLE stg.accounting_revenue (
    stg_id      bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_accounting_revenue PRIMARY KEY,
    month       nvarchar(50)  NULL,
    marketplace nvarchar(50)  NULL,
    net_revenue nvarchar(50)  NULL,
    loaded_at   datetime2(3)  NOT NULL CONSTRAINT DF_stg_accounting_revenue_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file nvarchar(260) NOT NULL
);
GO

-- Plan per month and marketplace (sales_plan.csv)
IF OBJECT_ID(N'stg.sales_plan', N'U') IS NULL
CREATE TABLE stg.sales_plan (
    stg_id                      bigint IDENTITY(1, 1) NOT NULL CONSTRAINT PK_stg_sales_plan PRIMARY KEY,
    month                       nvarchar(50)  NULL,
    marketplace                 nvarchar(50)  NULL,
    planned_net_revenue         nvarchar(50)  NULL,
    planned_contribution_margin nvarchar(50)  NULL,
    loaded_at                   datetime2(3)  NOT NULL CONSTRAINT DF_stg_sales_plan_loaded_at DEFAULT SYSUTCDATETIME(),
    source_file                 nvarchar(260) NOT NULL
);
GO
