// Zentrale Datenhaltung des Dashboards: lädt beim Start den Snapshot
// (meta.json + Views) und auf Klick "Live laden" dieselben Views von der API
// (höchstens LIVE_CONCURRENCY gleichzeitig). Scheitert Live ganz, bleibt der
// bisherige Stand sichtbar – Snapshot oder ein älterer Live-/gemischter
// Stand – und die Meldung sagt, was stehen bleibt; scheitern nur einzelne
// Views, behalten diese ihre Snapshot-Zeilen, die Quelle heißt "gemischt" und
// ein Hinweis nennt die Views.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { DataError, loadLiveView, loadSnapshotMeta, loadSnapshotView } from './client';
import {
  LIVE_SLOW_HINT_MS,
  liveNotice as buildLiveNotice,
  livePendingText as buildLivePendingText,
  loadLiveViews,
  mergeLiveResults,
  pointsToPausedDatabase,
  totalFailureMessage,
} from './liveLoad';
import type {
  AdEfficiencyRow,
  AdTacosRow,
  CheckSummaryRow,
  ContributionMarginRow,
  ContributionMarginTotalRow,
  JsonRow,
  KpiMonthRow,
  PlanActualRow,
  RecommendationRow,
  ReturnRateMarketplaceRow,
  ReturnRateRow,
  ReturnReasonsRow,
  ReturnReasonsTotalRow,
  SnapshotMeta,
  StockCoverageRow,
  ViewResponse,
} from './types';
import { shouldResetSelection, TOTAL_PERIOD } from '../lib/period';

export { TOTAL_PERIOD };

/** Views, die das Dashboard aktuell braucht (D3–D5). */
const VIEW_NAMES = [
  'rpt.v_kpi_month',
  'rpt.v_plan_actual',
  'rpt.v_ad_tacos',
  'rpt.v_contribution_margin',
  'rpt.v_contribution_margin_total',
  'rpt.v_stock_coverage',
  'rpt.v_recommendations',
  'rpt.v_ad_efficiency',
  'rpt.v_return_rate',
  'rpt.v_return_rate_marketplace',
  'rpt.v_return_reasons',
  'rpt.v_return_reasons_total',
  'qa.v_check_summary',
  'qa.v_revenue_reconciliation',
  'qa.v_payout_reconciliation',
  'qa.v_stock_movement',
  'qa.v_duplicate_orders',
  'qa.v_snapshot_gaps',
  'qa.v_price_outliers',
  'qa.v_data_freshness',
] as const;

export type ViewName = (typeof VIEW_NAMES)[number];

const REQUIRED_VIEWS: ViewName[] = [
  'rpt.v_kpi_month',
  'rpt.v_plan_actual',
  'rpt.v_ad_tacos',
];

interface ViewRowMap {
  'rpt.v_kpi_month': KpiMonthRow;
  'rpt.v_plan_actual': PlanActualRow;
  'rpt.v_ad_tacos': AdTacosRow;
  'rpt.v_contribution_margin': ContributionMarginRow;
  'rpt.v_contribution_margin_total': ContributionMarginTotalRow;
  'rpt.v_stock_coverage': StockCoverageRow;
  'rpt.v_recommendations': RecommendationRow;
  'rpt.v_ad_efficiency': AdEfficiencyRow;
  'rpt.v_return_rate': ReturnRateRow;
  'rpt.v_return_rate_marketplace': ReturnRateMarketplaceRow;
  'rpt.v_return_reasons': ReturnReasonsRow;
  'rpt.v_return_reasons_total': ReturnReasonsTotalRow;
  'qa.v_check_summary': CheckSummaryRow;
  'qa.v_revenue_reconciliation': JsonRow;
  'qa.v_payout_reconciliation': JsonRow;
  'qa.v_stock_movement': JsonRow;
  'qa.v_duplicate_orders': JsonRow;
  'qa.v_snapshot_gaps': JsonRow;
  'qa.v_price_outliers': JsonRow;
  'qa.v_data_freshness': JsonRow;
}

export type ViewRows = { [K in ViewName]: ViewRowMap[K][] | null };

/** 'mixed': live geladen, einzelne Views zeigen aber weiter den Snapshot. */
export type DataSource = 'snapshot' | 'live' | 'mixed';

