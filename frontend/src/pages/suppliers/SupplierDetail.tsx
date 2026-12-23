import { useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useLedger, useSupplier } from '../../api/hooks/ledgers';
import type { BillOut, SupplierAccount } from '../../api/ledgerTypes';
import { ErrorState } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { MoneyDialog } from '../../components/MoneyDialog';
import { NumberField } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Select } from '../../components/Select';
import { Spinner } from '../../components/Spinner';
import { Table, type Column } from '../../components/Table';
import { Tile } from '../../components/Tile';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { formatDate, formatRupees } from '../../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';
import { StatusBadge, Struck, VoidDialog, useVoidTarget } from '../ledgerUi';
import { BillLinesDialog } from './BillLinesDialog';

type Action =
  | { kind: 'bill' }
  | { kind: 'pay'; bill: BillOut }
  | { kind: 'advance' }
  | { kind: 'lines'; bill: BillOut }
  | { kind: 'allocate'; advanceId: number; remaining: number };

export default function SupplierDetail() {
  const id = Number(useParams().id);
  const query = useSupplier(id);
  const [action, setAction] = useState<Action | null>(null);
  const [voidTarget, setVoidTarget] = useVoidTarget();
  const s = query.data;
  if (query.isPending) return <Spinner />;
  if (query.isError || !s)
    return (
      <ErrorState
        error={query.error}
        title="Could not load the supplier"
        onRetry={() => void query.refetch()}
      />
    );

  const billColumns: Column<BillOut>[] = [
    { key: 'inv', header: 'Invoice', render: (b) => <Struck voided={b.voided}>{b.invoice_no}</Struck> },
    {
      key: 'date',
      header: 'Bill date',
      render: (b) => <span className="nowrap">{formatDate(b.purchase_date)}</span>,
    },
    {
      key: 'due',
      header: 'Due',
      render: (b) => (b.due_date ? <span className="nowrap">{formatDate(b.due_date)}</span> : ''),
    },
    {
      key: 'total',
      header: 'Bill total',
      numeric: true,
      render: (b) => <Money paise={b.bill_total_paise} />,
    },
    { key: 'paid', header: 'Paid', numeric: true, render: (b) => <Money paise={b.paid_paise} /> },
    {
      key: 'alloc',
      header: 'From advance',
      numeric: true,
      render: (b) => <Money paise={b.allocated_paise} />,
    },
    {
      key: 'out',
      header: 'Outstanding',
      numeric: true,
      render: (b) => <Money paise={b.outstanding_paise} />,
    },
    { key: 'status', header: 'Status', render: (b) => <StatusBadge status={b.status} /> },
    {
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      render: (b) =>
        b.voided ? null : (
          <span className="row">
            {!b.has_lines ? (
              <button type="button" className="btn" onClick={() => setAction({ kind: 'lines', bill: b })} aria-label={`Add sheets to invoice ${b.invoice_no}`}>
                Add sheets
              </button>
            ) : null}
            {b.outstanding_paise > 0 ? (
              <button
                type="button"
                className="btn"
                onClick={() => setAction({ kind: 'pay', bill: b })}
                aria-label={`Pay invoice ${b.invoice_no}`}
              >
                Pay
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-quiet"
              onClick={() =>
                setVoidTarget({
                  path: `/purchases/${b.id}/void`,
                  question: <>Void invoice {b.invoice_no}?</>,
                })
              }
              aria-label={`Void invoice ${b.invoice_no}`}
            >
              Void
            </button>
          </span>
        ),
    },
  ];

  return (
    <>
      <PageHeader
        title={s.name}
        subtitle={[s.place, s.phone].filter(Boolean).join(' - ') || undefined}
        actions={
          <>
            <Link className="btn" to="/suppliers">
              All suppliers
            </Link>
            <button type="button" className="btn" onClick={() => setAction({ kind: 'advance' })}>
              Give advance
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setAction({ kind: 'bill' })}>
              Add bill
            </button>
          </>
        }
      />
      <div className="stack">
        <div className="tiles" aria-label="Balances">
          <Tile
            label="We owe"
            value={<Money paise={s.outstanding_paise} />}
            note={`${s.bills_open} open bill(s)`}
          />
          <Tile
            label="Overdue"
            value={<Money paise={s.overdue_paise} />}
            note="Unpaid and past the due date"
          />
          <Tile
            label="Advance held"
            value={<Money paise={s.advance_remaining_paise} />}
            note="Paid before a bill, not yet applied"
          />
          <Tile
            label="Net position"
            value={<Money paise={Math.abs(s.net_paise)} />}
            note={
              s.net_paise > 0
                ? 'We owe the supplier'
                : s.net_paise < 0
                  ? 'The supplier holds our advance'
                  : 'Settled'
            }
          />
        </div>

        <Table
          caption="Bills"
          columns={billColumns}
          rows={s.bills}
          rowKey={(b) => b.id}
          emptyMessage="No bills yet."
        />

        <section className="card stack" aria-label="Advances">
          <h2 className="section-title">Advances</h2>
          <p className="muted">
            Money paid before or without a bill. It is not an expense and adds no stock; applying it to a bill
            moves no cash.
          </p>
          {s.advances.length === 0 ? (
            <p className="muted">No advances.</p>
          ) : (
            <ul className="plain">
              {s.advances.map((a) => (
                <li key={a.id}>
                  <Struck voided={a.voided}>
                    {formatDate(a.date ?? '')} - <Money paise={a.amount_paise} />{' '}
                    {a.mode ? `(${a.mode})` : ''} {a.reference ?? ''}
                  </Struck>{' '}
                  {!a.voided ? (
                    <>
                      <span className="muted">{formatRupees(a.remaining_paise, 'paise')} left</span>{' '}
                      {a.remaining_paise > 0 ? (
                        <button
                          type="button"
                          className="btn"
                          onClick={() =>
                            setAction({ kind: 'allocate', advanceId: a.id, remaining: a.remaining_paise })
                          }
                        >
                          Apply to a bill
                        </button>
                      ) : null}{' '}
                      <button
                        type="button"
                        className="btn btn-quiet"
                        onClick={() =>
                          setVoidTarget({
                            path: `/supplier-advances/${a.id}/void`,
                            question: <>Void this advance?</>,
                          })
                        }
                      >
                        Void
                      </button>
                    </>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          {s.allocations.length > 0 ? (
            <>
              <h3 className="section-title">Applied to bills</h3>
              <ul className="plain">
                {s.allocations.map((x) => {
                  const bill = s.bills.find((b) => b.id === x.purchase_id);
                  return (
                    <li key={x.id}>
                      <Struck voided={x.voided}>
                        {formatDate(x.date ?? '')} - <Money paise={x.amount_paise} /> to invoice{' '}
                        {bill?.invoice_no ?? x.purchase_id}
                      </Struck>{' '}
                      {!x.voided ? (
                        <button
                          type="button"
                          className="btn btn-quiet"
                          onClick={() =>
                            setVoidTarget({
                              path: `/advance-allocations/${x.id}/void`,
                              question: <>Undo this allocation?</>,
                            })
                          }
                        >
                          Void
                        </button>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </>
          ) : null}
        </section>

        <section className="card stack" aria-label="Payments">
          <h2 className="section-title">Payments to this supplier</h2>
          {s.payments.length === 0 ? (
            <p className="muted">No payments yet.</p>
          ) : (
            <ul className="plain">
              {s.payments.map((p) => (
                <li key={p.id}>
                  <Struck voided={p.voided}>
                    {formatDate(p.date ?? '')} - <Money paise={p.amount_paise} /> for invoice {p.invoice_no}{' '}
                    {p.mode ? `(${p.mode})` : ''} {p.reference ?? ''}
                  </Struck>{' '}
                  {!p.voided ? (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() =>
                        setVoidTarget({
                          path: `/supplier-payments/${p.id}/void`,
                          question: <>Void this payment?</>,
                        })
                      }
                    >
                      Void
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {action?.kind === 'bill' ? <BillDialog supplier={s} onClose={() => setAction(null)} /> : null}
      {action?.kind === 'lines' ? <BillLinesDialog bill={action.bill} onClose={() => setAction(null)} /> : null}
      {action?.kind === 'pay' ? (
        <MoneyDialog
          title={`Pay invoice ${action.bill.invoice_no}`}
          path={`/purchases/${action.bill.id}/payments`}
          intro={
            <>
              Outstanding on this bill:{' '}
              <strong>{formatRupees(action.bill.outstanding_paise, 'paise')}</strong>. A payment is cash out;
              it is not an expense.
            </>
          }
          dateKey="paid_on"
          dateLabel="Paid on"
          amountLabel="Amount paid (rupees)"
          maxPaise={action.bill.outstanding_paise}
          defaultAmount={String(action.bill.outstanding_paise / 100)}
          showNote
          submitLabel="Record payment"
          successMessage="Payment recorded"
          onClose={() => setAction(null)}
        />
      ) : null}
      {action?.kind === 'advance' ? (
        <MoneyDialog
          title={`Advance to ${s.name}`}
          path={`/suppliers/${s.id}/advances`}
          intro="Money paid before a bill. It is held on the supplier's account; apply it to a bill later."
          dateKey="paid_on"
          dateLabel="Paid on"
          showNote
          submitLabel="Record advance"
          successMessage="Advance recorded"
          onClose={() => setAction(null)}
        />
      ) : null}
      {action?.kind === 'allocate' ? (
        <AllocateDialog
          supplier={s}
          advanceId={action.advanceId}
          remaining={action.remaining}
          onClose={() => setAction(null)}
        />
      ) : null}
      <VoidDialog target={voidTarget} onClose={() => setVoidTarget(null)} />
    </>
  );
}

function BillDialog({ supplier, onClose }: { supplier: SupplierAccount; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const [invoice, setInvoice] = useState('');
  const [date, setDate] = useState(todayISO());
  const [due, setDue] = useState('');
  const [total, setTotal] = useState('');
  const [charges, setCharges] = useState('');
  const [note, setNote] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (invoice.trim() === '') problems.invoice = 'Enter the invoice number';
  if (!isISODate(date)) problems.date = 'Enter a valid date';
  if (total === '' || Number(total) <= 0) problems.total = 'Enter the bill total (up to two decimals)';
  if (due !== '' && !isISODate(due)) problems.due = 'Enter a valid date';
  if (due !== '' && isISODate(due) && isISODate(date) && due < date)
    problems.due = 'The due date is before the bill date';
  const show = (k: string) => (submitted ? problems[k] : undefined);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body = {
      supplier_id: supplier.id,
      invoice_no: invoice.trim(),
      purchase_date: date,
      bill_total_rupees: total,
      due_date: due || null,
      additional_charges_rupees: charges || null,
      notes: note.trim() || null,
    };
    ledger.mutate(
      { path: '/purchases', body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Bill recorded');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={`Add bill - ${supplier.name}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="bill-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Save bill'}
          </button>
        </>
      }
    >
      <form id="bill-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          Record the bill as invoiced. A bill is money we owe, not an expense. Stock from the bill lines comes
          with the inventory step.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="Invoice number" required error={show('invoice')}>
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={60}
                value={invoice}
                onChange={(e) => setInvoice(e.target.value)}
                data-autofocus
              />
            )}
          </FormField>
          <FormField label="Bill date" required error={show('date')}>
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
        </div>
        <div className="grid-2">
          <FormField label="Bill total (rupees)" required error={show('total')}>
            {(p) => <NumberField {...p} value={total} onChange={setTotal} decimals={2} />}
          </FormField>
          <FormField label="Due date (optional)" error={show('due')}>
            {(p) => (
              <input
                {...p}
                className="control"
                type="date"
                value={due}
                onChange={(e) => setDue(e.target.value)}
              />
            )}
          </FormField>
        </div>
        <div className="grid-2">
          <FormField label="Of which freight / other charges (optional)">
            {(p) => <NumberField {...p} value={charges} onChange={setCharges} decimals={2} />}
          </FormField>
          <FormField label="Note (optional)">
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={500}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            )}
          </FormField>
        </div>
      </form>
    </Modal>
  );
}

function AllocateDialog({
  supplier,
  advanceId,
  remaining,
  onClose,
}: {
  supplier: SupplierAccount;
  advanceId: number;
  remaining: number;
  onClose: () => void;
}) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const open = supplier.bills.filter((b) => !b.voided && b.outstanding_paise > 0);
  const [billId, setBillId] = useState(open[0] ? String(open[0].id) : '');
  const bill = open.find((b) => String(b.id) === billId);
  const cap = Math.min(remaining, bill?.outstanding_paise ?? 0);
  const [amount, setAmount] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problem = !bill
    ? 'Choose a bill'
    : amount === '' || Number(amount) <= 0
      ? 'Enter an amount above 0'
      : Math.round(Number(amount) * 100) > cap
        ? `At most ${formatRupees(cap, 'paise')} (the smaller of what the advance has left and what the bill owes)`
        : null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (problem || !bill) return;
    const body = { purchase_id: bill.id, amount_rupees: amount };
    ledger.mutate(
      {
        path: `/supplier-advances/${advanceId}/allocations`,
        body,
        idempotencyKey: idem.keyFor(body),
      },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Advance applied to the bill');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Apply advance to a bill"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            form="allocate-form"
            className="btn btn-primary"
            disabled={ledger.isPending || open.length === 0}
          >
            {ledger.isPending ? 'Saving...' : 'Apply'}
          </button>
        </>
      }
    >
      <form id="allocate-form" className="stack" onSubmit={submit} noValidate>
        <p>
          The advance has <strong>{formatRupees(remaining, 'paise')}</strong> left. Applying it reduces the
          bill; no cash moves.
        </p>
        {open.length === 0 ? <p className="muted">There is no unpaid bill to apply it to.</p> : null}
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField label="Bill" required error={submitted && !bill ? 'Choose a bill' : undefined}>
          {(p) => (
            <Select
              {...p}
              value={billId}
              onChange={setBillId}
              options={open.map((b) => ({
                value: String(b.id),
                label: `${b.invoice_no} - owes ${formatRupees(b.outstanding_paise, 'paise')}`,
              }))}
            />
          )}
        </FormField>
        <FormField
          label="Amount to apply (rupees)"
          required
          error={submitted && problem ? problem : undefined}
        >
          {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={2} data-autofocus />}
        </FormField>
      </form>
    </Modal>
  );
}
