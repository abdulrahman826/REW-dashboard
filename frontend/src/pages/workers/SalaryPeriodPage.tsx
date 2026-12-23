import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useLedger, useSalaryPeriod } from '../../api/hooks/ledgers';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { MoneyDialog } from '../../components/MoneyDialog';
import { NumberField } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Select } from '../../components/Select';
import { Spinner } from '../../components/Spinner';
import { Tile } from '../../components/Tile';
import { useToast } from '../../components/Toast';
import { formatDate, formatRupees } from '../../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';
import { RemoveDialog, StatusBadge, Struck, VoidDialog, useVoidTarget } from '../ledgerUi';

const KINDS = [
  { value: 'bonus', label: 'Bonus' },
  { value: 'incentive', label: 'Incentive' },
  { value: 'deduction', label: 'Deduction' },
];

export default function SalaryPeriodPage() {
  const id = Number(useParams().id);
  const toast = useToast();
  const query = useSalaryPeriod(id);
  const ledger = useLedger();
  const [dialog, setDialog] = useState<'adjust' | 'recover' | 'pay' | 'close' | 'remove' | null>(null);
  const navigate = useNavigate();
  const [voidTarget, setVoidTarget] = useVoidTarget();
  const p = query.data;
  if (query.isPending) return <Spinner />;
  if (query.isError || !p)
    return (
      <ErrorState
        error={query.error}
        title="Could not load the salary month"
        onRetry={() => void query.refetch()}
      />
    );
  const open = p.status === 'open';
  const recoverCap = Math.min(p.advance_outstanding_paise, p.outstanding_paise);
  const done = (message: string) => ({
    onSuccess: () => {
      toast.success(message);
      setDialog(null);
    },
    onError: (e: unknown) => toast.error(errorMessage(e)),
  });

  return (
    <>
      <PageHeader
        title={`${p.worker} - ${p.period}`}
        subtitle={
          <>
            <StatusBadge status={p.status} />{' '}
            {open ? '' : 'A closed month cannot be changed: record corrections in the current open month.'}
          </>
        }
        actions={
          <>
            <Link className="btn" to={`/workers/${p.worker_id}`}>
              Worker
            </Link>
            {open ? (
              <>
                <button type="button" className="btn" onClick={() => setDialog('adjust')}>
                  Add bonus or deduction
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => setDialog('recover')}
                  disabled={recoverCap <= 0}
                >
                  Take back advance
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => setDialog('pay')}
                  disabled={p.outstanding_paise <= 0}
                >
                  Pay salary
                </button>
                <button type="button" className="btn" onClick={() => setDialog('close')}>
                  Close month
                </button>
                {p.adjustments.length === 0 && p.recoveries.length === 0 && p.payments.length === 0 ? (
                  <button type="button" className="btn btn-quiet" onClick={() => setDialog('remove')}>
                    Remove this month
                  </button>
                ) : null}
              </>
            ) : null}
          </>
        }
      />
      <div className="stack">
        <div className="tiles" aria-label="Salary figures">
          <Tile
            label="Salary"
            value={<Money paise={p.base_paise} />}
            note="As set when the month was generated"
          />
          <Tile label="Bonus and incentive" value={<Money paise={p.bonus_paise + p.incentive_paise} />} />
          <Tile label="Deductions" value={<Money paise={p.deduction_paise} />} />
          <Tile label="Salary cost" value={<Money paise={p.cost_paise} />} note="The only salary expense" />
          <Tile
            label="Advance taken back"
            value={<Money paise={p.recovered_paise} />}
            note="Reduces what is payable, not the cost"
          />
          <Tile label="Paid" value={<Money paise={p.paid_paise} />} />
          <Tile
            label="Outstanding"
            value={<Money paise={p.outstanding_paise} />}
            note={`Worker's advance still to recover: ${formatRupees(p.advance_outstanding_paise, 'paise')}`}
          />
        </div>

        <section className="card stack" aria-label="Adjustments">
          <h2 className="section-title">Bonuses, incentives and deductions</h2>
          {p.adjustments.length === 0 ? (
            <p className="muted">None.</p>
          ) : (
            <ul className="plain">
              {p.adjustments.map((a) => (
                <li key={a.id}>
                  <Struck voided={a.voided}>
                    {KINDS.find((k) => k.value === a.kind)?.label} <Money paise={a.amount_paise} /> -{' '}
                    {a.reason}
                  </Struck>{' '}
                  {open && !a.voided ? (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() =>
                        setVoidTarget({
                          path: `/salary-adjustments/${a.id}/void`,
                          question: <>Void this {a.kind}?</>,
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

        <section className="card stack" aria-label="Advance taken back">
          <h2 className="section-title">Advance taken back from this month</h2>
          {p.recoveries.length === 0 ? (
            <p className="muted">None.</p>
          ) : (
            <ul className="plain">
              {p.recoveries.map((r) => (
                <li key={r.id}>
                  <Struck voided={r.voided}>
                    <Money paise={r.amount_paise} /> {r.note ?? ''}
                  </Struck>{' '}
                  {open && !r.voided ? (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() =>
                        setVoidTarget({
                          path: `/advance-recoveries/${r.id}/void`,
                          question: <>Void this recovery?</>,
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

        <section className="card stack" aria-label="Salary payments">
          <h2 className="section-title">Salary paid</h2>
          {p.payments.length === 0 ? (
            <p className="muted">Nothing paid yet.</p>
          ) : (
            <ul className="plain">
              {p.payments.map((x) => (
                <li key={x.id}>
                  <Struck voided={x.voided}>
                    {formatDate(x.date ?? '')} - <Money paise={x.amount_paise} />{' '}
                    {x.mode ? `(${x.mode})` : ''} {x.reference ?? ''}
                  </Struck>{' '}
                  {open && !x.voided ? (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() =>
                        setVoidTarget({
                          path: `/salary-payments/${x.id}/void`,
                          question: <>Void this salary payment?</>,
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

      {dialog === 'adjust' ? <AdjustDialog periodId={p.id} onClose={() => setDialog(null)} /> : null}
      {dialog === 'recover' ? (
        <MoneyDialog
          title="Take back advance"
          path={`/salary-periods/${p.id}/recoveries`}
          intro={
            <>
              Advance outstanding: <strong>{formatRupees(p.advance_outstanding_paise, 'paise')}</strong>.
              Taking it back reduces what is paid this month; it does not change the salary cost.
            </>
          }
          amountLabel="Amount to take back (rupees)"
          showMode={false}
          showReference={false}
          showNote
          maxPaise={recoverCap}
          defaultAmount={String(recoverCap / 100)}
          submitLabel="Take back"
          successMessage="Advance taken back"
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog === 'pay' ? (
        <MoneyDialog
          title="Pay salary"
          path={`/salary-periods/${p.id}/payments`}
          intro="A salary payment is cash out. It settles what is owed; it is not an expense."
          dateKey="paid_on"
          dateLabel="Paid on"
          maxPaise={p.outstanding_paise}
          defaultAmount={String(p.outstanding_paise / 100)}
          submitLabel="Record payment"
          successMessage="Salary payment recorded"
          onClose={() => setDialog(null)}
        />
      ) : null}
      <RemoveDialog
        open={dialog === 'remove'}
        path={`/salary-periods/${p.id}/delete`}
        title="Remove this month"
        confirmLabel="Remove month"
        onClose={() => setDialog(null)}
        onDone={() => navigate('/workers')}
      >
        <p>
          For a month generated by mistake (the wrong month, or a worker who was not employed). It works only
          while nothing has been recorded in it.
        </p>
      </RemoveDialog>
      <ConfirmDialog
        open={dialog === 'close'}
        title="Close this month"
        confirmLabel="Close month"
        busy={ledger.isPending}
        onCancel={() => setDialog(null)}
        onConfirm={() => ledger.mutate({ path: `/salary-periods/${p.id}/close` }, done('Month closed'))}
      >
        <p>
          Once closed, nothing in this month can be changed. It can only be closed when nothing is outstanding
          ({p.outstanding_paise === 0 ? 'it is settled' : 'it is not settled yet'}).
        </p>
      </ConfirmDialog>
      <VoidDialog target={voidTarget} onClose={() => setVoidTarget(null)} />
    </>
  );
}

function AdjustDialog({ periodId, onClose }: { periodId: number; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const [kind, setKind] = useState('bonus');
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (amount === '' || Number(amount) <= 0) problems.amount = 'Enter an amount above 0';
  if (reason.trim() === '') problems.reason = 'Say why';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body = { kind, amount_rupees: amount, reason: reason.trim() };
    ledger.mutate(
      {
        path: `/salary-periods/${periodId}/adjustments`,
        body,
        idempotencyKey: idem.keyFor(body),
      },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Recorded');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Bonus, incentive or deduction"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="adjust-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Save'}
          </button>
        </>
      }
    >
      <form id="adjust-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          Bonuses and incentives are part of the salary cost. They are recorded here only, never as an
          expense.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="Type" required>
            {(p) => <Select {...p} value={kind} onChange={setKind} options={KINDS} />}
          </FormField>
          <FormField label="Amount (rupees)" required error={show('amount')}>
            {(p) => <NumberField {...p} value={amount} onChange={setAmount} decimals={2} data-autofocus />}
          </FormField>
        </div>
        <FormField label="Reason" required error={show('reason')}>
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
      </form>
    </Modal>
  );
}
