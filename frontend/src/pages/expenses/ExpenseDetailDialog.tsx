import { useState } from 'react';
import { useExpense, useLedger } from '../../api/hooks/ledgers';
import type { ExpenseOut } from '../../api/ledgerTypes';
import { useAuth } from '../../auth/AuthContext';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { Modal } from '../../components/Modal';
import { MoneyDialog } from '../../components/MoneyDialog';
import { Money } from '../../components/Money';
import { Spinner } from '../../components/Spinner';
import { useToast } from '../../components/Toast';
import { formatDate, formatDateTime } from '../../lib/format';
import { StatusBadge, Struck, VoidDialog, useVoidTarget } from '../ledgerUi';
import { ExpenseAttachments } from './ExpenseAttachments';
import { ExpenseFormDialog } from './ExpenseFormDialog';

const FIELD_LABELS: Record<string, string> = {
  expense_date: 'Date',
  category_id: 'Category',
  description: 'Description',
  amount_paise: 'Amount (paise)',
  vendor: 'Vendor',
  supplier_id: 'Supplier',
  due_date: 'Due date',
  job_id: 'Order',
};

/** One expense with its payments. The owner also sees the edit history and may void; a worker sees entry fields only. */
export function ExpenseDetailDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { isOwner } = useAuth();
  const query = useExpense(id);
  const ledger = useLedger();
  const toast = useToast();
  const [editing, setEditing] = useState<ExpenseOut | null>(null);
  const [paying, setPaying] = useState(false);
  const [voidTarget, setVoidTarget] = useVoidTarget();
  const e = query.data;

  if (editing) return <ExpenseFormDialog expense={editing} onClose={() => setEditing(null)} />;
  const owing = e ? e.amount_paise - e.paid_paise : 0;
  return (
    <>
      <Modal
        open
        title={`Expense #${id}`}
        onClose={onClose}
        footer={
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
        }
      >
        {query.isPending ? <Spinner /> : null}
        {query.isError ? (
          <ErrorState
            error={query.error}
            title="Could not load the expense"
            onRetry={() => void query.refetch()}
          />
        ) : null}
        {e ? (
          <div className="stack">
            <dl className="kv">
              <dt>Date</dt>
              <dd>{formatDate(e.expense_date)}</dd>
              <dt>Category</dt>
              <dd>{e.category}</dd>
              <dt>Description</dt>
              <dd>{e.description}</dd>
              <dt>Amount</dt>
              <dd>
                <Money paise={e.amount_paise} /> <StatusBadge status={e.status} />
              </dd>
              {e.vendor ? (
                <>
                  <dt>Vendor</dt>
                  <dd>{e.vendor}</dd>
                </>
              ) : null}
              {e.due_date ? (
                <>
                  <dt>Due</dt>
                  <dd>{formatDate(e.due_date)}</dd>
                </>
              ) : null}
              {e.order_no ? (
                <>
                  <dt>Order</dt>
                  <dd>#{e.order_no}</dd>
                </>
              ) : null}
              <dt>Added by</dt>
              <dd>
                {e.created_by} {e.created_at ? `on ${formatDateTime(e.created_at)}` : ''}
              </dd>
              {e.updated_by ? (
                <>
                  <dt>Last edited by</dt>
                  <dd>
                    {e.updated_by} {e.updated_at ? `on ${formatDateTime(e.updated_at)}` : ''}
                  </dd>
                </>
              ) : null}
              {e.voided ? (
                <>
                  <dt>Voided</dt>
                  <dd>{e.void_reason}</dd>
                </>
              ) : null}
            </dl>

            {e.voided && isOwner ? (
              <div className="row">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={ledger.isPending}
                  onClick={() =>
                    ledger.mutate(
                      { path: `/expenses/${e.id}/restore` },
                      {
                        onSuccess: () => toast.success('Expense restored'),
                        onError: (err) => toast.error(errorMessage(err)),
                      },
                    )
                  }
                >
                  Restore expense
                </button>
                <span className="muted">Voided by mistake? Restoring makes it count again.</span>
              </div>
            ) : null}

            {!e.voided ? (
              <div className="row">
                <button type="button" className="btn" onClick={() => setEditing(e)}>
                  Edit
                </button>
                {owing > 0 ? (
                  <button type="button" className="btn btn-primary" onClick={() => setPaying(true)}>
                    Add payment
                  </button>
                ) : null}
                {isOwner ? (
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() =>
                      setVoidTarget({ path: `/expenses/${e.id}/void`, question: <>Void expense #{e.id}?</> })
                    }
                  >
                    Void expense
                  </button>
                ) : null}
              </div>
            ) : null}

            <section aria-label="Payments">
              <h3 className="section-title">Payments</h3>
              {e.payments.length === 0 ? (
                <p className="muted">Nothing paid yet.</p>
              ) : (
                <ul className="plain">
                  {e.payments.map((p) => (
                    <li key={p.id}>
                      <Struck voided={p.voided}>
                        {formatDate(p.date ?? '')} - <Money paise={p.amount_paise} />{' '}
                        {p.mode ? `(${p.mode})` : ''} {p.reference ?? ''}
                      </Struck>{' '}
                      {isOwner && !p.voided && !e.voided ? (
                        <button
                          type="button"
                          className="btn btn-quiet"
                          onClick={() =>
                            setVoidTarget({
                              path: `/expense-payments/${p.id}/void`,
                              question: <>Void this payment?</>,
                            })
                          }
                        >
                          Void
                        </button>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <ExpenseAttachments expenseId={e.id} locked={e.voided} />

            {isOwner && e.revisions ? (
              <section aria-label="History">
                <h3 className="section-title">History</h3>
                <ol className="plain">
                  {e.revisions.map((r) => (
                    <li key={r.revision_no}>
                      <strong>{r.revision_no === 0 ? 'Entered' : `Edit ${r.revision_no}`}</strong> by{' '}
                      {r.edited_by}
                      {r.edited_at ? ` on ${formatDateTime(r.edited_at)}` : ''}
                      {r.reason ? ` - ${r.reason}` : ''}
                      {r.before ? (
                        <ul>
                          {Object.keys(r.after)
                            .filter((k) => r.before?.[k] !== r.after[k])
                            .map((k) => (
                              <li key={k}>
                                {FIELD_LABELS[k] ?? k}: {String(r.before?.[k] ?? '-')} {'->'}{' '}
                                {String(r.after[k] ?? '-')}
                              </li>
                            ))}
                        </ul>
                      ) : null}
                    </li>
                  ))}
                </ol>
              </section>
            ) : null}
          </div>
        ) : null}
      </Modal>
      {paying && e ? (
        <MoneyDialog
          title={`Pay expense #${e.id}`}
          path={`/expenses/${e.id}/payments`}
          dateKey="paid_on"
          dateLabel="Paid on"
          amountLabel="Amount paid (rupees)"
          maxPaise={owing}
          defaultAmount={String(owing / 100)}
          submitLabel="Record payment"
          successMessage="Payment recorded"
          onClose={() => setPaying(false)}
        />
      ) : null}
      <VoidDialog target={voidTarget} onClose={() => setVoidTarget(null)} />
    </>
  );
}
