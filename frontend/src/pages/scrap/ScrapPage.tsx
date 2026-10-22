import { useRef, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { useReportSummary } from '../../api/hooks/reports';
import { useCreateScrapSale, useScrapSales, useVoidScrapSale } from '../../api/hooks/scrap';
import type { ScrapSaleOut } from '../../api/types';
import { Badge } from '../../components/Badge';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Money } from '../../components/Money';
import { NumberField } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Table, type Column } from '../../components/Table';
import { Tile } from '../../components/Tile';
import { useToast } from '../../components/Toast';
import { addDaysISO, todayISO } from '../../lib/dates';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';
import { formatDate, formatKg, formatRupees } from '../../lib/format';
import {
  hasFilters,
  parseScrapSearch,
  toApiQuery,
  toSearchParams,
  validateScrapSale,
  type ScrapField,
  type ScrapListState,
} from './scrapModel';

const SERVER_FIELDS: Record<string, ScrapField> = {
  sold_on: 'date',
  weight_kg: 'weight',
  amount_rupees: 'amount',
  buyer: 'buyer',
  note: 'note',
};

export default function ScrapPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseScrapSearch(searchParams);
  const update = (patch: Partial<ScrapListState>) =>
    setSearchParams(toSearchParams({ ...state, offset: 0, ...patch }));
  const list = useScrapSales(toApiQuery(state));
  const [voiding, setVoiding] = useState<ScrapSaleOut | null>(null);
  const today = todayISO();
  // scrap on hand is an all-time figure; any valid range returns it
  const onHand = useReportSummary(today, addDaysISO(today, 1));

  const rows = list.data?.items ?? [];
  const total = list.data?.total ?? 0;
  const firstLoad = list.isPending;
  const filtered = hasFilters(state);
  const clear = () => update({ from: '', to: '', voided: false });

  const columns: Column<ScrapSaleOut>[] = [
    {
      key: 'date',
      header: 'Date',
      render: (x) => <span className={`nowrap${x.voided ? ' struck' : ''}`}>{formatDate(x.sold_on)}</span>,
    },
    {
      key: 'weight',
      header: 'Weight',
      numeric: true,
      render: (x) => <span className={x.voided ? 'struck' : undefined}>{formatKg(x.weight_kg)}</span>,
    },
    {
      key: 'amount',
      header: 'Amount',
      numeric: true,
      render: (x) => (
        <span className={x.voided ? 'struck' : undefined}>
          <Money paise={x.amount_paise} />
        </span>
      ),
    },
    { key: 'buyer', header: 'Buyer', render: (x) => <span className="cell-wide">{x.buyer ?? '-'}</span> },
    { key: 'note', header: 'Note', render: (x) => <span className="cell-wide">{x.note ?? ''}</span> },
    {
      key: 'status',
      header: 'Status',
      render: (x) =>
        x.voided ? (
          <span>
            <Badge tone="danger">VOIDED</Badge> <span className="muted">{x.void_reason}</span>
          </span>
        ) : (
          <Badge tone="ok">SOLD</Badge>
        ),
    },
    {
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      render: (x) =>
        x.voided ? null : (
          <button
            type="button"
            className="btn"
            onClick={() => setVoiding(x)}
            aria-label={`Void the sale of ${formatKg(x.weight_kg)} on ${formatDate(x.sold_on)}`}
          >
            Void
          </button>
        ),
    },
  ];

  return (
    <>
      <PageHeader title="Scrap sales" />
      <div className="stack">
        <div className="tiles" aria-label="Scrap totals">
          <Tile
            label="Scrap on hand"
            value={onHand.data ? formatKg(onHand.data.scrap_on_hand_kg) : null}
            note="Scrap made by the orders minus scrap sold"
            loading={onHand.isPending}
          />
          <Tile
            label="Total weight sold"
            value={list.data ? formatKg(list.data.total_weight_kg) : null}
            note={
              filtered
                ? 'For the dates chosen below, voided sales not counted'
                : 'All dates, voided sales not counted'
            }
            loading={firstLoad}
          />
          <Tile
            label="Total amount received"
            value={<Money paise={list.data?.total_amount_paise} />}
            note="Same dates, voided sales not counted"
            loading={firstLoad}
          />
        </div>

        <SaleForm />

        <section className="card filters" aria-label="Filters">
          <div className="filter-grid">
            <div className="field">
              <label htmlFor="scrap-from">From date</label>
              <input
                id="scrap-from"
                className="control"
                type="date"
                value={state.from}
                max={state.to || undefined}
                onChange={(e) => update({ from: e.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="scrap-to">To date</label>
              <input
                id="scrap-to"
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
              Include voided sales
            </label>
            {filtered ? (
              <button type="button" className="btn btn-quiet" onClick={clear}>
                Clear filters
              </button>
            ) : null}
          </div>
        </section>

        <div aria-busy={list.isFetching}>
          {list.isError && !list.data ? (
            <ErrorState
              error={list.error}
              title="Could not load the scrap sales"
              onRetry={() => void list.refetch()}
            />
          ) : !firstLoad && total === 0 ? (
            filtered ? (
              <EmptyState
                title="No scrap sales match these filters"
                action={
                  <button type="button" className="btn" onClick={clear}>
                    Clear filters
                  </button>
                }
              />
            ) : (
              <EmptyState title="No scrap sold yet">Record a sale above when scrap is sold.</EmptyState>
            )
          ) : (
            <>
              <Table
                caption="Scrap sales"
                columns={columns}
                rows={rows}
                rowKey={(x) => x.id}
                loading={firstLoad}
              />
              {list.isError ? (
                <div className="banner banner-danger" role="alert">
                  <span>Could not refresh the list: {list.error.message}</span>
                  <button type="button" className="btn" onClick={() => void list.refetch()}>
                    Retry
                  </button>
                </div>
              ) : null}
              {!firstLoad ? (
                <Pagination
                  total={total}
                  limit={state.limit}
                  offset={state.offset}
                  onChange={(offset) => setSearchParams(toSearchParams({ ...state, offset }))}
                  onLimitChange={(limit) => update({ limit: limit === 50 || limit === 100 ? limit : 25 })}
                />
              ) : null}
            </>
          )}
        </div>
      </div>
      <VoidDialog sale={voiding} onClose={() => setVoiding(null)} />
    </>
  );
}

function SaleForm() {
  const toast = useToast();
  const create = useCreateScrapSale();
  const idem = useIdempotencyKey();
  const [date, setDate] = useState(todayISO());
  const [weight, setWeight] = useState('');
  const [amount, setAmount] = useState('');
  const [buyer, setBuyer] = useState('');
  const [note, setNote] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<Partial<Record<ScrapField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const formRef = useRef<HTMLFormElement>(null);

  const { errors, body } = validateScrapSale({ date, weight, amount, buyer, note });
  const error = (k: ScrapField) => serverErrors[k] ?? (submitted ? errors[k] : undefined);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    if (!body) return;
    create.mutate(
      { body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success(
            `Scrap sale recorded: ${formatKg(Number(body.weight_kg))} for ${formatRupees(body.amount_rupees)}`,
          );
          // ready for the next sale: the date stays, the rest is cleared
          setWeight('');
          setAmount('');
          setBuyer('');
          setNote('');
          setSubmitted(false);
          formRef.current?.querySelector<HTMLInputElement>('[data-first]')?.focus();
        },
        onError: (err) => {
          const mapped: Partial<Record<ScrapField, string>> = {};
          if (err instanceof ApiError && err.fieldErrors) {
            for (const [field, message] of Object.entries(err.fieldErrors)) {
              const key = SERVER_FIELDS[field];
              if (key) mapped[key] = message;
            }
          }
          setServerErrors(mapped);
          setFormError(submitErrorMessage(err));
        },
      },
    );
  };

  return (
    <form ref={formRef} className="card stack" onSubmit={submit} noValidate aria-label="Record a scrap sale">
      <h2 className="section-title">Record a scrap sale</h2>
      {formError ? (
        <div className="banner banner-danger" role="alert">
          {formError}
        </div>
      ) : null}
      <div className="filter-grid">
        <FormField label="Date" required error={error('date')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          )}
        </FormField>
        <FormField label="Weight sold (kg)" required error={error('weight')}>
          {(p) => (
            <NumberField
              {...p}
              data-first
              value={weight}
              onChange={setWeight}
              decimals={3}
              placeholder="0.000"
            />
          )}
        </FormField>
        <FormField label="Amount received (whole rupees)" required error={error('amount')}>
          {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={0} placeholder="0" />}
        </FormField>
        <FormField label="Buyer (optional)" error={error('buyer')}>
          {(p) => (
            <input
              {...p}
              className="control"
              value={buyer}
              onChange={(e) => setBuyer(e.target.value)}
              autoComplete="off"
            />
          )}
        </FormField>
        <FormField label="Note (optional)" error={error('note')}>
          {(p) => (
            <input
              {...p}
              className="control"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              autoComplete="off"
            />
          )}
        </FormField>
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={create.isPending}>
          {create.isPending ? 'Saving...' : 'Record sale'}
        </button>
      </div>
    </form>
  );
}

function VoidDialog({ sale, onClose }: { sale: ScrapSaleOut | null; onClose: () => void }) {
  const toast = useToast();
  const voidSale = useVoidScrapSale();
  return (
    <ConfirmDialog
      open={sale !== null}
      danger
      title="Void scrap sale"
      confirmLabel="Void sale"
      reasonLabel="Reason for voiding"
      busy={voidSale.isPending}
      onCancel={onClose}
      onConfirm={(reason) => {
        if (!sale) return;
        voidSale.mutate(
          { id: sale.id, reason },
          {
            onSuccess: () => {
              toast.success('Scrap sale voided');
              onClose();
            },
            onError: (e) => toast.error(errorMessage(e)),
          },
        );
      }}
    >
      {sale ? (
        <p>
          Void the sale of <strong>{formatKg(sale.weight_kg)}</strong> for{' '}
          <strong>{formatRupees(sale.amount_paise, 'paise')}</strong> dated {formatDate(sale.sold_on)}? It no
          longer counts in profit or in the totals, the scrap goes back on hand, and it stays in the list
          marked VOIDED.
        </p>
      ) : null}
    </ConfirmDialog>
  );
}
