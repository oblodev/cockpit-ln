// Reine Helfer für die Seite Überblick: sortieren, filtern und additive
// Summen (erlaubt laut M4-SPEC). Quoten (TACoS, Abweichungen, Retourenquote)
// werden hier NICHT berechnet – die kommen fertig aus den Views.

import type { AdTacosRow, KpiMonthRow, PlanActualRow } from '../data/types';

/** Monate aufsteigend sortieren (month_start ist "YYYY-MM-01", Textsortierung genügt). */
export function sortedMonthStarts(rows: KpiMonthRow[]): string[] {
  return rows.map((row) => row.month_start).sort();
}

/** month_start des Vormonats ("2026-11-01" -> "2026-10-01"). */
export function previousMonthStart(monthStart: string): string {
  const [year, month] = monthStart.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 2, 1));
  return date.toISOString().slice(0, 10);
}

export interface PlanTotals {
  plannedRevenue: number | null;
  plannedMargin: number | null;
}

/**
 * Soll-Umsatz und Soll-DB je Monat: additive Summen der Spalten
 * planned_net_revenue / planned_contribution_margin über die Marktplätze.
 */
export function planTotalsByMonth(rows: PlanActualRow[]): Map<string, PlanTotals> {
  const totals = new Map<string, PlanTotals>();
  for (const row of rows) {
    const current = totals.get(row.month_start) ?? {
      plannedRevenue: null,
      plannedMargin: null,
    };
    if (row.planned_net_revenue !== null) {
      current.plannedRevenue = (current.plannedRevenue ?? 0) + row.planned_net_revenue;
    }
    if (row.planned_contribution_margin !== null) {
      current.plannedMargin = (current.plannedMargin ?? 0) + row.planned_contribution_margin;
    }
    totals.set(row.month_start, current);
  }
  return totals;
}

export interface MarketplaceTacos {
  code: string;
  label: string;
  tacos: number | null;
  adDataComplete: boolean | null;
}

/** Anzeigereihenfolge und deutsche Namen der Marktplätze. */
const MARKETPLACES: { code: string; label: string }[] = [
  { code: 'AMAZON', label: 'Amazon' },
  { code: 'OTTO', label: 'Otto' },
  { code: 'BOL', label: 'bol.com' },
];

/** TACoS je Marktplatz für einen Monat – Werte direkt aus rpt.v_ad_tacos. */
export function tacosForMonth(rows: AdTacosRow[], monthStart: string): MarketplaceTacos[] {
  const byCode = new Map(rows.filter((row) => row.month_start === monthStart)
    .map((row) => [row.marketplace_code, row]));
  return MARKETPLACES.map(({ code, label }) => {
    const row = byCode.get(code);
    return {
      code,
      label,
      tacos: row?.tacos ?? null,
      adDataComplete: row?.ad_data_complete ?? null,
    };
  });
}

/** CSS-Klasse je Empfehlungsbereich (Farben wie im Mockup). */
export function areaClass(area: string): string {
  switch (area.toLowerCase()) {
    case 'deckungsbeitrag':
      return 'area-margin';
    case 'lager':
      return 'area-stock';
    case 'werbung':
      return 'area-ads';
    default:
      return 'area-other';
  }
}
