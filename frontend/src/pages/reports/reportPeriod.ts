import type { Granularity } from '../../api/types';
import { addDaysISO, isISODate, isMonth, mondayOf, monthRange, todayISO } from '../../lib/dates';

/** What the Reports screen shows is a function of this state, and the state lives in the URL. */
export type ReportTab = 'daily' | 'weekly' | 'monthly' | 'custom';
const TABS: ReportTab[] = ['daily', 'weekly', 'monthly', 'custom'];
const GRANULARITIES: Granularity[] = ['day', 'week', 'month'];

export interface ReportState {
  tab: ReportTab;
  /** daily: the day */
  date: string;
  /** weekly: first day of the seven */
  week: string;
  /** monthly: 'YYYY-MM' */
  month: string;
  /** custom: first day, inclusive */
  from: string;
  /** custom: last day, inclusive */
  to: string;
  gran: Granularity;
}

/** The API query of a report: `start <= date < end`. */
export interface ReportRange {
  start: string;
  end: string;
  granularity: Granularity;
}

export function parseReportSearch(sp: URLSearchParams, today: string = todayISO()): ReportState {
  const get = (k: string) => sp.get(k) ?? '';
  const tab = TABS.find((t) => t === get('tab')) ?? 'daily';
  return {
    tab,
    date: isISODate(get('date')) ? get('date') : today,
    week: isISODate(get('week')) ? get('week') : mondayOf(today),
    month: isMonth(get('month')) ? get('month') : today.slice(0, 7),
    from: isISODate(get('from')) ? get('from') : `${today.slice(0, 7)}-01`,
    to: isISODate(get('to')) ? get('to') : today,
    gran: GRANULARITIES.find((g) => g === get('gran')) ?? 'day',
  };
}

/** Only the active tab's values are written; a plain "today" report has a plain URL. */
export function toSearchParams(state: ReportState, today: string = todayISO()): URLSearchParams {
  const d = parseReportSearch(new URLSearchParams(), today);
  const sp = new URLSearchParams();
  if (state.tab !== 'daily') sp.set('tab', state.tab);
  if (state.tab === 'daily' && state.date !== d.date) sp.set('date', state.date);
  if (state.tab === 'weekly' && state.week !== d.week) sp.set('week', state.week);
  if (state.tab === 'monthly' && state.month !== d.month) sp.set('month', state.month);
  if (state.tab === 'custom') {
    if (state.from !== d.from) sp.set('from', state.from);
    if (state.to !== d.to) sp.set('to', state.to);
    if (state.gran !== d.gran) sp.set('gran', state.gran);
  }
  return sp;
}

/** The API range of the active tab, or null when the custom range is reversed. */
export function reportRange(state: ReportState): ReportRange | null {
  switch (state.tab) {
    case 'daily':
      return { start: state.date, end: addDaysISO(state.date, 1), granularity: 'day' };
    case 'weekly':
      return { start: state.week, end: addDaysISO(state.week, 7), granularity: 'day' };
    case 'monthly':
      return { ...monthRange(state.month), granularity: 'week' };
    case 'custom':
      return state.from > state.to
        ? null
        : { start: state.from, end: addDaysISO(state.to, 1), granularity: state.gran };
  }
}

export function printHref(range: ReportRange): string {
  const sp = new URLSearchParams({ start: range.start, end: range.end, granularity: range.granularity });
  return `/print/report?${sp.toString()}`;
}
