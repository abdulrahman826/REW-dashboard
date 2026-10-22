import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { customerItem } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import CustomersList from './CustomersList';

afterEach(() => vi.unstubAllGlobals());

function Probe() {
  const { pathname, search } = useLocation();
  return <output data-testid="url">{pathname + search}</output>;
}
function page(route = '/customers') {
  return renderApp(
    <>
      <Routes>
        <Route path="/customers" element={<CustomersList />} />
        <Route path="/customers/:id" element={<p>detail page</p>} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}
const listCalls = (calls: { key: string; url: string }[]) =>
  calls.filter((c) => c.key === 'GET /customers').map((c) => new URL(c.url, 'http://x').searchParams);
const owner = { 'GET /me': { body: session('owner') } };
const second = customerItem({
  id: 8,
  name: 'Test Customer B',
  phone: null,
  place: null,
  outstanding_paise: 0,
  credit_paise: 0,
  open_orders: 0,
  orders: 0,
});

describe('customers list', () => {
  it('shows a skeleton, then the contract columns', async () => {
    stubApi({ ...owner, 'GET /customers': { body: { items: [customerItem(), second], total: 2 } } });
    page();
    expect(screen.getByRole('table', { name: 'Customers' })).toHaveAttribute('aria-busy', 'true');
    const row = (await screen.findByText('Test Customer A')).closest('tr')!;
    expect(row).toHaveTextContent('Test Town');
    expect(row).toHaveTextContent('000 111');
    expect(
      within(row)
        .getAllByRole('cell')
        .map((c) => c.textContent),
    ).toEqual(['Test Customer A', 'Test Town', '000 111', '3', '₹950', '₹300']);
    for (const h of ['Name', 'Place', 'Phone', 'Orders', 'Outstanding', 'Credit']) {
      expect(screen.getByRole('columnheader', { name: h })).toBeInTheDocument();
    }
    expect(screen.getByText('1-2 of 2')).toBeInTheDocument();
  });

  it('opens a customer by clicking the row', async () => {
    const user = userEvent.setup();
    stubApi({ ...owner, 'GET /customers': { body: { items: [customerItem()], total: 1 } } });
    page();
    await user.click(await screen.findByText('Test Customer A'));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
  });

  it('turns the URL into API parameters and typing into the URL after a pause', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /customers': { body: { items: [customerItem()], total: 60 } },
    });
    page('/customers?q=abc&limit=50&offset=50');
    await screen.findByText('Test Customer A');
    expect(Object.fromEntries(listCalls(calls).at(-1)!)).toEqual({ q: 'abc', limit: '50', offset: '50' });

    const box = screen.getByRole('searchbox', { name: 'Search' });
    expect(box).toHaveValue('abc');
    await user.clear(box);
    await user.type(box, 'xyz');
    await waitFor(() => expect(screen.getByTestId('url').textContent).toBe('/customers?q=xyz&limit=50'));
    await waitFor(() => expect(listCalls(calls).at(-1)!.get('q')).toBe('xyz'));
    expect(listCalls(calls).at(-1)!.get('offset')).toBe('0'); // a new search starts on the first page
  });

  it('pages with Next', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner,
      'GET /customers': { body: { items: [customerItem()], total: 60 } },
    });
    page();
    await screen.findByText('Test Customer A');
    await user.click(screen.getByRole('button', { name: 'Next' }));
    await waitFor(() => expect(screen.getByTestId('url').textContent).toBe('/customers?offset=25'));
    await waitFor(() => expect(listCalls(calls).at(-1)!.get('offset')).toBe('25'));
  });

  it('empty list offers Add customer; an empty search offers Clear search', async () => {
    stubApi({ ...owner, 'GET /customers': { body: { items: [], total: 0 } } });
    const first = page();
    expect(await screen.findByText('No customers yet')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Add customer' })).toHaveLength(2);
    first.unmount();

    const user = userEvent.setup();
    page('/customers?q=nobody');
    expect(await screen.findByText('No customers match this search')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Clear search' }));
    await waitFor(() => expect(screen.getByTestId('url').textContent).toBe('/customers'));
  });

  it('shows the error with Retry', async () => {
    const user = userEvent.setup();
    let fail = true;
    stubApi({
      ...owner,
      'GET /customers': () =>
        fail ? { status: 500, body: { detail: 'boom' } } : { body: { items: [customerItem()], total: 1 } },
    });
    page();
    expect(await screen.findByText('Could not load customers')).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Test Customer A')).toBeInTheDocument();
  });
});

describe('Add customer', () => {
  const setup = (existing = [customerItem()]) => {
    const api = stubApi({
      ...owner,
      'GET /customers': { body: { items: existing, total: existing.length } },
      'POST /customers': { body: { id: 9, name: 'Test Customer C' } },
    });
    page();
    return api;
  };
  const posted = (calls: { key: string; init?: RequestInit }[]) =>
    calls.filter((c) => c.key === 'POST /customers').map((c) => JSON.parse(String(c.init?.body)) as unknown);

  it('validates the name and bounds before calling the API', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await screen.findByText('Test Customer A');
    await user.click(screen.getByRole('button', { name: 'Add customer' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add customer' });
    await user.click(within(dialog).getByRole('button', { name: 'Add customer' }));
    expect(await within(dialog).findByText('Enter the customer name')).toBeInTheDocument();
    expect(posted(calls)).toHaveLength(0);
  });

  it('creates the customer and opens it', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await screen.findByText('Test Customer A');
    await user.click(screen.getByRole('button', { name: 'Add customer' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add customer' });
    await user.type(within(dialog).getByLabelText(/Name/), '  Test Customer C ');
    await user.type(within(dialog).getByLabelText('Phone'), '555');
    await user.type(within(dialog).getByLabelText('Place'), 'Test Village');
    await user.click(within(dialog).getByRole('button', { name: 'Add customer' }));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
    expect(posted(calls)).toEqual([{ name: 'Test Customer C', phone: '555', place: 'Test Village' }]);
  });

  it('does not overwrite an existing customer: POST /customers would update it, so a same name is refused', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await screen.findByText('Test Customer A');
    await user.click(screen.getByRole('button', { name: 'Add customer' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add customer' });
    await user.type(within(dialog).getByLabelText(/Name/), 'test  customer A');
    await user.type(within(dialog).getByLabelText('Phone'), '999');
    await user.click(within(dialog).getByRole('button', { name: 'Add customer' }));
    expect(await within(dialog).findByText(/already exists/)).toBeInTheDocument();
    expect(within(dialog).getByRole('link', { name: 'Open Test Customer A' })).toHaveAttribute(
      'href',
      '/customers/7',
    );
    expect(posted(calls)).toHaveLength(0);
  });
});
