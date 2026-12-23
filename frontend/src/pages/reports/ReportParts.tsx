import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type {
  Granularity,
  JobOut,
  PaymentOut,
  ReportDaily,
  ReportSeriesRow,
  ReportSummary,
  ScrapSaleOut,
} from '../../api/types';
import { Badge } from '../../components/Badge';
import { Money } from '../../components/Money';
import { periodRange } from '../../components/seriesCharts';
import { formatDate, formatKg } from '../../lib/format';
import { statusChip } from '../orders/lifecycle';

export const ROUNDING_FOOTER = 'Amounts are rounded to whole rupees (half-up, provisional)';

export interface FigureRow {
  key: string;
  label: string;
  value: ReactNode;
  /** what the figure means, in a few words */
  note: string;
  /** a figure that is NOT part of profit (D-1) */
  notCounted?: boolean;
}

/**
 * The summary figures in the order they are shown, for the screen (tiles) and the print page (table) alike, so
 * both draw from this one list. Every value is exactly what `/reports/summary` returned, only formatted.
 */
export function summaryFigures(s: ReportSummary): FigureRow[] {
  return [
    { key: 'orders', label: 'Orders', value: s.orders, note: 'Live orders dated in the period' },
    {
      key: 'billed',
      label: 'Billed',
      value: <Money paise={s.billed_paise} />,
      note: 'Order amounts by order date',
    },
    {
      key: 'collected',
      label: 'Collected',
      value: <Money paise={s.collected_paise} />,
      note: 'Payments received in the period, by payment date',
    },
    {
      key: 'outstanding',
      label: 'Outstanding now',
      value: <Money paise={s.outstanding_now_paise} />,
      note: 'What customers still owe today, all periods',
    },
    {
      key: 'credit',
      label: 'Customer credit now',
      value: <Money paise={s.credit_now_paise} />,
      note: 'Customer money held, not subtracted from outstanding',
    },
    {
      key: 'margin',
      label: 'Margin on billed orders',
      value: <Money rupees={s.margin} />,
      note: 'Billed amount minus sheet cost, scrap not included',
    },
    {
      key: 'scrap-sold',
      label: 'Scrap sold (realized)',
      value: <Money paise={s.scrap_sold.amount_paise} />,
      note: `${formatKg(s.scrap_sold.weight_kg)} actually sold in the period`,
    },
    {
      key: 'profit',
      label: 'Profit',
      value: <Money rupees={s.profit} />,
      note: 'Margin on billed orders plus scrap sold in the period',
    },
    {
      key: 'unsold',
      label: 'Estimated unsold scrap',
      value: <Money rupees={s.est_unsold_scrap_value} />,
      note: `Estimate for ${formatKg(s.est_scrap_weight_kg)}. NOT counted in profit.`,
      notCounted: true,
    },
    {
      key: 'on-hand',
      label: 'Scrap on hand',
      value: formatKg(s.scrap_on_hand_kg),
      note: 'Made minus sold, all periods',
    },
  ];
}

