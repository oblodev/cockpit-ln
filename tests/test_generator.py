"""Tests for the synthetic data generator (milestone 2, generator part).

They check the raw CSV files: reproducibility, master data, allowed channels,
every injected error exactly as often as specified, and that the three insights
are built into the raw data. The rough calculations below only verify the
generator; the real KPIs are computed in T-SQL.
"""

import json
from pathlib import Path

import pandas as pd
import pytest

from generator.generate import generate

START, END = pd.Timestamp("2025-12-01"), pd.Timestamp("2026-11-30")
ALLOWED_CHANNELS = {("AMAZON", "DE"), ("AMAZON", "AT"), ("AMAZON", "NL"), ("OTTO", "DE"), ("BOL", "NL")}
VAT = {"DE": 0.19, "AT": 0.20, "NL": 0.21}
AD_VAT = {"AMAZON": 0.19, "OTTO": 0.19, "BOL": 0.21}
MOCKUP_NAMES = {
    "Trinkflasche Edelstahl 750 ml", "Trinkflasche Edelstahl 500 ml", "Thermobecher 350 ml", "Salzmühle Keramik",
    "Pfeffermühle Keramik", "Käsemesser-Set 3-teilig", "Brotkasten Bambus", "Brotdose Edelstahl",
}
CSV_FILES = ["products", "marketplace_orders", "marketplace_settlements", "inventory_snapshots", "ad_spend",
             "returns", "accounting_revenue", "sales_plan"]


@pytest.fixture(scope="session")
def output_dirs(tmp_path_factory) -> tuple[Path, Path]:
    first, second = tmp_path_factory.mktemp("run1"), tmp_path_factory.mktemp("run2")
    generate(first)
    generate(second)
    return first, second


@pytest.fixture(scope="session")
def data(output_dirs) -> dict:
    out = output_dirs[0]
    ids = {"order_id": str}
    d = {name: pd.read_csv(out / f"{name}.csv", dtype=ids if "order" in name or name == "returns" else None)
         for name in CSV_FILES}
    d["errors"] = {e["check"]: e for e in json.loads((out / "injected_errors.json").read_text())["errors"]}

    orders = d["marketplace_orders"]
    day = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
    for mp, fmt in {"AMAZON": "%Y-%m-%dT%H:%M:%SZ", "OTTO": "%d.%m.%Y %H:%M", "BOL": "%d-%m-%Y"}.items():
        mask = orders["marketplace"] == mp
        day[mask] = pd.to_datetime(orders.loc[mask, "order_date"], format=fmt).dt.normalize()
    d["orders_raw"] = orders.assign(day=day)

    # Cleaned view for cross-checks: duplicates removed, outlier price corrected.
    clean = d["orders_raw"].drop_duplicates().copy()
    outlier = d["errors"]["price_outlier"]
    clean.loc[clean["order_id"] == outlier["order_id"], "item_price_gross"] = outlier["correct_price"]
    d["orders"] = clean
    d["returns"]["day"] = pd.to_datetime(d["returns"]["return_date"])
    return d


# ---------------------------------------------------------------- basics


def test_same_seed_gives_identical_files(output_dirs):
    first, second = output_dirs
    for name in [*CSV_FILES, "injected_errors"]:
        suffix = ".json" if name == "injected_errors" else ".csv"
        assert (first / f"{name}{suffix}").read_bytes() == (second / f"{name}{suffix}").read_bytes(), name


def test_twenty_products_with_master_data(data):
    products = data["products"]
    assert len(products) == 20 and products["sku"].is_unique
    assert MOCKUP_NAMES <= set(products["product_name"])
    assert list(products.columns) == ["sku", "product_name", "product_group", "size", "material",
                                      "purchase_price_net", "list_price_gross", "lead_time_days"]
    assert (products["purchase_price_net"] < products["list_price_gross"] / 1.21).all()


def test_only_allowed_marketplace_country_combinations(data):
    orders = data["orders_raw"]
    assert set(zip(orders["marketplace"], orders["ship_country"])) == ALLOWED_CHANNELS
    assert set(orders["currency"]) == {"EUR"}


def test_all_dates_within_period(data):
    assert data["orders_raw"]["day"].between(START, END).all()
    for name, col in [("marketplace_settlements", "posted_date"), ("inventory_snapshots", "snapshot_date"),
                      ("ad_spend", "report_date"), ("returns", "return_date")]:
        assert pd.to_datetime(data[name][col]).between(START, END).all(), name
    months = pd.period_range("2025-12", "2026-11", freq="M").strftime("%Y-%m").tolist()
    for name in ["accounting_revenue", "sales_plan"]:
        assert sorted(data[name]["month"].unique()) == months
        assert len(data[name]) == 36


def test_raw_order_date_format_differs_per_marketplace(data):
    orders = data["orders_raw"]
    patterns = {"AMAZON": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", "OTTO": r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$",
                "BOL": r"^\d{2}-\d{2}-\d{4}$"}
    for mp, pattern in patterns.items():
        assert orders.loc[orders["marketplace"] == mp, "order_date"].str.match(pattern).all(), mp


