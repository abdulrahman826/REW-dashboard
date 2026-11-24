import { Link } from 'react-router-dom';
import { useDashboard } from '../api/hooks/dashboard';
import type {
  Dashboard as DashboardData,
  DashboardOwner,
  DueItem,
  JobOut,
  ReportSeriesRow,
} from '../api/types';
import { useAuth } from '../auth/AuthContext';
import { Badge } from '../components/Badge';
import { ChartCard } from '../components/ChartCard';
import { EmptyState } from '../components/EmptyState';
import { ErrorState } from '../components/ErrorState';
import { HelpTip } from '../components/HelpTip';
import { Money } from '../components/Money';
import { PageHeader } from '../components/PageHeader';
import { BilledCollectedChart, ProfitChart, chartPoints } from '../components/seriesCharts';
import { Table, type Column } from '../components/Table';
import { Tile } from '../components/Tile';
import { formatDate, formatDateTime, formatKg, formatRupees } from '../lib/format';

export const ROUNDING_NOTE = 'Amounts are rounded to whole rupees (half-up, provisional)';
export const PROFIT_DEFINITION =
  'Profit = margin on the orders billed this month (billed amount minus sheet cost, scrap not included) plus the scrap actually sold this month. Estimated unsold scrap is never counted.';

export default function Dashboard() {
  const { isOwner } = useAuth();
  const dash = useDashboard();
  const data = dash.data;
  const loading = dash.isPending;
  // the role decides what is drawn; a response carrying more than the role may see is never rendered
  const owner: DashboardOwner | null = isOwner && data && 'month' in data ? data : null;

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle={data ? `Updated ${formatDateTime(new Date(dash.dataUpdatedAt).toISOString())}` : undefined}
        actions={
          <button
            type="button"
            className="btn"
            disabled={dash.isFetching}
            onClick={() => void dash.refetch()}
          >
            {dash.isFetching ? 'Refreshing...' : 'Refresh'}
          </button>
        }
      />

      {dash.isError && !data ? (
        <ErrorState
          error={dash.error}
          title="Could not load the dashboard"
          onRetry={() => void dash.refetch()}
        />
      ) : (
        <div className="stack dashboard" aria-busy={dash.isFetching}>
          {dash.isError ? (
            <div className="banner banner-danger" role="alert">
              <span>Could not refresh the dashboard: {dash.error.message}</span>
              <button type="button" className="btn" onClick={() => void dash.refetch()}>
                Retry
              </button>
            </div>
          ) : null}

          <section aria-labelledby="dash-today">
            <h2 id="dash-today" className="section-title">
              Today
            </h2>
            <div className="tiles">
              <Tile label="Orders today" value={data?.today.orders} loading={loading} />
              <Tile
                label="Billed today"
                value={<Money paise={data?.today.billed_paise} />}
                note="Orders dated today"
                loading={loading}
              />
              <Tile
                label="Collected today"
                value={<Money paise={data?.today.collected_paise} />}
                note="Payments recorded today"
                loading={loading}
              />
            </div>
          </section>

          {isOwner ? <OwnerMonth owner={owner} loading={loading} /> : null}

          {owner?.system_health && !owner.system_health.ok ? (
            <div
              className={`banner ${owner.system_health.problems.some((p) => p.level === 'danger') ? 'banner-danger' : 'banner-warn'}`}
              role="alert"
            >
              <span>{owner.system_health.problems[0]?.message}</span>
              <Link to="/backups">Open the safety check</Link>
            </div>
          ) : null}

          <WorkAndStock data={data} owner={owner} />

          <section aria-labelledby="dash-owed">
            <h2 id="dash-owed" className="section-title">
              {isOwner ? 'Right now' : 'Owed'}
            </h2>
            <div className="tiles">
              <Tile
                label="Outstanding (customers owe)"
                value={<Money paise={data?.outstanding_total_paise} />}
                note={isOwner ? 'Not reduced by customer credit' : undefined}
                loading={loading}
              />
              {isOwner ? (
                <>
                  <Tile
                    label="Customer credit held"
                    value={<Money paise={owner?.credit_total_paise} />}
                    note="Money received that is not on any order"
                    loading={loading}
                  />
                  <Tile
                    label="Orders with default rates to review"
                    value={owner?.rates_to_review}
                    note={
                      <Link to="/orders?rates_source=default">
                        {owner && owner.rates_to_review > 0 ? 'Review these orders' : 'Open the list'}
                      </Link>
                    }
                    loading={loading}
                  />
                  <Tile
                    label="Scrap on hand"
                    value={owner ? formatKg(owner.month.scrap_on_hand_kg) : null}
                    note="Made minus sold"
                    loading={loading}
                  />
                </>
              ) : null}
            </div>
          </section>

          {owner ? <WeeklyCharts rows={owner.series_weekly} /> : null}

          <section>
            <h2 id="dash-dues" className="section-title">
              Top dues
            </h2>
            {!loading && data?.top_dues.length === 0 ? (
              <EmptyState title="Nobody owes anything">No customer has an unpaid order right now.</EmptyState>
            ) : (
              <Table
                caption="Top dues"
                columns={dueColumns}
                rows={data?.top_dues ?? []}
                rowKey={(d) => d.customer_id}
                loading={loading}
              />
            )}
          </section>

          <section>
            <h2 id="dash-recent" className="section-title">
              Recent orders
            </h2>
            {!loading && data?.recent_orders.length === 0 ? (
              <EmptyState
                title="No orders yet"
                action={
                  <Link to="/orders/new" className="btn btn-primary">
                    New order
                  </Link>
                }
              />
            ) : (
              <Table
                caption="Recent orders"
                columns={recentColumns}
                rows={data?.recent_orders ?? []}
                rowKey={(j) => j.id}
                loading={loading}
              />
            )}
          </section>

          {isOwner ? <p className="muted rounding-note">{ROUNDING_NOTE}</p> : null}
        </div>
      )}
    </>
  );
}

