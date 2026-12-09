// Seite 2 "Deckungsbeitrag" – Womit verdienen wir wirklich Geld?
// Filter Marktplatz / Land (Monat im Seitenkopf, inkl. "Gesamtzeitraum"),
// Wasserfall Umsatz -> DB (alle Bausteine aus rpt.v_contribution_margin),
// Tabelle je SKU x Marktplatz x Land. Additiv summieren ist erlaubt;
// Quoten kommen nur aus View-Spalten.

import { useMemo, useState } from 'react';
import { EChart } from '../components/EChart';
import { TOTAL_PERIOD, useDashboardData } from '../data/DashboardDataProvider';
import {
  formatDate,
  formatEuro,
  formatMonthLabel,
  formatNumber,
  formatPercent,
} from '../lib/format';
import {
  filterMarginRows,
  immatureMonthStarts,
  incompleteAdData,
  marginCountries,
  marginTableRows,
  returnsImmature,
  sumMarginRows,
  waterfallSteps,
  type MarginRowBase,
  type WaterfallStep,
} from '../lib/margin';

const MARKETPLACES: { code: string; label: string }[] = [
  { code: 'AMAZON', label: 'Amazon' },
  { code: 'OTTO', label: 'Otto' },
  { code: 'BOL', label: 'bol.com' },
];