# ---------------------------------------------------------------- injected errors


def test_injected_errors_manifest_lists_seven_checks(data):
    assert set(data["errors"]) == {"revenue_reconciliation", "payout_reconciliation", "inventory_movement",
                                   "duplicates", "snapshot_gaps", "price_outlier", "freshness"}


def test_exactly_three_duplicate_orders(data):
    orders = data["orders_raw"]
    counts = orders["order_id"].value_counts()
    duplicated = sorted(counts[counts > 1].index)
    assert duplicated == sorted(data["errors"]["duplicates"]["order_ids"])
    assert (counts[counts > 1] == 2).all()
    assert orders[orders["order_id"].isin(duplicated)].duplicated(keep=False).all()  # exact copies


def test_exactly_one_price_outlier(data):
    orders = data["orders_raw"].merge(data["products"][["sku", "list_price_gross"]], on="sku")
    ratio = orders["item_price_gross"] / orders["list_price_gross"]
    outliers = orders[(ratio > 2) | (ratio < 0.5)]
    assert len(outliers) == 1
    row, expected = outliers.iloc[0], data["errors"]["price_outlier"]
    assert row["order_id"] == expected["order_id"] and row["item_price_gross"] == 1999.00


def test_exactly_two_snapshot_gaps(data):
    present = set(data["inventory_snapshots"]["snapshot_date"])
    all_days = set(pd.date_range(START, END).strftime("%Y-%m-%d"))
    assert sorted(all_days - present) == data["errors"]["snapshot_gaps"]["dates"]
    assert (data["inventory_snapshots"].groupby("snapshot_date").size() == 20).all()


def test_exactly_one_unexplained_inventory_drop(data):
    inv = data["inventory_snapshots"].assign(day=lambda f: pd.to_datetime(f["snapshot_date"]))
    inv = inv.sort_values(["sku", "day"])
    inv["prev_qty"] = inv.groupby("sku")["quantity_on_hand"].shift()
    inv["prev_day"] = inv.groupby("sku")["day"].shift()
    pairs = inv[inv["prev_day"] == inv["day"] - pd.Timedelta(days=1)]  # consecutive days only
    sold = data["orders"].groupby(["sku", "day"])["quantity"].sum().rename("sold").reset_index()
    pairs = pairs.merge(sold, on=["sku", "day"], how="left").fillna({"sold": 0})
    drops = pairs[pairs["prev_qty"] - pairs["quantity_on_hand"] > pairs["sold"]]
    expected = data["errors"]["inventory_movement"]
    assert len(drops) == 1
    assert drops.iloc[0]["sku"] == expected["sku"] and drops.iloc[0]["day"] == pd.Timestamp(expected["date"])
    assert (inv["quantity_on_hand"] >= 0).all()


def test_exactly_one_order_without_commission(data):
    orders, st = data["orders"], data["marketplace_settlements"]
    order_rows = st[st["transaction_type"] == "Order"]
    per_order = order_rows.pivot_table(index="order_id", columns="amount_type", values="amount", aggfunc="sum")
    per_order = per_order.reindex(orders["order_id"])
    assert per_order["ItemPrice"].notna().all()
    missing = per_order.index[per_order["Commission"].isna()].tolist()
    assert missing == [data["errors"]["payout_reconciliation"]["order_id"]]
    assert missing[0].startswith("302-")  # an Amazon order
    gross = (orders["quantity"] * orders["item_price_gross"]).round(2).to_numpy()
    assert (per_order["ItemPrice"].round(2).to_numpy() == gross).all()  # payout matches for all clean orders
    amazon = orders.loc[orders["marketplace"] == "AMAZON", "order_id"]
    bol = orders.loc[orders["marketplace"] == "BOL", "order_id"]
    assert per_order.loc[amazon, "FulfillmentFee"].notna().all()
    assert per_order.loc[bol, "ShippingFee"].notna().all()


def test_exactly_one_revenue_month_outside_tolerance(data):
    orders, returns = data["orders"], data["returns"]
    sales = (orders["quantity"] * orders["item_price_gross"] / (1 + orders["ship_country"].map(VAT))).groupby(
        [orders["day"].dt.strftime("%Y-%m"), orders["marketplace"]]).sum()
    ret = returns.merge(orders[["order_id", "item_price_gross", "ship_country"]], on="order_id")
    refunds = (ret["quantity"] * ret["item_price_gross"] / (1 + ret["ship_country"].map(VAT))).groupby(
        [ret["day"].dt.strftime("%Y-%m"), ret["marketplace"]]).sum()
    marketplace_net = sales.sub(refunds, fill_value=0)
    accounting = data["accounting_revenue"].set_index(["month", "marketplace"])["net_revenue"]
    deviation = accounting / marketplace_net.reindex(accounting.index) - 1
    off = deviation[deviation.abs() > 0.01]
    expected = data["errors"]["revenue_reconciliation"]
    assert list(off.index) == [(expected["month"], expected["marketplace"])]
    assert off.iloc[0] == pytest.approx(-0.04, abs=0.001)


