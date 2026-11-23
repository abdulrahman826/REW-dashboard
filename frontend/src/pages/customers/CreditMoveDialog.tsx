import { useState, type FormEvent } from 'react';
import { useForfeitCredit, useRefundCredit } from '../../api/hooks/customers';
import { useReference } from '../../api/hooks/reference';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { formatRupees } from '../../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';

export type CreditMoveKind = 'refund' | 'forfeit';
interface Props {
  kind: CreditMoveKind | null;
  customer: { id: number; name: string; credit_paise: number };
  onClose: () => void;
}

/** Owner only. A refund is a real payout (cash out). A forfeiture keeps the credit as the shop's income. */
export function CreditMoveDialog({ kind, ...rest }: Props) {
  return kind ? <Body kind={kind} {...rest} /> : null;
}

function Body({ kind, customer, onClose }: Omit<Props, 'kind'> & { kind: CreditMoveKind }) {
  const toast = useToast();
  const reference = useReference();
  const refund = useRefundCredit(customer.id);
  const forfeit = useForfeitCredit(customer.id);
  const idem = useIdempotencyKey();
  const held = Math.floor(customer.credit_paise / 100);
  const [amount, setAmount] = useState(String(held));
  const [date, setDate] = useState(todayISO());
  const [modeId, setModeId] = useState('');
  const [ref, setRef] = useState('');
  const [reason, setReason] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const isRefund = kind === 'refund';
  const busy = refund.isPending || forfeit.isPending;

  const rupees = Number(amount);
  const problems: Record<string, string> = {};
  if (amount === '' || !Number.isInteger(rupees) || rupees < 1)
    problems.amount = 'Enter a whole number of rupees';
  else if (rupees > held) problems.amount = `The customer holds only ${formatRupees(held)} of credit`;
  if (reason.trim() === '')
    problems.reason = isRefund ? 'Say why the money is paid back' : 'Say why the credit is kept';
  if (!isISODate(date)) problems.date = 'Enter a valid date';
  const show = (key: string) => (submitted ? problems[key] : undefined);

  const done = (message: string) => ({
    onSuccess: () => {
      idem.reset();
      toast.success(message);
      onClose();
    },
    onError: (err: unknown) => setFormError(submitErrorMessage(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    if (isRefund) {
      const body = {
        amount_rupees: rupees,
        reason: reason.trim(),
        refunded_on: date,
        mode_id: modeId ? Number(modeId) : null,
        reference: ref.trim() || null,
      };
      refund.mutate({ body, idempotencyKey: idem.keyFor(body) }, done('Refund recorded'));
    } else {
      const body = { amount_rupees: rupees, reason: reason.trim(), decided_on: date };
      forfeit.mutate({ body, idempotencyKey: idem.keyFor(body) }, done('Credit kept as income'));
    }
  };

  return (
    <Modal
      open
      title={isRefund ? `Refund credit - ${customer.name}` : `Keep credit as income - ${customer.name}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="submit"
            form="credit-move-form"
            className={`btn ${isRefund ? 'btn-primary' : 'btn-danger'}`}
            disabled={busy}
          >
            {busy ? 'Saving...' : isRefund ? 'Record refund' : 'Keep as income'}
          </button>
        </>
      }
    >
      <form id="credit-move-form" className="stack" onSubmit={submit} noValidate>
        <p>
          Credit held: <strong>{formatRupees(customer.credit_paise, 'paise')}</strong>.{' '}
          {isRefund
            ? 'Record this only when the money has actually been paid back. It is cash out; revenue does not change.'
            : 'The customer’s money becomes the shop’s income, counted on this date. This is your decision and it is recorded with the reason; it can be voided.'}
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="Amount (whole rupees)" required error={show('amount')}>
            {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={0} data-autofocus />}
          </FormField>
          <FormField label={isRefund ? 'Date paid back' : 'Decided on'} required error={show('date')}>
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
        {isRefund ? (
          <div className="grid-2">
            <FormField label="Payment mode">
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
            <FormField label="Reference (optional)">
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
          </div>
        ) : null}
        <FormField label="Reason" required error={show('reason')}>
          {(p) => (
            <textarea
              {...p}
              className="control"
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}
