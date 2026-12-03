"""Generates the synthetic raw data of Demo Living GmbH (fictitious) as CSV files.

The output looks like reports delivered by marketplaces and accounting: gross
prices, different date formats and a few deliberately injected data errors.
Nothing here computes KPIs; the demand model only uses parameters from config.py.

Usage:  uv run python -m generator [--output DIR]
"""

from __future__ import annotations

import argparse
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from generator import config as C

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "output"

MARKETPLACES = sorted({mp for mp, _ in C.CHANNELS})
PRODUCT_INDEX = {p.sku: i for i, p in enumerate(C.PRODUCTS)}


# ---------------------------------------------------------------- helpers


def money(values):
    """Round to cents, half away from zero (like T-SQL ROUND)."""
    values = np.asarray(values, dtype=float)
    return np.sign(values) * np.floor(np.abs(values) * 100 + 0.5) / 100


def day_index(dates) -> np.ndarray:
    return (pd.to_datetime(pd.Series(dates)) - pd.Timestamp(C.START)).dt.days.to_numpy()


def calendar() -> pd.DatetimeIndex:
    return pd.date_range(C.START, C.END, freq="D")


# ---------------------------------------------------------------- demand and prices


def base_prices() -> np.ndarray:
    """Gross price per (sku, channel) without promotions."""
    prices = np.zeros((len(C.PRODUCTS), len(C.CHANNELS)))
    for s, product in enumerate(C.PRODUCTS):
        for c, (mp, _) in enumerate(C.CHANNELS):
            price = product.list_price_gross - (C.BOL_PRICE_DISCOUNT if mp == "BOL" else 0.0)
            prices[s, c] = C.PRICE_OVERRIDES.get((product.sku, mp), price)
    return prices


def event_factors(days: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """Demand factor and price discount per (day, channel) from sales events."""
    demand = np.ones((len(days), len(C.CHANNELS)))
    discount = np.zeros((len(days), len(C.CHANNELS)))
    for first, last, marketplaces, factor, disc in C.EVENTS:
        in_event = (days >= pd.Timestamp(first)) & (days <= pd.Timestamp(last))
        for c, (mp, _) in enumerate(C.CHANNELS):
            if mp in marketplaces:
                demand[in_event, c] *= factor
                discount[in_event, c] = np.maximum(discount[in_event, c], disc)
    return demand, discount


def daily_prices(days: pd.DatetimeIndex) -> np.ndarray:
    """Gross price per (day, sku, channel); promotions end in .99."""
    base = base_prices()[None, :, :]
    _, discount = event_factors(days)
    discount = discount[:, None, :]
    promo = np.floor(base * (1 - discount)) + 0.99
    return np.where(discount > 0, promo, np.broadcast_to(base, promo.shape))


def expected_units(days: pd.DatetimeIndex) -> np.ndarray:
    """Expected units sold per (day, sku, channel) from the demand model."""
    months = days.month.to_numpy()
    raw_season = np.array([[C.SEASONALITY[p.product_group][m] for p in C.PRODUCTS] for m in months])
    season = 1 + C.SEASONALITY_STRENGTH * (raw_season - 1)
    weekday = np.array(C.WEEKDAY_FACTOR)[days.day_of_week.to_numpy()]
    base = np.array([p.base_units_per_day for p in C.PRODUCTS])
    share = np.array(C.CHANNEL_SHARE)
    event_demand, _ = event_factors(days)
    return (
        C.DEMAND_SCALE
        * base[None, :, None]
        * season[:, :, None]
        * weekday[:, None, None]
        * share[None, None, :]
        * event_demand[:, None, :]
    )


def return_rates() -> np.ndarray:
    rates = np.zeros((len(C.PRODUCTS), len(C.CHANNELS)))
    for s, product in enumerate(C.PRODUCTS):
        for c, (mp, _) in enumerate(C.CHANNELS):
            rates[s, c] = C.RETURN_RATE_OVERRIDES.get((product.sku, mp), C.RETURN_RATE[product.product_group])
    return rates


# ---------------------------------------------------------------- sources


def build_products() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "sku": [p.sku for p in C.PRODUCTS],
            "product_name": [p.product_name for p in C.PRODUCTS],
            "product_group": [p.product_group for p in C.PRODUCTS],
            "size": [p.size for p in C.PRODUCTS],
            "material": [p.material for p in C.PRODUCTS],
            "purchase_price_net": [p.purchase_price_net for p in C.PRODUCTS],
            "list_price_gross": [p.list_price_gross for p in C.PRODUCTS],
            "lead_time_days": [p.lead_time_days for p in C.PRODUCTS],
            "parcel_class": [C.PARCEL_CLASS[p.bulky] for p in C.PRODUCTS],
        }
    )


