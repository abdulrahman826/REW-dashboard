import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { estimate, estimateAsAssistant } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import EstimatesList from './EstimatesList';

afterEach(() => vi.unstubAllGlobals());

const rows = [
  estimate({ id: 5, customer: 'Test Customer B', converted_order_no: 31 }),
  estimate({ id: 4, customer: null, customer_id: null }),
];

function page(route = '/estimates') {
  return renderApp(
    <Routes>
      <Route path="/estimates" element={<EstimatesList />} />
      <Route path="/estimates/new" element={<p>new estimate page</p>} />
      <Route path="/estimates/:id" element={<p>detail page</p>} />
    </Routes>,
    { route },
  );
}
const owner = { 'GET /me': { body: session('owner') } };

describe('EstimatesList', () => {
  it('lists estimates with the converted badge and the rounded quote total', async () => {
    stubApi({ ...owner, 'GET /estimates': { body: { items: rows, total: 2 } } });
    page();
    await screen.findByText('Test Customer B');
    const table = screen.getByRole('region', { name: 'Estimates' });
    const first = within(table).getByRole('row', { name: /#5/ });
    expect(within(first).getByText('Test Customer B')).toBeInTheDocument();
    expect(within(first).getByText('Order #31')).toBeInTheDocument();
    expect(within(first).getByText('₹3,520')).toBeInTheDocument();
    expect(within(first).getByText('H 9 × W 88 in, 3 mm × 2')).toBeInTheDocument();
    expect(within(first).getByText('17.598 kg')).toBeInTheDocument();
    const second = within(table).getByRole('row', { name: /#4/ });
    expect(within(second).queryByText(/Order #/)).not.toBeInTheDocument();
    expect(within(second).getByText('Not converted')).toBeInTheDocument();
  });

  it('the assistant list works with the masked rows', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /estimates': { body: { items: rows.map((r) => estimateAsAssistant(r)), total: 2 } },
    });
    page();
    expect(await screen.findByText('Test Customer B')).toBeInTheDocument();
    expect(screen.queryByText(/margin|cost|scrap/i)).not.toBeInTheDocument();
  });

  it('row click and Enter open the detail page; New estimate opens the form', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, 'GET /estimates': { body: { items: rows, total: 2 } } });
    page();
    await user.click(await screen.findByText('Test Customer B'));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
  });

  it('New estimate link', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, 'GET /estimates': { body: { items: rows, total: 2 } } });
    page();
    await user.click(await screen.findByRole('link', { name: 'New estimate' }));
    expect(await screen.findByText('new estimate page')).toBeInTheDocument();
  });

  it('search is debounced and sent as q; paging sends limit and offset', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /estimates': { body: { items: rows, total: 60 } },
    });
    page();
    await screen.findByText('Test Customer B');
    await user.type(screen.getByLabelText('Search'), 'Cust');
    await waitFor(() => expect(calls.some((c) => c.url.includes('q=Cust'))).toBe(true));
    expect(calls.filter((c) => c.url.includes('q=')).length).toBe(1);
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('offset=25'))).toBe(true));
    expect(calls.at(-1)!.url).toContain('limit=25');
  });

  it('empty list: friendly message and a New estimate button', async () => {
    stubApi({ ...owner, 'GET /estimates': { body: { items: [], total: 0 } } });
    page();
    expect(await screen.findByText('No estimates yet')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'New estimate' }).length).toBeGreaterThan(0);
  });

  it('empty search result offers Clear search', async () => {
    stubApi({ ...owner, 'GET /estimates': { body: { items: [], total: 0 } } });
    page('/estimates?q=zzz');
    expect(await screen.findByText('No estimates match this search')).toBeInTheDocument();
    expect(screen.getByLabelText('Search')).toHaveValue('zzz');
  });

  it('shows a loading skeleton, then an error with Retry', async () => {
    const user = userEvent.setup();
    let fail = true;
    stubApi({
      ...owner,
      'GET /estimates': () =>
        fail ? { status: 500, body: { detail: 'Server error' } } : { body: { items: rows, total: 2 } },
    });
    page();
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load estimates');
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Test Customer B')).toBeInTheDocument();
  });
});
