import { useState } from 'react';
import { useBalances, useCashFlow, useStatement } from '../../api/hooks/ledgers';
import type { Balances, CashFlow, Statement } from '../../api/financeTypes';
import { Badge } from '../../components/Badge';
import { ErrorState } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { PageHeader } from '../../components/PageHeader';
import { PrintButton } from '../../components/PrintButton';
import { Spinner } from '../../components/Spinner';
import { Tabs } from '../../components/Tabs';
import { Tile } from '../../components/Tile';
import { monthRange, todayISO } from '../../lib/dates';
import { formatRupees } from '../../lib/format';

/** Owner only. One period drives the statement and the cash flow; the balances are as recorded today. */
export default function FinancePage() {
  const [month, setMonth] = useState(todayISO().slice(0, 7));
  const valid = /^\d{4}-(0[1-9]|1[0-2])$/.test(month);
  const { start, end } = monthRange(valid ? month : todayISO().slice(0, 7));
  return (
    <>
      <PageHeader
        title="Finance"
        subtitle="Operating profit, cash flow and balances. A management view, not audited accounts."
        actions={<PrintButton />}
      />
      <section className="card row no-print" aria-label="Choose the month">
        <label htmlFor="fin-month">Month</label>
        <input
          id="fin-month"
          className="control"
          type="month"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
      </section>
      <Tabs
        label="Finance"
        tabs={[
          { id: 'profit', label: 'Operating profit', content: <ProfitTab start={start} end={end} /> },
          { id: 'cash', label: 'Cash flow', content: <CashTab start={start} end={end} /> },
          { id: 'balances', label: 'Balances', content: <BalancesTab /> },
        ]}
      />
    </>
  );
}

function Row({
  label,
  paise,
  bold,
  indent,
  note,
}: {
  label: string;
  paise: number;
  bold?: boolean;
  indent?: boolean;
  note?: string;
}) {
  return (
    <tr className={bold ? 'total-row' : undefined}>
      <td style={indent ? { paddingLeft: '1.5rem' } : undefined}>
        {bold ? <strong>{label}</strong> : label}
        {note ? <span className="muted"> {note}</span> : null}
      </td>
      <td className="num">
        {bold ? (
          <strong>
            <Money paise={paise} />
          </strong>
        ) : (
          <Money paise={paise} />
        )}
      </td>
    </tr>
  );
}

