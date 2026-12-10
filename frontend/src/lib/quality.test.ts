import { describe, expect, it } from 'vitest';
import type { CheckSummaryRow } from '../data/types';
import {
  checksSorted,
  columnLabel,
  detailColumns,
  detailViewName,
  formatQaValue,
  isNumericColumn,
  isQaStatus,
  statusCounts,
} from './quality';

function checkRow(overrides: Partial<CheckSummaryRow> = {}): CheckSummaryRow {
  return {
    sort_order: 1,
    check_code: 'revenue_reconciliation',
    check_name: 'Umsatzabgleich',
    description: 'Vergleich',
    data_layer: 'core',
    status: 'rot',
    affected_rows: 1,
    finding: 'Befund',
    tolerance: 'bis 1 % grün',
    ...overrides,
  };
}

describe('statusCounts', () => {
  it('zählt rot/gelb/gruen über die Prüfungen', () => {
    const rows = [
      checkRow({ status: 'rot' }),
      checkRow({ status: 'gelb', sort_order: 2 }),
      checkRow({ status: 'gelb', sort_order: 3 }),
      checkRow({ status: 'gruen', sort_order: 4 }),
    ];
    expect(statusCounts(rows)).toEqual({ rot: 1, gelb: 2, gruen: 1 });
  });

  it('ignoriert unbekannte Statuswerte', () => {
    expect(statusCounts([checkRow({ status: 'sonstiges' })])).toEqual({ rot: 0, gelb: 0, gruen: 0 });
  });
});

describe('isQaStatus', () => {
  it('erkennt die drei Ampel-Status', () => {
    expect(isQaStatus('rot')).toBe(true);
    expect(isQaStatus('gelb')).toBe(true);
    expect(isQaStatus('gruen')).toBe(true);
    expect(isQaStatus('Gruen')).toBe(false);
  });
});

describe('checksSorted', () => {
  it('sortiert nach sort_order, ohne die Ursprungsliste zu ändern', () => {
    const rows = [checkRow({ sort_order: 3 }), checkRow({ sort_order: 1 })];
    const sorted = checksSorted(rows);
    expect(sorted.map((row) => row.sort_order)).toEqual([1, 3]);
    expect(rows[0].sort_order).toBe(3);
  });
});

describe('detailViewName', () => {
  it('bildet den Detail-View-Namen aus dem check_code', () => {
    expect(detailViewName('revenue_reconciliation')).toBe('qa.v_revenue_reconciliation');
    expect(detailViewName('data_freshness')).toBe('qa.v_data_freshness');
  });
});

describe('columnLabel', () => {
  it('übersetzt bekannte Spalten lesbar und lässt unbekannte unverändert', () => {
    expect(columnLabel('marketplace_net_revenue')).toBe('Marktplatz-Report');
    expect(columnLabel('loaded_at')).toBe('Geladen am');
    expect(columnLabel('snapshot_date')).toBe('Tag');
    expect(columnLabel('unbekannt')).toBe('unbekannt');
  });
});

describe('isNumericColumn', () => {
  it('erkennt Zahlenspalten für die Rechtsausrichtung', () => {
    const rows: { a: number | string; status: string }[] = [
      { a: 1, status: 'rot' },
    ];
    expect(isNumericColumn(rows as never, 'a')).toBe(true);
    expect(isNumericColumn(rows as never, 'status')).toBe(false);
  });
});

describe('detailColumns', () => {
  it('liefert die Spaltenschlüssel der ersten Zeile', () => {
    expect(detailColumns([{ month_start: '2026-08-01', status: 'rot' }])).toEqual([
      'month_start',
      'status',
    ]);
    expect(detailColumns([])).toEqual([]);
  });
});

describe('formatQaValue', () => {
  it('formatiert Abweichungen mit Vorzeichen, passend zum Befundsatz', () => {
    expect(formatQaValue('deviation', 0.042)).toBe('+4,2 %');
    expect(formatQaValue('deviation', -0.042)).toBe('−4,2 %');
  });

  it('formatiert Anteils-Spalten als Prozent', () => {
    expect(formatQaValue('share', 0.28)).toBe('28,0 %');
  });

  it('formatiert Betrags-Spalten als Euro mit zwei Nachkommastellen', () => {
    expect(formatQaValue('delivered_price', 1999)).toBe('1.999,00\u00a0€');
    expect(formatQaValue('expected_amount', 48.21)).toBe('48,21\u00a0€');
  });

  it('formatiert Stück- und Zählerspalten ohne Nachkommastellen', () => {
    expect(formatQaValue('unexplained_units', 40)).toBe('40');
    expect(formatQaValue('affected_rows', 3)).toBe('3');
  });

  it('formatiert Monatsspalten als 08/2026 statt 01.08.2026', () => {
    expect(formatQaValue('month_start', '2026-08-01')).toBe('08/2026');
  });

  it('zeigt Marktplatz-Codes als Klartext (OTTO -> Otto)', () => {
    expect(formatQaValue('marketplace_code', 'AMAZON')).toBe('Amazon');
    expect(formatQaValue('marketplace_code', 'OTTO')).toBe('Otto');
    expect(formatQaValue('marketplace_code', 'BOL')).toBe('bol.com');
    // unbekannte Codes bleiben unverändert
    expect(formatQaValue('marketplace_code', 'EBAY')).toBe('EBAY');
  });

  it('formatiert ISO-Datum-Strings als Datum und Booleans als ja/nein', () => {
    expect(formatQaValue('missing_date', '2026-03-14')).toBe('14.03.2026');
    expect(formatQaValue('above_target', true)).toBe('ja');
  });

  it('zeigt loaded_at (UTC ohne Zone) als Wiener Ortszeit', () => {
    expect(formatQaValue('loaded_at', '2026-11-28T06:00:00')).toBe('28.11.2026, 07:00');
  });

  it('formatiert Stückzahlen ohne Nachkommastellen', () => {
    expect(formatQaValue('actual_drop', 40)).toBe('40');
    expect(formatQaValue('unexplained_units', 40)).toBe('40');
  });

  it('zeigt für null einen Gedankenstrich und sonstige Zahlen mit zwei Stellen', () => {
    expect(formatQaValue('irgendwas', null)).toBe('–');
    expect(formatQaValue('other', 1.5)).toBe('1,50');
  });
});
