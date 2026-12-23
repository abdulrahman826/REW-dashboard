import { useMemo, useRef, useState, type FormEvent } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import {
  useCreateExtraOrder,
  useCreateOrder,
  useOrder,
  useOrderDraft,
  useOrderPrefill,
  useUpdateOrder,
} from '../../api/hooks/orders';
import { useReference } from '../../api/hooks/reference';
import type { JobDetail, JobOut, OrderDraft, Reference } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { CustomerPicker } from '../../components/CustomerPicker';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { NumberField, focusUnreadableNumber } from '../../components/NumberField';
import { PageHeader } from '../../components/PageHeader';
import { Select } from '../../components/Select';
import { Spinner } from '../../components/Spinner';
import { useToast } from '../../components/Toast';
import { UnsavedGuard, useLeaveNavigation } from '../../components/UnsavedGuard';
import { todayISO } from '../../lib/dates';
import { submitErrorMessage, useIdempotencyKey } from '../../lib/idempotency';
import { formatKg } from '../../lib/format';
import NotFound from '../NotFound';
import { CalcPanel } from './CalcPanel';
import {
  FIELD_ORDER,
  afterSaveAndNew,
  blankValues,
  calcPayload,
  createPayload,
  extraPayload,
  isDirty,
  mapServerErrors,
  patchPayload,
  rupeesText,
  validate,
  valuesFromDraft,
  valuesFromJob,
  type FieldErrors,
  type FieldName,
  type FormValues,
} from './orderFormModel';

const FIELD_OF: Partial<Record<keyof FormValues, FieldName>> = {
  customer: 'customer',
  date: 'date',
  width: 'width',
  height: 'height',
  thickness: 'thickness',
  otherThickness: 'thickness',
  pieces: 'pieces',
  weight: 'weight',
  price: 'price',
  modeId: 'mode',
  notes: 'notes',
  amount: 'amount',
  sheetCost: 'sheetCost',
  scrap: 'scrap',
  density: 'density',
};

export default function OrderForm() {
  const { id } = useParams();
  if (id === undefined) return <NewOrder />;
  return /^\d+$/.test(id) && Number(id) > 0 ? <EditOrder orderId={Number(id)} /> : <NotFound />;
}

// ---------- loading: the form starts only when everything it prefills from has arrived ----------
function NewOrder() {
  const { isOwner } = useAuth();
  const [searchParams] = useSearchParams();
  const estimateParam = searchParams.get('estimate') ?? '';
  const estimateId = /^\d+$/.test(estimateParam) && Number(estimateParam) > 0 ? Number(estimateParam) : null;
  const reference = useReference();
  const prefill = useOrderPrefill(isOwner);
  const draft = useOrderDraft(estimateId);

  if (reference.isPending || (isOwner && prefill.isPending) || (estimateId !== null && draft.isPending)) {
    return <Spinner label="Loading form" />;
  }
  if (reference.isError) {
    return (
      <ErrorState
        error={reference.error}
        title="Could not load the form"
        onRetry={() => void reference.refetch()}
      />
    );
  }
  const ref = reference.data;
  const notices: string[] = [];
  let initial = blankValues(todayISO(), isOwner ? ref.density : null);
  const draftData: OrderDraft | undefined = draft.data;
  if (draftData) {
    initial = valuesFromDraft(draftData, ref, todayISO());
    if (draftData.legacy_sizes)
      notices.push(
        'This estimate was saved before the Height / Width change, so which size is the height is not recorded. Check Height and Width against the drawing before saving.',
      );
  } else if (estimateId !== null)
    notices.push(
      `Could not load estimate #${estimateId}: ${errorMessage(draft.error)}. Enter the order by hand.`,
    );
  if (!isOwner) initial = { ...initial, density: '' };
  // JARVIS opens the form for a customer it has confirmed; everything else is typed and checked here
  const customer = searchParams.get('customer');
  if (customer && !draftData) initial = { ...initial, customer: customer.slice(0, 120) };

  let rateLabel: string | null = null;
  if (isOwner) {
    if (prefill.data) {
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
            : 'No previous order and no Settings default rates - enter both rates';
    } else {
      notices.push(
        `Could not load the previous rates: ${errorMessage(prefill.error)}. Enter both rates by hand.`,
      );
      rateLabel = 'enter both rates';
    }
  }
  return (
    <OrderFormBody
      mode="create"
      reference={ref}
      isOwner={isOwner}
      initial={initial}
      rateLabel={rateLabel}
      estimate={draftData ? { id: draftData.estimate_id, forecast: draftData.forecast_weight_kg } : null}
      notices={notices}
    />
  );
}

