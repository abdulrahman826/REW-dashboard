import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useCustomers } from '../../api/hooks/customers';
import type { CustomerListItem } from '../../api/types';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Table, type Column } from '../../components/Table';
import { useSearchBox } from '../../lib/useSearchBox';
import { AddCustomerDialog } from './AddCustomerDialog';

const PAGE_SIZES = [25, 50, 100];

const columns: Column<CustomerListItem>[] = [
  { key: 'name', header: 'Name', render: (c) => <span className="cell-wide">{c.name}</span> },
  { key: 'place', header: 'Place', render: (c) => c.place || <span className="muted">-</span> },
  { key: 'phone', header: 'Phone', render: (c) => <span className="nowrap">{c.phone || '-'}</span> },
  { key: 'orders', header: 'Orders', numeric: true, render: (c) => c.orders },
  {
    key: 'outstanding',
    header: 'Outstanding',
    numeric: true,
    render: (c) => <Money paise={c.outstanding_paise} />,
  },
  { key: 'credit', header: 'Credit', numeric: true, render: (c) => <Money paise={c.credit_paise} /> },
];

export default function CustomersList() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get('q') ?? '';
  const limitParam = Number(searchParams.get('limit'));
  const limit = PAGE_SIZES.includes(limitParam) ? limitParam : PAGE_SIZES[0]!;
  const offsetParam = Number(searchParams.get('offset'));
  const offset = Number.isInteger(offsetParam) && offsetParam > 0 ? offsetParam : 0;
  const [adding, setAdding] = useState(false);

  /** the URL holds the state; defaults are left out so a plain list has a plain URL */
  const update = (patch: { q?: string; limit?: number; offset?: number }, replace = false) => {
    const next = { q, limit, offset: 0, ...patch };
    const sp = new URLSearchParams();
    if (next.q) sp.set('q', next.q);
    if (next.limit !== PAGE_SIZES[0]) sp.set('limit', String(next.limit));
    if (next.offset > 0) sp.set('offset', String(next.offset));
    setSearchParams(sp, { replace });
  };
  const { text, onSearch } = useSearchBox(q, (value) => update({ q: value }, true));

  const customers = useCustomers({ q: q || undefined, limit, offset });
  const rows = customers.data?.items ?? [];
  const total = customers.data?.total ?? 0;
  const firstLoad = customers.isPending;

  return (
    <>
      <PageHeader
        title="Customers"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
            Add customer
          </button>
        }
      />

      <section className="card filters" aria-label="Search">
        <div className="field">
          <label htmlFor="customers-search">Search</label>
          <input
            id="customers-search"
            className="control"
            type="search"
            placeholder="Customer name"
            autoComplete="off"
            value={text}
            onChange={(e) => onSearch(e.target.value)}
          />
        </div>
      </section>

      <div className="spaced" aria-busy={customers.isFetching}>
        {customers.isError && !customers.data ? (
          <ErrorState
            error={customers.error}
            title="Could not load customers"
            onRetry={() => void customers.refetch()}
          />
        ) : !firstLoad && total === 0 ? (
          q ? (
            <EmptyState
              title="No customers match this search"
              action={
                <button type="button" className="btn" onClick={() => update({ q: '' })}>
                  Clear search
                </button>
              }
            />
          ) : (
            <EmptyState
              title="No customers yet"
              action={
                <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
                  Add customer
                </button>
              }
            >
              Customers are also added automatically when you save an order for a new name.
            </EmptyState>
          )
        ) : (
          <>
            <Table
              caption="Customers"
              columns={columns}
              rows={rows}
              rowKey={(c) => c.id}
              loading={firstLoad}
              onRowClick={(c) => navigate(`/customers/${c.id}`)}
            />
            {customers.isError ? (
              <div className="banner banner-danger" role="alert">
                <span>Could not refresh the list: {customers.error.message}</span>
                <button type="button" className="btn" onClick={() => void customers.refetch()}>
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

      <AddCustomerDialog
        open={adding}
        onClose={() => setAdding(false)}
        onCreated={(id) => {
          setAdding(false);
          navigate(`/customers/${id}`);
        }}
      />
    </>
  );
}
