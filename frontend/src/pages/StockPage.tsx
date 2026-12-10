// Seite 3 "Lager" – Was geht bald aus, was liegt zu lange?
// Zähler, Balken Reichweite je SKU mit Linien bei 30/180 Tagen, Tabelle.
// Alle Werte kommen aus rpt.v_stock_coverage; es wird nichts neu berechnet.

import { useMemo } from 'react';
import { EChart } from '../components/EChart';
import { useDashboardData } from '../data/DashboardDataProvider';
import { formatDate, formatEuro, formatNumber } from '../lib/format';
import {
  COVERAGE_CAP,
  cappedCoverage,
  chartStockRows,
  countStockStatus,
  sortStockRows,
  stockStatusClass,
  stockStatusColor,
} from '../lib/stock';

export function StockPage() {
  const { rows, loading, loadError } = useDashboardData();
  const stock = rows['rpt.v_stock_coverage'];

  const counts = useMemo(() => countStockStatus(stock ?? []), [stock]);
  const chartRows = useMemo(() => chartStockRows(stock ?? []), [stock]);
  const tableRows = useMemo(() => sortStockRows(stock ?? []), [stock]);

  /** Lagerwert zu Einkaufspreisen: additive Summe der View-Spalte (D1c). */
  const stockValue = useMemo(() => {
    if (!stock) return null;
    let sum = 0;
    let present = false;
    for (const row of stock) {
      if (row.stock_value_purchase != null) {
        sum += row.stock_value_purchase;
        present = true;
      }
    }
    return present ? sum : null;
  }, [stock]);

  if (loading) return <div className="card placeholder-card">Daten werden geladen …</div>;
  if (loadError) return <div className="card placeholder-card">{loadError}</div>;
  if (!stock) {
    return (
      <div className="card placeholder-card">
        Die View rpt.v_stock_coverage ist im Snapshot nicht enthalten.
      </div>
    );
  }

  return (
    <>
      <p className="formula-line">
        Reichweite = Bestand ÷ Ø Absatz pro Tag der letzten 30 Tage · Stichtag{' '}
        {formatDate(stock[0]?.as_of_date)}
      </p>

      <section aria-label="Lagerkennzahlen" className="kpi-tiles">
        <div className="card kpi-tile">
          <div className="kpi-label">Engpass nicht mehr vermeidbar (kritisch)</div>
          <div className="kpi-value text-bad">
            {counts.kritisch} {counts.kritisch === 1 ? 'SKU' : 'SKUs'}
          </div>
        </div>
        <div className="card kpi-tile">
          <div className="kpi-label">Engpass droht (Warnung)</div>
          <div className="kpi-value text-warn">
            {counts.warnung} {counts.warnung === 1 ? 'SKU' : 'SKUs'}
          </div>
        </div>
        <div className="card kpi-tile">
          <div className="kpi-label">Überbestand (über 180 Tage)</div>
          <div className="kpi-value text-warn">
            {counts.overstock} {counts.overstock === 1 ? 'SKU' : 'SKUs'}
          </div>
        </div>
        <div className="card kpi-tile">
          <div className="kpi-label">Lagerwert zu Einkaufspreisen</div>
          <div className="kpi-value">
            {stockValue !== null ? formatEuro(stockValue) : '–'}
          </div>
          <div className="kpi-sub kpi-sub-neutral">
            {stockValue !== null ? 'Summe über alle SKUs' : 'View-Spalte folgt'}
          </div>
        </div>
      </section>

      <section className="card chart-card" aria-label="Lagerreichweite je SKU">
        <div className="section-head">
          <h2>Lagerreichweite je SKU in Tagen</h2>
          <span className="section-note">
            Linien bei 30 und 180 Tagen · Balken ab {COVERAGE_CAP} Tagen gekappt
          </span>
        </div>
        <CoverageChart rows={chartRows} />
      </section>

      <section className="card" aria-label="Lagertabelle">
        <div className="section-head">
          <h2>Bestand und Reichweite je SKU</h2>
          <span className="section-note">kritisch zuerst</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Produkt</th>
                <th className="num">Bestand</th>
                <th className="num">Ø Absatz/Tag</th>
                <th className="num">Reichweite</th>
                <th className="num">Lieferzeit</th>
                <th>Ausverkaufsdatum</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {tableRows.map((row) => (
                <tr key={row.sku}>
                  <td>
                    <span className="cell-strong">{row.product_name}</span>
                    <span className="cell-sub">{row.sku}</span>
                  </td>
                  <td className="num">{formatNumber(row.quantity_on_hand)}</td>
                  <td className="num">{formatNumber(row.avg_daily_sales, 2)}</td>
                  <td className="num">
                    {row.coverage_days === null ? '–' : `${formatNumber(row.coverage_days, 1)} Tage`}
                  </td>
                  <td className="num">
                    {row.lead_time_days === null ? '–' : `${formatNumber(row.lead_time_days)} Tage`}
                  </td>
                  <td>{formatDate(row.stockout_date)}</td>
                  <td className={stockStatusClass(row.status)}>{row.status ?? '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="section-note">
          kritisch = Reichweite kürzer als Lieferzeit: auch eine sofortige Bestellung kommt
          zu spät, Expresslieferung prüfen · Warnung = Reichweite unter 30 Tagen, aber nicht
          kürzer als die Lieferzeit · überbestand = Reichweite über 180 Tagen; ohne Absatz in
          den letzten 30 Tagen ebenfalls überbestand, wenn noch Bestand da ist (sonst unbekannt)
        </p>
      </section>
    </>
  );
}

function CoverageChart({ rows }: { rows: ReturnType<typeof chartStockRows> }) {
  const option = useMemo(() => {
    const labels = rows.map((row) => row.product_name);
    const values = rows.map((row) => ({
      value: cappedCoverage(row.coverage_days),
      itemStyle: { color: stockStatusColor(row.status), borderRadius: [0, 2, 2, 0] },
    }));

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        formatter: (params: { dataIndex: number }) => {
          const row = rows[params.dataIndex];
          return `${row.product_name}: ${formatNumber(row.coverage_days, 1)} Tage (${row.status})`;
        },
      },
      grid: { left: 8, right: 40, top: 8, bottom: 0, containLabel: true },
      xAxis: {
        type: 'value',
        max: COVERAGE_CAP,
        splitLine: { lineStyle: { color: '#EFE9E0' } },
        axisLabel: {
          color: '#6B645C',
          fontSize: 12,
          formatter: (value: number) => formatNumber(value),
        },
      },
      yAxis: {
        type: 'category',
        data: labels,
        axisLine: { lineStyle: { color: '#D9D1C5' } },
        axisTick: { show: false },
        axisLabel: { color: '#2B2825', fontSize: 12 },
      },
      series: [
        {
          name: 'Reichweite',
          type: 'bar',
          barWidth: 14,
          data: values,
          label: {
            show: true,
            position: 'right',
            color: '#6B645C',
            fontSize: 12,
            formatter: (params: { dataIndex: number }) =>
              `${formatNumber(rows[params.dataIndex].coverage_days, 0)} T`,
          },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { type: 'dashed', color: '#A39A8F' },
            label: {
              color: '#6B645C',
              fontSize: 11,
              position: 'insideEndTop',
              // Hintergrund-Chip in Kartenfarbe: auf schmalen Screens (390 px)
              // überlappen die Beschriftungen sonst Balken und Werte.
              backgroundColor: 'rgba(255, 255, 255, 0.9)',
              padding: [2, 4],
              borderRadius: 2,
            },
            data: [{ xAxis: 30 }, { xAxis: 180 }],
          },
        },
      ],
    };
  }, [rows]);

  return <EChart option={option} height={Math.max(220, rows.length * 30)} />;
}