def test_only_bol_ad_data_is_stale(data):
    last = {
        "orders": data["orders_raw"]["day"].max(),
        "settlements": pd.Timestamp(data["marketplace_settlements"]["posted_date"].max()),
        "inventory": pd.Timestamp(data["inventory_snapshots"]["snapshot_date"].max()),
        "returns": data["returns"]["day"].max(),
    }
    assert all(day == END for day in last.values()), last
    ads_last = data["ad_spend"].groupby("marketplace")["report_date"].max()
    assert ads_last.to_dict() == {"AMAZON": "2026-11-30", "BOL": "2026-11-27", "OTTO": "2026-11-30"}


# ---------------------------------------------------------------- insights


def test_bread_box_bamboo_bol_returns_transport_damage(data):
    orders, returns = data["orders"], data["returns"]
    for mp in ["AMAZON", "OTTO", "BOL"]:
        sold = orders.loc[(orders["sku"] == "BK-BA") & (orders["marketplace"] == mp), "quantity"].sum()
        ret = returns[(returns["sku"] == "BK-BA") & (returns["marketplace"] == mp)]
        rate = ret["quantity"].sum() / sold
        if mp == "BOL":
            assert 0.25 <= rate <= 0.35
            assert ret["reason"].value_counts().index[0] == "Beschädigt angekommen"
            assert (ret["condition"] == "damaged").mean() > 0.6
        else:
            assert rate < 0.10


def test_bread_box_bamboo_rough_margin_negative_only_on_bol(data):
    """Rough check of the generator calibration (the real KPI is computed in T-SQL)."""
    orders, returns, st = data["orders"], data["returns"], data["marketplace_settlements"]
    purchase = data["products"].set_index("sku").loc["BK-BA", "purchase_price_net"]
    for mp, expect_negative in [("AMAZON", False), ("OTTO", False), ("BOL", True)]:
        o = orders[(orders["sku"] == "BK-BA") & (orders["marketplace"] == mp)]
        r = returns[(returns["sku"] == "BK-BA") & (returns["marketplace"] == mp)].merge(
            o[["order_id", "item_price_gross", "ship_country"]], on="order_id")
        revenue = (o["quantity"] * o["item_price_gross"] / (1 + o["ship_country"].map(VAT))).sum() - (
            r["quantity"] * r["item_price_gross"] / (1 + r["ship_country"].map(VAT))).sum()
        goods = purchase * (o["quantity"].sum() - r["quantity"].sum())
        write_off = purchase * r.loc[r["condition"] == "damaged", "quantity"].sum()
        fees = -st[st["order_id"].isin(o["order_id"]) & (st["amount_type"] != "ItemPrice")]["amount"].sum()
        ads = data["ad_spend"].query("sku == 'BK-BA' and marketplace == @mp")["spend"].sum()
        margin = revenue - goods - write_off - fees - r["return_shipping_cost"].sum() - ads
        assert (margin < 0) == expect_negative, (mp, round(margin))


def test_bottle_750_shortage_at_cut_off(data):
    stock = data["inventory_snapshots"].query("snapshot_date == '2026-11-30' and sku == 'TF-ES-750'")
    orders = data["orders"]
    last_30 = orders[(orders["sku"] == "TF-ES-750") & (orders["day"] > END - pd.Timedelta(days=30))]
    coverage_days = stock["quantity_on_hand"].iloc[0] / (last_30["quantity"].sum() / 30)
    lead_time = data["products"].set_index("sku").loc["TF-ES-750", "lead_time_days"]
    assert 10 <= coverage_days <= 14
    assert lead_time == 21 and coverage_days < lead_time


def test_overstock_for_two_or_three_skus(data):
    stock = data["inventory_snapshots"].query("snapshot_date == '2026-11-30'").set_index("sku")["quantity_on_hand"]
    orders = data["orders"]
    daily = orders[orders["day"] > END - pd.Timedelta(days=30)].groupby("sku")["quantity"].sum() / 30
    coverage = stock / daily
    assert 2 <= (coverage > 180).sum() <= 3
    assert (coverage < 30).sum() == 1  # only TF-ES-750


def test_thermo_cup_autumn_campaign_acos_too_high(data):
    ads = data["ad_spend"]
    camp = ads.groupby(["marketplace", "campaign_name"]).agg(spend=("spend", "sum"), gross=("ad_sales_gross", "sum"))
    camp["ratio"] = camp["spend"] / (camp["gross"] / (1 + camp.index.get_level_values(0).map(AD_VAT)))
    autumn = camp.loc[("AMAZON", "Thermobecher Herbst"), "ratio"]
    assert 0.45 <= autumn <= 0.50
    others = camp.drop(("AMAZON", "Thermobecher Herbst"))["ratio"]
    assert (others <= 0.25).mean() >= 0.8 and (others <= 0.30).all()
