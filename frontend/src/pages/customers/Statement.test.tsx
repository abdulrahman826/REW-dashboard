import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { customerDetail, payment, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import Statement, { statementPeriod } from './Statement';

beforeEach(() => vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 9, 22, 10, 0, 0) }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Probe() {
  const { search } = useLocation();
  return <output data-testid="search">{search}</output>;
}
function page(route = '/print/statement/7') {
  return renderApp(
    <>
      <Routes>
        <Route path="/print/statement/:id" element={<Statement />} />
        <Route path="/customers/:id" element={<p>customer page</p>} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}
const routes = (extra: Parameters<typeof stubApi>[0] = {}) => ({
  'GET /me': { body: session('owner') },
  'GET /reference': {
    body: { ...reference, business: { ...reference.business, quote_footer: 'Quotation footer text' } },
  },
  'GET /customers/7': { body: customerDetail() },
  'GET /payments': {
    body: {
      items: [
        payment(),
        payment({ id: 2, job_id: null, order_no: null, amount_paise: 30000, paid_on: '2026-10-19' }),
      ],
      total: 2,
    },
  },
  ...extra,
});
const paymentCalls = (calls: { key: string; url: string }[]) =>
  calls.filter((c) => c.key === 'GET /payments').map((c) => new URL(c.url, 'http://x').searchParams);

describe('statementPeriod', () => {
  it('defaults to the last 90 days up to today and ignores junk', () => {
    expect(statementPeriod(new URLSearchParams(''), '2026-10-22')).toEqual({
      from: '2026-07-24',
      to: '2026-10-22',
    });
    expect(statementPeriod(new URLSearchParams('from=2026-01-01&to=2026-02-01'), '2026-10-22')).toEqual({
      from: '2026-01-01',
      to: '2026-02-01',
    });
    expect(statementPeriod(new URLSearchParams('from=x&to=2026-02-30'), '2026-10-22')).toEqual({
      from: '2026-07-24',
      to: '2026-10-22',
    });
  });
});

describe('print statement', () => {
  it('prints the business header, customer, the four balances, open orders and the period payments', async () => {
    const { calls } = stubApi(routes());
    page();
    const sheet = await screen.findByRole('article', { name: 'Statement' });
    await within(sheet).findByText('19-Oct-2026');
    expect(within(sheet).getByText('Test Workshop')).toBeInTheDocument();
    expect(within(sheet).getByText('1 Test Road')).toBeInTheDocument();
    expect(within(sheet).getByRole('heading', { name: 'Statement of account' })).toBeInTheDocument();
    expect(sheet).toHaveTextContent('Test Customer A');
    expect(sheet).toHaveTextContent('Payments from 24-Jul-2026 to 22-Oct-2026');

    const balances = within(sheet).getByRole('table', { name: 'Balances' });
    expect(
      within(balances)
        .getAllByRole('row')
        .map((r) => r.textContent),
    ).toEqual(['Invoiced₹3,450', 'Collected₹2,500', 'Outstanding₹950', 'Credit₹300']);
    expect(sheet.textContent).not.toMatch(/₹650|₹1,250/);

    const open = within(sheet).getByRole('table', { name: 'Open orders' });
    expect(open).toHaveTextContent('#12');
    expect(open).toHaveTextContent('₹1,450');
    expect(open).toHaveTextContent('₹950');
    const pay = within(sheet).getByRole('table', { name: 'Payments in this period' });
    expect(pay).toHaveTextContent('Order #12');
    expect(pay).toHaveTextContent('Customer credit');
    expect(sheet).toHaveTextContent('Voided payments are not listed');

    // the period goes to the API as an exclusive end
    const q = paymentCalls(calls).at(-1)!;
    expect(Object.fromEntries(q)).toEqual({
      customer_id: '7',
      start: '2026-07-24',
      end: '2026-10-23',
      limit: '1000',
    });
  });

  it('shows money refunded or kept, so that the balances add up', async () => {
    stubApi(
      routes({
        'GET /customers/7': { body: customerDetail({ refunded_paise: 20000, forfeited_paise: 5000 }) },
      }),
    );
    page();
    const balances = await screen.findByRole('table', { name: 'Balances' });
    expect(balances).toHaveTextContent('Refunded₹200');
    expect(balances).toHaveTextContent('Credit kept₹50');
  });

  it('never prints owner-only figures or the quotation footer', async () => {
    stubApi(routes());
    page();
    const sheet = await screen.findByRole('article', { name: 'Statement' });
    await within(sheet).findByText('19-Oct-2026');
    expect(sheet.textContent).not.toMatch(/margin|profit|scrap|sheet cost|₹628|₹822|₹57/i);
    expect(sheet).not.toHaveTextContent('Quotation footer text');
  });

  it('controls and toolbar are no-print; changing the dates changes the URL and the request', async () => {
    const { calls } = stubApi(routes());
    page();
    const sheet = await screen.findByRole('article', { name: 'Statement' });
    await within(sheet).findByText('19-Oct-2026');
    expect(screen.getByRole('button', { name: 'Print' })).toHaveClass('no-print');
    expect(screen.getByRole('link', { name: 'Back to customer' }).closest('.no-print')).not.toBeNull();
    expect(screen.getByLabelText('From date').closest('.no-print')).not.toBeNull();
    expect(sheet.closest('.no-print')).toBeNull();

    fireEvent.change(screen.getByLabelText('From date'), { target: { value: '2026-10-01' } });
    await waitFor(() =>
      expect(screen.getByTestId('search').textContent).toBe('?from=2026-10-01&to=2026-10-22'),
    );
    await waitFor(() => expect(paymentCalls(calls).at(-1)!.get('start')).toBe('2026-10-01'));
    expect(screen.getByLabelText('From date')).toHaveValue('2026-10-01');
  });

  it('prints through window.print', async () => {
    const user = userEvent.setup();
    const print = vi.fn();
    vi.stubGlobal('print', print);
    stubApi(routes());
    page();
    await user.click(await screen.findByRole('button', { name: 'Print' }));
    expect(print).toHaveBeenCalledTimes(1);
  });

  it('a reversed period shows a message and asks the API for nothing', async () => {
    const { calls } = stubApi(routes());
    page('/print/statement/7?from=2026-10-10&to=2026-10-01');
    expect(await screen.findByText('The From date must not be after the To date')).toBeInTheDocument();
    expect(screen.getByText('Choose a valid period to list the payments.')).toBeInTheDocument();
    expect(paymentCalls(calls)).toHaveLength(0);
  });

  it('empty period and an over-long list say so', async () => {
    stubApi(routes({ 'GET /payments': { body: { items: [], total: 0 } } }));
    const first = page();
    expect(await screen.findByText('No payments in this period')).toBeInTheDocument();
    first.unmount();
    stubApi(routes({ 'GET /payments': { body: { items: [payment()], total: 1500 } } }));
    page();
    expect(await screen.findByText(/Only the first 1 of 1500 payments are listed/)).toBeInTheDocument();
  });

  it('unknown customer is the not-found page', async () => {
    stubApi(routes({ 'GET /customers/7': { status: 404, body: { detail: 'not found' } } }));
    page();
    expect(await screen.findByText('Page not found')).toBeInTheDocument();
  });
});
