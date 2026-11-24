import { useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useLedger, useWorker } from '../../api/hooks/ledgers';
import type { SalaryPeriodOut } from '../../api/ledgerTypes';
import { ErrorState } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { MoneyDialog } from '../../components/MoneyDialog';
import { NumberField } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Spinner } from '../../components/Spinner';
import { Table, type Column } from '../../components/Table';
import { Tile } from '../../components/Tile';
import { useToast } from '../../components/Toast';
import { isISODate, todayISO } from '../../lib/dates';
import { formatDate } from '../../lib/format';
import { submitErrorMessage } from '../../lib/idempotency';
import { StatusBadge, Struck, VoidDialog, useVoidTarget } from '../ledgerUi';

export default function WorkerDetail() {
  const id = Number(useParams().id);
  const query = useWorker(id);
  const [dialog, setDialog] = useState<'advance' | 'salary' | 'left' | null>(null);
  const toast = useToast();
  const ledger = useLedger();
  const [voidTarget, setVoidTarget] = useVoidTarget();
  const w = query.data;
  if (query.isPending) return <Spinner />;
  if (query.isError || !w)
    return (
      <ErrorState
        error={query.error}
        title="Could not load the worker"
        onRetry={() => void query.refetch()}
      />
    );

  const columns: Column<SalaryPeriodOut>[] = [
    { key: 'period', header: 'Month', render: (p) => <Link to={`/salary/${p.id}`}>{p.period}</Link> },
    { key: 'cost', header: 'Salary cost', numeric: true, render: (p) => <Money paise={p.cost_paise} /> },
    {
      key: 'rec',
      header: 'Advance recovered',
      numeric: true,
      render: (p) => <Money paise={p.recovered_paise} />,
    },
    { key: 'paid', header: 'Paid', numeric: true, render: (p) => <Money paise={p.paid_paise} /> },
    {
      key: 'out',
      header: 'Outstanding',
      numeric: true,
      render: (p) => <Money paise={p.outstanding_paise} />,
    },
    { key: 'status', header: 'Period', render: (p) => <StatusBadge status={p.status} /> },
  ];
  const current = w.salary_history.find((h) => h.effective_from <= todayISO());
  return (
    <>
      <PageHeader
        title={w.name}
        subtitle={`Joined ${formatDate(w.joined_on)}${w.left_on ? `, left ${formatDate(w.left_on)}` : ''}${w.active ? '' : ' - inactive'}`}
        actions={
          <>
            <Link className="btn" to="/workers">
              All workers
            </Link>
            <button type="button" className="btn" onClick={() => setDialog('salary')}>
              Change salary
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setDialog('advance')}>
              Give advance
            </button>
            {w.active ? (
              <button type="button" className="btn" onClick={() => setDialog('left')}>
                Worker left the shop
              </button>
            ) : (
              <button
                type="button"
                className="btn"
                disabled={ledger.isPending}
                onClick={() =>
                  ledger.mutate(
                    { path: `/workers/${w.id}`, method: 'patch', body: { left_on: null, active: true } },
                    {
                      onSuccess: () => toast.success(`${w.name} is working again`),
                      onError: (e) => toast.error(submitErrorMessage(e)),
                    },
                  )
                }
              >
                Worker is back
              </button>
            )}
          </>
        }
      />
      <div className="stack">
        <div className="tiles" aria-label="Balances">
          <Tile
            label="Monthly salary"
            value={<Money paise={current?.monthly_paise} />}
            note="A change applies from the next month generated"
          />
          <Tile
            label="Advance outstanding"
            value={<Money paise={w.advance_outstanding_paise} />}
            note="Given and not yet taken back from salary"
          />
        </div>
        <Table
          caption="Salary months"
          columns={columns}
          rows={w.periods}
          rowKey={(p) => p.id}
          emptyMessage="No months generated yet. Use Workers > Salary by month."
        />
        <section className="card stack" aria-label="Salary history">
          <h2 className="section-title">Salary history</h2>
          <ul className="plain">
            {w.salary_history.map((h) => (
              <li key={h.effective_from}>
                From {formatDate(h.effective_from)}: <Money paise={h.monthly_paise} /> a month
              </li>
            ))}
          </ul>
        </section>
        <section className="card stack" aria-label="Advances">
          <h2 className="section-title">Advances given</h2>
          <p className="muted">
            An advance is cash out and money the worker owes back. It is never an expense; it is taken back
            through the salary month.
          </p>
          {w.advances.length === 0 ? (
            <p className="muted">None.</p>
          ) : (
            <ul className="plain">
              {w.advances.map((a) => (
                <li key={a.id}>
                  <Struck voided={a.voided}>
                    {formatDate(a.date ?? '')} - <Money paise={a.amount_paise} />{' '}
                    {a.mode ? `(${a.mode})` : ''} {a.note ?? ''}
                  </Struck>{' '}
                  {!a.voided ? (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() =>
                        setVoidTarget({
                          path: `/worker-advances/${a.id}/void`,
                          question: <>Void this advance?</>,
                        })
                      }
                    >
                      Void
                    </button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      {dialog === 'advance' ? (
        <MoneyDialog
          title={`Advance to ${w.name}`}
          path={`/workers/${w.id}/advances`}
          dateKey="paid_on"
          dateLabel="Given on"
          showNote
          submitLabel="Record advance"
          successMessage="Advance recorded"
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog === 'salary' ? <SalaryDialog workerId={w.id} onClose={() => setDialog(null)} /> : null}
      {dialog === 'left' ? (
        <LeftDialog
          workerId={w.id}
          name={w.name}
          joinedOn={w.joined_on}
          advancePaise={w.advance_outstanding_paise ?? 0}
          openMonths={w.periods.filter((p) => p.status === 'open' && p.outstanding_paise > 0).length}
          onClose={() => setDialog(null)}
        />
      ) : null}
      <VoidDialog target={voidTarget} onClose={() => setVoidTarget(null)} />
    </>
  );
}

/** A worker who left stays in the books (their pay history is never erased); they just stop being a current worker. */
function LeftDialog({
  workerId,
  name,
  joinedOn,
  advancePaise,
  openMonths,
  onClose,
}: {
  workerId: number;
  name: string;
  joinedOn: string;
  advancePaise: number;
  openMonths: number;
  onClose: () => void;
}) {
  const toast = useToast();
  const ledger = useLedger();
  const [on, setOn] = useState(todayISO());
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problem = !isISODate(on)
    ? 'Enter a valid date'
    : on < joinedOn
      ? 'The last working day cannot be before the joining date'
      : undefined;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (problem) return;
    ledger.mutate(
      { path: `/workers/${workerId}`, method: 'patch', body: { left_on: on, active: false } },
      {
        onSuccess: () => {
          toast.success(`${name} is marked as left`);
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={`${name} left the shop`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="left-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Mark as left'}
          </button>
        </>
      }
    >
      <form id="left-form" className="stack" onSubmit={submit} noValidate>
        <p>
          {name} will no longer appear in the list of workers, and no salary will be made for the months after the
          last working day. Their salary, advances and payments stay in the records, so the accounts stay correct.
          You can bring them back with <strong>Worker is back</strong>.
        </p>
        {advancePaise > 0 ? (
          <div className="banner banner-warn" role="status">
            {name} still owes <Money paise={advancePaise} /> of advance. It can be taken back from the last salary.
          </div>
        ) : null}
        {openMonths > 0 ? (
          <div className="banner banner-warn" role="status">
            {openMonths} {openMonths === 1 ? 'month still has' : 'months still have'} salary left to pay. You can pay it
            from Workers &gt; Salary by month.
          </div>
        ) : null}
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField label="Last working day" required error={submitted ? problem : undefined}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="date"
              value={on}
              onChange={(e) => setOn(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}

function SalaryDialog({ workerId, onClose }: { workerId: number; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const [from, setFrom] = useState(todayISO());
  const [amount, setAmount] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (!isISODate(from)) problems.from = 'Enter a valid date';
  if (amount === '') problems.amount = 'Enter the new monthly salary';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    ledger.mutate(
      { path: `/workers/${workerId}/salary`, body: { effective_from: from, monthly_salary_rupees: amount } },
      {
        onSuccess: () => {
          toast.success('Salary recorded. It applies from the next month generated.');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Change salary"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="salary-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Save salary'}
          </button>
        </>
      }
    >
      <form id="salary-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          The old salary stays in the history. Months already generated keep the salary they were generated
          with.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="Effective from" required error={show('from')}>
            {(p) => (
              <input
                {...p}
                className="control"
                type="date"
                value={from}
                onChange={(e) => setFrom(e.target.value)}
              />
            )}
          </FormField>
          <FormField label="New monthly salary (rupees)" required error={show('amount')}>
            {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={2} data-autofocus />}
          </FormField>
        </div>
      </form>
    </Modal>
  );
}
