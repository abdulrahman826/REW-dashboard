import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useCustomer } from '../../api/hooks/customers';
import { useDues, usePayments } from '../../api/hooks/payments';
import type { DueItem, PaymentOut } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { CustomerPicker } from '../../components/CustomerPicker';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Table, type Column } from '../../components/Table';
import { Tabs } from '../../components/Tabs';
import { useToast } from '../../components/Toast';
import { downloadFile } from '../../lib/download';
import { formatDate } from '../../lib/format';
import { ApplyCreditDialog, canApplyCredit } from './ApplyCreditDialog';
import { PaymentDialog } from './PaymentDialog';
import { PaymentsTable } from './PaymentsTable';
import { VoidPaymentDialog } from './VoidPaymentDialog';
import {
  hasHistoryFilters,
  parsePaymentsSearch,
  toApiQuery,
  toSearchParams,
  type PaymentsState,
  type PaymentsTab,
} from './paymentsQuery';

type Update = (patch: Partial<PaymentsState>, replace?: boolean) => void;

export default function PaymentsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parsePaymentsSearch(searchParams);
  const update: Update = (patch, replace = false) =>
    setSearchParams(toSearchParams({ ...state, offset: 0, ...patch }), { replace });

  return (
    <>
      <PageHeader title="Payments & Dues" />
      <Tabs
        label="Payments and dues"
        value={state.tab}
        onChange={(tab) => update({ tab: tab as PaymentsTab })}
        tabs={[
          {
            id: 'dues',
            label: 'Dues',
            content: state.tab === 'dues' ? <DuesTab state={state} update={update} /> : null,
          },
          {
            id: 'history',
            label: 'History',
            content: state.tab === 'history' ? <HistoryTab state={state} update={update} /> : null,
          },
        ]}
      />
    </>
  );
}

function useExport() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = (path: string, params?: Parameters<typeof downloadFile>[1]) => {
    setBusy(true);
    downloadFile(path, params)
      .then((name) => toast.success(`Downloaded ${name}`))
      .catch((e: unknown) => toast.error(errorMessage(e)))
      .finally(() => setBusy(false));
  };
  return { busy, run };
}

// ---------------------------------------------------------------- Dues

function DuesTab({ state, update }: { state: PaymentsState; update: Update }) {
  const { isOwner } = useAuth();
  const dues = useDues({ limit: state.limit, offset: state.offset });
  const exporter = useExport();
  const [paying, setPaying] = useState<DueItem | null>(null);
  const [applying, setApplying] = useState<DueItem | null>(null);
  const rows = dues.data?.items ?? [];
  const total = dues.data?.total ?? 0;
  const firstLoad = dues.isPending;

  const columns: Column<DueItem>[] = [
    {
      key: 'name',
      header: 'Customer',
      render: (d) => (
        <Link to={`/customers/${d.customer_id}`} className="cell-wide">
          {d.name}
        </Link>
      ),
    },
    { key: 'phone', header: 'Phone', render: (d) => <span className="nowrap">{d.phone || '-'}</span> },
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
    { key: 'credit', header: 'Credit', numeric: true, render: (d) => <Money paise={d.credit_paise} /> },
    {
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      render: (d) => (
        <span className="row-actions">
          <button
            type="button"
            className="btn"
            onClick={() => setPaying(d)}
            aria-label={`Record payment for ${d.name}`}
          >
            Record payment
          </button>
          {canApplyCredit(d) ? (
            <button
              type="button"
              className="btn"
              onClick={() => setApplying(d)}
              aria-label={`Apply credit for ${d.name}`}
            >
              Apply credit
            </button>
          ) : null}
        </span>
      ),
    },
  ];

  return (
    <div className="stack">
      {dues.data ? (
        <div className="tiles" aria-label="Totals">
          <section className="tile" aria-label="Total outstanding">
            <h2 className="tile-label">Total outstanding</h2>
            <p className="tile-value">
              <Money paise={dues.data.total_outstanding_paise} />
            </p>
            <p className="muted tile-note">
              {dues.data.total} {dues.data.total === 1 ? 'customer owes' : 'customers owe'} money
            </p>
          </section>
          <section className="tile" aria-label="Total credit">
            <h2 className="tile-label">Total credit</h2>
            <p className="tile-value">
              <Money paise={dues.data.total_credit_paise} />
            </p>
            <p className="muted tile-note">
              Held for all customers, including those who owe nothing. Not subtracted from outstanding.
            </p>
          </section>
        </div>
      ) : null}

      {isOwner ? (
        <div className="row no-print">
          <button
            type="button"
            className="btn"
            disabled={exporter.busy}
            onClick={() => exporter.run('/export/dues.xlsx')}
          >
            {exporter.busy ? 'Preparing...' : 'Export Excel'}
          </button>
        </div>
      ) : null}

      <div aria-busy={dues.isFetching}>
        {dues.isError && !dues.data ? (
          <ErrorState
            error={dues.error}
            title="Could not load the dues"
            onRetry={() => void dues.refetch()}
          />
        ) : !firstLoad && total === 0 ? (
          <EmptyState title="Nobody owes anything">No customer has an unpaid order right now.</EmptyState>
        ) : (
          <>
            <Table
              caption="Dues"
              columns={columns}
              rows={rows}
              rowKey={(d) => d.customer_id}
              loading={firstLoad}
            />
            {dues.isError ? (
              <div className="banner banner-danger" role="alert">
                <span>Could not refresh the dues: {dues.error.message}</span>
                <button type="button" className="btn" onClick={() => void dues.refetch()}>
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
                onLimitChange={(limit) => update({ limit: limit === 50 || limit === 100 ? limit : 25 })}
              />
            ) : null}
          </>
        )}
      </div>

      <PaymentDialog
        open={paying !== null}
        customer={{ id: paying?.customer_id ?? 0, name: paying?.name ?? '' }}
        onClose={() => setPaying(null)}
      />
      <ApplyCreditDialog
        customer={
          applying
            ? {
                id: applying.customer_id,
                name: applying.name,
                credit_paise: applying.credit_paise,
                outstanding_paise: applying.outstanding_paise,
              }
            : null
        }
        onClose={() => setApplying(null)}
      />
    </div>
  );
}

