// Marktplätze des Demo-Shops: Anzeigereihenfolge und deutsche Namen.
// Eine gemeinsame Zuordnung für alle Seiten und Helfer statt doppelter Kopien.

export const MARKETPLACES: { code: string; label: string }[] = [
  { code: 'AMAZON', label: 'Amazon' },
  { code: 'OTTO', label: 'Otto' },
  { code: 'BOL', label: 'bol.com' },
];

/** Deutscher Anzeigename je Marktplatz-Code; unbekannte Codes bleiben unverändert. */
export function marketplaceLabel(code: string): string {
  return MARKETPLACES.find((mp) => mp.code === code)?.label ?? code;
}
