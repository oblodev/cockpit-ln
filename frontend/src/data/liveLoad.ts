// "Live laden": Views mit begrenzter Parallelität von der API holen und mit dem
// Snapshot zusammenführen. Nur Ablauf und Anzeige-Zustand, keine Kennzahlen.
//
// - Höchstens LIVE_CONCURRENCY Abfragen gleichzeitig: 20 auf einmal stauen sich
//   in der Function App und in der (gerade aufwachenden) Datenbank und laufen
//   dann in das Zeitlimit der API.
// - Scheitert eine View, bleiben ihre Snapshot-Zeilen sichtbar; die Quelle heißt
//   dann "gemischt" und ein Hinweis nennt die Views.
// - Zuerst ein "Weckruf" (WAKEUP_VIEW): Bei pausierter Datenbank (503
//   database_unavailable) wiederholt das Frontend ihn selbst, bis sie
//   antwortet; erst dann laufen die übrigen Views.

import { DataError } from './client';
import type { ViewResponse } from './types';

export const LIVE_CONCURRENCY = 4;

/** Ab wann "Live laden" als langsam gilt und der Aufwach-Hinweis erscheint (ms). */
export const LIVE_SLOW_HINT_MS = 2000;

/**
 * "Weckruf": Diese eine View wird zuerst abgefragt und bei
 * 503 database_unavailable automatisch wiederholt, bis die Datenbank antwortet.
 * Erst danach laufen die übrigen Views mit LIVE_CONCURRENCY parallel –
 * so werden nicht 20 Anfragen gleichzeitig wiederholt.
 */
export const WAKEUP_VIEW = 'rpt.v_kpi_month';

/** Wartezeit zwischen zwei Weckruf-Versuchen (ms). */
export const WAKEUP_RETRY_DELAY_MS = 5000;

/** Gesamtgrenze fürs Aufwarten auf die Datenbank (ms). */
export const WAKEUP_TOTAL_LIMIT_MS = 90_000;

