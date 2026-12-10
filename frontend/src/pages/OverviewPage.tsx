// Seite 1 "Überblick" – Wie läuft es diesen Monat?
// Empfehlungen, 4 KPI-Kacheln, Chart Umsatz + DB + Soll je Monat.
// Alle Werte kommen aus den Views; hier wird nichts neu berechnet.

import { useMemo } from 'react';
import { EChart } from '../components/EChart';
import { KpiTile } from '../components/KpiTile';
import { RecommendationCard } from '../components/RecommendationCard';
import { useDashboardData } from '../data/DashboardDataProvider';
import {
  formatDate,
  formatEuro,
  formatMonthShort,
  formatNumber,
  formatPercent,
  formatPercentSigned,
  formatPpChange,
} from '../lib/format';
import { overviewAdHint } from '../lib/adDataHint';
import { asFlag } from '../lib/flags';
import { effectiveMonth } from '../lib/period';
import {
  planTotalsByMonth,
  previousMonthStart,
  tacosForMonth,
} from '../lib/overview';
import type { KpiMonthRow } from '../data/types';

export function OverviewPage() {
  const { rows, months, selectedMonth, loadError, loading, source } = useDashboardData();

  const kpiRows = rows['rpt.v_kpi_month'];
  const planRows = rows['rpt.v_plan_actual'];
  const tacosRows = rows['rpt.v_ad_tacos'];
  const recommendations = rows['rpt.v_recommendations'];

  const kpiByMonth = useMemo(() => {
    const map = new Map<string, KpiMonthRow>();
    kpiRows?.forEach((row) => map.set(row.month_start, row));
    return map;
  }, [kpiRows]);

  const planTotals = useMemo(
    () => (planRows ? planTotalsByMonth(planRows) : new Map()),
    [planRows],
  );

  // Reine Monatsseite: "Gesamtzeitraum" gibt es hier nicht – steht die globale
  // Auswahl darauf (von anderen Seiten), zeigen wir den letzten Monat,
  // ohne die Auswahl selbst zu ändern.
  const month = effectiveMonth(selectedMonth, months);
  const kpi = month ? kpiByMonth.get(month) ?? null : null;
  const plan = month ? planTotals.get(month) ?? null : null;
  const prevKpi = month ? kpiByMonth.get(previousMonthStart(month)) ?? null : null;
  const tacos = month && tacosRows ? tacosForMonth(tacosRows, month) : [];
  const returnDataMature = asFlag(kpi?.return_data_mature) !== false;
  // Welche Marktplätze unvollständige Werbedaten haben, steht je Marktplatz in rpt.v_ad_tacos.
  const adHint =
    asFlag(kpi?.ad_data_complete) === false
      ? overviewAdHint(month && tacosRows ? tacosRows.filter((row) => row.month_start === month) : []) ??
        `Werbedaten reichen nur bis ${formatDate(kpi?.ad_data_until)}. Werbekosten und TACoS (*) ` +
          'des Monats sind dadurch zu niedrig, der Deckungsbeitrag entsprechend zu hoch. ' +
          'Es wird nichts hochgerechnet.'
      : null;

  if (loading) {
    return <div className="card placeholder-card">Daten werden geladen …</div>;
  }

  if (loadError) {
    return <div className="card placeholder-card">{loadError}</div>;
  }

  if (!kpiRows || kpiRows.length === 0) {
    return (
      <div className="card placeholder-card">
        Keine Daten im Snapshot gefunden. Bitte den Snapshot-Export ausführen
        (uv run python -m loader.export_snapshot).
      </div>
    );
  }

  return (
    <>
      {recommendations === null || recommendations.length === 0 ? (
        <section aria-label="Empfehlungen" className="recommendations">
          <div className="card recommendation-card recommendation-placeholder">
            <div className="recommendation-area area-other">Empfehlungen</div>
            <div className="recommendation-title">Empfehlungen folgen</div>
            <p className="recommendation-text">
              {source !== 'snapshot'
                ? 'Die API liefert für rpt.v_recommendations (noch) keine Zeilen. Sobald sie Daten liefert, erscheinen hier die drei Empfehlungen zu Deckungsbeitrag, Lager und Werbung.'
                : 'Die View rpt.v_recommendations ist im Snapshot (noch) nicht enthalten. Sobald der Snapshot-Export sie liefert, erscheinen hier die drei Empfehlungen zu Deckungsbeitrag, Lager und Werbung.'}
            </p>
          </div>
        </section>
      ) : (
        <section aria-label="Empfehlungen" className="recommendations">
          {[...recommendations]
            .sort((a, b) => a.rank - b.rank)
            .map((row) => <RecommendationCard key={row.rank} row={row} />)}
        </section>
      )}

      <section aria-label="Kennzahlen" className="kpi-tiles">
        <KpiTile
          label="Umsatz"
          value={formatEuro(kpi?.net_revenue)}
          sub={
            kpi?.revenue_vs_plan_pct != null ? (
              <>{formatPercentSigned(kpi.revenue_vs_plan_pct)} zum Soll</>
            ) : plan?.plannedRevenue != null ? (
              <>Soll: {formatEuro(plan.plannedRevenue)}</>
            ) : (
              'kein Soll vorhanden'
            )
          }
          subTone={
            kpi?.revenue_vs_plan_pct != null
              ? kpi.revenue_vs_plan_pct >= 0
                ? 'good'
                : 'bad'
              : plan?.plannedRevenue == null || kpi?.net_revenue == null
                ? 'neutral'
                : kpi.net_revenue >= plan.plannedRevenue
                  ? 'good'
                  : 'bad'
          }
        />
        <KpiTile
          label="Deckungsbeitrag"
          value={formatEuro(kpi?.contribution_margin)}
          sub={
            kpi?.cm_vs_plan_pct != null ? (
              <>
                {formatPercentSigned(kpi.cm_vs_plan_pct)} zum Soll
                {kpi.cm_margin != null ? <> · DB-Marge {formatPercent(kpi.cm_margin)}</> : null}
              </>
            ) : plan?.plannedMargin != null ? (
              <>Soll: {formatEuro(plan.plannedMargin)}</>
            ) : (
              'kein Soll vorhanden'
            )
          }
          subTone={
            kpi?.cm_vs_plan_pct != null
              ? kpi.cm_vs_plan_pct >= 0
                ? 'good'
                : 'bad'
              : plan?.plannedMargin == null || kpi?.contribution_margin == null
                ? 'neutral'
                : kpi.contribution_margin >= plan.plannedMargin
                  ? 'good'
                  : 'bad'
          }
        />
        <KpiTile
          label="Werbekosten"
          value={formatEuro(kpi?.ad_spend)}
          sub={
            kpi?.tacos != null ? (
              <>
                TACoS {formatPercent(kpi.tacos)}
                {asFlag(kpi.ad_data_complete) === false ? '*' : ''}
              </>
            ) : tacos.length > 0 ? (
              <>
                {tacos.map((entry, index) => (
                  <span key={entry.code}>
                    {index > 0 ? ' · ' : ''}
                    {entry.label} {formatPercent(entry.tacos)}
                    {entry.adDataComplete === false ? '*' : ''}
                  </span>
                ))}
              </>
            ) : (
              'keine Werbedaten'
            )
          }
          subTone="neutral"
        />
        <KpiTile
          label={kpi?.return_rate != null ? 'Retourenquote' : 'Retournierte Stück'}
          value={
            kpi?.return_rate != null
              ? formatPercent(kpi.return_rate)
              : formatNumber(kpi?.returned_units)
          }
          sub={
            kpi?.return_rate != null && kpi.return_rate_change_pp != null ? (
              <>
                {formatPpChange(kpi.return_rate_change_pp)} zum Vormonat
                {!returnDataMature
                  ? ' · Retouren noch nicht vollständig: Rückgabefrist (30 Tage) für späte Bestellungen läuft noch'
                  : ''}
              </>
            ) : prevKpi?.returned_units != null ? (
              <>Vormonat: {formatNumber(prevKpi.returned_units)}</>
            ) : (
              'kein Vormonat vorhanden'
            )
          }
          subTone={
            !returnDataMature
              ? 'neutral'
              : kpi?.return_rate_change_pp != null
                ? kpi.return_rate_change_pp <= 0
                  ? 'good'
                  : 'bad'
                : prevKpi?.returned_units == null || kpi?.returned_units == null
                  ? 'neutral'
                  : kpi.returned_units <= prevKpi.returned_units
                    ? 'good'
                    : 'bad'
          }
        />
      </section>

      {adHint && (
        <div className="hint-box" role="status">
          {adHint}
        </div>
      )}

      <section className="card chart-card" aria-label="Umsatz und Deckungsbeitrag je Monat">
        <RevenueMarginChart
          months={months}
          kpiByMonth={kpiByMonth}
          planTotals={planTotals}
        />
      </section>
    </>
  );
}

