import type {
  CalcOrderRequest,
  ExtraJobCreate,
  JobCreate,
  JobOut,
  JobPatch,
  OrderDraft,
  Reference,
} from '../../api/types';
import { isISODate } from '../../lib/dates';
import { formatRupees } from '../../lib/format';

/** Every input of the order form as typed text (numbers stay decimal STRINGS, exactly as they will be sent). */
export interface FormValues {
  /** extra cutting order: customer, date, amount, mode, notes only */
  extra: boolean;
  customer: string;
  date: string;
  width: string;
  height: string;
  /** the thickness in mm; typed in a box when `otherThickness` is on, otherwise one of the Settings list */
  thickness: string;
  otherThickness: boolean;
  pieces: string;
  weight: string;
  price: string;
  /** payment mode id as text, '' = not set */
  modeId: string;
  paid: boolean;
  notes: string;
  /** extra cutting amount, whole rupees */
  amount: string;
  // owner only
  sheetCost: string;
  scrap: string;
  density: string;
  /** owner editing an order that has default rates: send the shown rates, which marks them as entered */
  reviewed: boolean;
}

export type FieldName =
  | 'customer'
  | 'date'
  | 'width'
  | 'height'
  | 'thickness'
  | 'pieces'
  | 'weight'
  | 'price'
  | 'mode'
  | 'notes'
  | 'amount'
  | 'sheetCost'
  | 'scrap'
  | 'density';
export type FieldErrors = Partial<Record<FieldName, string>>;

export const FIELD_LABEL: Record<FieldName, string> = {
  customer: 'Customer',
  date: 'Order date',
  width: 'Width',
  height: 'Height',
  thickness: 'Thickness',
  pieces: 'Pieces',
  weight: 'Measured weight',
  price: 'Price per kg',
  mode: 'Payment mode',
  notes: 'Notes',
  amount: 'Amount',
  sheetCost: 'Sheet cost per kg',
  scrap: 'Scrap price per kg',
  density: 'Density',
};

/** API field name -> form field, to put a server 422 next to the right input */
export const SERVER_FIELD: Record<string, FieldName> = {
  customer_name: 'customer',
  order_date: 'date',
  width_in: 'width',
  height_in: 'height',
  thickness_mm: 'thickness',
  pieces: 'pieces',
  weight_kg: 'weight',
  price_per_kg: 'price',
  payment_mode_id: 'mode',
  notes: 'notes',
  amount_rupees: 'amount',
  sheet_cost_per_kg: 'sheetCost',
  scrap_per_kg: 'scrap',
  density: 'density',
};

/** Fields in the order they sit on screen, so the first problem can be focused. */
export const FIELD_ORDER: FieldName[] = [
  'customer',
  'date',
  'height',
  'width',
  'thickness',
  'pieces',
  'weight',
  'price',
  'mode',
  'notes',
  'amount',
  'sheetCost',
  'scrap',
  'density',
];

export function mapServerErrors(fieldErrors: Record<string, string> | undefined): FieldErrors {
  const out: FieldErrors = {};
  for (const [field, message] of Object.entries(fieldErrors ?? {})) {
    const key = SERVER_FIELD[field];
    if (key && !out[key]) out[key] = `${FIELD_LABEL[key]} ${message}`;
  }
  return out;
}

export function blankValues(today: string, density: number | null): FormValues {
  return {
    extra: false,
    customer: '',
    date: today,
    width: '',
    height: '',
    thickness: '',
    otherThickness: false,
    pieces: '',
    weight: '',
    price: '',
    modeId: '',
    paid: false,
    notes: '',
    amount: '',
    sheetCost: '',
    scrap: '',
    density: density != null ? String(density) : '',
    reviewed: false,
  };
}

/** A thickness from the data: in the Settings list it is picked, otherwise it goes in the "other" box. */
function thicknessFields(mm: number | null | undefined, list: number[]) {
  if (mm == null) return { thickness: '', otherThickness: false };
  return { thickness: String(mm), otherThickness: !list.includes(mm) };
}

