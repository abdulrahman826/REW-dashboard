import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { asAssistant, jobDetail, payment, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import { advanceRoomPaise, isBilled, isOpenOrder, statusChip } from './lifecycle';
import OrderDetail from './OrderDetail';

afterEach(() => vi.unstubAllGlobals());

const open = (lifecycle: 'pending' | 'in_progress', over = {}) =>
  jobDetail(
    {
      lifecycle,
      status: 'OPEN',
      amount_rupees: 0,
      due_paise: 0,
      weight_kg: null,
      expected_amount_rupees: 4500,
      advance_paise: 150000,
      paid_paise: 150000,
      sheet_weight_kg: null,
      waste_kg: null,
      sheet_cost: null,
      margin: undefined,
      ...over,
    },
    [payment({ amount_paise: 150000, purpose: 'advance', reference: 'UTR55' })],
  );
const events = {
  items: [
    {
      id: 1,
      at: '2026-10-20T09:30:00Z',
      user: 'owner-test',
      kind: 'confirmed',
      from_status: null,
      to_status: 'pending',
      details: null,
    },
  ],
  total: 1,
};

function page() {
  return renderApp(
    <Routes>
      <Route path="/orders/:id" element={<OrderDetail />} />
    </Routes>,
    { route: '/orders/5' },
  );
}
const routes = (role: 'owner' | 'assistant', detail: ReturnType<typeof open>) => ({
  'GET /me': { body: session(role) },
  'GET /reference': { body: reference },
  'GET /jobs/5': { body: role === 'owner' ? detail : { ...asAssistant(detail), payments: detail.payments } },
  'GET /jobs/5/events': { body: events },
  'GET /jobs/5/history': { body: { items: [], total: 0 } },
});

describe('lifecycle helpers', () => {
  it('knows which orders carry a bill and what the status chip says', () => {
    expect(isBilled({ lifecycle: 'legacy' })).toBe(true);
    expect(isBilled({ lifecycle: 'completed' })).toBe(true);
    expect(isBilled({ lifecycle: 'pending' })).toBe(false);
    expect(isOpenOrder({ lifecycle: 'in_progress' })).toBe(true);
    expect(isOpenOrder({ lifecycle: 'cancelled' })).toBe(false);
    expect(statusChip({ lifecycle: 'completed', status: 'PAID' })).toEqual({ tone: 'ok', text: 'PAID' });
    expect(statusChip({ lifecycle: 'legacy', status: 'DUE' })).toEqual({ tone: 'warn', text: 'DUE' });
    expect(statusChip({ lifecycle: 'pending', status: 'OPEN' }).text).toBe('PENDING');
    expect(statusChip({ lifecycle: 'in_progress', status: 'OPEN' }).text).toBe('IN PROGRESS');
    expect(statusChip({ lifecycle: 'cancelled', status: 'OPEN' }).text).toBe('CANCELLED');
  });

  it('advance room is the estimate minus what is held, never below zero', () => {
    expect(advanceRoomPaise({ expected_amount_rupees: 4500, advance_paise: 150000 })).toBe(300000);
    expect(advanceRoomPaise({ expected_amount_rupees: 100, advance_paise: 150000 })).toBe(0);
    expect(advanceRoomPaise({ expected_amount_rupees: null, advance_paise: 0 })).toBe(0);
  });
});

describe('order detail of an order without a bill', () => {
  it('a pending order shows the expected value and the advance, no bill, no edit, no margin', async () => {
    stubApi(routes('owner', open('pending')));
    page();
    expect(await screen.findByRole('heading', { name: 'Order #12' })).toBeInTheDocument();
    expect(screen.getByText('PENDING')).toBeInTheDocument();
    const calc = screen.getByRole('region', { name: 'Calculation' });
    expect(calc).toHaveTextContent('Expected from the estimate');
    expect(calc).toHaveTextContent('₹4,500');
    expect(calc).toHaveTextContent('Advance held');
    expect(calc).toHaveTextContent('₹1,500');
    expect(calc).toHaveTextContent('Not billed yet');
    expect(screen.queryByLabelText('Cost and margin (owner only)')).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Start work' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add advance' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel order' })).toBeInTheDocument();
    expect(await screen.findByText(/Order confirmed from the estimate/)).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Payments' })).toHaveTextContent('UTR55');
    expect(screen.getByRole('table', { name: 'Payments' })).toHaveTextContent('Advance');
  });

  it('a worker can start and complete but never sees Cancel order', async () => {
    stubApi(routes('assistant', open('in_progress')));
    page();
    expect(await screen.findByRole('button', { name: 'Complete and bill' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cancel order' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Mark completed' })).not.toBeInTheDocument();
  });

  it('starting work posts to /start', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...routes('owner', open('pending')),
      'POST /jobs/5/start': { body: open('in_progress') },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Start work' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /jobs/5/start')).toBe(true));
  });

  it('completing asks for the actual weight, never sends an adjustment from a worker, and posts the final bill inputs', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...routes('assistant', open('in_progress')),
      'POST /jobs/5/complete': { body: jobDetail({ lifecycle: 'completed', amount_rupees: 8000 }) },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Complete and bill' }));
    const dialog = await screen.findByRole('dialog', { name: /complete order #12/i });
    expect(within(dialog).queryByLabelText(/adjustment/i)).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Complete and bill' }));
    expect(await within(dialog).findByText(/actual finished weight in kg/i)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/actual finished weight/i), '40');
    await user.click(within(dialog).getByRole('button', { name: 'Complete and bill' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /jobs/5/complete')).toBe(true));
    const body = JSON.parse(
      String(calls.find((c) => c.key === 'POST /jobs/5/complete')?.init?.body),
    ) as Record<string, unknown>;
    expect(body.final_weight_kg).toBe('40');
    expect(body.final_price_per_kg).toBe('145');
    expect(body).not.toHaveProperty('bill_adjustment_rupees');
  });

  it('the Complete step has no discount field, even for the owner: the adjustment is a later step', async () => {
    const user = userEvent.setup();
    stubApi(routes('owner', open('in_progress')));
    page();
    await user.click(await screen.findByRole('button', { name: 'Complete and bill' }));
    const dialog = await screen.findByRole('dialog', { name: /complete order #12/i });
    expect(within(dialog).queryByLabelText(/adjustment|discount/i)).not.toBeInTheDocument();
  });

  it('after the bill is calculated the owner can give a discount, only with a reason, and sees the final bill', async () => {
    const user = userEvent.setup();
    const done = jobDetail({ lifecycle: 'completed', status: 'DUE', amount_rupees: 1450, paid_paise: 50000, due_paise: 95000 });
    const { calls } = stubApi({
      ...routes('owner', done),
      'POST /jobs/5/adjust-bill': { body: { ...done, amount_rupees: 1350, bill_adjustment_rupees: -100 } },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Give a discount or add an extra charge' }));
    const dialog = await screen.findByRole('dialog', { name: /change the final bill of order #12/i });
    expect(dialog).toHaveTextContent('Bill from the weight and the price: ₹1,450');
    await user.type(within(dialog).getByLabelText(/amount \(whole rupees\)/i), '100');
    expect(dialog).toHaveTextContent('Final bill: ₹1,350');
    await user.click(within(dialog).getByRole('button', { name: 'Save final bill' }));
    expect(await within(dialog).findByText(/say why the bill is changed/i)).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /jobs/5/adjust-bill')).toBe(false);
    await user.type(within(dialog).getByLabelText(/reason/i), 'regular customer');
    await user.click(within(dialog).getByRole('button', { name: 'Save final bill' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /jobs/5/adjust-bill')).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /jobs/5/adjust-bill')?.init?.body))).toEqual({
      adjustment_rupees: -100,
      note: 'regular customer',
    });
  });

  it('an extra charge is sent as a positive number, and an adjusted bill shows the working and can be removed', async () => {
    const user = userEvent.setup();
    const adjusted = jobDetail({
      lifecycle: 'completed',
      status: 'DUE',
      amount_rupees: 1350,
      bill_adjustment_rupees: -100,
      bill_note: 'regular customer',
    });
    const { calls } = stubApi({
      ...routes('owner', adjusted),
      'POST /jobs/5/adjust-bill': { body: { ...adjusted, amount_rupees: 1450, bill_adjustment_rupees: 0 } },
    });
    page();
    const calc = await screen.findByRole('region', { name: 'Calculation' });
    expect(calc).toHaveTextContent('Bill from weight and price');
    expect(calc).toHaveTextContent('Discount');
    expect(calc).toHaveTextContent('regular customer');
    expect(calc).toHaveTextContent('Final bill');
    await user.click(screen.getByRole('button', { name: 'Change the discount or extra charge' }));
    const dialog = await screen.findByRole('dialog', { name: /change the final bill/i });
    await user.click(within(dialog).getByRole('button', { name: 'Remove the change' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /jobs/5/adjust-bill')).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /jobs/5/adjust-bill')?.init?.body))).toEqual({
      adjustment_rupees: 0,
      note: null,
    });
  });

  it('a worker never sees the adjustment button', async () => {
    stubApi(routes('assistant', jobDetail({ lifecycle: 'completed', status: 'DUE' })));
    page();
    expect(await screen.findByRole('heading', { name: 'Order #12' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /discount or add an extra charge/i })).not.toBeInTheDocument();
  });

  it('cancelling needs a reason and says the advance becomes customer credit, not income', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...routes('owner', open('pending')),
      'POST /jobs/5/cancel': {
        body: { ...open('pending'), lifecycle: 'cancelled', advance_to_credit_paise: 150000 },
      },
    });
    page();
    await user.click(await screen.findByRole('button', { name: 'Cancel order' }));
    const dialog = await screen.findByRole('dialog', { name: /cancel order #12/i });
    expect(dialog).toHaveTextContent('₹1,500');
    expect(dialog).toHaveTextContent(/becomes customer credit/i);
    const confirm = within(dialog).getByRole('button', { name: 'Cancel order' });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/reason for cancelling/i), 'customer withdrew');
    await user.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /jobs/5/cancel')).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /jobs/5/cancel')?.init?.body))).toEqual({
      reason: 'customer withdrew',
    });
  });

  it('a legacy order says it was recorded before tracking and the owner may mark it completed', async () => {
    stubApi(routes('owner', jobDetail({ lifecycle: 'legacy' })));
    page();
    expect(await screen.findByText(/recorded before progress was tracked/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Mark completed' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Edit' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Start work' })).not.toBeInTheDocument();
  });
});
