// KPI-Kachel: Label, großer Wert, kleine Vergleichszeile darunter.

import type { ReactNode } from 'react';

export function KpiTile({
  label,
  value,
  sub,
  subTone = 'neutral',
}: {
  label: string;
  value: string;
  sub: ReactNode;
  subTone?: 'neutral' | 'good' | 'bad';
}) {
  return (
    <div className="card kpi-tile">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      <div className={`kpi-sub kpi-sub-${subTone}`}>{sub}</div>
    </div>
  );
}
