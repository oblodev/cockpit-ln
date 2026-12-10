// Reine Helfer für die Seite "Datenqualität" (D5): Ampel-Zähler, Status-Texte
// und die generische Anzeige der Detail-Zeilen (nur Formatierung).

import type { CheckSummaryRow, JsonRow } from '../data/types';
import {
  formatDate,
  formatDateTimeVienna,
  formatEuro,
  formatMonthYear,
  formatNumber,
  formatPercent,
  formatPercentSigned,
} from './format';
import { marketplaceLabel } from './marketplaces';

export type QaStatus = 'rot' | 'gelb' | 'gruen';

export const STATUS_LABEL: Record<QaStatus, string> = {
  rot: 'Rot',
  gelb: 'Gelb',
  gruen: 'Grün',
};

export const STATUS_COLOR: Record<QaStatus, string> = {
  rot: '#A63D2F',
  gelb: '#D9A441',
  gruen: '#4F7A5A',
};

export const STATUS_LEGEND: Record<QaStatus, string> = {
  rot: 'Abweichung, prüfen',
  gelb: 'auffällig, im ETL bereinigt',
  gruen: 'ohne Befund',
};

export function isQaStatus(value: string): value is QaStatus {
  return value === 'rot' || value === 'gelb' || value === 'gruen';
}

/** Ampel-Zähler über die Prüfungen. */
export function statusCounts(rows: CheckSummaryRow[]): Record<QaStatus, number> {
  const counts = { rot: 0, gelb: 0, gruen: 0 };
  for (const row of rows) {
    if (isQaStatus(row.status)) counts[row.status] += 1;
  }
  return counts;
}

/** Prüfungen nach sort_order (wie die View es vorgibt). */
export function checksSorted(rows: CheckSummaryRow[]): CheckSummaryRow[] {
  return [...rows].sort((a, b) => a.sort_order - b.sort_order);
}

/** Detail-View einer Prüfung: qa.v_<check_code>. */
export function detailViewName(checkCode: string): string {
  return `qa.v_${checkCode}`;
}

/** Spalten einer Detail-Tabelle: Schlüssel der ersten Zeile, in ihrer Reihenfolge. */
export function detailColumns(rows: JsonRow[]): string[] {
  return rows.length > 0 ? Object.keys(rows[0]) : [];
}

/** Spalten der Detail-Views mit lesbaren deutschen Titeln. */
export const COLUMN_LABELS: Record<string, string> = {
  month_start: 'Monat',
  marketplace_code: 'Marktplatz',
  marketplace: 'Marktplatz',
  marketplace_name: 'Marktplatz',
  order_id: 'Bestellnummer',
  order_date: 'Bestelldatum',
  sku: 'SKU',
  product_name: 'Produkt',
  amount_type: 'Gebührenart',
  issue: 'Befund',
  expected_amount: 'Erwartet',
  settlement_amount: 'Im Settlement',
  marketplace_net_revenue: 'Marktplatz-Report',
  accounting_net_revenue: 'Buchhaltung',
  difference_amount: 'Differenz',
  deviation: 'Abweichung',
  snapshot_date: 'Tag',
  stock_before: 'Bestand vorher',
  stock_after: 'Bestand danach',
  units_sold: 'Verkaufte Stück',
  units_resellable_returned: 'Retouren (wiederverkäuflich)',
  expected_drop: 'Erwarteter Rückgang',
  actual_drop: 'Tatsächlicher Rückgang',
  unexplained_units: 'Unerklärter Rückgang',
  delivered_count: 'Geliefert',
  missing_date: 'Fehlender Tag',
  ship_country: 'Lieferland',
  delivered_price: 'Gelieferter Preis',
  list_price: 'Listenpreis',
  source_name: 'Quelle',
  as_of_date: 'Stichtag',
  last_date: 'Letzter Datenstand',
  days_behind: 'Tage dahinter',
  loaded_at: 'Geladen am',
  status: 'Status',
};

/** Lesbarer deutscher Spaltentitel (unbekannte Schlüssel unverändert). */
export function columnLabel(key: string): string {
  return COLUMN_LABELS[key] ?? key;
}

/**
 * Generische Zellanzeige: Datum und Datum-Zeit, Euro, Prozent und Stückzahlen
 * anhand des Spaltennamens deutsch formatieren – reine Darstellung,
 * keine Berechnung.
 */
export function formatQaValue(key: string, value: string | number | boolean | null): string {
  if (value === null || value === undefined) return '–';
  if (typeof value === 'boolean') return value ? 'ja' : 'nein';
  if (typeof value === 'string') {
    if (/^\d{4}-\d{2}-\d{2}T/.test(value)) return formatDateTimeVienna(value);
    if (key === 'month_start') return formatMonthYear(value);
    // Marktplatz-Codes als Klartext anzeigen (OTTO -> Otto)
    if (key === 'marketplace_code') return marketplaceLabel(value);
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDate(value);
    return value;
  }
  // Abweichungen mit Vorzeichen, passend zum Befundsatz (+4,2 % / −4,2 %)
  if (/deviation/i.test(key)) {
    return formatPercentSigned(value);
  }
  if (/(pct|rate|acos|tacos|share|margin)/i.test(key)) {
    return formatPercent(value);
  }
  if (/(amount|revenue|price|spend|cost|fee)/i.test(key)) {
    return formatEuro(value, 2);
  }
  if (/(unit|count|click|impression|rows|days|stock|quantity|drop)/i.test(key)) {
    return formatNumber(value, 0);
  }
  return formatNumber(value, 2);
}

/**
 * true, wenn eine Spalte Zahlen enthält (rechtsbündig); Text bleibt links.
 */
export function isNumericColumn(rows: JsonRow[], column: string): boolean {
  return rows.some((row) => typeof row[column] === 'number');
}
