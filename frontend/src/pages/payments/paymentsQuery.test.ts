import {
  DEFAULT_STATE,
  hasHistoryFilters,
  parsePaymentsSearch,
  toApiQuery,
  toSearchParams,
} from './paymentsQuery';

const parse = (qs: string) => parsePaymentsSearch(new URLSearchParams(qs));

describe('payments page URL state', () => {
  it('defaults to the Dues tab with a plain URL', () => {
    expect(parse('')).toEqual(DEFAULT_STATE);
    expect(toSearchParams(DEFAULT_STATE).toString()).toBe('');
  });

  it('reads the History tab with its filters', () => {
    expect(parse('tab=history&customer=7&from=2026-10-01&to=2026-10-31&voided=1&limit=50&offset=50')).toEqual(
      {
        tab: 'history',
        customer: 7,
        from: '2026-10-01',
        to: '2026-10-31',
        voided: true,
        limit: 50,
        offset: 50,
      },
    );
  });

  it('ignores junk', () => {
    const s = parse('tab=other&customer=abc&from=2026-13-01&to=x&voided=yes&limit=7&offset=-3');
    expect(s).toEqual(DEFAULT_STATE);
    expect(parse('tab=history&customer=0').customer).toBeNull();
    expect(parse('tab=history&customer=1.5').customer).toBeNull();
  });

  it('round trips, writing only what differs from the default and dropping filters off the Dues tab', () => {
    const history = parse(
      'tab=history&customer=7&voided=1&limit=100&offset=100&from=2026-10-01&to=2026-10-31',
    );
    expect(parse(toSearchParams(history).toString())).toEqual(history);
    expect(toSearchParams({ ...DEFAULT_STATE, tab: 'history' }).toString()).toBe('tab=history');
    // the dues tab has paging only
    expect(toSearchParams({ ...history, tab: 'dues' }).toString()).toBe('limit=100&offset=100');
  });

  it('maps the history filters to API parameters; the inclusive "to" date becomes an exclusive end', () => {
    expect(toApiQuery({ ...DEFAULT_STATE, tab: 'history' })).toEqual({
      customer_id: undefined,
      start: undefined,
      end: undefined,
      include_voided: undefined,
      limit: 25,
      offset: 0,
    });
    expect(
      toApiQuery({
        ...DEFAULT_STATE,
        tab: 'history',
        customer: 7,
        from: '2026-10-01',
        to: '2026-10-31',
        voided: true,
      }),
    ).toMatchObject({ customer_id: 7, start: '2026-10-01', end: '2026-11-01', include_voided: true });
  });

  it('tells filters from paging', () => {
    expect(hasHistoryFilters({ ...DEFAULT_STATE, tab: 'history', offset: 25 })).toBe(false);
    expect(hasHistoryFilters({ ...DEFAULT_STATE, tab: 'history', voided: true })).toBe(true);
    expect(hasHistoryFilters({ ...DEFAULT_STATE, tab: 'history', customer: 3 })).toBe(true);
  });
});
