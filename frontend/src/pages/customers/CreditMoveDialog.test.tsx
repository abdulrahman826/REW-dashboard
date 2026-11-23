import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import { CreditMoveDialog } from './CreditMoveDialog';

afterEach(() => vi.unstubAllGlobals());

const customer = { id: 7, name: 'Test Customer A', credit_paise: 150000 };

function setup(kind: 'refund' | 'forfeit') {
  const { calls } = stubApi({
    'GET /me': { body: session('owner') },
    'GET /reference': { body: reference },
    'POST /customers/7/refunds': { status: 201, body: { id: 1, amount_paise: 50000 } },
    'POST /customers/7/forfeitures': { status: 201, body: { id: 1, amount_paise: 150000 } },
  });
  const onClose = vi.fn();
  renderApp(<CreditMoveDialog kind={kind} customer={customer} onClose={onClose} />);
  return { calls, onClose };
}
const sentTo = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body)) as Record<string, unknown>) : null;
};

describe('CreditMoveDialog', () => {
  it('a refund starts at the whole credit, needs a reason, cannot exceed the credit and is a payout', async () => {
    const user = userEvent.setup();
    const { calls } = setup('refund');
    const dialog = await screen.findByRole('dialog', { name: /refund credit/i });
    expect(dialog).toHaveTextContent('₹1,500');
    expect(dialog).toHaveTextContent(/cash out/i);
    expect(screen.getByLabelText(/^amount/i)).toHaveValue('1500');
    await user.click(screen.getByRole('button', { name: 'Record refund' }));
    expect(await screen.findByText(/say why the money is paid back/i)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/^amount/i));
    await user.type(screen.getByLabelText(/^amount/i), '2000');
    await user.type(screen.getByLabelText(/^reason/i), 'paid back by UPI');
    await user.click(screen.getByRole('button', { name: 'Record refund' }));
    expect(await screen.findByText(/holds only ₹1,500/i)).toBeInTheDocument();
    expect(sentTo(calls, 'POST /customers/7/refunds')).toBeNull();
    await user.clear(screen.getByLabelText(/^amount/i));
    await user.type(screen.getByLabelText(/^amount/i), '500');
    await user.type(screen.getByLabelText(/^reference/i), 'UTR1');
    await user.click(screen.getByRole('button', { name: 'Record refund' }));
    await waitFor(() => expect(sentTo(calls, 'POST /customers/7/refunds')).not.toBeNull());
    expect(sentTo(calls, 'POST /customers/7/refunds')).toMatchObject({
      amount_rupees: 500,
      reason: 'paid back by UPI',
      reference: 'UTR1',
    });
  });

  it('keeping the credit as income is explained as the owner’s decision and needs a reason', async () => {
    const user = userEvent.setup();
    const { calls } = setup('forfeit');
    const dialog = await screen.findByRole('dialog', { name: /keep credit as income/i });
    expect(dialog).toHaveTextContent(/becomes the shop.s income/i);
    expect(screen.queryByLabelText(/payment mode/i)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Keep as income' }));
    expect(await screen.findByText(/say why the credit is kept/i)).toBeInTheDocument();
    expect(sentTo(calls, 'POST /customers/7/forfeitures')).toBeNull();
    await user.type(
      screen.getByLabelText(/^reason/i),
      'kept as the cancellation fee, agreed with the customer',
    );
    await user.click(screen.getByRole('button', { name: 'Keep as income' }));
    await waitFor(() => expect(sentTo(calls, 'POST /customers/7/forfeitures')).not.toBeNull());
    expect(sentTo(calls, 'POST /customers/7/forfeitures')).toMatchObject({ amount_rupees: 1500 });
  });
});
