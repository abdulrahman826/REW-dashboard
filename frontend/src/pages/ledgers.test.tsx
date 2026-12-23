import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type {
  BillOut,
  CashRow,
  ExpenseDetail,
  ExpenseOut,
  SalaryPeriodDetail,
  SalaryPeriodOut,
  SupplierAccount,
} from '../api/ledgerTypes';
import { MoneyDialog } from '../components/MoneyDialog';
import { reference } from '../test/fixtures';
import { renderApp, session, stubApi } from '../test/utils';
import DrawingsPage from './drawings/DrawingsPage';
import ExpensesPage from './expenses/ExpensesPage';
import SupplierDetail from './suppliers/SupplierDetail';
import SalaryPeriodPage from './workers/SalaryPeriodPage';
import WorkersList from './workers/WorkersList';

afterEach(() => vi.unstubAllGlobals());

const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body ?? 'null')) as Record<string, unknown>) : null;
};
const headerOf = (calls: { key: string; init?: RequestInit }[], key: string) =>
  JSON.stringify(calls.find((x) => x.key === key)?.init?.headers ?? {});

const expense = (over: Partial<ExpenseOut> = {}): ExpenseOut => ({
  id: 1,
  expense_date: '2026-11-10',
  category_id: 1,
  category: 'Electricity',
  description: 'Test power bill',
  amount_paise: 120000,
  vendor: null,
  due_date: null,
  job_id: null,
  paid_paise: 0,
  status: 'unpaid',
  version: 1,
  created_by: 'owner-test',
  created_at: '2026-11-10T04:00:00Z',
  updated_by: null,
  updated_at: null,
  voided: false,
  ...over,
});
const cashRow = (over: Partial<CashRow> = {}): CashRow => ({
  id: 1,
  date: '2026-11-05',
  amount_paise: 100000,
  mode_id: 3,
  mode: 'Cash',
  reference: null,
  note: null,
  voided: false,
  void_reason: null,
  created_at: '2026-11-05T04:00:00Z',
  ...over,
});
const categories = {
  items: [
    { id: 1, name: 'Electricity', kind: 'ordinary', active: true, is_system: true, entries: 2 },
    { id: 2, name: 'Water', kind: 'ordinary', active: true, is_system: true, entries: 0 },
    { id: 18, name: 'Salaries', kind: 'payroll', active: true, is_system: true, entries: 0 },
  ],
};
const workerCategories = {
  items: [
    { id: 1, name: 'Electricity' },
    { id: 2, name: 'Water' },
  ],
};

