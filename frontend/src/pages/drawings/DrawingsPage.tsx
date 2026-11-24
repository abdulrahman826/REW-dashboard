import { useState } from 'react';
import { useDrawings } from '../../api/hooks/ledgers';
import type { CashRow } from '../../api/ledgerTypes';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { MoneyDialog } from '../../components/MoneyDialog';
import { PageHeader } from '../../components/PageHeader';
import { Table, type Column } from '../../components/Table';
import { Tile } from '../../components/Tile';
import { formatDate } from '../../lib/format';
import { Struck, VoidDialog, useVoidTarget } from '../ledgerUi';

export default function DrawingsPage() {
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [adding, setAdding] = useState(false);
  const [voidTarget, setVoidTarget] = useVoidTarget();
  const list = useDrawings({ start: from || undefined, end: to || undefined });
  const columns: Column<CashRow>[] = [
    {
      key: 'date',
      header: 'Date',
      render: (d) => (
        <Struck voided={d.voided}>
          <span className="nowrap">{formatDate(d.date ?? '')}</span>
        </Struck>
      ),
    },
    {
      key: 'amount',
      header: 'Amount',
      numeric: true,
      render: (d) => (
        <Struck voided={d.voided}>
          <Money paise={d.amount_paise} />
        </Struck>
      ),
    },
    { key: 'mode', header: 'Mode', render: (d) => d.mode ?? '' },
    { key: 'note', header: 'Note', render: (d) => <span className="cell-wide">{d.note ?? ''}</span> },
    {
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      render: (d) =>
        d.voided ? (
          <span className="muted">Voided: {d.void_reason}</span>
        ) : (
          <button
            type="button"
            className="btn btn-quiet"
            onClick={() =>
              setVoidTarget({ path: `/drawings/${d.id}/void`, question: <>Void this drawing?</> })
            }
            aria-label={`Void the drawing of ${formatDate(d.date ?? '')}`}
          >
            Void
          </button>
        ),
    },
  ];
  return (
    <>
      <PageHeader
        title="Owner drawings"
        subtitle="Money taken out by the owner. It is not an expense and is shown below operating profit."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
            Record drawing
          </button>
        }
      />
      <div className="stack">
        <div className="tiles" aria-label="Drawings total">
          <Tile
            label="Total drawn"
            value={<Money paise={list.data?.total_paise} />}
            note="For the dates below, voided not counted"
            loading={list.isPending}
          />
        </div>
        <section className="card filters" aria-label="Filters">
          <div className="filter-grid">
            <div className="field">
              <label htmlFor="dr-from">From date</label>
              <input
                id="dr-from"
                className="control"
                type="date"
                value={from}
                onChange={(e) => setFrom(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="dr-to">Before date</label>
              <input
                id="dr-to"
                className="control"
                type="date"
                value={to}
                onChange={(e) => setTo(e.target.value)}
              />
            </div>
          </div>
        </section>
        {list.isError && !list.data ? (
          <ErrorState
            error={list.error}
            title="Could not load the drawings"
            onRetry={() => void list.refetch()}
          />
        ) : !list.isPending && (list.data?.total ?? 0) === 0 ? (
          <EmptyState title="No drawings recorded">
            Record one when money is taken out for the owner.
          </EmptyState>
        ) : (
          <Table
            caption="Owner drawings"
            columns={columns}
            rows={list.data?.items ?? []}
            rowKey={(d) => d.id}
            loading={list.isPending}
          />
        )}
      </div>
      {adding ? (
        <MoneyDialog
          title="Record owner drawing"
          path="/drawings"
          dateKey="drawn_on"
          dateLabel="Drawn on"
          showReference={false}
          showNote
          submitLabel="Record drawing"
          successMessage="Drawing recorded"
          onClose={() => setAdding(false)}
        />
      ) : null}
      <VoidDialog target={voidTarget} onClose={() => setVoidTarget(null)} />
    </>
  );
}
