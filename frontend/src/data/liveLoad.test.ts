import { describe, expect, it } from 'vitest';
import { DataError } from './client';
import {
  LIVE_CONCURRENCY,
  LIVE_SLOW_HINT_MS,
  liveNotice,
  livePendingText,
  mergeLiveResults,
  settleWithLimit,
  totalFailureMessage,
} from './liveLoad';
import type { ViewResponse } from './types';

type Rows = Record<'rpt.v_kpi_month' | 'qa.v_check_summary' | 'qa.v_payout_reconciliation', unknown[] | null>;
const VIEWS = ['rpt.v_kpi_month', 'qa.v_check_summary', 'qa.v_payout_reconciliation'] as const;

const snapshot: Rows = {
  'rpt.v_kpi_month': [{ month_start: '2026-10-01', source: 'snapshot' }],
  'qa.v_check_summary': [{ check_name: 'Umsatzabgleich', source: 'snapshot' }],
  'qa.v_payout_reconciliation': [{ marketplace_code: 'AMZ', source: 'snapshot' }],
};

function live(view: string, generatedAt = '2026-12-10T09:00:00Z'): PromiseSettledResult<ViewResponse<unknown>> {
  return { status: 'fulfilled', value: { view, generated_at: generatedAt, rows: [{ source: 'live' }] } };
}

function failed(message: string): PromiseSettledResult<ViewResponse<unknown>> {
  return { status: 'rejected', reason: new DataError(message) };
}

describe('mergeLiveResults', () => {
  it('nimmt alle Views live, wenn alle durchkommen', () => {
    const merged = mergeLiveResults(snapshot, VIEWS, VIEWS.map((v) => live(v)));
    expect(merged.source).toBe('live');
    expect(merged.failedViews).toEqual([]);
    expect(merged.generatedAt).toBe('2026-12-10T09:00:00Z');
    expect(merged.rows['qa.v_check_summary']).toEqual([{ source: 'live' }]);
  });

  it('behält bei Teilausfall die Snapshot-Zeilen der gescheiterten Views (Quelle gemischt)', () => {
    const merged = mergeLiveResults(snapshot, VIEWS, [
      live('rpt.v_kpi_month'),
      failed('/api/views/qa.v_check_summary antwortet mit HTTP 503'),
      failed('/api/views/qa.v_payout_reconciliation antwortet mit HTTP 503'),
    ]);
    expect(merged.source).toBe('mixed');
    expect(merged.rows['rpt.v_kpi_month']).toEqual([{ source: 'live' }]);
    expect(merged.rows['qa.v_check_summary']).toBe(snapshot['qa.v_check_summary']);
    expect(merged.rows['qa.v_payout_reconciliation']).toBe(snapshot['qa.v_payout_reconciliation']);
    expect(merged.failedViews).toEqual(['qa.v_check_summary', 'qa.v_payout_reconciliation']);
    // der Snapshot selbst bleibt unverändert
    expect(snapshot['rpt.v_kpi_month']).toEqual([{ month_start: '2026-10-01', source: 'snapshot' }]);
  });

  it('nimmt generated_at von der ersten live geladenen View', () => {
    const merged = mergeLiveResults(snapshot, VIEWS, [
      failed('503'),
      live('qa.v_check_summary', '2026-12-10T09:00:05Z'),
      live('qa.v_payout_reconciliation', '2026-12-10T09:00:07Z'),
    ]);
    expect(merged.generatedAt).toBe('2026-12-10T09:00:05Z');
  });

  it('wirft, wenn keine einzige View live kam – dann bleibt der Snapshot', () => {
    expect(() => mergeLiveResults(snapshot, VIEWS, VIEWS.map(() => failed('HTTP 503')))).toThrow(
      /keine View live geladen – HTTP 503/,
    );
  });
});

describe('liveNotice', () => {
  it('nennt Anzahl und Views', () => {
    expect(liveNotice(['qa.v_check_summary', 'qa.v_payout_reconciliation'])).toMatch(
      /^2 Views nicht live geladen, Snapshot angezeigt: qa\.v_check_summary, qa\.v_payout_reconciliation\./,
    );
    expect(liveNotice(['qa.v_check_summary'])).toMatch(/^1 View nicht live geladen/);
  });

  it('ist leer, wenn alles live kam', () => {
    expect(liveNotice([])).toBeNull();
  });
});

