import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { ToastProvider } from '../components/Toast';
import { chartPoints } from '../components/seriesCharts';
import { invalidateMoney } from '../api/hooks/invalidate';
import { dashboardAssistant, dashboardOwner, weeklySeries } from '../test/fixtures';
import { session, stubApi } from '../test/utils';
import Dashboard, { PROFIT_DEFINITION } from './Dashboard';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

let client: QueryClient;
function page() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client = queryClient;
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/']}>
        <ToastProvider>
          <AuthProvider>
            <Routes>
              <Route path="/" element={<Dashboard />} />
            </Routes>
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const owner = (dash = dashboardOwner()) => ({
  'GET /me': { body: session('owner') },
  'GET /dashboard': { body: dash },
});
const assistant = (dash = dashboardAssistant()) => ({
  'GET /me': { body: session('assistant') },
  'GET /dashboard': { body: dash },
});
const tile = (name: string) => screen.getByRole('region', { name });
const dashboardCalls = (calls: { key: string }[]) => calls.filter((c) => c.key === 'GET /dashboard').length;

describe('owner dashboard', () => {
  it('shows today, this month and the balances exactly as the API gave them', async () => {
    stubApi(owner());
    page();
    await screen.findByRole('region', { name: 'Profit this month' });

    expect(tile('Orders today')).toHaveTextContent('4');
    expect(tile('Billed today')).toHaveTextContent('₹6,500');
    expect(tile('Collected today')).toHaveTextContent('₹2,100');

    expect(tile('Billed this month')).toHaveTextContent('₹12,34,567');
    expect(tile('Collected this month')).toHaveTextContent('₹9,87,654');
    expect(tile('Margin this month')).toHaveTextContent('₹45,678');
    expect(tile('Scrap sold this month')).toHaveTextContent('₹7,800');
    expect(tile('Scrap sold this month')).toHaveTextContent('31.500 kg');
    expect(tile('Profit this month')).toHaveTextContent('₹53,478');

    expect(tile('Outstanding (customers owe)')).toHaveTextContent('₹24,680');
    expect(tile('Customer credit held')).toHaveTextContent('₹1,350');
    expect(tile('Orders with default rates to review')).toHaveTextContent('3');
    expect(tile('Scrap on hand')).toHaveTextContent('64.750 kg');
  });

  it('never adds the estimated unsold scrap to anything: it is not shown on the dashboard at all', async () => {
    stubApi(owner());
    page();
    await screen.findByRole('region', { name: 'Profit this month' });
    expect(screen.queryByText(/₹3,210/)).not.toBeInTheDocument();
    expect(screen.queryByText(/unsold/i)).not.toBeInTheDocument();
  });

  it('links the default-rates tile to the filtered orders list', async () => {
    stubApi(owner());
    page();
    await screen.findByRole('region', { name: 'Profit this month' });
    expect(within(tile('Orders with default rates to review')).getByRole('link')).toHaveAttribute(
      'href',
      '/orders?rates_source=default',
    );
  });

  it('explains the profit definition in a tooltip (hover, focus, click; Esc closes)', async () => {
    stubApi(owner());
    page();
    const user = userEvent.setup();
    const help = await screen.findByRole('button', { name: 'How profit is calculated' });
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    await user.click(help);
    expect(screen.getByRole('tooltip')).toHaveTextContent(PROFIT_DEFINITION);
    expect(screen.getByRole('tooltip')).toHaveTextContent('Estimated unsold scrap is never counted');
    expect(help).toHaveAttribute('aria-describedby', screen.getByRole('tooltip').id);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
    await user.unhover(help);
    await user.hover(help);
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
  });

  it('lists the top dues and recent orders with links to the customer and the order', async () => {
    stubApi(owner());
    page();
    const dues = await screen.findByRole('region', { name: 'Top dues' });
    expect(within(dues).getByRole('link', { name: 'Test Customer A' })).toHaveAttribute(
      'href',
      '/customers/7',
    );
    expect(dues).toHaveTextContent('₹950');
    expect(dues).toHaveTextContent('05-Oct-2026');
    const recent = screen.getByRole('region', { name: 'Recent orders' });
    expect(within(recent).getByRole('link', { name: '#12' })).toHaveAttribute('href', '/orders/5');
    expect(within(recent).getByRole('link', { name: 'Test Customer B' })).toHaveAttribute(
      'href',
      '/customers/8',
    );
    expect(recent).toHaveTextContent('₹1,450');
  });

  it('states the rounding rule', async () => {
    stubApi(owner());
    page();
    expect(
      await screen.findByText('Amounts are rounded to whole rupees (half-up, provisional)'),
    ).toBeInTheDocument();
  });
});

