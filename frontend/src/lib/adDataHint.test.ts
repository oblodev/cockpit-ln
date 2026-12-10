import { describe, expect, it } from 'vitest';
import {
  adDataSentence,
  adsAdHint,
  incompleteAdMarketplaces,
  joinGerman,
  marginAdHint,
  overviewAdHint,
  type AdDataFlags,
} from './adDataHint';
import adTacosSnapshot from '../../public/data/rpt.v_ad_tacos.json';

const complete = (code: string): AdDataFlags => ({
  marketplace_code: code,
  ad_data_complete: true,
  ad_data_until: '2026-11-30',
});
const incomplete = (code: string, until: string): AdDataFlags => ({
  marketplace_code: code,
  ad_data_complete: false,
  ad_data_until: until,
});

const onlyBol = [complete('AMAZON'), complete('OTTO'), incomplete('BOL', '2026-11-27')];
const bolAndOtto = [complete('AMAZON'), incomplete('BOL', '2026-11-27'), incomplete('OTTO', '2026-11-28')];
const allComplete = [complete('AMAZON'), complete('OTTO'), complete('BOL')];

describe('incompleteAdMarketplaces', () => {
  it('listet nur die Marktplätze mit ad_data_complete = false, in fester Reihenfolge', () => {
    expect(incompleteAdMarketplaces(bolAndOtto)).toEqual([
      { code: 'OTTO', label: 'Otto', until: '2026-11-28' },
      { code: 'BOL', label: 'bol.com', until: '2026-11-27' },
    ]);
  });

  it('nimmt bei mehreren Zeilen eines Marktplatzes den frühesten Tag und versteht 0/1-Flags', () => {
    const rows: AdDataFlags[] = [
      { marketplace_code: 'BOL', ad_data_complete: 0, ad_data_until: '2026-11-27' },
      { marketplace_code: 'BOL', ad_data_complete: 0, ad_data_until: '2026-11-25' },
      { marketplace_code: 'AMAZON', ad_data_complete: 1, ad_data_until: '2026-11-30' },
    ];
    expect(incompleteAdMarketplaces(rows)).toEqual([{ code: 'BOL', label: 'bol.com', until: '2026-11-25' }]);
  });

  it('ist leer, wenn alle Werbedaten vollständig sind', () => {
    expect(incompleteAdMarketplaces(allComplete)).toEqual([]);
    expect(incompleteAdMarketplaces([])).toEqual([]);
  });
});

describe('adDataSentence', () => {
  it('ein Marktplatz: nennt ihn mit Datum', () => {
    expect(adDataSentence(incompleteAdMarketplaces(onlyBol))).toBe(
      'Werbedaten von bol.com reichen nur bis 27.11.2026.',
    );
  });

  it('mehrere Marktplätze: jeder mit seinem Datum', () => {
    expect(adDataSentence(incompleteAdMarketplaces(bolAndOtto))).toBe(
      'Werbedaten von Otto (bis 28.11.2026) und bol.com (bis 27.11.2026) sind unvollständig.',
    );
  });

  it('kein Marktplatz: kein Satz', () => {
    expect(adDataSentence([])).toBeNull();
  });
});

describe('Hinweise der Seiten', () => {
  it('Überblick: Werbekosten und TACoS zu niedrig, DB zu hoch', () => {
    expect(overviewAdHint(onlyBol)).toBe(
      'Werbedaten von bol.com reichen nur bis 27.11.2026. Werbekosten und TACoS (*) des Monats ' +
        'sind dadurch zu niedrig, der Deckungsbeitrag entsprechend zu hoch. Es wird nichts hochgerechnet.',
    );
    expect(overviewAdHint(allComplete)).toBeNull();
  });

  it('Werbung: Werbekosten und TACoS des Marktplatzes zu niedrig, ACoS ausdrücklich nicht verzerrt', () => {
    const hint = adsAdHint(onlyBol)!;
    expect(hint).toContain('Werbedaten von bol.com reichen nur bis 27.11.2026.');
    expect(hint).toContain('Werbekosten und TACoS von bol.com sind dadurch zu niedrig.');
    expect(hint).toContain('Der ACoS ist nicht systematisch verzerrt');
    expect(hint).toContain('beruht für bol.com aber nur auf Daten bis 27.11.2026.');
    expect(hint).not.toMatch(/ACoS[^.]*zu niedrig/);
    expect(adsAdHint(bolAndOtto)).toContain('Werbekosten und TACoS von Otto und bol.com sind dadurch zu niedrig.');
    expect(adsAdHint(allComplete)).toBeNull();
  });

  it('Deckungsbeitrag: nennt den Marktplatz; gefiltert auf Amazon/Otto kein Hinweis', () => {
    expect(marginAdHint(onlyBol)).toBe(
      'Werbedaten von bol.com reichen nur bis 27.11.2026. Die Werbekosten von bol.com sind dadurch ' +
        'zu niedrig, der Deckungsbeitrag entsprechend zu hoch.',
    );
    expect(marginAdHint(onlyBol.filter((row) => row.marketplace_code !== 'BOL'))).toBeNull();
  });
});

describe('joinGerman', () => {
  it('verbindet wie im Deutschen', () => {
    expect(joinGerman(['A'])).toBe('A');
    expect(joinGerman(['A', 'B'])).toBe('A und B');
    expect(joinGerman(['A', 'B', 'C'])).toBe('A, B und C');
  });
});

describe('Snapshot', () => {
  it('im November ist nur bol.com unvollständig (Amazon und Otto bis 30.11.)', () => {
    const november = adTacosSnapshot.rows.filter((row) => row.month_start === '2026-11-01');
    expect(incompleteAdMarketplaces(november)).toEqual([
      { code: 'BOL', label: 'bol.com', until: '2026-11-27' },
    ]);
  });
});
