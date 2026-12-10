import { afterEach, describe, expect, it, vi } from 'vitest';
import { DataError } from './client';
import {
  LIVE_CONCURRENCY,
  LIVE_SLOW_HINT_MS,
  LiveLoadFailure,
  WAKEUP_RETRY_DELAY_MS,
  WAKEUP_VIEW,
  isDatabaseUnavailable,
  liveNotice,
  livePendingText,
  loadLiveViews,
  mergeLiveResults,
  pointsToPausedDatabase,
  settleWithLimit,
  totalFailureMessage,
  wakeupCall,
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

function failedWith(
  status: number | null,
  errorCode: string | null,
): PromiseSettledResult<ViewResponse<unknown>> {
  return {
    status: 'rejected',
    reason: new DataError(`antwortet mit HTTP ${status ?? '–'}`, status, errorCode),
  };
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

  it('meldet databaseUnavailable nur, wenn eine gescheiterte View 503 database_unavailable sagt', () => {
    const paused = mergeLiveResults(snapshot, VIEWS, [
      live('rpt.v_kpi_month'),
      failedWith(500, 'internal_error'),
      failedWith(503, 'database_unavailable'),
    ]);
    expect(paused.databaseUnavailable).toBe(true);
    for (const other of [
      failedWith(500, 'internal_error'),
      failedWith(404, 'unknown_view'),
      failedWith(null, null), // Netzwerkfehler
      failedWith(503, 'database_not_configured'),
    ]) {
      const merged = mergeLiveResults(snapshot, VIEWS, [live('rpt.v_kpi_month'), other, other]);
      expect(merged.databaseUnavailable).toBe(false);
    }
    expect(mergeLiveResults(snapshot, VIEWS, VIEWS.map((v) => live(v))).databaseUnavailable).toBe(
      false,
    );
  });

  it('gibt beim Totalausfall an, ob irgendeine View 503 database_unavailable meldete', () => {
    const thrown = (results: PromiseSettledResult<ViewResponse<unknown>>[]): unknown => {
      try {
        mergeLiveResults(snapshot, VIEWS, results);
      } catch (error) {
        return error;
      }
      throw new Error('mergeLiveResults hätte werfen müssen');
    };
    // Erste View 500, eine spätere 503 database_unavailable → DB-Zusatz
    const paused = thrown([
      failedWith(500, 'internal_error'),
      failedWith(404, 'unknown_view'),
      failedWith(503, 'database_unavailable'),
    ]);
    expect(paused).toBeInstanceOf(LiveLoadFailure);
    expect(pointsToPausedDatabase(paused)).toBe(true);
    // Nur 500/404/Netz/503 database_not_configured → kein DB-Zusatz
    const other = thrown([
      failedWith(500, 'internal_error'),
      failedWith(null, null),
      failedWith(503, 'database_not_configured'),
    ]);
    expect(other).toBeInstanceOf(LiveLoadFailure);
    expect(pointsToPausedDatabase(other)).toBe(false);
  });
});

describe('pointsToPausedDatabase', () => {
  it('erkennt den Weckruf-Fehler selbst und sonst nichts', () => {
    expect(pointsToPausedDatabase(new DataError('HTTP 503', 503, 'database_unavailable'))).toBe(
      true,
    );
    expect(pointsToPausedDatabase(new DataError('HTTP 503', 503, 'database_not_configured'))).toBe(
      false,
    );
    expect(pointsToPausedDatabase(new DataError('Keine Verbindung'))).toBe(false);
    expect(pointsToPausedDatabase(new Error('boom'))).toBe(false);
  });
});

