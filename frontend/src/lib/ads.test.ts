import { describe, expect, it } from 'vitest';
import type { AdEfficiencyRow } from '../data/types';
import {
  campaignHistory,
  campaignVerdict,
  campaignsByMonth,
  topAcosCampaign,
} from './ads';

function adRow(overrides: Partial<AdEfficiencyRow> = {}): AdEfficiencyRow {
  return {
    month_start: '2026-11-01',
    marketplace_code: 'AMAZON',
    campaign_name: 'Kampagne A',
    spend: 100,
    ad_sales_net: 400,
    clicks: 50,
    impressions: 1000,
    ctr: 0.05,
    acos: 0.25,
    target_acos: 0.25,
    above_target: false,
    ad_data_until: '2026-11-30',
    ad_data_complete: true,
    ...overrides,
  };
}

describe('campaignsByMonth', () => {
  it('filtert den Monat und sortiert nach ACoS absteigend, ohne ACoS ans Ende', () => {
    const rows = [
      adRow({ campaign_name: 'A', acos: 0.24 }),
      adRow({ campaign_name: 'B', acos: 0.48 }),
      adRow({ campaign_name: 'C', acos: null, ad_sales_net: 0, above_target: null }),
      adRow({ campaign_name: 'D', acos: 0.9, month_start: '2026-10-01' }),
    ];
    expect(campaignsByMonth(rows, '2026-11-01').map((r) => r.campaign_name)).toEqual([
      'B',
      'A',
      'C',
    ]);
  });
});

describe('campaignHistory', () => {
  it('liefert alle Monate einer Kampagne aufsteigend', () => {
    const rows = [
      adRow({ month_start: '2026-11-01' }),
      adRow({ month_start: '2026-09-01' }),
      adRow({ month_start: '2026-11-01', campaign_name: 'Andere' }),
    ];
    expect(campaignHistory(rows, 'AMAZON', 'Kampagne A').map((r) => r.month_start)).toEqual([
      '2026-09-01',
      '2026-11-01',
    ]);
  });
});

describe('topAcosCampaign', () => {
  it('findet die Kampagne mit dem höchsten ACoS im Monat', () => {
    const rows = [
      adRow({ campaign_name: 'A', acos: 0.3 }),
      adRow({ campaign_name: 'B', acos: 0.51 }),
    ];
    expect(topAcosCampaign(rows, '2026-11-01')?.campaign_name).toBe('B');
  });

  it('liefert null, wenn keine Zeile ACoS hat', () => {
    expect(topAcosCampaign([adRow({ acos: null })], '2026-11-01')).toBeNull();
    expect(topAcosCampaign([], '2026-11-01')).toBeNull();
  });
});

describe('campaignVerdict', () => {
  it('bewertet über Ziel / im Ziel / kein Werbeumsatz', () => {
    expect(campaignVerdict(adRow({ above_target: true }))).toEqual({ label: 'über Ziel', tone: 'bad' });
    expect(campaignVerdict(adRow({ above_target: false }))).toEqual({ label: 'im Ziel', tone: 'good' });
    expect(campaignVerdict(adRow({ above_target: null }))).toEqual({
      label: 'kein Werbeumsatz',
      tone: 'neutral',
    });
  });

  it('bewertet auch die 1/0-Form aus dem Snapshot korrekt', () => {
    // Form aus dem Snapshot von 14:19: above_target als 1/0
    expect(campaignVerdict(adRow({ campaign_name: 'Thermobecher Herbst', acos: 0.5147, above_target: 1 })))
      .toEqual({ label: 'über Ziel', tone: 'bad' });
    expect(campaignVerdict(adRow({ campaign_name: 'Küche NL', acos: 0.219, above_target: 0 })))
      .toEqual({ label: 'im Ziel', tone: 'good' });
  });
});
