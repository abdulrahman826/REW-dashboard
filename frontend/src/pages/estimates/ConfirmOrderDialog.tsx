import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useConfirmEstimate } from '../../api/hooks/estimates';
import { useReference } from '../../api/hooks/reference';
import type { ConfirmEstimateBody } from '../../api/types';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { formatRupees } from '../../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';

interface Props {
  open: boolean;
  estimate: { id: number; customer: string | null; sellValue: number };
  onClose: () => void;
}

const MAX_RUPEES = 100_000_000;

/** Turns an estimate into a pending order. An advance may be taken in the same step; nothing is billed yet. */
export function ConfirmOrderDialog({ open, ...rest }: Props) {
  return open ? <ConfirmBody {...rest} /> : null;
}

function ConfirmBody({ estimate, onClose }: Omit<Props, 'open'>) {
  const navigate = useNavigate();
  const toast = useToast();
  const reference = useReference();
  const confirm = useConfirmEstimate(estimate.id);
  const idem = useIdempotencyKey();
  const [name, setName] = useState('');
  const [notes, setNotes] = useState('');
  const [advance, setAdvance] = useState('');
  const [date, setDate] = useState(todayISO());
  const [modeId, setModeId] = useState('');
  const [ref, setRef] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const needsName = estimate.customer === null;
  const rupees = Number(advance);
  const problems: Record<string, string> = {};
  if (needsName && name.trim() === '') problems.name = "Enter the customer's name";
  if (advance !== '' && (!Number.isInteger(rupees) || rupees < 1))
    problems.advance = 'The advance must be a whole number of rupees, at least 1';
  else if (rupees > MAX_RUPEES) problems.advance = `The advance can be at most ${formatRupees(MAX_RUPEES)}`;
  if (advance !== '' && !isISODate(date)) problems.date = 'Enter a valid date';
  const show = (key: string) => (submitted ? problems[key] : undefined);
  const aboveEstimate = advance !== '' && Number.isInteger(rupees) && rupees > estimate.sellValue;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: ConfirmEstimateBody = {
      ...(needsName ? { customer_name: name.trim() } : {}),
      ...(notes.trim() ? { notes: notes.trim() } : {}),
      ...(advance !== ''
        ? {
            advance: {
              amount_rupees: rupees,
              paid_on: date,
              mode_id: modeId ? Number(modeId) : null,
              reference: ref.trim() || null,
            },
          }
        : {}),
    };
    confirm.mutate(
      { body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: (r) => {
          idem.reset();
          toast.success(`Order #${r.order.order_no} confirmed`);
          onClose();
          navigate(`/orders/${r.order.id}`);
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };

  return (
    <Modal
      open
      title={`Confirm order from estimate #${estimate.id}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={confirm.isPending}>
            Cancel
          </button>
          <button type="submit" form="confirm-form" className="btn btn-primary" disabled={confirm.isPending}>
            {confirm.isPending ? 'Saving...' : 'Confirm order'}
          </button>
        </>
      }
    >
      <form id="confirm-form" className="stack" onSubmit={submit} noValidate>
        <p>
          The order starts as <strong>pending</strong>. Nothing is billed until it is completed with the
          actual finished weight. Expected value: <strong>{formatRupees(estimate.sellValue)}</strong>.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        {needsName ? (
          <FormField label="Customer name" required error={show('name')}>
            {(p) => (
              <input
                {...p}
                className="control"
                type="text"
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
                data-autofocus
              />
            )}
          </FormField>
        ) : (
          <p>
            Customer: <strong>{estimate.customer}</strong>
          </p>
        )}
        <FormField
          label="Advance received now (whole rupees, optional)"
          error={show('advance')}
          hint={
            aboveEstimate
              ? 'More than the estimate: only the estimate is held on the order, the rest becomes customer credit.'
              : 'Held on the order as an advance. It stays linked to the order after the final bill.'
          }
        >
          {(p) => <NumberField {...p} value={advance} onChange={setAdvance} decimals={0} placeholder="0" />}
        </FormField>
        {advance !== '' ? (
          <div className="grid-2">
            <FormField label="Date received" error={show('date')}>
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
            <FormField label="Reference (UPI / UTR / cheque no., optional)">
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
        <FormField label="Order notes (optional)">
          {(p) => (
            <input
              {...p}
              className="control"
              type="text"
              maxLength={500}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}
