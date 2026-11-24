import { useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { useCustomer, useUpdateCustomer } from '../../api/hooks/customers';
import type { CustomerDetail as CustomerDetailData, JobOut, MergeResult } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Badge } from '../../components/Badge';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { RemoveDialog } from '../ledgerUi';
import { Spinner } from '../../components/Spinner';
import { Table, type Column } from '../../components/Table';
import { useToast } from '../../components/Toast';
import { downloadFile } from '../../lib/download';
import { formatDate } from '../../lib/format';
import NotFound from '../NotFound';
import { ApplyCreditDialog, canApplyCredit } from '../payments/ApplyCreditDialog';
import { statusChip } from '../orders/lifecycle';
import { PaymentDialog } from '../payments/PaymentDialog';
import { PaymentsTable } from '../payments/PaymentsTable';
import { VoidPaymentDialog } from '../payments/VoidPaymentDialog';
import {
  contactPatch,
  isDuplicateName,
  serverContactErrors,
  validateContact,
  type ContactErrors,
} from './customerModel';
import { CreditMoveDialog, type CreditMoveKind } from './CreditMoveDialog';
import { CreditMoves } from './CreditMoves';
import { MergeDialog } from './MergeDialog';

/** what the merge sends along in the navigation state, so the kept customer's page can show it */
export interface MergedNotice {
  from: string;
  moved: MergeResult['moved'];
}

export default function CustomerDetail() {
  const params = useParams();
  const id = /^\d+$/.test(params.id ?? '') ? Number(params.id) : 0;
  if (id < 1) return <NotFound />;
  // keyed by id: opening another customer (after a merge) starts with closed dialogs and no half-typed edit
  return <CustomerView key={id} customerId={id} />;
}

const orderColumns: Column<JobOut>[] = [
  {
    key: 'no',
    header: 'No.',
    render: (j) => (
      <Link to={`/orders/${j.id}`} className="nowrap">
        #{j.order_no}
      </Link>
    ),
  },
  { key: 'date', header: 'Date', render: (j) => <span className="nowrap">{formatDate(j.order_date)}</span> },
  { key: 'amount', header: 'Amount', numeric: true, render: (j) => <Money rupees={j.amount_rupees} /> },
  { key: 'paid', header: 'Paid', numeric: true, render: (j) => <Money paise={j.paid_paise} /> },
  { key: 'due', header: 'Due', numeric: true, render: (j) => <Money paise={j.due_paise} /> },
  {
    key: 'status',
    header: 'Status',
    render: (j) => {
      const chip = statusChip(j);
      return <Badge tone={chip.tone}>{chip.text}</Badge>;
    },
  },
];

