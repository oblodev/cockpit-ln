import { describe, expect, it } from 'vitest';
import { MARKETPLACES, marketplaceLabel } from './marketplaces';

describe('MARKETPLACES', () => {
  it('enthält die drei Marktplätze mit deutschen Namen', () => {
    expect(MARKETPLACES).toEqual([
      { code: 'AMAZON', label: 'Amazon' },
      { code: 'OTTO', label: 'Otto' },
      { code: 'BOL', label: 'bol.com' },
    ]);
  });
});

describe('marketplaceLabel', () => {
  it('übersetzt die Marktplatz-Codes in Klartext', () => {
    expect(marketplaceLabel('AMAZON')).toBe('Amazon');
    expect(marketplaceLabel('OTTO')).toBe('Otto');
    expect(marketplaceLabel('BOL')).toBe('bol.com');
  });

  it('lässt unbekannte Codes unverändert', () => {
    expect(marketplaceLabel('EBAY')).toBe('EBAY');
  });
});
