import { useState } from 'react';
import { useExpenseCategories, useExpenses, useLedger, usePayrollLookalikes } from '../../api/hooks/ledgers';
import type { ExpenseCategoryOut, ExpenseOut } from '../../api/ledgerTypes';
import { useAuth } from '../../auth/AuthContext';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Select } from '../../components/Select';
import { Table, type Column } from '../../components/Table';
import { Tile } from '../../components/Tile';
import { useToast } from '../../components/Toast';
import { formatDate } from '../../lib/format';
import { StatusBadge, Struck } from '../ledgerUi';
import { ExpenseDetailDialog } from './ExpenseDetailDialog';
import { ExpenseFormDialog } from './ExpenseFormDialog';
import { RecurringCard } from './RecurringCard';

const PAGE = 25;

export default function ExpensesPage() {
  const { isOwner } = useAuth();
  const categories = useExpenseCategories();
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [unpaid, setUnpaid] = useState(false);
  const [q, setQ] = useState('');
  const [voided, setVoided] = useState(false);
  const [offset, setOffset] = useState(0);
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);

  const list = useExpenses({
    start: from || undefined,
    end: to || undefined,
    category_id: categoryId ? Number(categoryId) : undefined,
    unpaid: unpaid || undefined,
    q: q.trim() || undefined,
    include_voided: voided || undefined,
    limit: PAGE,
    offset,
  });
  const filtered = Boolean(from || to || categoryId || unpaid || q.trim() || voided);
  const reset = (set: () => void) => {
    set();
    setOffset(0);
  };
  const clear = () => {
    setFrom('');
    setTo('');
    setCategoryId('');
    setUnpaid(false);
    setQ('');
    setVoided(false);
    setOffset(0);
  };

  const columns: Column<ExpenseOut>[] = [
    {
      key: 'date',
      header: 'Date',
      render: (x) => (
        <Struck voided={x.voided}>
          <span className="nowrap">{formatDate(x.expense_date)}</span>
        </Struck>
      ),
    },
    { key: 'category', header: 'Category', render: (x) => <Struck voided={x.voided}>{x.category}</Struck> },
    {
      key: 'description',
      header: 'Description',
      render: (x) => (
        <Struck voided={x.voided}>
          <span className="cell-wide">
            {x.description}
            {x.vendor ? <span className="muted"> - {x.vendor}</span> : null}
            {x.job_id ? <span className="muted"> - order #{x.order_no ?? x.job_id}</span> : null}
          </span>
        </Struck>
      ),
    },
    {
      key: 'amount',
      header: 'Amount',
      numeric: true,
      render: (x) => (
        <Struck voided={x.voided}>
          <Money paise={x.amount_paise} />
        </Struck>
      ),
    },
    { key: 'status', header: 'Paid', render: (x) => <StatusBadge status={x.status} /> },
    {
      key: 'by',
      header: 'Entered by',
      render: (x) => (
        <span className="muted">
          {x.created_by}
          {x.updated_by ? `, edited by ${x.updated_by}` : ''}
        </span>
      ),
    },
    {
      key: 'open',
      header: <span className="sr-only">Open</span>,
      render: (x) => (
        <button
          type="button"
          className="btn"
          onClick={() => setOpenId(x.id)}
          aria-label={`Open expense ${x.id}: ${x.description}`}
        >
          Open
        </button>
      ),
    },
  ];

  const totals = list.data?.totals;
  return (
    <>
      <PageHeader
        title="Expenses"
        subtitle="Ordinary running costs. Salaries are recorded under Workers."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
            Add expense
          </button>
        }
      />
      <div className="stack">
        {isOwner && totals ? (
          <div className="tiles" aria-label="Expense totals">
            <Tile
              label="Expenses"
              value={<Money paise={totals.amount_paise} />}
              note="For the filters below, voided not counted"
            />
            <Tile
              label="Paid"
              value={<Money paise={totals.paid_paise} />}
              note="Cash paid out against them"
            />
            <Tile
              label="Still to pay"
              value={<Money paise={totals.unpaid_paise} />}
              note="Bills not yet paid"
            />
          </div>
        ) : null}

        <section className="card filters" aria-label="Filters">
          <div className="filter-grid">
            <div className="field">
              <label htmlFor="exp-from">From date</label>
              <input
                id="exp-from"
                className="control"
                type="date"
                value={from}
                onChange={(e) => reset(() => setFrom(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="exp-to">Before date</label>
              <input
                id="exp-to"
                className="control"
                type="date"
                value={to}
                onChange={(e) => reset(() => setTo(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="exp-cat">Category</label>
              <Select
                id="exp-cat"
                value={categoryId}
                onChange={(v) => reset(() => setCategoryId(v))}
                placeholder="All"
                options={(categories.data?.items ?? []).map((c) => ({ value: String(c.id), label: c.name }))}
              />
            </div>
            <div className="field">
              <label htmlFor="exp-q">Search</label>
              <input
                id="exp-q"
                className="control"
                type="search"
                value={q}
                onChange={(e) => reset(() => setQ(e.target.value))}
                placeholder="Description or vendor"
              />
            </div>
          </div>
          <div className="row">
            <label className="check">
              <input
                type="checkbox"
                checked={unpaid}
                onChange={(e) => reset(() => setUnpaid(e.target.checked))}
              />
              Not fully paid
            </label>
            {isOwner ? (
              <label className="check">
                <input
                  type="checkbox"
                  checked={voided}
                  onChange={(e) => reset(() => setVoided(e.target.checked))}
                />
                Include voided
              </label>
            ) : null}
            {filtered ? (
              <button type="button" className="btn btn-quiet" onClick={clear}>
                Clear filters
              </button>
            ) : null}
          </div>
        </section>

        <div aria-busy={list.isFetching}>
          {list.isError && !list.data ? (
            <ErrorState
              error={list.error}
              title="Could not load the expenses"
              onRetry={() => void list.refetch()}
            />
          ) : !list.isPending && (list.data?.total ?? 0) === 0 ? (
            <EmptyState title={filtered ? 'No expenses match these filters' : 'No expenses yet'}>
              {filtered ? null : 'Add the first one with the button above.'}
            </EmptyState>
          ) : (
            <>
              <Table
                caption="Expenses"
                columns={columns}
                rows={list.data?.items ?? []}
                rowKey={(x) => x.id}
                loading={list.isPending}
              />
              {!list.isPending ? (
                <Pagination total={list.data?.total ?? 0} limit={PAGE} offset={offset} onChange={setOffset} />
              ) : null}
            </>
          )}
        </div>

        {isOwner ? <CategoriesCard /> : null}
        {isOwner ? <RecurringCard /> : null}
        {isOwner ? <LookalikesCard onOpen={setOpenId} /> : null}
      </div>
      {adding ? <ExpenseFormDialog expense={null} onClose={() => setAdding(false)} /> : null}
      {openId !== null ? <ExpenseDetailDialog id={openId} onClose={() => setOpenId(null)} /> : null}
    </>
  );
}

function CategoriesCard() {
  const toast = useToast();
  const categories = useExpenseCategories();
  const ledger = useLedger();
  const [name, setName] = useState('');
  const act = (path: string, body: unknown, method: 'post' | 'patch', done: string) =>
    ledger.mutate(
      { path, body, method },
      { onSuccess: () => toast.success(done), onError: (e) => toast.error(errorMessage(e)) },
    );
  return (
    <section className="card stack" aria-label="Categories">
      <h2 className="section-title">Categories</h2>
      <p className="muted">
        Salaries and Bonuses are fed by the salary ledger and cannot be chosen for an expense. You can add,
        rename or switch off the others.
      </p>
      <ul className="plain">
        {(categories.data?.items ?? []).map((c: ExpenseCategoryOut) => (
          <li key={c.id}>
            <span className={c.active === false ? 'struck' : undefined}>{c.name}</span>{' '}
            <span className="muted">
              {c.kind === 'payroll' ? '(reserved for the salary ledger)' : `${c.entries ?? 0} entries`}
            </span>{' '}
            {c.kind === 'ordinary' ? (
              <button
                type="button"
                className="btn btn-quiet"
                onClick={() =>
                  act(
                    `/expense-categories/${c.id}`,
                    { active: !c.active },
                    'patch',
                    c.active ? 'Switched off' : 'Switched on',
                  )
                }
              >
                {c.active ? 'Switch off' : 'Switch on'}
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim()) return;
          act('/expense-categories', { name: name.trim() }, 'post', 'Category added');
          setName('');
        }}
      >
        <label htmlFor="new-category" className="sr-only">
          New category name
        </label>
        <input
          id="new-category"
          className="control"
          maxLength={60}
          placeholder="New category"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button type="submit" className="btn">
          Add category
        </button>
      </form>
    </section>
  );
}

function LookalikesCard({ onOpen }: { onOpen: (id: number) => void }) {
  const report = usePayrollLookalikes(true);
  const items = report.data?.items ?? [];
  if (items.length === 0) return null;
  return (
    <section className="card stack" aria-label="Possible duplicate payroll entries">
      <h2 className="section-title">Possible duplicate payroll entries</h2>
      <p className="muted">
        These expenses mention salary, wages, bonus, incentive or advance. If one is really pay, void it and
        record it under Workers.
      </p>
      <ul className="plain">
        {items.map((x) => (
          <li key={x.id}>
            {formatDate(x.expense_date)} - {x.description} - <Money paise={x.amount_paise} />{' '}
            <button type="button" className="btn btn-quiet" onClick={() => onOpen(x.id)}>
              Open
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