function sleepMs(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** true, wenn der Fehler "Datenbank pausiert" bedeutet (503 database_unavailable). */
export function isDatabaseUnavailable(error: unknown): boolean {
  return (
    error instanceof DataError &&
    error.status === 503 &&
    error.errorCode === 'database_unavailable'
  );
}

export interface WakeupOptions {
  delayMs?: number;
  totalLimitMs?: number;
  /** Zeit-Dummy für Tests. */
  sleep?: (ms: number) => Promise<void>;
  now?: () => number;
  /** Wird je zusätzlichem Versuch gerufen (Versuch 2, 3, …). */
  onRetry?: (attempt: number) => void;
}

/**
 * Eine Abfrage wiederholen, solange die Datenbank mit
 * 503 database_unavailable antwortet: Wartezeit, dann erneut, bis die Antwort
 * kommt, ein anderer Fehler auftritt (keine Wiederholung) oder die
 * Gesamtgrenze erreicht ist. Der letzte Fehler wird dann weitergeworfen.
 * Die Grenze wird VOR dem Warten geprüft: Würde der nächste Versuch erst nach
 * der Wartezeit an oder hinter der Grenze starten, gibt die Funktion sofort
 * auf – ohne ein letztes, nutzloses Warten.
 */
export async function wakeupCall<T>(
  task: () => Promise<T>,
  options: WakeupOptions = {},
): Promise<T> {
  const delayMs = options.delayMs ?? WAKEUP_RETRY_DELAY_MS;
  const totalLimitMs = options.totalLimitMs ?? WAKEUP_TOTAL_LIMIT_MS;
  const sleep = options.sleep ?? sleepMs;
  const now = options.now ?? Date.now;
  const started = now();
  for (let attempt = 1; ; attempt += 1) {
    if (attempt > 1) options.onRetry?.(attempt);
    try {
      return await task();
    } catch (error) {
      if (!isDatabaseUnavailable(error)) throw error;
      // Passt der nächste Versuch nach der Wartezeit nicht mehr in die Grenze,
      // gleich aufgeben statt erst noch zu warten.
      if (now() - started + delayMs >= totalLimitMs) throw error;
      await sleep(delayMs);
    }
  }
}

export interface LoadLiveOptions extends WakeupOptions {
  /** Fortschritt: Anzahl abgeschlossener Abfragen inklusive Weckruf. */
  onProgress?: (loaded: number) => void;
  /** Wird gerufen, sobald die Weckruf-Phase vorbei ist (vor dem Rest). */
  onWakeupDone?: () => void;
}

/**
 * Live-Laden mit Weckruf: Erst WAKEUP_VIEW abfragen; solange die API mit
 * 503 database_unavailable antwortet, wird der Weckruf wiederholt. Erst
 * danach starten die übrigen Views mit höchstens LIVE_CONCURRENCY parallel.
 * Scheitert der Weckruf mit einem anderen Fehler (404, 500, Netz),
 * blockiert er nicht: Der Rest läuft trotzdem und der Weckruf fällt auf
 * den Snapshot zurück (mergeLiveResults entscheidet dann über "gemischt"
 * oder Totalausfall). Ist die Datenbank auch nach der Gesamtgrenze nicht
 * erreichbar, wirft die Funktion den letzten 503-Fehler – der Rest wird
 * dann nicht mehr abgefragt.
 */
export async function loadLiveViews(
  loadView: (view: string) => Promise<ViewResponse<unknown>>,
  views: readonly string[],
  options: LoadLiveOptions = {},
): Promise<PromiseSettledResult<ViewResponse<unknown>>[]> {
  const { onProgress, onWakeupDone, ...wakeupOptions } = options;
  let wakeupResult: PromiseSettledResult<ViewResponse<unknown>>;
  try {
    const response = await wakeupCall(() => loadView(WAKEUP_VIEW), wakeupOptions);
    wakeupResult = { status: 'fulfilled', value: response };
  } catch (error) {
    // Dauer-503: alles blockiert – der Rest wird nicht mehr abgefragt.
    if (isDatabaseUnavailable(error)) throw error;
    // Andere Fehler (404, 500, Netz): weitermachen, Rest trotzdem laden.
    wakeupResult = { status: 'rejected', reason: error };
  }
  onWakeupDone?.();
  const restViews = views.filter((view) => view !== WAKEUP_VIEW);
  const restResults = await settleWithLimit(
    restViews,
    LIVE_CONCURRENCY,
    (view) => loadView(view),
    (loaded) => onProgress?.(loaded + 1),
  );
  const byView = new Map(restViews.map((view, index) => [view, restResults[index]] as const));
  return views.map((view) => {
    if (view === WAKEUP_VIEW) return wakeupResult;
    const restResult = byView.get(view);
    if (restResult === undefined) {
      // kann nicht passieren: restViews enthält alle Views außer dem Weckruf
      throw new DataError(`${view}: Ergebnis fehlt`);
    }
    return restResult;
  });
}

/**
 * Hinweis während eines langen Live-Ladens (Azure SQL wacht aus der Pause auf):
 * "Datenbank startet – meist 5–15 s, selten bis etwa eine Minute …" plus
 * Versuchs-Zähler, solange der Weckruf wiederholt wird, plus Fortschritt.
 * "Abgefragt" statt "geladen", weil auch fehlgeschlagene Abfragen mitzählen.
 */
export function livePendingText(loaded: number, total: number, attempt = 0): string {
  const suffix = attempt > 1 ? ` (Versuch ${attempt})` : '';
  const progress = total > 0 ? ` · ${loaded} von ${total} Views abgefragt` : '';
  return `Datenbank startet – meist 5–15 s, selten bis etwa eine Minute …${suffix}${progress}`;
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
  /** true, wenn mindestens eine gescheiterte View 503 database_unavailable meldete. */
  databaseUnavailable: boolean;
  /** generated_at der ersten live geladenen View. */
  generatedAt: string | null;
}

/**
 * Totalausfall beim Zusammenführen (keine View live). Trägt mit, ob
 * mindestens eine View 503 database_unavailable meldete – der Fehler selbst
 * hat keinen HTTP-Status, weil er für alle Views steht.
 */
export class LiveLoadFailure extends DataError {
  readonly databaseUnavailable: boolean;

  constructor(message: string, databaseUnavailable: boolean) {
    super(message);
    this.name = 'LiveLoadFailure';
    this.databaseUnavailable = databaseUnavailable;
  }
}

/**
 * true, wenn ein gescheitertes "Live laden" auf eine pausierte Datenbank
 * deutet: der Weckruf selbst (503 database_unavailable) oder ein
 * Totalausfall, bei dem mindestens eine View so geantwortet hat.
 */
export function pointsToPausedDatabase(error: unknown): boolean {
  return (
    isDatabaseUnavailable(error) || (error instanceof LiveLoadFailure && error.databaseUnavailable)
  );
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
  let databaseUnavailable = false;

  views.forEach((view, index) => {
    const result = results[index];
    if (result.status === 'fulfilled') {
      (rows as Record<string, unknown[] | null>)[view] = result.value.rows;
      if (generatedAt === null) generatedAt = result.value.generated_at;
    } else {
      failedViews.push(view);
      if (firstReason === null) firstReason = result.reason;
      if (isDatabaseUnavailable(result.reason)) databaseUnavailable = true;
    }
  });

  if (failedViews.length === views.length) {
    throw new LiveLoadFailure(
      `keine View live geladen – ${reasonText(firstReason)}`,
      databaseUnavailable,
    );
  }
  return {
    rows,
    source: failedViews.length > 0 ? 'mixed' : 'live',
    failedViews,
    databaseUnavailable,
    generatedAt,
  };
}

/**
 * Hinweis für teilweise geladene Live-Daten, z. B. "2 Views nicht live
 * geladen, Snapshot angezeigt: …". Den Zusatz "die Datenbank wacht womöglich
 * gerade auf" nur, wenn mindestens eine gescheiterte View 503
 * database_unavailable meldete – nicht bei 404, 500, Netz oder
 * 503 database_not_configured.
 */
export function liveNotice(
  failedViews: readonly string[],
  databaseUnavailable = false,
): string | null {
  if (failedViews.length === 0) return null;
  const count = failedViews.length === 1 ? '1 View' : `${failedViews.length} Views`;
  const retry = databaseUnavailable
    ? 'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.'
    : 'Erneut „Live laden“ versuchen.';
  return `${count} nicht live geladen, Snapshot angezeigt: ${failedViews.join(', ')}. ${retry}`;
}

/** Sichtbarer Datenstand des Dashboards (Quelle der angezeigten Zeilen). */
export type VisibleSource = 'snapshot' | 'live' | 'mixed';

/**
 * Meldung, wenn "Live laden" komplett scheitert. Sie muss zum sichtbaren
 * Stand passen: Nach einem reinen Snapshot bleibt der Snapshot sichtbar,
 * nach einem Live- oder gemischten Stand bleibt dieser bisherige Stand
 * (nicht der Snapshot) stehen. In beiden Fällen bitten wir um einen
 * erneuten Versuch – den Zusatz "die Datenbank wacht womöglich gerade auf"
 * aber nur, wenn die Datenbank tatsächlich gepaust hat (503
 * database_unavailable), nicht bei 404, 500 oder Netzwerkfehlern.
 */
export function totalFailureMessage(
  source: VisibleSource,
  reason: string,
  databaseUnavailable = false,
): string {
  const prefix = `Live laden ist fehlgeschlagen (${reason}). `;
  const retry = databaseUnavailable
    ? 'Erneut „Live laden“ versuchen – die Datenbank wacht womöglich gerade auf.'
    : 'Erneut „Live laden“ versuchen.';
  if (source === 'snapshot') {
    return `${prefix}Der Snapshot bleibt sichtbar. ${retry}`;
  }
  const stand =
    source === 'live' ? 'der bisherige Live-Stand' : 'der bisherige gemischte Stand';
  return `${prefix}Es gibt keine neuen Daten – ${stand} bleibt sichtbar. ${retry}`;
}
