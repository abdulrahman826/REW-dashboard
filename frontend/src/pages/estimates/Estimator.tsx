import { useMemo, useRef, useState, type FormEvent } from 'react';
import { ApiError } from '../../api/client';
import { useCreateEstimate } from '../../api/hooks/estimates';
import { useOrderPrefill } from '../../api/hooks/orders';
import { useReference } from '../../api/hooks/reference';
import type { Reference } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { CustomerPicker } from '../../components/CustomerPicker';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { FormField } from '../../components/FormField';
import { NumberField } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Select } from '../../components/Select';
import { Spinner } from '../../components/Spinner';
import { useToast } from '../../components/Toast';
import { UnsavedGuard, useLeaveNavigation } from '../../components/UnsavedGuard';
import { EstimatePanel } from './EstimatePanel';
import {
  FIELD_ORDER,
  blankEstimate,
  estimateCreate,
  estimateRequest,
  isEstimateDirty,
  mapEstimateErrors,
  validateEstimate,
  type EstimateValues,
  type FieldErrors,
  type FieldName,
} from './estimateModel';

export const RATES_MISSING_MESSAGE =
  'The owner has not set the default rates yet, so an estimate cannot be calculated or saved. Ask the owner to set them in Settings.';

const FIELD_OF: Partial<Record<keyof EstimateValues, FieldName>> = {
  customer: 'customer',
  pieces: 'pieces',
  height: 'height',
  width: 'width',
  thickness: 'thickness',
  otherThickness: 'thickness',
  sell: 'sell',
  lossPercent: 'lossPercent',
  note: 'note',
  sheetCost: 'sheetCost',
  scrap: 'scrap',
  density: 'density',
};

/** Loads what the form prefills from, then shows it (the form starts only when everything has arrived). */
export default function Estimator() {
  const { isOwner } = useAuth();
  const reference = useReference();
  const prefill = useOrderPrefill(isOwner);

  if (reference.isPending || (isOwner && prefill.isPending)) return <Spinner label="Loading form" />;
  if (reference.isError) {
    return (
      <ErrorState
        error={reference.error}
        title="Could not load the form"
        onRetry={() => void reference.refetch()}
      />
    );
  }
  // the rate fields are hidden, so nobody could type rates by hand: without the usual ones, do not carry on
  if (isOwner && prefill.isError && !prefill.data) {
    return (
      <ErrorState
        error={prefill.error}
        title="Could not load the previous rates"
        onRetry={() => void prefill.refetch()}
      />
    );
  }
  const notices: string[] = [];
  let initial = blankEstimate(isOwner ? reference.data.density : null);
  let rateLabel: string | null = null;
  if (isOwner && prefill.data) {
    const p = prefill.data;
    initial = {
      ...initial,
      sheetCost: p.sheet_cost_per_kg != null ? String(p.sheet_cost_per_kg) : '',
      scrap: p.scrap_per_kg != null ? String(p.scrap_per_kg) : '',
    };
    rateLabel =
      p.source === 'last_order'
        ? `prefilled from order #${p.from_order_no} - confirm`
        : p.source === 'settings'
          ? 'from Settings defaults - confirm'
          : null;
    if (p.source === null) {
      notices.push(
        'No cost rates are saved yet. Set the default rates in Settings to calculate an estimate.',
      );
    }
  }
  return (
    <EstimatorForm
      reference={reference.data}
      isOwner={isOwner}
      initial={initial}
      rateLabel={rateLabel}
      notices={notices}
    />
  );
}

interface Props {
  reference: Reference;
  isOwner: boolean;
  initial: EstimateValues;
  rateLabel: string | null;
  notices: string[];
}

