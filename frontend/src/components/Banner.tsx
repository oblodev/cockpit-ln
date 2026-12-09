// Banner ganz oben, auf jeder Seite sichtbar (M4-SPEC):
// Synthetik-Hinweis und Datenstand.

import { useDashboardData } from '../data/DashboardDataProvider';
import { formatDate } from '../lib/format';

export function Banner() {
  const { meta } = useDashboardData();
  return (
    <div className="banner">
      <span>Alle Daten sind synthetisch · Demo Living GmbH (fiktiv)</span>
      <span className="banner-stand">
        Datenstand: {meta ? formatDate(meta.data_as_of) : '–'}
      </span>
    </div>
  );
}