export function valuesFromJob(job: JobOut, reference: Reference): FormValues {
  const base = blankValues(job.order_date, job.density ?? reference.density);
  return {
    ...base,
    extra: job.kind === 'extra_cutting',
    customer: job.customer,
    modeId: job.payment_mode_id != null ? String(job.payment_mode_id) : '',
    notes: job.notes ?? '',
    amount: String(job.amount_rupees),
    width: job.width_in != null ? String(job.width_in) : '',
    height: job.height_in != null ? String(job.height_in) : '',
    ...thicknessFields(job.thickness_mm, reference.thickness_mm),
    pieces: job.pieces != null ? String(job.pieces) : '',
    weight: job.weight_kg != null ? String(job.weight_kg) : '',
    price: job.price_per_kg != null ? String(job.price_per_kg) : '',
    sheetCost: job.sheet_cost_per_kg != null ? String(job.sheet_cost_per_kg) : '',
    scrap: job.scrap_per_kg != null ? String(job.scrap_per_kg) : '',
  };
}

export function valuesFromDraft(draft: OrderDraft, reference: Reference, today: string): FormValues {
  return {
    ...blankValues(today, reference.density),
    customer: draft.customer_name ?? '',
    width: String(draft.width_in),
    height: String(draft.height_in),
    ...thicknessFields(draft.thickness_mm, reference.thickness_mm),
    pieces: String(draft.pieces),
    price: String(draft.price_per_kg),
  };
}

// ---------- validation (the same bounds as the API, so most mistakes are caught before the request) ----------
interface NumberRule {
  /** value must be greater than this (exclusive) */
  gt?: number;
  /** value must be at least this */
  min?: number;
  max: number;
  integer?: boolean;
}
const num = (n: number) => new Intl.NumberFormat('en-IN').format(n);

function checkNumber(label: string, text: string, rule: NumberRule, what: string): string | undefined {
  if (text.trim() === '') return `Enter ${what}`;
  const n = Number(text);
  if (!Number.isFinite(n)) return `${label} must be a number`;
  if (rule.integer && !Number.isInteger(n)) return `${label} must be a whole number`;
  if (rule.gt !== undefined && n <= rule.gt) return `${label} must be more than ${num(rule.gt)}`;
  if (rule.min !== undefined && n < rule.min) return `${label} must be at least ${num(rule.min)}`;
  if (n > rule.max) return `${label} can be at most ${num(rule.max)}`;
  return undefined;
}

export interface ValidateOptions {
  isOwner: boolean;
}

export function validate(v: FormValues, { isOwner }: ValidateOptions): FieldErrors {
  const e: FieldErrors = {};
  const customer = v.customer.trim();
  if (customer === '') e.customer = 'Enter the customer name';
  else if (customer.length > 120) e.customer = 'Customer name can be at most 120 characters';
  if (!isISODate(v.date)) e.date = 'Enter a valid date';
  if (v.notes.length > 500) e.notes = 'Notes can be at most 500 characters';
  if (v.extra) {
    e.amount = checkNumber(
      'Amount',
      v.amount,
      { min: 1, max: 100_000_000, integer: true },
      'the amount in whole rupees',
    );
    return strip(e);
  }
  e.width = checkNumber('Width', v.width, { gt: 0, max: 10_000 }, 'the width in inches');
  e.height = checkNumber('Height', v.height, { gt: 0, max: 10_000 }, 'the height in inches');
  e.thickness = checkNumber('Thickness', v.thickness, { gt: 0, max: 1_000 }, 'the thickness in mm');
  e.pieces = checkNumber(
    'Pieces',
    v.pieces,
    { min: 1, max: 1_000_000, integer: true },
    'the number of pieces',
  );
  e.weight = checkNumber('Measured weight', v.weight, { gt: 0, max: 1_000_000 }, 'the measured weight in kg');
  e.price = checkNumber('Price per kg', v.price, { gt: 0, max: 1_000_000 }, 'the price per kg');
  if (isOwner) {
    const bothEmpty = v.sheetCost.trim() === '' && v.scrap.trim() === '';
    if (!bothEmpty) {
      e.sheetCost = checkNumber(
        'Sheet cost per kg',
        v.sheetCost,
        { min: 0, max: 1_000_000 },
        'the sheet cost per kg, or clear both rates to use the Settings defaults',
      );
      e.scrap = checkNumber(
        'Scrap price per kg',
        v.scrap,
        { min: 0, max: 1_000_000 },
        'the scrap price per kg, or clear both rates to use the Settings defaults',
      );
    }
    e.density = checkNumber('Density', v.density, { gt: 0, max: 100 }, 'the density');
  }
  return strip(e);
}

