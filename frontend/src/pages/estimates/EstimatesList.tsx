import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useEstimates } from '../../api/hooks/estimates';
import type { EstimateOut } from '../../api/types';
import { Badge } from '../../components/Badge';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Table, type Column } from '../../components/Table';
import { formatKg, formatRupeesWhole } from '../../lib/format';
import { estimateDate, sizeLine } from './estimateFormat';

const SEARCH_DELAY_MS = 300;
const PAGE_SIZES = [25, 50, 100];

const columns: Column<EstimateOut>[] = [
  { key: 'no', header: 'No.', render: (e) => <span className="nowrap">#{e.id}</span> },
  { key: 'date', header: 'Date', render: (e) => <span className="nowrap">{estimateDate(e)}</span> },
  {
    key: 'customer',
    header: 'Customer',
    render: (e) =>
      e.customer ? <span className="cell-wide">{e.customer}</span> : <span className="muted">-</span>,
  },
  { key: 'size', header: 'Size × thk × pcs', render: sizeLine },
  {
    key: 'weight',
    header: 'Estimated weight',
    numeric: true,
    render: (e) => formatKg(Number(e.results.usable_weight_kg)),
  },
  {
    key: 'total',
    header: 'Quote total',
    numeric: true,
    render: (e) => formatRupeesWhole(e.results.sell_value),
  },
  {
    key: 'status',
    header: 'Status',
    render: (e) =>
      e.converted_order_no != null ? (
        <Badge tone="ok">Order #{e.converted_order_no}</Badge>
      ) : (
        <span className="muted nowrap">Not converted</span>
      ),
  },
];

export default function EstimatesList() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get('q') ?? '';
  const limitParam = Number(searchParams.get('limit'));
  const limit = PAGE_SIZES.includes(limitParam) ? limitParam : PAGE_SIZES[0]!;
  const offsetParam = Number(searchParams.get('offset'));
  const offset = Number.isInteger(offsetParam) && offsetParam > 0 ? offsetParam : 0;

  /** the URL holds the state; defaults are left out so a plain list has a plain URL */
  const update = (patch: { q?: string; limit?: number; offset?: number }, replace = false) => {
    const next = { q, limit, offset: 0, ...patch };
    const sp = new URLSearchParams();
    if (next.q) sp.set('q', next.q);
    if (next.limit !== PAGE_SIZES[0]) sp.set('limit', String(next.limit));
    if (next.offset > 0) sp.set('offset', String(next.offset));
    setSearchParams(sp, { replace });
  };

  // Debounced search box: `text` is what is typed, the URL (and the query) follows 300 ms after typing stops.
  const [text, setText] = useState(q);
  const [typing, setTyping] = useState(false);
  const [seenQ, setSeenQ] = useState(q);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  if (seenQ !== q) {
    // the URL changed by itself (back button, Clear search): follow it unless the person is mid-typing
    setSeenQ(q);
    if (!typing) setText(q);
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

  const estimates = useEstimates({ q: q.trim() || undefined, limit, offset });
  const rows = estimates.data?.items ?? [];
  const total = estimates.data?.total ?? 0;
  const firstLoad = estimates.isPending;

  return (
    <>
      <PageHeader
        title="Estimates"
        actions={
          <Link to="/estimates/new" className="btn btn-primary">
            New estimate
          </Link>
        }
      />

      <section className="card filters" aria-label="Find estimates">
        <div className="field">
          <label htmlFor="estimates-search">Search</label>
          <input
            id="estimates-search"
            className="control"
            type="search"
            placeholder="Customer name or note"
            autoComplete="off"
            value={text}
            onChange={(e) => onSearch(e.target.value)}
          />
        </div>
      </section>

      <div className="spaced" aria-busy={estimates.isFetching}>
        {estimates.isError && !estimates.data ? (
          <ErrorState
            error={estimates.error}
            title="Could not load estimates"
            onRetry={() => void estimates.refetch()}
          />
        ) : !firstLoad && total === 0 ? (
          q ? (
            <EmptyState
              title="No estimates match this search"
              action={
                <button type="button" className="btn" onClick={() => update({ q: '' })}>
                  Clear search
                </button>
              }
            />
          ) : (
            <EmptyState
              title="No estimates yet"
              action={
                <Link to="/estimates/new" className="btn btn-primary">
                  New estimate
                </Link>
              }
            />
          )
        ) : (
          <>
            <Table
              caption="Estimates"
              columns={columns}
              rows={rows}
              rowKey={(e) => e.id}
              loading={firstLoad}
              onRowClick={(e) => navigate(`/estimates/${e.id}`)}
            />
            {estimates.isError ? (
              <div className="banner banner-danger" role="alert">
                <span>Could not refresh the list: {estimates.error.message}</span>
                <button type="button" className="btn" onClick={() => void estimates.refetch()}>
                  Retry
                </button>
              </div>
            ) : null}
            {!firstLoad ? (
              <Pagination
                total={total}
                limit={limit}
                offset={offset}
                onChange={(next) => update({ offset: next })}
                onLimitChange={(next) => update({ limit: next })}
              />
            ) : null}
          </>
        )}
      </div>
    </>
  );
}
