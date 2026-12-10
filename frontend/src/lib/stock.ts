// Reine Helfer für die Seite "Lager" (D4): zählen, sortieren und Balken
// bei 240 Tagen kappen (Anzeige-Regel aus dem Auftrag). Alle Kennzahlen
// (Reichweite, Status, Ausverkaufsdatum) kommen fertig aus der View.

import type { StockCoverageRow } from '../data/types';

/** Balkenlänge wird ab dieser Reichweite gekappt (Auftrag D4). */
export const COVERAGE_CAP = 240;

/** Anzeigereihenfolge der Status: kritisch zuerst. */
const STATUS_ORDER: Record<string, number> = {
  kritisch: 0,
  warnung: 1,
  ok: 2,
  'überbestand': 3,
  unbekannt: 4,
};

export interface StockCounts {
  /** kritisch: Reichweite < Lieferzeit – Engpass nicht mehr vermeidbar. */
  kritisch: number;
  /** warnung: Reichweite < 30 Tage – Engpass droht. */
  warnung: number;
  overstock: number;
}

/** Zähler für die Kacheln (reines Zählen der Status-Spalte der View). */
export function countStockStatus(rows: StockCoverageRow[]): StockCounts {
  let kritisch = 0;
  let warnung = 0;
  let overstock = 0;
  for (const row of rows) {
    if (row.status === 'kritisch') kritisch += 1;
    if (row.status === 'warnung') warnung += 1;
    if (row.status === 'überbestand') overstock += 1;
  }
  return { kritisch, warnung, overstock };
}

/** Tabellenreihenfolge: kritisch zuerst, dann Rest nach Status und Reichweite. */
export function sortStockRows(rows: StockCoverageRow[]): StockCoverageRow[] {
  return [...rows].sort((a, b) => {
    const orderA = STATUS_ORDER[a.status ?? ''] ?? 9;
    const orderB = STATUS_ORDER[b.status ?? ''] ?? 9;
    if (orderA !== orderB) return orderA - orderB;
    return (a.coverage_days ?? Number.POSITIVE_INFINITY) - (b.coverage_days ?? Number.POSITIVE_INFINITY);
  });
}

/** Zeilen für das Reichweiten-Diagramm: nur mit Reichweite, kürzeste zuerst. */
export function chartStockRows(rows: StockCoverageRow[]): StockCoverageRow[] {
  return rows
    .filter((row) => row.coverage_days !== null)
    .sort((a, b) => (a.coverage_days ?? 0) - (b.coverage_days ?? 0));
}

/** Balkenlänge: Reichweite, ab COVERAGE_CAP gekappt. */
export function cappedCoverage(days: number | null): number | null {
  if (days === null) return null;
  return Math.min(days, COVERAGE_CAP);
}

/** Balkenfarbe nach Status (Farbwelt des Mockups). */
export function stockStatusColor(status: string | null): string {
  switch (status) {
    case 'kritisch':
    case 'warnung':
      return '#A63D2F';
    case 'überbestand':
      return '#C9A27E';
    default:
      return '#2F5D62';
  }
}

/** CSS-Klasse für die Statusanzeige in der Tabelle. */
export function stockStatusClass(status: string | null): string {
  switch (status) {
    case 'kritisch':
      return 'status-kritisch';
    case 'warnung':
      return 'status-warnung';
    case 'überbestand':
      return 'status-ueberbestand';
    default:
      return 'status-ok';
  }
}
