import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useOrders } from '../../api/hooks/orders';
import type { JobOut } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Badge } from '../../components/Badge';
import { statusChip } from './lifecycle';
import { EmptyState } from '../../components/EmptyState';
import { ExportButton } from '../../components/ExportButton';
import { ErrorState } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Select } from '../../components/Select';
import { Table, type Column } from '../../components/Table';
import { formatDate, formatKg } from '../../lib/format';
import {
  DEFAULT_STATE,
  hasFilters,
  parseOrdersSearch,
  toApiQuery,
  toSearchParams,
  type OrdersState,
  type SortKey,
} from './ordersQuery';

const SEARCH_DELAY_MS = 300;

export function sizeText(job: JobOut): string {
  if (job.kind === 'extra_cutting') return 'Extra cutting';
  return `H ${job.height_in} × W ${job.width_in} in, ${job.thickness_mm} mm × ${job.pieces}`;
}

export default function OrdersList() {
  const { isOwner } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseOrdersSearch(searchParams, isOwner);

  const update = (patch: Partial<OrdersState>, replace = false) => {
    const next: OrdersState = { ...state, offset: 0, ...patch };
    setSearchParams(toSearchParams(next), { replace });
  };

  // Debounced search box. `text` is what is typed; the URL (and so the query) follows 300 ms after typing stops.
  const [text, setText] = useState(state.q);
  const [typing, setTyping] = useState(false);
  const [seenQ, setSeenQ] = useState(state.q);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  if (seenQ !== state.q) {
    // the URL changed by itself (back button, Clear filters): follow it unless the person is mid-typing
    setSeenQ(state.q);
    if (!typing) setText(state.q);
  }
  useEffect(() => () => clearTimeout(timer.current), []);
  const onSearch = (value: string) => {
    setText(value);
    setTyping(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      setTyping(false);
      update({ q: value.trim() }, true);
    }, SEARCH_DELAY_MS);
  };

  const query = toApiQuery(state);
  const orders = useOrders(query);
  const rows = orders.data?.items ?? [];
  const total = orders.data?.total ?? 0;

  const columns: Column<JobOut>[] = [
    {
      key: 'no',
      header: 'No.',
      sortKey: 'order_no',
      render: (j) => (
        <span className="nowrap">
          #{j.order_no}
          {isOwner && j.rates_source === 'default' ? (
            <>
              {' '}
              <Badge tone="warn">DEFAULT RATES</Badge>
            </>
          ) : null}
        </span>
      ),
    },
    {
      key: 'date',
      header: 'Date',
      sortKey: 'order_date',
      render: (j) => <span className="nowrap">{formatDate(j.order_date)}</span>,
    },
    {
      key: 'customer',
      header: 'Customer',
      render: (j) => <span className="cell-wide">{j.customer}</span>,
    },
    { key: 'size', header: 'Size × thk × pcs', render: (j) => sizeText(j) },
    {
      key: 'weight',
      header: 'Weight',
      numeric: true,
      render: (j) => (j.weight_kg != null ? formatKg(j.weight_kg) : '-'),
    },
    {
      key: 'amount',
      header: 'Amount',
      numeric: true,
      sortKey: 'amount',
      render: (j) => <Money rupees={j.amount_rupees} />,
    },
    { key: 'paid', header: 'Paid', numeric: true, render: (j) => <Money paise={j.paid_paise} /> },
    { key: 'due', header: 'Due', numeric: true, render: (j) => <Money paise={j.due_paise} /> },
    {
      key: 'status',
      header: 'Status',
      render: (j) => {
        const chip = statusChip(j);
        return <Badge tone={chip.tone}>{chip.text}</Badge>;
      },
    },
    ...(isOwner
      ? [
          {
            key: 'margin',
            header: 'Margin',
            numeric: true,
            render: (j: JobOut) => <Money rupees={j.margin} />,
          },
        ]
      : []),
  ];

  const filtered = hasFilters(state);
  const firstLoad = orders.isPending;

  return (
    <>
      <PageHeader
        title="Orders"
        actions={
          <Link to="/orders/new" className="btn btn-primary">
            New order
          </Link>
        }
      />

      <section className="card filters" aria-label="Filters">
        <div className="filter-grid">
          <div className="field">
            <label htmlFor="orders-search">Search</label>
            <input
              id="orders-search"
              className="control"
              type="search"
              placeholder="Customer name or order no."
              autoComplete="off"
              value={text}
              onChange={(e) => onSearch(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="orders-status">Status</label>
            <Select
              id="orders-status"
              value={state.status}
              onChange={(v) => update({ status: v === 'PAID' || v === 'DUE' || v === 'OPEN' ? v : '' })}
              placeholder="All"
              options={[
                { value: 'PAID', label: 'Paid' },
                { value: 'DUE', label: 'Due' },
                { value: 'OPEN', label: 'Not billed yet' },
              ]}
            />
          </div>
          <div className="field">
            <label htmlFor="orders-kind">Kind</label>
            <Select
              id="orders-kind"
              value={state.kind}
              onChange={(v) => update({ kind: v === 'cut' || v === 'extra_cutting' ? v : '' })}
              placeholder="All"
              options={[
                { value: 'cut', label: 'Cut orders' },
                { value: 'extra_cutting', label: 'Extra cutting' },
              ]}
            />
          </div>
          <div className="field">
            <label htmlFor="orders-from">From date</label>
            <input
              id="orders-from"
              className="control"
              type="date"
              value={state.from}
              max={state.to || undefined}
              onChange={(e) => update({ from: e.target.value })}
            />
          </div>
          <div className="field">
            <label htmlFor="orders-to">To date</label>
            <input
              id="orders-to"
              className="control"
              type="date"
              value={state.to}
              min={state.from || undefined}
              onChange={(e) => update({ to: e.target.value })}
            />
          </div>
        </div>
        <div className="row">
          {isOwner ? (
            <label className="check">
              <input
                type="checkbox"
                checked={state.review}
                onChange={(e) => update({ review: e.target.checked })}
              />
              Rates to review (default rates)
            </label>
          ) : null}
          {filtered ? (
            <button
              type="button"
              className="btn btn-quiet"
              onClick={() => update({ q: '', status: '', kind: '', from: '', to: '', review: false })}
            >
              Clear filters
            </button>
          ) : null}
          {isOwner ? (
            <ExportButton
              path="/export/orders.xlsx"
              params={{ ...query, limit: undefined, offset: undefined }}
            />
          ) : null}
        </div>
      </section>

      <div className="spaced" aria-busy={orders.isFetching}>
        {orders.isError && !orders.data ? (
          <ErrorState
            error={orders.error}
            title="Could not load orders"
            onRetry={() => void orders.refetch()}
          />
        ) : !firstLoad && total === 0 ? (
          filtered ? (
            <EmptyState
              title="No orders match these filters"
              action={
                <button
                  type="button"
                  className="btn"
                  onClick={() => update({ q: '', status: '', kind: '', from: '', to: '', review: false })}
                >
                  Clear filters
                </button>
              }
            />
          ) : (
            <EmptyState
              title="No orders yet"
              action={
                <Link to="/orders/new" className="btn btn-primary">
                  New order
                </Link>
              }
            />
          )
        ) : (
          <>
            <Table
              caption="Orders"
              columns={columns}
              rows={rows}
              rowKey={(j) => j.id}
              loading={firstLoad}
              onRowClick={(j) => navigate(`/orders/${j.id}`)}
              sort={{ key: state.sort, dir: state.order }}
              onSort={(s) => update({ sort: s.key as SortKey, order: s.dir })}
            />
            {orders.isError ? (
              <div className="banner banner-danger" role="alert">
                <span>Could not refresh the list: {orders.error.message}</span>
                <button type="button" className="btn" onClick={() => void orders.refetch()}>
                  Retry
                </button>
              </div>
            ) : null}
            {!firstLoad ? (
              <Pagination
                total={total}
                limit={state.limit}
                offset={state.offset}
                onChange={(offset) => update({ offset })}
                onLimitChange={(limit) =>
                  update({ limit: limit === 50 || limit === 100 ? limit : DEFAULT_STATE.limit })
                }
              />
            ) : null}
          </>
        )}
      </div>
    </>
  );
}
