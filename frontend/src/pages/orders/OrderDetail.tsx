import { useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  useCancelOrder,
  useDeleteOrder,
  useMarkCompleted,
  useOrder,
  useOrderHistory,
  useStartOrder,
} from '../../api/hooks/orders';
import { useReference } from '../../api/hooks/reference';
import { ApiError } from '../../api/client';
import type { AuditItem, JobDetail, PaymentOut } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Badge } from '../../components/Badge';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { PrintButton } from '../../components/PrintButton';
import { Spinner } from '../../components/Spinner';
import { useToast } from '../../components/Toast';
import { formatDate, formatDateTime, formatKg, formatRupees } from '../../lib/format';
import NotFound from '../NotFound';
import { PaymentDialog } from '../payments/PaymentDialog';
import { PaymentsTable } from '../payments/PaymentsTable';
import { VoidPaymentDialog } from '../payments/VoidPaymentDialog';
import { AdjustBillDialog } from './AdjustBillDialog';
import { CompleteOrderDialog } from './CompleteOrderDialog';
import { advanceRoomPaise, isBilled, isOpenOrder, LIFECYCLE_LABEL, statusChip } from './lifecycle';
import { MaterialCard } from './MaterialCard';
import { OrderProgress } from './OrderProgress';

const ACTION_LABEL: Record<string, string> = {
  create: 'Created',
  update: 'Edited',
  delete: 'Deleted',
  status: 'Status changed',
  detach: 'Moved to credit',
};

function value(v: unknown): string {
  if (v === null || v === undefined || v === '') return '-';
  return typeof v === 'object' ? JSON.stringify(v) : String(v);
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  );
}

export default function OrderDetail() {
  const params = useParams();
  const orderId = /^\d+$/.test(params.id ?? '') ? Number(params.id) : 0;
  if (orderId < 1) return <NotFound />;
  return <OrderView orderId={orderId} />;
}

