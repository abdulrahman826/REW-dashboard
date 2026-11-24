import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Balances, CashFlow, Statement } from '../../api/financeTypes';
import { renderApp, session, stubApi } from '../../test/utils';
import FinancePage from './FinancePage';

afterEach(() => vi.unstubAllGlobals());

const statement = (over: Partial<Statement> = {}): Statement => ({
  start: '2026-11-01',
  end: '2026-12-01',
  revenue_paise: 7420000,
  material_cost_paise: 3316800,
  material_estimated_paise: 0,
  direct_job_costs_paise: 200000,
  direct_expenses_paise: 200000,
  direct_damage_paise: 0,
  gross_profit_paise: 3903200,
  scrap_revenue_paise: 60000,
  other_income_paise: 0,
  operating_expenses: {
    salaries_paise: 1500000,
    bonuses_paise: 100000,
    categories: [
      { name: 'Electricity', amount_paise: 250000 },
      { name: 'Rent', amount_paise: 800000 },
    ],
    general_damage_paise: 30000,
    loss_on_cancelled_jobs_paise: 0,
    stock_adjustments_paise: 0,
    reclassification_paise: 0,
    total_paise: 2680000,
  },
  operating_profit_paise: 1283200,
  owner_drawings_paise: 1000000,
  retained_paise: 283200,
  provisional: false,
  provisional_reasons: [],
  notes: ['A management figure, not audited accounts: no tax, depreciation or provisions.'],
  ...over,
});
const cash = (unreconciled = 0): CashFlow => ({
  start: '2026-11-01',
  end: '2026-12-01',
  in: { customer_collections_paise: 5420000, scrap_sales_paise: 60000, total_paise: 5480000 },
  out: {
    supplier_payments_paise: 3000000,
    supplier_advances_paise: 0,
    direct_job_costs_paise: 200000,
    operating_expenses_paise: 1170000,
    salary_payments_paise: 1300000,
    worker_advances_paise: 0,
    customer_refunds_paise: 0,
    owner_drawings_paise: 1000000,
    total_paise: 6670000,
  },
  net_paise: -1190000,
  bridge: {
    operating_profit_paise: 1283200,
    items: [
      { label: 'Increase in supplier payable', amount_paise: 640000 },
      { label: 'Nothing here', amount_paise: 0 },
    ],
    total_paise: -1190000 + unreconciled,
    net_cash_paise: -1190000,
    unreconciled_paise: -unreconciled,
  },
});
const balances: Balances = {
  customer_dues_paise: 2000000,
  customer_credit_paise: 0,
  supplier_payable_paise: 640000,
  supplier_overdue_paise: 0,
  supplier_advances_paise: 0,
  salary_payable_paise: 0,
  worker_advances_paise: 0,
  unpaid_expenses_paise: 0,
  stock_value_paise: 973200,
  stock_unpriced_units: 0,
  work_in_progress_paise: 0,
};
const routes = (st = statement(), cf = cash()) => ({
  'GET /me': { body: session('owner') },
  'GET /finance/statement': { body: st },
  'GET /finance/cash-flow': { body: cf },
  'GET /finance/balances': { body: balances },
});

describe('Finance page', () => {
  it('shows the operating profit statement with the salary ledger lines and drawings below the profit', async () => {
    stubApi(routes());
    renderApp(<FinancePage />);
    const table = await screen.findByRole('table', { name: 'Operating profit statement' });
    expect(within(table).getByRole('row', { name: /Revenue/ })).toHaveTextContent('₹74,200');
    expect(within(table).getByRole('row', { name: /^Gross profit/ })).toHaveTextContent('₹39,032');
    expect(within(table).getByRole('row', { name: /Salaries/ })).toHaveTextContent('₹15,000');
    expect(within(table).getByRole('row', { name: /^Operating profit\s*₹/ })).toHaveTextContent('₹12,832');
    expect(within(table).getByRole('row', { name: /Owner drawings/ })).toHaveTextContent('not an expense');
    expect(screen.queryByText('Provisional.')).not.toBeInTheDocument();
  });

  it('says plainly when the figures are provisional and why', async () => {
    stubApi(
      routes(
        statement({ provisional: true, provisional_reasons: ['1 order(s) have a provisional closeout'] }),
      ),
    );
    renderApp(<FinancePage />);
    const banner = await screen.findByText('Provisional.');
    expect(banner.closest('[role="status"]')).toHaveTextContent(
      'Provisional. 1 order(s) have a provisional closeout',
    );
  });

  it('the cash flow shows the bridge and a reconciled badge; a gap is shown as an alert', async () => {
    const user = userEvent.setup();
    stubApi(routes());
    const { unmount } = renderApp(<FinancePage />);
    await user.click(await screen.findByRole('tab', { name: 'Cash flow' }));
    expect(await screen.findByText('RECONCILED')).toBeInTheDocument();
    const bridge = screen.getByRole('table', { name: 'From operating profit to cash' });
    expect(bridge).toHaveTextContent('Increase in supplier payable');
    expect(bridge).not.toHaveTextContent('Nothing here'); // empty lines are left out
    unmount();
    stubApi(routes(statement(), cash(500)));
    renderApp(<FinancePage />);
    await user.click(await screen.findByRole('tab', { name: 'Cash flow' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The bridge differs from the cash flow');
  });

  it('the balances tab lists what is owed and held', async () => {
    const user = userEvent.setup();
    stubApi(routes());
    renderApp(<FinancePage />);
    await user.click(await screen.findByRole('tab', { name: 'Balances' }));
    expect(await screen.findByLabelText('Stock value')).toHaveTextContent('₹9,732');
    expect(screen.getByLabelText('We owe suppliers')).toHaveTextContent('₹6,400');
  });
});
