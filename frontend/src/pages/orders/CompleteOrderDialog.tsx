import { useState, type FormEvent } from 'react';
import { useCompleteOrder } from '../../api/hooks/orders';
import type { CompleteOrderBody, JobOut } from '../../api/types';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { formatRupees } from '../../lib/format';
import { errorMessage } from '../../components/ErrorState';

interface Props {
  job: JobOut | null;
  /** the owner may adjust the final bill (a discount is negative); it needs a note */
  isOwner: boolean;
  onClose: () => void;
}

/** Completing an order sets the final bill from the ACTUAL finished weight: weight x price, whole rupees. */
export function CompleteOrderDialog({ job, ...rest }: Props) {
  return job ? <CompleteBody job={job} {...rest} /> : null;
}

function CompleteBody({ job, isOwner, onClose }: Omit<Props, 'job'> & { job: JobOut }) {
  const toast = useToast();
  const complete = useCompleteOrder(job.id);
  const [weight, setWeight] = useState('');
  const [price, setPrice] = useState(job.price_per_kg != null ? String(job.price_per_kg) : '');
  const [date, setDate] = useState(todayISO());
  const [adjust, setAdjust] = useState('');
  const [note, setNote] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const adjustment = adjust === '' ? 0 : Number(adjust);
  const problems: Record<string, string> = {};
  if (weight === '' || Number(weight) <= 0) problems.weight = 'Enter the actual finished weight in kg';
  if (price === '' || Number(price) <= 0) problems.price = 'Enter the price per kg';
  if (!isISODate(date)) problems.date = 'Enter a valid date';
  if (!Number.isInteger(adjustment)) problems.adjust = 'The adjustment must be a whole number of rupees';
  else if (adjustment !== 0 && note.trim() === '') problems.note = 'Say why the bill is adjusted';
  const show = (key: string) => (submitted ? problems[key] : undefined);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: CompleteOrderBody = {
      final_weight_kg: weight,
      final_price_per_kg: price,
      completed_on: date,
      ...(isOwner && adjustment !== 0 ? { bill_adjustment_rupees: adjustment, bill_note: note.trim() } : {}),
    };
    complete.mutate(body, {
      onSuccess: (done) => {
        toast.success(`Order #${done.order_no} completed - bill ${formatRupees(done.amount_rupees)}`);
        onClose();
      },
      onError: (err) => setFormError(errorMessage(err)),
    });
  };

  return (
    <Modal
      open
      title={`Complete order #${job.order_no}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={complete.isPending}>
            Cancel
          </button>
          <button
            type="submit"
            form="complete-form"
            className="btn btn-primary"
            disabled={complete.isPending}
          >
            {complete.isPending ? 'Saving...' : 'Complete and bill'}
          </button>
        </>
      }
    >
      <form id="complete-form" className="stack" onSubmit={submit} noValidate>
        <p>
          The bill is the <strong>actual finished weight</strong> times the price per kg, rounded to whole
          rupees. Expected from the estimate:{' '}
          <strong>
            {job.expected_amount_rupees != null ? formatRupees(job.expected_amount_rupees) : '-'}
          </strong>
          {job.advance_paise > 0 ? (
            <>
              ; advance held: <strong>{formatRupees(job.advance_paise, 'paise')}</strong> (it stays linked to
              this order; any part above the final bill becomes customer credit)
            </>
          ) : null}
          .
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="Actual finished weight (kg)" required error={show('weight')}>
            {(p) => (
              <NumberField
                {...p}
                value={weight}
                onChange={setWeight}
                decimals={3}
                placeholder="0"
                data-autofocus
              />
            )}
          </FormField>
          <FormField label="Price per kg" required error={show('price')}>
            {(p) => <NumberField {...p} value={price} onChange={setPrice} decimals={4} />}
          </FormField>
        </div>
        <FormField label="Completed on" required error={show('date')}>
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
        {isOwner ? (
          <>
            <FormField
              label="Bill adjustment (whole rupees, optional; negative = discount)"
              error={show('adjust')}
            >
              {(p) => (
                <NumberField
                  {...p}
                  value={adjust}
                  onChange={setAdjust}
                  decimals={0}
                  allowNegative
                  placeholder="0"
                />
              )}
            </FormField>
            {adjustment !== 0 ? (
              <FormField label="Reason for the adjustment" required error={show('note')}>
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
            ) : null}
          </>
        ) : null}
      </form>
    </Modal>
  );
}