export interface DashboardData {
  meta: SnapshotMeta | null;
  rows: ViewRows;
  source: DataSource;
  /** generated_at der gerade sichtbaren Daten (Snapshot oder Live). */
  generatedAt: string | null;
  loading: boolean;
  /** Snapshot konnte gar nicht geladen werden. */
  loadError: string | null;
  /** Letzter Fehlschlag von "Live laden" – der Snapshot bleibt sichtbar. */
  liveError: string | null;
  /** Hinweis, wenn nur ein Teil der Views live kam (Quelle 'mixed'). */
  liveNotice: string | null;
  /**
   * Hinweis, wenn "Live laden" länger dauert (Datenbank wacht gerade auf);
   * null, solange der Hinweis nicht sichtbar sein soll.
   */
  livePendingText: string | null;
  /** Fortschritt des laufenden Live-Ladens (geladene Views von total). */
  liveProgress: { loaded: number; total: number } | null;
  liveLoading: boolean;
  loadLive: () => void;
  /** Verfügbare Monate (month_start), aufsteigend sortiert. */
  months: string[];
  selectedMonth: string | null;
  setSelectedMonth: (month: string) => void;
}

const emptyRows: ViewRows = {
  'rpt.v_kpi_month': null,
  'rpt.v_plan_actual': null,
  'rpt.v_ad_tacos': null,
  'rpt.v_contribution_margin': null,
  'rpt.v_contribution_margin_total': null,
  'rpt.v_stock_coverage': null,
  'rpt.v_recommendations': null,
  'rpt.v_ad_efficiency': null,
  'rpt.v_return_rate': null,
  'rpt.v_return_rate_marketplace': null,
  'rpt.v_return_reasons': null,
  'rpt.v_return_reasons_total': null,
  'qa.v_check_summary': null,
  'qa.v_revenue_reconciliation': null,
  'qa.v_payout_reconciliation': null,
  'qa.v_stock_movement': null,
  'qa.v_duplicate_orders': null,
  'qa.v_snapshot_gaps': null,
  'qa.v_price_outliers': null,
  'qa.v_data_freshness': null,
};

const DashboardDataContext = createContext<DashboardData | null>(null);

function assignRows(target: ViewRows, view: ViewName, value: unknown[]): void {
  (target as Record<ViewName, unknown[] | null>)[view] = value;
}

async function loadViewSet(
  loader: (view: string) => Promise<ViewResponse<never>>,
): Promise<{ rows: ViewRows; generatedAt: string | null }> {
  const results = await Promise.allSettled(
    VIEW_NAMES.map((view) => loader(view)),
  );

  const rows: ViewRows = { ...emptyRows };
  let generatedAt: string | null = null;
  VIEW_NAMES.forEach((view, index) => {
    const result = results[index];
    if (result.status === 'fulfilled') {
      assignRows(rows, view, result.value.rows);
      if (generatedAt === null) generatedAt = result.value.generated_at;
    } else if (REQUIRED_VIEWS.includes(view)) {
      const reason = result.reason instanceof DataError ? result.reason.message : String(result.reason);
      throw new DataError(`${view}: ${reason}`);
    }
  });
  return { rows, generatedAt };
}