def build_shipping_rates() -> pd.DataFrame:
    """Flat shipping cost per shipment for marketplaces where the seller ships (master data)."""
    rows = [(mp, parcel_class, cost) for mp, rates in C.SELLER_SHIPPING_RATES.items()
            for parcel_class, cost in rates.items()]
    return pd.DataFrame(rows, columns=["marketplace", "parcel_class", "shipping_cost_per_parcel"])


def build_orders(rng: np.random.Generator, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Clean order lines (one line per order). Errors are injected later."""
    mean_qty = float(np.dot(C.QUANTITY_VALUES, C.QUANTITY_PROBS))
    counts = rng.poisson(expected_units(days) / mean_qty)
    cells = np.repeat(np.arange(counts.size), counts.ravel())
    d, s, c = np.unravel_index(cells, counts.shape)
    n = len(cells)

    quantity = rng.choice(C.QUANTITY_VALUES, p=C.QUANTITY_PROBS, size=n)
    seconds = rng.integers(C.ORDER_HOURS[0] * 3600, (C.ORDER_HOURS[1] + 1) * 3600, size=n)
    id_suffix = rng.integers(0, 10**7, size=n)
    prices = daily_prices(days)

    orders = pd.DataFrame(
        {
            "day_idx": d,
            "sku_idx": s,
            "ch_idx": c,
            "local_ts": days[d] + pd.to_timedelta(seconds, unit="s"),
            "quantity": quantity,
            "item_price_gross": prices[d, s, c].round(2),
            "id_suffix": id_suffix,
        }
    )
    orders = orders.sort_values(["local_ts", "ch_idx", "sku_idx"], kind="stable").reset_index(drop=True)
    orders["marketplace"] = [C.CHANNELS[i][0] for i in orders["ch_idx"]]
    orders["ship_country"] = [C.CHANNELS[i][1] for i in orders["ch_idx"]]
    orders["sku"] = [C.PRODUCTS[i].sku for i in orders["sku_idx"]]
    orders["order_day"] = orders["local_ts"].dt.normalize()

    seq = orders.groupby("marketplace").cumcount() + 1
    order_id = pd.Series("", index=orders.index, dtype=object)
    amazon = orders["marketplace"] == "AMAZON"
    otto = orders["marketplace"] == "OTTO"
    bol = orders["marketplace"] == "BOL"
    order_id[amazon] = [f"302-{a:07d}-{b:07d}" for a, b in zip(seq[amazon], orders.loc[amazon, "id_suffix"])]
    order_id[otto] = [f"{8200000000 + a}" for a in seq[otto]]
    order_id[bol] = [f"{1300000000 + a}" for a in seq[bol]]
    orders["order_id"] = order_id

    # Raw date format as each marketplace delivers it (Amazon: UTC timestamp).
    raw = pd.Series("", index=orders.index, dtype=object)
    utc = orders.loc[amazon, "local_ts"].dt.tz_localize("Europe/Berlin").dt.tz_convert("UTC")
    raw[amazon] = utc.dt.strftime(C.ORDER_DATE_FORMAT["AMAZON"])
    raw[otto] = orders.loc[otto, "local_ts"].dt.strftime(C.ORDER_DATE_FORMAT["OTTO"])
    raw[bol] = orders.loc[bol, "local_ts"].dt.strftime(C.ORDER_DATE_FORMAT["BOL"])
    orders["order_date"] = raw
    orders["currency"] = C.CURRENCY
    return orders.drop(columns=["id_suffix"])


def build_returns(rng: np.random.Generator, orders: pd.DataFrame) -> pd.DataFrame:
    n = len(orders)
    rates = return_rates()[orders["sku_idx"], orders["ch_idx"]]
    is_returned = rng.random(n) < rates
    lag = np.clip(C.RETURN_LAG_DAYS[0] - 1 + rng.geometric(1 / 7, size=n), C.RETURN_LAG_DAYS[0], C.RETURN_LAG_DAYS[1])
    partial = rng.random(n) < 0.3

    ret = orders.loc[is_returned].copy()
    ret["return_day"] = ret["order_day"] + pd.to_timedelta(lag[is_returned], unit="D")
    ret["ret_quantity"] = np.where((ret["quantity"] > 1) & partial[is_returned], 1, ret["quantity"])
    ret = ret[ret["return_day"] <= pd.Timestamp(C.END)].copy()

    reason = pd.Series("", index=ret.index, dtype=object)
    special = pd.Series(False, index=ret.index)
    for (sku, mp), dist in C.REASONS_OVERRIDES.items():
        special |= (ret["sku"] == sku) & (ret["marketplace"] == mp)
        mask = (ret["sku"] == sku) & (ret["marketplace"] == mp)
        reason[mask] = rng.choice(list(dist), p=list(dist.values()), size=int(mask.sum()))
    default = C.REASONS_DEFAULT
    reason[~special] = rng.choice(list(default), p=list(default.values()), size=int((~special).sum()))
    ret["reason"] = reason

    p_damaged = ret["reason"].map(C.DAMAGED_PROBABILITY).fillna(0.05).to_numpy()
    ret["condition"] = np.where(rng.random(len(ret)) < p_damaged, "damaged", "resellable")
    bulky = np.array([C.PRODUCTS[i].bulky for i in ret["sku_idx"]])
    ret["return_shipping_cost"] = np.where(bulky, C.RETURN_SHIPPING_COST[True], C.RETURN_SHIPPING_COST[False])

    ret = ret.sort_values(["return_day", "order_id"], kind="stable").reset_index(drop=True)
    ret["return_id"] = [f"RET-{i:07d}" for i in range(1, len(ret) + 1)]
    return ret


def build_settlements(orders: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
    gross = orders["quantity"] * orders["item_price_gross"]
    rate = orders["marketplace"].map(C.COMMISSION_RATE)
    bulky = np.array([C.PRODUCTS[i].bulky for i in orders["sku_idx"]])
    base = {"marketplace": orders["marketplace"], "posted_day": orders["order_day"],
            "order_id": orders["order_id"], "transaction_type": "Order"}

    parts = [
        pd.DataFrame({**base, "amount_type": "ItemPrice", "amount": money(gross)}),
        pd.DataFrame({**base, "amount_type": "Commission", "amount": -money(rate * gross)}),
    ]
    amazon = (orders["marketplace"] == "AMAZON").to_numpy()
    fba = money(orders["quantity"] * np.where(bulky, C.FULFILLMENT_FEE[True], C.FULFILLMENT_FEE[False]))
    parts.append(pd.DataFrame({k: (v[amazon] if isinstance(v, pd.Series) else v) for k, v in base.items()}
                              | {"amount_type": "FulfillmentFee", "amount": -fba[amazon]}))
    bol = (orders["marketplace"] == "BOL").to_numpy()
    bol_fee = money(orders["quantity"] * np.where(bulky, C.BOL_FULFILLMENT_FEE[True], C.BOL_FULFILLMENT_FEE[False]))
    parts.append(pd.DataFrame({k: (v[bol] if isinstance(v, pd.Series) else v) for k, v in base.items()}
                              | {"amount_type": "FulfillmentFee", "amount": -bol_fee[bol]}))

    refund_gross = returns["ret_quantity"] * returns["item_price_gross"]
    refund_rate = returns["marketplace"].map(C.COMMISSION_RATE)
    rbase = {"marketplace": returns["marketplace"], "posted_day": returns["return_day"],
             "order_id": returns["order_id"], "transaction_type": "Refund"}
    parts.append(pd.DataFrame({**rbase, "amount_type": "ItemPrice", "amount": -money(refund_gross)}))
    parts.append(pd.DataFrame({**rbase, "amount_type": "Commission",
                               "amount": money(C.COMMISSION_REFUND_SHARE * refund_rate * refund_gross)}))

    st = pd.concat(parts, ignore_index=True)
    type_order = {"Order": 0, "Refund": 1}
    amount_order = {"ItemPrice": 0, "Commission": 1, "FulfillmentFee": 2}
    st["_t"] = st["transaction_type"].map(type_order)
    st["_a"] = st["amount_type"].map(amount_order)
    st = st.sort_values(["posted_day", "marketplace", "order_id", "_t", "_a"], kind="stable").reset_index(drop=True)
    period = (st["posted_day"] - pd.Timestamp(C.START)).dt.days // C.SETTLEMENT_PERIOD_DAYS
    period_start = pd.Timestamp(C.START) + pd.to_timedelta(period * C.SETTLEMENT_PERIOD_DAYS, unit="D")
    st["settlement_id"] = st["marketplace"] + "-" + period_start.dt.strftime("%Y%m%d")
    return st.drop(columns=["_t", "_a"])


def build_inventory(rng: np.random.Generator, days: pd.DatetimeIndex, orders: pd.DataFrame,
                    returns: pd.DataFrame) -> pd.DataFrame:
    """Daily stock per SKU, built backwards from the target stock at the cut-off date.

    stock(t) = stock(t-1) - units sold(t) + resellable returns(t) + receipts(t)
    Receipts arrive when the stock would otherwise fall to the safety level, so
    in clean data the stock never drops by more than the units sold that day.
    """
    n_days, n_sku = len(days), len(C.PRODUCTS)
    sold = np.zeros((n_days, n_sku))
    np.add.at(sold, (orders["day_idx"].to_numpy(), orders["sku_idx"].to_numpy()), orders["quantity"].to_numpy())
    back = np.zeros((n_days, n_sku))
    resellable = returns[returns["condition"] == "resellable"]
    np.add.at(back, (day_index(resellable["return_day"]), resellable["sku_idx"].to_numpy()),
              resellable["ret_quantity"].to_numpy())

    loss_sku, loss_day, loss_units = C.ERR_INVENTORY_LOSS
    loss_s, loss_d = PRODUCT_INDEX[loss_sku], (pd.Timestamp(loss_day) - pd.Timestamp(C.START)).days
    shrink = np.zeros((n_days, n_sku))
    shrink[loss_d, loss_s] = loss_units  # injected error: stock lost without a sale

    stock = np.zeros((n_days, n_sku), dtype=int)
    for s, product in enumerate(C.PRODUCTS):
        params = C.INVENTORY_OVERRIDES.get(product.sku, C.INVENTORY_DEFAULT)
        draw = {k: (rng.uniform(*v) if isinstance(v, tuple) else v) for k, v in params.items()}
        avg_all = sold[:, s].mean()
        avg_30 = sold[-30:, s].mean()
        end_level = round(draw["end_days"] * avg_30)
        safety = draw["safety_days"] * avg_all
        upper = max(safety + draw["cover_days"] * avg_all, end_level + 20 * avg_all)
        no_receipt = {loss_d, loss_d + 1} if s == loss_s else set()

        level = end_level
        for t in range(n_days - 1, -1, -1):
            stock[t, s] = level
            previous = level + sold[t, s] + shrink[t, s] - back[t, s]
            if previous > upper and t > 0 and t not in no_receipt:
                target_before = safety * rng.uniform(1.0, 1.4)
                receipt = max(10, int((previous - target_before) // 10) * 10)
                previous -= receipt
            level = previous
        if stock[:, s].min() < 0:
            raise RuntimeError(f"negative stock for {product.sku}")

    rows = pd.DataFrame(
        {
            "snapshot_day": np.repeat(days, n_sku),
            "sku": np.tile([p.sku for p in C.PRODUCTS], n_days),
            "quantity_on_hand": stock.ravel(),
        }
    )
    gaps = [pd.Timestamp(g) for g in C.ERR_SNAPSHOT_GAPS]  # injected error: missing days
    return rows[~rows["snapshot_day"].isin(gaps)].reset_index(drop=True)


def build_ad_spend(rng: np.random.Generator, days: pd.DatetimeIndex, orders: pd.DataFrame) -> pd.DataFrame:
    """Daily campaign data per SKU. Ad sales are a random share of real orders."""
    rows = []
    for camp in C.CAMPAIGNS:
        for first, last in camp.windows:
            for day in pd.date_range(first, last, freq="D"):
                for sku in camp.skus:
                    rows.append((camp.name, camp.marketplace, sku, day))
    cd = pd.DataFrame(rows, columns=["campaign_name", "marketplace", "sku", "report_day"])
    if cd.duplicated(["marketplace", "sku", "report_day"]).any():
        raise RuntimeError("overlapping campaigns for the same SKU and day")

    # Attribution: Amazon campaigns run on amazon.de and only see German orders.
    u = rng.random(len(orders))
    eligible = orders[(orders["marketplace"] != "AMAZON") | (orders["ship_country"] == "DE")].copy()
    eligible["u"] = u[eligible.index]
    matched = eligible.merge(cd, left_on=["marketplace", "sku", "order_day"],
                             right_on=["marketplace", "sku", "report_day"])
    attributed = matched[matched["u"] < matched["marketplace"].map(C.ATTRIBUTION_SHARE)]
    attributed = attributed.assign(gross=attributed["quantity"] * attributed["item_price_gross"])
    sales = attributed.groupby(["campaign_name", "sku", "report_day"], as_index=False)["gross"].sum()
    cd = cd.merge(sales, on=["campaign_name", "sku", "report_day"], how="left").fillna({"gross": 0.0})

    # Spend: target ACoS times net ad sales of the campaign/SKU, spread over the
    # days like the expected demand (with noise), so quiet days also cost money.
    lam = expected_units(days)
    channel_of = {"AMAZON": [C.CHANNELS.index(("AMAZON", "DE"))], "OTTO": [C.CHANNELS.index(("OTTO", "DE"))],
                  "BOL": [C.CHANNELS.index(("BOL", "NL"))]}
    cd["weight"] = [
        lam[(day - pd.Timestamp(C.START)).days, PRODUCT_INDEX[sku], channel_of[mp]].sum()
        for mp, sku, day in zip(cd["marketplace"], cd["sku"], cd["report_day"])
    ] * rng.lognormal(0.0, C.SPEND_DAY_SIGMA, size=len(cd))
    campaigns = {c.name: c for c in C.CAMPAIGNS}
    # Realised ACoS scatters around the target: per campaign and per campaign/SKU.
    campaign_factor = {c.name: rng.uniform(*C.ACOS_CAMPAIGN_FACTOR) for c in C.CAMPAIGNS}
    campaign_ctr = {c.name: rng.uniform(*C.CTR_RANGE) for c in C.CAMPAIGNS}
    spend = np.zeros(len(cd))
    for (name, sku), idx in cd.groupby(["campaign_name", "sku"]).groups.items():
        camp = campaigns[name]
        vat = C.VAT[C.AD_HOME_COUNTRY[camp.marketplace]]
        acos = camp.target_acos * campaign_factor[name] * rng.lognormal(0.0, C.ACOS_SKU_SIGMA)
        total = acos * cd.loc[idx, "gross"].sum() / (1 + vat)
        weights = cd.loc[idx, "weight"].to_numpy()
        spend[cd.index.get_indexer(idx)] = total * weights / weights.sum()
    cd["spend"] = money(spend)
    cpc = cd["campaign_name"].map({c.name: c.cpc for c in C.CAMPAIGNS}).to_numpy()
    cd["clicks"] = np.maximum(1, np.round(cd["spend"] / (cpc * rng.uniform(0.85, 1.15, size=len(cd))))).astype(int)
    ctr = cd["campaign_name"].map(campaign_ctr).to_numpy() * rng.lognormal(0.0, C.CTR_DAY_SIGMA, size=len(cd))
    cd["impressions"] = np.round(cd["clicks"] / ctr).astype(int)
    cd["ad_sales_gross"] = money(cd["gross"])

    stale_mp, stale_last = C.ERR_STALE_SOURCE  # injected error: source not up to date
    cd = cd[~((cd["marketplace"] == stale_mp) & (cd["report_day"] > pd.Timestamp(stale_last)))]
    return cd.sort_values(["report_day", "marketplace", "campaign_name", "sku"], kind="stable").reset_index(drop=True)


def build_accounting(rng: np.random.Generator, orders: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
    """Net revenue booked by accounting: sales by order month minus refunds by return month."""
    vat = orders["ship_country"].map(C.VAT)
    sales = (orders["quantity"] * orders["item_price_gross"] / (1 + vat)).groupby(
        [orders["order_day"].dt.strftime("%Y-%m"), orders["marketplace"]]).sum()
    rvat = returns["ship_country"].map(C.VAT)
    refunds = (returns["ret_quantity"] * returns["item_price_gross"] / (1 + rvat)).groupby(
        [returns["return_day"].dt.strftime("%Y-%m"), returns["marketplace"]]).sum()
    net = sales.sub(refunds, fill_value=0.0)
    net.index.names = ["month", "marketplace"]
    acc = net.reset_index(name="net_revenue")
    noise = rng.uniform(-C.ACCOUNTING_NOISE, C.ACCOUNTING_NOISE, size=len(acc))

    mp, month, deviation = C.ERR_REVENUE_MONTH  # injected error: accounting differs by exactly 4 %
    hit = ((acc["marketplace"] == mp) & (acc["month"] == month)).to_numpy()
    acc["net_revenue"] *= np.where(hit, 1 + deviation, 1 + noise)
    acc["net_revenue"] = money(acc["net_revenue"])
    return acc


def build_sales_plan(rng: np.random.Generator, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Plan = expected revenue of the demand model times an ambition factor (no actuals used).

    Each month and marketplace gets its own random plan deviation, so the actuals
    are above plan in some months and below in others.
    """
    lam = expected_units(days)
    vat = np.array([C.VAT[country] for _, country in C.CHANNELS])
    net = lam * daily_prices(days) / (1 + vat)[None, None, :] * (1 - return_rates())[None, :, :]
    per_channel = net.sum(axis=1)  # (day, channel)
    frame = pd.DataFrame(per_channel, columns=[mp for mp, _ in C.CHANNELS])
    frame = frame.T.groupby(level=0).sum().T  # (day, marketplace)
    frame["month"] = days.strftime("%Y-%m")
    monthly = frame.groupby("month")[MARKETPLACES].sum()
    plan = monthly.stack().rename("expected").reset_index().rename(columns={"level_1": "marketplace"})
    plan_noise = rng.normal(0.0, C.PLAN_NOISE, size=len(plan))
    margin_noise = rng.normal(0.0, C.PLAN_MARGIN_NOISE, size=len(plan))
    plan["planned_net_revenue"] = np.round(
        plan["expected"] * plan["marketplace"].map(C.PLAN_FACTOR) * (1 + plan_noise), -2)
    plan["planned_contribution_margin"] = np.round(
        plan["planned_net_revenue"] * plan["marketplace"].map(C.PLAN_MARGIN) * (1 + margin_noise), -2)
    return plan[["month", "marketplace", "planned_net_revenue", "planned_contribution_margin"]]


# ---------------------------------------------------------------- injected errors


def pick_special_orders(rng: np.random.Generator, orders: pd.DataFrame, returns: pd.DataFrame) -> dict:
    """Choose the orders that carry injected errors (all distinct, none returned)."""
    returned = set(returns["order_id"])
    free = orders[~orders["order_id"].isin(returned)]

    out_sku, out_mp, out_country, out_month, _ = C.ERR_OUTLIER
    list_price = C.PRODUCTS[PRODUCT_INDEX[out_sku]].list_price_gross
    cand = free[(free["sku"] == out_sku) & (free["marketplace"] == out_mp) & (free["ship_country"] == out_country)
                & (free["order_day"].dt.strftime("%Y-%m") == out_month) & (free["quantity"] == 1)
                & np.isclose(free["item_price_gross"], list_price)]
    outlier = cand["order_id"].iloc[rng.integers(len(cand))]

    cand = free[(free["marketplace"] == "AMAZON") & (free["quantity"] == 1) & (free["order_id"] != outlier)]
    missing_fee = cand["order_id"].iloc[rng.integers(len(cand))]

    # Duplicates stay out of the cells of the revenue error and the outlier, so errors do not overlap.
    month = orders["order_day"].dt.strftime("%Y-%m")
    rev_mp, rev_month, _ = C.ERR_REVENUE_MONTH
    busy = ((orders["marketplace"] == rev_mp) & (month == rev_month)) | (
        (orders["marketplace"] == out_mp) & (month == out_month))
    duplicates = []
    for mp in MARKETPLACES:
        cand = orders[(orders["marketplace"] == mp) & ~busy & ~orders["order_id"].isin([outlier, missing_fee])]
        duplicates.append(cand["order_id"].iloc[rng.integers(len(cand))])
    return {"outlier": outlier, "missing_fee": missing_fee, "duplicates": duplicates[: C.ERR_DUPLICATE_COUNT]}


def inject_order_errors(orders: pd.DataFrame, special: dict) -> pd.DataFrame:
    raw = orders.copy()
    raw.loc[raw["order_id"] == special["outlier"], "item_price_gross"] = C.ERR_OUTLIER[-1]
    dup_rows = raw[raw["order_id"].isin(special["duplicates"])]
    raw = pd.concat([raw, dup_rows]).sort_index(kind="stable").reset_index(drop=True)
    return raw


def inject_settlement_error(settlements: pd.DataFrame, special: dict) -> tuple[pd.DataFrame, float]:
    hit = ((settlements["order_id"] == special["missing_fee"]) & (settlements["transaction_type"] == "Order")
           & (settlements["amount_type"] == "Commission"))
    missing_amount = float(settlements.loc[hit, "amount"].iloc[0])
    return settlements[~hit].reset_index(drop=True), missing_amount


# ---------------------------------------------------------------- output


def iso(series: pd.Series) -> pd.Series:
    return series.dt.strftime("%Y-%m-%d")


def write_csv(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, float_format="%.2f", lineterminator="\n", encoding="utf-8")


def generate(output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict[str, int]:
    rng = np.random.default_rng(C.SEED)
    days = calendar()

    products = build_products()
    orders = build_orders(rng, days)
    returns = build_returns(rng, orders)
    settlements = build_settlements(orders, returns)
    inventory = build_inventory(rng, days, orders, returns)
    ads = build_ad_spend(rng, days, orders)
    accounting = build_accounting(rng, orders, returns)
    plan = build_sales_plan(rng, days)

    special = pick_special_orders(rng, orders, returns)
    raw_orders = inject_order_errors(orders, special)
    settlements, missing_amount = inject_settlement_error(settlements, special)

    files = {
        "products": products,
        "shipping_rates": build_shipping_rates(),
        "marketplace_orders": raw_orders[["order_id", "order_date", "marketplace", "ship_country", "sku",
                                          "quantity", "item_price_gross", "currency"]],
        "marketplace_settlements": settlements.assign(posted_date=iso(settlements["posted_day"]))[
            ["settlement_id", "marketplace", "posted_date", "order_id", "transaction_type", "amount_type", "amount"]],
        "inventory_snapshots": inventory.assign(snapshot_date=iso(inventory["snapshot_day"]))[
            ["snapshot_date", "sku", "quantity_on_hand"]],
        "ad_spend": ads.assign(report_date=iso(ads["report_day"]))[
            ["report_date", "marketplace", "campaign_name", "sku", "impressions", "clicks", "spend", "ad_sales_gross"]],
        "returns": returns.assign(return_date=iso(returns["return_day"]), quantity=returns["ret_quantity"])[
            ["return_id", "order_id", "return_date", "marketplace", "sku", "quantity", "reason", "condition",
             "return_shipping_cost"]],
        "accounting_revenue": accounting[["month", "marketplace", "net_revenue"]],
        "sales_plan": plan,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in files.items():
        write_csv(frame, output_dir / f"{name}.csv")

    errors = build_error_manifest(special, missing_amount)
    (output_dir / "injected_errors.json").write_text(
        json.dumps(errors, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {name: len(frame) for name, frame in files.items()}


def build_error_manifest(special: dict, missing_amount: float) -> dict:
    out_sku, out_mp, out_country, out_month, out_price = C.ERR_OUTLIER
    loss_sku, loss_day, loss_units = C.ERR_INVENTORY_LOSS
    rev_mp, rev_month, rev_dev = C.ERR_REVENUE_MONTH
    stale_mp, stale_last = C.ERR_STALE_SOURCE
    return {
        "seed": C.SEED,
        "period": {"start": C.START.isoformat(), "end": C.END.isoformat()},
        "errors": [
            {"check": "revenue_reconciliation", "source": "accounting_revenue", "marketplace": rev_mp,
             "month": rev_month, "deviation_pct": rev_dev * 100, "expected_findings": 1},
            {"check": "payout_reconciliation", "source": "marketplace_settlements", "marketplace": "AMAZON",
             "order_id": special["missing_fee"], "missing_amount_type": "Commission",
             "missing_amount": missing_amount, "expected_findings": 1},
            {"check": "inventory_movement", "source": "inventory_snapshots", "sku": loss_sku,
             "date": loss_day.isoformat(), "unexplained_loss_units": loss_units, "expected_findings": 1},
            {"check": "duplicates", "source": "marketplace_orders", "order_ids": special["duplicates"],
             "expected_findings": C.ERR_DUPLICATE_COUNT},
            {"check": "snapshot_gaps", "source": "inventory_snapshots",
             "dates": [d.isoformat() for d in C.ERR_SNAPSHOT_GAPS], "expected_findings": len(C.ERR_SNAPSHOT_GAPS)},
            {"check": "price_outlier", "source": "marketplace_orders", "order_id": special["outlier"],
             "marketplace": out_mp, "ship_country": out_country, "month": out_month, "sku": out_sku,
             "item_price_gross": out_price,
             "correct_price": C.PRODUCTS[PRODUCT_INDEX[out_sku]].list_price_gross, "expected_findings": 1},
            {"check": "freshness", "source": "ad_spend", "marketplace": stale_mp, "last_date": stale_last.isoformat(),
             "days_behind": (C.END - stale_last).days, "expected_findings": 1},
        ],
        "notes": [
            "Settlements and accounting contain the true values: no duplicates, the outlier order with its correct price.",
            "Cross-checks (revenue, payout, inventory movement) must therefore run on cleaned data "
            "(duplicates removed, outlier corrected or excluded); otherwise these errors show up there as well.",
            "Revenue per month = sales by order month minus refunds by return month (same rule as accounting).",
            "Inventory: stock(t) = stock(t-1) - sold + resellable returns + receipts. A check must flag only "
            "drops larger than the units sold, and compare consecutive calendar days (skip the gap days).",
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the synthetic raw data (Demo Living GmbH, fictitious).")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_DIR, help="target directory for the CSV files")
    args = parser.parse_args(argv)
    counts = generate(args.output)
    print(f"Synthetic data written to {args.output} (seed {C.SEED}, {C.START} – {C.END}):")
    for name, rows in counts.items():
        print(f"  {name + '.csv':<32} {rows:>8} rows")
    print("  injected_errors.json")


if __name__ == "__main__":
    main()