describe('liveNotice', () => {
  const dbHint = 'die Datenbank wacht womöglich gerade auf';

  it('nennt den DB-Zusatz nur, wenn eine View 503 database_unavailable meldete', () => {
    expect(liveNotice(['qa.v_check_summary'], true)).toBe(
      '1 View nicht live geladen, Snapshot angezeigt: qa.v_check_summary. ' +
        `Erneut „Live laden“ versuchen – ${dbHint}.`,
    );
    expect(liveNotice(['qa.v_check_summary'], false)).toBe(
      '1 View nicht live geladen, Snapshot angezeigt: qa.v_check_summary. ' +
        'Erneut „Live laden“ versuchen.',
    );
    expect(liveNotice(['qa.v_check_summary'])).not.toContain(dbHint);
  });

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
  const dbRetry = 'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.';
  const plainRetry = 'Erneut „Live laden“ versuchen.';

  it('sagt nach einem reinen Snapshot, dass der Snapshot bleibt, und bittet um einen erneuten Versuch', () => {
    expect(totalFailureMessage('snapshot', 'HTTP 503', true)).toBe(
      'Live laden ist fehlgeschlagen (HTTP 503). Der Snapshot bleibt sichtbar. ' + dbRetry,
    );
  });

  it('nennt den DB-Zusatz nur bei 503 database_unavailable, nicht bei 404/500/Netz', () => {
    expect(totalFailureMessage('snapshot', 'HTTP 404')).toBe(
      'Live laden ist fehlgeschlagen (HTTP 404). Der Snapshot bleibt sichtbar. ' + plainRetry,
    );
  });

  it('sagt nach einem Live-Stand, dass der bisherige Stand bleibt, und bittet um einen erneuten Versuch', () => {
    expect(totalFailureMessage('live', 'HTTP 503', true)).toBe(
      'Live laden ist fehlgeschlagen (HTTP 503). ' +
        'Es gibt keine neuen Daten – der bisherige Live-Stand bleibt sichtbar. ' +
        dbRetry,
    );
  });

  it('sagt nach einem gemischten Stand, dass genau dieser bleibt, ohne DB-Zusatz bei anderen Fehlern', () => {
    expect(totalFailureMessage('mixed', 'HTTP 500')).toBe(
      'Live laden ist fehlgeschlagen (HTTP 500). ' +
        'Es gibt keine neuen Daten – der bisherige gemischte Stand bleibt sichtbar. ' +
        plainRetry,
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

  it('hängt während der Weckruf-Wiederholungen den Versuch an (ohne Fortschritt)', () => {
    expect(livePendingText(0, 0, 2)).toBe(
      'Datenbank startet – meist 5–15 s, selten bis etwa eine Minute … (Versuch 2)',
    );
    expect(livePendingText(0, 0, 1)).toBe(
      'Datenbank startet – meist 5–15 s, selten bis etwa eine Minute …',
    );
  });

  it('löscht nach ~2 s (LIVE_SLOW_HINT_MS) aus, damit schnelles Laden keinen Hinweis zeigt', () => {
    expect(LIVE_SLOW_HINT_MS).toBe(2000);
  });
});

function dbUnavailable(): DataError {
  return new DataError(
    '/api/views/rpt.v_kpi_month antwortet mit HTTP 503',
    503,
    'database_unavailable',
  );
}

describe('isDatabaseUnavailable', () => {
  it('erkennt nur 503 mit errorCode database_unavailable', () => {
    expect(isDatabaseUnavailable(dbUnavailable())).toBe(true);
    expect(isDatabaseUnavailable(new DataError('HTTP 503', 503, null))).toBe(false);
    expect(isDatabaseUnavailable(new DataError('HTTP 503', 503, 'anderer'))).toBe(false);
    expect(isDatabaseUnavailable(new DataError('HTTP 404', 404, 'database_unavailable'))).toBe(
      false,
    );
    expect(isDatabaseUnavailable(new Error('HTTP 503'))).toBe(false);
  });
});

describe('wakeupCall', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('wiederholt 503 database_unavailable automatisch, bis die Datenbank antwortet (503 → 503 → 200)', async () => {
    vi.useFakeTimers();
    let calls = 0;
    const onRetry = vi.fn();
    const promise = wakeupCall(
      async () => {
        calls += 1;
        if (calls < 3) throw dbUnavailable();
        return WAKEUP_VIEW;
      },
      { onRetry },
    );
    const expectation = expect(promise).resolves.toBe(WAKEUP_VIEW);
    // zwei Wiederholungen mit je ~5 s Wartezeit
    await vi.advanceTimersByTimeAsync(2 * WAKEUP_RETRY_DELAY_MS);
    await expectation;
    expect(calls).toBe(3);
    expect(onRetry).toHaveBeenNthCalledWith(1, 2);
    expect(onRetry).toHaveBeenNthCalledWith(2, 3);
  });

  it('gibt vor dem Start eines neuen Versuchs auf, wenn die Gesamtgrenze erreicht ist', async () => {
    vi.useFakeTimers();
    let calls = 0;
    const promise = wakeupCall(
      async () => {
        calls += 1;
        throw dbUnavailable();
      },
      { totalLimitMs: 2 * WAKEUP_RETRY_DELAY_MS },
    );
    let settled = false;
    promise.catch(() => undefined).finally(() => {
      settled = true;
    });
    const expectation = expect(promise).rejects.toThrow(/HTTP 503/);
    // Versuche bei t=0 und t=5 s; der dritte würde erst bei t=10 s starten –
    // genau an der Gesamtgrenze (10 s). Also gibt die Funktion schon bei
    // t=5 s auf, ohne vorher noch einmal 5 s zu warten.
    await vi.advanceTimersByTimeAsync(WAKEUP_RETRY_DELAY_MS);
    expect(settled).toBe(true);
    await expectation;
    expect(calls).toBe(2);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('wartet nicht mehr, wenn der nächste Versuch nicht in die Grenze passt (Standard 90 s)', async () => {
    vi.useFakeTimers();
    let calls = 0;
    const sleeps: number[] = [];
    const promise = wakeupCall(
      async () => {
        calls += 1;
        throw dbUnavailable();
      },
      {
        sleep: async (ms) => {
          sleeps.push(ms);
          await vi.advanceTimersByTimeAsync(ms);
        },
        now: () => Date.now(),
      },
    );
    await expect(promise).rejects.toThrow(/HTTP 503/);
    // Versuche bei 0, 5, …, 85 s = 18 Versuche, 17 Wartezeiten; nach dem
    // Versuch bei 85 s würde der nächste erst bei 90 s starten – kein Warten mehr.
    expect(calls).toBe(18);
    expect(sleeps).toHaveLength(17);
  });

  it('wiederholt nicht bei 404, 500 oder 503 ohne database_unavailable', async () => {
    let calls = 0;
    const task = (error: DataError) => async () => {
      calls += 1;
      throw error;
    };
    await expect(wakeupCall(task(new DataError('…HTTP 404', 404, null)))).rejects.toThrow(
      /HTTP 404/,
    );
    await expect(wakeupCall(task(new DataError('…HTTP 500', 500, 'boom')))).rejects.toThrow(
      /HTTP 500/,
    );
    await expect(
      wakeupCall(task(new DataError('…HTTP 503', 503, 'anderer_fehler'))),
    ).rejects.toThrow(/HTTP 503/);
    expect(calls).toBe(3);
  });

  it('fragt nie zwei Weckrufe gleichzeitig ab (ein Weckruf, dann die restlichen Views)', async () => {
    vi.useFakeTimers();
    let running = 0;
    let peak = 0;
    let calls = 0;
    const promise = wakeupCall(
      async () => {
        running += 1;
        calls += 1;
        peak = Math.max(peak, running);
        await new Promise((resolve) => setTimeout(resolve, 100));
        running -= 1;
        throw dbUnavailable();
      },
      { totalLimitMs: 6 * WAKEUP_RETRY_DELAY_MS },
    );
    const expectation = expect(promise).rejects.toThrow(/HTTP 503/);
    await vi.advanceTimersByTimeAsync(8 * WAKEUP_RETRY_DELAY_MS);
    await expectation;
    expect(peak).toBe(1);
    expect(calls).toBeGreaterThanOrEqual(2);
  });
});

describe('loadLiveViews', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  function viewResponse(view: string): ViewResponse<unknown> {
    return { view, generated_at: '2026-12-10T09:00:00Z', rows: [] };
  }

  it('startet die übrigen Views erst nach dem erfolgreichen Weckruf und maximal 4 parallel', async () => {
    vi.useFakeTimers();
    const views = [WAKEUP_VIEW, 'v1', 'v2', 'v3', 'v4', 'v5', 'v6'];
    const order: string[] = [];
    const progress: number[] = [];
    let wakeupCount = 0;
    let wakeupDone = false;
    let restBeforeWakeupDone = 0;
    let running = 0;
    let peak = 0;
    const promise = loadLiveViews(
      async (view) => {
        order.push(view);
        running += 1;
        peak = Math.max(peak, running);
        if (view === WAKEUP_VIEW) {
          wakeupCount += 1;
          await new Promise((resolve) => setTimeout(resolve, 500));
          if (wakeupCount === 1) {
            running -= 1;
            throw dbUnavailable();
          }
        } else {
          if (!wakeupDone) restBeforeWakeupDone += 1;
          await new Promise((resolve) => setTimeout(resolve, 100));
        }
        running -= 1;
        return viewResponse(view);
      },
      views,
      {
        onWakeupDone: () => {
          wakeupDone = true;
        },
        onProgress: (loaded) => progress.push(loaded),
      },
    );
    const expectation = expect(promise).resolves.toHaveLength(views.length);
    await vi.advanceTimersByTimeAsync(10 * WAKEUP_RETRY_DELAY_MS);
    await expectation;
    // Der Weckruf läuft zuerst (503, dann Erfolg); alle übrigen Views erst danach
    expect(order.slice(0, 2)).toEqual([WAKEUP_VIEW, WAKEUP_VIEW]);
    expect(order.slice(2)).not.toContain(WAKEUP_VIEW);
    expect(wakeupDone).toBe(true);
    expect(restBeforeWakeupDone).toBe(0);
    // Höchstens LIVE_CONCURRENCY Abfragen gleichzeitig
    expect(peak).toBe(LIVE_CONCURRENCY);
    // Fortschritt zählt den Weckruf mit und endet bei allen Views
    expect(progress[progress.length - 1]).toBe(views.length);
  });

  it('lädt den Rest trotzdem, wenn der Weckruf ohne Wiederholung scheitert (404)', async () => {
    const views = ['rpt.v_kpi_month', 'qa.v_check_summary', 'qa.v_payout_reconciliation'] as const;
    const restViews: string[] = [];
    const results = await loadLiveViews(async (view) => {
      if (view === WAKEUP_VIEW) throw new DataError('…HTTP 404', 404);
      restViews.push(view);
      return viewResponse(view);
    }, views);
    expect(restViews).toEqual(['qa.v_check_summary', 'qa.v_payout_reconciliation']);
    expect(results[0].status).toBe('rejected');
    expect(results[1]).toMatchObject({ status: 'fulfilled' });
    expect(results[2]).toMatchObject({ status: 'fulfilled' });
    // Merge wie vor H5: Quelle "gemischt", der Weckruf zeigt weiter den Snapshot
    const snapshotRows = {
      'rpt.v_kpi_month': [{ source: 'snapshot' }],
      'qa.v_check_summary': [{ source: 'snapshot' }],
      'qa.v_payout_reconciliation': [{ source: 'snapshot' }],
    };
    const merged = mergeLiveResults(snapshotRows, views, results);
    expect(merged.source).toBe('mixed');
    expect(merged.rows['rpt.v_kpi_month']).toEqual([{ source: 'snapshot' }]);
  });

  it('fragt den Rest nicht mehr ab, wenn die Datenbank nach der Gesamtgrenze noch immer schläft', async () => {
    vi.useFakeTimers();
    let restCalls = 0;
    const promise = loadLiveViews(
      async (view) => {
        if (view === WAKEUP_VIEW) throw dbUnavailable();
        restCalls += 1;
        return viewResponse(view);
      },
      [WAKEUP_VIEW, 'qa.v_check_summary'],
      { totalLimitMs: 2 * WAKEUP_RETRY_DELAY_MS },
    );
    const expectation = expect(promise).rejects.toThrow(/HTTP 503/);
    await vi.advanceTimersByTimeAsync(4 * WAKEUP_RETRY_DELAY_MS);
    await expectation;
    expect(restCalls).toBe(0);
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
