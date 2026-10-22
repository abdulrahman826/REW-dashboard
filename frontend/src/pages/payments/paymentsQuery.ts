import type { PaymentsQuery } from '../../api/types';
import { addDaysISO, isISODate } from '../../lib/dates';

/** Everything the Payments & Dues page shows is a function of this state, and the state lives in the URL. */
export type PaymentsTab = 'dues' | 'history';
export const PAGE_SIZES = [25, 50, 100] as const;
export type PageSize = (typeof PAGE_SIZES)[number];

export interface PaymentsState {
  tab: PaymentsTab;
  /** History filter: customer id */
  customer: number | null;
  /** History filter: first day, inclusive */
  from: string;
  /** History filter: last day, inclusive */
  to: string;
  voided: boolean;
  limit: PageSize;
  offset: number;
}

export const DEFAULT_STATE: PaymentsState = {
  tab: 'dues',
  customer: null,
  from: '',
  to: '',
  voided: false,
  limit: 25,
  offset: 0,
};

export function parsePaymentsSearch(sp: URLSearchParams): PaymentsState {
  const customer = Number(sp.get('customer'));
  const from = sp.get('from') ?? '';
  const to = sp.get('to') ?? '';
  const limit = Number(sp.get('limit'));
  const offset = Number(sp.get('offset'));
  return {
    tab: sp.get('tab') === 'history' ? 'history' : 'dues',
    customer: Number.isInteger(customer) && customer > 0 ? customer : null,
    from: isISODate(from) ? from : '',
    to: isISODate(to) ? to : '',
    voided: sp.get('voided') === '1',
    limit: PAGE_SIZES.find((n) => n === limit) ?? DEFAULT_STATE.limit,
    offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
  };
}

/** Only values that differ from the default are written. The Dues tab has paging only. */
export function toSearchParams(state: PaymentsState): URLSearchParams {
  const sp = new URLSearchParams();
  if (state.tab === 'history') {
    sp.set('tab', 'history');
    if (state.customer !== null) sp.set('customer', String(state.customer));
    if (state.from) sp.set('from', state.from);
    if (state.to) sp.set('to', state.to);
    if (state.voided) sp.set('voided', '1');
  }
  if (state.limit !== DEFAULT_STATE.limit) sp.set('limit', String(state.limit));
  if (state.offset > 0) sp.set('offset', String(state.offset));
  return sp;
}

/** `GET /payments` (and `/export/payments.xlsx`) parameters. The API's `end` is exclusive, the screen's "to" is inclusive. */
export function toApiQuery(state: PaymentsState): PaymentsQuery {
  return {
    customer_id: state.customer ?? undefined,
    start: state.from || undefined,
    end: state.to ? addDaysISO(state.to, 1) : undefined,
    include_voided: state.voided || undefined,
    limit: state.limit,
    offset: state.offset,
  };
}

/** true when a filter (not just paging) narrows the history */
export function hasHistoryFilters(state: PaymentsState): boolean {
  return Boolean(state.customer !== null || state.from || state.to || state.voided);
}
