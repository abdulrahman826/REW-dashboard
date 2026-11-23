import { DEFAULT_STATE, hasFilters, parseOrdersSearch, toApiQuery, toSearchParams } from './ordersQuery';

const parse = (qs: string, owner = true) => parseOrdersSearch(new URLSearchParams(qs), owner);

describe('orders list <-> query string', () => {
  it('an empty query string is the default state (newest first, 25 rows)', () => {
    expect(parse('')).toEqual(DEFAULT_STATE);
    expect(DEFAULT_STATE).toMatchObject({ sort: 'order_date', order: 'desc', limit: 25, offset: 0 });
  });

  it('reads every filter from the URL', () => {
    expect(
      parse(
        'q=Test+Customer+A&status=DUE&kind=cut&from=2026-10-01&to=2026-10-31&review=1&sort=amount&order=asc&limit=50&offset=50',
      ),
    ).toEqual({
      q: 'Test Customer A',
      status: 'DUE',
      kind: 'cut',
      from: '2026-10-01',
      to: '2026-10-31',
      review: true,
      sort: 'amount',
      order: 'asc',
      limit: 50,
      offset: 50,
    });
  });

  it('ignores junk values instead of sending them to the API', () => {
    expect(
      parse('status=BOGUS&kind=x&from=2026-13-40&to=soon&sort=profit&order=up&limit=7&offset=-3'),
    ).toEqual(DEFAULT_STATE);
    expect(parse('offset=abc')).toEqual(DEFAULT_STATE);
  });

  it('accepts a lower-case status', () => {
    expect(parse('status=paid').status).toBe('PAID');
  });

  it('only the owner can use the "rates to review" filter', () => {
    expect(parse('review=1', true).review).toBe(true);
    expect(parse('review=1', false).review).toBe(false);
    // the dashboard links with the API's own name for the filter
    expect(parse('rates_source=default', true).review).toBe(true);
    expect(parse('rates_source=default', false).review).toBe(false);
    expect(parse('rates_source=entered', true).review).toBe(false);
  });

  it('writes only what differs from the default, so the URL stays short', () => {
    expect(toSearchParams(DEFAULT_STATE).toString()).toBe('');
    expect(
      toSearchParams({ ...DEFAULT_STATE, status: 'PAID', q: 'a b', offset: 25, review: true }).toString(),
    ).toBe('q=a+b&status=PAID&review=1&offset=25');
  });

  it('round-trips through the URL', () => {
    const state = {
      ...DEFAULT_STATE,
      q: 'x',
      kind: 'extra_cutting' as const,
      from: '2026-01-01',
      to: '2026-01-31',
      sort: 'order_no' as const,
      order: 'asc' as const,
      limit: 100 as const,
    };
    expect(parse(toSearchParams(state).toString())).toEqual(state);
  });

  it('maps to API parameters: "to" is inclusive in the UI, `end` is exclusive in the API', () => {
    expect(
      toApiQuery({
        ...DEFAULT_STATE,
        from: '2026-10-01',
        to: '2026-10-31',
        status: 'DUE',
        review: true,
        q: ' abc ',
      }),
    ).toEqual({
      q: 'abc',
      status: 'DUE',
      start: '2026-10-01',
      end: '2026-11-01',
      kind: undefined,
      rates_source: 'default',
      sort: 'order_date',
      order: 'desc',
      limit: 25,
      offset: 0,
    });
    expect(toApiQuery({ ...DEFAULT_STATE, to: '2024-02-28' }).end).toBe('2024-02-29');
    expect(toApiQuery({ ...DEFAULT_STATE, to: '2026-12-31' }).end).toBe('2027-01-01');
  });

  it('knows when a filter (not sort or paging) is active', () => {
    expect(hasFilters(DEFAULT_STATE)).toBe(false);
    expect(hasFilters({ ...DEFAULT_STATE, sort: 'amount', limit: 100, offset: 25 })).toBe(false);
    expect(hasFilters({ ...DEFAULT_STATE, q: 'a' })).toBe(true);
    expect(hasFilters({ ...DEFAULT_STATE, review: true })).toBe(true);
  });
});