function EditOrder({ orderId }: { orderId: number }) {
  const { isOwner } = useAuth();
  const order = useOrder(orderId);
  const reference = useReference();
  if (order.isPending || reference.isPending) return <Spinner label="Loading order" />;
  if (order.isError) {
    if (order.error instanceof ApiError && order.error.status === 404) return <NotFound />;
    return (
      <ErrorState
        error={order.error}
        title="Could not load this order"
        onRetry={() => void order.refetch()}
      />
    );
  }
  if (reference.isError) {
    return (
      <ErrorState
        error={reference.error}
        title="Could not load the form"
        onRetry={() => void reference.refetch()}
      />
    );
  }
  const job = order.data;
  return (
    <OrderFormBody
      key={job.id}
      mode="edit"
      job={job}
      reference={reference.data}
      isOwner={isOwner}
      initial={valuesFromJob(job, reference.data)}
      rateLabel={
        isOwner && job.kind === 'cut'
          ? job.rates_source === 'default'
            ? 'from Settings defaults - confirm'
            : 'as entered on this order'
          : null
      }
      estimate={null}
      notices={[]}
    />
  );
}

// ---------- the form ----------
interface BodyProps {
  mode: 'create' | 'edit';
  job?: JobDetail;
  reference: Reference;
  isOwner: boolean;
  initial: FormValues;
  rateLabel: string | null;
  estimate: { id: number; forecast: number } | null;
  notices: string[];
}

