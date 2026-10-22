import type { AuditItem, AuditQuery } from '../../api/types';
import { addDaysISO, isISODate } from '../../lib/dates';

export const ENTITIES = [
  'job',
  'payment',
  'customer',
  'estimate',
  'scrap_sale',
  'setting',
  'user',
  'backup',
] as const;
export const ENTITY_LABELS: Record<string, string> = {
  job: 'Order',
  payment: 'Payment',
  customer: 'Customer',
  estimate: 'Estimate',
  scrap_sale: 'Scrap sale',
  setting: 'Setting',
  user: 'User',
  backup: 'Backup',
};
/** The actions the backend writes; the filter sends the exact word. */
export const ACTIONS = [
  'create',
  'update',
  'delete',
  'void',
  'detach',
  'merge',
  'rename',
  'activate',
  'deactivate',
  'set_password',
  'change_password',
] as const;

export const PAGE_SIZES = [25, 50, 100] as const;

/** The audit list's state, kept in the URL. `to` is inclusive on screen, the API's `end` exclusive. */
export interface AuditState {
  entity: string;
  userId: string;
  action: string;
  from: string;
  to: string;
  limit: (typeof PAGE_SIZES)[number];
  offset: number;
}
export const DEFAULT_STATE: AuditState = {
  entity: '',
  userId: '',
  action: '',
  from: '',
  to: '',
  limit: 25,
  offset: 0,
};

export function parseAuditSearch(sp: URLSearchParams): AuditState {
  const from = sp.get('from') ?? '';
  const to = sp.get('to') ?? '';
  const limit = Number(sp.get('limit'));
  const offset = Number(sp.get('offset'));
  const user = sp.get('user') ?? '';
  return {
    entity: ENTITIES.find((e) => e === sp.get('entity')) ?? '',
    userId: /^\d+$/.test(user) ? user : '',
    action: (sp.get('action') ?? '').trim(),
    from: isISODate(from) ? from : '',
    to: isISODate(to) ? to : '',
    limit: PAGE_SIZES.find((n) => n === limit) ?? DEFAULT_STATE.limit,
    offset: Number.isInteger(offset) && offset > 0 ? offset : 0,
  };
}

export function toSearchParams(s: AuditState): URLSearchParams {
  const sp = new URLSearchParams();
  if (s.entity) sp.set('entity', s.entity);
  if (s.userId) sp.set('user', s.userId);
  if (s.action) sp.set('action', s.action);
  if (s.from) sp.set('from', s.from);
  if (s.to) sp.set('to', s.to);
  if (s.limit !== DEFAULT_STATE.limit) sp.set('limit', String(s.limit));
  if (s.offset > 0) sp.set('offset', String(s.offset));
  return sp;
}

export function toApiQuery(s: AuditState): AuditQuery {
  return {
    entity: s.entity || undefined,
    user_id: s.userId ? Number(s.userId) : undefined,
    action: s.action || undefined,
    start: s.from || undefined,
    end: s.to ? addDaysISO(s.to, 1) : undefined,
    limit: s.limit,
    offset: s.offset,
  };
}

export function hasFilters(s: AuditState): boolean {
  return Boolean(s.entity || s.userId || s.action || s.from || s.to);
}

/** Where to look at the thing a row is about; only orders and customers have a page. */
export function auditLink(
  item: Pick<AuditItem, 'entity' | 'entity_id'>,
): { to: string; label: string } | null {
  if (item.entity === 'job')
    return { to: `/orders/${item.entity_id}`, label: `Open order ${item.entity_id}` };
  if (item.entity === 'customer')
    return { to: `/customers/${item.entity_id}`, label: `Open customer ${item.entity_id}` };
  return null;
}

/** A stored value as text: empty, yes/no, numbers and text as they are, anything nested as JSON. */
export function formatAuditValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '(empty)';
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  if (typeof value === 'string' || typeof value === 'number') return String(value);
  return JSON.stringify(value);
}