/** Print layout of the summary: one row per figure. */
export function SummaryTable({ summary }: { summary: ReportSummary }) {
  return (
    <table className="quote-table report-summary" aria-label="Summary" tabIndex={0}>
      <thead>
        <tr>
          <th scope="col">Figure</th>
          <th scope="col" className="num">
            Amount
          </th>
          <th scope="col">Meaning</th>
        </tr>
      </thead>
      <tbody>
        {summaryFigures(summary).map((f) => (
          <tr key={f.key}>
            <th scope="row">{f.label}</th>
            <td className="num">{f.value}</td>
            <td>{f.note}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Orders, billed, collected, margin, scrap sold and profit for each period of the series. */
export function SeriesTable({
  rows,
  granularity,
  className = 'table',
}: {
  rows: ReportSeriesRow[];
  granularity: Granularity;
  className?: string;
}) {
  const unit = { day: 'Day', week: 'Week', month: 'Month' }[granularity];
  return (
    <table
      className={className}
      aria-label={`Report by ${granularity}`}
      tabIndex={className?.includes('quote-table') ? 0 : undefined}
    >
      <thead>
        <tr>
          <th scope="col">{unit}</th>
          <th scope="col" className="num">
            Orders
          </th>
          <th scope="col" className="num">
            Billed
          </th>
          <th scope="col" className="num">
            Collected
          </th>
          <th scope="col" className="num">
            Margin
          </th>
          <th scope="col" className="num">
            Scrap sold
          </th>
          <th scope="col" className="num">
            Profit
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.period_start}>
            <th scope="row" className="nowrap">
              {periodRange(r)}
            </th>
            <td className="num">{r.orders}</td>
            <td className="num">
              <Money paise={r.billed_paise} />
            </td>
            <td className="num">
              <Money paise={r.collected_paise} />
            </td>
            <td className="num">
              <Money rupees={r.margin} />
            </td>
            <td className="num">
              <Money paise={r.scrap_sold_paise} />
            </td>
            <td className="num">
              <Money rupees={r.profit} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The orders, payments and scrap sales of one day (`/reports/daily`). */
export function DailyLists({
  daily,
  links = true,
  className = 'table',
}: {
  daily: ReportDaily;
  links?: boolean;
  className?: string;
}) {
  const orderLink = (j: JobOut) =>
    links ? <Link to={`/orders/${j.id}`}>#{j.order_no}</Link> : `#${j.order_no}`;
  const customerLink = (id: number, name: string) =>
    links ? <Link to={`/customers/${id}`}>{name}</Link> : name;
  return (
    <>
      <h3 className="statement-heading">Orders</h3>
      <div className="table-scroll" role="region" aria-label="Orders of the day" tabIndex={0}>
        <table className={className} aria-label="Orders of the day">
          <thead>
            <tr>
              <th scope="col">No.</th>
              <th scope="col">Customer</th>
              <th scope="col" className="num">
                Amount
              </th>
              <th scope="col" className="num">
                Paid
              </th>
              <th scope="col" className="num">
                Due
              </th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {daily.orders.length === 0 ? (
              <tr>
                <td colSpan={6}>No orders on this day</td>
              </tr>
            ) : (
              daily.orders.map((j) => (
                <tr key={j.id}>
                  <td>{orderLink(j)}</td>
                  <td>{customerLink(j.customer_id, j.customer)}</td>
                  <td className="num">
                    <Money rupees={j.amount_rupees} />
                  </td>
                  <td className="num">
                    <Money paise={j.paid_paise} />
                  </td>
                  <td className="num">
                    <Money paise={j.due_paise} />
                  </td>
                  <td>
                    <Badge tone={statusChip(j).tone}>{statusChip(j).text}</Badge>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <h3 className="statement-heading">Payments</h3>
      <div className="table-scroll" role="region" aria-label="Payments of the day" tabIndex={0}>
        <table className={className} aria-label="Payments of the day">
          <thead>
            <tr>
              <th scope="col">Customer</th>
              <th scope="col">Applied to</th>
              <th scope="col">Mode</th>
              <th scope="col" className="num">
                Amount
              </th>
            </tr>
          </thead>
          <tbody>
            {daily.payments.length === 0 ? (
              <tr>
                <td colSpan={4}>No payments on this day</td>
              </tr>
            ) : (
              daily.payments.map((p: PaymentOut) => (
                <tr key={p.id}>
                  <td>{customerLink(p.customer_id, p.customer)}</td>
                  <td>{p.order_no != null ? `Order #${p.order_no}` : 'Customer credit'}</td>
                  <td>{p.mode ?? '-'}</td>
                  <td className="num">
                    <Money paise={p.amount_paise} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <h3 className="statement-heading">Scrap sales</h3>
      <div className="table-scroll" role="region" aria-label="Scrap sales of the day" tabIndex={0}>
        <table className={className} aria-label="Scrap sales of the day">
          <thead>
            <tr>
              <th scope="col">Buyer</th>
              <th scope="col" className="num">
                Weight
              </th>
              <th scope="col" className="num">
                Amount
              </th>
              <th scope="col">Note</th>
            </tr>
          </thead>
          <tbody>
            {daily.scrap_sales.length === 0 ? (
              <tr>
                <td colSpan={4}>No scrap sold on this day</td>
              </tr>
            ) : (
              daily.scrap_sales.map((x: ScrapSaleOut) => (
                <tr key={x.id}>
                  <td>{x.buyer ?? '-'}</td>
                  <td className="num">{formatKg(x.weight_kg)}</td>
                  <td className="num">
                    <Money paise={x.amount_paise} />
                  </td>
                  <td>{x.note ?? ''}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** "01-Oct-2026 to 31-Oct-2026" for a half-open API range (the end day is the day before `end`). */
export function periodText(start: string, lastDay: string): string {
  return lastDay > start ? `${formatDate(start)} to ${formatDate(lastDay)}` : formatDate(start);
}
