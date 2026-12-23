import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { useCustomer } from '../../api/hooks/customers';
import { usePayments } from '../../api/hooks/payments';
import { useReference } from '../../api/hooks/reference';
import { ErrorState } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { PrintButton } from '../../components/PrintButton';
import { Spinner } from '../../components/Spinner';
import { addDaysISO, isISODate, todayISO } from '../../lib/dates';
import { formatDate } from '../../lib/format';
import NotFound from '../NotFound';

const DEFAULT_DAYS = 90;
const MAX_ROWS = 1000;

/** The period the statement covers: two dates in the URL, by default the last 90 days up to today. */
export function statementPeriod(
  sp: URLSearchParams,
  today: string = todayISO(),
): { from: string; to: string } {
  const to = sp.get('to') ?? '';
  const from = sp.get('from') ?? '';
  const end = isISODate(to) ? to : today;
  return { from: isISODate(from) ? from : addDaysISO(end, -DEFAULT_DAYS), to: end };
}

/**
 * Printable customer statement (outside the app layout): business header, customer, the four balances as
 * separate figures, the open orders and the payments of the chosen period. Nothing here is owner-only.
 */
export default function Statement() {
  useDocumentTitle('Statement of account');
  const { id } = useParams();
  const customerId = id !== undefined && /^\d+$/.test(id) && Number(id) > 0 ? Number(id) : null;
  const [searchParams, setSearchParams] = useSearchParams();
  const { from, to } = statementPeriod(searchParams);
  const validRange = from <= to;

  const customer = useCustomer(customerId);
  const reference = useReference();
  // the API's `end` is exclusive, the statement's "to" date is inclusive
  const payments = usePayments(
    { customer_id: customerId ?? undefined, start: from, end: addDaysISO(to, 1), limit: MAX_ROWS },
    customerId !== null && validRange,
  );

  const setPeriod = (next: { from?: string; to?: string }) => {
    const sp = new URLSearchParams();
    sp.set('from', next.from ?? from);
    sp.set('to', next.to ?? to);
    setSearchParams(sp, { replace: true });
  };

  if (customerId === null) return <NotFound />;
  if (customer.isPending || reference.isPending) return <Spinner label="Loading statement" />;
  if (customer.isError) {
    if (customer.error instanceof ApiError && customer.error.status === 404) return <NotFound />;
    return (
      <ErrorState
        error={customer.error}
        title="Could not load this statement"
        onRetry={() => void customer.refetch()}
      />
    );
  }
  if (reference.isError) {
    return (
      <ErrorState
        error={reference.error}
        title="Could not load the business details"
        onRetry={() => void reference.refetch()}
      />
    );
  }
  const c = customer.data;
  const business = reference.data.business;
  const rows = payments.data?.items ?? [];

  return (
    <main className="quote-page statement-page">
      <div className="quote-toolbar no-print">
        <Link to={`/customers/${c.id}`} className="btn">
          Back to customer
        </Link>
        <PrintButton label="Print" />
      </div>
      <section className="card statement-period no-print" aria-label="Period">
        <div className="grid-2">
          <div className="field">
            <label htmlFor="statement-from">From date</label>
            <input
              id="statement-from"
              className="control"
              type="date"
              value={from}
              max={to}
              onChange={(e) => isISODate(e.target.value) && setPeriod({ from: e.target.value })}
            />
          </div>
          <div className="field">
            <label htmlFor="statement-to">To date</label>
            <input
              id="statement-to"
              className="control"
              type="date"
              value={to}
              min={from}
              onChange={(e) => isISODate(e.target.value) && setPeriod({ to: e.target.value })}
            />
          </div>
        </div>
        {!validRange ? (
          <div className="field-error" role="alert">
            The From date must not be after the To date
          </div>
        ) : null}
      </section>
      {!business.name ? (
        <div className="banner banner-warn no-print" role="status">
          The business name is not set, so the top of the statement is empty. The owner can add it in
          Settings.
        </div>
      ) : null}

      <article className="quote-sheet" aria-label="Statement">
        <header className="quote-head">
          {business.name ? <strong className="quote-business">{business.name}</strong> : null}
          {business.address ? <div>{business.address}</div> : null}
          {business.phone ? <div>{business.phone}</div> : null}
        </header>

        <h1 className="quote-title">Statement of account</h1>

        <div className="quote-meta">
          <p>
            Customer: <strong>{c.name}</strong>
            {c.place ? <span>, {c.place}</span> : null}
            {c.phone ? <span> - {c.phone}</span> : null}
          </p>
          <p>
            Payments from <strong>{formatDate(from)}</strong> to <strong>{formatDate(to)}</strong>
          </p>
          <p>
            Printed on <strong>{formatDate(todayISO())}</strong>
          </p>
        </div>

        <h2 className="statement-heading">Balances</h2>
        <table className="quote-table statement-balances" aria-label="Balances">
          <tbody>
            <tr>
              <th scope="row">Invoiced</th>
              <td className="num">
                <Money paise={c.invoiced_paise} />
              </td>
            </tr>
            <tr>
              <th scope="row">Collected</th>
              <td className="num">
                <Money paise={c.collected_paise} />
              </td>
            </tr>
            <tr>
              <th scope="row">Outstanding</th>
              <td className="num quote-total">
                <Money paise={c.outstanding_paise} />
              </td>
            </tr>
            <tr>
              <th scope="row">Credit</th>
              <td className="num">
                <Money paise={c.credit_paise} />
              </td>
            </tr>
            {c.refunded_paise > 0 ? (
              <tr>
                <th scope="row">Refunded</th>
                <td className="num">
                  <Money paise={c.refunded_paise} />
                </td>
              </tr>
            ) : null}
            {c.forfeited_paise > 0 ? (
              <tr>
                <th scope="row">Credit kept</th>
                <td className="num">
                  <Money paise={c.forfeited_paise} />
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
        <p className="quote-small">
          Credit is money received that is not yet on any order; it is not subtracted from the outstanding
          amount.
        </p>

        <h2 className="statement-heading">Open orders</h2>
        <table className="quote-table" aria-label="Open orders" tabIndex={0}>
          <thead>
            <tr>
              <th scope="col">Order</th>
              <th scope="col">Date</th>
              <th scope="col" className="num">
                Amount
              </th>
              <th scope="col" className="num">
                Paid
              </th>
              <th scope="col" className="num">
                Due
              </th>
            </tr>
          </thead>
          <tbody>
            {c.open_orders.length === 0 ? (
              <tr>
                <td colSpan={5}>No open orders</td>
              </tr>
            ) : (
              c.open_orders.map((j) => (
                <tr key={j.id}>
                  <td>#{j.order_no}</td>
                  <td>{formatDate(j.order_date)}</td>
                  <td className="num">
                    <Money rupees={j.amount_rupees} />
                  </td>
                  <td className="num">
                    <Money paise={j.paid_paise} />
                  </td>
                  <td className="num">
                    <Money paise={j.due_paise} />
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>

        <h2 className="statement-heading">Payments in this period</h2>
        {!validRange ? (
          <p className="quote-small">Choose a valid period to list the payments.</p>
        ) : payments.isError && !payments.data ? (
          <div className="no-print">
            <ErrorState
              error={payments.error}
              title="Could not load the payments"
              onRetry={() => void payments.refetch()}
            />
          </div>
        ) : payments.isPending ? (
          <Spinner label="Loading payments" />
        ) : (
          <>
            <table className="quote-table" aria-label="Payments in this period" tabIndex={0}>
              <thead>
                <tr>
                  <th scope="col">Date</th>
                  <th scope="col">Applied to</th>
                  <th scope="col">Mode</th>
                  <th scope="col" className="num">
                    Amount
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={4}>No payments in this period</td>
                  </tr>
                ) : (
                  rows.map((p) => (
                    <tr key={p.id}>
                      <td>{formatDate(p.paid_on)}</td>
                      <td>{p.order_no != null ? `Order #${p.order_no}` : 'Customer credit'}</td>
                      <td>{p.mode ?? '-'}</td>
                      <td className="num">
                        <Money paise={p.amount_paise} />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
            {(payments.data?.total ?? 0) > rows.length ? (
              <p className="quote-small">
                Only the first {rows.length} of {payments.data?.total} payments are listed. Choose a shorter
                period.
              </p>
            ) : null}
            <p className="quote-small">Voided payments are not listed.</p>
          </>
        )}
      </article>
    </main>
  );
}