describe('charts', () => {
  it('maps the API series to chart points without changing any figure', () => {
    const rows = weeklySeries();
    const points = chartPoints(rows, 'week');
    expect(points).toHaveLength(8);
    expect(points[0]).toEqual({
      label: '07-Sep',
      range: '07-Sep-2026 to 13-Sep-2026',
      billed_paise: 100000,
      collected_paise: 70000,
      profit: 111,
    });
    expect(points.map((p) => p.billed_paise)).toEqual(rows.map((r) => r.billed_paise));
    expect(points.map((p) => p.profit)).toEqual(rows.map((r) => r.profit));
  });

  it('has a data table for each chart, hidden from view until "Show as table" is pressed', async () => {
    stubApi(owner());
    page();
    const user = userEvent.setup();
    const billed = await screen.findByRole('region', { name: 'Billed and collected per week' });
    // the table is in the page for screen readers even when the chart is showing
    const table = within(billed).getByRole('table', { name: 'Billed and collected per week' });
    expect(within(table).getAllByRole('row')).toHaveLength(9);
    expect(table).toHaveTextContent('07-Sep-2026 to 13-Sep-2026');
    expect(table).toHaveTextContent('₹1,000');
    expect(table).toHaveTextContent('₹5,600');
    expect(table.closest('.sr-only')).not.toBeNull();
    expect(within(billed).getByRole('img')).toHaveAccessibleName(/Bar chart of billed and collected/);

    await user.click(within(billed).getByRole('button', { name: 'Show as table' }));
    expect(table.closest('.sr-only')).toBeNull();
    expect(within(billed).queryByRole('img')).not.toBeInTheDocument();
    await user.click(within(billed).getByRole('button', { name: 'Show as chart' }));
    expect(within(billed).getByRole('img')).toBeInTheDocument();

    const profit = screen.getByRole('region', { name: 'Profit per week' });
    expect(within(profit).getByRole('table')).toHaveTextContent('₹888');
  });
});

describe('assistant dashboard', () => {
  it('shows exactly the allowed tiles and lists', async () => {
    stubApi(assistant());
    page();
    await screen.findByRole('region', { name: 'Billed today' });
    expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual([
      'Orders today',
      'Billed today',
      'Collected today',
      'Outstanding (customers owe)',
    ]);
    expect(tile('Billed today')).toHaveTextContent('₹6,500');
    expect(tile('Outstanding (customers owe)')).toHaveTextContent('₹24,680');
    expect(screen.getByRole('region', { name: 'Top dues' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Recent orders' })).toBeInTheDocument();
  });

  it('contains none of the owner words: margin, profit, scrap, credit, rates, unsold', async () => {
    stubApi(assistant());
    const { container } = page();
    await screen.findByRole('region', { name: 'Billed today' });
    await screen.findByRole('link', { name: '#12' });
    expect(container.textContent).not.toMatch(/margin|profit|scrap|credit|rates|unsold/i);
    expect(screen.queryByRole('button', { name: /profit/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument(); // no charts
  });

  it('does not draw owner data even if a response carried it', async () => {
    stubApi(assistant(dashboardOwner()));
    const { container } = page();
    await screen.findByRole('region', { name: 'Billed today' });
    await screen.findByRole('link', { name: '#12' });
    expect(container.textContent).not.toMatch(/margin|profit|scrap|credit|rates/i);
  });

  it('asks only for the session and the dashboard', async () => {
    const { calls } = stubApi(assistant());
    page();
    await screen.findByRole('link', { name: '#12' });
    expect(calls.map((c) => c.key).sort()).toEqual(['GET /dashboard', 'GET /me']);
  });
});

describe('states', () => {
  it('shows skeletons while loading, then replaces them', async () => {
    stubApi(owner());
    const { container } = page();
    expect(container.querySelectorAll('.skeleton').length).toBeGreaterThan(5);
    expect(screen.getByRole('region', { name: 'Billed today' })).toHaveAttribute('aria-busy', 'true');
    await screen.findByText('₹6,500');
    expect(container.querySelector('.skeleton')).toBeNull();
  });

  it('shows an error with Retry, and Retry loads the dashboard', async () => {
    let fail = true;
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /dashboard': () =>
        fail ? { status: 500, body: { detail: 'database is busy' } } : { body: dashboardOwner() },
    });
    page();
    const user = userEvent.setup();
    expect(await screen.findByRole('alert')).toHaveTextContent('database is busy');
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('₹6,500')).toBeInTheDocument();
    expect(dashboardCalls(calls)).toBe(2);
  });

  it('keeps the figures and shows a banner when a refresh fails', async () => {
    let fail = false;
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /dashboard': () =>
        fail ? { status: 500, body: { detail: 'try later' } } : { body: dashboardOwner() },
    });
    page();
    const user = userEvent.setup();
    await screen.findByText('₹6,500');
    fail = true;
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not refresh the dashboard: try later');
    expect(screen.getByText('₹6,500')).toBeInTheDocument();
  });

  it('shows empty states when there are no orders and no dues', async () => {
    stubApi(owner(dashboardOwner({ recent_orders: [], top_dues: [], rates_to_review: 0 })));
    page();
    expect(await screen.findByText('No orders yet')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'New order' })).toHaveAttribute('href', '/orders/new');
    expect(screen.getByText('Nobody owes anything')).toBeInTheDocument();
  });
});

describe('refresh', () => {
  it('refetches every 60 seconds', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const { calls } = stubApi(owner());
    page();
    await screen.findByText('₹6,500');
    expect(dashboardCalls(calls)).toBe(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(59_000);
    });
    expect(dashboardCalls(calls)).toBe(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_500);
    });
    await waitFor(() => expect(dashboardCalls(calls)).toBe(2));
  });

  it('refetches when a mutation elsewhere invalidates the money queries', async () => {
    let n = 0;
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /dashboard': () => ({
        body: dashboardOwner({ today: { orders: ++n, billed_paise: 650000, collected_paise: 210000 } }),
      }),
    });
    page();
    expect(
      await within(await screen.findByRole('region', { name: 'Orders today' })).findByText('1'),
    ).toBeInTheDocument();
    await act(async () => {
      await invalidateMoney(client);
    });
    await waitFor(() => expect(within(tile('Orders today')).getByText('2')).toBeInTheDocument());
    expect(dashboardCalls(calls)).toBe(2);
  });
});