// ---------------------------------------------------------------- expenses
describe('Expenses page', () => {
  const owner = (extra = {}) => ({
    'GET /me': { body: session('owner') },
    'GET /reference': { body: reference },
    'GET /expense-categories': { body: categories },
    'GET /expenses': {
      body: {
        items: [expense()],
        total: 1,
        totals: { amount_paise: 120000, paid_paise: 0, unpaid_paise: 120000 },
      },
    },
    'GET /expenses/payroll-lookalikes': { body: { items: [], total: 0 } },
    'GET /recurring-expenses': { body: { items: [] } },
    'GET /expenses/1/attachments': { body: { items: [] } },
    ...extra,
  });

  it('the owner sees totals, the categories (payroll headings reserved) and the entries', async () => {
    stubApi(owner());
    renderApp(<ExpensesPage />);
    expect(await screen.findByText('Test power bill')).toBeInTheDocument();
    const tiles = screen.getByLabelText('Expense totals');
    expect(within(tiles).getByLabelText('Expenses')).toHaveTextContent('₹1,200');
    const cats = screen.getByRole('region', { name: 'Categories' });
    expect(cats).toHaveTextContent('Salaries');
    expect(cats).toHaveTextContent('reserved for the salary ledger');
    expect(within(cats).getAllByRole('button', { name: /Switch off/ })).toHaveLength(2); // never for Salaries
  });

  it('a worker sees entries only: no totals, no categories card, no voided filter', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /reference': { body: reference },
      'GET /expense-categories': { body: workerCategories },
      'GET /expenses': { body: { items: [expense({ created_by: 'assistant-test' })], total: 1 } },
    });
    renderApp(<ExpensesPage />);
    expect(await screen.findByText('Test power bill')).toBeInTheDocument();
    expect(screen.queryByLabelText('Expense totals')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Categories' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Include voided')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add expense' })).toBeInTheDocument();
  });

  it('adding an expense sends the amount as a decimal string with an Idempotency-Key', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner(),
      'POST /expenses': { status: 201, body: { ...expense({ id: 9 }), warnings: [] } },
    });
    renderApp(<ExpensesPage />);
    await user.click(await screen.findByRole('button', { name: 'Add expense' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add expense' });
    await user.click(within(dialog).getByRole('button', { name: 'Save expense' }));
    expect(await within(dialog).findByText('Choose a category')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /expenses')).toBe(false);
    await user.selectOptions(within(dialog).getByLabelText(/^Category/), '1');
    await user.type(within(dialog).getByLabelText(/^Description/), 'Test oil');
    await user.type(within(dialog).getByLabelText(/^Amount/), '1234.50');
    await user.click(within(dialog).getByRole('button', { name: 'Save expense' }));
    await waitFor(() => expect(bodyOf(calls, 'POST /expenses')).not.toBeNull());
    expect(bodyOf(calls, 'POST /expenses')).toMatchObject({
      category_id: 1,
      description: 'Test oil',
      amount_rupees: '1234.50',
    });
    expect(headerOf(calls, 'POST /expenses')).toMatch(/Idempotency-Key/i);
  });

  it('three decimals are refused in the amount box', async () => {
    const user = userEvent.setup();
    stubApi(owner());
    renderApp(<ExpensesPage />);
    await user.click(await screen.findByRole('button', { name: 'Add expense' }));
    const amount = within(await screen.findByRole('dialog')).getByLabelText(/^Amount/);
    await user.type(amount, '10.123');
    expect(amount).toHaveAttribute('aria-invalid', 'true');
  });

  it('opening an entry shows the history to the owner and Void asks for a reason', async () => {
    const user = userEvent.setup();
    const detail: ExpenseDetail = {
      ...expense({ version: 2, edited: true, updated_by: 'assistant-test' }),
      payments: [],
      revisions: [
        {
          revision_no: 0,
          before: null,
          after: { amount_paise: 100000 },
          reason: null,
          edited_by: 'owner-test',
          edited_at: '2026-11-10T04:00:00Z',
        },
        {
          revision_no: 1,
          before: { amount_paise: 100000 },
          after: { amount_paise: 120000 },
          reason: 'bill was higher',
          edited_by: 'assistant-test',
          edited_at: '2026-11-11T04:00:00Z',
        },
      ],
    };
    const { calls } = stubApi({
      ...owner(),
      'GET /expenses/1': { body: detail },
      'POST /expenses/1/void': { body: expense({ voided: true }) },
    });
    renderApp(<ExpensesPage />);
    await user.click(await screen.findByRole('button', { name: /Open expense 1/ }));
    const history = await screen.findByRole('region', { name: 'History' });
    expect(history).toHaveTextContent('Edit 1');
    expect(history).toHaveTextContent('bill was higher');
    expect(history).toHaveTextContent('100000 -> 120000');
    await user.click(screen.getByRole('button', { name: 'Void expense' }));
    const confirm = await screen.findByRole('dialog', { name: 'Void' });
    await user.type(within(confirm).getByLabelText(/Reason for voiding/), 'duplicate');
    await user.click(within(confirm).getByRole('button', { name: 'Void' }));
    await waitFor(() => expect(bodyOf(calls, 'POST /expenses/1/void')).toEqual({ reason: 'duplicate' }));
  });

  it('a worker opening an entry gets Edit and Add payment but no history and no Void', async () => {
    const user = userEvent.setup();
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /reference': { body: reference },
      'GET /expense-categories': { body: workerCategories },
      'GET /expenses': { body: { items: [expense()], total: 1 } },
      'GET /expenses/1': { body: { ...expense(), payments: [] } },
    });
    renderApp(<ExpensesPage />);
    await user.click(await screen.findByRole('button', { name: /Open expense 1/ }));
    expect(await screen.findByRole('button', { name: 'Edit' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add payment' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'History' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Void expense' })).not.toBeInTheDocument();
  });

  it('editing sends a PATCH with the reason and no Idempotency-Key', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner(),
      'GET /expenses/1': { body: { ...expense(), payments: [], revisions: [] } },
      'PATCH /expenses/1': { body: { ...expense({ amount_paise: 130000 }), warnings: [] } },
    });
    renderApp(<ExpensesPage />);
    await user.click(await screen.findByRole('button', { name: /Open expense 1/ }));
    await user.click(await screen.findByRole('button', { name: 'Edit' }));
    const amount = within(await screen.findByRole('dialog', { name: /Edit expense/ })).getByLabelText(
      /^Amount/,
    );
    await user.clear(amount);
    await user.type(amount, '1300');
    await user.type(screen.getByLabelText(/Why is it being changed/), 'typo');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'PATCH /expenses/1')).toMatchObject({ amount_rupees: '1300', reason: 'typo' }),
    );
    expect(headerOf(calls, 'PATCH /expenses/1')).not.toMatch(/Idempotency-Key/i);
  });
});

