import { useState, type FormEvent } from 'react';
import { useInventoryItems, useLedger } from '../../api/hooks/ledgers';
import type { BillOut } from '../../api/ledgerTypes';
import { Modal } from '../../components/Modal';
import { Money } from '../../components/Money';
import { NumberField } from '../../components/NumberField';
import { Select } from '../../components/Select';
import { useToast } from '../../components/Toast';
import { formatRupees } from '../../lib/format';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';

interface Row {
  item_id: string;
  unit: 'sheet' | 'kg';
  billed: string;
  price: string;
  received: string;
}
const blank = (): Row => ({ item_id: '', unit: 'sheet', billed: '', price: '', received: '' });

/** The sheets on a supplier bill: they go into stock at their landed cost. The lines plus charges must equal the bill total. */
export function BillLinesDialog({ bill, onClose }: { bill: BillOut; onClose: () => void }) {
  const toast = useToast();
  const ledger = useLedger();
  const idem = useIdempotencyKey();
  const items = useInventoryItems();
  const [rows, setRows] = useState<Row[]>([blank()]);
  const [submitted, setSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const sheetItems = (items.data?.items ?? []).filter((i) => i.kind === 'sheet');
  const update = (i: number, patch: Partial<Row>) =>
    setRows(rows.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const amountOf = (r: Row) => Math.round(Number(r.billed || 0) * Number(r.price || 0) * 100);
  const sum = rows.reduce((a, r) => a + amountOf(r), 0);
  const target = bill.bill_total_paise - bill.additional_charges_paise;
  const complete = rows.every(
    (r) => r.item_id && Number(r.billed) > 0 && r.price !== '' && Number(r.received) >= 1,
  );

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    if (!complete) return;
    const body = {
      lines: rows.map((r) => ({
        item_id: Number(r.item_id),
        billing_unit: r.unit,
        billed_qty: r.billed,
        unit_price: r.price,
        received_sheets: Number(r.received),
      })),
    };
    ledger.mutate(
      { path: `/purchases/${bill.id}/lines`, body, idempotencyKey: idem.keyFor(body) },
      {
        onSuccess: () => {
          idem.reset();
          toast.success('Lines saved and the sheets are in stock');
          onClose();
        },
        onError: (err) => setFormError(submitErrorMessage(err)),
      },
    );
  };
  return (
    <Modal
      open
      title={`Sheets on invoice ${bill.invoice_no}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={ledger.isPending}>
            Cancel
          </button>
          <button
            type="submit"
            form="bill-lines-form"
            className="btn btn-primary"
            disabled={ledger.isPending}
          >
            {ledger.isPending ? 'Saving...' : 'Save lines'}
          </button>
        </>
      }
    >
      <form id="bill-lines-form" className="stack" onSubmit={submit} noValidate>
        <p>
          Bill total <Money paise={bill.bill_total_paise} />
          {bill.additional_charges_paise ? (
            <>
              {' '}
              including <Money paise={bill.additional_charges_paise} /> charges, shared over the lines
            </>
          ) : null}
          . The lines must add up to <strong>{formatRupees(target, 'paise')}</strong>; they now add up to{' '}
          <strong>{formatRupees(sum, 'paise')}</strong>.
        </p>
        <p className="muted">
          Lines can be entered once. Billed by kg: enter the billed kilograms and the price per kg; by sheet:
          the number billed and the price per sheet. Received sheets is what actually arrived.
        </p>
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <table className="table" aria-label="Bill lines">
          <thead>
            <tr>
              <th>Item</th>
              <th>Billed by</th>
              <th>Billed qty</th>
              <th>Price</th>
              <th>Received sheets</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td>
                  <Select
                    aria-label={`Item ${i + 1}`}
                    value={r.item_id}
                    onChange={(v) => update(i, { item_id: v })}
                    placeholder="Choose..."
                    options={sheetItems.map((x) => ({ value: String(x.id), label: x.label }))}
                  />
                </td>
                <td>
                  <Select
                    aria-label={`Billed by ${i + 1}`}
                    value={r.unit}
                    onChange={(v) => update(i, { unit: v as 'sheet' | 'kg' })}
                    options={[
                      { value: 'sheet', label: 'Sheet' },
                      { value: 'kg', label: 'Kg' },
                    ]}
                  />
                </td>
                <td>
                  <NumberField
                    aria-label={`Billed quantity ${i + 1}`}
                    value={r.billed}
                    onChange={(v) => update(i, { billed: v })}
                    decimals={3}
                  />
                </td>
                <td>
                  <NumberField
                    aria-label={`Price ${i + 1}`}
                    value={r.price}
                    onChange={(v) => update(i, { price: v })}
                    decimals={4}
                  />
                </td>
                <td>
                  <NumberField
                    aria-label={`Received sheets ${i + 1}`}
                    value={r.received}
                    onChange={(v) => update(i, { received: v })}
                    decimals={0}
                  />
                </td>
                <td>
                  {rows.length > 1 ? (
                    <button
                      type="button"
                      className="btn btn-quiet"
                      onClick={() => setRows(rows.filter((_, k) => k !== i))}
                    >
                      Remove
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {submitted && !complete ? (
          <p className="field-error" role="alert">
            Fill in every line.
          </p>
        ) : null}
        <button type="button" className="btn" onClick={() => setRows([...rows, blank()])}>
          Add a line
        </button>
      </form>
    </Modal>
  );
}