const dueColumns: Column<DueItem>[] = [
  {
    key: 'name',
    header: 'Customer',
    render: (d) => (
      <Link to={`/customers/${d.customer_id}`} className="cell-wide">
        {d.name}
      </Link>
    ),
  },
  { key: 'open', header: 'Open orders', numeric: true, render: (d) => d.open_orders },
  {
    key: 'oldest',
    header: 'Oldest due',
    render: (d) => <span className="nowrap">{formatDate(d.oldest_due_date)}</span>,
  },
  {
    key: 'outstanding',
    header: 'Outstanding',
    numeric: true,
    render: (d) => <Money paise={d.outstanding_paise} />,
  },
];

const recentColumns: Column<JobOut>[] = [
  {
    key: 'no',
    header: 'No.',
    render: (j) => (
      <Link to={`/orders/${j.id}`} className="nowrap">
        #{j.order_no}
      </Link>
    ),
  },
  {
    key: 'date',
    header: 'Date',
    render: (j) => <span className="nowrap">{formatDate(j.order_date)}</span>,
  },
  {
    key: 'customer',
    header: 'Customer',
    render: (j) => (
      <Link to={`/customers/${j.customer_id}`} className="cell-wide">
        {j.customer}
      </Link>
    ),
  },
  { key: 'amount', header: 'Amount', numeric: true, render: (j) => <Money rupees={j.amount_rupees} /> },
  { key: 'due', header: 'Due', numeric: true, render: (j) => <Money paise={j.due_paise} /> },
  {
    key: 'status',
    header: 'Status',
    render: (j) => <Badge tone={j.status === 'PAID' ? 'ok' : 'warn'}>{j.status}</Badge>,
  },
];

function OwnerMonth({ owner, loading }: { owner: DashboardOwner | null; loading: boolean }) {
  const m = owner?.month;
  return (
    <section aria-labelledby="dash-month">
      <h2 id="dash-month" className="section-title">
        This month so far
      </h2>
      <div className="tiles">
        <Tile label="Billed this month" value={<Money paise={m?.billed_paise} />} loading={loading} />
        <Tile
          label="Collected this month"
          value={<Money paise={m?.collected_paise} />}
          note="Billed is not collected until paid"
          loading={loading}
        />
        <Tile
          label="Margin this month"
          value={<Money rupees={m?.margin} />}
          note="Billed amount minus sheet cost, scrap not included"
          loading={loading}
        />
        <Tile
          label="Scrap sold this month"
          value={<Money paise={m?.scrap_sold.amount_paise} />}
          note={m ? formatKg(m.scrap_sold.weight_kg) : undefined}
          loading={loading}
        />
        <Tile
          label="Profit this month"
          value={<Money rupees={m?.profit} />}
          note="Margin plus scrap sold"
          help={<HelpTip label="How profit is calculated">{PROFIT_DEFINITION}</HelpTip>}
          loading={loading}
        />
      </div>
    </section>
  );
}

