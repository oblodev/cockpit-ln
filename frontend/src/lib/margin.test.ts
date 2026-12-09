import { describe, expect, it } from 'vitest';
import type { ContributionMarginRow } from '../data/types';
import {
  filterMarginRows,
  immatureMonthStarts,
  incompleteAdData,
  marginCountries,
  marginTableRows,
  returnsImmature,
  sumMarginRows,
  waterfallSteps,
} from './margin';

function cmRow(overrides: Partial<ContributionMarginRow> = {}): ContributionMarginRow {
  return {
    month_start: '2026-11-01',
    marketplace_code: 'AMAZON',
    country_code: 'DE',
    sku: 'SK-1',
    product_name: 'Produkt 1',
    revenue_net: 100,
    refund_net: 0,
    revenue_net_after_refunds: 100,
    units_sold: 10,
    units_returned: 1,
    units_kept: 9,
    purchase_cost: 40,
    marketplace_fee: 15,
    fulfillment_shipping_cost: 10,
    ad_cost: 5,
    return_cost: 2,
    contribution_margin: 28,
    contribution_margin_ratio: 0.28,
    ad_data_until: '2026-11-30',
    ad_data_complete: true,
    ...overrides,
  };
}

describe('filterMarginRows', () => {
  const rows = [
    cmRow(),
    cmRow({ month_start: '2026-10-01', sku: 'SK-2' }),
    cmRow({ marketplace_code: 'BOL', country_code: 'NL', sku: 'SK-3' }),
  ];

  it('filtert nach Monat, Marktplatz und Land', () => {
    expect(filterMarginRows(rows, { month: '2026-11-01', marketplace: null, country: null }))
      .toEqual([rows[0], rows[2]]);
    expect(filterMarginRows(rows, { month: null, marketplace: 'BOL', country: 'NL' }))
      .toEqual([rows[2]]);
  });

  it('leere Filter bedeuten "alle"', () => {
    expect(filterMarginRows(rows, { month: '', marketplace: '', country: '' })).toHaveLength(3);
    expect(filterMarginRows(rows, { month: null, marketplace: null, country: null })).toHaveLength(3);
  });

  it('lässt Zeilen ohne month_start (Gesamtzeitraum-View) bei Monat = null durch', () => {
    const total = { ...cmRow(), month_start: undefined } as unknown as ContributionMarginRow;
    expect(filterMarginRows([total], { month: null, marketplace: null, country: null }))
      .toHaveLength(1);
  });
});

describe('marginCountries', () => {
  it('liefert die Länder sortiert und ohne Dubletten', () => {
    const rows = [cmRow({ country_code: 'NL' }), cmRow({ country_code: 'AT' }), cmRow({ country_code: 'DE' })];
    expect(marginCountries(rows)).toEqual(['AT', 'DE', 'NL']);
  });
});

describe('sumMarginRows', () => {
  it('summiert nur die additiven Bausteine', () => {
    const sums = sumMarginRows([cmRow(), cmRow({ sku: 'SK-2' })]);
    expect(sums.revenue).toBe(200);
    expect(sums.purchase).toBe(80);
    expect(sums.margin).toBe(56);
  });

  it('behandelt null-Spalten als 0', () => {
    const sums = sumMarginRows([cmRow({ ad_cost: null, contribution_margin: null })]);
    expect(sums.ads).toBe(0);
    expect(sums.margin).toBe(0);
  });
});

describe('waterfallSteps', () => {
  it('baut Umsatz -> Kostenbausteine -> DB in der richtigen Reihenfolge', () => {
    const steps = waterfallSteps({
      revenue: 200,
      purchase: 80,
      fees: 30,
      shipping: 20,
      ads: 10,
      returns: 4,
      margin: 56,
    });
    expect(steps.map((step) => step.label)).toEqual([
      'Umsatz',
      'Einkaufspreis',
      'Marktplatzgebühren',
      'Versand/Fulfillment',
      'Werbekosten',
      'Retourenkosten',
      'Deckungsbeitrag',
    ]);
    expect(steps[0]).toMatchObject({ start: 0, end: 200, kind: 'start' });
    // jeder Kostenblock schließt am vorherigen Stand an
    expect(steps[1]).toMatchObject({ start: 120, end: 200, kind: 'cost' });
    expect(steps[2]).toMatchObject({ start: 90, end: 120 });
    expect(steps[3]).toMatchObject({ start: 70, end: 90 });
    expect(steps[4]).toMatchObject({ start: 60, end: 70 });
    expect(steps[5]).toMatchObject({ start: 56, end: 60 });
    expect(steps[6]).toMatchObject({ start: 0, end: 56, kind: 'result' });
  });

  it('landet auch bei negativem DB unter null', () => {
    const steps = waterfallSteps({
      revenue: 100,
      purchase: 60,
      fees: 30,
      shipping: 10,
      ads: 5,
      returns: 5,
      margin: -10,
    });
    expect(steps[6]).toMatchObject({ start: 0, end: -10, kind: 'result' });
  });

  it('nimmt den DB-Balken aus der View-Summe (sums.margin), nicht aus der Restrechnung', () => {
    const steps = waterfallSteps({
      revenue: 200,
      purchase: 80,
      fees: 30,
      shipping: 20,
      ads: 10,
      returns: 4,
      margin: 86.5,
    });
    expect(steps[6]).toMatchObject({ start: 0, end: 86.5, kind: 'result' });
  });
});

