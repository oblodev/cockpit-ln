// Typen für den Datenvertrag (M4-SPEC): je View eine JSON-Datei mit
// { view, generated_at, rows }. decimal -> number, date -> "YYYY-MM-DD",
// datetime -> ISO-String, bit -> true/false. Spaltennamen exakt wie in der View.

export interface ViewResponse<T> {
  view: string;
  generated_at: string;
  rows: T[];
}

export interface SnapshotMeta {
  generated_at: string;
  data_as_of: string;
  views: string[];
  synthetic: boolean;
  shop: string;
}

/** rpt.v_kpi_month: eine Zeile je Monat, alle Marktplätze zusammen. */
export interface KpiMonthRow {
  month_start: string;
  net_revenue: number | null;
  contribution_margin: number | null;
  ad_spend: number | null;
  returned_units: number | null;
  refund_net: number | null;
  return_cost: number | null;
  ad_data_until: string | null;
  ad_data_complete: boolean | null;
  /** Ergänzungen (D3-Befunde): Gesamtwerte je Monat, Anteile wie 0.042. */
  planned_revenue?: number | null;
  revenue_vs_plan_pct?: number | null;
  planned_cm?: number | null;
  cm_vs_plan_pct?: number | null;
  tacos?: number | null;
  units_sold?: number | null;
  return_rate?: number | null;
  return_rate_prev_month?: number | null;
  /** Änderung der Retourenquote zum Vormonat als Anteils-Differenz (0.019 = 1,9 Pp.). */
  return_rate_change_pp?: number | null;
  cm_margin?: number | null;
  /** false: Der Monat ist noch nicht abgeschlossen, Retouren sind unvollständig. */
  return_data_mature?: boolean | null;
}

/** rpt.v_plan_actual: eine Zeile je Monat x Marktplatz, Ist gegen Soll. */
export interface PlanActualRow {
  month_start: string;
  marketplace_code: string;
  actual_net_revenue: number | null;
  planned_net_revenue: number | null;
  revenue_deviation: number | null;
  actual_contribution_margin: number | null;
  planned_contribution_margin: number | null;
  margin_deviation: number | null;
  ad_data_until: string | null;
  ad_data_complete: boolean | null;
}

/** rpt.v_ad_tacos: eine Zeile je Monat x Marktplatz. */
export interface AdTacosRow {
  month_start: string;
  marketplace_code: string;
  spend: number | null;
  /** Werbeumsatz je Marktplatz (D1c). */
  ad_sales_net?: number | null;
  net_revenue: number | null;
  /** ACoS je Marktplatz (D1c). */
  acos?: number | null;
  tacos: number | null;
  ad_data_until: string | null;
  ad_data_complete: boolean | null;
}

/** rpt.v_contribution_margin: eine Zeile je Monat x Marktplatz x Land x SKU. */
export interface ContributionMarginRow {
  month_start: string;
  marketplace_code: string;
  country_code: string;
  sku: string;
  product_name: string;
  revenue_net: number | null;
  refund_net: number | null;
  revenue_net_after_refunds: number | null;
  units_sold: number | null;
  units_returned: number | null;
  units_kept: number | null;
  purchase_cost: number | null;
  marketplace_fee: number | null;
  fulfillment_shipping_cost: number | null;
  ad_cost: number | null;
  return_cost: number | null;
  contribution_margin: number | null;
  /** DB-Marge je Zeile (Quotient aus der View); null, wenn kein Umsatz. */
  contribution_margin_ratio: number | null;
  /** Retourenquote je Zeile (D1c). */
  return_rate?: number | null;
  /** false: Retouren dieses Monats sind noch nicht vollständig (D1c); je nach Export 1/0. */
  return_data_mature?: boolean | number | null;
  ad_data_until: string | null;
  ad_data_complete: boolean | null;
}

/**
 * rpt.v_contribution_margin_total (D1c): eine Zeile je Marktplatz x Land x SKU
 * über den Gesamtzeitraum, inkl. DB-Marge und Retourenquote aus der View.
 */