function OrderFormBody({
  mode,
  job,
  reference,
  isOwner,
  initial,
  rateLabel,
  estimate: estimateIn,
  notices,
}: BodyProps) {
  const toast = useToast();
  const editing = mode === 'edit';
  const formRef = useRef<HTMLFormElement>(null);
  const [values, setValues] = useState<FormValues>(initial);
  const [baseline, setBaseline] = useState<FormValues>(initial);
  // that link can also arrive while this form is already open: take the name only if nothing has been typed yet
  const [linked, setLinked] = useState(initial.customer);
  if (mode === 'create' && initial.customer !== linked) {
    setLinked(initial.customer);
    if (!isDirty(values, baseline)) {
      setValues(initial);
      setBaseline(initial);
    }
  }
  const [estimate, setEstimate] = useState(estimateIn);
  const [touched, setTouched] = useState<Partial<Record<FieldName, true>>>({});
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const createOrder = useCreateOrder();
  const createExtra = useCreateExtraOrder();
  const idem = useIdempotencyKey();
  const updateOrder = useUpdateOrder(job?.id ?? 0);
  const busy = createOrder.isPending || createExtra.isPending || updateOrder.isPending;

  const dirty = isDirty(values, baseline);
  const { bypass, leaveTo } = useLeaveNavigation();

  const set = <K extends keyof FormValues>(key: K, value: FormValues[K]) => {
    setValues((v) => ({ ...v, [key]: value }));
    const field = FIELD_OF[key];
    if (field && serverErrors[field]) setServerErrors((e) => ({ ...e, [field]: undefined }));
  };

  const clientErrors = useMemo(() => validate(values, { isOwner }), [values, isOwner]);
  const errorOf = (field: FieldName): string | undefined =>
    serverErrors[field] ?? (submitted || touched[field] ? clientErrors[field] : undefined);
  const blur = (field: FieldName) => () => setTouched((t) => ({ ...t, [field]: true }));
  const payload = useMemo(() => calcPayload(values, isOwner), [values, isOwner]);

  const focusField = (field: FieldName | undefined) =>
    field && formRef.current?.querySelector<HTMLElement>(`[data-field="${field}"]`)?.focus();
  const focusFirst = (errors: FieldErrors) => focusField(FIELD_ORDER.find((f) => errors[f]));

  const goBack = () => leaveTo(editing && job ? `/orders/${job.id}` : '/orders');

  const save = (andNew: boolean) => {
    if (focusUnreadableNumber(formRef.current)) return;
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    const problems = validate(values, { isOwner });
    if (Object.keys(problems).length > 0) {
      setFormError('Check the highlighted fields.');
      focusFirst(problems);
      return;
    }
    const onSuccess = (saved: JobOut) => {
      idem.reset();
      if (editing) {
        toast.success(`Order #${saved.order_no} saved`);
        leaveTo(`/orders/${saved.id}`);
      } else if (andNew) {
        toast.success(`Order #${saved.order_no} saved for ${saved.customer} - ready for the next one`);
        const next = afterSaveAndNew(values);
        setValues(next);
        setBaseline(next);
        setEstimate(null);
        setSubmitted(false);
        setTouched({});
        focusField('customer');
      } else {
        toast.success(`Order #${saved.order_no} saved`);
        leaveTo(`/orders/${saved.id}`);
      }
    };
    const onError = (error: unknown) => {
      const mapped = error instanceof ApiError ? mapServerErrors(error.fieldErrors) : {};
      setServerErrors(mapped);
      setFormError(editing ? errorMessage(error) : submitErrorMessage(error));
      focusFirst(mapped);
    };
    if (editing) updateOrder.mutate(patchPayload(values, baseline, isOwner), { onSuccess, onError });
    else if (values.extra) {
      const body = extraPayload(values);
      createExtra.mutate({ body, idempotencyKey: idem.keyFor(body) }, { onSuccess, onError });
    } else {
      const body = createPayload(values, isOwner, estimate?.id ?? null);
      createOrder.mutate({ body, idempotencyKey: idem.keyFor(body) }, { onSuccess, onError });
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!busy) save(false);
  };

  const thicknessChoice = values.otherThickness ? 'other' : values.thickness;
  const showCostBlock = isOwner && !values.extra;

  return (
    <>
      <UnsavedGuard dirty={dirty} bypass={bypass} />
      <PageHeader title={editing && job ? `Edit order #${job.order_no}` : 'New order'} />

      {notices.map((n) => (
        <div key={n} className="banner banner-warn spaced" role="alert">
          {n}
        </div>
      ))}
      {estimate ? (
        <div className="banner banner-info spaced" role="status">
          Prefilled from estimate #{estimate.id}. The estimate weight is only a forecast: enter the measured
          weight.
        </div>
      ) : null}
      {!isOwner && !reference.rates_configured && !values.extra ? (
        <div className="banner banner-warn spaced" role="alert">
          The owner has not set the default rates yet. A cut order cannot be calculated or saved until they do
          - ask the owner to set them in Settings. (Extra cutting orders do not need rates.)
        </div>
      ) : null}
      {formError ? (
        <div className="banner banner-danger spaced" role="alert">
          {formError}
        </div>
      ) : null}

      <form ref={formRef} className="order-form" onSubmit={onSubmit} noValidate>
        <div className="order-main stack">
          {!editing ? (
            <label className="check">
              <input
                type="checkbox"
                checked={values.extra}
                onChange={(e) => set('extra', e.target.checked)}
              />
              Extra cutting (amount only, no size or weight)
            </label>
          ) : values.extra ? (
            <p className="muted">Extra cutting order</p>
          ) : null}

          <FormField
            label="Customer"
            required
            error={errorOf('customer')}
            hint={
              editing
                ? 'The customer of an existing order cannot be changed here.'
                : 'Pick an existing customer or type a new name.'
            }
          >
            {(p) => (
              <CustomerPicker
                {...p}
                data-field="customer"
                value={values.customer}
                onChange={(v) => set('customer', v)}
                onBlur={blur('customer')}
                disabled={editing}
                autoFocus={!editing}
              />
            )}
          </FormField>

          <FormField label="Order date" required error={errorOf('date')}>
            {(p) => (
              <input
                {...p}
                data-field="date"
                className="control"
                type="date"
                value={values.date}
                autoFocus={editing}
                onChange={(e) => set('date', e.target.value)}
                onBlur={blur('date')}
              />
            )}
          </FormField>

          {values.extra ? (
            <FormField label="Amount (whole rupees)" required error={errorOf('amount')}>
              {(p) => (
                <NumberField
                  {...p}
                  data-field="amount"
                  value={values.amount}
                  decimals={0}
                  onChange={(v) => set('amount', v)}
                  onBlur={blur('amount')}
                />
              )}
            </FormField>
          ) : (
            <>
              <div className="grid-2">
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
              </div>
              <div className="grid-2">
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
              </div>
              <div className="grid-2">
                <FormField
                  label="Measured weight (kg)"
                  required
                  error={errorOf('weight')}
                  hint={
                    estimate
                      ? `${formatKg(estimate.forecast)} forecast - enter the measured weight`
                      : 'Weigh the cut pieces; this is not the sheet weight.'
                  }
                >
                  {(p) => (
                    <NumberField
                      {...p}
                      data-field="weight"
                      value={values.weight}
                      onChange={(v) => set('weight', v)}
                      onBlur={blur('weight')}
                    />
                  )}
                </FormField>
                <FormField label="Price per kg (₹)" required error={errorOf('price')}>
                  {(p) => (
                    <NumberField
                      {...p}
                      data-field="price"
                      value={values.price}
                      onChange={(v) => set('price', v)}
                      onBlur={blur('price')}
                    />
                  )}
                </FormField>
              </div>
            </>
          )}

          <div className="grid-2">
            <FormField label="Payment mode" error={errorOf('mode')}>
              {(p) => (
                <Select
                  {...p}
                  data-field="mode"
                  value={values.modeId}
                  placeholder="Not set"
                  onChange={(v) => set('modeId', v)}
                  options={reference.payment_modes.map((m) => ({ value: String(m.id), label: m.name }))}
                />
              )}
            </FormField>
            {!editing ? (
              <div className="field">
                <span className="field-label" aria-hidden="true">
                  &nbsp;
                </span>
                <label className="check paid-check">
                  <input
                    type="checkbox"
                    checked={values.paid}
                    onChange={(e) => set('paid', e.target.checked)}
                  />
                  Paid in full now
                </label>
              </div>
            ) : null}
          </div>

          <FormField label="Notes" error={errorOf('notes')}>
            {(p) => (
              <textarea
                {...p}
                data-field="notes"
                className="control"
                rows={2}
                maxLength={500}
                value={values.notes}
                onChange={(e) => set('notes', e.target.value)}
                onBlur={blur('notes')}
              />
            )}
          </FormField>

          {/* keep the focus in the field until the click lands: a message appearing on blur would move the buttons */}
          <div className="row form-actions" onMouseDown={(e) => e.preventDefault()}>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? 'Saving...' : editing ? 'Save changes' : 'Save'}
            </button>
            {!editing ? (
              <button type="button" className="btn" disabled={busy} onClick={() => save(true)}>
                Save &amp; New
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-quiet"
              disabled={busy}
              onClick={() => (dirty ? setConfirmCancel(true) : goBack())}
            >
              Cancel
            </button>
          </div>
          <p className="hint">Amounts are rounded to whole rupees (half-up, provisional)</p>
        </div>

        <div className="order-side stack">
          {showCostBlock ? (
            <section className="card" aria-label="Cost rates (owner only)">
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
              <p className="hint">
                Clear both rates to use the Settings default rates; the order is then flagged DEFAULT RATES
                for review.
              </p>
              {editing && job?.rates_source === 'default' ? (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={values.reviewed}
                    onChange={(e) => set('reviewed', e.target.checked)}
                  />
                  I have checked these rates (saves them as entered)
                </label>
              ) : null}
            </section>
          ) : null}
          {values.extra ? (
            <section className="card calc-panel" aria-label="Amount">
              <h2>Amount</h2>
              <p className="calc-amount num">{rupeesText(values.amount)}</p>
            </section>
          ) : (
            <CalcPanel payload={payload} isOwner={isOwner} />
          )}
        </div>
      </form>

      <ConfirmDialog
        open={confirmCancel}
        title="Discard your changes?"
        confirmLabel="Discard"
        danger
        onCancel={() => setConfirmCancel(false)}
        onConfirm={() => {
          setConfirmCancel(false);
          goBack();
        }}
      >
        <p>This order has changes that are not saved. If you leave now they are lost.</p>
      </ConfirmDialog>
    </>
  );
}
