// Reine Helfer für die Seite "Deckungsbeitrag" (D4/D5b): filtern, sortieren und
// additive Summen (erlaubt laut M4-SPEC). Quoten (DB-Marge, Retourenquote)
// werden hier NICHT berechnet – sie kommen fertig aus den View-Spalten:
// bei einem Monat aus rpt.v_contribution_margin, im Gesamtzeitraum aus
// rpt.v_contribution_margin_total (D1c).

import { asFlag } from './flags';

/** Gemeinsame additive Spalten beider Views (Monat und Gesamtzeitraum). */
export interface MarginRowBase {
  marketplace_code: string;
  country_code: string;
  sku: string;
  product_name?: string | null;
  revenue_net_after_refunds: number | null;
  purchase_cost: number | null;
  marketplace_fee: number | null;
  fulfillment_shipping_cost: number | null;
  ad_cost: number | null;
  return_cost: number | null;
  contribution_margin: number | null;
  contribution_margin_ratio?: number | null;
  return_rate?: number | null;
}

export interface MarginFilter {
  /** null = Gesamtzeitraum. */
  month: string | null;
  /** null/'' = alle Marktplätze. */
  marketplace: string | null;
  /** null/'' = alle Länder. */
  country: string | null;
}

/** Zeilen nach Monat / Marktplatz / Land filtern (Monat nur, wenn vorhanden). */
export function filterMarginRows<Row extends MarginRowBase & { month_start?: string }>(
  rows: Row[],
  filter: MarginFilter,
): Row[] {
  return rows.filter(
    (row) =>
      (filter.month === null ||
        filter.month === '' ||
        row.month_start === undefined ||
        row.month_start === filter.month) &&
      (filter.marketplace === null ||
        filter.marketplace === '' ||
        row.marketplace_code === filter.marketplace) &&
      (filter.country === null || filter.country === '' || row.country_code === filter.country),
  );
}

/** Alle Lieferländer in den Daten (sortiert, für den Filter). */
export function marginCountries<Row extends { country_code: string }>(rows: Row[]): string[] {
  return [...new Set(rows.map((row) => row.country_code))].sort();
}

export interface MarginSums {
  revenue: number;
  purchase: number;
  fees: number;
  shipping: number;
  ads: number;
  returns: number;
  margin: number;
}

/** Additive Summen der Wasserfall-Bausteine über die gefilterten Zeilen. */
export function sumMarginRows(rows: MarginRowBase[]): MarginSums {
  const sums: MarginSums = {
    revenue: 0,
    purchase: 0,
    fees: 0,
    shipping: 0,
    ads: 0,
    returns: 0,
    margin: 0,
  };
  for (const row of rows) {
    sums.revenue += row.revenue_net_after_refunds ?? 0;
    sums.purchase += row.purchase_cost ?? 0;
    sums.fees += row.marketplace_fee ?? 0;
    sums.shipping += row.fulfillment_shipping_cost ?? 0;
    sums.ads += row.ad_cost ?? 0;
    sums.returns += row.return_cost ?? 0;
    sums.margin += row.contribution_margin ?? 0;
  }
  return sums;
}

export interface WaterfallStep {
  label: string;
  /** unteres Ende des Balkens. */
  start: number;
  /** oberes Ende des Balkens. */
  end: number;
  kind: 'start' | 'cost' | 'result';
}

const COST_BLOCKS: { key: keyof Omit<MarginSums, 'revenue' | 'margin'>; label: string }[] = [
  { key: 'purchase', label: 'Einkaufspreis' },
  { key: 'fees', label: 'Marktplatzgebühren' },
  { key: 'shipping', label: 'Versand/Fulfillment' },
  { key: 'ads', label: 'Werbekosten' },
  { key: 'returns', label: 'Retourenkosten' },
];

/**
 * Wasserfall Umsatz -> DB: jeder Kostenbaustein schließt direkt an den
 * vorherigen Stand an. Der DB-Balken nimmt den additiven Summenwert der
 * View-Spalte contribution_margin (sums.margin) – nicht Umsatz minus
 * Bausteine, damit der angezeigte Deckungsbeitrag exakt der View entspricht.
 */
export function waterfallSteps(sums: MarginSums): WaterfallStep[] {
  const steps: WaterfallStep[] = [
    { label: 'Umsatz', start: 0, end: sums.revenue, kind: 'start' },
  ];
  let level = sums.revenue;
  for (const block of COST_BLOCKS) {
    const cost = sums[block.key];
    steps.push({ label: block.label, start: level - cost, end: level, kind: 'cost' });
    level -= cost;
  }
  steps.push({ label: 'Deckungsbeitrag', start: 0, end: sums.margin, kind: 'result' });
  return steps;
}

export interface MarginTableRow {
  key: string;
  sku: string;
  productName: string | null;
  marketplaceCode: string;
  countryCode: string;
  revenue: number | null;
  db: number | null;
  /** DB-Marge aus der View-Spalte; null, wenn die View keine liefert. */
  dbRatio: number | null;
  /** Retourenquote aus der View-Spalte (nur Gesamtzeitraum, D1c); sonst null. */
  returnRate: number | null;
}

/**
 * Tabellenzeilen je SKU x Marktplatz x Land, nach DB aufsteigend
 * (schwächste zuerst). Die Zeile ist je eine View-Zeile: bei einem Monat aus
 * rpt.v_contribution_margin, im Gesamtzeitraum aus
 * rpt.v_contribution_margin_total (inkl. DB-Marge und Retourenquote).
 */
export function marginTableRows(rows: MarginRowBase[]): MarginTableRow[] {
  return rows
    .map((row) => ({
      key: `${row.sku}|${row.marketplace_code}|${row.country_code}`,
      sku: row.sku,
      productName: row.product_name ?? null,
      marketplaceCode: row.marketplace_code,
      countryCode: row.country_code,
      revenue: row.revenue_net_after_refunds,
      db: row.contribution_margin,
      dbRatio: row.contribution_margin_ratio ?? null,
      returnRate: row.return_rate ?? null,
    }))
    .sort((a, b) => (a.db ?? 0) - (b.db ?? 0));
}

/** ad_data_until, wenn mindestens eine gefilterte Zeile unvollständige Werbedaten hat. */
export function incompleteAdData(
  rows: (MarginRowBase & { ad_data_complete?: boolean | number | null; ad_data_until?: string | null })[],
): string | null {
  for (const row of rows) {
    if (asFlag(row.ad_data_complete) === false) return row.ad_data_until ?? null;
  }
  return null;
}

/**
 * true, wenn mindestens eine gefilterte Zeile noch nicht abgereifte
 * Retouren hat (return_data_mature = false, D1c) – die Retourenquote
 * dieses Monats ist dann zu niedrig.
 */
export function returnsImmature(
  rows: (MarginRowBase & { return_data_mature?: boolean | number | null })[],
): boolean {
  return rows.some((row) => asFlag(row.return_data_mature) === false);
}

/**
 * Monate mit noch nicht gereiften Retouren (return_data_mature = false),
 * z. B. aus rpt.v_kpi_month. Dient dem Hinweis im Gesamtzeitraum: Die
 * Gesamtzeitraum-Zeilen selbst tragen das Flag nicht (D1c).
 */
export function immatureMonthStarts(
  rows: { month_start: string; return_data_mature?: boolean | number | null }[],
): string[] {
  return rows
    .filter((row) => asFlag(row.return_data_mature) === false)
    .map((row) => row.month_start);
}
