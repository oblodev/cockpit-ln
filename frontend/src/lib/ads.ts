// Reine Helfer für die Seite "Werbung" (D5): filtern, sortieren. ACoS/TACoS
// kommen fertig aus den Views und werden nie in JS berechnet.

import type { AdEfficiencyRow } from '../data/types';
import { asFlag } from './flags';

/** Kampagnen eines Monats, nach ACoS absteigend (höchster zuerst, ohne ACoS ans Ende). */
export function campaignsByMonth(
  rows: AdEfficiencyRow[],
  monthStart: string,
): AdEfficiencyRow[] {
  return rows
    .filter((row) => row.month_start === monthStart)
    .sort((a, b) => (b.acos ?? -1) - (a.acos ?? -1));
}

/** Zeilen einer Kampagne über alle Monate (für das ACoS-Liniendiagramm). */
export function campaignHistory(
  rows: AdEfficiencyRow[],
  marketplaceCode: string,
  campaignName: string,
): AdEfficiencyRow[] {
  return rows
    .filter(
      (row) => row.marketplace_code === marketplaceCode && row.campaign_name === campaignName,
    )
    .sort((a, b) => a.month_start.localeCompare(b.month_start));
}

/** Kampagne mit dem höchsten ACoS im Monat (für das Liniendiagramm), oder null. */
export function topAcosCampaign(
  rows: AdEfficiencyRow[],
  monthStart: string,
): AdEfficiencyRow | null {
  const monthRows = rows.filter((row) => row.month_start === monthStart && row.acos !== null);
  if (monthRows.length === 0) return null;
  return monthRows.reduce((best, row) => ((row.acos ?? 0) > (best.acos ?? 0) ? row : best));
}

/**
 * Bewertung einer Kampagne gegen das Ziel. above_target kommt je nach Export
 * als true/false (Datenvertrag) oder 1/0 an – asFlag normalisiert beides.
 */
export function campaignVerdict(row: AdEfficiencyRow): {
  label: string;
  tone: 'bad' | 'good' | 'neutral';
} {
  const flag = asFlag(row.above_target);
  if (flag === true) return { label: 'über Ziel', tone: 'bad' };
  if (flag === false) return { label: 'im Ziel', tone: 'good' };
  return { label: 'kein Werbeumsatz', tone: 'neutral' };
}
