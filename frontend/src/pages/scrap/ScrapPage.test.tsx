import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import type { ScrapSales } from '../../api/types';
import { reportSummary, scrapSale } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import ScrapPage from './ScrapPage';

beforeEach(() => vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 9, 22, 10, 0, 0) }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Probe() {
  const { pathname, search } = useLocation();
  return <output data-testid="url">{pathname + search}</output>;
}
function page(route = '/scrap') {
  return renderApp(
    <>
      <Routes>
        <Route path="/scrap" element={<ScrapPage />} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}
const url = () => screen.getByTestId('url').textContent;

// the totals deliberately differ from anything the rows add up to: the page must show the API's figures
const sales = (over: Partial<ScrapSales> = {}): ScrapSales => ({
  items: [
    scrapSale(),
    scrapSale({
      id: 2,
      sold_on: '2026-10-18',
      weight_kg: 30,
      amount_paise: 90000,
      buyer: null,
      note: 'Mixed',
    }),
  ],
  total: 2,
  total_weight_kg: 98.765,
  total_amount_paise: 1234500,
  ...over,
});
const base = (extra: Parameters<typeof stubApi>[0] = {}) => ({
  'GET /me': { body: session('owner') },
  'GET /scrap-sales': { body: sales() },
  'GET /reports/summary': { body: reportSummary() },
  ...extra,
});
const params = (calls: { key: string; url: string }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => Object.fromEntries(new URL(c.url, 'http://x').searchParams));
const bodies = (calls: { key: string; init?: RequestInit }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => JSON.parse(String(c.init?.body ?? 'null')) as unknown);

describe('scrap list and totals', () => {
  it('shows the sales, the API totals and the scrap on hand', async () => {
    const { calls } = stubApi(base());
    page();
    const table = await screen.findByRole('table', { name: 'Scrap sales' });
    await within(table).findByText('Test Buyer');
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(table).toHaveTextContent('21-Oct-2026');
    expect(table).toHaveTextContent('12.500 kg');
    expect(table).toHaveTextContent('₹400');
    expect(table).toHaveTextContent('Test Buyer');
    expect(table).toHaveTextContent('Mixed');

    expect(screen.getByRole('region', { name: 'Total weight sold' })).toHaveTextContent('98.765 kg');
    expect(screen.getByRole('region', { name: 'Total amount received' })).toHaveTextContent('₹12,345');
    expect(await screen.findByText('64.750 kg')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Scrap on hand' })).toHaveTextContent('64.750 kg');
    expect(params(calls, 'GET /reports/summary')).toEqual([{ start: '2026-10-22', end: '2026-10-23' }]);
    expect(params(calls, 'GET /scrap-sales')).toEqual([{ limit: '25', offset: '0' }]);
  });

  it('filters by date range (To is inclusive) and voided; the URL carries them', async () => {
    const { calls } = stubApi(base());
    page();
    await screen.findByRole('table', { name: 'Scrap sales' });
    fireEvent.change(screen.getByLabelText('From date'), { target: { value: '2026-10-01' } });
    fireEvent.change(screen.getByLabelText('To date'), { target: { value: '2026-10-31' } });
    await userEvent.setup().click(screen.getByLabelText('Include voided sales'));
    await waitFor(() => expect(url()).toBe('/scrap?from=2026-10-01&to=2026-10-31&voided=1'));
    await waitFor(() =>
      expect(params(calls, 'GET /scrap-sales').at(-1)).toEqual({
        start: '2026-10-01',
        end: '2026-11-01',
        include_voided: 'true',
        limit: '25',
        offset: '0',
      }),
    );
    expect(screen.getByRole('region', { name: 'Total weight sold' })).toHaveTextContent(
      'For the dates chosen below, voided sales not counted',
    );
  });

  it('shows voided sales struck through with the reason', async () => {
    stubApi(
      base({
        'GET /scrap-sales': {
          body: sales({ items: [scrapSale({ voided: true, void_reason: 'entered twice' })], total: 1 }),
        },
      }),
    );
    page('/scrap?voided=1');
    const table = await screen.findByRole('table', { name: 'Scrap sales' });
    await within(table).findByText('VOIDED');
    expect(table).toHaveTextContent('VOIDED');
    expect(table).toHaveTextContent('entered twice');
    expect(within(table).queryByRole('button', { name: /Void/ })).not.toBeInTheDocument();
    expect(table.querySelector('.struck')).not.toBeNull();
  });

  it('has an empty state, an empty-with-filters state and an error with Retry', async () => {
    stubApi(base({ 'GET /scrap-sales': { body: sales({ items: [], total: 0 }) } }));
    page();
    expect(await screen.findByText('No scrap sold yet')).toBeInTheDocument();
  });

  it('empty with filters offers Clear filters', async () => {
    stubApi(base({ 'GET /scrap-sales': { body: sales({ items: [], total: 0 }) } }));
    page('/scrap?from=2026-01-01');
    expect(await screen.findByText('No scrap sales match these filters')).toBeInTheDocument();
    await userEvent.setup().click(screen.getAllByRole('button', { name: 'Clear filters' })[0]!);
    await waitFor(() => expect(url()).toBe('/scrap'));
  });

  it('shows an error with Retry', async () => {
    let fail = true;
    stubApi(
      base({
        'GET /scrap-sales': () =>
          fail ? { status: 500, body: { detail: 'scrap list failed' } } : { body: sales() },
      }),
    );
    page();
    expect(await screen.findByRole('alert')).toHaveTextContent('scrap list failed');
    fail = false;
    await userEvent.setup().click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByRole('table', { name: 'Scrap sales' })).toBeInTheDocument();
  });
});

describe('record a sale', () => {
  const fill = async (user: ReturnType<typeof userEvent.setup>, kg: string, rupees: string) => {
    await screen.findByRole('table', { name: 'Scrap sales' });
    await user.type(screen.getByLabelText(/Weight sold \(kg\)/), kg);
    await user.type(screen.getByLabelText(/Amount received \(whole rupees\)/), rupees);
  };

  it("starts with today's date and refuses an empty form without calling the API", async () => {
    const { calls } = stubApi(base());
    page();
    const user = userEvent.setup();
    await screen.findByRole('table', { name: 'Scrap sales' });
    expect(screen.getByLabelText(/^Date/)).toHaveValue('2026-10-22');
    await user.click(screen.getByRole('button', { name: 'Record sale' }));
    expect(screen.getByText('Enter the weight sold in kg')).toBeInTheDocument();
    expect(screen.getByText('Enter the amount received in whole rupees')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /scrap-sales')).toBe(false);
  });

  it('refuses a weight of 0, fractional rupees and an amount below 1', async () => {
    const { calls } = stubApi(base());
    page();
    const user = userEvent.setup();
    await fill(user, '0', '0');
    await user.click(screen.getByRole('button', { name: 'Record sale' }));
    expect(screen.getByText('Weight must be more than 0 kg')).toBeInTheDocument();
    expect(screen.getByText('Amount must be at least 1 rupee')).toBeInTheDocument();
    // the amount field only takes whole numbers: "10.5" is not accepted as a number
    await user.clear(screen.getByLabelText(/Amount received \(whole rupees\)/));
    await user.type(screen.getByLabelText(/Amount received \(whole rupees\)/), '10.5');
    await user.click(screen.getByRole('button', { name: 'Record sale' }));
    expect(screen.getByText('Enter the amount received in whole rupees')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /scrap-sales')).toBe(false);
  });

  it('sends the sale, shows a toast, clears the form (keeping the date) and refetches the list', async () => {
    let listed = 1;
    const { calls } = stubApi(
      base({
        'GET /scrap-sales': () => ({ body: sales({ total: listed }) }),
        'POST /scrap-sales': () => {
          listed = 2;
          return { status: 201, body: scrapSale({ id: 9 }) };
        },
      }),
    );
    page();
    const user = userEvent.setup();
    await fill(user, '12.5', '400');
    await user.type(screen.getByLabelText('Buyer (optional)'), ' Test Buyer ');
    await user.click(screen.getByRole('button', { name: 'Record sale' }));
    expect(await screen.findByText('Scrap sale recorded: 12.500 kg for ₹400')).toBeInTheDocument();
    expect(bodies(calls, 'POST /scrap-sales')).toEqual([
      { sold_on: '2026-10-22', weight_kg: '12.5', amount_rupees: 400, buyer: 'Test Buyer', note: null },
    ]);
    expect(screen.getByLabelText(/Weight sold \(kg\)/)).toHaveValue('');
    expect(screen.getByLabelText('Buyer (optional)')).toHaveValue('');
    expect(screen.getByLabelText(/^Date/)).toHaveValue('2026-10-22');
    await waitFor(() => expect(calls.filter((c) => c.key === 'GET /scrap-sales').length).toBeGreaterThan(1));
    // the profit and on-hand figures depend on scrap sales: those queries are refetched too
    await waitFor(() =>
      expect(calls.filter((c) => c.key === 'GET /reports/summary').length).toBeGreaterThan(1),
    );
  });

  it("shows the server's message next to the field on a 422", async () => {
    stubApi(
      base({
        'POST /scrap-sales': {
          status: 422,
          body: {
            detail: 'weight_kg: must be at most 1000000',
            errors: [{ field: 'weight_kg', message: 'must be at most 1000000' }],
          },
        },
      }),
    );
    page();
    const user = userEvent.setup();
    await fill(user, '5', '100');
    await user.click(screen.getByRole('button', { name: 'Record sale' }));
    expect(await screen.findByText('must be at most 1000000')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('weight_kg: must be at most 1000000');
    expect(screen.getByLabelText(/Weight sold \(kg\)/)).toHaveValue('5');
  });
});

describe('void a sale', () => {
  it('needs a reason, sends it once and refetches', async () => {
    const { calls } = stubApi(
      base({
        'POST /scrap-sales/1/void': { body: scrapSale({ voided: true, void_reason: 'wrong weight' }) },
      }),
    );
    page();
    const user = userEvent.setup();
    const table = await screen.findByRole('table', { name: 'Scrap sales' });
    await within(table).findByText('Test Buyer');
    await user.click(
      within(table).getByRole('button', { name: 'Void the sale of 12.500 kg on 21-Oct-2026' }),
    );
    const dialog = screen.getByRole('dialog', { name: 'Void scrap sale' });
    const confirm = within(dialog).getByRole('button', { name: 'Void sale' });
    expect(confirm).toBeDisabled();
    expect(dialog).toHaveTextContent('goes back on hand');
    await user.type(within(dialog).getByLabelText(/Reason for voiding/), '   ');
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Reason for voiding/), 'wrong weight');
    await user.click(confirm);
    expect(await screen.findByText('Scrap sale voided')).toBeInTheDocument();
    expect(bodies(calls, 'POST /scrap-sales/1/void')).toEqual([{ reason: 'wrong weight' }]);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await waitFor(() => expect(calls.filter((c) => c.key === 'GET /scrap-sales').length).toBeGreaterThan(1));
  });

  it('Cancel sends nothing', async () => {
    const { calls } = stubApi(base());
    page();
    const user = userEvent.setup();
    const table = await screen.findByRole('table', { name: 'Scrap sales' });
    await within(table).findByText('Test Buyer');
    await user.click(within(table).getAllByRole('button', { name: /^Void the sale/ })[0]!);
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith('POST'))).toBe(false);
  });
});
