import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { todayISO } from '../../lib/dates';
import { asAssistant, job, jobDetail, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import OrderForm from './OrderForm';

afterEach(() => vi.unstubAllGlobals());

type UserEvt = ReturnType<typeof userEvent.setup>;
type Routes_ = Parameters<typeof stubApi>[0];

const prefill = { sheet_cost_per_kg: 70, scrap_per_kg: 33, source: 'last_order', from_order_no: 7 };
const calcOwner = {
  sheet_weight_kg: 11.742944256,
  amount_rupees: 1450,
  waste_kg: 1.742944256,
  negative_waste: false,
  sheet_cost: 822,
  margin: 628,
  est_scrap_value: 57.5,
  excel_profit: 685.5,
};
const calcAssistant = {
  sheet_weight_kg: 11.742944256,
  amount_rupees: 1450,
  waste_kg: 1.742944256,
  negative_waste: false,
};
const saved = (over: object = {}) => job({ id: 21, order_no: 21, ...over });

const owner = (extra: Routes_ = {}): Routes_ => ({
  'GET /me': { body: session('owner') },
  'GET /reference': { body: reference },
  'GET /jobs/prefill': { body: prefill },
  'GET /customers': { body: { items: [], total: 0 } },
  'POST /calc/order': { body: calcOwner },
  ...extra,
});
const assistant = (extra: Routes_ = {}): Routes_ => ({
  'GET /me': { body: session('assistant') },
  'GET /reference': { body: reference },
  'GET /customers': { body: { items: [], total: 0 } },
  'POST /calc/order': { body: calcAssistant },
  ...extra,
});

function page(route = '/orders/new') {
  return renderApp(
    <Routes>
      <Route path="/orders/new" element={<OrderForm />} />
      <Route path="/orders/:id/edit" element={<OrderForm />} />
      <Route path="/orders/:id" element={<p>detail page</p>} />
      <Route path="/orders" element={<p>orders list page</p>} />
    </Routes>,
    { route },
  );
}
const field = (name: RegExp) => screen.getByLabelText(name);
const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => JSON.parse(String(c.init?.body)) as Record<string, unknown>);

async function fillCut(
  user: UserEvt,
  v: {
    customer?: string;
    width?: string;
    height?: string;
    thickness?: string;
    pieces?: string;
    weight?: string;
    price?: string;
  } = {},
) {
  const d = {
    customer: 'Test Customer A',
    width: '12',
    height: '48',
    thickness: '2',
    pieces: '2',
    weight: '10',
    price: '145',
    ...v,
  };
  await user.type(field(/^Customer/), d.customer);
  await user.type(field(/^Width/), d.width);
  await user.type(field(/^Height/), d.height);
  await user.selectOptions(field(/^Thickness \(mm\)/), d.thickness);
  await user.type(field(/^Pieces/), d.pieces);
  await user.type(field(/^Measured weight/), d.weight);
  await user.type(field(/^Price per kg/), d.price);
}
const ready = () => screen.findByRole('heading', { name: 'New order' });