function CustomerView({ customerId }: { customerId: number }) {
  const { isOwner } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const customer = useCustomer(customerId);
  const [paying, setPaying] = useState(false);
  const [applying, setApplying] = useState(false);
  const [creditMove, setCreditMove] = useState<CreditMoveKind | null>(null);
  const [merging, setMerging] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  const [voiding, setVoiding] = useState<CustomerDetailData['payments'][number] | null>(null);
  const [exporting, setExporting] = useState(false);
  const [dismissedNotice, setDismissedNotice] = useState(false);

  if (customer.isPending) return <Spinner label="Loading customer" />;
  if (customer.isError) {
    if (customer.error instanceof ApiError && customer.error.status === 404) {
      return (
        <EmptyState
          title="Customer not found"
          action={
            <Link to="/customers" className="btn">
              Back to customers
            </Link>
          }
        >
          It may have been merged into another customer.
        </EmptyState>
      );
    }
    return (
      <ErrorState
        error={customer.error}
        title="Could not load this customer"
        onRetry={() => void customer.refetch()}
      />
    );
  }

  const c = customer.data;
  const merged = c.merged_into !== null;
  const notice = (location.state as { merged?: MergedNotice } | null)?.merged;

  const exportStatement = () => {
    setExporting(true);
    downloadFile(`/export/customer/${c.id}.xlsx`)
      .then((name) => toast.success(`Downloaded ${name}`))
      .catch((e: unknown) => toast.error(errorMessage(e)))
      .finally(() => setExporting(false));
  };

  return (
    <>
      <PageHeader
        title={c.name}
        subtitle={
          <Link className="back-link" to="/customers">
            All customers
          </Link>
        }
        actions={
          merged ? null : (
            <>
              <button type="button" className="btn btn-primary" onClick={() => setPaying(true)}>
                Record payment
              </button>
              {canApplyCredit(c) ? (
                <button type="button" className="btn" onClick={() => setApplying(true)}>
                  Apply credit
                </button>
              ) : null}
              <Link to={`/print/statement/${c.id}`} className="btn">
                Print statement
              </Link>
              {isOwner ? (
                <>
                  <button type="button" className="btn" onClick={exportStatement} disabled={exporting}>
                    {exporting ? 'Preparing...' : 'Export Excel statement'}
                  </button>
                  {c.credit_paise > 0 ? (
                    <>
                      <button type="button" className="btn" onClick={() => setCreditMove('refund')}>
                        Refund credit
                      </button>
                      <button type="button" className="btn" onClick={() => setCreditMove('forfeit')}>
                        Keep credit as income
                      </button>
                    </>
                  ) : null}
                  <button type="button" className="btn" onClick={() => setMerging('')}>
                    Merge
                  </button>
                  {c.open_orders.length === 0 && c.recent_orders.length === 0 && c.payments.length === 0 ? (
                    <button type="button" className="btn btn-quiet" onClick={() => setRemoving(true)}>
                      Delete customer
                    </button>
                  ) : null}
                </>
              ) : null}
            </>
          )
        }
      />

      <RemoveDialog
        open={removing}
        path={`/customers/${c.id}/delete`}
        title="Delete this customer"
        confirmLabel="Delete customer"
        onClose={() => setRemoving(false)}
        onDone={() => navigate('/customers')}
      >
        <p>
          For a customer added by mistake. It only works while the customer has no orders, payments or
          estimates; otherwise merge it into the right customer.
        </p>
      </RemoveDialog>

      {notice && !dismissedNotice ? (
        <div className="banner banner-info" role="status">
          <span>
            {notice.from} was merged into {c.name}: {notice.moved.orders} orders, {notice.moved.payments}{' '}
            payments and {notice.moved.estimates} estimates moved.
          </span>
          <button type="button" className="btn btn-quiet" onClick={() => setDismissedNotice(true)}>
            Dismiss
          </button>
        </div>
      ) : null}
      {merged ? (
        <div className="banner banner-warn" role="status">
          <span>
            This customer was merged into{' '}
            <Link to={`/customers/${c.merged_into}`}>customer #{c.merged_into}</Link>. Its orders and payments
            now belong to that customer; this page is kept for the record.
          </span>
        </div>
      ) : null}

      <div className="detail-grid spaced">
        <ContactCard
          customer={c}
          editable={!merged}
          onMergeInstead={isOwner ? (name) => setMerging(name) : undefined}
        />

        <section className="card" aria-label="Balances">
          <h2>Balances</h2>
          <dl className="details">
            <dt>Invoiced</dt>
            <dd>
              <Money paise={c.invoiced_paise} />
            </dd>
            <dt>Collected</dt>
            <dd>
              <Money paise={c.collected_paise} />
            </dd>
            <dt>Outstanding</dt>
            <dd>
              <Money paise={c.outstanding_paise} />
            </dd>
            <dt>Credit</dt>
            <dd>
              <Money paise={c.credit_paise} />
            </dd>
            {c.refunded_paise > 0 ? (
              <>
                <dt>Refunded</dt>
                <dd>
                  <Money paise={c.refunded_paise} />
                </dd>
              </>
            ) : null}
            {c.forfeited_paise > 0 ? (
              <>
                <dt>Kept as income</dt>
                <dd>
                  <Money paise={c.forfeited_paise} />
                </dd>
              </>
            ) : null}
          </dl>
          <p className="muted">
            Outstanding is what is still owed on orders. Credit is money received that is not yet on any
            order. They are separate figures: credit is not subtracted from outstanding.
          </p>
        </section>
      </div>

      <section className="spaced">
        <h2 className="section-title">Open orders</h2>
        <Table
          caption="Open orders"
          columns={orderColumns}
          rows={c.open_orders}
          rowKey={(j) => j.id}
          emptyMessage="No open orders"
          onRowClick={(j) => navigate(`/orders/${j.id}`)}
        />
      </section>

      <section className="spaced">
        <h2 className="section-title">Recent orders</h2>
        <Table
          caption="Recent orders"
          columns={orderColumns}
          rows={c.recent_orders}
          rowKey={(j) => j.id}
          emptyMessage="No orders yet"
          onRowClick={(j) => navigate(`/orders/${j.id}`)}
        />
      </section>

      <section className="spaced">
        <h2 className="section-title">Payments</h2>
        <PaymentsTable
          caption="Payments"
          payments={c.payments}
          showOrder
          emptyMessage="No payments recorded yet"
          onVoid={isOwner && !merged ? setVoiding : undefined}
        />
        {c.payments.length >= 50 ? (
          <p className="muted">
            The latest 50 payments are shown.{' '}
            <Link to={`/payments?tab=history&customer=${c.id}`}>See all payments of this customer</Link>
          </p>
        ) : null}
      </section>

      {isOwner && !merged ? <CreditMoves customerId={c.id} /> : null}

      <CreditMoveDialog kind={creditMove} customer={c} onClose={() => setCreditMove(null)} />
      <PaymentDialog open={paying} customer={{ id: c.id, name: c.name }} onClose={() => setPaying(false)} />
      <ApplyCreditDialog customer={applying ? c : null} onClose={() => setApplying(false)} />
      <VoidPaymentDialog payment={voiding} onClose={() => setVoiding(null)} />
      <MergeDialog
        open={merging !== null}
        source={{ id: c.id, name: c.name }}
        keepName={merging || undefined}
        onClose={() => setMerging(null)}
        onMerged={(result, keep) => {
          toast.success(`${c.name} merged into ${keep.name}`);
          setMerging(null);
          navigate(`/customers/${keep.id}`, { state: { merged: { from: c.name, moved: result.moved } } });
        }}
      />
    </>
  );
}

