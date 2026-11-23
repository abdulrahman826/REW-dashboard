import { useState } from 'react';
import { useCreditMoves, useVoidCreditMove } from '../../api/hooks/customers';
import type { ForfeitureOut, RefundOut } from '../../api/types';
import { Badge } from '../../components/Badge';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { errorMessage, ErrorState } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { Spinner } from '../../components/Spinner';
import { useToast } from '../../components/Toast';
import { formatDate } from '../../lib/format';

type Row =
  { kind: 'refund'; on: string; item: RefundOut } | { kind: 'forfeiture'; on: string; item: ForfeitureOut };

/** Owner only: the refunds paid out and the credit the owner decided to keep, newest first. Either can be voided. */
export function CreditMoves({ customerId }: { customerId: number }) {
  const toast = useToast();
  const moves = useCreditMoves(customerId, true);
  const [voiding, setVoiding] = useState<Row | null>(null);
  const voidRefund = useVoidCreditMove('refund');
  const voidForfeiture = useVoidCreditMove('forfeiture');
  const busy = voidRefund.isPending || voidForfeiture.isPending;

  if (moves.isPending) return <Spinner label="Loading refunds" />;
  if (moves.isError)
    return (
      <ErrorState error={moves.error} title="Could not load refunds" onRetry={() => void moves.refetch()} />
    );

  const rows: Row[] = [
    ...moves.data.refunds.map((item): Row => ({ kind: 'refund', on: item.refunded_on, item })),
    ...moves.data.forfeitures.map((item): Row => ({ kind: 'forfeiture', on: item.decided_on, item })),
  ].sort((a, b) => (a.on < b.on ? 1 : a.on > b.on ? -1 : b.item.id - a.item.id));
  if (rows.length === 0) return null;

  const confirm = (reason: string) => {
    if (!voiding) return;
    const mutation = voiding.kind === 'refund' ? voidRefund : voidForfeiture;
    mutation.mutate(
      { id: voiding.item.id, reason },
      {
        onSuccess: () => {
          toast.success(voiding.kind === 'refund' ? 'Refund voided' : 'Kept credit voided');
          setVoiding(null);
        },
        onError: (e) => toast.error(errorMessage(e)),
      },
    );
  };

  return (
    <section className="spaced" aria-label="Refunds and kept credit">
      <h2 className="section-title">Refunds and kept credit</h2>
      <div className="table-scroll">
        <table className="table" aria-label="Refunds and kept credit">
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">What</th>
              <th scope="col" className="num">
                Amount
              </th>
              <th scope="col">Reason</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.kind}-${r.item.id}`}>
                <td>{formatDate(r.on)}</td>
                <td>
                  {r.kind === 'refund'
                    ? `Refund${r.item.mode ? ` (${r.item.mode}${r.item.reference ? `, ${r.item.reference}` : ''})` : ''}`
                    : 'Kept as income'}
                </td>
                <td className="num">
                  <Money paise={r.item.amount_paise} />
                </td>
                <td>{r.item.reason}</td>
                <td>
                  {r.item.voided ? (
                    <span>
                      <Badge tone="danger">VOIDED</Badge>
                      {r.item.void_reason ? <span className="muted"> {r.item.void_reason}</span> : null}
                    </span>
                  ) : (
                    <Badge tone="ok">RECORDED</Badge>
                  )}
                </td>
                <td>
                  {r.item.voided ? null : (
                    <button type="button" className="btn btn-quiet" onClick={() => setVoiding(r)}>
                      Void
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ConfirmDialog
        open={voiding !== null}
        danger
        title={voiding?.kind === 'refund' ? 'Void this refund' : 'Void this kept credit'}
        confirmLabel="Void"
        reasonLabel="Reason for voiding"
        busy={busy}
        onCancel={() => setVoiding(null)}
        onConfirm={confirm}
      >
        <p>
          The row stays in the history, marked voided.{' '}
          {voiding?.kind === 'refund'
            ? 'The money counts as credit again.'
            : 'The money is no longer income and counts as credit again.'}
        </p>
      </ConfirmDialog>
    </section>
  );
}
