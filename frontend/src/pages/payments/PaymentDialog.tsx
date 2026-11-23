import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api/client';
import { useCreatePayment } from '../../api/hooks/payments';
import { useReference } from '../../api/hooks/reference';
import type { PaymentCreate, PaymentCreated } from '../../api/types';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';
import { formatDate, formatRupees } from '../../lib/format';

export interface PaymentTargetOrder {
  id: number;
  order_no: number;
  /** what it still owes; for an order with no bill yet, how much more advance it can hold */
  due_paise: number;
  /** no bill yet: the money is an advance held on the order */
  advance?: boolean;
  payment_mode_id?: number | null;
}
interface Props {
  open: boolean;
  customer: { id: number; name: string };
  /** opened from an order: pay that order. Left out (Payments page, customer page): oldest open orders first. */
  job?: PaymentTargetOrder | null;
  onClose: () => void;
}

type FieldKey = 'amount' | 'date' | 'note' | 'mode' | 'reference';
const MAX_RUPEES = 100_000_000;
const SERVER_FIELDS: Record<string, FieldKey> = {
  amount_rupees: 'amount',
  paid_on: 'date',
  note: 'note',
  mode_id: 'mode',
  reference: 'reference',
};

/** Records one payment and then shows what the API did with it: payments created and any credit created. */
export function PaymentDialog({ open, ...rest }: Props) {
  return open ? <PaymentBody {...rest} /> : null;
}

