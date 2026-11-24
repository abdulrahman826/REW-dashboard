import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { asAssistant, auditCreate, jobDetail, payment, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import OrderDetail from './OrderDetail';

afterEach(() => vi.unstubAllGlobals());

function page() {
  return renderApp(
    <Routes>
      <Route path="/orders/:id" element={<OrderDetail />} />
      <Route path="/orders" element={<p>orders list page</p>} />
    </Routes>,
    { route: '/orders/5' },
  );
}
const ownerRoutes = (detail = jobDetail()) => ({
  'GET /me': { body: session('owner') },
  'GET /reference': { body: reference },
  'GET /jobs/5': { body: detail },
  'GET /jobs/5/history': { body: { items: [auditCreate], total: 1 } },
  'GET /jobs/5/events': { body: { items: [], total: 0 } },
});
const assistantRoutes = (detail = jobDetail()) => ({
  'GET /me': { body: session('assistant') },
  'GET /reference': { body: reference },
  'GET /jobs/5': { body: { ...asAssistant(detail), payments: detail.payments } },
  'GET /jobs/5/events': { body: { items: [], total: 0 } },
});

describe('order detail', () => {
  it('shows the order fields, the calculation breakdown and the payments', async () => {
    stubApi(ownerRoutes());
    page();
    expect(await screen.findByRole('heading', { name: 'Order #12' })).toBeInTheDocument();
    const order = screen.getByRole('region', { name: 'Order' });
    expect(order).toHaveTextContent('Test Customer A');
    expect(order).toHaveTextContent('20-Oct-2026');
    expect(order).toHaveTextContent('H 48 × W 12 in');
    expect(order).toHaveTextContent('2 mm');
    expect(order).toHaveTextContent('10.000 kg');
    expect(order).toHaveTextContent('Cash');
    const calc = screen.getByRole('region', { name: 'Calculation' });
    expect(calc).toHaveTextContent('11.743 kg');
    expect(calc).toHaveTextContent('1.743 kg');
    expect(calc).toHaveTextContent('₹1,450');
    expect(calc).toHaveTextContent('₹500');
    expect(calc).toHaveTextContent('₹950');
    const payments = screen.getByRole('table', { name: 'Payments' });
    expect(payments).toHaveTextContent('21-Oct-2026');
    expect(payments).toHaveTextContent('RECORDED');
  });

  it('owner also sees cost, margin, unrealized scrap, Profit including unsold scrap and the history timeline', async () => {
    stubApi(ownerRoutes());
    page();
    const block = await screen.findByLabelText('Cost and margin (owner only)');
    expect(block).toHaveTextContent('Margin');
    expect(block).toHaveTextContent('Unsold scrap value (estimate)');
    expect(block).toHaveTextContent('Profit including unsold scrap');
    expect(block).toHaveTextContent('Entered by the owner');
    const history = screen.getByRole('region', { name: 'History' });
    expect(await within(history).findByText(/Created/)).toBeInTheDocument();
    expect(history).toHaveTextContent('owner-test');
  });

  it('owner sees the DEFAULT RATES flag on such an order', async () => {
    stubApi(ownerRoutes(jobDetail({ rates_source: 'default' })));
    page();
    await screen.findByRole('heading', { name: 'Order #12' });
    expect(screen.getAllByText('DEFAULT RATES').length).toBeGreaterThan(0);
  });

  it('assistant sees weights and amounts only: no cost block, no history, no delete, no void', async () => {
    const { calls } = stubApi(assistantRoutes());
    page();
    await screen.findByRole('heading', { name: 'Order #12' });
    expect(screen.queryByLabelText('Cost and margin (owner only)')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'History' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Void' })).not.toBeInTheDocument();
    expect(screen.queryByText(/margin|profit|scrap|DEFAULT RATES|density/i)).not.toBeInTheDocument();
    expect(calls.some((c) => c.key.includes('history'))).toBe(false);
    expect(screen.getByRole('link', { name: 'Edit' })).toHaveAttribute('href', '/orders/5/edit');
    expect(screen.getByRole('button', { name: 'Add payment' })).toBeInTheDocument();
  });

  it('flags voided payments with their reason', async () => {
    stubApi(ownerRoutes(jobDetail({}, [payment({ id: 2, voided: true, void_reason: 'entered twice' })])));
    page();
    const payments = await screen.findByRole('table', { name: 'Payments' });
    expect(payments).toHaveTextContent('VOIDED');
    expect(payments).toHaveTextContent('entered twice');
    expect(within(payments).queryByRole('button', { name: 'Void' })).not.toBeInTheDocument();
  });

  it('delete: the reason is required and the dialog states the exact credit the payments become', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...ownerRoutes(),
      'POST /jobs/5/delete': { body: { ok: true } },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Delete' }));
    const dialog = await screen.findByRole('dialog', { name: /delete order #12/i });
    expect(dialog).toHaveTextContent('₹500');
    expect(dialog).toHaveTextContent(/stay as credit for Test Customer A/i);
    expect(dialog).toHaveTextContent(/not deleted/i);
    const confirm = within(dialog).getByRole('button', { name: 'Delete order' });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/reason for deleting/i), '   ');
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/reason for deleting/i), 'duplicate entry');
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    expect(await screen.findByText('orders list page')).toBeInTheDocument();
    const sent = calls.find((c) => c.key === 'POST /jobs/5/delete')!;
    expect(JSON.parse(String(sent.init?.body))).toEqual({ reason: 'duplicate entry' });
  });

  it('delete of an order without payments says no credit is created', async () => {
    const user = userEvent.setup();
    stubApi(ownerRoutes(jobDetail({ paid_paise: 0, due_paise: 145000 }, [])));
    page();
    await user.click(await screen.findByRole('button', { name: 'Delete' }));
    expect(await screen.findByRole('dialog')).toHaveTextContent(/no payments, so no customer credit/i);
  });

  it('opens the shared payment dialog for this order', async () => {
    const user = userEvent.setup();
    stubApi(ownerRoutes());
    page();
    await user.click(await screen.findByRole('button', { name: 'Add payment' }));
    const dialog = await screen.findByRole('dialog', { name: /order #12/i });
    expect(dialog).toHaveTextContent('Test Customer A');
    expect(dialog).toHaveTextContent('due ₹950');
  });

  it('voiding a payment needs a reason', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...ownerRoutes(),
      'POST /payments/1/void': { body: payment({ voided: true, void_reason: 'wrong order' }) },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Void' }));
    const dialog = await screen.findByRole('dialog', { name: 'Void payment' });
    const confirm = within(dialog).getByRole('button', { name: 'Void payment' });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/reason for voiding/i), 'wrong order');
    await user.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /payments/1/void')).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /payments/1/void')!.init?.body))).toEqual({
      reason: 'wrong order',
    });
  });

  it('print button opens the print dialog and the slip carries the business header', async () => {
    const user = userEvent.setup();
    const print = vi.fn();
    vi.stubGlobal('print', print);
    stubApi(ownerRoutes());
    page();
    await user.click(await screen.findByRole('button', { name: 'Print order slip' }));
    expect(print).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText('Test Workshop').length).toBeGreaterThan(0);
  });

  it('the slip invents no business name when Settings has none', async () => {
    stubApi({
      ...ownerRoutes(),
      'GET /reference': {
        body: { ...reference, business: { name: '', address: '', phone: '', quote_footer: '' } },
      },
    });
    page();
    await screen.findByRole('button', { name: 'Print order slip' });
    expect(document.querySelector('.slip-head strong')).toBeNull();
    expect(document.querySelector('.slip-head')?.textContent).toBe('Order slip');
  });

  it('extra cutting orders show the simplified view', async () => {
    stubApi(
      ownerRoutes(
        jobDetail(
          {
            kind: 'extra_cutting',
            width_in: null,
            height_in: null,
            thickness_mm: null,
            pieces: null,
            weight_kg: null,
            price_per_kg: null,
            sheet_weight_kg: null,
            waste_kg: null,
            density: null,
            amount_rupees: 750,
            paid_paise: 0,
            due_paise: 75000,
          },
          [],
        ),
      ),
    );
    page();
    await screen.findByRole('heading', { name: 'Order #12' });
    expect(screen.getByRole('region', { name: 'Order' })).toHaveTextContent('Extra cutting');
    expect(screen.queryByText('Measured weight')).not.toBeInTheDocument();
    expect(screen.queryByText('Sheet weight')).not.toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Calculation' })).toHaveTextContent('₹750');
  });

  it('negative waste is flagged', async () => {
    stubApi(ownerRoutes(jobDetail({ negative_waste: true, waste_kg: -0.5 })));
    page();
    expect(await screen.findByText('CHECK WEIGHT')).toBeInTheDocument();
  });

  it('an order that does not exist (or was deleted) says so', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /jobs/5': { status: 404, body: { detail: 'job 5 not found' } },
      'GET /jobs/5/history': { status: 404, body: { detail: 'job 5 not found' } },
    });
    page();
    expect(await screen.findByText('Order not found')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to orders' })).toBeInTheDocument();
  });

  it('other load errors offer Retry', async () => {
    stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /jobs/5': { status: 500, body: { detail: 'boom' } },
      'GET /jobs/5/history': { body: { items: [], total: 0 } },
    });
    page();
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });
});
