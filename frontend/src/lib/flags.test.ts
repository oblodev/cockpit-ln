import { describe, expect, it } from 'vitest';
import { asFlag } from './flags';

describe('asFlag', () => {
  it('erkennt true/false', () => {
    expect(asFlag(true)).toBe(true);
    expect(asFlag(false)).toBe(false);
  });

  it('erkennt 1/0 (Form im Snapshot, solange der Export noch nicht castet)', () => {
    expect(asFlag(1)).toBe(true);
    expect(asFlag(0)).toBe(false);
  });

  it('lässt null/undefined null', () => {
    expect(asFlag(null)).toBeNull();
    expect(asFlag(undefined)).toBeNull();
  });
});
