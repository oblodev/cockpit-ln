"""Parameters of the synthetic data set (Demo Living GmbH, fictitious).

All numbers here are assumptions for a plausible demo, not real tariffs or figures.
They are model parameters (prices, demand, fee rates), not KPIs: every KPI is
computed later in T-SQL.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

SEED = 42
START = date(2025, 12, 1)
END = date(2026, 11, 30)  # cut-off date ("Stichtag") of the data
CURRENCY = "EUR"

# Country = delivery country. VAT rates as in dim.country.
VAT = {"DE": 0.19, "AT": 0.20, "NL": 0.21}

# Allowed sales channels (marketplace, delivery country) and their share of demand.
CHANNELS: list[tuple[str, str]] = [
    ("AMAZON", "DE"),
    ("AMAZON", "AT"),
    ("AMAZON", "NL"),
    ("OTTO", "DE"),
    ("BOL", "NL"),
]
CHANNEL_SHARE = [0.42, 0.07, 0.06, 0.25, 0.20]

# Country whose VAT applies to advertising sales of a marketplace
# (Amazon campaigns run on amazon.de and only attribute German orders).
AD_HOME_COUNTRY = {"AMAZON": "DE", "OTTO": "DE", "BOL": "NL"}

# Raw date format of the order report, different per marketplace.
ORDER_DATE_FORMAT = {
    "AMAZON": "%Y-%m-%dT%H:%M:%SZ",  # ISO timestamp in UTC
    "OTTO": "%d.%m.%Y %H:%M",
    "BOL": "%d-%m-%Y",
}


@dataclass(frozen=True)
class Product:
    sku: str
    product_name: str
    product_group: str
    size: str
    material: str
    purchase_price_net: float
    list_price_gross: float
    lead_time_days: int
    base_units_per_day: float  # average demand over all channels before seasonality
    bulky: bool = False  # large parcel: higher fulfilment, shipping and return costs


G_BOTTLE = "Trinkflaschen"
G_CUP = "Thermobecher"
G_MILL = "Salz- und Pfeffermühlen"
G_BREAD = "Brotkästen und Brotdosen"
G_CHEESE = "Käsemesser-Sets"

PRODUCTS: list[Product] = [
    Product("TF-ES-500", "Trinkflasche Edelstahl 500 ml", G_BOTTLE, "500 ml", "Edelstahl", 6.95, 22.99, 21, 18),
    Product("TF-ES-750", "Trinkflasche Edelstahl 750 ml", G_BOTTLE, "750 ml", "Edelstahl", 8.30, 26.99, 21, 22),
    Product("TF-ES-1000", "Trinkflasche Edelstahl 1000 ml", G_BOTTLE, "1000 ml", "Edelstahl", 9.95, 31.99, 21, 10),
    Product("TF-GL-500", "Trinkflasche Glas 500 ml", G_BOTTLE, "500 ml", "Glas", 5.70, 19.99, 28, 9),
    Product("TF-KU-750", "Trinkflasche Kunststoff 750 ml", G_BOTTLE, "750 ml", "Kunststoff (BPA-frei)", 4.25, 16.99, 28, 14),
    Product("TB-350", "Thermobecher 350 ml", G_CUP, "350 ml", "Edelstahl", 7.30, 24.99, 21, 16),
    Product("TB-450", "Thermobecher 450 ml", G_CUP, "450 ml", "Edelstahl", 8.20, 27.99, 21, 12),
    Product("TB-350-BD", "Thermobecher 350 ml mit Bambusdeckel", G_CUP, "350 ml", "Edelstahl/Bambus", 8.75, 29.99, 28, 8),
    Product("SM-KE", "Salzmühle Keramik", G_MILL, "18 cm", "Keramik", 7.75, 24.99, 35, 9),
    Product("PM-KE", "Pfeffermühle Keramik", G_MILL, "18 cm", "Keramik", 7.75, 24.99, 35, 6),
    Product("SM-HO", "Salzmühle Holz", G_MILL, "20 cm", "Holz", 6.30, 21.99, 35, 8),
    Product("PM-HO", "Pfeffermühle Holz", G_MILL, "20 cm", "Holz", 6.30, 21.99, 35, 8),
    Product("MS-ES", "Mühlen-Set Edelstahl", G_MILL, "2-teilig", "Edelstahl", 12.90, 39.99, 35, 7),
    Product("BK-BA", "Brotkasten Bambus", G_BREAD, "40 cm", "Bambus", 16.20, 44.99, 42, 7, bulky=True),
    Product("BK-ES", "Brotkasten Edelstahl", G_BREAD, "40 cm", "Edelstahl", 20.00, 54.99, 42, 3, bulky=True),
    Product("BD-ES", "Brotdose Edelstahl", G_BREAD, "1200 ml", "Edelstahl", 7.60, 21.99, 28, 14),
    Product("BD-BA", "Brotdose Bambus", G_BREAD, "1000 ml", "Bambus", 6.05, 18.99, 28, 10),
    Product("KM-3", "Käsemesser-Set 3-teilig", G_CHEESE, "3-teilig", "Edelstahl", 6.95, 24.99, 35, 6),
    Product("KM-4-ES", "Käsemesser-Set 4-teilig Edelstahl", G_CHEESE, "4-teilig", "Edelstahl", 9.40, 32.99, 35, 5),
    Product("KM-4-HG", "Käsemesser-Set 4-teilig mit Holzgriff", G_CHEESE, "4-teilig", "Edelstahl/Holz", 10.20, 34.99, 35, 5),
]

# Scales all demand so that net revenue lands at roughly 150-200 k EUR per month.
DEMAND_SCALE = 1.33

# Monthly seasonality per product group (month number -> factor). SEASONALITY_STRENGTH
# dampens the curves: effective factor = 1 + strength * (factor - 1).
SEASONALITY_STRENGTH = 0.3
SEASONALITY = {
    G_BOTTLE: {12: 0.70, 1: 0.75, 2: 0.80, 3: 0.95, 4: 1.10, 5: 1.30, 6: 1.50, 7: 1.55, 8: 1.40, 9: 1.05, 10: 0.85, 11: 0.80},
    G_CUP: {12: 1.70, 1: 1.50, 2: 1.20, 3: 0.90, 4: 0.60, 5: 0.45, 6: 0.40, 7: 0.40, 8: 0.55, 9: 1.00, 10: 1.50, 11: 1.80},
    G_MILL: {12: 1.80, 1: 0.80, 2: 0.85, 3: 0.90, 4: 0.95, 5: 0.90, 6: 0.85, 7: 0.85, 8: 0.90, 9: 0.95, 10: 1.05, 11: 1.35},
    G_BREAD: {12: 1.10, 1: 1.05, 2: 0.95, 3: 1.00, 4: 1.00, 5: 0.95, 6: 0.90, 7: 0.85, 8: 1.15, 9: 1.25, 10: 1.00, 11: 1.05},
    G_CHEESE: {12: 2.00, 1: 0.75, 2: 0.80, 3: 0.90, 4: 0.95, 5: 1.00, 6: 1.00, 7: 0.95, 8: 0.90, 9: 0.95, 10: 1.05, 11: 1.40},
}
WEEKDAY_FACTOR = [1.10, 1.00, 0.98, 0.97, 0.95, 0.88, 1.12]  # Monday .. Sunday

# Sales events: (first day, last day, marketplaces, demand factor, price discount)
EVENTS = [
    (date(2026, 7, 7), date(2026, 7, 8), ("AMAZON",), 1.7, 0.15),  # summer sale
    (date(2026, 11, 20), date(2026, 11, 30), ("AMAZON",), 1.5, 0.15),  # Black Friday week
    (date(2026, 11, 20), date(2026, 11, 30), ("OTTO", "BOL"), 1.2, 0.0),
]

# Order quantities per order line.
QUANTITY_VALUES = [1, 2, 3]
QUANTITY_PROBS = [0.90, 0.08, 0.02]
ORDER_HOURS = (6, 22)  # local time; keeps the UTC date equal to the local date

# Price on bol.com: list price minus 1 EUR, with one competitive exception.
BOL_PRICE_DISCOUNT = 1.00
PRICE_OVERRIDES = {("BK-BA", "BOL"): 39.99}

# Fee assumptions (plausible, not real tariffs).
COMMISSION_RATE = {"AMAZON": 0.15, "OTTO": 0.14, "BOL": 0.15}
COMMISSION_REFUND_SHARE = 0.80  # on refunds the marketplace keeps 20 % of the commission
FULFILLMENT_FEE = {False: 3.20, True: 5.60}  # Amazon, per unit (normal / bulky)
BOL_FULFILLMENT_FEE = {False: 2.40, True: 4.50}  # bol.com, per unit (normal / bulky)
# Otto: the seller ships the parcels. Flat rate per shipment (= per order), by parcel
# class; delivered as master data (shipping_rates.csv), not in the settlement.
PARCEL_CLASS = {False: "standard", True: "bulky"}
SELLER_SHIPPING_RATES = {"OTTO": {"standard": 4.50, "bulky": 7.90}}
RETURN_SHIPPING_COST = {False: 4.50, True: 7.90}  # paid by the seller, per return
SETTLEMENT_PERIOD_DAYS = 14

# Returns.
RETURN_RATE = {G_BOTTLE: 0.04, G_CUP: 0.05, G_MILL: 0.04, G_BREAD: 0.05, G_CHEESE: 0.03}
RETURN_RATE_OVERRIDES = {("BK-BA", "BOL"): 0.30}  # insight 1: transport damage
REASONS_DEFAULT = {
    "Gefällt nicht": 0.30,
    "Falscher Artikel bestellt": 0.15,
    "Nicht wie beschrieben": 0.15,
    "Defekt": 0.12,
    "Größe passt nicht": 0.10,
    "Beschädigt angekommen": 0.10,
    "Zu spät geliefert": 0.08,
}
REASONS_OVERRIDES = {
    ("BK-BA", "BOL"): {
        "Beschädigt angekommen": 0.72,
        "Gefällt nicht": 0.10,
        "Nicht wie beschrieben": 0.08,
        "Defekt": 0.05,
        "Falscher Artikel bestellt": 0.05,
    }
}
DAMAGED_PROBABILITY = {"Beschädigt angekommen": 0.95, "Defekt": 0.90}  # all other reasons: 0.05
RETURN_LAG_DAYS = (2, 30)

# Inventory policy, in days of demand.
INVENTORY_DEFAULT = {"end_days": (40, 110), "safety_days": (14, 21), "cover_days": (45, 75)}
INVENTORY_OVERRIDES = {
    "TF-ES-750": {"end_days": 12, "safety_days": 14, "cover_days": 60},  # insight 2: shortage
    "PM-KE": {"end_days": 230, "safety_days": 190, "cover_days": 90},  # overstock
    "KM-3": {"end_days": 250, "safety_days": 200, "cover_days": 80},  # overstock
    "BK-ES": {"end_days": 205, "safety_days": 170, "cover_days": 90},  # overstock
}


@dataclass(frozen=True)
class Campaign:
    name: str
    marketplace: str
    skus: tuple[str, ...]
    windows: tuple[tuple[date, date], ...]
    target_acos: float  # spend / net ad sales the campaign is calibrated to (before noise)
    cpc: float  # average cost per click


# Share of matching orders that a campaign gets attributed (Amazon: German orders only).
ATTRIBUTION_SHARE = {"AMAZON": 0.45, "OTTO": 0.35, "BOL": 0.35}
ACOS_CAMPAIGN_FACTOR = (0.95, 1.04)  # per campaign: realised ACoS = target * factor
ACOS_SKU_SIGMA = 0.05  # per campaign and SKU: log-normal noise on the spend
SPEND_DAY_SIGMA = 0.35  # per day: log-normal noise on the spend distribution
CTR_RANGE = (0.0035, 0.0065)  # click-through rate per campaign
CTR_DAY_SIGMA = 0.25  # per day: log-normal noise on the click-through rate

_FULL_YEAR = ((START, END),)
_BOTTLES = ("TF-ES-500", "TF-ES-750", "TF-ES-1000", "TF-GL-500", "TF-KU-750")
_CUPS = ("TB-350", "TB-450", "TB-350-BD")
_MILLS = ("SM-KE", "PM-KE", "SM-HO", "PM-HO", "MS-ES")
_BREAD = ("BK-BA", "BK-ES", "BD-ES", "BD-BA")
_CHEESE = ("KM-3", "KM-4-ES", "KM-4-HG")
_XMAS = ((START, date(2025, 12, 24)), (date(2026, 11, 1), END))
_NO_XMAS = ((date(2025, 12, 25), date(2026, 10, 31)),)

CAMPAIGNS: list[Campaign] = [
    Campaign("Trinkflaschen Sommer", "AMAZON", _BOTTLES, ((date(2026, 4, 1), date(2026, 8, 31)),), 0.18, 0.62),
    Campaign("Trinkflaschen Basis", "AMAZON", _BOTTLES, ((START, date(2026, 3, 31)), (date(2026, 9, 1), END)), 0.21, 0.55),
    Campaign("Thermobecher Winter", "AMAZON", _CUPS, ((START, date(2026, 2, 28)),), 0.21, 0.70),
    Campaign("Thermobecher Basis", "AMAZON", _CUPS, ((date(2026, 3, 1), date(2026, 8, 31)),), 0.19, 0.60),
    Campaign("Thermobecher Herbst", "AMAZON", _CUPS, ((date(2026, 9, 1), END),), 0.48, 1.10),  # insight 3
    Campaign("Mühlen Weihnachten", "AMAZON", _MILLS, _XMAS, 0.16, 0.58),
    Campaign("Mühlen Basis", "AMAZON", _MILLS, _NO_XMAS, 0.20, 0.50),
    Campaign("Brotkasten und Brotdosen", "AMAZON", _BREAD, _FULL_YEAR, 0.20, 0.65),
    Campaign("Käsemesser Geschenk", "AMAZON", _CHEESE, _XMAS, 0.14, 0.52),
    Campaign("Käsemesser Basis", "AMAZON", _CHEESE, _NO_XMAS, 0.19, 0.48),
    Campaign("Otto Trinkflaschen", "OTTO", _BOTTLES, _FULL_YEAR, 0.19, 0.45),
    Campaign("Otto Thermobecher", "OTTO", _CUPS, _FULL_YEAR, 0.21, 0.47),
    Campaign("Otto Küche", "OTTO", _MILLS + _CHEESE, _FULL_YEAR, 0.20, 0.44),
    Campaign("Otto Brot", "OTTO", _BREAD, _FULL_YEAR, 0.18, 0.46),
    Campaign("bol Trinkflaschen", "BOL", _BOTTLES, _FULL_YEAR, 0.20, 0.42),
    Campaign("bol Thermobecher", "BOL", _CUPS, ((START, date(2026, 2, 28)), (date(2026, 9, 1), END)), 0.21, 0.45),
    Campaign("bol Küche", "BOL", _MILLS + _CHEESE, _FULL_YEAR, 0.19, 0.40),
    Campaign("bol Brotkasten", "BOL", _BREAD, _FULL_YEAR, 0.21, 0.40),
]

# Sales plan: expected revenue from the demand model times an ambition factor,
# planned contribution margin as a share of planned revenue. The plan was made
# month by month, so each month gets its own random deviation (PLAN_NOISE).
PLAN_FACTOR = {"AMAZON": 1.01, "OTTO": 1.01, "BOL": 1.01}
PLAN_MARGIN = {"AMAZON": 0.21, "OTTO": 0.19, "BOL": 0.21}
PLAN_NOISE = 0.04
PLAN_MARGIN_NOISE = 0.03
ACCOUNTING_NOISE = 0.003  # accounting differs from the marketplace data by at most +-0.3 %

# Deliberately injected data errors (for the qa views in milestone 3).
ERR_REVENUE_MONTH = ("OTTO", "2026-08", -0.04)
ERR_INVENTORY_LOSS = ("PM-KE", date(2026, 9, 17), 40)
ERR_SNAPSHOT_GAPS = (date(2026, 3, 14), date(2026, 7, 22))
ERR_DUPLICATE_COUNT = 3
# 1999 instead of 19.99: (sku, marketplace, delivery country, month, wrong price);
# deliberately in another month and marketplace than ERR_REVENUE_MONTH.
ERR_OUTLIER = ("TF-GL-500", "AMAZON", "DE", "2026-03", 1999.00)
ERR_STALE_SOURCE = ("BOL", date(2026, 11, 27))  # bol.com ad data ends 3 days early
