import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useGeneratePeriods, useLedger, useSalaryPeriods, useWorkers } from '../../api/hooks/ledgers';
import type { SalaryPeriodOut, WorkerOut } from '../../api/ledgerTypes';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { NumberField } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Table, type Column } from '../../components/Table';
import { Tabs } from '../../components/Tabs';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { submitErrorMessage } from '../../lib/idempotency';
import { StatusBadge } from '../ledgerUi';

export default function WorkersList() {
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader
        title="Workers"
        subtitle="Employees, their salary history, advances and monthly pay. Owner only."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setAdding(true)}>
            Add worker
          </button>
        }
      />
      <Tabs
        label="Workers"
        tabs={[
          { id: 'profiles', label: 'Profiles', content: <Profiles /> },
          { id: 'salary', label: 'Salary by month', content: <Months /> },
        ]}
      />
      {adding ? <AddWorkerDialog onClose={() => setAdding(false)} /> : null}
    </>
  );
}

function Profiles() {
  const [showLeft, setShowLeft] = useState(false);
  const list = useWorkers(showLeft);
  const columns: Column<WorkerOut>[] = [
    {
      key: 'name',
      header: 'Worker',
      render: (w) => (
        <Link to={`/workers/${w.id}`}>
          {w.name}
          {w.active ? '' : ' (left)'}
        </Link>
      ),
    },
    {
      key: 'salary',
      header: 'Monthly salary',
      numeric: true,
      render: (w) => <Money paise={w.monthly_paise ?? undefined} />,
    },
    {
      key: 'adv',
      header: 'Advance outstanding',
      numeric: true,
      render: (w) => <Money paise={w.advance_outstanding_paise} />,
    },
    {
      key: 'owing',
      header: 'Salary outstanding',
      numeric: true,
      render: (w) => <Money paise={w.salary_outstanding_paise} />,
    },
  ];
  if (list.isError && !list.data)
    return (
      <ErrorState error={list.error} title="Could not load the workers" onRetry={() => void list.refetch()} />
    );
  const showLeftToggle = (
    <label className="check">
      <input type="checkbox" checked={showLeft} onChange={(e) => setShowLeft(e.target.checked)} />
      Show workers who left
    </label>
  );
  if (!list.isPending && (list.data?.items.length ?? 0) === 0)
    return (
      <div className="stack">
        {showLeftToggle}
        <EmptyState title="No workers yet">Add a worker to start the salary ledger.</EmptyState>
      </div>
    );
  return (
    <div className="stack">
      {showLeftToggle}
      <Table
        caption="Workers"
        columns={columns}
        rows={list.data?.items ?? []}
        rowKey={(w) => w.id}
        loading={list.isPending}
      />
    </div>
  );
}

function Months() {
  const toast = useToast();
  const [month, setMonth] = useState(todayISO().slice(0, 7));
  const valid = /^\d{4}-(0[1-9]|1[0-2])$/.test(month);
  const periods = useSalaryPeriods(valid ? month : todayISO().slice(0, 7));
  const generate = useGeneratePeriods();
  const columns: Column<SalaryPeriodOut>[] = [
    { key: 'worker', header: 'Worker', render: (p) => <Link to={`/salary/${p.id}`}>{p.worker}</Link> },
    { key: 'base', header: 'Salary', numeric: true, render: (p) => <Money paise={p.base_paise} /> },
    {
      key: 'adj',
      header: 'Bonus',
      numeric: true,
      render: (p) => <Money paise={p.bonus_paise + p.incentive_paise} />,
    },
    { key: 'ded', header: 'Deductions', numeric: true, render: (p) => <Money paise={p.deduction_paise} /> },
    {
      key: 'rec',
      header: 'Advance recovered',
      numeric: true,
      render: (p) => <Money paise={p.recovered_paise} />,
    },
    { key: 'payable', header: 'Payable', numeric: true, render: (p) => <Money paise={p.payable_paise} /> },
    { key: 'paid', header: 'Paid', numeric: true, render: (p) => <Money paise={p.paid_paise} /> },
    {
      key: 'out',
      header: 'Outstanding',
      numeric: true,
      render: (p) => <Money paise={p.outstanding_paise} />,
    },
    { key: 'status', header: 'Period', render: (p) => <StatusBadge status={p.status} /> },
  ];
  const run = () =>
    generate.mutate(month, {
      onSuccess: (r) => {
        const skipped = r.skipped.length
          ? `; skipped ${r.skipped.map((s) => `${s.name} (${s.reason})`).join(', ')}`
          : '';
        toast.success(`Created ${r.created.length}, already there ${r.existing}${skipped}`);
      },
      onError: (e) => toast.error(errorMessage(e)),
    });
  return (
    <div className="stack">
      <section className="card row" aria-label="Choose the month">
        <label htmlFor="salary-month">Month</label>
        <input
          id="salary-month"
          className="control"
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
        <button
          type="button"
          className="btn btn-primary"
          disabled={!valid || generate.isPending}
          onClick={run}
        >
          {generate.isPending ? 'Generating...' : "Generate this month's salaries"}
        </button>
      </section>
      <p className="muted">
        Generating is safe to repeat: a worker who already has this month is left alone. A salary change
        applies from the next month generated.
      </p>
      {periods.isError && !periods.data ? (
        <ErrorState
          error={periods.error}
          title="Could not load the month"
          onRetry={() => void periods.refetch()}
        />
      ) : !periods.isPending && (periods.data?.items.length ?? 0) === 0 ? (
        <EmptyState title="Nothing generated for this month">
          Use the button above to create the salary lines.
        </EmptyState>
      ) : (
        <Table
          caption="Salaries"
          columns={columns}
          rows={periods.data?.items ?? []}
          rowKey={(p) => p.id}
          loading={periods.isPending}
        />
      )}
    </div>
  );
}

function AddWorkerDialog({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const navigate = useNavigate();
  const ledger = useLedger<WorkerOut>();
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [joined, setJoined] = useState(todayISO());
  const [salary, setSalary] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (name.trim() === '') problems.name = "Enter the worker's name";
  if (!isISODate(joined)) problems.joined = 'Enter a valid date';
  if (salary === '') problems.salary = 'Enter the monthly salary (0 if not set yet)';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    ledger.mutate(
      {
        path: '/workers',
        body: {
          name: name.trim(),
          phone: phone.trim() || null,
          joined_on: joined,
          monthly_salary_rupees: salary,
        },
      },
      {
        onSuccess: (w) => {
          toast.success('Worker added');
          onClose();
          navigate(`/workers/${(w as WorkerOut).id}`);
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Add worker"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="worker-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Add worker'}
          </button>
        </>
      }
    >
      <form id="worker-form" className="stack" onSubmit={submit} noValidate>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField label="Name" required error={show('name')}>
          {(p) => (
            <input
              {...p}
              className="control"
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
              data-autofocus
            />
          )}
        </FormField>
        <div className="grid-2">
          <FormField label="Joined on" required error={show('joined')}>
            {(p) => (
              <input
                {...p}
                className="control"
                type="date"
                value={joined}
                onChange={(e) => setJoined(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="Monthly salary (rupees)" required error={show('salary')}>
            {(p) => <NumberField {...p} value={salary} onChange={setSalary} decimals={2} />}
          </FormField>
        </div>
        <FormField label="Phone (optional)">
          {(p) => (
            <input
              {...p}
              className="control"
              maxLength={32}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}