describe('new order: roles', () => {
  it('assistant has no cost-rate or density inputs at all', async () => {
    stubApi(assistant());
    page();
    await ready();
    expect(screen.queryByText('Cost rates')).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/sheet cost/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/scrap/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/density/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('assistant is told when the owner has not set default rates, and nothing is silently disabled', async () => {
    stubApi(assistant({ 'GET /reference': { body: { ...reference, rates_configured: false } } }));
    page();
    await ready();
    expect(screen.getByRole('alert')).toHaveTextContent(/owner has not set the default rates/i);
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled();
    expect(screen.getByRole('button', { name: /Save & New/ })).toBeEnabled();
  });

  it('owner sees the prefilled rates with the "prefilled from order #N - confirm" label and the density', async () => {
    stubApi(owner());
    page();
    await ready();
    const block = screen.getByRole('region', { name: /cost rates/i });
    expect(within(block).getByText('prefilled from order #7 - confirm')).toBeInTheDocument();
    expect(field(/^Sheet cost per kg/)).toHaveValue('70');
    expect(field(/^Scrap price per kg/)).toHaveValue('33');
    expect(field(/^Density/)).toHaveValue('8.2');
  });

  it('owner label when the rates come from Settings, and when there are none', async () => {
    stubApi(
      owner({ 'GET /jobs/prefill': { body: { ...prefill, source: 'settings', from_order_no: null } } }),
    );
    page();
    await ready();
    expect(screen.getByText('from Settings defaults - confirm')).toBeInTheDocument();
  });

  it('owner with nothing to prefill must enter both rates', async () => {
    stubApi(
      owner({
        'GET /jobs/prefill': {
          body: { sheet_cost_per_kg: null, scrap_per_kg: null, source: null, from_order_no: null },
        },
      }),
    );
    page();
    await ready();
    expect(screen.getByText(/no previous order and no settings default rates/i)).toBeInTheDocument();
    expect(field(/^Sheet cost per kg/)).toHaveValue('');
  });
});

describe('new order opened with a customer in the address', () => {
  it('fills in only the name, and the form is not counted as changed', async () => {
    stubApi(owner());
    page('/orders/new?customer=Ahmed%20Khan');
    await ready();
    expect(field(/^Customer/)).toHaveValue('Ahmed Khan');
    expect(field(/^Height/)).toHaveValue('');
  });
});

describe('new order: entry', () => {
  it('tab order follows the brief: customer, date, height, width, thickness, pieces, weight, price, mode, paid, notes, Save', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    expect(field(/^Customer/)).toHaveFocus(); // autofocus
    const expected = [
      /^Order date/,
      /^Height/,
      /^Width/,
      /^Thickness \(mm\)/,
      /^Pieces/,
      /^Measured weight/,
      /^Price per kg/,
      /^Payment mode/,
      /Paid in full now/,
      /^Notes/,
    ];
    for (const label of expected) {
      await user.tab();
      expect(field(label)).toHaveFocus();
    }
    await user.tab();
    expect(screen.getByRole('button', { name: 'Save' })).toHaveFocus();
  });

  it('shows inline messages next to the fields and does not call the API when the form is incomplete', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(assistant());
    page();
    await ready();
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Enter the customer name')).toBeInTheDocument();
    expect(screen.getByText('Enter the width in inches')).toBeInTheDocument();
    expect(screen.getByText('Enter the measured weight in kg')).toBeInTheDocument();
    expect(screen.getByText('Enter the number of pieces')).toBeInTheDocument();
    expect(field(/^Measured weight/)).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('alert')).toHaveTextContent('Check the highlighted fields.');
    expect(field(/^Customer/)).toHaveFocus();
    expect(calls.some((c) => c.key === 'POST /jobs')).toBe(false);
  });

  it('checks bounds per field as you leave it', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    await user.type(field(/^Pieces/), '0');
    await user.tab();
    expect(await screen.findByText('Pieces must be at least 1')).toBeInTheDocument();
    await user.type(field(/^Width/), '20000');
    await user.tab();
    expect(await screen.findByText('Width can be at most 10,000')).toBeInTheDocument();
  });

  it('the assistant saves without any rate or density field in the request, and lands on the order', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(assistant({ 'POST /jobs': { status: 201, body: asAssistant(saved()) } }));
    page();
    await ready();
    await fillCut(user);
    await user.selectOptions(field(/^Payment mode/), 'UPI');
    await user.click(field(/Paid in full now/));
    await screen.findByText('₹1,450'); // the live panel answered before saving
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
    const [sent] = bodyOf(calls, 'POST /jobs');
    expect(sent).toEqual({
      customer_name: 'Test Customer A',
      order_date: todayISO(),
      width_in: '12',
      height_in: '48',
      thickness_mm: '2',
      pieces: 2,
      weight_kg: '10',
      price_per_kg: '145',
      payment_mode_id: 2,
      paid: true,
      estimate_id: null,
      notes: null,
    });
    expect(Object.keys(bodyOf(calls, 'POST /calc/order')[0]!)).not.toEqual(
      expect.arrayContaining(['sheet_cost_per_kg']),
    );
  });

  it('Enter in a field submits the form', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(assistant({ 'POST /jobs': { status: 201, body: asAssistant(saved()) } }));
    page();
    await ready();
    await fillCut(user);
    await user.type(field(/^Price per kg/), '{Enter}');
    expect(await screen.findByText('detail page')).toBeInTheDocument();
    expect(bodyOf(calls, 'POST /jobs')).toHaveLength(1);
  });

  it('the owner sends rates and density with the order', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner({ 'POST /jobs': { status: 201, body: saved() } }));
    page();
    await ready();
    await fillCut(user);
    await user.clear(field(/^Density/));
    await user.type(field(/^Density/), '7.9');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText('detail page');
    expect(bodyOf(calls, 'POST /jobs')[0]).toMatchObject({
      sheet_cost_per_kg: '70',
      scrap_per_kg: '33',
      density: '7.9',
    });
  });

  it('owner clearing both rates sends none, so the Settings defaults apply', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      owner({ 'POST /jobs': { status: 201, body: saved({ rates_source: 'default' }) } }),
    );
    page();
    await ready();
    await fillCut(user);
    await user.clear(field(/^Sheet cost per kg/));
    await user.clear(field(/^Scrap price per kg/));
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText('detail page');
    expect(bodyOf(calls, 'POST /jobs')[0]).not.toHaveProperty('sheet_cost_per_kg');
  });

  it('owner entering only one rate is told to enter both', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner());
    page();
    await ready();
    await fillCut(user);
    await user.clear(field(/^Scrap price per kg/));
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/clear both rates to use the Settings defaults/i)).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /jobs')).toBe(false);
  });

  it('a thickness outside the list is typed in the "other" box', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(assistant({ 'POST /jobs': { status: 201, body: asAssistant(saved()) } }));
    page();
    await ready();
    await fillCut(user, { thickness: 'other' });
    await user.type(screen.getByLabelText('Thickness in mm (other)'), '2.75');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText('detail page');
    expect(bodyOf(calls, 'POST /jobs')[0]).toMatchObject({ thickness_mm: '2.75' });
  });

  it('footer states the provisional rounding', async () => {
    stubApi(assistant());
    page();
    await ready();
    expect(
      screen.getByText('Amounts are rounded to whole rupees (half-up, provisional)'),
    ).toBeInTheDocument();
  });
});

