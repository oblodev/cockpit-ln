import { describe, expect, it } from 'vitest';
import type { StockCoverageRow } from '../data/types';
import {
  COVERAGE_CAP,
  cappedCoverage,
  chartStockRows,
  countStockStatus,
  sortStockRows,
  stockStatusClass,
  stockStatusColor,
} from './stock';

function stockRow(overrides: Partial<StockCoverageRow> = {}): StockCoverageRow {
  return {
    sku: 'SK-1',
    product_name: 'Produkt 1',
    as_of_date: '2026-11-30',
    quantity_on_hand: 100,
    avg_daily_sales: 2,
    coverage_days: 50,
    lead_time_days: 21,
    stockout_date: '2027-01-19',
    status: 'ok',
    ...overrides,
  };
}

describe('countStockStatus', () => {
  it('zählt kritisch, warnung und überbestand getrennt (Status der View)', () => {
    const rows = [
      stockRow({ sku: 'A', status: 'kritisch' }),
      stockRow({ sku: 'B', status: 'warnung' }),
      stockRow({ sku: 'B2', status: 'warnung' }),
      stockRow({ sku: 'C', status: 'überbestand' }),
      stockRow({ sku: 'D', status: 'überbestand' }),
      stockRow({ sku: 'E', status: 'ok' }),
    ];
    expect(countStockStatus(rows)).toEqual({ kritisch: 1, warnung: 2, overstock: 2 });
  });
});

describe('sortStockRows', () => {
  it('sortiert kritisch zuerst, danach Status und Reichweite', () => {
    const rows = [
      stockRow({ sku: 'E', status: 'ok', coverage_days: 100 }),
      stockRow({ sku: 'A', status: 'überbestand', coverage_days: 250 }),
      stockRow({ sku: 'B', status: 'warnung', coverage_days: 25 }),
      stockRow({ sku: 'C', status: 'kritisch', coverage_days: 20 }),
      stockRow({ sku: 'D', status: 'kritisch', coverage_days: 12 }),
    ];
    expect(sortStockRows(rows).map((row) => row.sku)).toEqual(['D', 'C', 'B', 'E', 'A']);
  });

  it('ordnet Zeilen ohne Reichweite ans Ende', () => {
    const rows = [
      stockRow({ sku: 'A', coverage_days: null, status: 'unbekannt' }),
      stockRow({ sku: 'B', coverage_days: 30, status: 'ok' }),
    ];
    expect(sortStockRows(rows).map((row) => row.sku)).toEqual(['B', 'A']);
  });
});

describe('chartStockRows', () => {
  it('nimmt nur Zeilen mit Reichweite und sortiert kürzeste zuerst', () => {
    const rows = [
      stockRow({ sku: 'A', coverage_days: 100 }),
      stockRow({ sku: 'B', coverage_days: null }),
      stockRow({ sku: 'C', coverage_days: 10 }),
    ];
    expect(chartStockRows(rows).map((row) => row.sku)).toEqual(['C', 'A']);
  });
});

describe('cappedCoverage', () => {
  it('kappt lange Balken bei 240 Tagen', () => {
    expect(cappedCoverage(250)).toBe(COVERAGE_CAP);
    expect(cappedCoverage(180)).toBe(180);
    expect(cappedCoverage(null)).toBeNull();
  });
});

describe('Statusfarben und -klassen', () => {
  it('ordnet die Status den Mockup-Farben zu', () => {
    expect(stockStatusColor('kritisch')).toBe('#A63D2F');
    expect(stockStatusColor('warnung')).toBe('#A63D2F');
    expect(stockStatusColor('überbestand')).toBe('#C9A27E');
    expect(stockStatusColor('ok')).toBe('#2F5D62');
    expect(stockStatusClass('kritisch')).toBe('status-kritisch');
    expect(stockStatusClass(null)).toBe('status-ok');
  });
});