describe('marginTableRows', () => {
  it('mappt View-Zeilen direkt und sortiert schwächste zuerst', () => {
    const rows = [
      cmRow({ sku: 'A', contribution_margin: 50, contribution_margin_ratio: 0.5 }),
      cmRow({ sku: 'B', contribution_margin: -10, contribution_margin_ratio: -0.1 }),
    ];
    const table = marginTableRows(rows);
    expect(table[0].sku).toBe('B');
    expect(table[0].dbRatio).toBe(-0.1);
    expect(table[0].returnRate).toBeNull();
    expect(table[1].sku).toBe('A');
  });

  it('reicht die Retourenquote der Einzelmonats-Zeile durch (D1c)', () => {
    const rows = [cmRow({ sku: 'C', return_rate: 0.09, return_data_mature: true })];
    const table = marginTableRows(rows);
    expect(table[0].returnRate).toBe(0.09);
  });

  it('nimmt DB-Marge und Retourenquote im Gesamtzeitraum aus der View (v_contribution_margin_total)', () => {
    const totalRow = {
      marketplace_code: 'BOL',
      country_code: 'NL',
      sku: 'BK-BA',
      product_name: 'Brotkasten Bambus',
      revenue_net_after_refunds: 6420,
      purchase_cost: 3000,
      marketplace_fee: 900,
      fulfillment_shipping_cost: 800,
      ad_cost: 400,
      return_cost: 2000,
      contribution_margin: -680,
      contribution_margin_ratio: -0.106,
      return_rate: 0.312,
    };
    const table = marginTableRows([totalRow]);
    expect(table[0]).toMatchObject({
      sku: 'BK-BA',
      revenue: 6420,
      db: -680,
      dbRatio: -0.106,
      returnRate: 0.312,
    });
  });
});

describe('returnsImmature', () => {
  it('erkennt unreife Retouren (return_data_mature = false oder 0)', () => {
    expect(
      returnsImmature([cmRow({ sku: 'A', return_data_mature: false })]),
    ).toBe(true);
    expect(returnsImmature([cmRow({ sku: 'B', return_data_mature: 0 })])).toBe(true);
  });

  it('liefert false bei gereiften oder fehlenden Angaben', () => {
    expect(returnsImmature([cmRow({ sku: 'C', return_data_mature: true })])).toBe(false);
    expect(returnsImmature([cmRow({ sku: 'D' })])).toBe(false);
    expect(returnsImmature([])).toBe(false);
  });
});

describe('immatureMonthStarts', () => {
  it('liefert die Monate mit noch nicht gereiften Retouren (auch als 0)', () => {
    const rows = [
      { month_start: '2026-10-01', return_data_mature: true },
      { month_start: '2026-11-01', return_data_mature: false },
      { month_start: '2026-12-01', return_data_mature: 0 },
    ];
    expect(immatureMonthStarts(rows)).toEqual(['2026-11-01', '2026-12-01']);
  });

  it('liefert eine leere Liste bei gereiften oder fehlenden Angaben', () => {
    expect(
      immatureMonthStarts([
        { month_start: '2026-10-01', return_data_mature: true },
        { month_start: '2026-09-01' },
      ]),
    ).toEqual([]);
    expect(immatureMonthStarts([])).toEqual([]);
  });
});

describe('incompleteAdData', () => {
  it('liefert ad_data_until der ersten unvollständigen Zeile', () => {
    const rows = [
      cmRow(),
      cmRow({ ad_data_complete: false, ad_data_until: '2026-11-27', sku: 'SK-9' }),
    ];
    expect(incompleteAdData(rows)).toBe('2026-11-27');
  });

  it('liefert null, wenn alle Zeilen vollständig sind', () => {
    expect(incompleteAdData([cmRow()])).toBeNull();
  });
});
