// Seitenkopf: Titel + Leitfrage links, rechts Snapshot-/Live-Kennzeichen,
// Monatsauswahl (mit "Gesamtzeitraum") und Button "Live laden".
// Auf Stichtag-Seiten (Lager, Datenqualität) steht der Stichtag statt der
// Auswahl, auf Gesamtzeitraum-Seiten (Retouren) ein fester Hinweis.
// Reine Monatsseiten ("select-month", Überblick) bieten "Gesamtzeitraum"
// nicht an und zeigen stattdessen den letzten Monat.

import { useDashboardData, TOTAL_PERIOD } from '../data/DashboardDataProvider';
import { formatDate, formatDateTimeVienna, formatMonthLabel } from '../lib/format';
import { effectiveMonth } from '../lib/period';

export type MonthMode = 'select' | 'select-month' | 'stichtag' | 'total';

export function PageHeader({
  title,
  question,
  monthMode = 'select',
}: {
  title: string;
  question: string;
  monthMode?: MonthMode;
}) {
  const {
    meta,
    source,
    generatedAt,
    months,
    selectedMonth,
    setSelectedMonth,
    liveLoading,
    liveNotice,
    loadLive,
  } = useDashboardData();

  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        <p>{question}</p>
      </div>
      <div className="header-controls">
        <span
          className={source === 'snapshot' ? 'source-chip' : 'source-chip source-chip-live'}
          title={source === 'mixed' ? liveNotice ?? undefined : undefined}
        >
          {source === 'live' ? 'Live' : source === 'mixed' ? 'Gemischt: Live' : 'Snapshot'}
          {generatedAt ? ` vom ${formatDateTimeVienna(generatedAt)}` : ''}
          {source === 'mixed' ? ' + Snapshot' : ''}
        </span>
        {monthMode === 'stichtag' ? (
          <span className="source-chip" title="Diese Seite gilt immer zum Stichtag">
            Stichtag {meta ? formatDate(meta.data_as_of) : '–'}
          </span>
        ) : monthMode === 'total' ? (
          <span className="source-chip" title="Diese Seite zeigt den Gesamtzeitraum, wie ihn die Views liefern">
            Gesamtzeitraum
          </span>
        ) : (
          <select
            className="month-select"
            value={
              monthMode === 'select-month'
                ? effectiveMonth(selectedMonth, months) ?? ''
                : selectedMonth ?? ''
            }
            onChange={(event) => setSelectedMonth(event.target.value)}
            aria-label="Monat auswählen"
            disabled={months.length === 0}
          >
            {monthMode === 'select' && <option value={TOTAL_PERIOD}>Gesamtzeitraum</option>}
            {months.map((month) => (
              <option key={month} value={month}>
                {formatMonthLabel(month)}
              </option>
            ))}
          </select>
        )}
        <button
          type="button"
          className="button-primary"
          onClick={() => void loadLive()}
          disabled={liveLoading}
        >
          {liveLoading ? 'Lädt …' : 'Live laden'}
        </button>
      </div>
    </header>
  );
}
