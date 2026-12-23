import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useLedger, useOffcuts, useShortages } from '../../api/hooks/ledgers';
import type { OffcutOut, ShortageOut } from '../../api/inventoryTypes';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { todayISO } from '../../lib/dates';
import { formatDate } from '../../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';

const ACTIONS = [
  { value: 'owner_valuation', label: 'I state a cost per sheet (with the basis)' },
  { value: 'stock_found', label: 'The stock existed and is now recorded: issue it at the average' },
  { value: 'no_cost_material', label: 'No cost (customer supplied or already expensed)' },
  { value: 'entry_error', label: 'The issue did not really happen' },
];

/** Owner only: open stock shortages and offcuts that still need a weighed value. */
export function ReviewTab() {
  const shortages = useShortages();
  const offcuts = useOffcuts();
  const [resolving, setResolving] = useState<ShortageOut | null>(null);
  const [weighing, setWeighing] = useState<OffcutOut | null>(null);
  const [reversing, setReversing] = useState<{ shortage: ShortageOut; resolutionId: number } | null>(null);
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  if (shortages.isError)
    return (
      <ErrorState
        error={shortages.error}
        title="Could not load the review list"
        onRetry={() => void shortages.refetch()}
      />
    );
  const open = shortages.data?.items ?? [];
  const pending = offcuts.data?.items ?? [];
  if (!shortages.isPending && open.length === 0 && pending.length === 0) {
    return (
      <EmptyState title="Nothing needs review">
        Open stock shortages and offcuts without a weight appear here.
      </EmptyState>
    );
  }
  return (
    <div className="stack">
      <section className="card stack" aria-label="Open stock shortages">
        <h2 className="section-title">Open stock shortages</h2>
        <p className="muted">
          A worker issued more than the recorded stock. No cost has been invented; the order stays provisional
          until you resolve it.
        </p>
        {open.length === 0 ? (
          <p className="muted">None.</p>
        ) : (
          <ul className="plain">
            {open.map((s) => (
              <li key={s.id} className="stack">
                <span>
                  <strong>Order #{s.order_no}</strong> · {s.item} · {formatDate(s.issued_on)}: attempted{' '}
                  {s.attempted_qty}, in stock {s.covered_qty}, <strong>{s.open_qty} unverified</strong>
                </span>
                <span className="row">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => setResolving(s)}
                    aria-label={`Resolve shortage ${s.id}`}
                  >
                    Resolve
                  </button>
                  <Link className="btn" to={`/orders/${s.job_id}`}>
                    Open the order
                  </Link>
                </span>
                {(s.resolutions ?? [])
                  .filter((r) => r.action !== 'reversal')
                  .map((r) => (
                    <span key={r.id} className="muted">
                      Earlier: {r.action.replace(/_/g, ' ')} x{r.qty} - {r.reason}{' '}
                      <button
                        type="button"
                        className="btn btn-quiet"
                        onClick={() => setReversing({ shortage: s, resolutionId: r.id })}
                      >
                        Reverse
                      </button>
                    </span>
                  ))}
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="card stack" aria-label="Offcuts to weigh">
        <h2 className="section-title">Offcuts waiting for a weight</h2>
        {pending.length === 0 ? (
          <p className="muted">None.</p>
        ) : (
          <ul className="plain">
            {pending.map((o) => (
              <li key={o.id}>
                {o.item} (order <Link to={`/orders/${o.job_id}`}>#{o.job_id}</Link>) - valued{' '}
                <Money paise={o.value_paise} /> ({o.provisional_reason}){' '}
                <button
                  type="button"
                  className="btn"
                  onClick={() => setWeighing(o)}
                  aria-label={`Enter weight of offcut ${o.id}`}
                >
                  Enter weight
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {resolving ? <ResolveDialog shortage={resolving} onClose={() => setResolving(null)} /> : null}
      {weighing ? <WeighDialog offcut={weighing} onClose={() => setWeighing(null)} /> : null}
      <ConfirmDialog
        open={reversing !== null}
        danger
        title="Reverse this resolution"
        confirmLabel="Reverse"
        reasonLabel="Reason for reversing"
        busy={ledger.isPending}
        onCancel={() => setReversing(null)}
        onConfirm={(reason) => {
          if (!reversing) return;
          const body = {
            action: 'reversal',
            reason,
            reverses_resolution_id: reversing.resolutionId,
            moved_on: todayISO(),
          };
          ledger.mutate(
            {
              path: `/inventory/shortages/${reversing.shortage.id}/resolve`,
              body,
              idempotencyKey: idem.keyFor(body),
            },
            {
              onSuccess: () => {
                idem.reset();
                toast.success('Resolution reversed');
                setReversing(null);
              },
              onError: (e) => toast.error(errorMessage(e)),
            },
          );
        }}
      >
        <p>
          The shortage becomes open again and the order's cost returns to provisional. This is only possible
          while the order's cost is not final.
        </p>
      </ConfirmDialog>
    </div>
  );
}

function ResolveDialog({ shortage, onClose }: { shortage: ShortageOut; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const [action, setAction] = useState('owner_valuation');
  const [qty, setQty] = useState(String(shortage.open_qty));
  const [cost, setCost] = useState('');
  const [basis, setBasis] = useState('');
  const [reason, setReason] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (qty === '' || Number(qty) < 1 || Number(qty) > shortage.open_qty)
    problems.qty = `Enter 1 to ${shortage.open_qty}`;
  if (action === 'owner_valuation' && cost === '') problems.cost = 'Enter the cost per sheet';
  if (action === 'owner_valuation' && basis.trim() === '')
    problems.basis = 'Write down how you arrived at it';
  if (reason.trim() === '') problems.reason = 'Say why';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: Record<string, unknown> = {
      action,
      qty: Number(qty),
      reason: reason.trim(),
      moved_on: todayISO(),
    };
    if (action === 'owner_valuation') {
      body.unit_cost_rupees = cost;
      body.valuation_basis = basis.trim();
    }
    ledger.mutate(
      { path: `/inventory/shortages/${shortage.id}/resolve`, body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Shortage resolved');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={`Resolve shortage - ${shortage.item}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="resolve-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Resolve'}
          </button>
        </>
      }
    >
      <form id="resolve-form" className="stack" onSubmit={submit} noValidate>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField label="What is the answer" required>
          {(p) => <Select {...p} value={action} onChange={setAction} options={ACTIONS} />}
        </FormField>
        <FormField label="Sheets" required error={show('qty')}>
          {(p) => <NumberField {...p} value={qty} onChange={setQty} decimals={0} />}
        </FormField>
        {action === 'owner_valuation' ? (
          <>
            <FormField label="Cost per sheet (rupees)" required error={show('cost')}>
              {(p) => <NumberField {...p} value={cost} onChange={setCost} decimals={2} />}
            </FormField>
            <FormField
              label="Basis of the cost"
              required
              error={show('basis')}
              hint="For example: supplier quote of 3 November"
            >
              {(p) => (
                <input
                  {...p}
                  className="control"
                  maxLength={500}
                  value={basis}
                  onChange={(e) => setBasis(e.target.value)}
                />
              )}
            </FormField>
          </>
        ) : null}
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

function WeighDialog({ offcut, onClose }: { offcut: OffcutOut; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const [weight, setWeight] = useState('');
  const [reason, setReason] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (weight === '' || Number(weight) <= 0 || reason.trim() === '') return;
    ledger.mutate(
      { path: `/inventory/offcuts/${offcut.id}/weigh`, body: { weight_kg: weight, reason: reason.trim() } },
      {
        onSuccess: () => {
          toast.success('Weight recorded');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={`Weigh ${offcut.item}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" form="weigh-form" className="btn btn-primary" disabled={ledger.isPending}>
            {ledger.isPending ? 'Saving...' : 'Save weight'}
          </button>
        </>
      }
    >
      <form id="weigh-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          The offcut's value becomes the share of the order's material cost that its weight represents. The
          order's cost is provisional until then.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField
          label="Weighed (kg)"
          required
          error={submitted && (weight === '' || Number(weight) <= 0) ? 'Enter the weight' : undefined}
        >
          {(p) => <NumberField {...p} value={weight} onChange={setWeight} decimals={3} data-autofocus />}
        </FormField>
        <FormField
          label="How was it weighed"
          required
          error={submitted && reason.trim() === '' ? 'Say how' : undefined}
        >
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