function OrderView({ orderId }: { orderId: number }) {
  const { isOwner } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const order = useOrder(orderId);
  const reference = useReference();
  const history = useOrderHistory(orderId, isOwner);
  const remove = useDeleteOrder(orderId);
  const start = useStartOrder(orderId);
  const cancel = useCancelOrder(orderId);
  const markDone = useMarkCompleted(orderId);
  const [completing, setCompleting] = useState(false);
  const [adjusting, setAdjusting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [paying, setPaying] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [voiding, setVoiding] = useState<PaymentOut | null>(null);

  if (order.isPending) return <Spinner label="Loading order" />;
  if (order.isError) {
    if (order.error instanceof ApiError && order.error.status === 404) {
      return (
        <EmptyState
          title="Order not found"
          action={
            <Link to="/orders" className="btn">
              Back to orders
            </Link>
          }
        >
          It may have been deleted.
        </EmptyState>
      );
    }
    return (
      <ErrorState
        error={order.error}
        title="Could not load this order"
        onRetry={() => void order.refetch()}
      />
    );
  }

  const job: JobDetail = order.data;
  const extra = job.kind === 'extra_cutting';
  const billed = isBilled(job);
  const adjustment = job.bill_adjustment_rupees ?? 0;
  const open = isOpenOrder(job);
  const chip = statusChip(job);
  const business = reference.data?.business;
  const modeName =
    job.payment_mode_id == null
      ? '-'
      : (reference.data?.payment_modes.find((m) => m.id === job.payment_mode_id)?.name ??
        `Mode #${job.payment_mode_id}`);

  return (
    <>
      <div className="print-only slip-head">
        {business?.name ? <strong>{business.name}</strong> : null}
        {business?.address ? <div>{business.address}</div> : null}
        {business?.phone ? <div>{business.phone}</div> : null}
        <div>Order slip</div>
      </div>

      <PageHeader
        title={`Order #${job.order_no}`}
        subtitle={
          <>
            <bdi>{job.customer}</bdi> · {formatDate(job.order_date)}
          </>
        }
        actions={
          <>
            {job.lifecycle === 'pending' ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={start.isPending}
                onClick={() =>
                  start.mutate(undefined, {
                    onSuccess: () => toast.success(`Order #${job.order_no} started`),
                    onError: (e) => toast.error(errorMessage(e)),
                  })
                }
              >
                Start work
              </button>
            ) : null}
            {job.lifecycle === 'in_progress' ? (
              <button type="button" className="btn btn-primary" onClick={() => setCompleting(true)}>
                Complete and bill
              </button>
            ) : null}
            {billed ? (
              <Link to={`/orders/${job.id}/edit`} className="btn">
                Edit
              </Link>
            ) : null}
            {job.lifecycle !== 'cancelled' ? (
              <button type="button" className="btn btn-primary" onClick={() => setPaying(true)}>
                {open ? 'Add advance' : 'Add payment'}
              </button>
            ) : null}
            {isOwner && job.lifecycle === 'legacy' ? (
              <button
                type="button"
                className="btn"
                disabled={markDone.isPending}
                title="Nothing about the bill or payments changes; only the status"
                onClick={() =>
                  markDone.mutate(undefined, {
                    onSuccess: () => toast.success(`Order #${job.order_no} marked completed`),
                    onError: (e) => toast.error(errorMessage(e)),
                  })
                }
              >
                Mark completed
              </button>
            ) : null}
            {isOwner && open ? (
              <button type="button" className="btn" onClick={() => setCancelling(true)}>
                Cancel order
              </button>
            ) : null}
            <PrintButton label="Print order slip" />
            {isOwner ? (
              <button type="button" className="btn btn-danger" onClick={() => setDeleting(true)}>
                Delete
              </button>
            ) : null}
          </>
        }
      />

      <div className="stack">
        <section className="card" aria-label="Order">
          <h2>Order</h2>
          <dl className="details">
            <Row label="Status">
              <Badge tone={chip.tone}>{chip.text}</Badge>
              {isOwner && job.rates_source === 'default' ? (
                <span className="no-print">
                  {' '}
                  <Badge tone="warn">DEFAULT RATES</Badge>
                </span>
              ) : null}
            </Row>
            <Row label="Progress">
              {LIFECYCLE_LABEL[job.lifecycle]}
              {job.lifecycle === 'legacy' ? (
                <div className="hint">
                  Recorded before progress was tracked: when, or whether, the work was finished is not known.
                </div>
              ) : null}
              {job.lifecycle === 'cancelled' && job.cancel_reason ? (
                <div className="hint">Cancelled: {job.cancel_reason}</div>
              ) : null}
            </Row>
            <Row label="Customer">{job.customer}</Row>
            <Row label="Order date">{formatDate(job.order_date)}</Row>
            <Row label="Kind">{extra ? 'Extra cutting' : 'Cut order'}</Row>
            {!extra ? (
              <>
                <Row label="Size">
                  H {job.height_in} × W {job.width_in} in
                </Row>
                <Row label="Thickness">{job.thickness_mm} mm</Row>
                <Row label="Pieces">{job.pieces}</Row>
                <Row label={billed ? 'Measured weight' : 'Finished weight'}>
                  {job.weight_kg != null ? formatKg(job.weight_kg) : 'Entered when the order is completed'}
                </Row>
                <Row label="Price per kg">
                  {job.price_per_kg != null ? formatRupees(job.price_per_kg) : '-'}
                </Row>
              </>
            ) : null}
            <Row label="Payment mode">{modeName}</Row>
            <Row label="Notes">{job.notes || '-'}</Row>
            {job.estimate_id != null ? (
              <Row label="From estimate">
                <Link to={`/estimates/${job.estimate_id}`}>#{job.estimate_id}</Link>
              </Row>
            ) : null}
            <Row label="Entered">{formatDateTime(job.created_at)}</Row>
          </dl>
        </section>

        <section className="card" aria-label="Calculation">
          <h2>{extra ? 'Amount' : 'Calculation'}</h2>
          {!billed ? (
            <dl className="details">
              <Row label="Expected from the estimate">
                {job.expected_amount_rupees != null ? <Money rupees={job.expected_amount_rupees} /> : '-'}
              </Row>
              <Row label="Advance held">
                <Money paise={job.paid_paise} />
              </Row>
              <Row label="Bill">
                {job.lifecycle === 'cancelled'
                  ? 'None - the order was cancelled'
                  : 'Not billed yet: set when the order is completed'}
              </Row>
            </dl>
          ) : null}
          {billed ? (
            <dl className="details">
              {!extra ? (
                <>
                  <Row label="Sheet weight">
                    {job.sheet_weight_kg != null ? formatKg(job.sheet_weight_kg) : '-'}
                  </Row>
                  <Row label="Waste">
                    {job.waste_kg != null ? formatKg(job.waste_kg) : '-'}
                    {job.negative_waste ? (
                      <>
                        {' '}
                        <Badge tone="warn">CHECK WEIGHT</Badge>
                        <div className="hint">
                          The measured weight is more than the sheet weight - check the size and weight.
                        </div>
                      </>
                    ) : null}
                  </Row>
                </>
              ) : null}
              {adjustment !== 0 ? (
                <>
                  <Row label="Bill from weight and price">
                    <Money rupees={job.amount_rupees - adjustment} />
                  </Row>
                  <Row label={adjustment < 0 ? 'Discount' : 'Extra charge'}>
                    <Money rupees={Math.abs(adjustment)} />
                    {job.bill_note ? <div className="hint">{job.bill_note}</div> : null}
                  </Row>
                </>
              ) : null}
              <Row label={adjustment !== 0 ? 'Final bill' : 'Amount (rounded to whole rupees)'}>
                <Money rupees={job.amount_rupees} />
              </Row>
              <Row label="Paid">
                <Money paise={job.paid_paise} />
              </Row>
              <Row label="Due">
                <Money paise={job.due_paise} />
              </Row>
            </dl>
          ) : null}
          {isOwner && !extra && job.lifecycle === 'completed' ? (
            <div className="no-print">
              <button type="button" className="btn" onClick={() => setAdjusting(true)}>
                {adjustment !== 0 ? 'Change the discount or extra charge' : 'Give a discount or add an extra charge'}
              </button>
            </div>
          ) : null}
          {isOwner && billed ? (
            <div className="no-print owner-block" aria-label="Cost and margin (owner only)">
              <h3>Cost and margin (owner only)</h3>
              <dl className="details">
                {!extra ? (
                  <>
                    <Row label="Density">{job.density ?? '-'}</Row>
                    <Row label="Sheet cost per kg">
                      {job.sheet_cost_per_kg != null ? formatRupees(job.sheet_cost_per_kg) : '-'}
                    </Row>
                    <Row label="Scrap price per kg">
                      {job.scrap_per_kg != null ? formatRupees(job.scrap_per_kg) : '-'}
                    </Row>
                    <Row label="Sheet cost">
                      {job.sheet_cost != null ? formatRupees(job.sheet_cost) : '-'}
                    </Row>
                  </>
                ) : null}
                <Row label="Margin">
                  <Money rupees={job.margin} />
                </Row>
                {!extra ? (
                  <>
                    <Row label="Unsold scrap value (estimate)">
                      <Money rupees={job.est_scrap_value} />
                    </Row>
                    <Row label="Profit including unsold scrap (margin + estimated scrap)">
                      <Money rupees={job.excel_profit} />
                    </Row>
                    <Row label="Rates">
                      {job.rates_source === 'default' ? (
                        <Badge tone="warn">DEFAULT RATES</Badge>
                      ) : (
                        'Entered by the owner'
                      )}
                    </Row>
                  </>
                ) : null}
              </dl>
              {!extra && job.rates_source === 'default' ? (
                <p className="hint">
                  Priced with the Settings default rates. Edit the order and confirm the real rates to clear
                  this flag.
                </p>
              ) : null}
            </div>
          ) : null}
        </section>

        <section aria-label="Payments">
          <h2 className="section-title">Payments</h2>
          <PaymentsTable
            caption="Payments"
            payments={job.payments}
            emptyMessage="No payments recorded for this order yet"
            onVoid={isOwner ? setVoiding : undefined}
          />
        </section>

        {job.lifecycle !== 'legacy' && job.kind === 'cut' ? (
          <MaterialCard jobId={job.id} lifecycle={job.lifecycle} finishedKg={job.final_weight_kg ?? null} />
        ) : null}

        <section className="card no-print" aria-label="Progress">
          <h2>Progress</h2>
          <OrderProgress orderId={job.id} />
        </section>

        {isOwner ? (
          <section className="card no-print" aria-label="History">
            <h2>History</h2>
            {history.isPending ? (
              <Spinner label="Loading history" />
            ) : history.isError ? (
              <ErrorState
                error={history.error}
                title="Could not load history"
                onRetry={() => void history.refetch()}
              />
            ) : history.data.items.length === 0 ? (
              <p className="muted">No history recorded.</p>
            ) : (
              <ol className="timeline">
                {history.data.items.map((h) => (
                  <HistoryEntry key={h.id} item={h} />
                ))}
              </ol>
            )}
          </section>
        ) : null}
      </div>

      <PaymentDialog
        open={paying}
        customer={{ id: job.customer_id, name: job.customer }}
        job={{
          id: job.id,
          order_no: job.order_no,
          due_paise: open ? advanceRoomPaise(job) : job.due_paise,
          advance: open,
          payment_mode_id: job.payment_mode_id,
        }}
        onClose={() => setPaying(false)}
      />

      <ConfirmDialog
        open={deleting}
        danger
        title={`Delete order #${job.order_no}`}
        confirmLabel="Delete order"
        reasonLabel="Reason for deleting"
        busy={remove.isPending}
        onCancel={() => setDeleting(false)}
        onConfirm={(reason) =>
          remove.mutate(reason, {
            onSuccess: () => {
              toast.success(`Order #${job.order_no} deleted`);
              navigate('/orders');
            },
            onError: (e) => toast.error(errorMessage(e)),
          })
        }
      >
        {job.paid_paise > 0 ? (
          <p>
            This order has <strong>{formatRupees(job.paid_paise, 'paise')}</strong> in payments. They are not
            deleted: they stay as credit for {job.customer} (
            <strong>{formatRupees(job.paid_paise, 'paise')}</strong>
            ), so cash totals do not change. Credit is not applied to other orders automatically.
          </p>
        ) : (
          <p>This order has no payments, so no customer credit is created.</p>
        )}
      </ConfirmDialog>

      <VoidPaymentDialog payment={voiding} onClose={() => setVoiding(null)} />

      <CompleteOrderDialog job={completing ? job : null} onClose={() => setCompleting(false)} />
      <AdjustBillDialog job={adjusting ? job : null} onClose={() => setAdjusting(false)} />

      <ConfirmDialog
        open={cancelling}
        danger
        title={`Cancel order #${job.order_no}`}
        confirmLabel="Cancel order"
        reasonLabel="Reason for cancelling"
        busy={cancel.isPending}
        onCancel={() => setCancelling(false)}
        onConfirm={(reason) =>
          cancel.mutate(
            { reason },
            {
              onSuccess: () => {
                toast.success(`Order #${job.order_no} cancelled`);
                setCancelling(false);
              },
              onError: (e) => toast.error(errorMessage(e)),
            },
          )
        }
      >
        {job.paid_paise > 0 ? (
          <p>
            The advance of <strong>{formatRupees(job.paid_paise, 'paise')}</strong> is not lost and is not
            income: it becomes customer credit for {job.customer}. You can then refund it, apply it to another
            order, or - only as your own decision, with a reason - keep it.
          </p>
        ) : (
          <p>No advance was received, so no customer credit is created.</p>
        )}
      </ConfirmDialog>
    </>
  );
}

function HistoryEntry({ item }: { item: AuditItem }) {
  return (
    <li>
      <details>
        <summary>
          <strong>{ACTION_LABEL[item.action] ?? item.action}</strong> by {item.user ?? 'system'} ·{' '}
          <span className="muted">{formatDateTime(item.at)}</span>
        </summary>
        {item.changes.length === 0 ? (
          <p className="muted">No field changes.</p>
        ) : (
          <ul className="changes">
            {item.changes.map((c) => (
              <li key={c.field}>
                <span className="muted">{c.field}:</span>{' '}
                {item.before === null ? value(c.after) : `${value(c.before)} → ${value(c.after)}`}
              </li>
            ))}
          </ul>
        )}
      </details>
    </li>
  );
}
