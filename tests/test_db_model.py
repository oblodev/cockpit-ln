"""Checks the table structure after scripts/db-init.sh: all tables exist, stg tables
carry the load metadata, core tables have keys, and the static master data is correct."""

from decimal import Decimal

import pytest

STG_TABLES = {"products", "shipping_rates", "marketplace_orders", "marketplace_settlements", "inventory_snapshots",
              "ad_spend", "returns", "accounting_revenue", "sales_plan"}
DIM_TABLES = {"country", "marketplace", "sales_channel", "product", "shipping_rate", "date"}
CORE_TABLES = {"order_line", "settlement_line", "inventory_snapshot", "ad_daily", "return_line",
               "accounting_revenue", "sales_plan"}


def tables(conn, schema: str) -> set[str]:
    rows = conn.cursor().execute(
        "SELECT t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id WHERE s.name = ?", schema
    ).fetchall()
    return {row.name for row in rows}


@pytest.mark.parametrize("schema, expected", [("stg", STG_TABLES), ("dim", DIM_TABLES), ("core", CORE_TABLES)])
def test_expected_tables_exist(db_connection, schema, expected):
    missing = expected - tables(db_connection, schema)
    assert not missing, f"Fehlende Tabellen in {schema}: {sorted(missing)} – scripts/db-init.sh ausführen."


def test_staging_tables_are_text_with_load_metadata_and_no_business_key(db_connection):
    rows = db_connection.cursor().execute("""
        SELECT t.name AS table_name, c.name AS column_name, ty.name AS type_name, c.is_nullable
        FROM sys.tables t
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        JOIN sys.columns c ON c.object_id = t.object_id
        JOIN sys.types ty ON ty.user_type_id = c.user_type_id
        WHERE s.name = 'stg'
    """).fetchall()
    for table in STG_TABLES:
        cols = {r.column_name: r for r in rows if r.table_name == table}
        assert cols["loaded_at"].type_name == "datetime2" and not cols["loaded_at"].is_nullable, table
        assert cols["source_file"].type_name == "nvarchar", table
        business = {name: r.type_name for name, r in cols.items() if name not in {"stg_id", "loaded_at", "source_file"}}
        assert set(business.values()) == {"nvarchar"}, (table, business)  # everything "as delivered"
    pk_columns = db_connection.cursor().execute("""
        SELECT DISTINCT c.name
        FROM sys.indexes i
        JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        JOIN sys.tables t ON t.object_id = i.object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE s.name = 'stg' AND i.is_primary_key = 1
    """).fetchall()
    assert {r.name for r in pk_columns} == {"stg_id"}  # duplicates must be able to arrive


def test_core_tables_have_primary_and_foreign_keys(db_connection):
    rows = db_connection.cursor().execute("""
        SELECT t.name AS table_name,
               (SELECT COUNT(*) FROM sys.key_constraints k WHERE k.parent_object_id = t.object_id AND k.type = 'PK') AS pks,
               (SELECT COUNT(*) FROM sys.foreign_keys f WHERE f.parent_object_id = t.object_id) AS fks
        FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE s.name = 'core'
    """).fetchall()
    for row in rows:
        assert row.pks == 1 and row.fks >= 2, (row.table_name, row.pks, row.fks)


def test_countries_with_vat(db_connection):
    rows = db_connection.cursor().execute("SELECT country_code, country_name, vat_rate FROM dim.country").fetchall()
    assert {(r.country_code, r.country_name, r.vat_rate) for r in rows} == {
        ("DE", "Deutschland", Decimal("0.1900")),
        ("AT", "Österreich", Decimal("0.2000")),
        ("NL", "Niederlande", Decimal("0.2100")),
    }


def test_marketplaces_and_sales_channels(db_connection):
    cur = db_connection.cursor()
    markets = cur.execute("SELECT marketplace_code, fulfillment_model, ad_vat_country FROM dim.marketplace").fetchall()
    assert {(r.marketplace_code, r.fulfillment_model, r.ad_vat_country) for r in markets} == {
        ("AMAZON", "marketplace", "DE"), ("OTTO", "seller", "DE"), ("BOL", "marketplace", "NL")}
    channels = cur.execute("SELECT marketplace_code, country_code FROM dim.sales_channel").fetchall()
    assert {(r.marketplace_code, r.country_code) for r in channels} == {
        ("AMAZON", "DE"), ("AMAZON", "AT"), ("AMAZON", "NL"), ("OTTO", "DE"), ("BOL", "NL")}


def test_calendar_is_complete(db_connection):
    row = db_connection.cursor().execute("""
        SELECT COUNT(*) AS days, MIN(calendar_date) AS first_day, MAX(calendar_date) AS last_day,
               SUM(CASE WHEN calendar_date = '2025-12-01' AND iso_weekday = 1 THEN 1 ELSE 0 END) AS monday_ok
        FROM dim.date
    """).fetchone()
    assert row.days == 396 and str(row.first_day) == "2025-12-01" and str(row.last_day) == "2026-12-31"
    assert row.monday_ok == 1  # 1 December 2025 is a Monday