// ---------------------------------------------------------------- the generic cash dialog
describe('MoneyDialog', () => {
  it('refuses an amount above the cap, then posts the decimal string with a key', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'POST /x/payments': { status: 201, body: {} },
    });
    const onClose = vi.fn();
    renderApp(
      <MoneyDialog
        title="Pay it"
        path="/x/payments"
        dateKey="paid_on"
        maxPaise={50000}
        submitLabel="Record"
        successMessage="Done"
        onClose={onClose}
      />,
    );
    const dialog = await screen.findByRole('dialog', { name: 'Pay it' });
    await user.type(within(dialog).getByLabelText(/^Amount/), '500.01');
    await user.click(within(dialog).getByRole('button', { name: 'Record' }));
    expect(await within(dialog).findByText(/At most ₹500 can be entered/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /x/payments')).toBe(false);
    const amount = within(dialog).getByLabelText(/^Amount/);
    await user.clear(amount);
    await user.type(amount, '499.5');
    await user.type(within(dialog).getByLabelText(/Reference/), 'UTR9');
    await user.click(within(dialog).getByRole('button', { name: 'Record' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(bodyOf(calls, 'POST /x/payments')).toMatchObject({ amount_rupees: '499.5', reference: 'UTR9' });
    expect(headerOf(calls, 'POST /x/payments')).toMatch(/Idempotency-Key/i);
  });
});

// ---------------------------------------------------------------- suppliers
const bill = (over: Partial<BillOut> = {}): BillOut => ({
  id: 5,
  supplier_id: 2,
  supplier: 'Test Supplier A',
  invoice_no: 'INV-1',
  purchase_date: '2026-11-01',
  received_on: null,
  due_date: '2026-11-10',
  additional_charges_paise: 0,
  charges_note: null,
  bill_total_paise: 1000000,
  notes: null,
  voided: false,
  void_reason: null,
  paid_paise: 400000,
  allocated_paise: 0,
  outstanding_paise: 600000,
  status: 'overdue',
  overdue: true,
  ...over,
});
const account = (over: Partial<SupplierAccount> = {}): SupplierAccount => ({
  id: 2,
  name: 'Test Supplier A',
  phone: null,
  place: 'Hyderabad',
  notes: null,
  active: true,
  outstanding_paise: 600000,
  overdue_paise: 600000,
  bills_open: 1,
  advance_remaining_paise: 200000,
  net_paise: 400000,
  bills: [bill()],
  payments: [{ ...cashRow({ id: 7, amount_paise: 400000 }), purchase_id: 5, invoice_no: 'INV-1' }],
  advances: [{ ...cashRow({ id: 8, amount_paise: 200000 }), remaining_paise: 200000 }],
  allocations: [],
  ...over,
});

describe('Supplier account', () => {
  const page = (extra = {}) => {
    const api = stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /suppliers/2': { body: account() },
      ...extra,
    });
    renderApp(
      <Routes>
        <Route path="/suppliers/:id" element={<SupplierDetail />} />
      </Routes>,
      { route: '/suppliers/2' },
    );
    return api;
  };

  it('shows what we owe, what is overdue, the advance held and the net position', async () => {
    page();
    expect(await screen.findByRole('heading', { name: 'Test Supplier A' })).toBeInTheDocument();
    expect(screen.getByLabelText('We owe')).toHaveTextContent('₹6,000');
    expect(screen.getByLabelText('Advance held')).toHaveTextContent('₹2,000');
    expect(screen.getByLabelText('Net position')).toHaveTextContent('₹4,000');
    expect(screen.getByLabelText('Net position')).toHaveTextContent('We owe the supplier');
    expect(within(screen.getByRole('table', { name: 'Bills' })).getByText('OVERDUE')).toBeInTheDocument();
  });

  it('paying a bill defaults to the outstanding amount, caps it, and says it is not an expense', async () => {
    const user = userEvent.setup();
    const { calls } = page({ 'POST /purchases/5/payments': { status: 201, body: {} } });
    await user.click(await screen.findByRole('button', { name: 'Pay invoice INV-1' }));
    const dialog = await screen.findByRole('dialog', { name: 'Pay invoice INV-1' });
    expect(dialog).toHaveTextContent('not an expense');
    const amount = within(dialog).getByLabelText(/^Amount/);
    expect(amount).toHaveValue('6000');
    await user.clear(amount);
    await user.type(amount, '6000.01');
    await user.click(within(dialog).getByRole('button', { name: 'Record payment' }));
    expect(await within(dialog).findByText(/At most ₹6,000 can be entered/)).toBeInTheDocument();
    await user.clear(amount);
    await user.type(amount, '1500');
    await user.click(within(dialog).getByRole('button', { name: 'Record payment' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /purchases/5/payments')).toMatchObject({ amount_rupees: '1500' }),
    );
  });

  it('applying an advance limits the amount to the smaller of the advance left and the bill owed', async () => {
    const user = userEvent.setup();
    const { calls } = page({ 'POST /supplier-advances/8/allocations': { status: 201, body: {} } });
    await user.click(await screen.findByRole('button', { name: 'Apply to a bill' }));
    const dialog = await screen.findByRole('dialog', { name: 'Apply advance to a bill' });
    await user.type(within(dialog).getByLabelText(/^Amount/), '2000.01');
    await user.click(within(dialog).getByRole('button', { name: 'Apply' }));
    expect(await within(dialog).findByText(/At most ₹2,000/)).toBeInTheDocument();
    const amount = within(dialog).getByLabelText(/^Amount/);
    await user.clear(amount);
    await user.type(amount, '1200');
    await user.click(within(dialog).getByRole('button', { name: 'Apply' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /supplier-advances/8/allocations')).toEqual({
        purchase_id: 5,
        amount_rupees: '1200',
      }),
    );
  });

  it('an advance whose reply was lost is applied again with the same key, so it is applied once', async () => {
    const user = userEvent.setup();
    page({});
    await user.click(await screen.findByRole('button', { name: 'Apply to a bill' }));
    const dialog = await screen.findByRole('dialog', { name: 'Apply advance to a bill' });
    await user.type(within(dialog).getByLabelText(/^Amount/), '1200');
    const keys: (string | null)[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init?: RequestInit) => {
        keys.push(new Headers(init?.headers).get('Idempotency-Key'));
        throw new TypeError('Failed to fetch');
      }),
    );
    const apply = within(dialog).getByRole('button', { name: 'Apply' });
    await user.click(apply);
    expect(await within(dialog).findByText(/will not create a duplicate/)).toBeInTheDocument();
    await user.click(apply);
    await waitFor(() => expect(keys.length).toBeGreaterThanOrEqual(2));
    expect(keys[0]).toBeTruthy();
    expect(new Set(keys).size).toBe(1);
  });

  it('adding a bill needs an invoice number and a total', async () => {
    const user = userEvent.setup();
    const { calls } = page({ 'POST /purchases': { status: 201, body: {} } });
    await user.click(await screen.findByRole('button', { name: 'Add bill' }));
    const dialog = await screen.findByRole('dialog', { name: /Add bill/ });
    await user.click(within(dialog).getByRole('button', { name: 'Save bill' }));
    expect(await within(dialog).findByText('Enter the invoice number')).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/^Invoice number/), 'INV-9');
    await user.type(within(dialog).getByLabelText(/^Bill total/), '2500.75');
    await user.click(within(dialog).getByRole('button', { name: 'Save bill' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /purchases')).toMatchObject({
        supplier_id: 2,
        invoice_no: 'INV-9',
        bill_total_rupees: '2500.75',
      }),
    );
  });
});