export interface ContributionMarginTotalRow {
  marketplace_code: string;
  country_code: string;
  sku: string;
  product_name: string;
  period_start: string;
  period_end: string;
  revenue_net: number | null;
  refund_net: number | null;
  revenue_net_after_refunds: number | null;
  units_sold: number | null;
  units_returned: number | null;
  units_kept: number | null;
  purchase_cost: number | null;
  marketplace_fee: number | null;
  fulfillment_shipping_cost: number | null;
  ad_cost: number | null;
  return_cost: number | null;
  contribution_margin: number | null;
  contribution_margin_ratio: number | null;
  return_rate: number | null;
  ad_data_until: string | null;
  ad_data_complete: boolean | null;
}

/** rpt.v_stock_coverage: eine Zeile je SKU am Stichtag. */
export interface StockCoverageRow {
  sku: string;
  product_name: string;
  as_of_date: string;
  quantity_on_hand: number | null;
  /** Lagerwert zu Einkaufspreisen (Bestand x Einkaufspreis netto, D1c). */
  stock_value_purchase?: number | null;
  avg_daily_sales: number | null;
  coverage_days: number | null;
  lead_time_days: number | null;
  stockout_date: string | null;
  status: string | null;
}

/** rpt.v_ad_efficiency: eine Zeile je Kampagne x Marktplatz x Monat. */
export interface AdEfficiencyRow {
  month_start: string;
  marketplace_code: string;
  campaign_name: string;
  spend: number | null;
  ad_sales_net: number | null;
  clicks: number | null;
  impressions: number | null;
  ctr: number | null;
  acos: number | null;
  target_acos: number | null;
  /** Bit-Flag: true/false oder (je nach Export) 1/0. */
  above_target: boolean | number | null;
  ad_data_until: string | null;
  ad_data_complete: boolean | null;
}

/** rpt.v_return_rate: eine Zeile je SKU x Marktplatz (Gesamtzeitraum). */
export interface ReturnRateRow {
  sku: string;
  marketplace_code: string;
  units_sold: number | null;
  units_returned: number | null;
  return_rate: number | null;
  top_reason: string | null;
}

/** rpt.v_return_reasons: eine Zeile je SKU x Marktplatz x Grund. */
export interface ReturnReasonsRow {
  sku: string;
  marketplace_code: string;
  reason: string;
  units_returned: number | null;
  /** Anteil an allen retournierten Stücken des SKU x Marktplatz (View-Spalte). */
  share: number | null;
}

/** rpt.v_return_rate_marketplace (D1c): Quote gesamt und je Marktplatz. */
export interface ReturnRateMarketplaceRow {
  marketplace_code: string | null;
  marketplace_name: string;
  /** true = Gesamtzeile (marketplace_code ist dann null); je nach Export 1/0. */
  is_total: boolean | number | null;
  units_sold: number | null;
  units_returned: number | null;
  return_rate: number | null;
}

/** rpt.v_return_reasons_total (D1c): Gründe mit Anteil, gesamt und je Marktplatz. */
export interface ReturnReasonsTotalRow {
  marketplace_code: string | null;
  /** true = Gesamtzeile (marketplace_code ist dann null); je nach Export 1/0. */
  is_total: boolean | number | null;
  reason: string;
  units_returned: number | null;
  share: number | null;
}

/** qa.v_check_summary: eine Zeile je Prüfung, sortiert nach sort_order. */
export interface CheckSummaryRow {
  sort_order: number;
  check_code: string;
  check_name: string;
  description: string;
  data_layer: string;
  /** 'rot' | 'gelb' | 'gruen' */
  status: string;
  affected_rows: number | null;
  finding: string | null;
  tolerance: string | null;
}

/** Generische Zeile einer qa-Detail-View (Spalten je View unterschiedlich). */
export type JsonRow = Record<string, string | number | boolean | null>;

/**
 * rpt.v_recommendations (D1): genau 3 Zeilen für den Stichtagsmonat,
 * je eine zu Deckungsbeitrag, Lager, Werbung.
 */
export interface RecommendationRow {
  rank: number;
  area: string;
  month_start: string;
  title: string;
  text: string;
  metric_value: number | string | null;
  metric_unit: string | null;
  sku: string | null;
  campaign_name: string | null;
  marketplace_code: string | null;
}
