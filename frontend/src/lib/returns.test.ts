import { describe, expect, it } from 'vitest';
import type {
  ReturnRateMarketplaceRow,
  ReturnRateRow,
  ReturnReasonsTotalRow,
  StockCoverageRow,
} from '../data/types';
import { heatCellClass, heatmapRows, marketplaceTiles, totalReasons } from './returns';

function rateRow(overrides: Partial<ReturnRateRow> = {}): ReturnRateRow {
  return {
    sku: 'SK-1',
    marketplace_code: 'AMAZON',
    units_sold: 100,
    units_returned: 10,
    return_rate: 0.1,
    top_reason: 'Gefällt nicht',
    ...overrides,
  };
}

describe('heatmapRows', () => {
  it('baut je SKU eine Zeile mit Zellen in Marktplatz-Reihenfolge', () => {
    const rows = [
      rateRow({ sku: 'A', marketplace_code: 'BOL', return_rate: 0.29 }),
      rateRow({ sku: 'A', marketplace_code: 'AMAZON', return_rate: 0.12 }),
      rateRow({ sku: 'B', marketplace_code: 'OTTO', return_rate: 0.05 }),
    ];
    const heatmap = heatmapRows(rows, null);
    expect(heatmap).toHaveLength(2);
    const rowA = heatmap.find((row) => row.sku === 'A');
    expect(rowA?.cells[0]?.return_rate).toBe(0.12);
    expect(rowA?.cells[1]).toBeUndefined();
    expect(rowA?.cells[2]?.return_rate).toBe(0.29);
  });

  it('sortiert nach der höchsten Quote der Zeile absteigend', () => {
    const rows = [
      rateRow({ sku: 'Niedrig', return_rate: 0.05 }),
      rateRow({ sku: 'Hoch', return_rate: 0.31 }),
    ];
    expect(heatmapRows(rows, null).map((row) => row.sku)).toEqual(['Hoch', 'Niedrig']);
  });

  it('reichert den Produktnamen per Anzeige-Lookup aus dem Lager an', () => {
    const stock: StockCoverageRow[] = [
      {
        sku: 'A',
        product_name: 'Produkt A',
        as_of_date: '2026-11-30',
        quantity_on_hand: 1,
        avg_daily_sales: 1,
        coverage_days: 1,
        lead_time_days: 1,
        stockout_date: null,
        status: 'ok',
      },
    ];
    const heatmap = heatmapRows([rateRow({ sku: 'A' })], stock);
    expect(heatmap[0].productName).toBe('Produkt A');
  });
});

describe('heatCellClass', () => {
  it('stuft die Zellenfarbe nach der Quote', () => {
    expect(heatCellClass(0.31)).toBe('heat-high');
    expect(heatCellClass(0.2)).toBe('heat-high');
    expect(heatCellClass(0.15)).toBe('heat-mid');
    expect(heatCellClass(0.09)).toBe('heat-low');
    expect(heatCellClass(0.02)).toBe('heat-none');
    expect(heatCellClass(null)).toBe('heat-empty');
  });
});

describe('marketplaceTiles', () => {
  it('liefert zuerst die Gesamtzeile, dann Amazon, Otto, bol.com (aus der View)', () => {
    const rows: ReturnRateMarketplaceRow[] = [
      { marketplace_code: 'OTTO', marketplace_name: 'Otto', is_total: false, units_sold: 24333, units_returned: 989, return_rate: 0.0406 },
      { marketplace_code: null, marketplace_name: 'Gesamt', is_total: true, units_sold: 98419, units_returned: 4109, return_rate: 0.0418 },
      { marketplace_code: 'BOL', marketplace_name: 'bol.com', is_total: false, units_sold: 19422, units_returned: 944, return_rate: 0.0486 },
      { marketplace_code: 'AMAZON', marketplace_name: 'Amazon', is_total: false, units_sold: 54664, units_returned: 2176, return_rate: 0.0398 },
    ];
    expect(marketplaceTiles(rows)).toEqual([
      { label: 'Gesamt', returnRate: 0.0418 },
      { label: 'Amazon', returnRate: 0.0398 },
      { label: 'Otto', returnRate: 0.0406 },
      { label: 'bol.com', returnRate: 0.0486 },
    ]);
  });
});

describe('totalReasons', () => {
  it('nimmt die Gesamtzeilen und sortiert nach Anteil', () => {
    const rows: ReturnReasonsTotalRow[] = [
      { marketplace_code: null, is_total: true, reason: 'Gefällt nicht', units_returned: 800, share: 0.24 },
      { marketplace_code: null, is_total: true, reason: 'Beschädigt angekommen', units_returned: 508, share: 0.1236 },
      { marketplace_code: 'AMAZON', is_total: false, reason: 'Beschädigt angekommen', units_returned: 100, share: 0.2 },
    ];
    expect(totalReasons(rows)).toEqual([
      { reason: 'Gefällt nicht', units: 800, share: 0.24 },
      { reason: 'Beschädigt angekommen', units: 508, share: 0.1236 },
    ]);
  });

  it('erkennt die 1/0-Form von is_total', () => {
    const rows: ReturnReasonsTotalRow[] = [
      { marketplace_code: null, is_total: 1, reason: 'Sonstiges', units_returned: 5, share: 0.05 },
    ];
    expect(totalReasons(rows)).toHaveLength(1);
  });
});
