// Hinweis "Werbedaten unvollständig": nennt die betroffenen Marktplätze mit
// Datum und die richtigen Folgen. Welche Marktplätze betroffen sind, steht
// fertig in den Views (ad_data_complete / ad_data_until je Zeile); hier wird
// nur aufgelistet und formuliert, nichts berechnet.
//
// Fachlich: Fehlen Tage mit Werbedaten, fehlen Werbekosten UND Werbeumsatz
// dieser Tage. Zu niedrig sind deshalb die Werbekosten und der TACoS
// (Werbekosten ÷ Gesamtumsatz, der Gesamtumsatz ist vollständig), der
// Deckungsbeitrag entsprechend zu hoch. Der ACoS (Werbekosten ÷ Werbeumsatz)
// ist nicht systematisch verzerrt, er beruht nur auf weniger Tagen.

import { asFlag } from './flags';
import { formatDate } from './format';
import { MARKETPLACES, marketplaceLabel } from './marketplaces';

export interface AdDataFlags {
  marketplace_code: string;
  ad_data_complete?: boolean | number | null;
  ad_data_until?: string | null;
}

export interface IncompleteAdMarketplace {
  code: string;
  label: string;
  /** Letzter Tag mit Werbedaten laut View (bei mehreren Zeilen der früheste). */
  until: string | null;
}

/** Marktplätze, deren Zeilen ad_data_complete = false tragen – in fester Reihenfolge (Amazon, Otto, bol.com). */
export function incompleteAdMarketplaces(rows: readonly AdDataFlags[]): IncompleteAdMarketplace[] {
  const until = new Map<string, string | null>();
  for (const row of rows) {
    if (asFlag(row.ad_data_complete) !== false) continue;
    const date = row.ad_data_until ?? null;
    if (!until.has(row.marketplace_code)) {
      until.set(row.marketplace_code, date);
      continue;
    }
    const known = until.get(row.marketplace_code) ?? null;
    if (date !== null && (known === null || date < known)) until.set(row.marketplace_code, date);
  }
  const order = MARKETPLACES.map((mp) => mp.code);
  return [...until.entries()]
    .sort(([a], [b]) => rank(order, a) - rank(order, b) || a.localeCompare(b))
    .map(([code, date]) => ({ code, label: marketplaceLabel(code), until: date }));
}

function rank(order: string[], code: string): number {
  const index = order.indexOf(code);
  return index === -1 ? order.length : index;
}

/** "A", "A und B", "A, B und C" */
export function joinGerman(parts: readonly string[]): string {
  if (parts.length <= 1) return parts.join('');
  return `${parts.slice(0, -1).join(', ')} und ${parts[parts.length - 1]}`;
}

/** Namen der betroffenen Marktplätze, z. B. "bol.com" oder "Otto und bol.com". */
export function incompleteNames(list: readonly IncompleteAdMarketplace[]): string {
  return joinGerman(list.map((mp) => mp.label));
}

/**
 * Erster Satz des Hinweises, z. B. "Werbedaten von bol.com reichen nur bis 27.11.2026."
 * oder "Werbedaten von Otto (bis 28.11.2026) und bol.com (bis 27.11.2026) sind unvollständig."
 * null, wenn kein Marktplatz betroffen ist.
 */
export function adDataSentence(list: readonly IncompleteAdMarketplace[]): string | null {
  if (list.length === 0) return null;
  if (list.length === 1) {
    return `Werbedaten von ${list[0].label} reichen nur bis ${formatDate(list[0].until)}.`;
  }
  const parts = list.map((mp) => `${mp.label} (bis ${formatDate(mp.until)})`);
  return `Werbedaten von ${joinGerman(parts)} sind unvollständig.`;
}

/** Überblick: Folgen für die Monatskacheln. */
export function overviewAdHint(rows: readonly AdDataFlags[]): string | null {
  const list = incompleteAdMarketplaces(rows);
  const sentence = adDataSentence(list);
  if (sentence === null) return null;
  return (
    `${sentence} Werbekosten und TACoS (*) des Monats sind dadurch zu niedrig, ` +
    'der Deckungsbeitrag entsprechend zu hoch. Es wird nichts hochgerechnet.'
  );
}

/** Werbung: Werbekosten und TACoS zu niedrig, ACoS ausdrücklich nicht. */
export function adsAdHint(rows: readonly AdDataFlags[]): string | null {
  const list = incompleteAdMarketplaces(rows);
  const sentence = adDataSentence(list);
  if (sentence === null) return null;
  const names = incompleteNames(list);
  const dates =
    list.length === 1
      ? `bis ${formatDate(list[0].until)}`
      : 'bis zum jeweils genannten Tag';
  return (
    `${sentence} Werbekosten und TACoS von ${names} sind dadurch zu niedrig. ` +
    'Der ACoS ist nicht systematisch verzerrt, weil Werbekosten und Werbeumsatz ' +
    `für dieselben Tage fehlen – er beruht für ${names} aber nur auf Daten ${dates}.`
  );
}

/** Deckungsbeitrag: nur für die gefilterten Zeilen; bei Filter auf vollständige Marktplätze kein Hinweis. */
export function marginAdHint(rows: readonly AdDataFlags[]): string | null {
  const list = incompleteAdMarketplaces(rows);
  const sentence = adDataSentence(list);
  if (sentence === null) return null;
  return (
    `${sentence} Die Werbekosten von ${incompleteNames(list)} sind dadurch zu niedrig, ` +
    'der Deckungsbeitrag entsprechend zu hoch.'
  );
}
