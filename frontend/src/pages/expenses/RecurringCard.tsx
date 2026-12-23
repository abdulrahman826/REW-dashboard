import { useState, type FormEvent } from 'react';
import { useExpenseCategories, useLedger, useRecurring } from '../../api/hooks/ledgers';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Money } from '../../components/Money';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { todayISO } from '../../lib/dates';

/** Owner only. Templates for monthly costs; nothing is booked until "Create this month's entries" is pressed. */
export function RecurringCard() {
  const toast = useToast();
  const list = useRecurring();
  const categories = useExpenseCategories();
  const ledger = useLedger();
  const [month, setMonth] = useState(todayISO().slice(0, 7));
  const [categoryId, setCategoryId] = useState('');
  const [description, setDescription] = useState('');
  const [amount, setAmount] = useState('');
  const [day, setDay] = useState('1');
  const [submitted, setSubmitted] = useState(false);
  const problems: Record<string, string> = {};
  if (!categoryId) problems.category = 'Choose a category';
  if (!description.trim()) problems.description = 'Enter a description';
  if (amount === '' || Number(amount) <= 0) problems.amount = 'Enter an amount above 0';
  if (Number(day) < 1 || Number(day) > 28) problems.day = 'Enter a day from 1 to 28';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const run = (
    path: string,
    body: unknown,
    method: 'post' | 'patch',
    done: (r: unknown) => string,
    after?: () => void,
  ) =>
    ledger.mutate(
      { path, body, method },
      {
        onSuccess: (r) => {
          toast.success(done(r));
          after?.();
        },
        onError: (e) => toast.error(errorMessage(e)),
      },
    );
  const add = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    if (Object.keys(problems).length > 0) return;
    run(
      '/recurring-expenses',
      {
        category_id: Number(categoryId),
        description: description.trim(),
        amount_rupees: amount,
        day_of_month: Number(day),
      },
      'post',
      () => 'Recurring expense added',
      () => {
        setSubmitted(false);
        setDescription('');
        setAmount('');
      },
    );
  };
  const items = list.data?.items ?? [];
  const names = Object.fromEntries((categories.data?.items ?? []).map((c) => [c.id, c.name]));
  return (
    <section className="card stack" aria-label="Recurring expenses">
      <h2 className="section-title">Recurring expenses</h2>
      <p className="muted">
        Costs that repeat every month, such as rent. Nothing is booked by itself: press the button to create
        the month's entries (it is safe to press twice).
      </p>
      {items.length === 0 ? (
        <p className="muted">None yet.</p>
      ) : (
        <ul className="plain">
          {items.map((t) => (
            <li key={t.id}>
              <span className={t.active ? undefined : 'struck'}>
                {t.description} ({names[t.category_id]}) - <Money paise={t.amount_paise} /> on day{' '}
                {t.day_of_month}
              </span>{' '}
              <button
                type="button"
                className="btn btn-quiet"
                onClick={() =>
                  run(`/recurring-expenses/${t.id}`, { active: !t.active }, 'patch', () =>
                    t.active ? 'Switched off' : 'Switched on',
                  )
                }
              >
                {t.active ? 'Switch off' : 'Switch on'}
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="row">
        <label htmlFor="rec-month">Month</label>
        <input
          id="rec-month"
          className="control"
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
        <button
          type="button"
          className="btn btn-primary"
          disabled={ledger.isPending || !/^\d{4}-(0[1-9]|1[0-2])$/.test(month)}
          onClick={() =>
            run('/recurring-expenses/generate', { month }, 'post', (r) => {
              const x = r as { created: unknown[]; existing: number };
              return `Created ${x.created.length}, already there ${x.existing}`;
            })
          }
        >
          Create this month's entries
        </button>
      </div>
      <form className="stack" onSubmit={add} noValidate aria-label="Add a recurring expense">
        <div className="grid-2">
          <FormField label="Category" required error={show('category')}>
            {(p) => (
              <Select
                {...p}
                value={categoryId}
                onChange={setCategoryId}
                placeholder="Choose..."
                options={(categories.data?.items ?? [])
                  .filter((c) => c.kind === 'ordinary' && c.active)
                  .map((c) => ({ value: String(c.id), label: c.name }))}
              />
            )}
          </FormField>
          <FormField label="Description" required error={show('description')}>
            {(p) => (
              <input
                {...p}
                className="control"
                maxLength={200}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            )}
          </FormField>
        </div>
        <div className="grid-2">
          <FormField label="Amount (rupees)" required error={show('amount')}>
            {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={2} />}
          </FormField>
          <FormField label="Day of the month (1 to 28)" required error={show('day')}>
            {(p) => <NumberField {...p} value={day} onChange={setDay} decimals={0} />}
          </FormField>
        </div>
        <div className="row">
          <button type="submit" className="btn">
            Add recurring expense
          </button>
        </div>
      </form>
    </section>
  );
}
