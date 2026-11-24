import { useState, type FormEvent } from 'react';
import { useInventoryItems, useLedger } from '../../api/hooks/ledgers';
import type { JobMaterial } from '../../api/inventoryTypes';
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

/** Issue sheets to an order, or charge a damaged sheet to it. A worker is never blocked by low recorded stock. */
export function IssueDialog({
  jobId,
  mode,
  onClose,
}: {
  jobId: number;
  mode: 'issue' | 'damage';
  onClose: () => void;
}) {
  const toast = useToast();
  const ledger = useLedger<{ warning?: string | null }>();
  const idem = useIdempotencyKey();
  const items = useInventoryItems();
  const [itemId, setItemId] = useState('');
  const [qty, setQty] = useState('');
  const [reason, setReason] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const sheets = (items.data?.items ?? []).filter((i) => i.kind !== undefined);
  const chosen = sheets.find((i) => String(i.id) === itemId);
  const problems: Record<string, string> = {};
  if (!itemId) problems.item = 'Choose the sheet';
  if (qty === '' || Number(qty) < 1) problems.qty = 'Enter a whole number of sheets';
  else if (mode === 'damage' && chosen && Number(qty) > chosen.on_hand)
    problems.qty = `Only ${chosen.on_hand} in stock`;
  if (mode === 'damage' && reason.trim() === '') problems.reason = 'Say what happened';
  const show = (k: string) => (submitted ? problems[k] : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const body: Record<string, unknown> = { item_id: Number(itemId), qty: Number(qty), moved_on: todayISO() };
    if (mode === 'damage') body.reason = reason.trim();
    ledger.mutate(
      { path: `/jobs/${jobId}/${mode}`, body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: (r) => {
          idem.reset();
          toast.success(mode === 'issue' ? 'Material issued' : 'Damage recorded');
          if (r.warning) toast.error(r.warning);
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={mode === 'issue' ? 'Issue material to this order' : 'Damaged material'}
      onClose={onClose}
      footer={
        <Footer
          formId="issue-form"
          label={mode === 'issue' ? 'Issue' : 'Record damage'}
          busy={ledger.isPending}
          onClose={onClose}
        />
      }
    >
      <form id="issue-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          {mode === 'issue'
            ? 'You can always issue what you need. If the recorded stock is lower, the difference is noted for the owner to review.'
            : 'The damaged sheet leaves stock and its cost is charged to this order.'}
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField
          label="Which sheet"
          required
          error={show('item')}
          hint={chosen ? `${chosen.on_hand} in stock` : undefined}
        >
          {(p) => (
            <Select
              {...p}
              value={itemId}
              onChange={setItemId}
              placeholder="Choose..."
              options={sheets.map((i) => ({ value: String(i.id), label: i.label }))}
            />
          )}
        </FormField>
        <FormField label="Sheets" required error={show('qty')}>
          {(p) => <NumberField {...p} value={qty} onChange={setQty} decimals={0} data-autofocus />}
        </FormField>
        {mode === 'damage' ? (
          <FormField label="What happened" required error={show('reason')}>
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
        ) : null}
      </form>
    </Modal>
  );
}

interface Leftover {
  kind: 'offcut' | 'scrap';
  source: string;
  length: string;
  width: string;
  irregular: boolean;
  measured: string;
  kg: string;
}
const blank = (source: string): Leftover => ({
  kind: 'offcut',
  source,
  length: '',
  width: '',
  irregular: false,
  measured: '',
  kg: '',
});

/**
 * Close out the material of an order: the finished weight, and every leftover as a reusable offcut or as scrap.
 * An irregular offcut should be weighed; if it is not, it is accepted but valued at nothing and the owner reviews it.
 */
export function CloseoutDialog({
  jobId,
  material,
  finishedKg,
  onClose,
}: {
  jobId: number;
  material: JobMaterial;
  finishedKg: number | null;
  onClose: () => void;
}) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const first = material.issued[0] ? String(material.issued[0].item_id) : '';
  const [finished, setFinished] = useState(finishedKg != null ? String(finishedKg) : '');
  const [rows, setRows] = useState<Leftover[]>([]);
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const update = (i: number, patch: Partial<Leftover>) =>
    setRows(rows.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const rowOk = (r: Leftover) =>
    r.kind === 'scrap' ? Number(r.kg) > 0 : r.source !== '' && Number(r.length) > 0 && Number(r.width) > 0;
  const problems =
    finished === ''
      ? 'Enter the finished weight in kg'
      : rows.some((r) => !rowOk(r))
        ? 'Complete or remove every leftover line'
        : null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (problems) return;
    const body = {
      finished_weight_kg: finished,
      moved_on: todayISO(),
      leftovers: rows.map((r) =>
        r.kind === 'scrap'
          ? { kind: 'scrap', weight_kg: r.kg }
          : {
              kind: 'offcut',
              source_item_id: Number(r.source),
              length_in: r.length,
              width_in: r.width,
              irregular: r.irregular,
              weight_measured_kg: r.measured || null,
            },
      ),
    };
    ledger.mutate(
      { path: `/jobs/${jobId}/closeout`, body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Material closed out');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title="Close out the material"
      onClose={onClose}
      footer={<Footer formId="closeout-form" label="Close out" busy={ledger.isPending} onClose={onClose} />}
    >
      <form id="closeout-form" className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          Enter the finished weight, then add each leftover: a piece worth keeping is an offcut (weigh it if
          its shape is irregular), a small piece is scrap. After this only the owner can change a
          classification.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField
          label="Finished weight (kg)"
          required
          error={submitted ? (finished === '' ? 'Enter the finished weight in kg' : undefined) : undefined}
        >
          {(p) => <NumberField {...p} value={finished} onChange={setFinished} decimals={3} data-autofocus />}
        </FormField>
        {rows.map((r, i) => (
          <fieldset key={i} className="card stack">
            <legend>Leftover {i + 1}</legend>
            <FormField label="Leftover is">
              {(p) => (
                <Select
                  {...p}
                  value={r.kind}
                  onChange={(v) => update(i, { kind: v as 'offcut' | 'scrap' })}
                  options={[
                    { value: 'offcut', label: 'A reusable offcut' },
                    { value: 'scrap', label: 'Scrap' },
                  ]}
                />
              )}
            </FormField>
            {r.kind === 'scrap' ? (
              <FormField label="Scrap weight (kg)">
                {(p) => (
                  <NumberField {...p} value={r.kg} onChange={(v) => update(i, { kg: v })} decimals={3} />
                )}
              </FormField>
            ) : (
              <>
                <FormField label="Cut from">
                  {(p) => (
                    <Select
                      {...p}
                      value={r.source}
                      onChange={(v) => update(i, { source: v })}
                      options={material.issued.map((x) => ({
                        value: String(x.item_id),
                        label: x.item ?? String(x.item_id),
                      }))}
                    />
                  )}
                </FormField>
                <div className="grid-2">
                  <FormField label="Usable length (in)">
                    {(p) => (
                      <NumberField
                        {...p}
                        value={r.length}
                        onChange={(v) => update(i, { length: v })}
                        decimals={3}
                      />
                    )}
                  </FormField>
                  <FormField label="Usable width (in)">
                    {(p) => (
                      <NumberField
                        {...p}
                        value={r.width}
                        onChange={(v) => update(i, { width: v })}
                        decimals={3}
                      />
                    )}
                  </FormField>
                </div>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={r.irregular}
                    onChange={(e) => update(i, { irregular: e.target.checked })}
                  />
                  Irregular shape (not a rectangle)
                </label>
                <FormField
                  label={r.irregular ? 'Weight (kg) - please weigh it' : 'Weighed (kg), optional'}
                  hint={
                    r.irregular
                      ? 'Without a weight it is valued at nothing until the owner weighs it'
                      : 'Left empty, the weight is calculated from the size'
                  }
                >
                  {(p) => (
                    <NumberField
                      {...p}
                      value={r.measured}
                      onChange={(v) => update(i, { measured: v })}
                      decimals={3}
                    />
                  )}
                </FormField>
              </>
            )}
            <button
              type="button"
              className="btn btn-quiet"
              onClick={() => setRows(rows.filter((_, k) => k !== i))}
            >
              Remove this leftover
            </button>
          </fieldset>
        ))}
        {submitted && problems ? (
          <p className="field-error" role="alert">
            {problems}
          </p>
        ) : null}
        <button type="button" className="btn" onClick={() => setRows([...rows, blank(first)])}>
          Add a leftover
        </button>
      </form>
    </Modal>
  );
}
