// Bit-Flags robust lesen: je nach Export kommen sie als true/false (Datenvertrag)
// oder als 1/0 an. asFlag normalisiert beides; null/undefined bleibt null.

export function asFlag(value: boolean | number | null | undefined): boolean | null {
  if (value === null || value === undefined) return null;
  if (value === true || value === 1) return true;
  if (value === false || value === 0) return false;
  return null;
}
