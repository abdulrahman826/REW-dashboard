import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import type { CustomerDetail as Detail } from '../../api/types';
import { asAssistant, customerDetail, customerItem, job, payment, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import CustomerDetail from './CustomerDetail';

afterEach(() => vi.unstubAllGlobals());

function Probe() {
  const { pathname } = useLocation();
  return <output data-testid="url">{pathname}</output>;
}
function page(route = '/customers/7') {
  return renderApp(
    <>
      <Routes>
        <Route path="/customers" element={<p>customers list page</p>} />
        <Route path="/customers/:id" element={<CustomerDetail />} />
        <Route path="/orders/:id" element={<p>order page</p>} />
      </Routes>
      <Probe />
    </>,
    { route },
  );
}

const A = customerItem();
const B = customerItem({
  id: 8,
  name: 'Test Customer B',
  phone: null,
  place: 'Other Town',
  orders: 5,
  open_orders: 2,
  outstanding_paise: 120000,
  credit_paise: 0,
});
const asOwner = { 'GET /me': { body: session('owner') } };
const asAssistantSession = { 'GET /me': { body: session('assistant') } };
const base = (detail: Detail = customerDetail()) => ({
  'GET /reference': { body: reference },
  'GET /customers/7': { body: detail },
  'GET /customers': { body: { items: [A, B], total: 2 } },
});
const bodies = (calls: { key: string; init?: RequestInit }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => JSON.parse(String(c.init?.body ?? 'null')) as unknown);

describe('customer detail', () => {
  it('shows the four balances as separate labelled figures and never a net number', async () => {
    stubApi({ ...asOwner, ...base() });
    page();
    const card = await screen.findByRole('region', { name: 'Balances' });
    const labels = within(card)
      .getAllByRole('term')
      .map((t) => t.textContent);
    const values = within(card)
      .getAllByRole('definition')
      .map((d) => d.textContent);
    expect(labels).toEqual(['Invoiced', 'Collected', 'Outstanding', 'Credit']);
    expect(values).toEqual(['₹3,450', '₹2,500', '₹950', '₹300']);
    // 950 - 300 = 650 and 950 + 300 = 1,250 must not appear anywhere on the card
    expect(card.textContent).not.toMatch(/₹650|₹1,250/);
    expect(card.textContent).not.toMatch(/\bnet\b/i);
    expect(card).toHaveTextContent('credit is not subtracted from outstanding');
  });

  it('lists open orders, recent orders and payments, voided payments struck through with the reason', async () => {
    const detail = customerDetail({
      payments: [
        payment(),
        payment({
          id: 3,
          amount_paise: 7500,
          voided: true,
          void_reason: 'entered twice',
          paid_on: '2026-10-18',
        }),
        payment({ id: 2, job_id: null, order_no: null, amount_paise: 30000 }),
      ],
    });
    stubApi({ ...asOwner, ...base(detail) });
    page();
    const open = await screen.findByRole('region', { name: 'Open orders' });
    expect(within(open).getByRole('link', { name: '#12' })).toHaveAttribute('href', '/orders/5');
    const recent = screen.getByRole('region', { name: 'Recent orders' });
    expect(within(recent).getByRole('link', { name: '#11' })).toBeInTheDocument();
    const payments = screen.getByRole('region', { name: 'Payments' });
    const voided = within(payments).getByText('18-Oct-2026').closest('tr')!;
    expect(voided.querySelectorAll('.struck').length).toBeGreaterThanOrEqual(3);
    expect(voided).toHaveTextContent('VOIDED');
    expect(voided).toHaveTextContent('entered twice');
    expect(within(payments).getByText('Customer credit')).toBeInTheDocument();
    expect(within(payments).getAllByRole('link', { name: 'Order #12' })[0]).toHaveAttribute(
      'href',
      '/orders/5',
    );
    const live = within(payments).getAllByText('RECORDED');
    expect(live).toHaveLength(2);
  });

  it('empty customer: empty messages in each table', async () => {
    stubApi({
      ...asOwner,
      ...base(
        customerDetail({
          open_orders: [],
          recent_orders: [],
          payments: [],
          invoiced_paise: 0,
          collected_paise: 0,
          outstanding_paise: 0,
          credit_paise: 0,
        }),
      ),
    });
    page();
    expect(await screen.findByText('No open orders')).toBeInTheDocument();
    expect(screen.getByText('No orders yet')).toBeInTheDocument();
    expect(screen.getByText('No payments recorded yet')).toBeInTheDocument();
  });

  it('shows not found for an unknown (or merged-away, for the assistant) customer', async () => {
    stubApi({
      ...asAssistantSession,
      'GET /customers/7': { status: 404, body: { detail: 'customer 7 not found' } },
    });
    page();
    expect(await screen.findByText('Customer not found')).toBeInTheDocument();
  });

  it('a merged-away customer (owner) shows where it went and offers no actions', async () => {
    stubApi({
      ...asOwner,
      ...base(customerDetail({ merged_into: 8, open_orders: [], outstanding_paise: 0 })),
    });
    page();
    expect(await screen.findByText(/was merged into/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'customer #8' })).toHaveAttribute('href', '/customers/8');
    for (const name of ['Record payment', 'Merge', 'Edit contact']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
  });

  describe('role gating', () => {
    it('the owner has Record payment, Print statement, Export Excel statement, Merge and Void', async () => {
      stubApi({ ...asOwner, ...base() });
      page();
      await screen.findByRole('region', { name: 'Balances' });
      expect(screen.getByRole('button', { name: 'Record payment' })).toBeInTheDocument();
      expect(screen.getByRole('link', { name: 'Print statement' })).toHaveAttribute(
        'href',
        '/print/statement/7',
      );
      expect(screen.getByRole('button', { name: 'Export Excel statement' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Merge' })).toBeInTheDocument();
      expect(screen.getAllByRole('button', { name: 'Void' }).length).toBeGreaterThan(0);
    });

    it('the assistant records payments, applies credit and prints, but has no merge, export or void', async () => {
      stubApi({
        ...asAssistantSession,
        ...base(customerDetail({ open_orders: [asAssistant(job())], recent_orders: [asAssistant(job())] })),
      });
      page();
      await screen.findByRole('region', { name: 'Balances' });
      expect(screen.getByRole('button', { name: 'Record payment' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Apply credit' })).toBeInTheDocument();
      expect(screen.getByRole('link', { name: 'Print statement' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Edit contact' })).toBeInTheDocument();
      for (const name of [/merge/i, /export/i, /void/i]) {
        expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
        expect(screen.queryByRole('link', { name })).not.toBeInTheDocument();
      }
    });
  });

  describe('Apply credit', () => {
    const cases: [string, number, number, boolean][] = [
      ['credit and outstanding', 30000, 95000, true],
      ['credit but nothing outstanding', 30000, 0, false],
      ['outstanding but no credit', 0, 95000, false],
      ['neither', 0, 0, false],
    ];
    it.each(cases)(
      'is visible only when both are above zero: %s',
      async (_name, credit, outstanding, visible) => {
        stubApi({
          ...asOwner,
          ...base(customerDetail({ credit_paise: credit, outstanding_paise: outstanding })),
        });
        page();
        await screen.findByRole('region', { name: 'Balances' });
        expect(screen.queryByRole('button', { name: 'Apply credit' }) !== null).toBe(visible);
      },
    );

    it('confirmation states the exact amount and that collected does not change; confirming calls the API once', async () => {
      const user = userEvent.setup();
      const { calls } = stubApi({
        ...asOwner,
        ...base(),
        'POST /customers/7/apply-credit': {
          body: { applied_paise: 30000, payments: [payment({ id: 9, amount_paise: 30000 })] },
        },
      });
      page();
      await user.click(await screen.findByRole('button', { name: 'Apply credit' }));
      const dialog = await screen.findByRole('dialog', { name: 'Apply credit' });
      expect(dialog).toHaveTextContent(
        "Move ₹300 of credit onto this customer's oldest open orders. Total collected does not change.",
      );
      await user.click(within(dialog).getByRole('button', { name: 'Apply credit' }));
      await waitFor(() =>
        expect(calls.filter((c) => c.key === 'POST /customers/7/apply-credit')).toHaveLength(1),
      );
      expect(await screen.findByText('Applied ₹300 of credit')).toBeInTheDocument();
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      // the customer is read again after the action
      expect(calls.filter((c) => c.key === 'GET /customers/7').length).toBeGreaterThan(1);
    });

    it('when the credit is larger than the outstanding amount only the outstanding amount moves', async () => {
      const user = userEvent.setup();
      stubApi({ ...asOwner, ...base(customerDetail({ credit_paise: 50000, outstanding_paise: 20000 })) });
      page();
      await user.click(await screen.findByRole('button', { name: 'Apply credit' }));
      const dialog = await screen.findByRole('dialog', { name: 'Apply credit' });
      expect(dialog).toHaveTextContent('Move ₹200 of credit onto');
      expect(dialog).toHaveTextContent('stays as credit');
    });
  });

  describe('contact edit', () => {
    it('sends only the changed fields; a cleared phone is null', async () => {
      const user = userEvent.setup();
      const { calls } = stubApi({
        ...asOwner,
        ...base(),
        'PATCH /customers/7': {
          body: { id: 7, name: 'Test Customer A', phone: null, place: 'New Place', notes: null },
        },
      });
      page();
      await user.click(await screen.findByRole('button', { name: 'Edit contact' }));
      await user.clear(screen.getByLabelText('Phone'));
      const place = screen.getByLabelText('Place');
      await user.clear(place);
      await user.type(place, ' New Place ');
      await user.click(screen.getByRole('button', { name: 'Save contact' }));
      await waitFor(() =>
        expect(bodies(calls, 'PATCH /customers/7')).toEqual([{ phone: null, place: 'New Place' }]),
      );
      expect(await screen.findByText('Contact saved')).toBeInTheDocument();
    });

    it('refuses an empty name without calling the API', async () => {
      const user = userEvent.setup();
      const { calls } = stubApi({ ...asOwner, ...base() });
      page();
      await user.click(await screen.findByRole('button', { name: 'Edit contact' }));
      await user.clear(screen.getByLabelText(/Name/));
      await user.click(screen.getByRole('button', { name: 'Save contact' }));
      expect(await screen.findByText('Enter the customer name')).toBeInTheDocument();
      expect(bodies(calls, 'PATCH /customers/7')).toHaveLength(0);
    });

    it('maps a 422 to the field', async () => {
      const user = userEvent.setup();
      stubApi({
        ...asOwner,
        ...base(),
        'PATCH /customers/7': {
          status: 422,
          body: {
            detail: 'phone: must be at most 32 characters',
            errors: [{ field: 'phone', message: 'must be at most 32 characters' }],
          },
        },
      });
      page();
      await user.click(await screen.findByRole('button', { name: 'Edit contact' }));
      await user.type(screen.getByLabelText('Phone'), '1');
      await user.click(screen.getByRole('button', { name: 'Save contact' }));
      expect(
        await screen.findByText('must be at most 32 characters', { selector: '.field-error' }),
      ).toBeInTheDocument();
    });

    const conflict = {
      status: 409,
      body: { detail: 'A customer with this name already exists - merge the two customers instead' },
    };

    it('409 duplicate name: the message, and the owner (only) is offered "Merge instead"', async () => {
      const user = userEvent.setup();
      stubApi({ ...asOwner, ...base(), 'PATCH /customers/7': conflict });
      page();
      await user.click(await screen.findByRole('button', { name: 'Edit contact' }));
      const name = screen.getByLabelText(/Name/);
      await user.clear(name);
      await user.type(name, 'Test Customer B');
      await user.click(screen.getByRole('button', { name: 'Save contact' }));
      expect(await screen.findByText(/already exists - merge the two customers instead/)).toBeInTheDocument();
      expect(screen.getByText('Another customer already has this name')).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'Merge instead' }));
      const dialog = await screen.findByRole('dialog', { name: 'Merge Test Customer A' });
      // the customer with that name is looked up and preselected as the one to keep
      await within(dialog).findByLabelText(/Type the name of the customer to keep \(Test Customer B\)/);
    });

    it('409 duplicate name: the assistant gets the message but no merge', async () => {
      const user = userEvent.setup();
      stubApi({ ...asAssistantSession, ...base(), 'PATCH /customers/7': conflict });
      page();
      await user.click(await screen.findByRole('button', { name: 'Edit contact' }));
      const name = screen.getByLabelText(/Name/);
      await user.clear(name);
      await user.type(name, 'Test Customer B');
      await user.click(screen.getByRole('button', { name: 'Save contact' }));
      expect(await screen.findByText(/already exists - merge the two customers instead/)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Merge instead' })).not.toBeInTheDocument();
    });
  });

  describe('merge', () => {
    const pickB = async (user: ReturnType<typeof userEvent.setup>) => {
      await user.click(await screen.findByRole('button', { name: 'Merge' }));
      const dialog = await screen.findByRole('dialog', { name: 'Merge Test Customer A' });
      await user.type(within(dialog).getByLabelText('Customer to keep'), 'Test Customer B');
      await user.click(await within(dialog).findByRole('option', { name: /Test Customer B/ }));
      return dialog;
    };

    it('shows both customers from the API, needs the kept name typed, explains it is final, calls the API once and shows the moved counts', async () => {
      const user = userEvent.setup();
      const { calls } = stubApi({
        ...asOwner,
        ...base(),
        'GET /customers/8': {
          body: customerDetail({
            id: 8,
            name: 'Test Customer B',
            open_orders: [],
            recent_orders: [],
            payments: [],
          }),
        },
        'POST /customers/7/merge': { body: { moved: { orders: 3, payments: 2, estimates: 1 } } },
      });
      page();
      const dialog = await pickB(user);

      const gone = within(dialog).getByRole('region', { name: 'Will disappear' });
      expect(gone).toHaveTextContent('Test Customer A');
      expect(gone).toHaveTextContent('3 (1 open)');
      expect(gone).toHaveTextContent('₹950');
      expect(gone).toHaveTextContent('₹300');
      const kept = within(dialog).getByRole('region', { name: 'Will be kept' });
      expect(kept).toHaveTextContent('Test Customer B');
      expect(kept).toHaveTextContent('5 (2 open)');
      expect(kept).toHaveTextContent('₹1,200');
      expect(dialog).toHaveTextContent('This cannot be undone from the screen.');

      const confirmButton = within(dialog).getByRole('button', { name: 'Merge customers' });
      expect(confirmButton).toBeDisabled();
      const typed = within(dialog).getByLabelText(
        /Type the name of the customer to keep \(Test Customer B\)/,
      );
      await user.type(typed, 'Test Customer');
      expect(confirmButton).toBeDisabled();
      expect(bodies(calls, 'POST /customers/7/merge')).toHaveLength(0);
      await user.type(typed, ' B');
      expect(confirmButton).toBeEnabled();
      await user.click(confirmButton);

      await waitFor(() => expect(screen.getByTestId('url').textContent).toBe('/customers/8'));
      expect(bodies(calls, 'POST /customers/7/merge')).toEqual([{ into_id: 8 }]);
      const notice = await screen.findByText(/was merged into/);
      expect(notice).toHaveTextContent(
        'Test Customer A was merged into Test Customer B: 3 orders, 2 payments and 1 estimates moved.',
      );
      expect(screen.getByRole('heading', { level: 1, name: 'Test Customer B' })).toBeInTheDocument();
      // the dialog does not follow us to the kept customer's page
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    it('a failure is shown in the dialog and the customer stays', async () => {
      const user = userEvent.setup();
      stubApi({
        ...asOwner,
        ...base(),
        'POST /customers/7/merge': { status: 404, body: { detail: 'customer 8 not found' } },
      });
      page();
      const dialog = await pickB(user);
      await user.type(within(dialog).getByLabelText(/Type the name/), 'test customer b');
      await user.click(within(dialog).getByRole('button', { name: 'Merge customers' }));
      expect(await within(dialog).findByText('customer 8 not found')).toBeInTheDocument();
      expect(screen.getByTestId('url').textContent).toBe('/customers/7');
    });

    it('cannot merge a customer into itself', async () => {
      const user = userEvent.setup();
      stubApi({ ...asOwner, ...base() });
      page();
      await user.click(await screen.findByRole('button', { name: 'Merge' }));
      const dialog = await screen.findByRole('dialog', { name: 'Merge Test Customer A' });
      await user.type(within(dialog).getByLabelText('Customer to keep'), 'Test Customer A');
      await user.click(await within(dialog).findByRole('option', { name: /Test Customer A/ }));
      expect(within(dialog).getByText('Pick a different customer')).toBeInTheDocument();
      expect(within(dialog).getByRole('button', { name: 'Merge customers' })).toBeDisabled();
    });
  });

  describe('Export Excel statement', () => {
    it('downloads the owner statement', async () => {
      const user = userEvent.setup();
      const create = vi.fn(() => 'blob:statement');
      vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() }));
      const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
      const { calls } = stubApi({
        ...asOwner,
        ...base(),
        'GET /export/customer/7.xlsx': {
          body: 'xlsx',
          headers: { 'Content-Disposition': 'attachment; filename=statement-test-customer-a-20261022.xlsx' },
        },
      });
      page();
      await user.click(await screen.findByRole('button', { name: 'Export Excel statement' }));
      expect(
        await screen.findByText('Downloaded statement-test-customer-a-20261022.xlsx'),
      ).toBeInTheDocument();
      expect(calls.some((c) => c.key === 'GET /export/customer/7.xlsx')).toBe(true);
      expect(create).toHaveBeenCalledTimes(1);
      expect(click).toHaveBeenCalledTimes(1);
      click.mockRestore();
    });
  });
});
