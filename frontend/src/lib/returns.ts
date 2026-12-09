// Reine Helfer für die Seite "Retouren" (D5/D5b). Die Retourenquote je SKU x
// Marktplatz kommt aus rpt.v_return_rate, Quote gesamt/je Marktplatz aus
// rpt.v_return_rate_marketplace und die Gründe-Anteile aus
// rpt.v_return_reasons_total (D1c) – nichts wird in JS berechnet.

import type {
  ReturnRateMarketplaceRow,
  ReturnRateRow,
  ReturnReasonsTotalRow,
  StockCoverageRow,
} from '../data/types';
import { asFlag } from './flags';

export const MARKETPLACE_CODES = ['AMAZON', 'OTTO', 'BOL'] as const;

export interface HeatmapRow {
  sku: string;
  productName: string | null;
  /** Zellen in Anzeigereihenfolge der Marktplätze. */
  cells: (ReturnRateRow | undefined)[];
  /** Höchste Quote der Zeile (nur Sortierung/Anzeige, keine Neuberechnung). */
  maxRate: number;
}

/**
 * Heatmap-Zeilen: eine je SKU, sortiert nach der höchsten Quote der Zeile
 * absteigend. product_name per Anzeige-Lookup aus v_stock_coverage (nur
// Anreicherung, keine Berechnung).
 */
export function heatmapRows(
  rates: ReturnRateRow[],
  stock: StockCoverageRow[] | null,
): HeatmapRow[] {
  const productNames = new Map((stock ?? []).map((row) => [row.sku, row.product_name]));
  const bySku = new Map<string, (ReturnRateRow | undefined)[]>();
  const maxBySku = new Map<string, number>();

  for (const code of MARKETPLACE_CODES) {
    for (const row of rates.filter((r) => r.marketplace_code === code)) {
      const cells = bySku.get(row.sku) ?? [];
      const index = MARKETPLACE_CODES.indexOf(code as (typeof MARKETPLACE_CODES)[number]);
      cells[index] = row;
      bySku.set(row.sku, cells);
      maxBySku.set(row.sku, Math.max(maxBySku.get(row.sku) ?? 0, row.return_rate ?? 0));
    }
  }

  return [...bySku.entries()]
    .map(([sku, cells]) => ({
      sku,
      productName: productNames.get(sku) ?? null,
      cells,
      maxRate: maxBySku.get(sku) ?? 0,
    }))
    .sort((a, b) => b.maxRate - a.maxRate);
}

/** Zellfarbe nach Höhe der Quote (Farbwelt des Mockups; fett ab 20 %). */
export function heatCellClass(rate: number | null): string {
  if (rate === null) return 'heat-empty';
  if (rate >= 0.2) return 'heat-high';
  if (rate >= 0.12) return 'heat-mid';
  if (rate >= 0.08) return 'heat-low';
  return 'heat-none';
}

export interface ReasonBar {
  reason: string;
  /** Retournierte Stück je Grund (Gesamtzeitraum, View-Spalte). */
  units: number | null;
  /** Anteil an allen Retouren (View-Spalte share). */
  share: number | null;
}

/** Kacheln "Quote gesamt / je Marktplatz" aus rpt.v_return_rate_marketplace. */
export function marketplaceTiles(rows: ReturnRateMarketplaceRow[]): {
  label: string;
  returnRate: number | null;
}[] {
  const tiles: { label: string; returnRate: number | null }[] = [];
  const total = rows.find((row) => asFlag(row.is_total) === true);
  if (total) {
    tiles.push({ label: total.marketplace_name, returnRate: total.return_rate });
  }
  for (const code of MARKETPLACE_CODES) {
    const row = rows.find(
      (candidate) => candidate.marketplace_code === code && asFlag(candidate.is_total) !== true,
    );
    if (row) {
      tiles.push({ label: row.marketplace_name, returnRate: row.return_rate });
    }
  }
  return tiles;
}

/** Gründe gesamt aus rpt.v_return_reasons_total (is_total = 1), nach Anteil sortiert. */
export function totalReasons(rows: ReturnReasonsTotalRow[]): ReasonBar[] {
  return rows
    .filter((row) => asFlag(row.is_total) === true)
    .map((row) => ({ reason: row.reason, units: row.units_returned, share: row.share }))
    .sort((a, b) => (b.share ?? 0) - (a.share ?? 0));
}