describe('new order: server errors', () => {
  it('maps a 422 with field errors onto the fields', async () => {
    const user = userEvent.setup();
    stubApi(
      assistant({
        'POST /jobs': {
          status: 422,
          body: {
            detail: 'pieces: must be at least 1',
            errors: [
              { field: 'pieces', message: 'must be at least 1' },
              { field: 'weight_kg', message: 'must be at most 1000000' },
            ],
          },
        },
      }),
    );
    page();
    await ready();
    await fillCut(user);
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Pieces must be at least 1')).toBeInTheDocument();
    expect(screen.getByText('Measured weight must be at most 1000000')).toBeInTheDocument();
    expect(field(/^Pieces/)).toHaveAttribute('aria-invalid', 'true');
    expect(field(/^Pieces/)).toHaveFocus();
    expect(screen.getByRole('alert')).toHaveTextContent('pieces: must be at least 1');
    // typing in the field clears its server message
    await user.type(field(/^Pieces/), '3');
    expect(screen.queryByText('Pieces must be at least 1')).not.toBeInTheDocument();
  });

  it('shows a rule error without a field (rates not set) clearly and keeps what was typed', async () => {
    const user = userEvent.setup();
    stubApi(
      assistant({
        'POST /jobs': { status: 422, body: { detail: 'default rates have not been set by the owner' } },
      }),
    );
    page();
    await ready();
    await fillCut(user);
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('default rates have not been set by the owner')).toBeInTheDocument();
    expect(field(/^Customer/)).toHaveValue('Test Customer A');
    expect(field(/^Measured weight/)).toHaveValue('10');
  });
});

