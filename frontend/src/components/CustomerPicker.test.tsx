import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { renderApp, session, stubApi } from '../test/utils';
import { CustomerPicker } from './CustomerPicker';

afterEach(() => vi.unstubAllGlobals());

const customers = [
  {
    id: 1,
    name: 'Test Customer A',
    phone: null,
    place: 'Town X',
    outstanding_paise: 150000,
    credit_paise: 0,
    open_orders: 1,
    orders: 3,
  },
  {
    id: 2,
    name: 'Test Customer B',
    phone: null,
    place: null,
    outstanding_paise: 0,
    credit_paise: 0,
    open_orders: 0,
    orders: 1,
  },
];

function Harness() {
  const [value, setValue] = useState('');
  return (
    <>
      <label htmlFor="c">Customer</label>
      <CustomerPicker id="c" value={value} onChange={setValue} />
      <div data-testid="value">{value}</div>
    </>
  );
}
function setup(items = customers) {
  const api = stubApi({
    'GET /me': { body: session('owner') },
    'GET /customers': { body: { items, total: items.length } },
  });
  renderApp(<Harness />);
  return api;
}
const queries = (calls: { key: string; url: string }[]) =>
  calls
    .filter((c) => c.key === 'GET /customers')
    .map((c) => new URL(c.url, 'http://x').searchParams.get('q'));

describe('CustomerPicker', () => {
  it('suggests customers matching what is typed (debounced) and shows what they owe', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await user.type(screen.getByLabelText('Customer'), 'Test C');
    expect(await screen.findByRole('option', { name: /Test Customer A/ })).toHaveTextContent(
      'Town X · owes ₹1,500',
    );
    await waitFor(() => expect(queries(calls)).toContain('Test C'));
    expect(queries(calls).length).toBeLessThan(4); // not one request per key
  });

  it('click picks a suggestion', async () => {
    const user = userEvent.setup();
    setup();
    await user.type(screen.getByLabelText('Customer'), 'Test');
    await user.click(await screen.findByRole('option', { name: /Test Customer B/ }));
    expect(screen.getByTestId('value')).toHaveTextContent('Test Customer B');
    expect(screen.getByLabelText('Customer')).toHaveValue('Test Customer B');
  });

  it('arrow keys and Enter pick a suggestion; Escape closes the list', async () => {
    const user = userEvent.setup();
    setup();
    const input = screen.getByLabelText('Customer');
    await user.type(input, 'Test');
    await screen.findByRole('option', { name: /Test Customer A/ });
    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(input).toHaveAttribute('aria-activedescendant');
    await user.keyboard('{Enter}');
    expect(screen.getByTestId('value')).toHaveTextContent('Test Customer B');
    await user.type(input, 'x');
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('option')).not.toBeInTheDocument();
  });

  it('a name nobody has is allowed and announced as a new customer', async () => {
    const user = userEvent.setup();
    setup([]);
    await user.type(screen.getByLabelText('Customer'), 'Brand New Customer');
    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(
        'New customer - "Brand New Customer" will be created when you save.',
      ),
    );
    expect(screen.getByTestId('value')).toHaveTextContent('Brand New Customer');
  });

  it('an exact existing name is not announced as new', async () => {
    const user = userEvent.setup();
    setup();
    await user.type(screen.getByLabelText('Customer'), 'test customer a');
    await screen.findByRole('option', { name: /Test Customer A/ });
    expect(screen.queryByText(/will be created/)).not.toBeInTheDocument();
  });
});
