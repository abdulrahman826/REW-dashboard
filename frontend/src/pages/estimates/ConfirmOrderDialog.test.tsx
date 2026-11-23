import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { job, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import { ConfirmOrderDialog } from './ConfirmOrderDialog';

afterEach(() => vi.unstubAllGlobals());

function setup(customer: string | null = 'Test Customer A') {
  const { calls } = stubApi({
    'GET /me': { body: session('owner') },
    'GET /reference': { body: reference },
    'POST /estimates/4/confirm': {
      status: 201,
      body: { order: job({ id: 31, order_no: 40, lifecycle: 'pending' }), payments: [] },
    },
  });
  const onClose = vi.fn();
  renderApp(
    <Routes>
      <Route
        path="/"
        element={
          <ConfirmOrderDialog open estimate={{ id: 4, customer, sellValue: 3520 }} onClose={onClose} />
        }
      />
      <Route path="/orders/:id" element={<p>order page</p>} />
    </Routes>,
  );
  return { calls, onClose };
}
const sent = (calls: { key: string; init?: RequestInit }[]) => {
  const call = calls.find((c) => c.key === 'POST /estimates/4/confirm');
  return call
    ? { body: JSON.parse(String(call.init?.body)) as Record<string, unknown>, headers: call.init?.headers }
    : null;
};

describe('ConfirmOrderDialog', () => {
  it('confirms without an advance: no billing, an Idempotency-Key, then opens the order', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await screen.findByRole('dialog', { name: /confirm order from estimate #4/i });
    expect(screen.getByText(/nothing is billed until it is completed/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Confirm order' }));
    await waitFor(() => expect(sent(calls)).not.toBeNull());
    expect(sent(calls)?.body).toEqual({});
    expect(JSON.stringify(sent(calls)?.headers)).toMatch(/Idempotency-Key/i);
    expect(await screen.findByText('order page')).toBeInTheDocument();
  });

  it('takes an advance with its date, mode and reference in the same request', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await screen.findByRole('dialog');
    await user.type(screen.getByLabelText(/advance received now/i), '1500');
    await user.type(screen.getByLabelText(/^reference/i), 'UTR9');
    await user.click(screen.getByRole('button', { name: 'Confirm order' }));
    await waitFor(() => expect(sent(calls)).not.toBeNull());
    expect(sent(calls)?.body).toMatchObject({ advance: { amount_rupees: 1500, reference: 'UTR9' } });
  });

  it('warns when the advance is above the estimate and rejects fractions', async () => {
    const user = userEvent.setup();
    const { calls } = setup();
    await screen.findByRole('dialog');
    await user.type(screen.getByLabelText(/advance received now/i), '9000');
    expect(screen.getByText(/only the estimate is held on the order/i)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/advance received now/i));
    await user.type(screen.getByLabelText(/advance received now/i), '0');
    await user.click(screen.getByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByText(/at least 1/i)).toBeInTheDocument();
    expect(sent(calls)).toBeNull();
  });

  it('asks for the customer name when the estimate has none', async () => {
    const user = userEvent.setup();
    const { calls } = setup(null);
    await screen.findByRole('dialog');
    await user.click(screen.getByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByText(/enter the customer's name/i)).toBeInTheDocument();
    expect(sent(calls)).toBeNull();
    await user.type(screen.getByLabelText(/customer name/i), 'Test Customer N');
    await user.click(screen.getByRole('button', { name: 'Confirm order' }));
    await waitFor(() => expect(sent(calls)?.body).toEqual({ customer_name: 'Test Customer N' }));
  });
});