function ContactCard({
  customer,
  editable,
  onMergeInstead,
}: {
  customer: CustomerDetailData;
  editable: boolean;
  onMergeInstead?: (name: string) => void;
}) {
  const toast = useToast();
  const update = useUpdateCustomer(customer.id);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [place, setPlace] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<ContactErrors>({});
  const [conflict, setConflict] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const startEdit = () => {
    setName(customer.name);
    setPhone(customer.phone ?? '');
    setPlace(customer.place ?? '');
    setSubmitted(false);
    setServerErrors({});
    setConflict(null);
    setFormError(null);
    setEditing(true);
  };

  const problems = validateContact({ name, phone, place });
  const error = (key: keyof ContactErrors) => serverErrors[key] ?? (submitted ? problems[key] : undefined);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setServerErrors({});
    setConflict(null);
    setFormError(null);
    if (Object.keys(problems).length > 0) return;
    const patch = contactPatch(customer, { name, phone, place });
    if (Object.keys(patch).length === 0) {
      setEditing(false);
      return;
    }
    update.mutate(patch, {
      onSuccess: () => {
        toast.success('Contact saved');
        setEditing(false);
      },
      onError: (err) => {
        if (isDuplicateName(err)) {
          setConflict(errorMessage(err));
          setServerErrors({ name: 'Another customer already has this name' });
          return;
        }
        setServerErrors(serverContactErrors(err instanceof ApiError ? err.fieldErrors : undefined));
        setFormError(errorMessage(err));
      },
    });
  };

  if (!editing) {
    return (
      <section className="card" aria-label="Contact">
        <h2>Contact</h2>
        <dl className="details">
          <dt>Name</dt>
          <dd>{customer.name}</dd>
          <dt>Phone</dt>
          <dd>{customer.phone || '-'}</dd>
          <dt>Place</dt>
          <dd>{customer.place || '-'}</dd>
        </dl>
        {customer.notes ? <p className="note-text">{customer.notes}</p> : null}
        {editable ? (
          <button type="button" className="btn no-print" onClick={startEdit}>
            Edit contact
          </button>
        ) : null}
      </section>
    );
  }

  return (
    <section className="card" aria-label="Contact">
      <h2>Edit contact</h2>
      <form className="stack" onSubmit={submit} noValidate>
        {conflict ? (
          <div className="banner banner-warn" role="alert">
            <span>{conflict}</span>
            {onMergeInstead ? (
              <button type="button" className="btn" onClick={() => onMergeInstead(name.trim())}>
                Merge instead
              </button>
            ) : null}
          </div>
        ) : null}
        {formError ? (
          <div className="banner banner-danger" role="alert">
            {formError}
          </div>
        ) : null}
        <FormField label="Name" required error={error('name')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="text"
              maxLength={120}
              autoComplete="off"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoFocus
            />
          )}
        </FormField>
        <FormField label="Phone" error={error('phone')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="tel"
              maxLength={32}
              autoComplete="off"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          )}
        </FormField>
        <FormField label="Place" error={error('place')}>
          {(p) => (
            <input
              {...p}
              className="control"
              type="text"
              maxLength={80}
              autoComplete="off"
              value={place}
              onChange={(e) => setPlace(e.target.value)}
            />
          )}
        </FormField>
        <div className="form-actions">
          <button type="submit" className="btn btn-primary" disabled={update.isPending}>
            {update.isPending ? 'Saving...' : 'Save contact'}
          </button>
          <button type="button" className="btn" onClick={() => setEditing(false)} disabled={update.isPending}>
            Cancel
          </button>
        </div>
      </form>
    </section>
  );
}
