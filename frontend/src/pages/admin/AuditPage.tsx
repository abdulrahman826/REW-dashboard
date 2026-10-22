import { Fragment, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useAudit, useUsers } from '../../api/hooks/admin';
import type { AuditItem } from '../../api/types';
import { Badge } from '../../components/Badge';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { Pagination } from '../../components/Pagination';
import { Select } from '../../components/Select';
import { formatDateTime } from '../../lib/format';
import {
  ACTIONS,
  ENTITIES,
  ENTITY_LABELS,
  auditLink,
  formatAuditValue,
  hasFilters,
  parseAuditSearch,
  toApiQuery,
  toSearchParams,
  type AuditState,
} from './auditModel';

export default function AuditPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseAuditSearch(searchParams);
  const update = (patch: Partial<AuditState>) =>
    setSearchParams(toSearchParams({ ...state, offset: 0, ...patch }));
  const list = useAudit(toApiQuery(state));
  const users = useUsers();
  const [open, setOpen] = useState<Set<number>>(new Set());

  const rows = list.data?.items ?? [];
  const total = list.data?.total ?? 0;
  const firstLoad = list.isPending;
  const filtered = hasFilters(state);
  const clear = () => update({ entity: '', userId: '', action: '', from: '', to: '' });
  const toggle = (id: number) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <>
      <PageHeader
        title="Audit log"
        subtitle="Every change, newest first. Times are in this computer's local time."
      />
      <div className="stack">
        <section className="card filters" aria-label="Filters">
          <div className="filter-grid">
            <div className="field">
              <label htmlFor="audit-entity">What</label>
              <Select
                id="audit-entity"
                value={state.entity}
                onChange={(entity) => update({ entity })}
                placeholder="Everything"
                options={ENTITIES.map((e) => ({ value: e, label: ENTITY_LABELS[e] ?? e }))}
              />
            </div>
            <div className="field">
              <label htmlFor="audit-user">Who</label>
              <Select
                id="audit-user"
                value={state.userId}
                onChange={(userId) => update({ userId })}
                placeholder="Everyone"
                options={(users.data ?? []).map((u) => ({ value: String(u.id), label: u.username }))}
              />
            </div>
            <div className="field">
              <label htmlFor="audit-action">Action</label>
              <Select
                id="audit-action"
                value={state.action}
                onChange={(action) => update({ action })}
                placeholder="Any action"
                options={ACTIONS.map((a) => ({ value: a, label: a }))}
              />
            </div>
            <div className="field">
              <label htmlFor="audit-from">From date</label>
              <input
                id="audit-from"
                className="control"
                type="date"
                value={state.from}
                max={state.to || undefined}
                onChange={(e) => update({ from: e.target.value })}
              />
            </div>
            <div className="field">
              <label htmlFor="audit-to">To date</label>
              <input
                id="audit-to"
                className="control"
                type="date"
                value={state.to}
                min={state.from || undefined}
                onChange={(e) => update({ to: e.target.value })}
              />
            </div>
          </div>
          {filtered ? (
            <div className="row">
              <button type="button" className="btn btn-quiet" onClick={clear}>
                Clear filters
              </button>
            </div>
          ) : null}
        </section>

        <div aria-busy={list.isFetching}>
          {list.isError && !list.data ? (
            <ErrorState
              error={list.error}
              title="Could not load the audit log"
              onRetry={() => void list.refetch()}
            />
          ) : !firstLoad && total === 0 ? (
            <EmptyState title={filtered ? 'Nothing matches these filters' : 'Nothing recorded yet'}>
              {filtered
                ? 'Try a wider date range or clear the filters.'
                : 'Changes appear here as they are made.'}
            </EmptyState>
          ) : (
            <>
              <div className="table-scroll" role="region" aria-label="Audit log" tabIndex={0}>
                <table className="table" aria-busy={firstLoad ? true : undefined}>
                  <caption className="sr-only">Audit log</caption>
                  <thead>
                    <tr>
                      <th scope="col">When</th>
                      <th scope="col">Who</th>
                      <th scope="col">What</th>
                      <th scope="col">Action</th>
                      <th scope="col">
                        <span className="sr-only">Details</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {firstLoad
                      ? Array.from({ length: 5 }, (_, i) => (
                          <tr key={i} aria-hidden="true">
                            {Array.from({ length: 5 }, (_, j) => (
                              <td key={j}>
                                <span className="skeleton" />
                              </td>
                            ))}
                          </tr>
                        ))
                      : rows.map((item) => (
                          <AuditRow
                            key={item.id}
                            item={item}
                            expanded={open.has(item.id)}
                            onToggle={toggle}
                          />
                        ))}
                  </tbody>
                </table>
              </div>
              {list.isError ? (
                <div className="banner banner-danger" role="alert">
                  <span>Could not refresh the list: {list.error.message}</span>
                  <button type="button" className="btn" onClick={() => void list.refetch()}>
                    Retry
                  </button>
                </div>
              ) : null}
              {!firstLoad ? (
                <Pagination
                  total={total}
                  limit={state.limit}
                  offset={state.offset}
                  onChange={(offset) => setSearchParams(toSearchParams({ ...state, offset }))}
                  onLimitChange={(limit) => update({ limit: limit === 50 || limit === 100 ? limit : 25 })}
                />
              ) : null}
            </>
          )}
        </div>
      </div>
    </>
  );
}

function AuditRow({
  item,
  expanded,
  onToggle,
}: {
  item: AuditItem;
  expanded: boolean;
  onToggle: (id: number) => void;
}) {
  const link = auditLink(item);
  const label = ENTITY_LABELS[item.entity] ?? item.entity;
  const detailId = `audit-detail-${item.id}`;
  return (
    <Fragment>
      <tr>
        <td>
          <span className="nowrap">{formatDateTime(item.at)}</span>
        </td>
        <td>{item.user ?? '-'}</td>
        <td>
          {link ? (
            <Link to={link.to} aria-label={link.label}>
              {label} #{item.entity_id}
            </Link>
          ) : item.entity_id > 0 ? (
            `${label} #${item.entity_id}`
          ) : (
            label
          )}
        </td>
        <td>
          <Badge tone="neutral">{item.action.toUpperCase()}</Badge>
        </td>
        <td>
          <button
            type="button"
            className="btn"
            aria-expanded={expanded}
            aria-controls={detailId}
            aria-label={`${expanded ? 'Hide' : 'Show'} details of ${label} ${item.action} at ${formatDateTime(item.at)}`}
            onClick={() => onToggle(item.id)}
          >
            {expanded ? 'Hide' : 'Details'}
          </button>
        </td>
      </tr>
      {expanded ? (
        <tr id={detailId} className="audit-detail">
          <td colSpan={5}>
            <ChangeTable item={item} />
          </td>
        </tr>
      ) : null}
    </Fragment>
  );
}

/** Field by field: what it was, what it became. A new record has no "before", a deleted one no "after". */
export function ChangeTable({ item }: { item: AuditItem }) {
  if (item.changes.length === 0) {
    return <p className="muted">No field values were recorded for this action.</p>;
  }
  const created = item.before === null;
  const removed = item.after === null;
  return (
    <table className="diff-table" aria-label="Changes">
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col">Before</th>
          <th scope="col">After</th>
        </tr>
      </thead>
      <tbody>
        {item.changes.map((c) => (
          <tr key={c.field}>
            <th scope="row">{c.field}</th>
            <td className={created ? undefined : 'diff-before'}>
              {created ? '-' : formatAuditValue(c.before)}
            </td>
            <td className={removed ? undefined : 'diff-after'}>
              {removed ? '(removed)' : formatAuditValue(c.after)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