function WeeklyCharts({ rows }: { rows: ReportSeriesRow[] }) {
  const points = chartPoints(rows, 'week');
  if (points.length === 0) return null;
  return (
    <section aria-labelledby="dash-weeks">
      <h2 id="dash-weeks" className="section-title">
        Last {points.length} weeks
      </h2>
      <div className="charts">
        <ChartCard
          title="Billed and collected per week"
          summary={`Bar chart of billed and collected money for each of the last ${points.length} weeks. The same figures are in the table.`}
          chart={<BilledCollectedChart points={points} />}
          table={
            <div
              className="table-scroll"
              role="region"
              aria-label="Billed and collected per week, data table"
              tabIndex={0}
            >
              <table className="table">
                <caption className="sr-only">Billed and collected per week</caption>
                <thead>
                  <tr>
                    <th scope="col">Week</th>
                    <th scope="col" className="num">
                      Billed
                    </th>
                    <th scope="col" className="num">
                      Collected
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {points.map((p) => (
                    <tr key={p.range}>
                      <th scope="row">{p.range}</th>
                      <td className="num">
                        <Money paise={p.billed_paise} />
                      </td>
                      <td className="num">
                        <Money paise={p.collected_paise} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        />
        <ChartCard
          title="Profit per week"
          summary={`Line chart of profit for each of the last ${points.length} weeks. The same figures are in the table.`}
          chart={<ProfitChart points={points} />}
          table={
            <div className="table-scroll" role="region" aria-label="Profit per week, data table" tabIndex={0}>
              <table className="table">
                <caption className="sr-only">Profit per week</caption>
                <thead>
                  <tr>
                    <th scope="col">Week</th>
                    <th scope="col" className="num">
                      Profit
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {points.map((p) => (
                    <tr key={p.range}>
                      <th scope="row">{p.range}</th>
                      <td className="num">
                        <Money rupees={p.profit} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          }
        />
      </div>
    </section>
  );
}

/** Work in hand, low stock and (owner) the month's operating picture, supplier and salary liabilities, items to review. */
function WorkAndStock({ data, owner }: { data: DashboardData | undefined; owner: DashboardOwner | null }) {
  if (!data?.orders_in_work) return null;
  const f = owner?.finance_month;
  const low = data.low_stock ?? [];
  return (
    <section aria-labelledby="dash-work">
      <h2 id="dash-work" className="section-title">
        Work and stock
      </h2>
      <div className="tiles">
        <Tile label="Orders waiting" value={data.orders_in_work.pending} note="Confirmed, not started" />
        <Tile label="Orders in progress" value={data.orders_in_work.in_progress} />
        <Tile
          label="Low stock"
          value={low.length}
          note={
            low.length
              ? low.map((x) => `${x.label}: ${x.on_hand}`).join('; ')
              : 'Nothing is below its low-stock level'
          }
        />
        {owner && f ? (
          <>
            <Tile
              label="Operating profit this month"
              value={<Money paise={f.operating_profit_paise} />}
              note={
                f.provisional ? 'Provisional: see Finance for the reasons' : 'Management figure, not audited'
              }
            />
            <Tile
              label="Net cash this month"
              value={<Money paise={f.net_cash_paise} />}
              note="Cash in less cash out"
            />
            <Tile
              label="We owe suppliers"
              value={<Money paise={f.supplier_payable_paise} />}
              note={
                f.supplier_overdue_paise
                  ? `of which overdue: ${formatRupees(f.supplier_overdue_paise, 'paise')}`
                  : 'Nothing overdue'
              }
            />
            <Tile label="Salary still to pay" value={<Money paise={f.salary_payable_paise} />} />
            <Tile label="Stock value" value={<Money paise={f.stock_value_paise} />} note="At average cost" />
            <Tile
              label="Needs your review"
              value={(owner.needs_review?.open_shortages ?? 0) + (owner.needs_review?.unweighed_offcuts ?? 0)}
              note={<Link to="/inventory">Stock shortages and unweighed offcuts</Link>}
            />
          </>
        ) : null}
      </div>
    </section>
  );
}
