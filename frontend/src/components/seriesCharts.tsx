import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { Granularity, ReportSeriesRow } from '../api/types';
import { addDaysISO } from '../lib/dates';
import { formatDate, formatRupees } from '../lib/format';

/** One chart point per API series row. Values are passed through untouched (paise for bars, rupees for profit). */
export interface ChartPoint {
  /** short axis label */
  label: string;
  /** full period, for tables and tooltips */
  range: string;
  billed_paise: number;
  collected_paise: number;
  profit: number;
}

export function periodLabel(row: ReportSeriesRow, granularity: Granularity): string {
  const first = formatDate(row.period_start);
  return granularity === 'month' ? first.slice(3) : first.slice(0, 6);
}

/** `period_end` is exclusive, so the last day of a period is the day before it. */
export function periodRange(row: ReportSeriesRow): string {
  const last = addDaysISO(row.period_end, -1);
  return last > row.period_start
    ? `${formatDate(row.period_start)} to ${formatDate(last)}`
    : formatDate(row.period_start);
}

export function chartPoints(rows: ReportSeriesRow[], granularity: Granularity): ChartPoint[] {
  return rows.map((r) => ({
    label: periodLabel(r, granularity),
    range: periodRange(r),
    billed_paise: r.billed_paise,
    collected_paise: r.collected_paise,
    profit: r.profit,
  }));
}

const paise = (v: unknown) => formatRupees(Number(v), 'paise');
const rupees = (v: unknown) => formatRupees(Number(v));
// jsdom has no layout, so the chart gets a size to draw into until the real one is measured
const INITIAL = { width: 640, height: 280 };

export function BilledCollectedChart({ points }: { points: ChartPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={280} initialDimension={INITIAL}>
      <BarChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tick={{ fontSize: 12 }} />
        <YAxis tickFormatter={paise} width={84} tick={{ fontSize: 12 }} />
        <Tooltip formatter={paise} labelFormatter={(_l, items) => items[0]?.payload?.range ?? ''} />
        <Legend />
        <Bar dataKey="billed_paise" name="Billed" fill="var(--accent)" isAnimationActive={false} />
        <Bar dataKey="collected_paise" name="Collected" fill="var(--ok)" isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function ProfitChart({ points }: { points: ChartPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={240} initialDimension={INITIAL}>
      <LineChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tick={{ fontSize: 12 }} />
        <YAxis tickFormatter={rupees} width={84} tick={{ fontSize: 12 }} />
        <Tooltip formatter={rupees} labelFormatter={(_l, items) => items[0]?.payload?.range ?? ''} />
        <Line
          type="monotone"
          dataKey="profit"
          name="Profit"
          stroke="var(--accent)"
          strokeWidth={2}
          dot={{ r: 3 }}
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
