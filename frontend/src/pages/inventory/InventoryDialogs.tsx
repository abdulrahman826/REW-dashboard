import { useState, type FormEvent } from 'react';
import { useInventoryItems, useLedger, useMaterials } from '../../api/hooks/ledgers';
import type { InventoryItemOut } from '../../api/inventoryTypes';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { todayISO } from '../../lib/dates';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';

function Footer({
  formId,
  label,
  busy,
  onClose,
}: {
  formId: string;
  label: string;
  busy: boolean;
  onClose: () => void;
}) {
  return (
    <>
      <button type="button" className="btn" onClick={onClose} disabled={busy}>
        Cancel
      </button>
      <button type="submit" form={formId} className="btn btn-primary" disabled={busy}>
        {busy ? 'Saving...' : label}
      </button>
    </>
  );
}

/** Owner: a new kind of stock (material, thickness, size). Identical items are refused by the server. */
export function AddItemDialog({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const materials = useMaterials();
  const [materialId, setMaterialId] = useState('');
  const [thickness, setThickness] = useState('');
  const [length, setLength] = useState('');
  const [width, setWidth] = useState('');
  const [min, setMin] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (!materialId) problems.material = 'Choose a material';
  if (thickness === '' || Number(thickness) <= 0) problems.thickness = 'Enter the thickness';
  if (length === '' || Number(length) <= 0) problems.length = 'Enter the length';
  if (width === '' || Number(width) <= 0) problems.width = 'Enter the width';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    ledger.mutate(
      {
        path: '/inventory/items',
        body: {
          material_id: Number(materialId),
          thickness_mm: thickness,
          length_in: length,
          width_in: width,
          min_stock_qty: min === '' ? null : Number(min),
        },
      },
      {
        onSuccess: () => {
          toast.success('Item added');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Add stock item"
      onClose={onClose}
      footer={<Footer formId="item-form" label="Add item" busy={ledger.isPending} onClose={onClose} />}
    >
      <form id="item-form" className="stack" onSubmit={submit} noValidate>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField label="Material" required error={show('material')}>
          {(p) => (
            <Select
              {...p}
              value={materialId}
              onChange={setMaterialId}
              placeholder="Choose..."
              options={(materials.data?.items ?? [])
                .filter((m) => m.active)
                .map((m) => ({ value: String(m.id), label: m.name }))}
            />
          )}
        </FormField>
        <div className="grid-2">
          <FormField label="Thickness (mm)" required error={show('thickness')}>
            {(p) => <NumberField {...p} value={thickness} onChange={setThickness} decimals={3} />}
          </FormField>
          <FormField label="Low-stock level (optional)">
            {(p) => <NumberField {...p} value={min} onChange={setMin} decimals={0} />}
          </FormField>
        </div>
        <div className="grid-2">
          <FormField label="Length (in)" required error={show('length')}>
            {(p) => <NumberField {...p} value={length} onChange={setLength} decimals={3} />}
          </FormField>
          <FormField label="Width (in)" required error={show('width')}>
            {(p) => <NumberField {...p} value={width} onChange={setWidth} decimals={3} />}
          </FormField>
        </div>
      </form>
    </Modal>
  );
}

/** Owner: found stock, removed stock or a write-off, always with a reason. */
export function AdjustDialog({ item, onClose }: { item: InventoryItemOut; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const [kind, setKind] = useState('plus');
  const [qty, setQty] = useState('');
  const [reason, setReason] = useState('');
  const [cost, setCost] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const problems: Record<string, string> = {};
  if (qty === '' || Number(qty) < 1) problems.qty = 'Enter a whole number of sheets';
  else if (kind !== 'plus' && Number(qty) > item.on_hand) problems.qty = `Only ${item.on_hand} in stock`;
  if (reason.trim() === '') problems.reason = 'Say why';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: Record<string, unknown> = {
      item_id: item.id,
      kind,
      qty: Number(qty),
      reason: reason.trim(),
      moved_on: todayISO(),
    };
    if (kind === 'plus' && cost !== '') body.unit_cost_rupees = cost;
    ledger.mutate(
      { path: '/inventory/adjustments', body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Stock adjusted');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={`Adjust stock - ${item.label}`}
      onClose={onClose}
      footer={
        <Footer
          formId="adjust-stock-form"
          label="Save adjustment"
          busy={ledger.isPending}
          onClose={onClose}
        />
      }
    >
      <form id="adjust-stock-form" className="stack" onSubmit={submit} noValidate>
        <p>
          On hand now: <strong>{item.on_hand}</strong>
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <div className="grid-2">
          <FormField label="What happened" required>
            {(p) => (
              <Select
                {...p}
                value={kind}
                onChange={setKind}
                options={[
                  { value: 'plus', label: 'Found / add stock' },
                  { value: 'minus', label: 'Remove stock (lost or corrected)' },
                  { value: 'damage_general', label: 'Damaged (write-off)' },
                ]}
              />
            )}
          </FormField>
          <FormField label="Sheets" required error={show('qty')}>
            {(p) => <NumberField {...p} value={qty} onChange={setQty} decimals={0} data-autofocus />}
          </FormField>
        </div>
        {kind === 'plus' ? (
          <FormField
            label="Cost per sheet in rupees (optional)"
            hint="Left empty, it is priced at the current average cost"
          >
            {(p) => <NumberField {...p} value={cost} onChange={setCost} decimals={2} />}
          </FormField>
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

/** Owner: a physical count. The expected quantity comes from the ledger; a difference needs a reason. */
export function CountDialog({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const items = useInventoryItems();
  const rows = items.data?.items ?? [];
  const [counted, setCounted] = useState<Record<number, string>>({});
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const changed = rows.filter(
    (r) => counted[r.id] !== undefined && counted[r.id] !== '' && Number(counted[r.id]) !== r.on_hand,
  );
  const lines = rows.filter((r) => counted[r.id] !== undefined && counted[r.id] !== '');
  const missingReason = changed.some((r) => (reasons[r.id] ?? '').trim() === '');
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (lines.length === 0 || missingReason) return;
    const body = {
      count_date: todayISO(),
      lines: lines.map((r) => ({
        item_id: r.id,
        counted_qty: Number(counted[r.id]),
        reason: (reasons[r.id] ?? '').trim() || null,
      })),
    };
    ledger.mutate(
      { path: '/inventory/counts', body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success(`Count recorded: ${changed.length} correction(s)`);
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Record a stock count"
      onClose={onClose}
      footer={<Footer formId="count-form" label="Record count" busy={ledger.isPending} onClose={onClose} />}
    >
      <form id="count-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          Enter what you counted. Leave an item empty to skip it. Any difference from the book quantity needs
          a reason and becomes a correction.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        {submitted && lines.length === 0 ? <p className="field-error">Count at least one item.</p> : null}
        <table className="table" aria-label="Count">
          <thead>
            <tr>
              <th>Item</th>
              <th className="num">Book</th>
              <th>Counted</th>
              <th>Reason for a difference</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const differs =
                counted[r.id] !== undefined && counted[r.id] !== '' && Number(counted[r.id]) !== r.on_hand;
              return (
                <tr key={r.id}>
                  <td>{r.label}</td>
                  <td className="num">{r.on_hand}</td>
                  <td>
                    <NumberField
                      aria-label={`Counted ${r.label}`}
                      value={counted[r.id] ?? ''}
                      onChange={(v) => setCounted((c) => ({ ...c, [r.id]: v }))}
                      decimals={0}
                    />
                  </td>
                  <td>
                    {differs ? (
                      <input
                        className="control"
                        aria-label={`Reason for ${r.label}`}
                        aria-invalid={submitted && (reasons[r.id] ?? '').trim() === '' ? true : undefined}
                        maxLength={500}
                        value={reasons[r.id] ?? ''}
                        onChange={(e) => setReasons((x) => ({ ...x, [r.id]: e.target.value }))}
                      />
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {submitted && missingReason ? (
          <p className="field-error">Give a reason for every difference.</p>
        ) : null}
      </form>
    </Modal>
  );
}
