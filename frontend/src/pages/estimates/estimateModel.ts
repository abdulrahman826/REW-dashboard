import type { EstimateCreate, EstimateRequest } from '../../api/types';
import { parseDecimalInput } from '../../lib/format';

/** Every input of the estimator as typed text (numbers stay decimal STRINGS, exactly as they will be sent). */
export interface EstimateValues {
  customer: string;
  pieces: string;
  height: string;
  width: string;
  /** thickness in mm; typed in a box when `otherThickness` is on, otherwise one of the Settings list */
  thickness: string;
  otherThickness: boolean;
  sell: string;
  /** loss share as a PERCENTAGE ('30'); the API gets the fraction ('0.3') */
  lossPercent: string;
  note: string;
  // owner only
  sheetCost: string;
  scrap: string;
  density: string;
}

export type FieldName =
  | 'customer'
  | 'pieces'
  | 'height'
  | 'width'
  | 'thickness'
  | 'sell'
  | 'lossPercent'
  | 'note'
  | 'sheetCost'
  | 'scrap'
  | 'density';
export type FieldErrors = Partial<Record<FieldName, string>>;

export const DEFAULT_LOSS_PERCENT = '30';

export const FIELD_LABEL: Record<FieldName, string> = {
  customer: 'Customer',
  pieces: 'Pieces',
  height: 'Height',
  width: 'Width',
  thickness: 'Thickness',
  sell: 'Sell price per kg',
  lossPercent: 'Loss share',
  note: 'Note',
  sheetCost: 'Sheet cost per kg',
  scrap: 'Scrap price per kg',
  density: 'Density',
};

/** API field name -> form field, to put a server 422 next to the right input */
const SERVER_FIELD: Record<string, FieldName> = {
  customer_name: 'customer',
  pieces: 'pieces',
  height_in: 'height',
  width_in: 'width',
  thickness_mm: 'thickness',
  sell_per_kg: 'sell',
  loss_share: 'lossPercent',
  note: 'note',
  sheet_cost_per_kg: 'sheetCost',
  scrap_per_kg: 'scrap',
  density: 'density',
};

/** Fields in the order they sit on screen, so the first problem can be focused. */
export const FIELD_ORDER: FieldName[] = [
  'customer',
  'pieces',
  'height',
  'width',
  'thickness',
  'sell',
  'lossPercent',
  'note',
  'sheetCost',
  'scrap',
  'density',
];

export function mapEstimateErrors(fieldErrors: Record<string, string> | undefined): FieldErrors {
  const out: FieldErrors = {};
  for (const [field, message] of Object.entries(fieldErrors ?? {})) {
    const key = SERVER_FIELD[field];
    if (key && !out[key]) out[key] = `${FIELD_LABEL[key]} ${message}`;
  }
  return out;
}

export function blankEstimate(density: number | null): EstimateValues {
  return {
    customer: '',
    pieces: '',
    height: '',
    width: '',
    thickness: '',
    otherThickness: false,
    sell: '',
    lossPercent: DEFAULT_LOSS_PERCENT,
    note: '',
    sheetCost: '',
    scrap: '',
    density: density != null ? String(density) : '',
  };
}

// ---------- loss share: percentage on screen, fraction on the wire (decimal-point shifts on the text, no floats) ----------
/** '30' -> '0.3', '12.5' -> '0.125'; null unless 0 <= x < 100. */
export function percentToFraction(text: string): string | null {
  const parsed = parseDecimalInput(text);
  if (parsed === null) return null;
  const [int = '0', frac = ''] = parsed.split('.');
  if (int.length > 2) return null;
  const digits = (int + frac).padStart(frac.length + 3, '0');
  const cut = digits.length - (frac.length + 2);
  const out = `${digits.slice(0, cut)}.${digits.slice(cut)}`
    .replace(/0+$/, '')
    .replace(/\.$/, '')
    .replace(/^0+(?=\d)/, '');
  return out || '0';
}

/** '0.3' -> '30', '0.125' -> '12.5' (a stored estimate shown as the percentage it was typed as). */
export function fractionToPercent(fraction: string): string {
  const [int = '0', frac = ''] = fraction.split('.');
  const padded = frac.padEnd(2, '0');
  const out = `${int}${padded.slice(0, 2)}.${padded.slice(2)}`
    .replace(/0+$/, '')
    .replace(/\.$/, '')
    .replace(/^0+(?=\d)/, '');
  return out || '0';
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

export function validateEstimate(v: EstimateValues, { isOwner }: { isOwner: boolean }): FieldErrors {
  const e: FieldErrors = {};
  if (v.customer.trim().length > 120) e.customer = 'Customer name can be at most 120 characters';
  if (v.note.length > 500) e.note = 'Note can be at most 500 characters';
  e.pieces = checkNumber(
    'Pieces',
    v.pieces,
    { min: 1, max: 1_000_000, integer: true },
    'the number of pieces',
  );
  e.height = checkNumber('Height', v.height, { gt: 0, max: 10_000 }, 'the height in inches');
  e.width = checkNumber('Width', v.width, { gt: 0, max: 10_000 }, 'the width in inches');
  e.thickness = checkNumber('Thickness', v.thickness, { gt: 0, max: 1_000 }, 'the thickness in mm');
  e.sell = checkNumber('Sell price per kg', v.sell, { gt: 0, max: 1_000_000 }, 'the sell price per kg');
  if (v.lossPercent.trim() === '') e.lossPercent = 'Enter the loss share as a percentage (30 is usual)';
  else if (percentToFraction(v.lossPercent) === null)
    e.lossPercent = 'Loss share must be less than 100 % and not below 0 %';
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
  return Object.fromEntries(Object.entries(e).filter(([, m]) => m)) as FieldErrors;
}

/**
 * The body of `POST /calc/estimate`, or null while the inputs cannot be calculated yet.
 * Assistants never send rates or density (the API answers 403); owners send them when they are valid, and
 * leave both rates out to use the Settings defaults.
 */
export function estimateRequest(v: EstimateValues, isOwner: boolean): EstimateRequest | null {
  if (Object.keys(validateEstimate(v, { isOwner })).length > 0) return null;
  const body: EstimateRequest = {
    pieces: Number(v.pieces),
    height_in: v.height,
    width_in: v.width,
    thickness_mm: v.thickness,
    sell_per_kg: v.sell,
    loss_share: percentToFraction(v.lossPercent) ?? '',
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

export function estimateCreate(v: EstimateValues, isOwner: boolean): EstimateCreate {
  const request = estimateRequest(v, isOwner);
  if (!request) throw new Error('estimateCreate called with invalid values');
  return { ...request, customer_name: v.customer.trim() || null, note: v.note.trim() || null };
}

/** true when any field differs from what the form started with (for the unsaved-changes prompt). */
export function isEstimateDirty(v: EstimateValues, initial: EstimateValues): boolean {
  return (Object.keys(v) as (keyof EstimateValues)[]).some((k) => v[k] !== initial[k]);
}
