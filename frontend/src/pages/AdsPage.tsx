// Seite 4 "Werbung" – Lohnt sich die Werbung?
// Je Marktplatz eine Karte (ACoS, TACoS, Werbekosten), Kampagnentabelle für
// den gewählten Monat nach ACoS sortiert, ACoS-Verlauf der schwächsten
// Kampagne. Alle Quoten kommen aus den Views, nichts wird in JS berechnet.

import { useMemo } from 'react';
import { EChart } from '../components/EChart';
import { TOTAL_PERIOD, useDashboardData } from '../data/DashboardDataProvider';
import { formatDate, formatEuro, formatMonthLabel, formatMonthShort, formatPercent } from '../lib/format';
import { asFlag } from '../lib/flags';
import {
  campaignHistory,
  campaignVerdict,
  campaignsByMonth,
  topAcosCampaign,
} from '../lib/ads';

const MARKETPLACES: { code: string; label: string }[] = [
  { code: 'AMAZON', label: 'Amazon' },
  { code: 'OTTO', label: 'Otto' },
  { code: 'BOL', label: 'bol.com' },
];

export function AdsPage() {
  const { rows, selectedMonth, loading, loadError } = useDashboardData();
  const efficiency = rows['rpt.v_ad_efficiency'];
  const tacosRows = rows['rpt.v_ad_tacos'];

  // Monat kommt aus der globalen Monatsauswahl; "Gesamtzeitraum" liefert
  // hier keine Werbezahlen (die Views sind je Monat x Marktplatz).
  const month = selectedMonth !== null && selectedMonth !== TOTAL_PERIOD ? selectedMonth : null;
  const totalPeriod = selectedMonth === TOTAL_PERIOD;

  const campaigns = useMemo(
    () => (efficiency && month ? campaignsByMonth(efficiency, month) : []),
    [efficiency, month],
  );

  // ACoS, TACoS, Werbekosten und Werbeumsatz je Marktplatz: direkt aus
  // rpt.v_ad_tacos (D1c), keine Berechnung.
  const tacosByMp = useMemo(() => {
    const map = new Map<
      string,
      {
        spend: number | null;
        adSales: number | null;
        acos: number | null;
        tacos: number | null;
        adDataComplete: boolean | null;
        adDataUntil: string | null;
      }
    >();
    if (tacosRows && month) {
      for (const row of tacosRows.filter((r) => r.month_start === month)) {
        map.set(row.marketplace_code, {
          spend: row.spend,
          adSales: row.ad_sales_net ?? null,
          acos: row.acos ?? null,
          tacos: row.tacos,
          adDataComplete: row.ad_data_complete,
          adDataUntil: row.ad_data_until,
        });
      }
    }
    return map;
  }, [tacosRows, month]);

  const topCampaign = useMemo(
    () => (efficiency && month ? topAcosCampaign(efficiency, month) : null),
    [efficiency, month],
  );

  const incompleteUntil = useMemo(() => {
    for (const { adDataComplete, adDataUntil } of tacosByMp.values()) {
      if (asFlag(adDataComplete) === false) return adDataUntil;
    }
    return null;
  }, [tacosByMp]);

  if (loading) return <div className="card placeholder-card">Daten werden geladen …</div>;
  if (loadError) return <div className="card placeholder-card">{loadError}</div>;
  if (!efficiency || !tacosRows) {
    return (
      <div className="card placeholder-card">
        Die Views rpt.v_ad_efficiency / rpt.v_ad_tacos sind im Snapshot nicht enthalten.
      </div>
    );
  }

  return (
    <>
      <div className="formula-block" aria-label="Formeln">
        <div>ACoS = Werbekosten ÷ Werbeumsatz · Ziel max. 25 %</div>
        <div>TACoS = Werbekosten ÷ Gesamtumsatz</div>
      </div>

      {incompleteUntil && (
        <div className="hint-box" role="status">
          Werbedaten unvollständig: sie reichen nur bis {formatDate(incompleteUntil)}. Werbekosten,
          ACoS und TACoS dieses Monats sind zu niedrig.
        </div>
      )}

      {totalPeriod && (
        <div className="hint-box" role="status">
          Gesamtzeitraum gewählt – die Werbezahlen stehen je Monat bereit.
          Bitte oben einen Monat auswählen.
        </div>
      )}

      <section aria-label="Werbung je Marktplatz" className="mp-cards">
        {MARKETPLACES.map(({ code, label }) => {
          const tacos = tacosByMp.get(code);
          const acos = tacos?.acos ?? null;
          const overTarget = acos !== null && acos > 0.25;
          return (
            <div key={code} className="card mp-card">
              <div className="mp-card-title">{label}</div>
              <div className="mp-card-grid">
                <div>
                  <div className="kpi-label">ACoS</div>
                  <div className={`mp-card-value ${overTarget ? 'text-bad' : ''}`}>
                    {formatPercent(acos)}
                  </div>
                </div>
                <div>
                  <div className="kpi-label">TACoS</div>
                  <div className="mp-card-value">{formatPercent(tacos?.tacos ?? null)}</div>
                </div>
              </div>
              {acos !== null && (
                <div className="mp-bar-track" aria-hidden="true">
                  <div
                    className={`mp-bar-fill ${overTarget ? 'mp-bar-bad' : ''}`}
                    style={{ width: `${Math.min(acos * 2, 1) * 100}%` }}
                  />
                  <div className="mp-bar-marker" />
                </div>
              )}
              <div className="kpi-sub kpi-sub-neutral">
                Werbekosten {formatEuro(tacos?.spend ?? null)} · Werbeumsatz{' '}
                {formatEuro(tacos?.adSales ?? null)}
              </div>
            </div>
          );
        })}
        <p className="section-note mp-note">
          Balken: ACoS bis 50 %, Strich bei 25 % (Ziel) · Werte aus rpt.v_ad_tacos
        </p>
      </section>

      <section className="card" aria-label="Kampagnen">
        <div className="section-head">
          <h2>Kampagnen {month ? `· ${formatMonthLabel(month)}` : ''}</h2>
          <span className="section-note">sortiert nach ACoS, höchster zuerst</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Kampagne</th>
                <th>Marktplatz</th>
                <th className="num">Werbekosten</th>
                <th className="num">Werbeumsatz</th>
                <th className="num">ACoS</th>
                <th>Bewertung</th>
              </tr>
            </thead>
            <tbody>
              {campaigns.map((row) => {
                const verdict = campaignVerdict(row);
                return (
                  <tr key={`${row.marketplace_code}|${row.campaign_name}`}>
                    <td className="cell-strong">{row.campaign_name}</td>
                    <td>{marketplaceLabel(row.marketplace_code)}</td>
                    <td className="num">{formatEuro(row.spend)}</td>
                    <td className="num">{formatEuro(row.ad_sales_net)}</td>
                    <td className={`num cell-strong ${verdict.tone === 'bad' ? 'text-bad' : ''}`}>
                      {formatPercent(row.acos)}
                    </td>
                    <td className={verdict.tone === 'bad' ? 'text-bad' : verdict.tone === 'good' ? 'text-good' : 'text-muted'}>
                      {verdict.label}
                    </td>
                  </tr>
                );
              })}
              {campaigns.length === 0 && (
                <tr>
                  <td colSpan={6}>Keine Kampagnen im gewählten Monat.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {topCampaign && efficiency && (
        <CampaignHistoryChart
          rows={campaignHistory(efficiency, topCampaign.marketplace_code, topCampaign.campaign_name)}
          campaignName={topCampaign.campaign_name}
          marketplace={marketplaceLabel(topCampaign.marketplace_code)}
        />
      )}
    </>
  );
}

function marketplaceLabel(code: string): string {
  return MARKETPLACES.find((mp) => mp.code === code)?.label ?? code;
}

function CampaignHistoryChart({
  rows,
  campaignName,
  marketplace,
}: {
  rows: ReturnType<typeof campaignHistory>;
  campaignName: string;
  marketplace: string;
}) {
  const option = useMemo(() => {
    const labels = rows.map((row) => formatMonthShort(row.month_start, true));
    const acos = rows.map((row) => row.acos ?? null);

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        valueFormatter: (value: number | null) => formatPercent(value),
      },
      grid: { left: 8, right: 8, top: 24, bottom: 0, containLabel: true },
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
          // ACoS-Werte sind Anteile (0.478), die Achse zeigt Prozent
          formatter: (value: number) => formatPercent(value),
        },
      },
      series: [
        {
          name: 'ACoS',
          type: 'line',
          data: acos,
          itemStyle: { color: '#2F5D62' },
          lineStyle: { color: '#2F5D62', width: 2 },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { type: 'dashed', color: '#A63D2F' },
            label: {
              color: '#A63D2F',
              fontSize: 11,
              position: 'insideEndTop',
              formatter: 'Ziel 25 %',
            },
            data: [{ yAxis: 0.25 }],
          },
        },
      ],
    };
  }, [rows]);

  return (
    <section className="card chart-card" aria-label="ACoS je Monat">
      <div className="section-head">
        <h2>
          ACoS je Monat · Kampagne „{campaignName}" ({marketplace})
        </h2>
        <span className="section-note">aus rpt.v_ad_efficiency · gestrichelt: Ziel</span>
      </div>
      <EChart option={option} height={220} />
    </section>
  );
}