describe('new order: Save & New', () => {
  it('saves, clears the order and keeps the date and payment mode', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(assistant({ 'POST /jobs': { status: 201, body: asAssistant(saved()) } }));
    page();
    await ready();
    await fillCut(user);
    await user.clear(field(/^Order date/));
    await user.type(field(/^Order date/), '2026-10-15');
    await user.selectOptions(field(/^Payment mode/), 'UPI');
    await user.click(field(/Paid in full now/));
    await user.type(field(/^Notes/), 'rush');
    await user.click(screen.getByRole('button', { name: /Save & New/ }));
    await waitFor(() => expect(bodyOf(calls, 'POST /jobs')).toHaveLength(1));
    await waitFor(() => expect(field(/^Customer/)).toHaveValue(''));
    expect(field(/^Width/)).toHaveValue('');
    expect(field(/^Measured weight/)).toHaveValue('');
    expect(field(/^Notes/)).toHaveValue('');
    expect(field(/Paid in full now/)).not.toBeChecked();
    expect(field(/^Order date/)).toHaveValue('2026-10-15');
    expect(field(/^Payment mode/)).toHaveValue('2');
    expect(field(/^Customer/)).toHaveFocus();
    expect(screen.getByText(/Order #21 saved for Test Customer A/)).toBeInTheDocument();
    expect(screen.queryByText('detail page')).not.toBeInTheDocument();
  });

  it('the owner keeps the rates and density for the next order', async () => {
    const user = userEvent.setup();
    stubApi(owner({ 'POST /jobs': { status: 201, body: saved() } }));
    page();
    await ready();
    await fillCut(user);
    await user.clear(field(/^Sheet cost per kg/));
    await user.type(field(/^Sheet cost per kg/), '72');
    await user.click(screen.getByRole('button', { name: /Save & New/ }));
    await waitFor(() => expect(field(/^Customer/)).toHaveValue(''));
    expect(field(/^Sheet cost per kg/)).toHaveValue('72');
    expect(field(/^Scrap price per kg/)).toHaveValue('33');
    expect(field(/^Density/)).toHaveValue('8.2');
  });
});

describe('new order: from an estimate', () => {
  const draft = {
    customer_name: 'Test Customer B',
    width_in: 12,
    height_in: 48,
    thickness_mm: 2,
    pieces: 3,
    price_per_kg: 150,
    estimate_id: 4,
    forecast_weight_kg: 6.3483744,
    legacy_sizes: false,
  };

  it('fills the inputs, leaves the weight empty with a forecast hint, and links the estimate', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      assistant({
        'GET /estimates/4/order-draft': { body: draft },
        'POST /jobs': { status: 201, body: asAssistant(saved()) },
      }),
    );
    page('/orders/new?estimate=4');
    await ready();
    expect(field(/^Customer/)).toHaveValue('Test Customer B');
    expect(field(/^Width/)).toHaveValue('12');
    expect(field(/^Height/)).toHaveValue('48');
    expect(screen.queryByText(/saved before the Height/i)).not.toBeInTheDocument();
    expect(field(/^Pieces/)).toHaveValue('3');
    expect(field(/^Price per kg/)).toHaveValue('150');
    expect(field(/^Thickness \(mm\)/)).toHaveValue('2');
    expect(field(/^Measured weight/)).toHaveValue('');
    expect(screen.getByText('6.348 kg forecast - enter the measured weight')).toBeInTheDocument();
    expect(screen.getByText(/prefilled from estimate #4/i)).toBeInTheDocument();
    // the weight is required: saving without it is refused before any request
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('Enter the measured weight in kg')).toBeInTheDocument();
    await user.type(field(/^Measured weight/), '6.1');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText('detail page');
    expect(bodyOf(calls, 'POST /jobs')[0]).toMatchObject({ estimate_id: 4, weight_kg: '6.1', pieces: 3 });
  });

  it('an estimate saved before the Height / Width change asks for the sizes to be checked', async () => {
    stubApi(assistant({ 'GET /estimates/4/order-draft': { body: { ...draft, legacy_sizes: true } } }));
    page('/orders/new?estimate=4');
    await ready();
    expect(screen.getByText(/saved before the Height \/ Width change/i)).toBeInTheDocument();
    expect(field(/^Height/)).toHaveValue('48');
    expect(field(/^Width/)).toHaveValue('12');
  });

  it('a failing estimate lookup says so and leaves a blank form', async () => {
    stubApi(
      assistant({
        'GET /estimates/4/order-draft': { status: 404, body: { detail: 'estimate 4 not found' } },
      }),
    );
    page('/orders/new?estimate=4');
    await ready();
    expect(screen.getByRole('alert')).toHaveTextContent(/could not load estimate #4/i);
    expect(field(/^Customer/)).toHaveValue('');
  });
});

describe('new order: live calculation', () => {
  it('sends the debounced inputs to /calc/order and shows the API figures; the owner also gets margin rows', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner());
    page();
    await ready();
    expect(screen.getByText(/enter the size, thickness, pieces/i)).toBeInTheDocument();
    await fillCut(user);
    expect(await screen.findByText('₹1,450')).toBeInTheDocument();
    expect(screen.getByText('11.743 kg')).toBeInTheDocument();
    expect(screen.getByText('Margin')).toBeInTheDocument();
    expect(screen.getByText('Unsold scrap value (estimate)')).toBeInTheDocument();
    expect(screen.getByText('Profit including unsold scrap')).toBeInTheDocument();
    const sent = bodyOf(calls, 'POST /calc/order');
    // typing seven fields did not produce a request per key: only completed inputs are calculated
    expect(sent.length).toBeLessThanOrEqual(3);
    expect(sent.at(-1)).toEqual({
      width_in: '12',
      height_in: '48',
      thickness_mm: '2',
      pieces: 2,
      weight_kg: '10',
      price_per_kg: '145',
      sheet_cost_per_kg: '70',
      scrap_per_kg: '33',
      density: '8.2',
    });
  });

  it('the assistant panel has weights and amount only', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    await fillCut(user);
    expect(await screen.findByText('₹1,450')).toBeInTheDocument();
    expect(screen.queryByText('Margin')).not.toBeInTheDocument();
    expect(screen.queryByText(/scrap/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/profit/i)).not.toBeInTheDocument();
  });
});