// ---------------------------------------------------------------- workers and the salary ledger
const period = (over: Partial<SalaryPeriodOut> = {}): SalaryPeriodOut => ({
  id: 4,
  worker_id: 1,
  worker: 'Test Worker A',
  period: '2026-11',
  status: 'open',
  closed_at: null,
  base_paise: 2000000,
  bonus_paise: 100000,
  incentive_paise: 0,
  deduction_paise: 30000,
  recovered_paise: 200000,
  paid_paise: 1000000,
  cost_paise: 2070000,
  payable_paise: 1870000,
  outstanding_paise: 870000,
  ...over,
});

describe('Workers', () => {
  it('generating a month posts the period and reports what was created or skipped', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /workers': { body: { items: [], total: 0 } },
      'GET /salary-periods': { body: { items: [period()], total: 1 } },
      'POST /salary-periods/generate': {
        body: {
          created: [period()],
          existing: 1,
          skipped: [{ worker_id: 3, name: 'Test Worker Late', reason: 'no salary set for this month' }],
        },
      },
    });
    renderApp(<WorkersList />);
    await user.click(await screen.findByRole('tab', { name: 'Salary by month' }));
    const month = await screen.findByLabelText('Month', { selector: 'input' });
    fireEvent.change(month, { target: { value: '2026-11' } });
    await user.click(screen.getByRole('button', { name: /Generate this month/ }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /salary-periods/generate')).toEqual({ period: '2026-11' }),
    );
    expect(
      await screen.findByText(/Created 1, already there 1; skipped Test Worker Late/),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Test Worker A' })).toHaveAttribute('href', '/salary/4');
  });
});

