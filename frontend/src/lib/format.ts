// Zahlen und Datum deutsch formatieren (M4-SPEC: 1.234,56 €, 12,3 %).
// Nur Formatierung – hier wird nichts berechnet.

const euroCache = new Map<number, Intl.NumberFormat>();
const numberCache = new Map<number, Intl.NumberFormat>();

/** Typografisches Minus (U+2212), einheitlich wie in den Empfehlungstexten. */
const MINUS = '−';

function withTypographicMinus(text: string): string {
  return text.includes('-') ? text.replace(/-/g, MINUS) : text;
}

function euroFormatter(decimals: number): Intl.NumberFormat {
  let formatter = euroCache.get(decimals);
  if (!formatter) {
    formatter = new Intl.NumberFormat('de-DE', {
      style: 'currency',
      currency: 'EUR',
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
      // kein "−0 €": gerundete negative Winzigbeträge zeigen kein Minus
      signDisplay: 'negative',
    });
    euroCache.set(decimals, formatter);
  }
  return formatter;
}

function numberFormatter(decimals: number): Intl.NumberFormat {
  let formatter = numberCache.get(decimals);
  if (!formatter) {
    formatter = new Intl.NumberFormat('de-DE', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
      // kein "−0,0 %": gerundete negative Winzigwerte zeigen kein Minus
      signDisplay: 'negative',
    });
    numberCache.set(decimals, formatter);
  }
  return formatter;
}

/** Betrag in Euro, deutsch formatiert; null/undefined wird zu "–". */
export function formatEuro(value: number | null | undefined, decimals = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '–';
  return withTypographicMinus(euroFormatter(decimals).format(value));
}

/** Zahl deutsch formatiert (1.234,5); null/undefined wird zu "–". */
export function formatNumber(value: number | null | undefined, decimals = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '–';
  return withTypographicMinus(numberFormatter(decimals).format(value));
}

/** Anteil als Prozent (Eingabe ist ein Anteil, z. B. 0.094 -> "9,4 %"). */
export function formatPercent(fraction: number | null | undefined, decimals = 1): string {
  if (fraction === null || fraction === undefined || Number.isNaN(fraction)) return '–';
  return withTypographicMinus(numberFormatter(decimals).format(fraction * 100)) + ' %';
}

/** Anteil als Prozent mit Vorzeichen (z. B. 0.042 -> "+4,2 %", -0.068 -> "−6,8 %"). */
export function formatPercentSigned(fraction: number | null | undefined, decimals = 1): string {
  if (fraction === null || fraction === undefined || Number.isNaN(fraction)) return '–';
  const sign = fraction > 0 ? '+' : '';
  return sign + formatPercent(fraction, decimals);
}

/** Änderung in Prozentpunkten (Eingabe ist eine Anteils-Differenz, 0.019 -> "+1,9 Pp."). */
export function formatPpChange(fraction: number | null | undefined, decimals = 1): string {
  if (fraction === null || fraction === undefined || Number.isNaN(fraction)) return '–';
  const sign = fraction > 0 ? '+' : '';
  return sign + formatNumber(fraction * 100, decimals) + ' Pp.';
}

/** ISO-Datum ("YYYY-MM-DD" oder ISO-Datetime) als "30.11.2026". */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '–';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '–';
  return new Intl.DateTimeFormat('de-DE', {
    timeZone: 'UTC',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  }).format(date);
}

/** ISO-Datum/-Zeit als "09.12.2026, 14:32". */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '–';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '–';
  return new Intl.DateTimeFormat('de-DE', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

/** month_start ("2026-11-01") als "November 2026". */
export function formatMonthLabel(monthStart: string): string {
  const date = new Date(`${monthStart}T00:00:00Z`);
  return new Intl.DateTimeFormat('de-DE', {
    timeZone: 'UTC',
    month: 'long',
    year: 'numeric',
  }).format(date);
}

/** month_start ("2026-01-01") als kurzes Monatslabel ("Jän", wie im Mockup). */
export function formatMonthShort(monthStart: string, withYear = false): string {
  const date = new Date(`${monthStart}T00:00:00Z`);
  const month = new Intl.DateTimeFormat('de-AT', {
    timeZone: 'UTC',
    month: 'short',
  })
    .format(date)
    .replace(/\./g, '');
  if (!withYear) return month;
  const year = new Intl.DateTimeFormat('de-DE', {
    timeZone: 'UTC',
    year: '2-digit',
  }).format(date);
  return `${month} ${year}`;
}

/** month_start ("2026-08-01") als "08/2026" (Monatsspalten der QA-Detailtabellen). */
export function formatMonthYear(monthStart: string | null | undefined): string {
  if (!monthStart) return '–';
  const match = /^(\d{4})-(\d{2})/.exec(monthStart);
  if (!match) return '–';
  return `${match[2]}/${match[1]}`;
}

/**
 * ISO-Datum/-Zeit als Wiener Ortszeit ("09.12.2026, 14:32"). Werte ohne
 * Zeitzone werden als UTC gelesen (der Snapshot liefert UTC ohne Zone).
 */
export function formatDateTimeVienna(iso: string | null | undefined): string {
  if (!iso) return '–';
  const withZone = /[Zz]$|[+-]\d{2}:?\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const date = new Date(withZone);
  if (Number.isNaN(date.getTime())) return '–';
  return new Intl.DateTimeFormat('de-AT', {
    timeZone: 'Europe/Vienna',
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}
