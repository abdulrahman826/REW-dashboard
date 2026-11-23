import { Link } from 'react-router-dom';
import type { PaymentOut } from '../../api/types';
import { Badge } from '../../components/Badge';
import { Money } from '../../components/Money';
import { Table, type Column } from '../../components/Table';
import { formatDate } from '../../lib/format';

const PURPOSE_LABEL: Record<PaymentOut['purpose'], string> = {
  advance: 'Advance',
  part: 'Payment',
  final: 'Final payment',
  credit: 'Credit',
};

interface Props {
  payments: PaymentOut[];
  caption: string;
  loading?: boolean;
  emptyMessage?: string;
  /** link to the customer (History); the customer's own page leaves it out */
  showCustomer?: boolean;
  /** link to the order each payment went to, or "Customer credit" (not on the order's own page) */
  showOrder?: boolean;
  /** owner only: when given, every live payment gets a Void button */
  onVoid?: (payment: PaymentOut) => void;
}

/** Payments table shared by the order, customer and History screens. Voided rows are struck through with their reason (D-5). */
export function PaymentsTable({
  payments,
  caption,
  loading,
  emptyMessage = 'No payments',
  showCustomer,
  showOrder,
  onVoid,
}: Props) {
  const strike = (p: PaymentOut) => (p.voided ? 'struck' : undefined);
  const columns: Column<PaymentOut>[] = [
    {
      key: 'date',
      header: 'Date',
      render: (p) => <span className={`nowrap${p.voided ? ' struck' : ''}`}>{formatDate(p.paid_on)}</span>,
    },
    ...(showCustomer
      ? [
          {
            key: 'customer',
            header: 'Customer',
            render: (p: PaymentOut) => (
              <Link to={`/customers/${p.customer_id}`} className={`cell-wide${p.voided ? ' struck' : ''}`}>
                {p.customer}
              </Link>
            ),
          },
        ]
      : []),
    ...(showOrder
      ? [
          {
            key: 'order',
            header: 'Applied to',
            render: (p: PaymentOut) =>
              p.job_id != null && p.order_no != null ? (
                <Link to={`/orders/${p.job_id}`} className={`nowrap${p.voided ? ' struck' : ''}`}>
                  Order #{p.order_no}
                </Link>
              ) : (
                <span className={strike(p)}>Customer credit</span>
              ),
          },
        ]
      : []),
    {
      key: 'amount',
      header: 'Amount',
      numeric: true,
      render: (p) => (
        <span className={strike(p)}>
          <Money paise={p.amount_paise} />
        </span>
      ),
    },
    { key: 'mode', header: 'Mode', render: (p) => <span className={strike(p)}>{p.mode ?? '-'}</span> },
    {
      key: 'reference',
      header: 'Reference',
      render: (p) => <span className={strike(p)}>{p.reference ?? ''}</span>,
    },
    {
      key: 'purpose',
      header: 'Type',
      render: (p) => <span className={strike(p)}>{PURPOSE_LABEL[p.purpose]}</span>,
    },
    { key: 'note', header: 'Note', render: (p) => <span className={strike(p)}>{p.note ?? ''}</span> },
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
    ...(onVoid
      ? [
          {
            key: 'void',
            header: <span className="sr-only">Actions</span>,
            render: (p: PaymentOut) =>
              p.voided ? null : (
                <button type="button" className="btn btn-quiet no-print" onClick={() => onVoid(p)}>
                  Void
                </button>
              ),
          },
        ]
      : []),
  ];
  return (
    <Table
      caption={caption}
      columns={columns}
      rows={payments}
      rowKey={(p) => p.id}
      loading={loading}
      emptyMessage={emptyMessage}
    />
  );
}
