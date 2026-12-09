// Empfehlungskarte (rpt.v_recommendations) wie im Mockup:
// "Empfehlung n · Bereich", Titel, kurzer Text.

import type { RecommendationRow } from '../data/types';
import { areaClass } from '../lib/overview';

export function RecommendationCard({ row }: { row: RecommendationRow }) {
  return (
    <div className="card recommendation-card">
      <div className={`recommendation-area ${areaClass(row.area)}`}>
        Empfehlung {row.rank} · {row.area}
      </div>
      <div className="recommendation-title">{row.title}</div>
      <p className="recommendation-text">{row.text}</p>
    </div>
  );
}
