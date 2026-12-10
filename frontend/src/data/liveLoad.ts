// "Live laden": Views mit begrenzter Parallelität von der API holen und mit dem
// Snapshot zusammenführen. Nur Ablauf und Anzeige-Zustand, keine Kennzahlen.
//
// - Höchstens LIVE_CONCURRENCY Abfragen gleichzeitig: 20 auf einmal stauen sich
//   in der Function App und in der (gerade aufwachenden) Datenbank und laufen
//   dann in das Zeitlimit der API.
// - Scheitert eine View, bleiben ihre Snapshot-Zeilen sichtbar; die Quelle heißt
//   dann "gemischt" und ein Hinweis nennt die Views.

import { DataError } from './client';
import type { ViewResponse } from './types';

export const LIVE_CONCURRENCY = 4;

/** Ab wann "Live laden" als langsam gilt und der Aufwach-Hinweis erscheint (ms). */
export const LIVE_SLOW_HINT_MS = 2000;

/**
 * Hinweis während eines langen Live-Ladens (Azure SQL wacht aus der Pause auf):
 * "Datenbank startet – meist 5–15 s, selten bis etwa eine Minute …" plus
 * Fortschritt. "Abgefragt" statt "geladen", weil auch fehlgeschlagene
 * Abfragen mitzählen.
 */
export function livePendingText(loaded: number, total: number): string {
  const progress = total > 0 ? ` · ${loaded} von ${total} Views abgefragt` : '';
  return `Datenbank startet – meist 5–15 s, selten bis etwa eine Minute …${progress}`;
}

/** Wie Promise.allSettled, aber höchstens `limit` Aufgaben gleichzeitig; Reihenfolge wie `items`. */
export async function settleWithLimit<T, R>(
  items: readonly T[],
  limit: number,
  task: (item: T) => Promise<R>,
  onSettled?: (settled: number) => void,
): Promise<PromiseSettledResult<R>[]> {
  const results: PromiseSettledResult<R>[] = new Array(items.length);
  let next = 0;
  let settled = 0;
  async function worker(): Promise<void> {
    while (next < items.length) {
      const index = next++;
      try {
        results[index] = { status: 'fulfilled', value: await task(items[index]) };
      } catch (reason) {
        results[index] = { status: 'rejected', reason };
      }
      settled += 1;
      onSettled?.(settled);
    }
  }
  const workers = Array.from({ length: Math.max(1, Math.min(limit, items.length)) }, () => worker());
  await Promise.all(workers);
  return results;
}

export type MergedSource = 'live' | 'mixed';

export interface LiveMerge<Rows> {
  rows: Rows;
  source: MergedSource;
  /** Views, die nicht live geladen wurden (zeigen weiter den Snapshot). */
  failedViews: string[];
  /** generated_at der ersten live geladenen View. */
  generatedAt: string | null;
}

function reasonText(reason: unknown): string {
  return reason instanceof DataError || reason instanceof Error ? reason.message : String(reason);
}

/**
 * Live-Ergebnisse über die Snapshot-Zeilen legen. Gescheiterte Views behalten
 * ihre Snapshot-Zeilen. Ist keine einzige View live gekommen, wirft die Funktion
 * einen DataError – dann bleibt alles beim Snapshot.
 */
export function mergeLiveResults<Rows extends Record<string, unknown[] | null>>(
  snapshotRows: Rows,
  views: readonly (keyof Rows & string)[],
  results: PromiseSettledResult<ViewResponse<unknown>>[],
): LiveMerge<Rows> {
  const rows = { ...snapshotRows };
  const failedViews: string[] = [];
  let generatedAt: string | null = null;
  let firstReason: unknown = null;

  views.forEach((view, index) => {
    const result = results[index];
    if (result.status === 'fulfilled') {
      (rows as Record<string, unknown[] | null>)[view] = result.value.rows;
      if (generatedAt === null) generatedAt = result.value.generated_at;
    } else {
      failedViews.push(view);
      if (firstReason === null) firstReason = result.reason;
    }
  });

  if (failedViews.length === views.length) {
    throw new DataError(`keine View live geladen – ${reasonText(firstReason)}`);
  }
  return { rows, source: failedViews.length > 0 ? 'mixed' : 'live', failedViews, generatedAt };
}

/** Hinweis für teilweise geladene Live-Daten, z. B. "2 Views nicht live geladen, Snapshot angezeigt: …". */
export function liveNotice(failedViews: readonly string[]): string | null {
  if (failedViews.length === 0) return null;
  const count = failedViews.length === 1 ? '1 View' : `${failedViews.length} Views`;
  return (
    `${count} nicht live geladen, Snapshot angezeigt: ${failedViews.join(', ')}. ` +
    'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.'
  );
}

/** Sichtbarer Datenstand des Dashboards (Quelle der angezeigten Zeilen). */
export type VisibleSource = 'snapshot' | 'live' | 'mixed';

/**
 * Meldung, wenn "Live laden" komplett scheitert. Sie muss zum sichtbaren
 * Stand passen: Nach einem reinen Snapshot bleibt der Snapshot sichtbar,
 * nach einem Live- oder gemischten Stand bleibt dieser bisherige Stand
 * (nicht der Snapshot) stehen. In beiden Fällen bitten wir um einen erneuten
 * Versuch – gibt die API nach ~35 s mit 503 auf, ist die Datenbank beim
 * ersten Versuch womöglich gerade erst aufgewacht.
 */
export function totalFailureMessage(source: VisibleSource, reason: string): string {
  const prefix = `Live laden ist fehlgeschlagen (${reason}). `;
  const retry = 'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.';
  if (source === 'snapshot') {
    return `${prefix}Der Snapshot bleibt sichtbar. ${retry}`;
  }
  const stand =
    source === 'live' ? 'der bisherige Live-Stand' : 'der bisherige gemischte Stand';
  return `${prefix}Es gibt keine neuen Daten – ${stand} bleibt sichtbar. ${retry}`;
}