describe('totalFailureMessage', () => {
  it('sagt nach einem reinen Snapshot, dass der Snapshot bleibt, und bittet um einen erneuten Versuch', () => {
    expect(totalFailureMessage('snapshot', 'HTTP 503')).toBe(
      'Live laden ist fehlgeschlagen (HTTP 503). ' +
        'Der Snapshot bleibt sichtbar. ' +
        'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.',
    );
  });

  it('sagt nach einem Live-Stand, dass der bisherige Stand bleibt, und bittet um einen erneuten Versuch', () => {
    expect(totalFailureMessage('live', 'HTTP 503')).toBe(
      'Live laden ist fehlgeschlagen (HTTP 503). ' +
        'Es gibt keine neuen Daten – der bisherige Live-Stand bleibt sichtbar. ' +
        'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.',
    );
  });

  it('sagt nach einem gemischten Stand, dass genau dieser bleibt, und bittet um einen erneuten Versuch', () => {
    expect(totalFailureMessage('mixed', 'HTTP 503')).toBe(
      'Live laden ist fehlgeschlagen (HTTP 503). ' +
        'Es gibt keine neuen Daten – der bisherige gemischte Stand bleibt sichtbar. ' +
        'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.',
    );
  });
});

describe('livePendingText', () => {
  it('nennt den Aufwach-Hinweis und den Fortschritt der Abfragen ("abgefragt", nicht "geladen")', () => {
    expect(livePendingText(8, 20)).toBe(
      'Datenbank startet – meist 5–15 s, selten bis etwa eine Minute … · 8 von 20 Views abgefragt',
    );
  });

  it('zeigt den Hinweis auch ohne Fortschritt (total = 0)', () => {
    expect(livePendingText(0, 0)).toBe(
      'Datenbank startet – meist 5–15 s, selten bis etwa eine Minute …',
    );
  });

  it('löscht nach ~2 s (LIVE_SLOW_HINT_MS) aus, damit schnelles Laden keinen Hinweis zeigt', () => {
    expect(LIVE_SLOW_HINT_MS).toBe(2000);
  });
});

describe('settleWithLimit', () => {
  it(`startet höchstens ${LIVE_CONCURRENCY} Abfragen gleichzeitig und hält die Reihenfolge`, async () => {
    const items = Array.from({ length: 20 }, (_, i) => i);
    let running = 0;
    let peak = 0;
    const results = await settleWithLimit(items, LIVE_CONCURRENCY, async (i) => {
      running += 1;
      peak = Math.max(peak, running);
      await new Promise((resolve) => setTimeout(resolve, (i % 3) * 2));
      running -= 1;
      if (i === 7) throw new DataError('HTTP 503');
      return i * 10;
    });
    expect(peak).toBe(LIVE_CONCURRENCY);
    expect(results).toHaveLength(20);
    expect(results[0]).toEqual({ status: 'fulfilled', value: 0 });
    expect(results[7].status).toBe('rejected');
    expect(results[19]).toEqual({ status: 'fulfilled', value: 190 });
  });

  it('kommt mit weniger Aufgaben als Plätzen und mit einer leeren Liste zurecht', async () => {
    expect(await settleWithLimit([1], 4, async (i) => i)).toEqual([{ status: 'fulfilled', value: 1 }]);
    expect(await settleWithLimit([], 4, async (i: number) => i)).toEqual([]);
  });

  it('meldet den Fortschritt nach jeder erledigten Aufgabe (auch bei Fehlern)', async () => {
    const progress: number[] = [];
    const results = await settleWithLimit(
      [0, 1, 2, 3, 4],
      2,
      async (i) => {
        if (i === 1) throw new DataError('HTTP 503');
        return i;
      },
      (settled) => progress.push(settled),
    );
    expect(results.map((result) => result.status)).toEqual([
      'fulfilled',
      'rejected',
      'fulfilled',
      'fulfilled',
      'fulfilled',
    ]);
    expect(progress).toEqual([1, 2, 3, 4, 5]);
  });

  it('läuft auch ganz ohne Fortschritt-Callback (alte Aufrufform)', async () => {
    expect(await settleWithLimit([1, 2], 4, async (i) => i)).toEqual([
      { status: 'fulfilled', value: 1 },
      { status: 'fulfilled', value: 2 },
    ]);
  });
});