function ProfitTab({ start, end }: { start: string; end: string }) {
  const q = useStatement(start, end);
  if (q.isPending) return <Spinner />;
  if (q.isError || !q.data)
    return (
      <ErrorState error={q.error} title="Could not load the statement" onRetry={() => void q.refetch()} />
    );
  const st: Statement = q.data;
  const o = st.operating_expenses;
  return (
    <div className="stack">
      {st.provisional ? (
        <div className="banner banner-warn" role="status">
          <strong>Provisional.</strong> {st.provisional_reasons.join('; ')}.
        </div>
      ) : null}
      <table className="table" aria-label="Operating profit statement">
        <thead>
          <tr>
            <th>Operating profit statement</th>
            <th className="num">Rupees</th>
          </tr>
        </thead>
        <tbody>
          <Row label="Revenue (final bills of the period)" paise={st.revenue_paise} />
          <Row
            label="Material cost consumed"
            paise={-st.material_cost_paise}
            note={
              st.material_estimated_paise
                ? `(includes ${formatRupees(st.material_estimated_paise, 'paise')} estimated from rates)`
                : undefined
            }
          />
          <Row label="Direct job costs" paise={-st.direct_job_costs_paise} />
          <Row label="Gross profit" paise={st.gross_profit_paise} bold />
          <Row label="Scrap sold" paise={st.scrap_revenue_paise} />
          <Row label="Other income: advances kept" paise={st.other_income_paise} />
          <Row label="Salaries" paise={-o.salaries_paise} indent />
          <Row label="Bonuses" paise={-o.bonuses_paise} indent />
          {o.categories.map((c) => (
            <Row key={c.name} label={c.name} paise={-c.amount_paise} indent />
          ))}
          {o.general_damage_paise ? (
            <Row label="Damage written off" paise={-o.general_damage_paise} indent />
          ) : null}
          {o.loss_on_cancelled_jobs_paise ? (
            <Row label="Loss on cancelled orders" paise={-o.loss_on_cancelled_jobs_paise} indent />
          ) : null}
          {o.stock_adjustments_paise ? (
            <Row label="Stock adjustments and count differences" paise={-o.stock_adjustments_paise} indent />
          ) : null}
          {o.reclassification_paise ? (
            <Row label="Inventory reclassification" paise={-o.reclassification_paise} indent />
          ) : null}
          <Row label="Operating expenses" paise={-o.total_paise} />
          <Row label="Operating profit" paise={st.operating_profit_paise} bold />
          <Row label="Owner drawings (not an expense)" paise={-st.owner_drawings_paise} />
          <Row label="Retained after drawings" paise={st.retained_paise} bold />
        </tbody>
      </table>
      <ul className="plain muted">
        {st.notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </div>
  );
}

function CashTab({ start, end }: { start: string; end: string }) {
  const q = useCashFlow(start, end);
  if (q.isPending) return <Spinner />;
  if (q.isError || !q.data)
    return (
      <ErrorState error={q.error} title="Could not load the cash flow" onRetry={() => void q.refetch()} />
    );
  const cf: CashFlow = q.data;
  const b = cf.bridge;
  return (
    <div className="stack">
      <div className="tiles" aria-label="Cash totals">
        <Tile label="Cash in" value={<Money paise={cf.in.total_paise} />} />
        <Tile label="Cash out" value={<Money paise={cf.out.total_paise} />} />
        <Tile label="Net cash movement" value={<Money paise={cf.net_paise} />} />
      </div>
      <table className="table" aria-label="Cash flow">
        <thead>
          <tr>
            <th>Cash flow</th>
            <th className="num">Rupees</th>
          </tr>
        </thead>
        <tbody>
          <Row label="Customer collections" paise={cf.in.customer_collections_paise} />
          <Row label="Scrap sales" paise={cf.in.scrap_sales_paise} />
          <Row label="Total in" paise={cf.in.total_paise} bold />
          <Row label="Supplier payments" paise={-cf.out.supplier_payments_paise} />
          <Row label="Advances to suppliers" paise={-cf.out.supplier_advances_paise} />
          <Row label="Direct job costs paid" paise={-cf.out.direct_job_costs_paise} />
          <Row label="Other expenses paid" paise={-cf.out.operating_expenses_paise} />
          <Row label="Salaries paid" paise={-cf.out.salary_payments_paise} />
          <Row label="Advances to workers" paise={-cf.out.worker_advances_paise} />
          <Row label="Refunds to customers" paise={-cf.out.customer_refunds_paise} />
          <Row label="Owner drawings" paise={-cf.out.owner_drawings_paise} />
          <Row label="Total out" paise={-cf.out.total_paise} bold />
          <Row label="Net cash movement" paise={cf.net_paise} bold />
        </tbody>
      </table>
      <table className="table" aria-label="From operating profit to cash">
        <thead>
          <tr>
            <th>From operating profit to cash</th>
            <th className="num">Rupees</th>
          </tr>
        </thead>
        <tbody>
          <Row label="Operating profit" paise={b.operating_profit_paise} bold />
          {b.items
            .filter((i) => i.amount_paise !== 0)
            .map((i) => (
              <Row key={i.label} label={i.label} paise={i.amount_paise} indent />
            ))}
          <Row label="Net cash movement by the bridge" paise={b.total_paise} bold />
        </tbody>
      </table>
      {b.unreconciled_paise === 0 ? (
        <p>
          <Badge tone="ok">RECONCILED</Badge> The bridge equals the cash flow statement.
        </p>
      ) : (
        <div className="banner banner-danger" role="alert">
          The bridge differs from the cash flow by <Money paise={b.unreconciled_paise} />. Something is
          recorded in one place and not the other: please check the entries of this month.
        </div>
      )}
    </div>
  );
}

function BalancesTab() {
  const q = useBalances();
  if (q.isPending) return <Spinner />;
  if (q.isError || !q.data)
    return (
      <ErrorState error={q.error} title="Could not load the balances" onRetry={() => void q.refetch()} />
    );
  const b: Balances = q.data;
  return (
    <div className="tiles" aria-label="Balances">
      <Tile
        label="Customers owe"
        value={<Money paise={b.customer_dues_paise} />}
        note="Completed orders not yet paid"
      />
      <Tile
        label="Held for customers"
        value={<Money paise={b.customer_credit_paise} />}
        note="Credit from overpayments and cancelled orders"
      />
      <Tile
        label="We owe suppliers"
        value={<Money paise={b.supplier_payable_paise} />}
        note={
          b.supplier_overdue_paise
            ? `overdue: ${formatRupees(b.supplier_overdue_paise, 'paise')}`
            : 'Nothing overdue'
        }
      />
      <Tile label="Advances with suppliers" value={<Money paise={b.supplier_advances_paise} />} />
      <Tile label="Salary still to pay" value={<Money paise={b.salary_payable_paise} />} />
      <Tile label="Workers owe us (advances)" value={<Money paise={b.worker_advances_paise} />} />
      <Tile label="Unpaid expenses" value={<Money paise={b.unpaid_expenses_paise} />} />
      <Tile
        label="Stock value"
        value={<Money paise={b.stock_value_paise} />}
        note={
          b.stock_unpriced_units ? `${b.stock_unpriced_units} sheet(s) have no cost set` : 'At average cost'
        }
      />
      <Tile label="Material in unfinished orders" value={<Money paise={b.work_in_progress_paise} />} />
    </div>
  );
}
