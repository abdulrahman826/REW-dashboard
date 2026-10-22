import {
  formatDate,
  formatDateTime,
  formatKg,
  formatRupees,
  formatRupeesWhole,
  parseDecimalInput,
} from './format';

describe('formatRupees', () => {
  it('formats whole rupees with en-IN grouping and no decimals', () => {
    expect(formatRupees(0)).toBe('₹0');
    expect(formatRupees(999)).toBe('₹999');
    expect(formatRupees(1234)).toBe('₹1,234');
    expect(formatRupees(123456)).toBe('₹1,23,456');
    expect(formatRupees(12345678)).toBe('₹1,23,45,678');
  });
  it('treats integer paise as paise and shows 2 decimals only when paise exist', () => {
    expect(formatRupees(0, 'paise')).toBe('₹0');
    expect(formatRupees(123400, 'paise')).toBe('₹1,234');
    expect(formatRupees(123450, 'paise')).toBe('₹1,234.50');
    expect(formatRupees(5, 'paise')).toBe('₹0.05');
    expect(formatRupees(123456789, 'paise')).toBe('₹12,34,567.89');
    expect(formatRupees(10000000000, 'paise')).toBe('₹10,00,00,000');
  });
  it('handles negative amounts', () => {
    expect(formatRupees(-1500)).toBe('-₹1,500');
    expect(formatRupees(-150, 'paise')).toBe('-₹1.50');
    expect(formatRupees(-100000, 'paise')).toBe('-₹1,000');
  });
  it('shows paise of a rupee value when it has a fraction', () => {
    expect(formatRupees(12.5)).toBe('₹12.50');
  });
});

describe('formatKg', () => {
  it('uses 3 decimals and grouping', () => {
    expect(formatKg(0)).toBe('0.000 kg');
    expect(formatKg(12.5)).toBe('12.500 kg');
    expect(formatKg(1234.5678)).toBe('1,234.568 kg');
    expect(formatKg(-0.25)).toBe('-0.250 kg');
    expect(formatKg(7, false)).toBe('7.000');
  });
});

describe('formatDate', () => {
  it('formats YYYY-MM-DD as DD-MMM-YYYY without timezone shifts', () => {
    expect(formatDate('2026-01-01')).toBe('01-Jan-2026');
    expect(formatDate('2026-12-31')).toBe('31-Dec-2026');
    expect(formatDate('2024-02-29')).toBe('29-Feb-2024');
  });
  it('returns unparseable input unchanged', () => {
    expect(formatDate('not a date')).toBe('not a date');
    expect(formatDate('2026-13-01')).toBe('2026-13-01');
  });
});

describe('formatDateTime', () => {
  it('formats an ISO timestamp in local time', () => {
    const local = new Date(2026, 9, 21, 14, 5);
    expect(formatDateTime(local.toISOString())).toBe('21-Oct-2026 14:05');
  });
  it('returns junk unchanged', () => {
    expect(formatDateTime('nope')).toBe('nope');
  });
});

describe('parseDecimalInput', () => {
  it('accepts plain, grouped and Indian-grouped numbers', () => {
    expect(parseDecimalInput('12')).toBe('12');
    expect(parseDecimalInput('1,234.5')).toBe('1234.5');
    expect(parseDecimalInput('12,34,567')).toBe('1234567');
    expect(parseDecimalInput('  7.25 ')).toBe('7.25');
  });
  it('normalises shapes', () => {
    expect(parseDecimalInput('.5')).toBe('0.5');
    expect(parseDecimalInput('5.')).toBe('5');
    expect(parseDecimalInput('007')).toBe('7');
    expect(parseDecimalInput('0')).toBe('0');
  });
  it('rejects junk', () => {
    for (const bad of [
      '',
      '  ',
      'abc',
      '1e3',
      '1,2,3',
      '1..2',
      '1.2.3',
      '--1',
      '12abc',
      ',',
      '.',
      '1,23',
      '₹5',
    ]) {
      expect(parseDecimalInput(bad), bad).toBeNull();
    }
  });
  it('rejects negatives unless allowed', () => {
    expect(parseDecimalInput('-5')).toBeNull();
    expect(parseDecimalInput('-5.5', { allowNegative: true })).toBe('-5.5');
    expect(parseDecimalInput('-0', { allowNegative: true })).toBe('0');
  });
  it('limits decimal places when asked', () => {
    expect(parseDecimalInput('5.5', { decimals: 0 })).toBeNull();
    expect(parseDecimalInput('5', { decimals: 0 })).toBe('5');
    expect(parseDecimalInput('5.123', { decimals: 2 })).toBeNull();
    expect(parseDecimalInput('5.12', { decimals: 2 })).toBe('5.12');
  });
  it('keeps very large values exact (no float round trip)', () => {
    expect(parseDecimalInput('123456789012345678901234567890.123456789')).toBe(
      '123456789012345678901234567890.123456789',
    );
  });
});

describe('formatRupeesWhole', () => {
  it('rounds half up to whole rupees, from exact decimal strings', () => {
    expect(formatRupeesWhole('3519.53876736')).toBe('₹3,520');
    expect(formatRupeesWhole('2.5')).toBe('₹3');
    expect(formatRupeesWhole('2.49999')).toBe('₹2');
    expect(formatRupeesWhole('1000.4999999999999999')).toBe('₹1,000');
    expect(formatRupeesWhole('1234')).toBe('₹1,234');
    expect(formatRupeesWhole('0.4')).toBe('₹0');
    expect(formatRupeesWhole('12345678.5')).toBe('₹1,23,45,679');
    expect(formatRupeesWhole(3519.5)).toBe('₹3,520');
  });
});