function strip(e: FieldErrors): FieldErrors {
  return Object.fromEntries(Object.entries(e).filter(([, m]) => m)) as FieldErrors;
}

/**
 * The body of `POST /calc/order`, or null while the inputs cannot be calculated yet.
 * Assistants never send rates or density (the API answers 403); owners send them when they are valid.
 */
export function calcPayload(v: FormValues, isOwner: boolean): CalcOrderRequest | null {
  if (v.extra) return null;
  const errors = validate({ ...v, customer: 'x' }, { isOwner });
  if (Object.keys(errors).length > 0) return null;
  const body: CalcOrderRequest = {
    width_in: v.width,
    height_in: v.height,
    thickness_mm: v.thickness,
    pieces: Number(v.pieces),
    weight_kg: v.weight,
    price_per_kg: v.price,
  };
  if (isOwner) {
    if (v.sheetCost.trim() !== '') {
      body.sheet_cost_per_kg = v.sheetCost;
      body.scrap_per_kg = v.scrap;
    }
    body.density = v.density;
  }
  return body;
}

export function createPayload(v: FormValues, isOwner: boolean, estimateId: number | null): JobCreate {
  const calc = calcPayload(v, isOwner);
  if (!calc) throw new Error('createPayload called with invalid values');
  return {
    ...calc,
    customer_name: v.customer.trim(),
    order_date: v.date,
    payment_mode_id: v.modeId ? Number(v.modeId) : null,
    paid: v.paid,
    estimate_id: estimateId,
    notes: v.notes.trim() || null,
  };
}

export function extraPayload(v: FormValues): ExtraJobCreate {
  return {
    customer_name: v.customer.trim(),
    order_date: v.date,
    amount_rupees: Number(v.amount),
    payment_mode_id: v.modeId ? Number(v.modeId) : null,
    paid: v.paid,
    notes: v.notes.trim() || null,
  };
}

/**
 * `PATCH /jobs/{id}`: only what changed since the form was opened, so saving an old form never undoes what somebody
 * else saved meanwhile. Rates also go when the owner ticked "reviewed": sending them marks them as entered.
 */
export function patchPayload(v: FormValues, initial: FormValues, isOwner: boolean): JobPatch {
  const changed = (k: keyof FormValues) => v[k] !== initial[k];
  const body: JobPatch = {};
  if (changed('date')) body.order_date = v.date;
  if (changed('modeId')) body.payment_mode_id = v.modeId ? Number(v.modeId) : null;
  if (changed('notes')) body.notes = v.notes.trim() || null;
  if (v.extra) {
    if (changed('amount')) body.amount_rupees = Number(v.amount);
    return body;
  }
  if (changed('width')) body.width_in = v.width;
  if (changed('height')) body.height_in = v.height;
  if (changed('thickness')) body.thickness_mm = v.thickness;
  if (changed('pieces')) body.pieces = Number(v.pieces);
  if (changed('weight')) body.weight_kg = v.weight;
  if (changed('price')) body.price_per_kg = v.price;
  if (isOwner) {
    if (changed('density')) body.density = v.density;
    const ratesChanged = changed('sheetCost') || changed('scrap');
    if ((ratesChanged || v.reviewed) && v.sheetCost.trim() !== '') {
      body.sheet_cost_per_kg = v.sheetCost;
      body.scrap_per_kg = v.scrap;
    }
  }
  return body;
}

/** Save & New: everything is cleared except the date, the payment mode and the owner's rates and density. */
export function afterSaveAndNew(v: FormValues): FormValues {
  return {
    ...blankValues(v.date, null),
    extra: v.extra,
    modeId: v.modeId,
    sheetCost: v.sheetCost,
    scrap: v.scrap,
    density: v.density,
  };
}

export function isDirty(v: FormValues, initial: FormValues): boolean {
  return (Object.keys(v) as (keyof FormValues)[]).some((k) => v[k] !== initial[k]);
}

/** "₹1,450" for the extra-cutting preview (formatting only). */
export function rupeesText(amount: string): string {
  const n = Number(amount);
  return amount !== '' && Number.isFinite(n) ? formatRupees(n) : '-';
}
