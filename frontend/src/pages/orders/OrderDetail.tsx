import { useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useDeleteOrder, useOrder, useOrderHistory } from '../../api/hooks/orders';
import { useVoidPayment } from '../../api/hooks/payments';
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
import { Table, type Column } from '../../components/Table';
import { useToast } from '../../components/Toast';
import { formatDate, formatDateTime, formatKg, formatRupees } from '../../lib/format';
import NotFound from '../NotFound';
import { PaymentDialog } from '../payments/PaymentDialog';

const ACTION_LABEL: Record<string, string> = { create: 'Created', update: 'Edited', delete: 'Deleted' };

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
  const voidPayment = useVoidPayment();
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
  const business = reference.data?.business;
  const modeName =
    job.payment_mode_id == null
      ? '-'
      : (reference.data?.payment_modes.find((m) => m.id === job.payment_mode_id)?.name ??
        `Mode #${job.payment_mode_id}`);

  const paymentColumns: Column<PaymentOut>[] = [
    {
      key: 'date',
      header: 'Date',
      render: (p) => <span className={`nowrap${p.voided ? ' struck' : ''}`}>{formatDate(p.paid_on)}</span>,
    },
    {
      key: 'amount',
      header: 'Amount',
      numeric: true,
      render: (p) => (
        <span className={p.voided ? 'struck' : undefined}>
          <Money paise={p.amount_paise} />
        </span>
      ),
    },
    {
      key: 'mode',
      header: 'Mode',
      render: (p) => <span className={p.voided ? 'struck' : undefined}>{p.mode ?? '-'}</span>,
    },
    {
      key: 'note',
      header: 'Note',
      render: (p) => <span className={p.voided ? 'struck' : undefined}>{p.note ?? ''}</span>,
    },
    { key: 'by', header: 'Recorded by', render: (p) => p.created_by ?? '-' },
    {
      key: 'status',
      header: 'Status',
      render: (p) =>
        p.voided ? (
          <span>
            <Badge tone="danger">VOIDED</Badge>
            {p.void_reason ? <span className="muted"> {p.void_reason}</span> : null}
          </span>
        ) : (
          <Badge tone="ok">RECORDED</Badge>
        ),
    },
    ...(isOwner
      ? [
          {
            key: 'void',
            header: <span className="sr-only">Actions</span>,
            render: (p: PaymentOut) =>
              p.voided ? null : (
                <button type="button" className="btn btn-quiet no-print" onClick={() => setVoiding(p)}>
                  Void
                </button>
              ),
          },
        ]
      : []),
  ];

  return (
    <>
      <div className="print-only slip-head">
        <strong>{business?.name || 'RINAAZ'}</strong>
        {business?.address ? <div>{business.address}</div> : null}
        {business?.phone ? <div>{business.phone}</div> : null}
        <div>Order slip</div>
      </div>

      <PageHeader
        title={`Order #${job.order_no}`}
        subtitle={
          <>
            {job.customer} · {formatDate(job.order_date)}
          </>
        }
        actions={
          <>
            <Link to={`/orders/${job.id}/edit`} className="btn">
              Edit
            </Link>
            <button type="button" className="btn btn-primary" onClick={() => setPaying(true)}>
              Add payment
            </button>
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
              <Badge tone={job.status === 'PAID' ? 'ok' : 'warn'}>{job.status}</Badge>
              {isOwner && job.rates_source === 'default' ? (
                <>
                  {' '}
                  <Badge tone="warn">DEFAULT RATES</Badge>
                </>
              ) : null}
            </Row>
            <Row label="Customer">{job.customer}</Row>
            <Row label="Order date">{formatDate(job.order_date)}</Row>
            <Row label="Kind">{extra ? 'Extra cutting' : 'Cut order'}</Row>
            {!extra ? (
              <>
                <Row label="Size">
                  {job.width_in} × {job.height_in} in
                </Row>
                <Row label="Thickness">{job.thickness_mm} mm</Row>
                <Row label="Pieces">{job.pieces}</Row>
                <Row label="Measured weight">{job.weight_kg != null ? formatKg(job.weight_kg) : '-'}</Row>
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
                      <Badge tone="warn">NEGATIVE WASTE</Badge>
                      <div className="hint">
                        The measured weight is more than the sheet weight - check the size and weight.
                      </div>
                    </>
                  ) : null}
                </Row>
              </>
            ) : null}
            <Row label="Amount (rounded to whole rupees)">
              <Money rupees={job.amount_rupees} />
            </Row>
            <Row label="Paid">
              <Money paise={job.paid_paise} />
            </Row>
            <Row label="Due">
              <Money paise={job.due_paise} />
            </Row>
          </dl>
          {isOwner ? (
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
                    <Row label="Estimated scrap value (unrealized)">
                      <Money rupees={job.est_scrap_value} />
                    </Row>
                    <Row label="Excel-style profit (margin + estimated scrap)">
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
          <Table
            caption="Payments"
            columns={paymentColumns}
            rows={job.payments}
            rowKey={(p) => p.id}
            emptyMessage="No payments recorded for this order yet"
          />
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
          due_paise: job.due_paise,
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

      <ConfirmDialog
        open={voiding !== null}
        danger
        title="Void payment"
        confirmLabel="Void payment"
        reasonLabel="Reason for voiding"
        busy={voidPayment.isPending}
        onCancel={() => setVoiding(null)}
        onConfirm={(reason) => {
          if (!voiding) return;
          voidPayment.mutate(
            { id: voiding.id, reason },
            {
              onSuccess: () => {
                toast.success('Payment voided');
                setVoiding(null);
              },
              onError: (e) => toast.error(errorMessage(e)),
            },
          );
        }}
      >
        {voiding ? (
          <p>
            Void the payment of <strong>{formatRupees(voiding.amount_paise, 'paise')}</strong> dated{' '}
            {formatDate(voiding.paid_on)}? It no longer counts in any total and stays in the list marked
            VOIDED.
          </p>
        ) : null}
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
