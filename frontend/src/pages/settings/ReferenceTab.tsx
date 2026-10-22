import { useState, type FormEvent } from 'react';
import {
  useAddPaymentMode,
  useAddThickness,
  useDeleteThickness,
  usePatchPaymentMode,
} from '../../api/hooks/admin';
import type { PaymentModeSetting, Settings } from '../../api/types';
import { Badge } from '../../components/Badge';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { useToast } from '../../components/Toast';
import { modeNameProblem, thicknessProblem } from './settingsModel';

export function ReferenceTab({ settings }: { settings: Settings }) {
  return (
    <div className="stack">
      <ThicknessCard settings={settings} />
      <PaymentModesCard settings={settings} />
    </div>
  );
}

function ThicknessCard({ settings }: { settings: Settings }) {
  const toast = useToast();
  const add = useAddThickness();
  const remove = useDeleteThickness();
  const [text, setText] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<{ id: number; mm: number } | null>(null);

  const sorted = [...settings.thickness].sort((a, b) => a.mm - b.mm);
  const problem = thicknessProblem(
    text,
    sorted.map((t) => t.mm),
  );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setServerError(null);
    if (problem) return;
    add.mutate(Number(text), {
      onSuccess: () => {
        toast.success(`Thickness ${text} mm added`);
        setText('');
        setSubmitted(false);
      },
      onError: (err) => setServerError(errorMessage(err)),
    });
  };

  return (
    <section className="card stack" aria-label="Thickness list">
      <h2 className="section-title">Sheet thickness (mm)</h2>
      <p className="muted">
        The choices offered on the order form and the estimator. Existing orders keep their values.
      </p>
      {sorted.length === 0 ? (
        <p className="muted">No thickness set yet.</p>
      ) : (
        <ul className="chip-list">
          {sorted.map((t) => (
            <li key={t.id} className="chip">
              <span className="num">{t.mm} mm</span>
              <button
                type="button"
                className="btn btn-quiet"
                aria-label={`Remove ${t.mm} mm`}
                onClick={() => setRemoving(t)}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="row row-end" onSubmit={submit} noValidate aria-label="Add thickness">
        <FormField label="New thickness (mm)" error={serverError ?? (submitted ? problem : undefined)}>
          {(p) => <NumberField {...p} value={text} onChange={setText} decimals={3} placeholder="e.g. 2.5" />}
        </FormField>
        <button type="submit" className="btn btn-primary" disabled={add.isPending}>
          {add.isPending ? 'Adding...' : 'Add thickness'}
        </button>
      </form>
      <ConfirmDialog
        open={removing !== null}
        title="Remove thickness"
        confirmLabel="Remove"
        danger
        busy={remove.isPending}
        onCancel={() => setRemoving(null)}
        onConfirm={() => {
          if (!removing) return;
          remove.mutate(removing.id, {
            onSuccess: () => {
              toast.success(`Thickness ${removing.mm} mm removed`);
              setRemoving(null);
            },
            onError: (err) => {
              toast.error(errorMessage(err));
              setRemoving(null);
            },
          });
        }}
      >
        Remove {removing?.mm} mm from the list? It will no longer be offered on new orders and estimates.
      </ConfirmDialog>
    </section>
  );
}

function PaymentModesCard({ settings }: { settings: Settings }) {
  const toast = useToast();
  const add = useAddPaymentMode();
  const patch = usePatchPaymentMode();
  const [name, setName] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<PaymentModeSetting | null>(null);
  const [deactivating, setDeactivating] = useState<PaymentModeSetting | null>(null);

  const names = settings.payment_modes.map((m) => m.name);
  const problem = modeNameProblem(name, names);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setServerError(null);
    if (problem) return;
    add.mutate(
      { name: name.trim() },
      {
        onSuccess: (m) => {
          toast.success(`Payment mode ${m.name} added`);
          setName('');
          setSubmitted(false);
        },
        onError: (err) => setServerError(errorMessage(err)),
      },
    );
  };

  const setActive = (m: PaymentModeSetting, active: boolean, done?: () => void) =>
    patch.mutate(
      { id: m.id, active },
      {
        onSuccess: () => toast.success(`${m.name} ${active ? 'activated' : 'deactivated'}`),
        onError: (err) => toast.error(errorMessage(err)),
        onSettled: done,
      },
    );

  return (
    <section className="card stack" aria-label="Payment modes">
      <h2 className="section-title">Payment modes</h2>
      <p className="muted">
        Modes are never deleted, so old payments keep their name. A deactivated mode is no longer offered on
        new orders and payments.
      </p>
      <ul className="plain-list">
        {settings.payment_modes.map((m) => (
          <li key={m.id} className="list-row">
            <span className="grow">
              {m.name} {m.active ? <Badge tone="ok">ACTIVE</Badge> : <Badge tone="neutral">INACTIVE</Badge>}
            </span>
            <span className="row-actions">
              <button
                type="button"
                className="btn"
                aria-label={`Rename ${m.name}`}
                onClick={() => setRenaming(m)}
              >
                Rename
              </button>
              {m.active ? (
                <button
                  type="button"
                  className="btn"
                  aria-label={`Deactivate ${m.name}`}
                  onClick={() => setDeactivating(m)}
                >
                  Deactivate
                </button>
              ) : (
                <button
                  type="button"
                  className="btn"
                  aria-label={`Activate ${m.name}`}
                  disabled={patch.isPending}
                  onClick={() => setActive(m, true)}
                >
                  Activate
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      <form className="row row-end" onSubmit={submit} noValidate aria-label="Add payment mode">
        <FormField label="New payment mode" error={serverError ?? (submitted ? problem : undefined)}>
          {(p) => (
            <input
              {...p}
              className="control"
              value={name}
              maxLength={40}
              autoComplete="off"
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </FormField>
        <button type="submit" className="btn btn-primary" disabled={add.isPending}>
          {add.isPending ? 'Adding...' : 'Add payment mode'}
        </button>
      </form>
      <RenameDialog
        mode={renaming}
        others={settings.payment_modes.filter((m) => m.id !== renaming?.id).map((m) => m.name)}
        busy={patch.isPending}
        onClose={() => setRenaming(null)}
        onSave={(newName) => {
          if (!renaming) return;
          patch.mutate(
            { id: renaming.id, name: newName },
            {
              onSuccess: () => {
                toast.success(`Renamed to ${newName}`);
                setRenaming(null);
              },
              onError: (err) => toast.error(errorMessage(err)),
            },
          );
        }}
      />
      <ConfirmDialog
        open={deactivating !== null}
        title="Deactivate payment mode"
        confirmLabel="Deactivate"
        danger
        busy={patch.isPending}
        onCancel={() => setDeactivating(null)}
        onConfirm={() => deactivating && setActive(deactivating, false, () => setDeactivating(null))}
      >
        Deactivate {deactivating?.name}? It disappears from the order and payment forms. Old records keep it.
      </ConfirmDialog>
    </section>
  );
}

function RenameDialog({
  mode,
  others,
  busy,
  onClose,
  onSave,
}: {
  mode: PaymentModeSetting | null;
  others: string[];
  busy: boolean;
  onClose: () => void;
  onSave: (name: string) => void;
}) {
  return mode ? (
    <RenameBody mode={mode} others={others} busy={busy} onClose={onClose} onSave={onSave} />
  ) : null;
}

function RenameBody({
  mode,
  others,
  busy,
  onClose,
  onSave,
}: {
  mode: PaymentModeSetting;
  others: string[];
  busy: boolean;
  onClose: () => void;
  onSave: (name: string) => void;
}) {
  const [name, setName] = useState(mode.name);
  const [submitted, setSubmitted] = useState(false);
  const problem = modeNameProblem(name, others);
  return (
    <Modal
      open
      title={`Rename ${mode.name}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" form="rename-mode-form" className="btn btn-primary" disabled={busy}>
            Save name
          </button>
        </>
      }
    >
      <form
        id="rename-mode-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setSubmitted(true);
          if (!problem) onSave(name.trim());
        }}
      >
        <FormField label="Name" required error={submitted ? problem : undefined}>
          {(p) => (
            <input
              {...p}
              className="control"
              value={name}
              maxLength={40}
              autoComplete="off"
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}