function RevenueMarginChart({
  months,
  kpiByMonth,
  planTotals,
}: {
  months: string[];
  kpiByMonth: Map<string, KpiMonthRow>;
  planTotals: Map<string, { plannedRevenue: number | null; plannedMargin: number | null }>;
}) {
  const option = useMemo(() => {
    const labels = months.map((m) => formatMonthShort(m, true));
    const revenue = months.map((m) => kpiByMonth.get(m)?.net_revenue ?? null);
    const margin = months.map((m) => kpiByMonth.get(m)?.contribution_margin ?? null);
    const plannedRevenue = months.map((m) => planTotals.get(m)?.plannedRevenue ?? null);

    return {
      backgroundColor: 'transparent',
      legend: {
        top: 0,
        right: 0,
        itemWidth: 10,
        itemHeight: 10,
        textStyle: { color: '#6B645C', fontSize: 12 },
        data: ['Umsatz', 'Deckungsbeitrag', 'Soll Umsatz'],
      },
      grid: { left: 8, right: 8, top: 32, bottom: 0, containLabel: true },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (value: number | null) => formatEuro(value, 2),
      },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { lineStyle: { color: '#D9D1C5' } },
        axisTick: { show: false },
        axisLabel: { color: '#6B645C', fontSize: 12 },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: '#EFE9E0' } },
        axisLabel: {
          color: '#6B645C',
          fontSize: 12,
          // deutsche Tausenderpunkte statt "200,000"
          formatter: (value: number) => formatNumber(value),
        },
      },
      series: [
        {
          name: 'Umsatz',
          type: 'bar',
          data: revenue,
          barGap: '20%',
          itemStyle: { color: '#2F5D62', borderRadius: [3, 3, 0, 0] },
        },
        {
          name: 'Deckungsbeitrag',
          type: 'bar',
          data: margin,
          itemStyle: { color: '#C9A27E', borderRadius: [3, 3, 0, 0] },
        },
        {
          name: 'Soll Umsatz',
          type: 'line',
          data: plannedRevenue,
          symbol: 'none',
          // itemStyle färbt auch das Legenden-Icon (sonst blauer Punkt)
          itemStyle: { color: '#2B2825' },
          lineStyle: { type: 'dashed', color: '#2B2825', width: 2 },
        },
      ],
    };
  }, [months, kpiByMonth, planTotals]);

  return (
    <>
      <h2>Umsatz und Deckungsbeitrag je Monat</h2>
      <EChart option={option} height={280} />
    </>
  );
}
