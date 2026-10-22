import { parseReportSearch, printHref, reportRange, toSearchParams } from './reportPeriod';

const today = '2026-10-22'; // a Thursday
const parse = (qs: string) => parseReportSearch(new URLSearchParams(qs), today);

describe('report period (URL state)', () => {
  it('defaults to the daily report of today', () => {
    const s = parse('');
    expect(s.tab).toBe('daily');
    expect(reportRange(s)).toEqual({ start: '2026-10-22', end: '2026-10-23', granularity: 'day' });
    expect(toSearchParams(s, today).toString()).toBe('');
  });

  it('daily: a chosen date is a one-day half-open range', () => {
    expect(reportRange(parse('tab=daily&date=2026-10-31'))).toEqual({
      start: '2026-10-31',
      end: '2026-11-01',
      granularity: 'day',
    });
  });

  it('weekly: seven days from the chosen start (Monday of this week by default), shown per day', () => {
    expect(reportRange(parse('tab=weekly'))).toEqual({
      start: '2026-10-19',
      end: '2026-10-26',
      granularity: 'day',
    });
    expect(reportRange(parse('tab=weekly&week=2026-10-12'))?.end).toBe('2026-10-19');
  });

  it('monthly: the calendar month, shown per week', () => {
    expect(reportRange(parse('tab=monthly&month=2026-12'))).toEqual({
      start: '2026-12-01',
      end: '2027-01-01',
      granularity: 'week',
    });
    expect(reportRange(parse('tab=monthly'))?.start).toBe('2026-10-01');
  });

  it('custom: the To date is inclusive, the API end exclusive; granularity is chosen', () => {
    expect(reportRange(parse('tab=custom&from=2026-10-01&to=2026-10-31&gran=month'))).toEqual({
      start: '2026-10-01',
      end: '2026-11-01',
      granularity: 'month',
    });
    expect(reportRange(parse('tab=custom'))?.granularity).toBe('day');
  });

  it('custom: a reversed range has no API range', () => {
    expect(reportRange(parse('tab=custom&from=2026-10-20&to=2026-10-10'))).toBeNull();
  });

  it('ignores junk and keeps only the active tab in the URL', () => {
    const s = parse('tab=bogus&date=2026-02-30&month=2026-13&gran=year');
    expect(s.tab).toBe('daily');
    expect(s.date).toBe(today);
    expect(s.month).toBe('2026-10');
    expect(s.gran).toBe('day');
    const custom = parse('tab=custom&from=2026-09-01&to=2026-10-05&gran=week&date=2026-10-02');
    expect(toSearchParams(custom, today).toString()).toBe('tab=custom&from=2026-09-01&to=2026-10-05&gran=week');
  });

  it('builds the print route with the API range', () => {
    expect(printHref({ start: '2026-10-01', end: '2026-11-01', granularity: 'week' })).toBe(
      '/print/report?start=2026-10-01&end=2026-11-01&granularity=week',
    );
  });
});