function EstimatorForm({ reference, isOwner, initial, rateLabel, notices }: Props) {
  const toast = useToast();
  const formRef = useRef<HTMLFormElement>(null);
  const [values, setValues] = useState<EstimateValues>(initial);
  const [touched, setTouched] = useState<Partial<Record<FieldName, true>>>({});
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const create = useCreateEstimate();
  const { bypass, leaveTo } = useLeaveNavigation();
  const dirty = isEstimateDirty(values, initial);
  // an assistant's estimates use the owner's default rates; until they exist the API refuses (422)
  const blocked = !isOwner && !reference.rates_configured;

  const set = <K extends keyof EstimateValues>(key: K, value: EstimateValues[K]) => {
    setValues((v) => ({ ...v, [key]: value }));
    const field = FIELD_OF[key];
    if (field && serverErrors[field]) setServerErrors((e) => ({ ...e, [field]: undefined }));
  };
  const clientErrors = useMemo(() => validateEstimate(values, { isOwner }), [values, isOwner]);
  const errorOf = (field: FieldName): string | undefined =>
    serverErrors[field] ?? (submitted || touched[field] ? clientErrors[field] : undefined);
  const blur = (field: FieldName) => () => setTouched((t) => ({ ...t, [field]: true }));
  const payload = useMemo(() => estimateRequest(values, isOwner), [values, isOwner]);

  const focusFirst = (errors: FieldErrors) => {
    const field = FIELD_ORDER.find((f) => errors[f]);
    if (field) formRef.current?.querySelector<HTMLElement>(`[data-field="${field}"]`)?.focus();
  };

  const save = () => {
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    const problems = validateEstimate(values, { isOwner });
    if (Object.keys(problems).length > 0) {
      setFormError('Check the highlighted fields.');
      focusFirst(problems);
      return;
    }
    create.mutate(estimateCreate(values, isOwner), {
      onSuccess: (saved) => {
        toast.success(`Estimate #${saved.id} saved`);
        leaveTo(`/estimates/${saved.id}`);
      },
      onError: (error) => {
        const mapped = error instanceof ApiError ? mapEstimateErrors(error.fieldErrors) : {};
        setServerErrors(mapped);
        setFormError(errorMessage(error));
        focusFirst(mapped);
      },
    });
  };
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!create.isPending && !blocked) save();
  };

  const thicknessChoice = values.otherThickness ? 'other' : values.thickness;

  return (
    <>
      <UnsavedGuard dirty={dirty} bypass={bypass} />
      <PageHeader
        title="New estimate"
        subtitle="A quote for a customer. It is not an order and nothing is billed."
      />

      {notices.map((n) => (
        <div key={n} className="banner banner-warn spaced" role="alert">
          {n}
        </div>
      ))}
      {blocked ? (
        <div className="banner banner-warn spaced" role="alert">
          {RATES_MISSING_MESSAGE}
        </div>
      ) : null}
      {formError ? (
        <div className="banner banner-danger spaced" role="alert">
          {formError}
        </div>
      ) : null}

      <form ref={formRef} className="order-form" onSubmit={onSubmit} noValidate>
        <div className="order-main stack">
          <FormField
            label="Customer"
            error={errorOf('customer')}
            hint="Optional. Pick an existing customer or type a new name."
          >
            {(p) => (
              <CustomerPicker
                {...p}
                data-field="customer"
                value={values.customer}
                onChange={(v) => set('customer', v)}
                onBlur={blur('customer')}
                autoFocus
              />
            )}
          </FormField>

          <div className="grid-2">
            <FormField label="Pieces" required error={errorOf('pieces')}>
              {(p) => (
                <NumberField
                  {...p}
                  data-field="pieces"
                  value={values.pieces}
                  decimals={0}
                  onChange={(v) => set('pieces', v)}
                  onBlur={blur('pieces')}
                />
              )}
            </FormField>
            <FormField label="Height (in)" required error={errorOf('height')}>
              {(p) => (
                <NumberField
                  {...p}
                  data-field="height"
                  value={values.height}
                  onChange={(v) => set('height', v)}
                  onBlur={blur('height')}
                />
              )}
            </FormField>
          </div>

          <div className="grid-2">
            <FormField label="Width (in)" required error={errorOf('width')}>
              {(p) => (
                <NumberField
                  {...p}
                  data-field="width"
                  value={values.width}
                  onChange={(v) => set('width', v)}
                  onBlur={blur('width')}
                />
              )}
            </FormField>
            <FormField label="Thickness (mm)" required error={errorOf('thickness')}>
              {(p) => (
                <div className="stack-tight">
                  <Select
                    {...p}
                    data-field="thickness"
                    value={thicknessChoice}
                    placeholder="Select thickness"
                    options={[
                      ...reference.thickness_mm.map((mm) => ({ value: String(mm), label: `${mm} mm` })),
                      { value: 'other', label: 'Other...' },
                    ]}
                    onChange={(v) => {
                      setValues((cur) => ({
                        ...cur,
                        otherThickness: v === 'other',
                        thickness: v === 'other' ? '' : v,
                      }));
                      setServerErrors((e) => ({ ...e, thickness: undefined }));
                    }}
                    onBlur={blur('thickness')}
                  />
                  {values.otherThickness ? (
                    <NumberField
                      aria-label="Thickness in mm (other)"
                      data-field="thickness-other"
                      value={values.thickness}
                      onChange={(v) => set('thickness', v)}
                      onBlur={blur('thickness')}
                      placeholder="mm"
                      autoFocus
                    />
                  ) : null}
                </div>
              )}
            </FormField>
          </div>

          <div className="grid-2">
            {/* private: the digits are masked on screen and the label is kept for screen readers only */}
            <div className="price-field">
              <FormField label="Sell price per kg (₹)" required error={errorOf('sell')}>
                {(p) => (
                  <NumberField
                    {...p}
                    data-field="sell"
                    className="masked"
                    spellCheck={false}
                    value={values.sell}
                    onChange={(v) => set('sell', v)}
                    onBlur={blur('sell')}
                    onCopy={(e) => e.preventDefault()}
                    onCut={(e) => e.preventDefault()}
                    onDragStart={(e) => e.preventDefault()}
                  />
                )}
              </FormField>
            </div>
            <FormField
              label="Waste (%)"
              required
              error={errorOf('lossPercent')}
              hint="Percentage of the total sheet weight (all pieces together, not one piece) lost in cutting. 30 is the usual value."
            >
              {(p) => (
                <NumberField
                  {...p}
                  data-field="lossPercent"
                  value={values.lossPercent}
                  decimals={2}
                  onChange={(v) => set('lossPercent', v)}
                  onBlur={blur('lossPercent')}
                />
              )}
            </FormField>
          </div>

          <FormField
            label="Note"
            error={errorOf('note')}
            hint="Internal. It is not printed on the quotation."
          >
            {(p) => (
              <textarea
                {...p}
                data-field="note"
                className="control"
                rows={2}
                maxLength={500}
                value={values.note}
                onChange={(e) => set('note', e.target.value)}
                onBlur={blur('note')}
              />
            )}
          </FormField>

          {/* keep the focus in the field until the click lands: a message appearing on blur would move the buttons */}
          <div className="row form-actions" onMouseDown={(e) => e.preventDefault()}>
            <button type="submit" className="btn btn-primary" disabled={create.isPending || blocked}>
              {create.isPending ? 'Saving...' : 'Save estimate'}
            </button>
            <button
              type="button"
              className="btn btn-quiet"
              disabled={create.isPending}
              onClick={() => (dirty ? setConfirmCancel(true) : leaveTo('/estimates'))}
            >
              Cancel
            </button>
          </div>
        </div>

        <div className="order-side stack">
          <EstimatePanel
            payload={payload}
            isOwner={isOwner}
            blockedMessage={blocked ? 'No result until the owner has set the default rates.' : undefined}
          />
          {/* internal rates: kept and sent as before, never shown here */}
          {isOwner ? (
            <section className="card" aria-label="Cost rates (owner only)" hidden>
              <h2>Cost rates</h2>
              <p className="hint rate-source">{rateLabel}</p>
              <FormField label="Sheet cost per kg (₹)" error={errorOf('sheetCost')}>
                {(p) => (
                  <NumberField
                    {...p}
                    data-field="sheetCost"
                    value={values.sheetCost}
                    onChange={(v) => set('sheetCost', v)}
                    onBlur={blur('sheetCost')}
                  />
                )}
              </FormField>
              <FormField label="Scrap price per kg (₹)" error={errorOf('scrap')}>
                {(p) => (
                  <NumberField
                    {...p}
                    data-field="scrap"
                    value={values.scrap}
                    onChange={(v) => set('scrap', v)}
                    onBlur={blur('scrap')}
                  />
                )}
              </FormField>
              <FormField label="Density (g/cm³)" error={errorOf('density')}>
                {(p) => (
                  <NumberField
                    {...p}
                    data-field="density"
                    value={values.density}
                    onChange={(v) => set('density', v)}
                    onBlur={blur('density')}
                  />
                )}
              </FormField>
              <p className="hint">Clear both rates to use the Settings default rates.</p>
            </section>
          ) : null}
        </div>
      </form>

      <ConfirmDialog
        open={confirmCancel}
        title="Discard your changes?"
        confirmLabel="Discard"
        danger
        onCancel={() => setConfirmCancel(false)}
        onConfirm={() => leaveTo('/estimates')}
      >
        <p>This estimate is not saved. If you leave now it is lost.</p>
      </ConfirmDialog>
    </>
  );
}
