import { useQuery } from '@tanstack/react-query';
import { addDaysISO } from '../../lib/dates';
import { api } from '../client';
import type { Granularity, IsoDate, ReportDaily, ReportSeriesRow, ReportSummary } from '../types';

/** All report endpoints are owner only. The range is `start <= date < end`. */
export function useReportSummary(start: IsoDate, end: IsoDate, enabled = true) {
  return useQuery({
    queryKey: ['reports', 'summary', start, end],
    queryFn: () => api.get<ReportSummary>('/reports/summary', { start, end }),
    enabled,
  });
}

export function useReportSeries(granularity: Granularity, start: IsoDate, end: IsoDate, enabled = true) {
  return useQuery({
    queryKey: ['reports', 'series', granularity, start, end],
    queryFn: () => api.get<ReportSeriesRow[]>('/reports/series', { granularity, start, end }),
    enabled,
  });
}

/** One day: its summary plus that day's orders, payments and scrap sales. */
export function useReportDaily(date: IsoDate, enabled = true) {
  return useQuery({
    queryKey: ['reports', 'daily', date],
    queryFn: () => api.get<ReportDaily>('/reports/daily', { date }),
    enabled,
  });
}

/**
 * What one report needs. A one-day range is a "daily" report (its summary plus that day's orders, payments and
 * scrap sales); anything longer is the summary plus the series. The screen and the print page both use this, so
 * they show the same API answers.
 */
export function useReport(range: { start: IsoDate; end: IsoDate; granularity: Granularity } | null) {
  const single = range !== null && range.end === addDaysISO(range.start, 1);
  const multi = range !== null && !single;
  const daily = useReportDaily(range?.start ?? '', single);
  const summary = useReportSummary(range?.start ?? '', range?.end ?? '', multi);
  const series = useReportSeries(range?.granularity ?? 'day', range?.start ?? '', range?.end ?? '', multi);
  return { single, daily, summary, series };
}