export function DashboardDataProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<SnapshotMeta | null>(null);
  const [rows, setRows] = useState<ViewRows>(emptyRows);
  const [snapshotRows, setSnapshotRows] = useState<ViewRows>(emptyRows);
  const [source, setSource] = useState<DataSource>('snapshot');
  const [generatedAt, setGeneratedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveNotice, setLiveNotice] = useState<string | null>(null);
  // true, sobald "Live laden" länger als LIVE_SLOW_HINT_MS läuft
  const [liveSlow, setLiveSlow] = useState(false);
  const [liveProgress, setLiveProgress] = useState<{ loaded: number; total: number } | null>(
    null,
  );
  /** Versuchs-Zähler des Weckrufs (1 = erster Versuch, 0 = keine Wiederholung aktiv). */
  const [wakeupAttempt, setWakeupAttempt] = useState(0);
  const [liveLoading, setLiveLoading] = useState(false);
  const [selectedMonth, setSelectedMonth] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function loadSnapshot() {
      try {
        const [metaResponse, viewSet] = await Promise.all([
          loadSnapshotMeta(),
          loadViewSet((view) => loadSnapshotView<never>(view)),
        ]);
        if (cancelled) return;
        setMeta(metaResponse);
        setRows(viewSet.rows);
        setSnapshotRows(viewSet.rows);
        setGeneratedAt(metaResponse.generated_at);
        setSource('snapshot');
      } catch (error) {
        if (cancelled) return;
        const message = error instanceof DataError ? error.message : String(error);
        setLoadError(
          `Snapshot konnte nicht geladen werden (${message}). ` +
            'Bitte den Snapshot-Export ausführen (uv run python -m loader.export_snapshot) ' +
            'oder VITE_DATA_BASE setzen.',
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void loadSnapshot();
    return () => {
      cancelled = true;
    };
  }, []);

  const loadLive = useCallback(async () => {
    setLiveLoading(true);
    setLiveError(null);
    // Noch kein Fortschritt: Erst der Weckruf muss durch sein.
    setLiveProgress(null);
    setWakeupAttempt(1);
    // Läuft das Laden länger als ~2 s, zeigt der Kopf einen Aufwach-Hinweis
    // (Azure SQL wacht aus der Pause auf, das dauert 5–15 s).
    const slowTimer = setTimeout(() => setLiveSlow(true), LIVE_SLOW_HINT_MS);
    // Der Hinweis zum gemischten Stand bleibt stehen, bis ein neuer Stand
    // da ist: Auch nach einem Totalausfall beschreibt er weiterhin die
    // sichtbaren Zeilen – der "Gemischt"-Chip hat dann keinen leeren Tooltip.
    try {
      // Live-Laden mit Weckruf (loadLiveViews): Erst rpt.v_kpi_month – antwortet
      // die Datenbank mit 503 database_unavailable, wiederholt das Frontend
      // selbst (~5 s Abstand, Gesamtgrenze ~90 s), bis sie antwortet. Erst
      // danach laufen die übrigen Views mit max. 4 parallel. Scheitert der
      // Weckruf mit 404/500/Netz, blockiert er nicht: Der Rest läuft
      // trotzdem, der Weckruf fällt auf den Snapshot zurück.
      const results = await loadLiveViews(
        (view) => loadLiveView<unknown>(view),
        VIEW_NAMES,
        {
          onRetry: setWakeupAttempt,
          onWakeupDone: () => {
            // Weckruf-Phase vorbei: Versuchs-Zähler weg, Fortschritt ab 1 von 20.
            setWakeupAttempt(0);
            setLiveProgress({ loaded: 1, total: VIEW_NAMES.length });
          },
          onProgress: (loaded) => setLiveProgress({ loaded, total: VIEW_NAMES.length }),
        },
      );
      // Gescheiterte Views fallen auf den Snapshot zurück (nicht auf einen älteren Live-Stand).
      const merged = mergeLiveResults(snapshotRows, VIEW_NAMES, results);
      setRows(merged.rows);
      setSource(merged.source);
      setGeneratedAt(merged.generatedAt);
      setLiveNotice(buildLiveNotice(merged.failedViews, merged.databaseUnavailable));
    } catch (error) {
      const message = error instanceof DataError ? error.message : String(error);
      // source ist der Stand vor dem Versuch – genau der bleibt sichtbar.
      // Der DB-Zusatz ("wacht womöglich gerade auf") nur bei 503
      // database_unavailable – vom Weckruf selbst oder von mindestens einer
      // View beim Totalausfall –, nicht bei 404, 500 oder Netzwerkfehlern.
      setLiveError(totalFailureMessage(source, message, pointsToPausedDatabase(error)));
    } finally {
      clearTimeout(slowTimer);
      setLiveSlow(false);
      setLiveProgress(null);
      setWakeupAttempt(0);
      setLiveLoading(false);
    }
  }, [snapshotRows, source]);

  const months = useMemo(() => {
    const kpi = rows['rpt.v_kpi_month'];
    if (!kpi) return [];
    return kpi.map((row) => row.month_start).sort();
  }, [rows]);

  useEffect(() => {
    if (shouldResetSelection(selectedMonth, months)) {
      setSelectedMonth(months[months.length - 1]);
    }
  }, [months, selectedMonth]);

  // Sichtbarer Hinweis erst, wenn das Laden länger als ~2 s läuft (liveSlow);
  // bei schnellem Laden sieht man ihn nie. Während des Weckrufs nennt er
  // den Versuch, danach den Fortschritt der Abfragen.
  const livePendingText = useMemo(
    () =>
      liveLoading && liveSlow
        ? buildLivePendingText(
            liveProgress?.loaded ?? 0,
            liveProgress?.total ?? 0,
            wakeupAttempt,
          )
        : null,
    [liveLoading, liveSlow, liveProgress, wakeupAttempt],
  );

  const value = useMemo<DashboardData>(
    () => ({
      meta,
      rows,
      source,
      generatedAt,
      loading,
      loadError,
      liveError,
      liveNotice,
      livePendingText,
      liveProgress,
      liveLoading,
      loadLive,
      months,
      selectedMonth,
      setSelectedMonth,
    }),
    [
      meta,
      rows,
      source,
      generatedAt,
      loading,
      loadError,
      liveError,
      liveNotice,
      livePendingText,
      liveProgress,
      liveLoading,
      loadLive,
      months,
      selectedMonth,
    ],
  );

  return <DashboardDataContext.Provider value={value}>{children}</DashboardDataContext.Provider>;
}

export function useDashboardData(): DashboardData {
  const data = useContext(DashboardDataContext);
  if (data === null) {
    throw new Error('useDashboardData muss innerhalb von DashboardDataProvider verwendet werden');
  }
  return data;
}
