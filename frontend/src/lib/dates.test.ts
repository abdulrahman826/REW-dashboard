import { addDaysISO, isMonth, mondayOf, monthRange } from './dates';

describe('report period helpers', () => {
  it('finds the Monday on or before a date', () => {
    expect(mondayOf('2026-10-22')).toBe('2026-10-19'); // Thursday
    expect(mondayOf('2026-10-19')).toBe('2026-10-19'); // Monday
    expect(mondayOf('2026-10-25')).toBe('2026-10-19'); // Sunday
    expect(mondayOf('2026-01-01')).toBe('2025-12-29'); // across a year
  });
  it('turns a month into the half-open API range, also in December and February', () => {
    expect(monthRange('2026-10')).toEqual({ start: '2026-10-01', end: '2026-11-01' });
    expect(monthRange('2026-12')).toEqual({ start: '2026-12-01', end: '2027-01-01' });
    expect(addDaysISO(monthRange('2028-02').end, -1)).toBe('2028-02-29');
  });
  it('validates months', () => {
    expect(isMonth('2026-10')).toBe(true);
    expect(isMonth('2026-13')).toBe(false);
    expect(isMonth('2026-1')).toBe(false);
  });
});
