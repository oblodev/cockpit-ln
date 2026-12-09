// Monatsauswahl: Sentinel für "Gesamtzeitraum" und die Reset-Logik des
// Providers als reine, testbare Funktion.

/** Sentinel für "Gesamtzeitraum" in der Monatsauswahl (kein echter Monat). */
export const TOTAL_PERIOD = '__total__';

/** true, wenn der Wert ein echter Monat ist (nicht null / Gesamtzeitraum). */
export function isRealMonth(value: string | null | undefined): value is string {
  return value !== null && value !== undefined && value !== TOTAL_PERIOD;
}

/**
 * true, wenn die Auswahl auf den letzten Monat zurücksetzen ist:
 * nie bei "Gesamtzeitraum" – die Auswahl soll stehen bleiben.
 */
export function shouldResetSelection(
  selectedMonth: string | null,
  months: string[],
): boolean {
  if (months.length === 0) return false;
  if (selectedMonth === TOTAL_PERIOD) return false;
  return selectedMonth === null || !months.includes(selectedMonth);
}