export function ContributionMarginPage() {
  const { rows, selectedMonth, loading, loadError } = useDashboardData();
  const cm = rows['rpt.v_contribution_margin'];
  const cmTotal = rows['rpt.v_contribution_margin_total'];
  const kpiRows = rows['rpt.v_kpi_month'];

  // Monat kommt aus der globalen Monatsauswahl im Kopf ("Gesamtzeitraum"
  // aggregiert über alle Monate). Im Gesamtzeitraum liefert
  // rpt.v_contribution_margin_total die Zeilen inkl. DB-Marge und
  // Retourenquote direkt aus der View (D1c).
  const month = selectedMonth !== null && selectedMonth !== TOTAL_PERIOD ? selectedMonth : null;
  const singleMonth = month !== null;

  const [marketplace, setMarketplace] = useState('');
  const [country, setCountry] = useState('');

  const sourceRows: MarginRowBase[] | null = singleMonth ? cm : cmTotal;
  const countries = useMemo(
    () => (sourceRows ? marginCountries(sourceRows) : []),
    [sourceRows],
  );

  const filtered = useMemo(
    () =>
      sourceRows
        ? filterMarginRows(sourceRows, { month, marketplace, country })
        : [],
    [sourceRows, month, marketplace, country],
  );

  const sums = useMemo(() => sumMarginRows(filtered), [filtered]);
  const steps = useMemo(() => waterfallSteps(sums), [sums]);
  const tableRows = useMemo(() => marginTableRows(filtered), [filtered]);
  const adDataUntil = useMemo(() => incompleteAdData(filtered), [filtered]);
  const immatureReturns = useMemo(() => returnsImmature(filtered), [filtered]);
  // Im Gesamtzeitraum tragen die Zeilen das Reife-Flag nicht (D1c) – die
  // unreifen Monate kommen aus rpt.v_kpi_month.
  const immatureTotalMonths = useMemo(
    () => (singleMonth ? [] : immatureMonthStarts(kpiRows ?? [])),
    [singleMonth, kpiRows],
  );

  if (loading) return <div className="card placeholder-card">Daten werden geladen …</div>;
  if (loadError) return <div className="card placeholder-card">{loadError}</div>;
  if (!sourceRows) {
    return (
      <div className="card placeholder-card">
        Die View {singleMonth ? 'rpt.v_contribution_margin' : 'rpt.v_contribution_margin_total'}{' '}
        ist im Snapshot nicht enthalten.
      </div>
    );
  }

  return (
    <>
      <div className="filter-bar" role="group" aria-label="Filter">
        <label className="filter-item">
          <span>Marktplatz</span>
          <select value={marketplace} onChange={(e) => setMarketplace(e.target.value)}>
            <option value="">Alle Marktplätze</option>
            {MARKETPLACES.map((mp) => (
              <option key={mp.code} value={mp.code}>
                {mp.label}
              </option>
            ))}
          </select>
        </label>
        <label className="filter-item">
          <span>Land</span>
          <select value={country} onChange={(e) => setCountry(e.target.value)}>
            <option value="">Alle Länder</option>
            {countries.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </label>
      </div>

      {adDataUntil && (
        <div className="hint-box" role="status">
          Werbedaten unvollständig: sie reichen nur bis {formatDate(adDataUntil)}.
          Werbekosten und Deckungsbeitrag der gefilterten Zeilen sind entsprechend
          zu niedrig bzw. zu hoch (siehe docs/KENNZAHLEN.md).
        </div>
      )}

      {immatureReturns && (
        <div className="hint-box" role="status">
          Retouren noch nicht vollständig: Die Rückgabefrist (30 Tage) für späte
          Bestellungen läuft noch – die Retourenquote dieses Monats ist zu
          niedrig, der Deckungsbeitrag entsprechend zu hoch.
        </div>
      )}

      {!singleMonth && immatureTotalMonths.length > 0 && (
        <div className="hint-box" role="status">
          Retouren noch nicht vollständig: Für{' '}
          {immatureTotalMonths.map((month) => formatMonthLabel(month)).join(', ')} läuft
          die Rückgabefrist (30 Tage) für späte Bestellungen noch – deren
          Retourenquote ist zu niedrig, der Deckungsbeitrag entsprechend zu hoch.
        </div>
      )}

      <section className="card chart-card" aria-label="Wasserfall vom Umsatz zum Deckungsbeitrag">
        <h2>Vom Umsatz zum Deckungsbeitrag</h2>
        <p className="formula-line">
          DB = Umsatz − Einkaufspreis − Marktplatzgebühren − Versand/Fulfillment − Werbekosten − Retourenkosten
        </p>
        <WaterfallChart steps={steps} />
      </section>

      <section className="card" aria-label="Deckungsbeitrag je SKU, Marktplatz und Land">
        <div className="section-head">
          <h2>Deckungsbeitrag je SKU, Marktplatz und Land</h2>
          <span className="section-note">sortiert nach DB, schwächste zuerst</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Produkt</th>
                <th>Marktplatz</th>
                <th>Land</th>
                <th className="num">Umsatz</th>
                <th className="num">Retourenquote</th>
                <th className="num">DB</th>
                <th className="num">DB-Marge</th>
              </tr>
            </thead>
            <tbody>
              {tableRows.map((row) => {
                const negative = row.db !== null && row.db < 0;
                return (
                  <tr key={row.key}>
                    <td>
                      <span className="cell-strong">{row.productName}</span>
                      <span className="cell-sub">{row.sku}</span>
                    </td>
                    <td>{marketplaceLabel(row.marketplaceCode)}</td>
                    <td>{row.countryCode}</td>
                    <td className="num">{formatEuro(row.revenue)}</td>
                    <td className="num">
                      {row.returnRate === null ? '–' : formatPercent(row.returnRate)}
                    </td>
                    <td className={`num cell-strong ${negative ? 'text-bad' : ''}`}>
                      {formatEuro(row.db)}
                    </td>
                    <td className={`num ${negative ? 'text-bad' : ''}`}>
                      {row.dbRatio === null ? '–' : formatPercent(row.dbRatio)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="section-note">
          {singleMonth
            ? 'Zeitraum: ' + formatMonthLabel(month ?? '') +
              ' · Retourenquote und DB-Marge aus rpt.v_contribution_margin.'
            : 'Zeitraum: Gesamtzeitraum (rpt.v_contribution_margin_total) · ' +
              'Retourenquote und DB-Marge kommen aus der View.'}
        </p>
      </section>
    </>
  );
}

function marketplaceLabel(code: string): string {
  return MARKETPLACES.find((mp) => mp.code === code)?.label ?? code;
}

function WaterfallChart({ steps }: { steps: WaterfallStep[] }) {
  const option = useMemo(() => {
    const helper = steps.map((step) => Math.min(step.start, step.end));
    const values = steps.map((step) => Math.abs(step.end - step.start));
    const colors = steps.map((step) =>
      step.kind === 'start' ? '#2F5D62' : step.kind === 'result' ? '#4F7A5A' : '#C9A27E',
    );

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        valueFormatter: (value: number) => formatEuro(value, 2),
      },
      grid: { left: 8, right: 8, top: 24, bottom: 0, containLabel: true },
      xAxis: {
        type: 'category',
        data: steps.map((step) => step.label),
        axisLine: { lineStyle: { color: '#D9D1C5' } },
        axisTick: { show: false },
        axisLabel: { color: '#6B645C', fontSize: 12, interval: 0 },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: '#EFE9E0' } },
        axisLabel: {
          color: '#6B645C',
          fontSize: 12,
          formatter: (value: number) => formatNumber(value),
        },
      },
      series: [
        {
          name: 'Basis',
          type: 'bar',
          stack: 'waterfall',
          itemStyle: { color: 'transparent' },
          emphasis: { disabled: true },
          silent: true,
          data: helper,
        },
        {
          name: 'Betrag',
          type: 'bar',
          stack: 'waterfall',
          data: steps.map((_step, index) => ({
            value: values[index],
            itemStyle: { color: colors[index], borderRadius: [3, 3, 0, 0] },
          })),
          label: {
            show: true,
            position: 'top',
            color: '#2B2825',
            fontWeight: 600,
            fontSize: 12,
            formatter: (params: { dataIndex: number }) =>
              formatEuro(Math.abs(steps[params.dataIndex].end - steps[params.dataIndex].start)),
          },
        },
      ],
    };
  }, [steps]);

  return <EChart option={option} height={300} />;
}
