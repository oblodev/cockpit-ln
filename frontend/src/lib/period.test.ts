import { describe, expect, it } from 'vitest';
import { effectiveMonth, isRealMonth, shouldResetSelection, TOTAL_PERIOD } from './period';

describe('isRealMonth', () => {
  it('erkennt echte Monate und den Gesamtzeitraum-Sentinel', () => {
    expect(isRealMonth('2026-11-01')).toBe(true);
    expect(isRealMonth(null)).toBe(false);
    expect(isRealMonth(TOTAL_PERIOD)).toBe(false);
  });
});

describe('shouldResetSelection', () => {
  const months = ['2026-10-01', '2026-11-01'];

  it('setzt fehlende oder ungültige Auswahl auf den letzten Monat zurück', () => {
    expect(shouldResetSelection(null, months)).toBe(true);
    expect(shouldResetSelection('2020-01-01', months)).toBe(true);
  });

  it('lässt "Gesamtzeitraum" stehen (R2: kein Rückspringen)', () => {
    expect(shouldResetSelection(TOTAL_PERIOD, months)).toBe(false);
  });

  it('lässt gültige Monate stehen und reagiert auf leere Monatslisten', () => {
    expect(shouldResetSelection('2026-11-01', months)).toBe(false);
    expect(shouldResetSelection(null, [])).toBe(false);
  });
});

describe('effectiveMonth', () => {
  const months = ['2026-10-01', '2026-11-01'];

  it('gibt einen echten Monat unverändert zurück (F1: Seite Überblick)', () => {
    expect(effectiveMonth('2026-10-01', months)).toBe('2026-10-01');
  });

  it('fällt bei "Gesamtzeitraum" auf den letzten Monat, ohne die Auswahl zu ändern', () => {
    expect(effectiveMonth(TOTAL_PERIOD, months)).toBe('2026-11-01');
  });

  it('fällt bei fehlender Auswahl ebenfalls auf den letzten Monat', () => {
    expect(effectiveMonth(null, months)).toBe('2026-11-01');
  });

  it('liefert null bei leerer Monatsliste', () => {
    expect(effectiveMonth(null, [])).toBeNull();
  });
});
