// Seite 6 "Datenqualität" – Können wir den Zahlen trauen?
// Ampel-Zähler, Prüfungstabelle aus qa.v_check_summary (nach sort_order),
// Klick auf eine Prüfung zeigt deren Detail-View als generische Tabelle.

import { useMemo, useState } from 'react';
import { useDashboardData } from '../data/DashboardDataProvider';
import type { JsonRow } from '../data/types';
import { formatDate, formatDateTimeVienna, formatNumber } from '../lib/format';
import {
  checksSorted,
  columnLabel,
  detailColumns,
  detailViewName,
  formatQaValue,
  isNumericColumn,
  isQaStatus,
  statusCounts,
  STATUS_COLOR,
  STATUS_LABEL,
  STATUS_LEGEND,
} from '../lib/quality';

type DetailViews = {
  'qa.v_revenue_reconciliation': JsonRow[] | null;
  'qa.v_payout_reconciliation': JsonRow[] | null;
  'qa.v_stock_movement': JsonRow[] | null;
  'qa.v_duplicate_orders': JsonRow[] | null;
  'qa.v_snapshot_gaps': JsonRow[] | null;
  'qa.v_price_outliers': JsonRow[] | null;
  'qa.v_data_freshness': JsonRow[] | null;
};

export function QualityPage() {
  const { rows, meta, loading, loadError } = useDashboardData();
  const summary = rows['qa.v_check_summary'];
  const [selectedCode, setSelectedCode] = useState<string | null>(null);

  const checks = useMemo(() => (summary ? checksSorted(summary) : []), [summary]);
  const counts = useMemo(() => statusCounts(summary ?? []), [summary]);
  const selectedCheck = checks.find((check) => check.check_code === selectedCode) ?? null;

  const detailRows = useMemo(() => {
    if (!selectedCode) return [];
    const viewName = detailViewName(selectedCode);
    const detail = (rows as DetailViews)[viewName as keyof DetailViews] ?? null;
    return detail ?? [];
  }, [rows, selectedCode]);

  const columns = useMemo(() => detailColumns(detailRows), [detailRows]);

  if (loading) return <div className="card placeholder-card">Daten werden geladen …</div>;
  if (loadError) return <div className="card placeholder-card">{loadError}</div>;
  if (!summary) {
    return (
      <div className="card placeholder-card">
        Die View qa.v_check_summary ist im Snapshot nicht enthalten.
      </div>
    );
  }

  return (
    <>
      <p className="formula-line">
        {checks.length} Prüfungen aus qa.* · Snapshot vom{' '}
        {meta ? formatDateTimeVienna(meta.generated_at) : '–'} · Datenstand{' '}
        {meta ? formatDate(meta.data_as_of) : '–'}
      </p>

      <section aria-label="Ampel-Zähler" className="kpi-tiles kpi-tiles-three">
        {(['rot', 'gelb', 'gruen'] as const).map((status) => (
          <div key={status} className="card kpi-tile">
            <div className="counter-row">
              <span
                className="status-dot"
                style={{ background: STATUS_COLOR[status] }}
                aria-hidden="true"
              />
              <span className="kpi-value">{counts[status]}</span>
            </div>
            <div className="kpi-label">
              {STATUS_LABEL[status]}: {STATUS_LEGEND[status]}
            </div>
          </div>
        ))}
      </section>

      <section className="card" aria-label="Prüfungen">
        <div className="section-head">
          <h2>Prüfungen</h2>
          <span className="section-note">Klick auf die Zeilen zeigt die betroffenen Zeilen der Prüfung</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Status</th>
                <th>Prüfung</th>
                <th>Vergleich</th>
                <th>Befund</th>
                <th className="num">Zeilen</th>
              </tr>
            </thead>
            <tbody>
              {checks.map((check) => {
                const active = check.check_code === selectedCode;
                return (
                  <tr
                    key={check.check_code}
                    className={`check-row ${active ? 'check-row-active' : ''}`}
                    onClick={() => setSelectedCode(active ? null : check.check_code)}
                  >
                    <td>
                      <span className="check-status">
                        <span
                          className="status-dot"
                          style={{ background: isQaStatus(check.status) ? STATUS_COLOR[check.status] : '#6B645C' }}
                          aria-hidden="true"
                        />
                        {isQaStatus(check.status) ? STATUS_LABEL[check.status] : check.status}
                      </span>
                    </td>
                    <td className="cell-strong">{check.check_name}</td>
                    <td className="text-muted">{check.description}</td>
                    <td>{check.finding ?? '–'}</td>
                    <td className="num cell-strong">{formatNumber(check.affected_rows)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {selectedCheck && (
        <section className="card" aria-label="Betroffene Zeilen">
          <div className="section-head">
            <h2>
              Betroffene Zeilen · {selectedCheck.check_name}
            </h2>
            <code className="section-note">{detailViewName(selectedCheck.check_code)}</code>
          </div>
          <div className="table-wrap table-wrap-tall">
            <table>
              <thead>
                <tr>
                  {columns.map((column) => (
                    <th
                      key={column}
                      className={column === 'status' || isNumericColumn(detailRows, column) ? 'num' : ''}
                    >
                      {columnLabel(column)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {detailRows.map((row, index) => (
                  <tr key={index}>
                    {columns.map((column) => {
                      const value = row[column] ?? null;
                      if (column === 'status' && typeof value === 'string') {
                        return (
                          <td key={column} className={isQaStatus(value) ? `qa-status qa-status-${value}` : ''}>
                            {isQaStatus(value) ? STATUS_LABEL[value] : value}
                          </td>
                        );
                      }
                      return (
                        <td key={column} className={typeof value === 'number' ? 'num' : ''}>
                          {formatQaValue(column, value)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="section-note">Toleranz: {selectedCheck.tolerance ?? '–'}</p>
        </section>
      )}
    </>
  );
}
