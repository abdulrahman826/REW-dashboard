import { useState, type FormEvent } from 'react';
import { useAdjustBill } from '../../api/hooks/orders';
import type { JobDetail } from '../../api/types';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { useToast } from '../../components/Toast';
import { formatRupees } from '../../lib/format';

interface Props {
  job: JobDetail | null;
  onClose: () => void;
}

/** The owner's last step on a finished order: a discount or an extra charge on top of the calculated bill. */
export function AdjustBillDialog({ job, onClose }: Props) {
  return job ? <AdjustBody job={job} onClose={onClose} /> : null;
}

function AdjustBody({ job, onClose }: { job: JobDetail; onClose: () => void }) {
  const toast = useToast();
  const adjust = useAdjustBill(job.id);
  const current = job.bill_adjustment_rupees ?? 0;
  const calculated = job.amount_rupees - current;
  const [kind, setKind] = useState<'discount' | 'charge'>(current > 0 ? 'charge' : 'discount');
  const [amount, setAmount] = useState(current === 0 ? '' : String(Math.abs(current)));
  const [note, setNote] = useState(job.bill_note ?? '');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const value = amount === '' ? 0 : Number(amount);
  const signed = kind === 'discount' ? -value : value;
  const finalBill = calculated + signed;
  const problems: Record<string, string> = {};
  if (!Number.isInteger(value) || value < 0) problems.amount = 'Enter a whole number of rupees';
  else if (finalBill < 0) problems.amount = 'The discount cannot be more than the bill';
  if (value !== 0 && note.trim() === '') problems.note = 'Say why the bill is changed';
  const show = (key: string) => (submitted ? problems[key] : undefined);
  const toCredit = finalBill < 0 ? 0 : Math.max(0, job.paid_paise / 100 - finalBill);

  const send = (adjustment: number, why: string | null) => {
    adjust.mutate(
      { adjustment_rupees: adjustment, note: why },
      {
        onSuccess: (done) => {
          toast.success(`Final bill of order #${done.order_no}: ${formatRupees(done.amount_rupees)}`);
          onClose();
        },
        onError: (err) => setFormError(errorMessage(err)),
      },
    );
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    send(signed, value === 0 ? null : note.trim());
  };

  return (
    <Modal
      open
      title={`Change the final bill of order #${job.order_no}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={adjust.isPending}>
            Cancel
          </button>
          {current !== 0 ? (
            <button
              type="button"
              className="btn"
              disabled={adjust.isPending}
              onClick={() => {
                setFormError(null);
                send(0, null);
              }}
            >
              Remove the change
            </button>
          ) : null}
          <button type="submit" form="adjust-form" className="btn btn-primary" disabled={adjust.isPending}>
            {adjust.isPending ? 'Saving...' : 'Save final bill'}
          </button>
        </>
      }
    >
      <form id="adjust-form" className="stack" onSubmit={submit} noValidate>
        <p>
          Bill from the weight and the price: <strong>{formatRupees(calculated)}</strong>. Use this only for a
          discount or an extra charge that the weight and price do not show.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="Change">
            {(p) => (
              <select
                {...p}
                className="control"
                value={kind}
                onChange={(e) => setKind(e.target.value as 'discount' | 'charge')}
              >
                <option value="discount">Discount (less to pay)</option>
                <option value="charge">Extra charge (more to pay)</option>
              </select>
            )}
          </FormField>
          <FormField label="Amount (whole rupees)" error={show('amount')}>
            {(p) => (
              <NumberField {...p} value={amount} onChange={setAmount} decimals={0} placeholder="0" data-autofocus />
            )}
          </FormField>
        </div>
        <FormField label="Reason" required={value !== 0} error={show('note')}>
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
        <p>
          Final bill: <strong>{formatRupees(Math.max(0, finalBill))}</strong>
          {toCredit > 0 ? (
            <>
              {' '}
              - {formatRupees(toCredit)} already paid is above it and will be kept as customer credit.
            </>
          ) : null}
        </p>
      </form>
    </Modal>
  );
}
