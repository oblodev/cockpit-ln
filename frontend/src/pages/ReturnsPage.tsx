// Seite 5 "Retouren" – Wo kommen Retouren her?
// Heatmap SKU x Marktplatz aus rpt.v_return_rate (Gesamtzeitraum, wie die
// Views es liefern), Quote gesamt/je Marktplatz aus rpt.v_return_rate_marketplace
// und die Gründe-Anteile aus rpt.v_return_reasons_total (D1c) – alles kommt
// fertig aus den Views, nichts wird in JS berechnet.

import { useMemo } from 'react';
import { useDashboardData } from '../data/DashboardDataProvider';
import { formatNumber, formatPercent } from '../lib/format';
import {
  heatCellClass,
  heatmapRows,
  marketplaceTiles,
  MARKETPLACE_CODES,
  totalReasons,
} from '../lib/returns';

const MARKETPLACE_LABELS: Record<string, string> = {
  AMAZON: 'Amazon',
  OTTO: 'Otto',
  BOL: 'bol.com',
};

export function ReturnsPage() {
  const { rows, loading, loadError } = useDashboardData();
  const rates = rows['rpt.v_return_rate'];
  const reasons = rows['rpt.v_return_reasons_total'];
  const stock = rows['rpt.v_stock_coverage'];
  const marketplace = rows['rpt.v_return_rate_marketplace'];

  const heatmap = useMemo(() => (rates ? heatmapRows(rates, stock) : []), [rates, stock]);
  const reasonData = useMemo(() => (reasons ? totalReasons(reasons) : []), [reasons]);
  const tiles = useMemo(
    () => (marketplace ? marketplaceTiles(marketplace) : []),
    [marketplace],
  );

  if (loading) return <div className="card placeholder-card">Daten werden geladen …</div>;
  if (loadError) return <div className="card placeholder-card">{loadError}</div>;
  if (!rates || !reasons || !marketplace) {
    return (
      <div className="card placeholder-card">
        Die Views rpt.v_return_rate, rpt.v_return_rate_marketplace und
        rpt.v_return_reasons_total sind im Snapshot nicht enthalten.
      </div>
    );
  }

  return (
    <>
      <p className="formula-line">
        Retourenquote = retournierte Stück ÷ verkaufte Stück · Zeitraum: Gesamtzeitraum,
        wie ihn die Views liefern
      </p>

      <section aria-label="Retourenquote gesamt und je Marktplatz" className="kpi-tiles kpi-tiles-four">
        {tiles.length > 0 ? (
          tiles.map((tile) => (
            <div key={tile.label} className="card kpi-tile">
              <div className="kpi-label">{tile.label}</div>
              <div className="kpi-value">{formatPercent(tile.returnRate)}</div>
            </div>
          ))
        ) : (
          <>
            <div className="card kpi-tile">
              <div className="kpi-label">Quote gesamt</div>
              <div className="kpi-value">–</div>
            </div>
            {MARKETPLACE_CODES.map((code) => (
              <div key={code} className="card kpi-tile">
                <div className="kpi-label">{MARKETPLACE_LABELS[code]}</div>
                <div className="kpi-value">–</div>
              </div>
            ))}
          </>
        )}
      </section>

      <div className="returns-layout">
        <section className="card" aria-label="Retourenquote je SKU und Marktplatz">
          <h2>Retourenquote je SKU und Marktplatz</h2>
          <div className="table-wrap table-wrap-tall">
            <table className="heat-table">
              <thead>
                <tr>
                  <th>SKU</th>
                  {MARKETPLACE_CODES.map((code) => (
                    <th key={code} className="num">
                      {MARKETPLACE_LABELS[code]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {heatmap.map((row) => (
                  <tr key={row.sku}>
                    <td>
                      <span className="cell-strong">{row.productName ?? row.sku}</span>
                      <span className="cell-sub">{row.sku}</span>
                    </td>
                    {row.cells.map((cell, index) => (
                      <td key={index} className={`num heat-cell ${heatCellClass(cell?.return_rate ?? null)}`}>
                        {cell ? formatPercent(cell.return_rate) : '–'}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="section-note">
            Je dunkler, desto höher die Quote · fett ab 20 % · Zeitraum: Gesamtzeitraum
          </p>
        </section>

        <section className="card" aria-label="Retouren-Gründe">
          <h2>Gründe</h2>
          <p className="section-note">
            Anteil an allen retournierten Stücken (Gesamtzeitraum) · aus
            rpt.v_return_reasons_total
          </p>
          <div className="reason-list">
            {reasonData.map((entry) => {
              const max = reasonData[0]?.share || 1;
              return (
                <div key={entry.reason} className="reason-item">
                  <div className="reason-head">
                    <span>{entry.reason}</span>
                    <span className="cell-strong">
                      {formatPercent(entry.share)} · {formatNumber(entry.units)} Stück
                    </span>
                  </div>
                  <div className="reason-track">
                    <div
                      className="reason-bar"
                      style={{ width: `${Math.round(((entry.share ?? 0) / max) * 100)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </>
  );
}
