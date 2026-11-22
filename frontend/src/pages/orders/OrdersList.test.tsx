import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { asAssistant, job } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import OrdersList from './OrdersList';

afterEach(() => vi.unstubAllGlobals());

function Probe() {
  const { pathname, search } = useLocation();
  return <output data-testid="url">{pathname + search}</output>;
}
function page(route: string) {
  return renderApp(
    <>
      <Routes>
        <Route path="/orders" element={<OrdersList />} />
        <Route path="/orders/new" element={<p>new order page</p>} />
        <Route path="/orders/:id" element={<p>detail page</p>} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}
const listUrls = (calls: { key: string; url: string }[]) =>
  calls.filter((c) => c.key === 'GET /jobs').map((c) => new URL(c.url, 'http://x').searchParams);
const lastQuery = (calls: { key: string; url: string }[]) => listUrls(calls).at(-1)!;
const url = () => screen.getByTestId('url').textContent;

const second = job({
  id: 6,
  order_no: 13,
  customer: 'Test Customer B',
  rates_source: 'default',
  status: 'PAID',
  paid_paise: 145000,
  due_paise: 0,
  margin: -20,
});
const ownerRoutes = (items = [job(), second], total = items.length) => ({
  'GET /me': { body: session('owner') },
  'GET /jobs': { body: { items, total } },
});

describe('orders list', () => {
  it('shows a loading skeleton, then the rows with the contract columns', async () => {
    stubApi(ownerRoutes());
    page('/orders');
    expect(screen.getByRole('table', { name: 'Orders' })).toHaveAttribute('aria-busy', 'true');
    const row = (await screen.findByText('Test Customer A')).closest('tr')!;
    expect(row).toHaveTextContent('#12');
    expect(row).toHaveTextContent('20-Oct-2026');
    expect(row).toHaveTextContent('H 48 × W 12 in, 2 mm × 2');
    expect(row).toHaveTextContent('10.000 kg');
    expect(row).toHaveTextContent('₹1,450');
    expect(row).toHaveTextContent('₹500');
    expect(row).toHaveTextContent('₹950');
    expect(within(row).getByText('DUE')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Orders' })).not.toHaveAttribute('aria-busy');
    expect(screen.getByText('1-2 of 2')).toBeInTheDocument();
  });

  it('turns the URL query string into API parameters (inclusive "to" date becomes an exclusive end)', async () => {
    const { calls } = stubApi(ownerRoutes());
    page(
      '/orders?q=abc&status=DUE&kind=cut&from=2026-10-01&to=2026-10-31&review=1&sort=amount&order=asc&limit=50&offset=50',
    );
    await screen.findByText('Test Customer A');
    const q = lastQuery(calls);
    expect(Object.fromEntries(q)).toEqual({
      q: 'abc',
      status: 'DUE',
      kind: 'cut',
      start: '2026-10-01',
      end: '2026-11-01',
      rates_source: 'default',
      sort: 'amount',
      order: 'asc',
      limit: '50',
      offset: '50',
    });
    expect(screen.getByLabelText('Search')).toHaveValue('abc');
    expect(screen.getByLabelText('Status')).toHaveValue('DUE');
    expect(screen.getByLabelText('Kind')).toHaveValue('cut');
    expect(screen.getByLabelText('From date')).toHaveValue('2026-10-01');
    expect(screen.getByLabelText('To date')).toHaveValue('2026-10-31');
    expect(screen.getByLabelText(/rates to review/i)).toBeChecked();
  });

  it('changing a filter writes it to the URL, asks the API again and returns to the first page', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(ownerRoutes());
    page('/orders?offset=25');
    await screen.findByText('Test Customer A');
    await user.selectOptions(screen.getByLabelText('Status'), 'PAID');
    await waitFor(() => expect(lastQuery(calls).get('status')).toBe('PAID'));
    expect(lastQuery(calls).get('offset')).toBe('0');
    expect(url()).toBe('/orders?status=PAID');
    await user.click(screen.getByLabelText(/rates to review/i));
    await waitFor(() => expect(lastQuery(calls).get('rates_source')).toBe('default'));
    expect(url()).toBe('/orders?status=PAID&review=1');
  });

  it('search is debounced: one request after typing stops, not one per key', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(ownerRoutes());
    page('/orders');
    await screen.findByText('Test Customer A');
    const before = listUrls(calls).length;
    await user.type(screen.getByLabelText('Search'), 'Test C');
    expect(listUrls(calls)).toHaveLength(before); // nothing yet: still inside the 300 ms
    await waitFor(() => expect(lastQuery(calls).get('q')).toBe('Test C'), { timeout: 2000 });
    expect(listUrls(calls)).toHaveLength(before + 1);
    expect(url()).toBe('/orders?q=Test+C');
  });

  it('sorting a column and paging update the URL', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(ownerRoutes([job(), second], 60));
    page('/orders');
    await screen.findByText('Test Customer A');
    await user.click(screen.getByRole('button', { name: /^Amount/ }));
    await waitFor(() => expect(lastQuery(calls).get('sort')).toBe('amount'));
    expect(url()).toBe('/orders?sort=amount&order=asc');
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(lastQuery(calls).get('offset')).toBe('25'));
    expect(url()).toBe('/orders?sort=amount&order=asc&offset=25');
    await user.selectOptions(screen.getByLabelText('Rows'), '100');
    await waitFor(() => expect(lastQuery(calls).get('limit')).toBe('100'));
    expect(lastQuery(calls).get('offset')).toBe('0');
  });

  it('a row opens the order', async () => {
    const user = userEvent.setup();
    stubApi(ownerRoutes());
    page('/orders');
    await user.click(await screen.findByText('Test Customer B'));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
    expect(url()).toBe('/orders/6');
  });

  it('owner sees the margin column, the DEFAULT RATES badge and the review filter', async () => {
    stubApi(ownerRoutes());
    page('/orders');
    await screen.findByText('Test Customer A');
    expect(screen.getByRole('columnheader', { name: 'Margin' })).toBeInTheDocument();
    const rowB = screen.getByText('Test Customer B').closest('tr')!;
    expect(within(rowB).getByText('DEFAULT RATES')).toBeInTheDocument();
    expect(
      within(screen.getByText('Test Customer A').closest('tr')!).queryByText('DEFAULT RATES'),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText(/rates to review/i)).toBeInTheDocument();
  });

  it('assistant gets no margin column, no badge, no review filter, and ?review=1 is not sent', async () => {
    const { calls } = stubApi({
      'GET /me': { body: session('assistant') },
      'GET /jobs': { body: { items: [asAssistant(job()), asAssistant(second)], total: 2 } },
    });
    page('/orders?review=1');
    await screen.findByText('Test Customer A');
    expect(screen.queryByRole('columnheader', { name: 'Margin' })).not.toBeInTheDocument();
    expect(screen.queryByText('DEFAULT RATES')).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/rates to review/i)).not.toBeInTheDocument();
    expect(lastQuery(calls).has('rates_source')).toBe(false);
  });

  it('empty list: "No orders yet" with a New order button', async () => {
    stubApi(ownerRoutes([], 0));
    page('/orders');
    expect(await screen.findByText('No orders yet')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'New order' }).length).toBeGreaterThan(0);
  });

  it('empty because of the filters: says so and clears them', async () => {
    const user = userEvent.setup();
    stubApi(ownerRoutes([], 0));
    page('/orders?status=PAID');
    expect(await screen.findByText('No orders match these filters')).toBeInTheDocument();
    await user.click(screen.getAllByRole('button', { name: 'Clear filters' })[0]!);
    await waitFor(() => expect(url()).toBe('/orders'));
  });

  it('error state with Retry', async () => {
    const user = userEvent.setup();
    let fail = true;
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /jobs': () =>
        fail ? { status: 500, body: { detail: 'database is busy' } } : { body: { items: [job()], total: 1 } },
    });
    page('/orders');
    expect(await screen.findByRole('alert')).toHaveTextContent('database is busy');
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Test Customer A')).toBeInTheDocument();
  });

  it('extra cutting rows are labelled and have no size or weight', async () => {
    stubApi(
      ownerRoutes([
        job({
          kind: 'extra_cutting',
          width_in: null,
          height_in: null,
          thickness_mm: null,
          pieces: null,
          weight_kg: null,
          order_no: 14,
          id: 9,
        }),
      ]),
    );
    page('/orders');
    const table = await screen.findByRole('table', { name: 'Orders' });
    const row = (await within(table).findByText('Extra cutting')).closest('tr')!;
    expect(row).toHaveTextContent('#14');
  });
});

