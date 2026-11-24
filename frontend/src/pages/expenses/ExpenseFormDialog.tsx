import { useState, type FormEvent } from 'react';
import { useExpenseCategories, useLedger } from '../../api/hooks/ledgers';
import { useReference } from '../../api/hooks/reference';
import type { ExpenseOut } from '../../api/ledgerTypes';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';

/** Add an expense (`expense` null) or edit one. Any signed-in user may do both; every edit keeps its history. */
export function ExpenseFormDialog({ expense, onClose }: { expense: ExpenseOut | null; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger<ExpenseOut>();
  const idem = useIdempotencyKey();
  const categories = useExpenseCategories();
  const reference = useReference();
  const editing = expense !== null;
  const [date, setDate] = useState(expense?.expense_date ?? todayISO());
  const [categoryId, setCategoryId] = useState(expense ? String(expense.category_id) : '');
  const [description, setDescription] = useState(expense?.description ?? '');
  const [amount, setAmount] = useState(expense ? String(expense.amount_paise / 100) : '');
  const [vendor, setVendor] = useState(expense?.vendor ?? '');
  const [due, setDue] = useState(expense?.due_date ?? '');
  const [paidNow, setPaidNow] = useState(false);
  const [modeId, setModeId] = useState('');
  const [ref, setRef] = useState('');
  const [reason, setReason] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const problems: Record<string, string> = {};
  if (!isISODate(date)) problems.date = 'Enter a valid date';
  if (!categoryId) problems.category = 'Choose a category';
  if (description.trim() === '') problems.description = 'Enter a description';
  if (amount === '' || Number(amount) <= 0) problems.amount = 'Enter an amount above 0 (up to two decimals)';
  if (due !== '' && !isISODate(due)) problems.due = 'Enter a valid date';
  const show = (k: string) => (submitted ? problems[k] : undefined);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: Record<string, unknown> = {
      expense_date: date,
      category_id: Number(categoryId),
      description: description.trim(),
      amount_rupees: amount,
      vendor: vendor.trim() || null,
      due_date: due || null,
    };
    if (editing) body.reason = reason.trim() || null;
    else if (paidNow)
      body.paid = { paid_on: date, mode_id: modeId ? Number(modeId) : null, reference: ref.trim() || null };
    ledger.mutate(
      editing
        ? { path: `/expenses/${expense.id}`, method: 'patch', body }
        : { path: '/expenses', body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: (saved) => {
          idem.reset();
          toast.success(editing ? 'Expense updated' : 'Expense recorded');
          for (const w of (saved as ExpenseOut).warnings ?? []) toast.error(w);
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };

  return (
    <Modal
      open
      title={editing ? `Edit expense #${expense.id}` : 'Add expense'}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={ledger.isPending}>
            Cancel
          </button>
          <button type="submit" form="expense-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : editing ? 'Save changes' : 'Save expense'}
          </button>
        </>
      }
    >
      <form id="expense-form" className="stack" onSubmit={submit} noValidate>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <p className="muted">
          Salary, wages, bonus and advances to workers are not recorded here: use Workers, so they are never
          counted twice.
        </p>
        <div className="grid-2">
          <FormField label="Date" required error={show('date')}>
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
          <FormField label="Category" required error={show('category')}>
            {(p) => (
              <Select
                {...p}
                value={categoryId}
                onChange={setCategoryId}
                placeholder="Choose..."
                options={(categories.data?.items ?? []).map((c) => ({ value: String(c.id), label: c.name }))}
              />
            )}
          </FormField>
        </div>
        <FormField label="Description" required error={show('description')}>
          {(p) => (
            <input
              {...p}
              className="control"
              maxLength={200}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              data-autofocus
            />
          )}
        </FormField>
        <div className="grid-2">
          <FormField label="Amount (rupees)" required error={show('amount')}>
            {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={2} />}
          </FormField>
          <FormField label="Vendor (optional)">
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={120}
                value={vendor}
                onChange={(e) => setVendor(e.target.value)}
              />
            )}
          </FormField>
        </div>
        <FormField label="Due date (optional)" error={show('due')} hint="For a bill that is paid later">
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
        {editing ? (
          <FormField label="Why is it being changed? (optional)">
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            )}
          </FormField>
        ) : (
          <>
            <label className="check">
              <input type="checkbox" checked={paidNow} onChange={(e) => setPaidNow(e.target.checked)} />
              Paid now (the full amount)
            </label>
            {paidNow ? (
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
                      maxLength={80}
                      value={ref}
                      onChange={(e) => setRef(e.target.value)}
                    />
                  )}
                </FormField>
              </div>
            ) : null}
          </>
        )}
      </form>
    </Modal>
  );
}
