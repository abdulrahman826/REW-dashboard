import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import type { Dues } from '../../api/types';
import { customerDetail, customerItem, dueItem, payment, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import PaymentsPage from './PaymentsPage';

afterEach(() => vi.unstubAllGlobals());

function Probe() {
  const { pathname, search } = useLocation();
  return <output data-testid="url">{pathname + search}</output>;
}
function page(route = '/payments') {
  return renderApp(
    <>
      <Routes>
        <Route path="/payments" element={<PaymentsPage />} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}
const url = () => screen.getByTestId('url').textContent;
const owner = { 'GET /me': { body: session('owner') } };
const assistant = { 'GET /me': { body: session('assistant') } };

// the totals deliberately differ from anything the rows add up to: the tiles must show the API's figures
const dues = (over: Partial<Dues> = {}): Dues => ({
  items: [
    dueItem(),
    dueItem({
      customer_id: 8,
      name: 'Test Customer B',
      phone: null,
      credit_paise: 0,
      outstanding_paise: 40000,
      open_orders: 1,
      oldest_due_date: '2026-09-01',
    }),
  ],
  total: 12,
  total_outstanding_paise: 123456,
  total_credit_paise: 78900,
  ...over,
});
const base = {
  'GET /reference': { body: reference },
  'GET /dues': { body: dues() },
  'GET /payments': { body: { items: [], total: 0 } },
  'GET /customers': { body: { items: [customerItem()], total: 1 } },
};
const callsOf = (calls: { key: string; url: string }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => new URL(c.url, 'http://x').searchParams);
const bodies = (calls: { key: string; init?: RequestInit }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => JSON.parse(String(c.init?.body ?? 'null')) as unknown);

describe('Dues tab', () => {
  it('is the default tab; the tiles show the API totals exactly', async () => {
    stubApi({ ...owner, ...base });
    page();
    expect(screen.getByRole('tab', { name: 'Dues' })).toHaveAttribute('aria-selected', 'true');
    const outstanding = await screen.findByRole('region', { name: 'Total outstanding' });
    expect(outstanding).toHaveTextContent('₹1,234.56');
    expect(outstanding).toHaveTextContent('12 customers owe money');
    const credit = screen.getByRole('region', { name: 'Total credit' });
    expect(credit).toHaveTextContent('₹789');
    expect(credit).toHaveTextContent('all customers');
    expect(credit).toHaveTextContent('Not subtracted from outstanding');
    // no net or combined figure anywhere on the page
    expect(document.body.textContent).not.toMatch(/₹444\.56|₹2,023\.56|\bnet\b/i);
  });

  it('lists customers with the contract columns and a link to each customer', async () => {
    stubApi({ ...owner, ...base });
    page();
    const link = await screen.findByRole('link', { name: 'Test Customer A' });
    expect(link).toHaveAttribute('href', '/customers/7');
    const row = link.closest('tr')!;
    expect(
      within(row)
        .getAllByRole('cell')
        .slice(0, 6)
        .map((c) => c.textContent),
    ).toEqual(['Test Customer A', '000 111', '2', '05-Oct-2026', '₹950', '₹300']);
    for (const h of ['Customer', 'Phone', 'Open orders', 'Oldest due', 'Outstanding', 'Credit']) {
      expect(screen.getByRole('columnheader', { name: h })).toBeInTheDocument();
    }
  });

  it('Apply credit is offered only on rows that hold credit (they all owe something)', async () => {
    stubApi({ ...owner, ...base });
    page();
    await screen.findByRole('link', { name: 'Test Customer A' });
    expect(screen.getAllByRole('button', { name: /^Record payment/ })).toHaveLength(2);
    expect(screen.getAllByRole('button', { name: /^Apply credit/ })).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Apply credit for Test Customer A' })).toBeInTheDocument();
  });

  it('Apply credit confirms with the exact amount, calls the API once and refreshes the dues', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      ...base,
      'POST /customers/7/apply-credit': { body: { applied_paise: 30000, payments: [payment({ id: 9 })] } },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Apply credit for Test Customer A' }));
    const dialog = await screen.findByRole('dialog', { name: 'Apply credit' });
    expect(dialog).toHaveTextContent(
      "Move ₹300 of credit onto this customer's oldest open orders. Total collected does not change.",
    );
    const before = callsOf(calls, 'GET /dues').length;
    await user.click(within(dialog).getByRole('button', { name: 'Apply credit' }));
    await waitFor(() => expect(bodies(calls, 'POST /customers/7/apply-credit')).toHaveLength(1));
    await waitFor(() => expect(callsOf(calls, 'GET /dues').length).toBeGreaterThan(before));
  });

  it('Record payment opens the shared dialog for that customer (oldest orders first) and refreshes the dues', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      ...base,
      'POST /payments': {
        status: 201,
        body: { payments: [payment({ id: 5, amount_paise: 95000 })], credit_created_paise: 0 },
      },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Record payment for Test Customer A' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add payment' });
    expect(dialog).toHaveTextContent('Test Customer A');
    await user.type(within(dialog).getByLabelText(/Amount received/), '950');
    const before = callsOf(calls, 'GET /dues').length;
    await user.click(within(dialog).getByRole('button', { name: 'Save payment' }));
    expect(await screen.findByRole('dialog', { name: 'Payment recorded' })).toBeInTheDocument();
    const [sent] = bodies(calls, 'POST /payments') as Record<string, unknown>[];
    expect(sent).toMatchObject({ customer_id: 7, amount_rupees: 950, job_id: null });
    await waitFor(() => expect(callsOf(calls, 'GET /dues').length).toBeGreaterThan(before));
  });

  it('the owner has Export Excel, the assistant does not', async () => {
    const user = userEvent.setup();
    const create = vi.fn(() => 'blob:dues');
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const { calls } = stubApi({
      ...owner,
      ...base,
      'GET /export/dues.xlsx': {
        body: 'x',
        headers: { 'Content-Disposition': 'attachment; filename=dues-20261022.xlsx' },
      },
    });
    const first = page();
    await user.click(await screen.findByRole('button', { name: 'Export Excel' }));
    expect(await screen.findByText('Downloaded dues-20261022.xlsx')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'GET /export/dues.xlsx')).toBe(true);
    click.mockRestore();
    first.unmount();

    stubApi({ ...assistant, ...base });
    page();
    await screen.findByRole('link', { name: 'Test Customer A' });
    expect(screen.queryByRole('button', { name: /export/i })).not.toBeInTheDocument();
  });

  it('empty: nobody owes anything, the credit tile is still shown', async () => {
    stubApi({
      ...owner,
      ...base,
      'GET /dues': {
        body: dues({ items: [], total: 0, total_outstanding_paise: 0, total_credit_paise: 50000 }),
      },
    });
    page();
    expect(await screen.findByText('Nobody owes anything')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Total credit' })).toHaveTextContent('₹500');
    expect(screen.getByRole('region', { name: 'Total outstanding' })).toHaveTextContent('₹0');
  });

  it('error with Retry', async () => {
    const user = userEvent.setup();
    let fail = true;
    stubApi({
      ...owner,
      ...base,
      'GET /dues': () => (fail ? { status: 500, body: { detail: 'boom' } } : { body: dues() }),
    });
    page();
    expect(await screen.findByText('Could not load the dues')).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('link', { name: 'Test Customer A' })).toBeInTheDocument();
  });

  it('pages with the URL and sends limit and offset', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ ...owner, ...base, 'GET /dues': { body: dues({ total: 60 }) } });
    page();
    await screen.findByRole('link', { name: 'Test Customer A' });
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(url()).toBe('/payments?offset=25'));
    await waitFor(() =>
      expect(Object.fromEntries(callsOf(calls, 'GET /dues').at(-1)!)).toEqual({ limit: '25', offset: '25' }),
    );
  });
});