function PaymentBody({ customer, job, onClose }: Omit<Props, 'open'>) {
  const toast = useToast();
  const reference = useReference();
  const create = useCreatePayment();
  const idem = useIdempotencyKey();
  const [amount, setAmount] = useState('');
  const [date, setDate] = useState(todayISO());
  const [modeId, setModeId] = useState(job?.payment_mode_id ? String(job.payment_mode_id) : '');
  const [note, setNote] = useState('');
  const [ref, setRef] = useState('');
  const [target, setTarget] = useState<'order' | 'oldest'>(job ? 'order' : 'oldest');
  const [submitted, setSubmitted] = useState(false);
  const [result, setResult] = useState<PaymentCreated | null>(null);
  const [serverErrors, setServerErrors] = useState<Partial<Record<FieldKey, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const problems: Partial<Record<FieldKey, string>> = {};
  const rupees = Number(amount);
  if (amount === '') problems.amount = 'Enter the amount received in whole rupees';
  else if (!Number.isInteger(rupees) || rupees < 1)
    problems.amount = 'Amount must be a whole number of rupees, at least 1';
  else if (rupees > MAX_RUPEES) problems.amount = `Amount can be at most ${formatRupees(MAX_RUPEES)}`;
  if (!isISODate(date)) problems.date = 'Enter a valid date';
  if (note.length > 500) problems.note = 'Note can be at most 500 characters';
  if (ref.length > 80) problems.reference = 'Reference can be at most 80 characters';
  const error = (key: FieldKey) => serverErrors[key] ?? (submitted ? problems[key] : undefined);

  const exceedsDue = target === 'order' && job != null && amount !== '' && rupees * 100 > job.due_paise;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    if (Object.keys(problems).length > 0) return;
    const body: PaymentCreate = {
      customer_id: customer.id,
      amount_rupees: rupees,
      paid_on: date,
      mode_id: modeId ? Number(modeId) : null,
      job_id: target === 'order' && job ? job.id : null,
      note: note.trim() || null,
      reference: ref.trim() || null,
    };
    create.mutate(
      { body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: (r) => {
          idem.reset();
          setResult(r);
          toast.success('Payment recorded');
        },
        onError: (e2) => {
          const mapped: Partial<Record<FieldKey, string>> = {};
          if (e2 instanceof ApiError && e2.fieldErrors) {
            for (const [field, message] of Object.entries(e2.fieldErrors)) {
              const key = SERVER_FIELDS[field];
              if (key) mapped[key] = `${message}`;
            }
          }
          setServerErrors(mapped);
          setFormError(submitErrorMessage(e2));
        },
      },
    );
  };

  if (result) {
    return (
      <Modal
        key="result"
        open
        title="Payment recorded"
        onClose={onClose}
        footer={
          <button type="button" className="btn btn-primary" onClick={onClose} data-autofocus>
            Done
          </button>
        }
      >
        <p>
          Payments created for <strong>{customer.name}</strong>:
        </p>
        <div className="table-scroll">
          <table className="table" aria-label="Payments created">
            <thead>
              <tr>
                <th scope="col">Applied to</th>
                <th scope="col">Date</th>
                <th scope="col" className="num">
                  Amount
                </th>
              </tr>
            </thead>
            <tbody>
              {result.payments.map((p) => (
                <tr key={p.id}>
                  <td>{p.order_no != null ? `Order #${p.order_no}` : 'Customer credit'}</td>
                  <td>{formatDate(p.paid_on)}</td>
                  <td className="num">
                    <Money paise={p.amount_paise} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {result.credit_created_paise > 0 ? (
          <div className="banner banner-warn" role="status">
            <span>
              Customer credit created: <strong>{formatRupees(result.credit_created_paise, 'paise')}</strong>.
              It was more than the orders owed. Credit is not applied automatically - use Apply credit on the
              customer when you want to.
            </span>
          </div>
        ) : (
          <p className="muted">No credit was created.</p>
        )}
      </Modal>
    );
  }

  return (
    <Modal
      key="form"
      open
      title={job ? `${job.advance ? 'Add advance' : 'Add payment'} - order #${job.order_no}` : 'Add payment'}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={create.isPending}>
            Cancel
          </button>
          <button type="submit" form="payment-form" className="btn btn-primary" disabled={create.isPending}>
            {create.isPending ? 'Saving...' : 'Save payment'}
          </button>
        </>
      }
    >
      <form id="payment-form" className="stack" onSubmit={submit} noValidate>
        <p>
          Customer: <strong>{customer.name}</strong>
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        {job ? (
          <fieldset className="choice">
            <legend>Apply to</legend>
            <label>
              <input
                type="radio"
                name="target"
                checked={target === 'order'}
                onChange={() => setTarget('order')}
              />
              This order (#{job.order_no}, {job.advance ? 'room for an advance of' : 'due'}{' '}
              {formatRupees(job.due_paise, 'paise')})
            </label>
            <label>
              <input
                type="radio"
                name="target"
                checked={target === 'oldest'}
                onChange={() => setTarget('oldest')}
              />
              Oldest open orders first
            </label>
          </fieldset>
        ) : (
          <p className="muted">
            Applied to the oldest open orders first; anything left over becomes customer credit.
          </p>
        )}
        <FormField
          label="Amount received (whole rupees)"
          required
          error={error('amount')}
          hint={
            exceedsDue
              ? 'More than this order owes: the extra becomes customer credit (it is not applied automatically).'
              : undefined
          }
        >
          {(p) => (
            <NumberField
              {...p}
              value={amount}
              onChange={setAmount}
              decimals={0}
              placeholder="0"
              data-autofocus
            />
          )}
        </FormField>
        <div className="grid-2">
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
          <FormField label="Payment mode" error={error('mode')}>
            {(p) => (
              <Select
                {...p}
                value={modeId}
                onChange={setModeId}
                placeholder="Not set"
                options={(reference.data?.payment_modes ?? []).map((m) => ({
                  value: String(m.id),
                  label: m.name,
                }))}
              />
            )}
          </FormField>
        </div>
        <FormField label="Reference (UPI / UTR / cheque no., optional)" error={error('reference')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="text"
              maxLength={80}
              value={ref}
              onChange={(e) => setRef(e.target.value)}
            />
          )}
        </FormField>
        <FormField label="Note (optional)" error={error('note')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="text"
              maxLength={500}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}
