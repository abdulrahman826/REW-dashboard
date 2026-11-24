import { useState, type FormEvent, type ReactNode } from 'react';
import { useLedger } from '../api/hooks/ledgers';
import { useReference } from '../api/hooks/reference';
import { isISODate, todayISO } from '../lib/dates';
import { formatRupees } from '../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../lib/idempotency';
import { FormField } from './FormField';
import { Modal } from './Modal';
import { NumberField } from './NumberField';
import { Select } from './Select';
import { useToast } from './Toast';

interface Props {
  title: string;
  /** POST target, e.g. `/purchases/4/payments` */
  path: string;
  intro?: ReactNode;
  amountLabel?: string;
  dateLabel?: string;
  /** body key that carries the date (`paid_on`, `drawn_on`); omit to send no date */
  dateKey?: string;
  showMode?: boolean;
  showReference?: boolean;
  showNote?: boolean;
  /** the most that can be entered, in paise (the screen already knows what is outstanding) */
  maxPaise?: number;
  defaultAmount?: string;
  submitLabel: string;
  successMessage: string;
  onClose: () => void;
}

/**
 * One form for every cash event of the ledgers (supplier payment or advance, expense payment, worker advance, salary
 * payment, drawing): amount in rupees with up to two decimals, date, optional mode / reference / note. The amount goes
 * as a decimal STRING and the POST carries an Idempotency-Key, so a retried save is never written twice.
 */
export function MoneyDialog({ onClose, ...props }: Props) {
  return <Body {...props} onClose={onClose} />;
}

function Body({
  title,
  path,
  intro,
  amountLabel = 'Amount (rupees)',
  dateLabel = 'Date',
  dateKey,
  showMode = true,
  showReference = true,
  showNote = false,
  maxPaise,
  defaultAmount = '',
  submitLabel,
  successMessage,
  onClose,
}: Props) {
  const toast = useToast();
  const reference = useReference();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const [amount, setAmount] = useState(defaultAmount);
  const [date, setDate] = useState(todayISO());
  const [modeId, setModeId] = useState('');
  const [ref, setRef] = useState('');
  const [note, setNote] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const problems: Record<string, string> = {};
  if (amount === '' || Number(amount) <= 0) problems.amount = 'Enter an amount above 0 (up to two decimals)';
  else if (maxPaise !== undefined && Math.round(Number(amount) * 100) > maxPaise)
    problems.amount = `At most ${formatRupees(maxPaise, 'paise')} can be entered here`;
  if (dateKey && !isISODate(date)) problems.date = 'Enter a valid date';
  const show = (k: string) => (submitted ? problems[k] : undefined);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: Record<string, unknown> = { amount_rupees: amount };
    if (dateKey) body[dateKey] = date;
    if (showMode && modeId) body.mode_id = Number(modeId);
    if (showReference && ref.trim()) body.reference = ref.trim();
    if (showNote && note.trim()) body.note = note.trim();
    ledger.mutate(
      { path, body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success(successMessage);
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };

  return (
    <Modal
      open
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={ledger.isPending}>
            Cancel
          </button>
          <button type="submit" form="money-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : submitLabel}
          </button>
        </>
      }
    >
      <form id="money-form" className="stack" onSubmit={submit} noValidate>
        {intro ? <p>{intro}</p> : null}
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label={amountLabel} required error={show('amount')}>
            {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={2} data-autofocus />}
          </FormField>
          {dateKey ? (
            <FormField label={dateLabel} required error={show('date')}>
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
          ) : null}
        </div>
        {showMode || showReference ? (
          <div className="grid-2">
            {showMode ? (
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
            ) : null}
            {showReference ? (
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
            ) : null}
          </div>
        ) : null}
        {showNote ? (
          <FormField label="Note (optional)">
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
      </form>
    </Modal>
  );
}
