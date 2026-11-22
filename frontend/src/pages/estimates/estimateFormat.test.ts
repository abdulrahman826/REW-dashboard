import { describe, expect, it } from 'vitest';
import { estimate } from '../../test/fixtures';
import { sizeLine, sizeText } from './estimateFormat';

describe('estimate size text (D-23)', () => {
  it('reads Height first, labelled, from the new inputs', () => {
    expect(sizeText(estimate())).toBe('H 9 × W 88 in');
    expect(sizeLine(estimate())).toBe('H 9 × W 88 in, 3 mm × 2');
  });

  it('an estimate saved before the change keeps its stored sizes and says they must be checked', () => {
    const inputs: Record<string, string | undefined> = { ...estimate().inputs, side_a_in: '12', side_b_in: '48' };
    for (const key of ['height_in', 'width_in', 'dim_v']) delete inputs[key];
    const text = sizeText(estimate({ inputs: inputs as ReturnType<typeof estimate>['inputs'] }));
    expect(text).toContain('Side A 12 × Side B 48 in');
    expect(text).toMatch(/check the sizes before ordering/);
    expect(text).not.toMatch(/^H /);
  });
});
