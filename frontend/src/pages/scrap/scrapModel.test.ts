import {
  DEFAULT_QUERY,
  hasFilters,
  parseScrapSearch,
  toApiQuery,
  toSearchParams,
  validateScrapSale,
} from './scrapModel';

const ok = { date: '2026-10-22', weight: '12.5', amount: '400', buyer: ' Test Buyer ', note: '' };

describe('validateScrapSale', () => {
  it('accepts a valid sale and builds the request (trimmed text, empty -> null)', () => {
    expect(validateScrapSale(ok)).toEqual({
      errors: {},
      body: { sold_on: '2026-10-22', weight_kg: '12.5', amount_rupees: 400, buyer: 'Test Buyer', note: null },
    });
  });

  it('requires a weight above zero', () => {
    expect(validateScrapSale({ ...ok, weight: '' }).errors.weight).toMatch(/weight/i);
    expect(validateScrapSale({ ...ok, weight: '0' }).errors.weight).toMatch(/more than 0/);
    expect(validateScrapSale({ ...ok, weight: '1000001' }).errors.weight).toMatch(/at most/);
  });

  it('requires whole rupees of at least 1', () => {
    expect(validateScrapSale({ ...ok, amount: '' }).errors.amount).toMatch(/amount/i);
    expect(validateScrapSale({ ...ok, amount: '0' }).errors.amount).toMatch(/at least 1/);
    expect(validateScrapSale({ ...ok, amount: '10.5' }).errors.amount).toMatch(/whole/);
    expect(validateScrapSale({ ...ok, amount: '100000001' }).errors.amount).toMatch(/at most/);
  });

  it('checks the date and text lengths', () => {
    expect(validateScrapSale({ ...ok, date: '' }).errors.date).toBeDefined();
    expect(validateScrapSale({ ...ok, date: '2026-02-30' }).errors.date).toBeDefined();
    expect(validateScrapSale({ ...ok, buyer: 'x'.repeat(121) }).errors.buyer).toMatch(/120/);
    expect(validateScrapSale({ ...ok, note: 'x'.repeat(501) }).errors.note).toMatch(/500/);
    expect(validateScrapSale({ ...ok, date: '' }).body).toBeNull();
  });
});

describe('scrap list URL state', () => {
  it('defaults and ignores junk', () => {
    expect(parseScrapSearch(new URLSearchParams('from=x&limit=7&offset=-1&voided=2'))).toEqual(DEFAULT_QUERY);
    expect(toSearchParams(DEFAULT_QUERY).toString()).toBe('');
  });

  it('maps filters to the API query (to is inclusive here, end exclusive there)', () => {
    const s = parseScrapSearch(
      new URLSearchParams('from=2026-10-01&to=2026-10-31&voided=1&limit=50&offset=50'),
    );
    expect(toApiQuery(s)).toEqual({
      start: '2026-10-01',
      end: '2026-11-01',
      include_voided: true,
      limit: 50,
      offset: 50,
    });
    expect(hasFilters(s)).toBe(true);
    expect(hasFilters(DEFAULT_QUERY)).toBe(false);
    expect(toSearchParams(s).toString()).toBe('from=2026-10-01&to=2026-10-31&voided=1&limit=50&offset=50');
  });
});