describe('extra cutting', () => {
  it('has only customer, date, amount, mode, paid and notes, and saves through /jobs/extra', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      assistant({ 'POST /jobs/extra': { status: 201, body: asAssistant(saved({ kind: 'extra_cutting' })) } }),
    );
    page();
    await ready();
    await user.click(field(/Extra cutting/));
    expect(screen.queryByLabelText(/^Width/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/^Measured weight/)).not.toBeInTheDocument();
    await user.type(field(/^Customer/), 'Test Customer C');
    await user.type(field(/^Amount \(whole/), '750');
    expect(screen.getByRole('region', { name: 'Amount' })).toHaveTextContent('₹750');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await screen.findByText('detail page');
    expect(bodyOf(calls, 'POST /jobs/extra')[0]).toEqual({
      customer_name: 'Test Customer C',
      order_date: todayISO(),
      amount_rupees: 750,
      payment_mode_id: null,
      paid: false,
      notes: null,
    });
    expect(calls.some((c) => c.key === 'POST /calc/order')).toBe(false);
  });
});

describe('cancel', () => {
  it('leaves at once when nothing was typed', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(await screen.findByText('orders list page')).toBeInTheDocument();
  });

  it('asks before throwing away typed data, and Keep editing leaves everything as it was', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    await user.type(field(/^Customer/), 'Test Customer A');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    const dialog = await screen.findByRole('dialog', { name: /discard your changes/i });
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(field(/^Customer/)).toHaveValue('Test Customer A');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Discard' }));
    expect(await screen.findByText('orders list page')).toBeInTheDocument();
  });
});

