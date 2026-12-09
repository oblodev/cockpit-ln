import { describe, expect, it } from 'vitest';
import type { AdTacosRow, KpiMonthRow, PlanActualRow } from '../data/types';
import {
  areaClass,
  planTotalsByMonth,
  previousMonthStart,
  sortedMonthStarts,
  tacosForMonth,
} from './overview';

function kpi(monthStart: string): KpiMonthRow {
  return {
    month_start: monthStart,
    net_revenue: 100,
    contribution_margin: 20,
    ad_spend: 5,
    returned_units: 10,
    refund_net: null,
    return_cost: null,
    ad_data_until: '2026-11-27',
    ad_data_complete: true,
  };
}

describe('previousMonthStart', () => {
  it('liefert den Vormonat', () => {
    expect(previousMonthStart('2026-11-01')).toBe('2026-10-01');
  });

  it('springt über den Jahreswechsel', () => {
    expect(previousMonthStart('2026-01-01')).toBe('2025-12-01');
  });
});

describe('sortedMonthStarts', () => {
  it('sortiert Monate aufsteigend', () => {
    const rows = [kpi('2026-11-01'), kpi('2025-12-01'), kpi('2026-05-01')];
    expect(sortedMonthStarts(rows)).toEqual(['2025-12-01', '2026-05-01', '2026-11-01']);
  });
});

describe('planTotalsByMonth', () => {
  it('summiert Soll-Umsatz und Soll-DB additiv über die Marktplätze', () => {
    const rows: PlanActualRow[] = [
      {
        month_start: '2026-11-01',
        marketplace_code: 'AMAZON',
        actual_net_revenue: 10,
        planned_net_revenue: 100,
        revenue_deviation: null,
        actual_contribution_margin: 1,
        planned_contribution_margin: 10,
        margin_deviation: null,
        ad_data_until: null,
        ad_data_complete: true,
      },
      {
        month_start: '2026-11-01',
        marketplace_code: 'OTTO',
        actual_net_revenue: 5,
        planned_net_revenue: 50,
        revenue_deviation: null,
        actual_contribution_margin: 2,
        planned_contribution_margin: 5,
        margin_deviation: null,
        ad_data_until: null,
        ad_data_complete: true,
      },
    ];
    const totals = planTotalsByMonth(rows);
    expect(totals.get('2026-11-01')).toEqual({
      plannedRevenue: 150,
      plannedMargin: 15,
    });
  });

  it('lässt Monate ohne Soll leer (null)', () => {
    const rows: PlanActualRow[] = [
      {
        month_start: '2026-11-01',
        marketplace_code: 'AMAZON',
        actual_net_revenue: 10,
        planned_net_revenue: null,
        revenue_deviation: null,
        actual_contribution_margin: null,
        planned_contribution_margin: null,
        margin_deviation: null,
        ad_data_until: null,
        ad_data_complete: true,
      },
    ];
    expect(planTotalsByMonth(rows).get('2026-11-01')).toEqual({
      plannedRevenue: null,
      plannedMargin: null,
    });
  });
});

describe('tacosForMonth', () => {
  it('filtert auf den Monat und sortiert Amazon, Otto, bol.com', () => {
    const rows: AdTacosRow[] = [
      {
        month_start: '2026-11-01',
        marketplace_code: 'BOL',
        spend: 1,
        net_revenue: 100,
        tacos: 0.01,
        ad_data_until: '2026-11-27',
        ad_data_complete: false,
      },
      {
        month_start: '2026-11-01',
        marketplace_code: 'AMAZON',
        spend: 9,
        net_revenue: 100,
        tacos: 0.09,
        ad_data_until: '2026-11-30',
        ad_data_complete: true,
      },
      {
        month_start: '2026-10-01',
        marketplace_code: 'AMAZON',
        spend: 5,
        net_revenue: 100,
        tacos: 0.05,
        ad_data_until: '2026-11-30',
        ad_data_complete: true,
      },
    ];
    const result = tacosForMonth(rows, '2026-11-01');
    expect(result.map((entry) => entry.code)).toEqual(['AMAZON', 'OTTO', 'BOL']);
    expect(result[0].tacos).toBe(0.09);
    expect(result[1].tacos).toBeNull();
    expect(result[2].adDataComplete).toBe(false);
  });
});

describe('areaClass', () => {
  it('ordnet die Bereiche den Farben des Mockups zu', () => {
    expect(areaClass('Deckungsbeitrag')).toBe('area-margin');
    expect(areaClass('Lager')).toBe('area-stock');
    expect(areaClass('Werbung')).toBe('area-ads');
    expect(areaClass('Sonstiges')).toBe('area-other');
  });
});
