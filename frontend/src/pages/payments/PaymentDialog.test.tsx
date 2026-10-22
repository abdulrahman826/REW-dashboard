import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp, session, stubApi } from '../../test/utils';
import { PaymentDialog } from './PaymentDialog';

afterEach(() => vi.unstubAllGlobals());

const reference = {
  density: 8.2,
  thickness_mm: [1, 2],
  payment_modes: [
    { id: 1, name: 'Cash' },
    { id: 2, name: 'UPI' },
  ],
  business: { name: '', address: '', phone: '', quote_footer: '' },
  rates_configured: true,
  rounding: 'half-up (provisional)',
};
const customer = { id: 7, name: 'Test Customer A' };
const job = { id: 31, order_no: 12, due_paise: 145000, payment_mode_id: null };

const payment = (over: object) => ({
  id: 1,
  customer_id: 7,
  customer: 'Test Customer A',
  job_id: 31,
  order_no: 12,
  paid_on: '2026-10-22',
  amount_paise: 50000,
  mode_id: 1,
  mode: 'Cash',
  note: null,
  voided: false,
  void_reason: null,
  created_at: '2026-10-22T10:00:00Z',
  created_by: 'owner-test',
  ...over,
});

function setup(
  extra: Parameters<typeof stubApi>[0] = {},
  props: Partial<Parameters<typeof PaymentDialog>[0]> = {},
) {
  const api = stubApi({
    'GET /me': { body: session('owner') },
    'GET /reference': { body: reference },
    ...extra,
  });
  const onClose = vi.fn();
  renderApp(<PaymentDialog open customer={customer} job={job} onClose={onClose} {...props} />);
  return { ...api, onClose };
}
const posted = (calls: { key: string; init?: RequestInit }[]) =>
  calls.filter((c) => c.key === 'POST /payments').map((c) => JSON.parse(String(c.init?.body)) as unknown);

describe('PaymentDialog', () => {
  it('shows the target, requires an amount in whole rupees and does not call the API until it is valid', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    expect(await screen.findByRole('dialog', { name: /order #12/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/this order/i)).toBeChecked();
    expect(screen.getByLabelText(/date/i)).toHaveValue(new Date().toLocaleDateString('en-CA'));

    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    expect(await screen.findByText(/enter the amount received/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/amount received/i), '0');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    expect(await screen.findByText(/at least 1/i)).toBeInTheDocument();
    expect(posted(calls)).toHaveLength(0);
  });

  it('pays the order, then shows the payments created and the credit created', async () => {
    const user = userEvent.setup();
    const { calls } = setup({
      'POST /payments': {
        status: 201,
        body: {
          payments: [
            payment({ amount_paise: 145000 }),
            payment({ id: 2, job_id: null, order_no: null, amount_paise: 5000 }),
          ],
          credit_created_paise: 5000,
        },
      },
    });
    await screen.findByRole('dialog');
    await user.type(screen.getByLabelText(/amount received/i), '1,500');
    expect(screen.getByText(/the extra becomes customer credit/i)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText(/payment mode/i), 'UPI');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));

    expect(await screen.findByRole('dialog', { name: 'Payment recorded' })).toBeInTheDocument();
    expect(posted(calls)).toEqual([
      expect.objectContaining({ customer_id: 7, amount_rupees: 1500, job_id: 31, mode_id: 2, note: null }),
    ]);
    const table = screen.getByRole('table', { name: 'Payments created' });
    expect(table).toHaveTextContent('Order #12');
    expect(table).toHaveTextContent('Customer credit');
    const notice = screen.getByText(/customer credit created/i).closest('.banner');
    expect(notice).toHaveTextContent(/credit created: ₹50\./i);
    expect(notice).toHaveTextContent(/not applied automatically/i);
  });

  it('"oldest open orders first" sends no job_id, and says when no credit was created', async () => {
    const user = userEvent.setup();
    const { calls, onClose } = setup({
      'POST /payments': { status: 201, body: { payments: [payment({})], credit_created_paise: 0 } },
    });
    await screen.findByRole('dialog');
    await user.click(screen.getByLabelText(/oldest open orders first/i));
    await user.type(screen.getByLabelText(/amount received/i), '500');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    expect(await screen.findByText(/no credit was created/i)).toBeInTheDocument();
    // keyboard users land on Done (not on a vanished field)
    expect(screen.getByRole('button', { name: 'Done' })).toHaveFocus();
    expect(posted(calls)[0]).toMatchObject({ amount_rupees: 500, job_id: null });
    await user.click(screen.getByRole('button', { name: 'Done' }));
    expect(onClose).toHaveBeenCalled();
  });

  it('after a lost reply shows the advice, and Save again reuses the Idempotency-Key until a field changes', async () => {
    const user = userEvent.setup();
    let attempt = 0;
    const { calls } = setup({
      'POST /payments': () => {
        attempt += 1;
        if (attempt <= 2) throw new TypeError('connection reset');
        return { status: 201, body: { payments: [payment({})], credit_created_paise: 0 } };
      },
    });
    await screen.findByRole('dialog');
    await user.type(screen.getByLabelText(/amount received/i), '500');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The server may have received this. Check the payments/orders list before saving again - pressing Save again is safe and will not create a duplicate.',
    );
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    await waitFor(() => expect(attempt).toBe(2));
    await user.type(screen.getByLabelText(/amount received/i), '0');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    await screen.findByRole('dialog', { name: 'Payment recorded' });
    const keys = calls
      .filter((c) => c.key === 'POST /payments')
      .map((c) => (c.init?.headers as Record<string, string>)['Idempotency-Key']);
    expect(keys).toHaveLength(3);
    expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[0]);
  });

  it('without an order it applies to the oldest open orders and offers no choice', async () => {
    setup({}, { job: null });
    expect(await screen.findByRole('dialog', { name: 'Add payment' })).toBeInTheDocument();
    expect(screen.queryByLabelText(/this order/i)).not.toBeInTheDocument();
    expect(
      screen.getByText(/oldest open orders first; anything left over becomes customer credit/i),
    ).toBeInTheDocument();
  });

  it('maps a 422 from the API onto the amount field and keeps the dialog open', async () => {
    const user = userEvent.setup();
    setup({
      'POST /payments': {
        status: 422,
        body: {
          detail: 'amount_rupees: must be at most 100000000',
          errors: [{ field: 'amount_rupees', message: 'must be at most 100000000' }],
        },
      },
    });
    await screen.findByRole('dialog');
    await user.type(screen.getByLabelText(/amount received/i), '5');
    await user.click(screen.getByRole('button', { name: 'Save payment' }));
    await waitFor(() => expect(screen.getAllByText(/must be at most 100000000/i).length).toBeGreaterThan(0));
    expect(screen.getByLabelText(/amount received/i)).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByRole('dialog', { name: /order #12/i })).toBeInTheDocument();
  });
});
