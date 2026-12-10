"""README.md and docs/MANAGEMENT-SUMMARY.md quote numbers from the snapshot.

These tests compare the quoted values with frontend/public/data/*.json, so the
texts cannot drift away from the data after a new export. No database needed.
"""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "frontend" / "public" / "data"
README = (ROOT / "README.md").read_text(encoding="utf-8")
SUMMARY = (ROOT / "docs" / "MANAGEMENT-SUMMARY.md").read_text(encoding="utf-8")
STATUS = {"rot": "🔴 rot", "gelb": "🟡 gelb", "gruen": "🟢 grün"}


def rows(view: str) -> list[dict]:
    return json.loads((DATA / f"{view}.json").read_text(encoding="utf-8"))["rows"]


def euro(value: float) -> str:
    """German format: 1.234.567,89 €"""
    return f"{value:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "−")


def pct(value: float) -> str:
    """Fraction as German percentage with one decimal: 0.0418 -> 4,2 %"""
    return f"{value * 100:.1f} %".replace(".", ",").replace("-", "−")


def test_readme_check_table_matches_snapshot():
    for check in rows("qa.v_check_summary"):
        line = next((l for l in README.splitlines() if l.startswith(f"| {check['sort_order']} |")), None)
        assert line is not None, check["check_name"]
        assert check["check_name"] in line
        assert f"| {STATUS[check['status']]} |" in line, check["check_name"]
        assert line.rstrip().endswith(f"| {check['finding']} |"), check["check_name"]


def test_summary_counts_red_and_yellow():
    statuses = [c["status"] for c in rows("qa.v_check_summary")]
    assert f"{statuses.count('rot')} sind rot" in SUMMARY
    assert f"{statuses.count('gelb')} gelb" in SUMMARY


def test_summary_key_figures_match_snapshot():
    months = rows("rpt.v_kpi_month")
    nov = next(m for m in months if m["month_start"] == "2026-11-01")
    oct_ = next(m for m in months if m["month_start"] == "2026-10-01")
    total = {k: sum(m[k] for m in months) for k in
             ["net_revenue", "contribution_margin", "ad_spend", "planned_revenue", "planned_cm"]}
    total_rate = next(r for r in rows("rpt.v_return_rate_marketplace") if r["is_total"])["return_rate"]
    expected = [
        euro(nov["net_revenue"]), euro(nov["contribution_margin"]),
        euro(nov["planned_revenue"]), euro(nov["planned_cm"]),
        pct(nov["revenue_vs_plan_pct"]), pct(nov["cm_vs_plan_pct"]),
        pct(nov["cm_margin"]), pct(nov["tacos"]), pct(nov["return_rate"]), pct(oct_["return_rate"]),
        euro(total["net_revenue"]), euro(total["contribution_margin"]),
        euro(total["planned_revenue"]), euro(total["planned_cm"]),
        pct((total["net_revenue"] - total["planned_revenue"]) / total["planned_revenue"]),
        pct((total["contribution_margin"] - total["planned_cm"]) / total["planned_cm"]),
        pct(total["contribution_margin"] / total["net_revenue"]),
        pct(total["ad_spend"] / total["net_revenue"]), pct(total_rate),
    ]
    missing = [value for value in expected if value not in SUMMARY]
    assert not missing, missing


def test_summary_insights_match_snapshot():
    bol = next(r for r in rows("rpt.v_contribution_margin_total")
               if r["sku"] == "BK-BA" and r["marketplace_code"] == "BOL")
    returns = next(r for r in rows("rpt.v_return_rate") if r["sku"] == "BK-BA" and r["marketplace_code"] == "BOL")
    stock = next(r for r in rows("rpt.v_stock_coverage") if r["sku"] == "TF-ES-750")
    ads = {r["month_start"]: r for r in rows("rpt.v_ad_efficiency") if r["campaign_name"] == "Thermobecher Herbst"}
    expected = [
        euro(bol["contribution_margin"]), pct(bol["contribution_margin_ratio"]), euro(bol["return_cost"]),
        f"{returns['units_returned']} von {returns['units_sold']}", pct(returns["return_rate"]),
        f"„{returns['top_reason']}“",
        f"{stock['quantity_on_hand']} Stück", f"{stock['avg_daily_sales']:.1f}".replace(".", ","),
        f"{stock['coverage_days']:.0f} Tage", f"{stock['lead_time_days']} Tage",
        pct(ads["2026-09-01"]["acos"]), pct(ads["2026-10-01"]["acos"]), pct(ads["2026-11-01"]["acos"]),
        euro(ads["2026-11-01"]["spend"]), euro(ads["2026-11-01"]["ad_sales_net"]),
    ]
    missing = [value for value in expected if value not in SUMMARY]
    assert not missing, missing


@pytest.mark.parametrize("rec", rows("rpt.v_recommendations"), ids=lambda r: r["area"])
def test_summary_quotes_the_recommendations(rec):
    # title and advice text of the view, word for word (the summary only explains "Keywords")
    assert f"**{rec['title']}:**" in SUMMARY
    assert rec["text"].replace("Keywords", "Keywords (Suchbegriffe)") in SUMMARY