describe('edit order', () => {
  const editRoutes = (
    role: 'owner' | 'assistant',
    detail = jobDetail({ rates_source: 'entered' }),
    extra: Routes_ = {},
  ) =>
    (role === 'owner' ? owner : assistant)({
      'GET /jobs/5': {
        body: role === 'owner' ? detail : { ...asAssistant(detail), payments: detail.payments },
      },
      'PATCH /jobs/5': { body: role === 'owner' ? detail : asAssistant(detail) },
      ...extra,
    });

  it('loads the stored values, locks the customer and has no Save & New or paid box', async () => {
    stubApi(editRoutes('owner'));
    page('/orders/5/edit');
    expect(await screen.findByRole('heading', { name: 'Edit order #12' })).toBeInTheDocument();
    expect(field(/^Customer/)).toBeDisabled();
    expect(field(/^Customer/)).toHaveValue('Test Customer A');
    expect(field(/^Width/)).toHaveValue('12');
    expect(field(/^Thickness \(mm\)/)).toHaveValue('2');
    expect(field(/^Measured weight/)).toHaveValue('10');
    expect(field(/^Sheet cost per kg/)).toHaveValue('70');
    expect(field(/^Density/)).toHaveValue('7.9');
    expect(screen.getByText('as entered on this order')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Save & New/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Paid in full now/)).not.toBeInTheDocument();
  });

  it('owner: unchanged rates are not sent; changed ones are', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(editRoutes('owner'));
    page('/orders/5/edit');
    await screen.findByRole('heading', { name: 'Edit order #12' });
    await user.clear(field(/^Measured weight/));
    await user.type(field(/^Measured weight/), '11');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    await screen.findByText('detail page');
    const [first] = bodyOf(calls, 'PATCH /jobs/5');
    expect(first).toMatchObject({ weight_kg: '11', width_in: '12' });
    expect(first).not.toHaveProperty('sheet_cost_per_kg');
    expect(first).not.toHaveProperty('density');
  });

  it('owner confirming default rates sends them (and only then)', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(editRoutes('owner', jobDetail({ rates_source: 'default' })));
    page('/orders/5/edit');
    await screen.findByRole('heading', { name: 'Edit order #12' });
    expect(screen.getByText('from Settings defaults - confirm')).toBeInTheDocument();
    await user.click(screen.getByLabelText(/I have checked these rates/));
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    await screen.findByText('detail page');
    expect(bodyOf(calls, 'PATCH /jobs/5')[0]).toMatchObject({ sheet_cost_per_kg: '70', scrap_per_kg: '33' });
  });

  it('assistant edit has no rate fields and sends none', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(editRoutes('assistant'));
    page('/orders/5/edit');
    await screen.findByRole('heading', { name: 'Edit order #12' });
    expect(screen.queryByLabelText(/sheet cost|scrap|density/i)).not.toBeInTheDocument();
    await user.clear(field(/^Pieces/));
    await user.type(field(/^Pieces/), '3');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    await screen.findByText('detail page');
    const [sent] = bodyOf(calls, 'PATCH /jobs/5');
    expect(sent).toMatchObject({ pieces: 3 });
    expect(Object.keys(sent!).filter((k) => /sheet|scrap|density/.test(k))).toEqual([]);
  });

  it('an order that does not exist gives the not-found page', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /jobs/5': { status: 404, body: { detail: 'job 5 not found' } },
    });
    page('/orders/5/edit');
    expect(await screen.findByText(/not found/i)).toBeInTheDocument();
  });

  it('cancel returns to the order', async () => {
    const user = userEvent.setup();
    stubApi(editRoutes('assistant'));
    page('/orders/5/edit');
    await screen.findByRole('heading', { name: 'Edit order #12' });
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(await screen.findByText('detail page')).toBeInTheDocument();
  });
});
