import type { JobKind, JobsQuery, JobStatus } from '../../api/types';
import { addDaysISO, isISODate } from '../../lib/dates';

/** Everything the orders list shows is a function of this state, and the state lives in the URL query string. */
export type SortKey = 'order_date' | 'order_no' | 'amount';
export const PAGE_SIZES = [25, 50, 100] as const;
export type PageSize = (typeof PAGE_SIZES)[number];

export interface OrdersState {
  q: string;
  status: '' | JobStatus;
  kind: '' | JobKind;
  /** first day, inclusive */
  from: string;
  /** last day, inclusive */
  to: string;
  /** owner only: orders priced with the Settings default rates */
  review: boolean;
  sort: SortKey;
  order: 'asc' | 'desc';
  limit: PageSize;
  offset: number;
}

export const DEFAULT_STATE: OrdersState = {
  q: '',
  status: '',
  kind: '',
  from: '',
  to: '',
  review: false,
  sort: 'order_date',
  order: 'desc',
  limit: 25,
  offset: 0,
};

const SORTS: SortKey[] = ['order_date', 'order_no', 'amount'];

export function parseOrdersSearch(sp: URLSearchParams, isOwner: boolean): OrdersState {
  const status = (sp.get('status') ?? '').toUpperCase();
  const kind = sp.get('kind') ?? '';
  const sort = sp.get('sort') ?? '';
  const order = sp.get('order');
  const limit = Number(sp.get('limit'));
  const offset = Number(sp.get('offset'));
  const from = sp.get('from') ?? '';
  const to = sp.get('to') ?? '';
  return {
    q: sp.get('q') ?? '',
    status: status === 'PAID' || status === 'DUE' || status === 'OPEN' ? status : '',
    kind: kind === 'cut' || kind === 'extra_cutting' ? kind : '',
    from: isISODate(from) ? from : '',
    to: isISODate(to) ? to : '',
    // the dashboard links with the API's own name for the filter (?rates_source=default)
    review: isOwner && (sp.get('review') === '1' || sp.get('rates_source') === 'default'),
    sort: SORTS.find((s) => s === sort) ?? DEFAULT_STATE.sort,
    order: order === 'asc' || order === 'desc' ? order : DEFAULT_STATE.order,
    limit: PAGE_SIZES.find((n) => n === limit) ?? DEFAULT_STATE.limit,
    offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
  };
}

/** Only values that differ from the default are written, so a plain list has a plain URL. */
export function toSearchParams(state: OrdersState): URLSearchParams {
  const sp = new URLSearchParams();
  if (state.q) sp.set('q', state.q);
  if (state.status) sp.set('status', state.status);
  if (state.kind) sp.set('kind', state.kind);
  if (state.from) sp.set('from', state.from);
  if (state.to) sp.set('to', state.to);
  if (state.review) sp.set('review', '1');
  if (state.sort !== DEFAULT_STATE.sort) sp.set('sort', state.sort);
  if (state.order !== DEFAULT_STATE.order) sp.set('order', state.order);
  if (state.limit !== DEFAULT_STATE.limit) sp.set('limit', String(state.limit));
  if (state.offset > 0) sp.set('offset', String(state.offset));
  return sp;
}

/** `GET /jobs` parameters. The API's `end` is exclusive, the screen's "to" date is inclusive. */
export function toApiQuery(state: OrdersState): JobsQuery {
  return {
    q: state.q.trim() || undefined,
    status: state.status || undefined,
    start: state.from || undefined,
    end: state.to ? addDaysISO(state.to, 1) : undefined,
    kind: state.kind || undefined,
    rates_source: state.review ? 'default' : undefined,
    sort: state.sort,
    order: state.order,
    limit: state.limit,
    offset: state.offset,
  };
}

/** true when a filter (not just sorting or paging) narrows the list */
export function hasFilters(state: OrdersState): boolean {
  return Boolean(state.q || state.status || state.kind || state.from || state.to || state.review);
}