describe('History tab', () => {
  const history = [
    payment({ id: 1 }),
    payment({ id: 2, amount_paise: 7500, voided: true, void_reason: 'entered twice', paid_on: '2026-10-18' }),
    payment({
      id: 3,
      customer_id: 8,
      customer: 'Test Customer B',
      job_id: null,
      order_no: null,
      amount_paise: 30000,
    }),
  ];
  const withHistory = { ...base, 'GET /payments': { body: { items: history, total: 3 } } };

  it('switching tabs writes the tab to the URL', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, ...withHistory });
    page();
    await screen.findByRole('link', { name: 'Test Customer A' });
    await user.click(screen.getByRole('tab', { name: 'History' }));
    await waitFor(() => expect(url()).toBe('/payments?tab=history'));
    expect(await screen.findByRole('table', { name: 'Payment history' })).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Dues' }));
    await waitFor(() => expect(url()).toBe('/payments'));
  });

  it('reads the filters from the URL (?tab=history&customer=...) and sends them to the API', async () => {
    const { calls } = stubApi({ ...owner, ...withHistory, 'GET /customers/7': { body: customerDetail() } });
    page('/payments?tab=history&customer=7&from=2026-10-01&to=2026-10-31&voided=1&limit=50&offset=50');
    expect(screen.getByRole('tab', { name: 'History' })).toHaveAttribute('aria-selected', 'true');
    await screen.findByRole('table', { name: 'Payment history' });
    expect(await screen.findByText('Test Customer A', { selector: '.chip' })).toBeInTheDocument();
    expect(screen.getByLabelText('Include voided payments')).toBeChecked();
    expect(screen.getByLabelText('From date')).toHaveValue('2026-10-01');
    expect(screen.getByLabelText('To date')).toHaveValue('2026-10-31');
    expect(Object.fromEntries(callsOf(calls, 'GET /payments').at(-1)!)).toEqual({
      customer_id: '7',
      start: '2026-10-01',
      end: '2026-11-01',
      include_voided: 'true',
      limit: '50',
      offset: '50',
    });
  });

  it('picking a customer filters by id; Clear customer and Clear filters undo it', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, ...withHistory, 'GET /customers/7': { body: customerDetail() } });
    page('/payments?tab=history');
    await screen.findByRole('table', { name: 'Payment history' });
    await user.type(screen.getByLabelText('Customer'), 'Test');
    await user.click(await screen.findByRole('option', { name: /Test Customer A/ }));
    await waitFor(() => expect(url()).toBe('/payments?tab=history&customer=7'));
    expect(await screen.findByText('Test Customer A', { selector: '.chip' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Clear customer' }));
    await waitFor(() => expect(url()).toBe('/payments?tab=history'));
    await user.click(screen.getByLabelText('Include voided payments'));
    await waitFor(() => expect(url()).toBe('/payments?tab=history&voided=1'));
    await user.click(screen.getByRole('button', { name: 'Clear filters' }));
    await waitFor(() => expect(url()).toBe('/payments?tab=history'));
  });

  it('shows voided payments struck through with their reason, with links to customer and order', async () => {
    stubApi({ ...owner, ...withHistory });
    page('/payments?tab=history&voided=1');
    const table = await screen.findByRole('table', { name: 'Payment history' });
    const voided = within(table).getByText('18-Oct-2026').closest('tr')!;
    expect(voided.querySelectorAll('.struck').length).toBeGreaterThanOrEqual(4);
    expect(voided).toHaveTextContent('VOIDED');
    expect(voided).toHaveTextContent('entered twice');
    expect(within(voided).queryByRole('button', { name: 'Void' })).not.toBeInTheDocument();
    const live = within(table).getAllByText('RECORDED');
    expect(live).toHaveLength(2);
    expect(within(table).getAllByRole('link', { name: 'Test Customer A' })[0]).toHaveAttribute(
      'href',
      '/customers/7',
    );
    expect(within(table).getAllByRole('link', { name: 'Order #12' })[0]).toHaveAttribute('href', '/orders/5');
    expect(within(table).getByText('Customer credit')).toBeInTheDocument();
  });

  it('owner Void needs a reason, sends it, and the lists refresh', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      ...withHistory,
      'POST /payments/1/void': { body: payment({ id: 1, voided: true, void_reason: 'wrong customer' }) },
    });
    page('/payments?tab=history');
    const table = await screen.findByRole('table', { name: 'Payment history' });
    const row = within(table)
      .getAllByRole('row')
      .find((r) => r.textContent?.includes('21-Oct-2026'))!;
    await user.click(within(row).getByRole('button', { name: 'Void' }));
    const dialog = await screen.findByRole('dialog', { name: 'Void payment' });
    const confirm = within(dialog).getByRole('button', { name: 'Void payment' });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Reason for voiding/), '   ');
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Reason for voiding/), 'wrong customer');
    expect(confirm).toBeEnabled();
    const before = callsOf(calls, 'GET /payments').length;
    await user.click(confirm);
    await waitFor(() =>
      expect(bodies(calls, 'POST /payments/1/void')).toEqual([{ reason: 'wrong customer' }]),
    );
    expect(await screen.findByText('Payment voided')).toBeInTheDocument();
    await waitFor(() => expect(callsOf(calls, 'GET /payments').length).toBeGreaterThan(before));
  });

  it('the assistant sees no Void and no Export Excel', async () => {
    stubApi({ ...assistant, ...withHistory });
    page('/payments?tab=history');
    await screen.findByRole('table', { name: 'Payment history' });
    expect(screen.queryByRole('button', { name: 'Void' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /export/i })).not.toBeInTheDocument();
  });

  it('owner Export Excel carries the current filters', async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      'URL',
      Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }),
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const { calls } = stubApi({
      ...owner,
      ...withHistory,
      'GET /customers/7': { body: customerDetail() },
      'GET /export/payments.xlsx': {
        body: 'x',
        headers: { 'Content-Disposition': 'attachment; filename=payments-20261022.xlsx' },
      },
    });
    page('/payments?tab=history&customer=7&from=2026-10-01&to=2026-10-31&voided=1&offset=25');
    await user.click(await screen.findByRole('button', { name: 'Export Excel' }));
    await screen.findByText('Downloaded payments-20261022.xlsx');
    expect(Object.fromEntries(callsOf(calls, 'GET /export/payments.xlsx').at(-1)!)).toEqual({
      customer_id: '7',
      start: '2026-10-01',
      end: '2026-11-01',
      include_voided: 'true',
    });
    click.mockRestore();
  });

  it('empty history, and empty with filters offers Clear filters', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, ...base });
    const first = page('/payments?tab=history');
    expect(await screen.findByText('No payments recorded yet')).toBeInTheDocument();
    first.unmount();
    page('/payments?tab=history&voided=1');
    expect(await screen.findByText('No payments match these filters')).toBeInTheDocument();
    await user.click(screen.getAllByRole('button', { name: 'Clear filters' }).at(-1)!);
    await waitFor(() => expect(url()).toBe('/payments?tab=history'));
  });

  it('error with Retry', async () => {
    const user = userEvent.setup();
    let fail = true;
    stubApi({
      ...owner,
      ...base,
      'GET /payments': () =>
        fail ? { status: 500, body: { detail: 'boom' } } : { body: { items: history, total: 3 } },
    });
    page('/payments?tab=history');
    expect(await screen.findByText('Could not load the payments')).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('table', { name: 'Payment history' })).toBeInTheDocument();
  });
});
