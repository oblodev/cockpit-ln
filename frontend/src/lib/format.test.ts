import { describe, expect, it } from 'vitest';
import {
  formatDate,
  formatDateTime,
  formatDateTimeVienna,
  formatEuro,
  formatMonthLabel,
  formatMonthShort,
  formatMonthYear,
  formatNumber,
  formatPercent,
  formatPercentSigned,
  formatPpChange,
} from './format';

describe('formatEuro', () => {
  it('formatiert Beträge deutsch ohne Nachkommastellen', () => {
    expect(formatEuro(184300)).toBe('184.300\u00a0€');
  });

  it('formatiert Beträge mit Nachkommastellen', () => {
    expect(formatEuro(1234.56, 2)).toBe('1.234,56\u00a0€');
  });

  it('zeigt einen Gedankenstrich für fehlende Werte', () => {
    expect(formatEuro(null)).toBe('–');
    expect(formatEuro(undefined)).toBe('–');
  });

  it('nutzt das typografische Minus (U+2212) für negative Beträge', () => {
    expect(formatEuro(-1234.5, 2)).toBe('−1.234,50\u00a0€');
  });

  it('zeigt kein Minus für gerundete negative Winzigbeträge (kein „−0 €“)', () => {
    expect(formatEuro(-0.2)).toBe('0\u00a0€');
  });
});

describe('formatPercent', () => {
  it('formatiert Anteile als Prozent (0.094 -> 9,4 %)', () => {
    expect(formatPercent(0.094)).toBe('9,4 %');
  });

  it('rundet auf eine Nachkommastelle', () => {
    expect(formatPercent(0.2894)).toBe('28,9 %');
  });

  it('zeigt einen Gedankenstrich für fehlende Werte', () => {
    expect(formatPercent(null)).toBe('–');
  });
});

describe('formatPercentSigned', () => {
  it('setzt ein Plus für positive Abweichungen', () => {
    expect(formatPercentSigned(0.042)).toBe('+4,2 %');
  });

  it('formatiert negative Abweichungen mit typografischem Minus', () => {
    expect(formatPercentSigned(-0.068)).toBe('−6,8 %');
  });

  it('zeigt kein „−0,0 %“ für gerundete negative Winzigwerte', () => {
    expect(formatPercentSigned(-0.0004)).toBe('0,0 %');
  });

  it('zeigt einen Gedankenstrich für fehlende Werte', () => {
    expect(formatPercentSigned(null)).toBe('–');
  });
});

describe('formatPpChange', () => {
  it('formatiert Anteils-Differenzen als Prozentpunkte', () => {
    expect(formatPpChange(0.019)).toBe('+1,9 Pp.');
  });

  it('formatiert negative Änderungen mit typografischem Minus', () => {
    expect(formatPpChange(-0.005)).toBe('−0,5 Pp.');
  });

  it('zeigt kein „−0,0 Pp.“ für gerundete negative Winzigwerte', () => {
    expect(formatPpChange(-0.0001)).toBe('0,0 Pp.');
  });
});

describe('formatNumber', () => {
  it('formatiert Zahlen deutsch (Tausenderpunkt, Dezimalkomma)', () => {
    expect(formatNumber(293)).toBe('293');
    expect(formatNumber(1234.5, 1)).toBe('1.234,5');
  });

  it('nutzt das typografische Minus (U+2212) für negative Zahlen', () => {
    expect(formatNumber(-12.3, 1)).toBe('−12,3');
  });

  it('zeigt kein Minus für gerundete negative Winzigwerte (kein „−0“)', () => {
    expect(formatNumber(-0.4)).toBe('0');
  });
});

describe('formatDate', () => {
  it('formatiert ein ISO-Datum als 30.11.2026', () => {
    expect(formatDate('2026-11-30')).toBe('30.11.2026');
  });

  it('zeigt einen Gedankenstrich für fehlende Werte', () => {
    expect(formatDate(null)).toBe('–');
  });
});

describe('formatDateTime', () => {
  it('formatiert einen ISO-Zeitstempel mit Uhrzeit', () => {
    expect(formatDateTime('2026-12-09T14:32:00Z')).toBe('09.12.2026, 15:32');
  });
});

describe('formatMonthYear', () => {
  it('formatiert month_start als 08/2026 (Monatsspalten der QA-Tabellen)', () => {
    expect(formatMonthYear('2026-08-01')).toBe('08/2026');
  });

  it('zeigt einen Gedankenstrich für fehlende Werte', () => {
    expect(formatMonthYear(null)).toBe('–');
  });
});

describe('formatDateTimeVienna', () => {
  it('liest Werte ohne Zeitzone als UTC und zeigt Wiener Ortszeit', () => {
    expect(formatDateTimeVienna('2026-12-09T13:29:58')).toBe('09.12.2026, 14:29');
  });

  it('erkennt bestehende Zeitzonenangaben (Z oder Offset)', () => {
    expect(formatDateTimeVienna('2026-12-09T14:32:00Z')).toBe('09.12.2026, 15:32');
    expect(formatDateTimeVienna('2026-12-09T16:32:00+02:00')).toBe('09.12.2026, 15:32');
  });

  it('zeigt einen Gedankenstrich für fehlende Werte', () => {
    expect(formatDateTimeVienna(null)).toBe('–');
  });
});

describe('Monatslabels', () => {
  it('formatiert month_start als November 2026', () => {
    expect(formatMonthLabel('2026-11-01')).toBe('November 2026');
  });

  it('nutzt die Kurzform mit Jänner wie im Mockup (de-AT)', () => {
    expect(formatMonthShort('2026-01-01')).toBe('Jän');
  });

  it('ergänzt die Kurzform mit zweistelliger Jahreszahl', () => {
    expect(formatMonthShort('2025-12-01', true)).toBe('Dez 25');
  });
});
