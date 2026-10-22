import type { ScrapSaleCreate, ScrapSalesQuery } from '../../api/types';
import { addDaysISO, isISODate } from '../../lib/dates';

export const MAX_KG = 1_000_000;
export const MAX_RUPEES = 100_000_000;
const MAX_BUYER = 120;
const MAX_NOTE = 500;

export interface ScrapForm {
  date: string;
  weight: string;
  amount: string;
  buyer: string;
  note: string;
}
export type ScrapField = 'date' | 'weight' | 'amount' | 'buyer' | 'note';

/** Checks the form like the API does (docs/API.md: kg > 0, whole rupees >= 1) and builds the request body. */
export function validateScrapSale(f: ScrapForm): {
  errors: Partial<Record<ScrapField, string>>;
  body: ScrapSaleCreate | null;
} {
  const errors: Partial<Record<ScrapField, string>> = {};
  const kg = Number(f.weight);
  if (f.weight === '') errors.weight = 'Enter the weight sold in kg';
  else if (!(kg > 0)) errors.weight = 'Weight must be more than 0 kg';
  else if (kg > MAX_KG) errors.weight = `Weight can be at most ${MAX_KG.toLocaleString('en-IN')} kg`;

  const rupees = Number(f.amount);
  if (f.amount === '') errors.amount = 'Enter the amount received in whole rupees';
  else if (!Number.isInteger(rupees)) errors.amount = 'Amount must be a whole number of rupees';
  else if (rupees < 1) errors.amount = 'Amount must be at least 1 rupee';
  else if (rupees > MAX_RUPEES)
    errors.amount = `Amount can be at most ${MAX_RUPEES.toLocaleString('en-IN')} rupees`;

  if (!isISODate(f.date)) errors.date = 'Enter a valid date';
  const buyer = f.buyer.trim();
  const note = f.note.trim();
  if (buyer.length > MAX_BUYER) errors.buyer = `Buyer can be at most ${MAX_BUYER} characters`;
  if (note.length > MAX_NOTE) errors.note = `Note can be at most ${MAX_NOTE} characters`;

  if (Object.keys(errors).length > 0) return { errors, body: null };
  return {
    errors,
    body: {
      sold_on: f.date,
      weight_kg: f.weight,
      amount_rupees: rupees,
      buyer: buyer || null,
      note: note || null,
    },
  };
}

/** The list's state, kept in the URL. `to` is inclusive on screen, the API's `end` exclusive. */
export const PAGE_SIZES = [25, 50, 100] as const;
export interface ScrapListState {
  from: string;
  to: string;
  voided: boolean;
  limit: (typeof PAGE_SIZES)[number];
  offset: number;
}
export const DEFAULT_QUERY: ScrapListState = { from: '', to: '', voided: false, limit: 25, offset: 0 };

export function parseScrapSearch(sp: URLSearchParams): ScrapListState {
  const from = sp.get('from') ?? '';
  const to = sp.get('to') ?? '';
  const limit = Number(sp.get('limit'));
  const offset = Number(sp.get('offset'));
  return {
    from: isISODate(from) ? from : '',
    to: isISODate(to) ? to : '',
    voided: sp.get('voided') === '1',
    limit: PAGE_SIZES.find((n) => n === limit) ?? DEFAULT_QUERY.limit,
    offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
  };
}

export function toSearchParams(s: ScrapListState): URLSearchParams {
  const sp = new URLSearchParams();
  if (s.from) sp.set('from', s.from);
  if (s.to) sp.set('to', s.to);
  if (s.voided) sp.set('voided', '1');
  if (s.limit !== DEFAULT_QUERY.limit) sp.set('limit', String(s.limit));
  if (s.offset > 0) sp.set('offset', String(s.offset));
  return sp;
}

export function toApiQuery(s: ScrapListState): ScrapSalesQuery {
  return {
    start: s.from || undefined,
    end: s.to ? addDaysISO(s.to, 1) : undefined,
    include_voided: s.voided || undefined,
    limit: s.limit,
    offset: s.offset,
  };
}

export function hasFilters(s: ScrapListState): boolean {
  return Boolean(s.from || s.to || s.voided);
}
