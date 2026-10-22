import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { reference, reportDaily, reportSummary, seriesRow } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import ReportPrint from './ReportPrint';
import ReportsPage from './ReportsPage';

beforeEach(() => vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 9, 22, 10, 0, 0) }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Probe() {
  const { pathname, search } = useLocation();
  return <output data-testid="url">{pathname + search}</output>;
}
function screenPage(route: string) {
  return renderApp(
    <>
      <Routes>
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/print/report" element={<p>print page</p>} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}
const url = () => screen.getByTestId('url').textContent;

const series = [
  seriesRow({ period_start: '2026-10-19', period_end: '2026-10-20', billed_paise: 111100, profit: 1234 }),
  seriesRow({ period_start: '2026-10-20', period_end: '2026-10-21', billed_paise: 222200, profit: 2345 }),
  seriesRow({
    period_start: '2026-10-21',
    period_end: '2026-10-22',
    billed_paise: 0,
    collected_paise: 0,
    orders: 0,
    profit: 0,
    margin: 0,
    scrap_sold_paise: 0,
  }),
];
const base = (extra: Parameters<typeof stubApi>[0] = {}) => ({
  'GET /me': { body: session('owner') },
  'GET /reference': { body: reference },
  'GET /reports/summary': { body: reportSummary() },
  'GET /reports/series': { body: series },
  'GET /reports/daily': { body: reportDaily({ date: '2026-10-22' }) },
  ...extra,
});
const params = (calls: { key: string; url: string }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => Object.fromEntries(new URL(c.url, 'http://x').searchParams));
const tile = (name: string) => screen.getByRole('region', { name });

describe('Reports: Daily', () => {
  it('is the default tab: today, with the API summary and the orders, payments and scrap sales of the day', async () => {
    const { calls } = stubApi(base());
    screenPage('/reports');
    expect(screen.getByRole('tab', { name: 'Daily' })).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('region', { name: 'Billed' })).toHaveTextContent('₹12,34,567');
    expect(params(calls, 'GET /reports/daily')).toEqual([{ date: '2026-10-22' }]);
    expect(calls.some((c) => c.key === 'GET /reports/series')).toBe(false);

    expect(tile('Orders')).toHaveTextContent('14');
    expect(tile('Collected')).toHaveTextContent('₹9,87,654');
    expect(tile('Outstanding now')).toHaveTextContent('₹24,680');
    expect(tile('Customer credit now')).toHaveTextContent('₹1,350');
    expect(tile('Margin on billed orders')).toHaveTextContent('₹45,678');
    expect(tile('Scrap sold (realized)')).toHaveTextContent('₹7,800');
    expect(tile('Scrap sold (realized)')).toHaveTextContent('31.500 kg');
    expect(tile('Profit')).toHaveTextContent('₹53,478');
    expect(tile('Estimated unsold scrap')).toHaveTextContent('₹3,210');
    expect(tile('Estimated unsold scrap')).toHaveTextContent('NOT counted in profit');
    expect(tile('Scrap on hand')).toHaveTextContent('64.750 kg');

    expect(
      within(screen.getByRole('table', { name: 'Orders of the day' })).getByRole('link', { name: '#12' }),
    ).toHaveAttribute('href', '/orders/5');
    expect(screen.getByRole('table', { name: 'Payments of the day' })).toHaveTextContent('₹500');
    expect(screen.getByRole('table', { name: 'Scrap sales of the day' })).toHaveTextContent('Test Buyer');
    expect(screen.getByRole('table', { name: 'Scrap sales of the day' })).toHaveTextContent('12.500 kg');
  });

  it('changing the day updates the URL and the request', async () => {
    const { calls } = stubApi(base());
    screenPage('/reports');
    await screen.findByRole('region', { name: 'Billed' });
    fireEvent.change(screen.getByLabelText('Day'), { target: { value: '2026-10-15' } });
    await waitFor(() => expect(url()).toBe('/reports?date=2026-10-15'));
    await waitFor(() => expect(params(calls, 'GET /reports/daily').at(-1)).toEqual({ date: '2026-10-15' }));
  });

  it('shows a day with nothing in it as empty lists', async () => {
    stubApi(
      base({ 'GET /reports/daily': { body: reportDaily({ orders: [], payments: [], scrap_sales: [] }) } }),
    );
    screenPage('/reports');
    expect(await screen.findByText('No orders on this day')).toBeInTheDocument();
    expect(screen.getByText('No payments on this day')).toBeInTheDocument();
    expect(screen.getByText('No scrap sold on this day')).toBeInTheDocument();
  });
});

describe('Reports: Weekly, Monthly, Custom', () => {
  it('weekly: 7 days from the Monday of this week, per day', async () => {
    const { calls } = stubApi(base());
    screenPage('/reports?tab=weekly');
    expect(await screen.findByRole('table', { name: 'Report by day' })).toBeInTheDocument();
    expect(params(calls, 'GET /reports/summary')).toEqual([{ start: '2026-10-19', end: '2026-10-26' }]);
    expect(params(calls, 'GET /reports/series')).toEqual([
      { granularity: 'day', start: '2026-10-19', end: '2026-10-26' },
    ]);
  });

  it('monthly: the calendar month, per week; table cells are the API rows', async () => {
    const { calls } = stubApi(base());
    screenPage('/reports?tab=monthly&month=2026-09');
    const table = await screen.findByRole('table', { name: 'Report by week' });
    expect(params(calls, 'GET /reports/series')).toEqual([
      { granularity: 'week', start: '2026-09-01', end: '2026-10-01' },
    ]);
    const rows = within(table).getAllByRole('row');
    expect(rows).toHaveLength(4);
    expect(rows[1]).toHaveTextContent('19-Oct-2026');
    expect(rows[1]).toHaveTextContent('₹1,111');
    expect(rows[1]).toHaveTextContent('₹1,234');
    expect(rows[2]).toHaveTextContent('₹2,222');
    expect(rows[2]).toHaveTextContent('₹2,345');
    expect(screen.getByRole('img', { name: /Bar chart of billed and collected/ })).toBeInTheDocument();
  });

  it('custom: the To date is inclusive; granularity comes from the select; the URL carries it all', async () => {
    const { calls } = stubApi(base());
    screenPage('/reports?tab=custom&from=2026-10-01&to=2026-10-31&gran=month');
    await screen.findByRole('table', { name: 'Report by month' });
    expect(params(calls, 'GET /reports/series')).toEqual([
      { granularity: 'month', start: '2026-10-01', end: '2026-11-01' },
    ]);
    expect(screen.getByLabelText('Group by')).toHaveValue('month');
    expect(screen.getByText('01-Oct-2026 to 31-Oct-2026')).toBeInTheDocument();
  });

  it('custom: a reversed range shows a message and asks for nothing', async () => {
    const { calls } = stubApi(base());
    screenPage('/reports?tab=custom&from=2026-10-20&to=2026-10-10');
    expect(await screen.findByRole('alert')).toHaveTextContent('The From date must not be after the To date');
    expect(calls.filter((c) => c.key.startsWith('GET /reports'))).toEqual([]);
    expect(screen.getByRole('button', { name: 'Export Excel' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Print' })).toBeDisabled();
  });

  it('switching tabs writes the tab to the URL', async () => {
    stubApi(base());
    screenPage('/reports');
    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', { name: 'Monthly' }));
    expect(url()).toBe('/reports?tab=monthly');
    await user.click(screen.getByRole('tab', { name: 'Daily' }));
    expect(url()).toBe('/reports');
  });

  it('shows an empty state for an empty series', async () => {
    stubApi(base({ 'GET /reports/series': { body: [] } }));
    screenPage('/reports?tab=weekly');
    expect(await screen.findByText('Nothing in this period')).toBeInTheDocument();
  });

  it('shows an error with Retry, and Retry loads the report', async () => {
    let fail = true;
    stubApi(
      base({
        'GET /reports/summary': () =>
          fail ? { status: 500, body: { detail: 'report failed' } } : { body: reportSummary() },
      }),
    );
    screenPage('/reports?tab=weekly');
    const user = userEvent.setup();
    expect(await screen.findByRole('alert')).toHaveTextContent('report failed');
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('region', { name: 'Billed' })).toBeInTheDocument();
  });
});

describe('definitions and footer', () => {
  it('has a collapsible "How these numbers are calculated" panel with the D-1 and D-2 definitions', async () => {
    stubApi(base());
    screenPage('/reports');
    const panel = (await screen.findByText('How these numbers are calculated')).closest('details');
    expect(panel).not.toBeNull();
    expect(panel).not.toHaveAttribute('open');
    for (const term of [
      'Billed',
      'Collected',
      'Outstanding now',
      'Customer credit now',
      'Margin on billed orders',
      'Scrap sold (realized)',
      'Estimated unsold scrap',
      'Profit',
    ]) {
      expect(within(panel as HTMLElement).getByText(term, { selector: 'dt' })).toBeInTheDocument();
    }
    expect(panel).toHaveTextContent('An unpaid bill adds nothing here');
    expect(panel).toHaveTextContent('never added to profit');
    expect(panel).toHaveTextContent('Margin on the billed orders plus the scrap sold in the period');
  });

  it('states the rounding rule under the figures', async () => {
    stubApi(base());
    screenPage('/reports');
    await screen.findByRole('region', { name: 'Billed' });
    expect(
      screen.getAllByText(/Amounts are rounded to whole rupees \(half-up, provisional\)/).length,
    ).toBeGreaterThan(0);
  });
});

describe('Export Excel and Print', () => {
  it('Export Excel asks for /export/report.xlsx with start, end and granularity and saves under the server filename', async () => {
    const create = vi.fn(() => 'blob:report');
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const { calls } = stubApi(
      base({
        'GET /export/report.xlsx': {
          body: 'xlsx',
          headers: { 'Content-Disposition': 'attachment; filename=report-20261022.xlsx' },
        },
      }),
    );
    screenPage('/reports?tab=custom&from=2026-10-01&to=2026-10-31&gran=week');
    const user = userEvent.setup();
    await screen.findByRole('table', { name: 'Report by week' });
    await user.click(screen.getByRole('button', { name: 'Export Excel' }));
    expect(await screen.findByText('Downloaded report-20261022.xlsx')).toBeInTheDocument();
    expect(params(calls, 'GET /export/report.xlsx')).toEqual([
      { start: '2026-10-01', end: '2026-11-01', granularity: 'week' },
    ]);
    expect(click).toHaveBeenCalledTimes(1);
    click.mockRestore();
  });

  it('Print links to the print route with the same API range', async () => {
    stubApi(base());
    screenPage('/reports?tab=monthly&month=2026-09');
    await screen.findByRole('table', { name: 'Report by week' });
    expect(screen.getByRole('link', { name: 'Print' })).toHaveAttribute(
      'href',
      '/print/report?start=2026-09-01&end=2026-10-01&granularity=week',
    );
  });
});

describe('print route', () => {
  it('shows the same numbers as the screen for the same data', async () => {
    stubApi(base());
    screenPage('/reports?tab=weekly');
    await screen.findByRole('table', { name: 'Report by day' });
    const onScreen = {
      figures: Array.from(document.querySelectorAll('.tiles[aria-label="Summary"] .tile')).map((t) => [
        t.querySelector('.tile-label')?.textContent,
        t.querySelector('.tile-value')?.textContent,
      ]),
      rows: Array.from(screen.getByRole('table', { name: 'Report by day' }).querySelectorAll('tbody tr')).map(
        (r) => r.textContent,
      ),
    };
    expect(onScreen.figures).toHaveLength(10);
    cleanup();

    stubApi(base());
    renderApp(<ReportPrint />, { route: '/print/report?start=2026-10-19&end=2026-10-26&granularity=day' });
    const sheet = await screen.findByRole('article', { name: 'Report' });
    await within(sheet).findByRole('table', { name: 'Report by day' });
    const printed = {
      figures: Array.from(
        within(sheet).getByRole('table', { name: 'Summary' }).querySelectorAll('tbody tr'),
      ).map((r) => [r.querySelector('th')?.textContent, r.querySelector('td.num')?.textContent]),
      rows: Array.from(
        within(sheet).getByRole('table', { name: 'Report by day' }).querySelectorAll('tbody tr'),
      ).map((r) => r.textContent),
    };
    expect(printed.figures).toEqual(onScreen.figures);
    expect(printed.rows).toEqual(onScreen.rows);
  });

  it('has the business header, the period, the unsold-scrap warning and the rounding footer; no navigation', async () => {
    stubApi(base());
    renderApp(<ReportPrint />, { route: '/print/report?start=2026-10-01&end=2026-11-01&granularity=week' });
    const sheet = await screen.findByRole('article', { name: 'Report' });
    await within(sheet).findByRole('table', { name: 'Report by week' });
    expect(within(sheet).getByText('Test Workshop')).toBeInTheDocument();
    expect(within(sheet).getByText('1 Test Road')).toBeInTheDocument();
    expect(within(sheet).getByRole('heading', { name: 'Business report' })).toBeInTheDocument();
    expect(sheet).toHaveTextContent('Period: 01-Oct-2026 to 31-Oct-2026');
    expect(sheet).toHaveTextContent('Estimated unsold scrap is an estimate and is not counted in profit');
    expect(sheet).toHaveTextContent('Amounts are rounded to whole rupees (half-up, provisional)');
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
    expect(document.querySelector('.quote-toolbar')).toHaveClass('no-print');
  });

  it('a one-day range prints the orders, payments and scrap sales of that day', async () => {
    const { calls } = stubApi(base());
    renderApp(<ReportPrint />, { route: '/print/report?start=2026-10-21&end=2026-10-22&granularity=day' });
    const sheet = await screen.findByRole('article', { name: 'Report' });
    await within(sheet).findByRole('table', { name: 'Orders of the day' });
    expect(within(sheet).getByRole('table', { name: 'Payments of the day' })).toBeInTheDocument();
    expect(within(sheet).getByRole('table', { name: 'Scrap sales of the day' })).toBeInTheDocument();
    expect(params(calls, 'GET /reports/daily')).toEqual([{ date: '2026-10-21' }]);
    expect(within(sheet).queryByRole('link')).not.toBeInTheDocument();
  });

  it('rejects an invalid link without asking the API for a report', async () => {
    const { calls } = stubApi(base());
    renderApp(<ReportPrint />, { route: '/print/report?start=2026-10-05&end=2026-10-01&granularity=day' });
    expect(await screen.findByRole('heading', { name: 'This report link is not valid' })).toBeInTheDocument();
    expect(calls.filter((c) => c.key.startsWith('GET /reports'))).toEqual([]);
  });

  it('shows an error with Retry when the report cannot be loaded', async () => {
    stubApi(base({ 'GET /reports/summary': { status: 500, body: { detail: 'no report today' } } }));
    renderApp(<ReportPrint />, { route: '/print/report?start=2026-10-01&end=2026-11-01&granularity=week' });
    expect(await screen.findByRole('alert')).toHaveTextContent('no report today');
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });
});
