import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(__dirname, 'tokens.css'), 'utf8');
const token = (name: string): string => {
  const m = new RegExp(`--${name}: *(#[0-9a-fA-F]{6})`).exec(css);
  if (!m?.[1]) throw new Error(`token --${name} not found`);
  return m[1];
};

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(fg: string, bg: string): number {
  const [hi, lo] = [luminance(fg), luminance(bg)].sort((a, b) => b - a) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground, background, where it is used]; colours that are not tokens are literals from base.css
const PAIRS: [string, string, string][] = [
  [token('ink'), token('bg'), 'body text'],
  [token('ink'), token('surface'), 'cards, tables, inputs'],
  [token('muted'), token('bg'), 'muted text on the page'],
  [token('muted'), token('surface'), 'muted text on cards and hints'],
  [token('muted'), '#eef0ec', 'muted on the table header'],
  [token('ink'), '#eef0ec', 'table header'],
  [token('accent'), token('bg'), 'links on the page'],
  [token('accent'), token('surface'), 'links, tab labels, brand'],
  [token('accent-contrast'), token('accent'), 'primary button, active nav'],
  [token('accent-contrast'), token('accent-hover'), 'primary button hover'],
  [token('ok'), token('ok-bg'), 'PAID badge, success toast'],
  [token('warn'), token('warn-bg'), 'DUE / DEFAULT RATES badge, warning banner'],
  [token('danger'), token('danger-bg'), 'danger badge, error banner'],
  [token('danger'), token('surface'), 'field errors, negative numbers'],
  [token('danger'), token('bg'), 'negative numbers on the page'],
  ['#ffffff', token('danger'), 'danger button'],
  ['#ffffff', '#861e15', 'danger button hover'],
  [token('accent-hover'), '#dcecf2', 'info badge and banner'],
  [token('ink'), '#e9ece8', 'neutral badge'],
  [token('ink'), '#dcecf2', 'picker option hover'],
  [token('ink'), '#f4f8f9', 'clickable row hover'],
];

describe('design token contrast (WCAG AA, 4.5:1 for text)', () => {
  it.each(PAIRS)('%s on %s (%s)', (fg, bg) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(4.5);
  });

  it('computes known values', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 0);
    expect(contrast('#777777', '#ffffff')).toBeLessThan(4.5);
  });
});