// ---------------------------------------------------------------- History

function CustomerFilter({ id, onChange }: { id: number | null; onChange: (id: number | null) => void }) {
  const detail = useCustomer(id);
  const [text, setText] = useState('');
  if (id !== null) {
    return (
      <div className="field">
        <span className="field-label">Customer</span>
        <div className="chip-row">
          <span className="chip">{detail.data?.name ?? `Customer #${id}`}</span>
          <button type="button" className="btn btn-quiet" onClick={() => onChange(null)}>
            Clear customer
          </button>
        </div>
      </div>
    );
  }
  return (
    <FormField label="Customer">
      {(p) => (
        <CustomerPicker
          {...p}
          existingOnly
          value={text}
          onChange={setText}
          onSelect={(c) => {
            setText('');
            onChange(c.id);
          }}
        />
      )}
    </FormField>
  );
}

function HistoryTab({ state, update }: { state: PaymentsState; update: Update }) {
  const { isOwner } = useAuth();
  const exporter = useExport();
  const [voiding, setVoiding] = useState<PaymentOut | null>(null);
  const query = toApiQuery(state);
  const history = usePayments(query);
  const rows = history.data?.items ?? [];
  const total = history.data?.total ?? 0;
  const firstLoad = history.isPending;
  const filtered = hasHistoryFilters(state);
  const clear = () => update({ customer: null, from: '', to: '', voided: false });

  return (
    <div className="stack">
      <section className="card filters" aria-label="Filters">
        <div className="filter-grid">
          <CustomerFilter id={state.customer} onChange={(customer) => update({ customer })} />
          <div className="field">
            <label htmlFor="payments-from">From date</label>
            <input
              id="payments-from"
              className="control"
              type="date"
              value={state.from}
              max={state.to || undefined}
              onChange={(e) => update({ from: e.target.value })}
            />
          </div>
          <div className="field">
            <label htmlFor="payments-to">To date</label>
            <input
              id="payments-to"
              className="control"
              type="date"
              value={state.to}
              min={state.from || undefined}
              onChange={(e) => update({ to: e.target.value })}
            />
          </div>
        </div>
        <div className="row">
          <label className="check">
            <input
              type="checkbox"
              checked={state.voided}
              onChange={(e) => update({ voided: e.target.checked })}
            />
            Include voided payments
          </label>
          {filtered ? (
            <button type="button" className="btn btn-quiet" onClick={clear}>
              Clear filters
            </button>
          ) : null}
          {isOwner ? (
            <button
              type="button"
              className="btn"
              disabled={exporter.busy}
              onClick={() =>
                exporter.run('/export/payments.xlsx', {
                  customer_id: query.customer_id,
                  start: query.start,
                  end: query.end,
                  include_voided: query.include_voided,
                })
              }
            >
              {exporter.busy ? 'Preparing...' : 'Export Excel'}
            </button>
          ) : null}
        </div>
      </section>

      <div aria-busy={history.isFetching}>
        {history.isError && !history.data ? (
          <ErrorState
            error={history.error}
            title="Could not load the payments"
            onRetry={() => void history.refetch()}
          />
        ) : !firstLoad && total === 0 ? (
          filtered ? (
            <EmptyState
              title="No payments match these filters"
              action={
                <button type="button" className="btn" onClick={clear}>
                  Clear filters
                </button>
              }
            />
          ) : (
            <EmptyState title="No payments recorded yet" />
          )
        ) : (
          <>
            <PaymentsTable
              caption="Payment history"
              payments={rows}
              loading={firstLoad}
              showCustomer
              showOrder
              onVoid={isOwner ? setVoiding : undefined}
            />
            {history.isError ? (
              <div className="banner banner-danger" role="alert">
                <span>Could not refresh the list: {history.error.message}</span>
                <button type="button" className="btn" onClick={() => void history.refetch()}>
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
                onLimitChange={(limit) => update({ limit: limit === 50 || limit === 100 ? limit : 25 })}
              />
            ) : null}
          </>
        )}
      </div>

      <VoidPaymentDialog payment={voiding} onClose={() => setVoiding(null)} />
    </div>
  );
}