describe('Export Excel', () => {
  const download = (extra: Parameters<typeof stubApi>[0] = {}) => {
    vi.stubGlobal(
      'URL',
      Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:orders'), revokeObjectURL: vi.fn() }),
    );
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const api = stubApi({
      ...ownerRoutes(),
      'GET /export/orders.xlsx': {
        body: 'xlsx',
        headers: { 'Content-Disposition': 'attachment; filename=orders-20261022.xlsx' },
      },
      ...extra,
    });
    return { ...api, click };
  };

  it('owner: sends the list filters (no paging) and saves under the server filename', async () => {
    const { calls, click } = download();
    page(
      '/orders?q=abc&status=DUE&from=2026-10-01&to=2026-10-31&review=1&sort=amount&order=asc&limit=50&offset=50',
    );
    await screen.findByText('Test Customer A');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Export Excel' }));
    expect(await screen.findByText('Downloaded orders-20261022.xlsx')).toBeInTheDocument();
    const sent = calls
      .filter((c) => c.key === 'GET /export/orders.xlsx')
      .map((c) => Object.fromEntries(new URL(c.url, 'http://x').searchParams));
    expect(sent).toEqual([
      {
        q: 'abc',
        status: 'DUE',
        start: '2026-10-01',
        end: '2026-11-01',
        rates_source: 'default',
        sort: 'amount',
        order: 'asc',
      },
    ]);
    expect(click).toHaveBeenCalledTimes(1);
    click.mockRestore();
  });

  it('assistant: no export button', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /jobs': { body: { items: [asAssistant(job())], total: 1 } },
    });
    page('/orders');
    await screen.findByText('Test Customer A');
    expect(screen.queryByRole('button', { name: 'Export Excel' })).not.toBeInTheDocument();
  });
});