describe('Salary month', () => {
  const detail = (over: Partial<SalaryPeriodDetail> = {}): SalaryPeriodDetail => ({
    ...period(),
    advance_outstanding_paise: 300000,
    adjustments: [
      {
        id: 1,
        kind: 'bonus',
        amount_paise: 100000,
        reason: 'Diwali',
        voided: false,
        void_reason: null,
        created_at: null,
      },
    ],
    recoveries: [cashRow({ id: 2, amount_paise: 200000, date: null })],
    payments: [cashRow({ id: 3, amount_paise: 1000000 })],
    ...over,
  });
  const page = (d: SalaryPeriodDetail) => {
    const api = stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /salary-periods/4': { body: d },
      'POST /salary-periods/4/payments': { status: 201, body: {} },
      'POST /salary-periods/4/close': { body: {} },
    });
    renderApp(
      <Routes>
        <Route path="/salary/:id" element={<SalaryPeriodPage />} />
      </Routes>,
      { route: '/salary/4' },
    );
    return api;
  };

  it('shows the derived figures, says the cost is the only salary expense, and pays up to the outstanding', async () => {
    const user = userEvent.setup();
    const { calls } = page(detail());
    expect(await screen.findByRole('heading', { name: /Test Worker A - 2026-11/ })).toBeInTheDocument();
    expect(screen.getByLabelText('Salary cost')).toHaveTextContent('₹20,700');
    expect(screen.getByLabelText('Salary cost')).toHaveTextContent('The only salary expense');
    expect(screen.getByLabelText('Outstanding')).toHaveTextContent('₹8,700');
    await user.click(screen.getByRole('button', { name: 'Pay salary' }));
    const dialog = await screen.findByRole('dialog', { name: 'Pay salary' });
    expect(dialog).toHaveTextContent('not an expense');
    expect(within(dialog).getByLabelText(/^Amount/)).toHaveValue('8700');
    await user.click(within(dialog).getByRole('button', { name: 'Record payment' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /salary-periods/4/payments')).toMatchObject({ amount_rupees: '8700' }),
    );
  });

  it('a bonus whose reply was lost is sent again with the same key, so it is recorded once', async () => {
    const user = userEvent.setup();
    page(detail());
    await user.click(await screen.findByRole('button', { name: 'Add bonus or deduction' }));
    const dialog = await screen.findByRole('dialog', { name: 'Bonus, incentive or deduction' });
    await user.type(within(dialog).getByLabelText(/^Amount/), '500');
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Diwali');
    const keys: (string | null)[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init?: RequestInit) => {
        keys.push(new Headers(init?.headers).get('Idempotency-Key'));
        throw new TypeError('Failed to fetch');
      }),
    );
    const save = within(dialog).getByRole('button', { name: 'Save' });
    await user.click(save);
    expect(await within(dialog).findByText(/will not create a duplicate/)).toBeInTheDocument();
    await user.click(save);
    await waitFor(() => expect(keys.length).toBeGreaterThanOrEqual(2));
    expect(keys[0]).toBeTruthy();
    expect(new Set(keys).size).toBe(1);
  });

  it('a closed month offers no change at all', async () => {
    page(detail({ status: 'closed', outstanding_paise: 0 }));
    expect(await screen.findByRole('heading', { name: /Test Worker A/ })).toBeInTheDocument();
    for (const name of ['Pay salary', 'Add bonus or deduction', 'Take back advance', 'Close month', 'Void']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
  });

  it('close asks for confirmation and posts', async () => {
    const user = userEvent.setup();
    const { calls } = page(detail({ outstanding_paise: 0 }));
    await user.click(await screen.findByRole('button', { name: 'Close month' }));
    const dialog = await screen.findByRole('dialog', { name: 'Close this month' });
    await user.click(within(dialog).getByRole('button', { name: 'Close month' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /salary-periods/4/close')).toBe(true));
  });
});

// ---------------------------------------------------------------- owner drawings
describe('Owner drawings', () => {
  it('records a drawing with its date and voids one with a reason', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /drawings': {
        body: { items: [cashRow({ id: 5, note: 'household' })], total: 1, total_paise: 100000 },
      },
      'POST /drawings': { status: 201, body: {} },
      'POST /drawings/5/void': { body: {} },
    });
    renderApp(<DrawingsPage />);
    expect(await screen.findByText('household')).toBeInTheDocument();
    expect(screen.getByLabelText('Total drawn')).toHaveTextContent('₹1,000');
    await user.click(screen.getByRole('button', { name: 'Record drawing' }));
    const dialog = await screen.findByRole('dialog', { name: 'Record owner drawing' });
    await user.type(within(dialog).getByLabelText(/^Amount/), '250');
    await user.click(within(dialog).getByRole('button', { name: 'Record drawing' }));
    await waitFor(() => expect(bodyOf(calls, 'POST /drawings')).toMatchObject({ amount_rupees: '250' }));
    expect(bodyOf(calls, 'POST /drawings')).toHaveProperty('drawn_on');
    await user.click(await screen.findByRole('button', { name: /Void the drawing of/ }));
    const confirm = await screen.findByRole('dialog', { name: 'Void' });
    await user.type(within(confirm).getByLabelText(/Reason for voiding/), 'entered twice');
    await user.click(within(confirm).getByRole('button', { name: 'Void' }));
    await waitFor(() => expect(bodyOf(calls, 'POST /drawings/5/void')).toEqual({ reason: 'entered twice' }));
  });
});
