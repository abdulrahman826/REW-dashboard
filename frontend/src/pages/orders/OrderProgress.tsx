import { useOrderEvents } from '../../api/hooks/orders';
import type { JobEvent } from '../../api/types';
import { ErrorState } from '../../components/ErrorState';
import { Spinner } from '../../components/Spinner';
import { formatDateTime, formatRupees } from '../../lib/format';
import { LIFECYCLE_LABEL } from './lifecycle';

const num = (v: unknown): number | null => (typeof v === 'number' ? v : null);

/** One plain sentence per event; the detail rows never contain cost or margin. */
export function describeEvent(e: JobEvent): string {
  const d = e.details ?? {};
  switch (e.kind) {
    case 'confirmed':
      return 'Order confirmed from the estimate';
    case 'cancelled':
      return `Order cancelled${typeof d.reason === 'string' ? `: ${d.reason}` : ''}`;
    case 'spec_change':
      return 'Specification changed (size, thickness, pieces or price)';
    case 'bill_changed': {
      const [a, b] = [num(d.before_amount_paise), num(d.after_amount_paise)];
      return a != null && b != null
        ? `Bill changed from ${formatRupees(a, 'paise')} to ${formatRupees(b, 'paise')}`
        : 'Bill changed';
    }
    case 'status': {
      const to = e.to_status ? LIFECYCLE_LABEL[e.to_status] : '';
      const amount = num(d.amount_paise);
      return to === LIFECYCLE_LABEL.completed && amount != null
        ? `Completed - final bill ${formatRupees(amount, 'paise')}`
        : `Moved to ${to.toLowerCase()}`;
    }
    default:
      return 'Note';
  }
}

export function OrderProgress({ orderId }: { orderId: number }) {
  const events = useOrderEvents(orderId);
  if (events.isPending) return <Spinner label="Loading progress" />;
  if (events.isError)
    return (
      <ErrorState
        error={events.error}
        title="Could not load progress"
        onRetry={() => void events.refetch()}
      />
    );
  if (events.data.items.length === 0)
    return <p className="muted">This order was recorded before progress was tracked.</p>;
  return (
    <ol className="timeline">
      {events.data.items.map((e) => (
        <li key={e.id}>
          {describeEvent(e)} ·{' '}
          <span className="muted">
            {e.user ?? 'system'}, {formatDateTime(e.at)}
          </span>
        </li>
      ))}
    </ol>
  );
}
