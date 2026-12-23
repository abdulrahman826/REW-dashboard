import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { job } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import type { JobDetail } from '../../api/types';
import { AdjustBillDialog } from './AdjustBillDialog';

afterEach(() => vi.unstubAllGlobals());

const detail = (over: Partial<JobDetail> = {}) => ({ ...job(), payments: [], ...over }) as JobDetail;

describe('Change the final bill', () => {
  it('a discount above the bill is refused and says nothing about credit', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ 'GET /me': { body: session('owner') } });
    const order = detail({ paid_paise: 0 });
    renderApp(<AdjustBillDialog job={order} onClose={() => undefined} />);
    const amount = await screen.findByLabelText(/^Amount/);
    await user.type(amount, String(order.amount_rupees + 100));
    expect(screen.queryByText(/already paid/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save final bill' }));
    expect(screen.getByText('The discount cannot be more than the bill')).toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith('POST'))).toBe(false);
  });

  it('a discount that cannot be read never removes the discount already given', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ 'GET /me': { body: session('owner') } });
    renderApp(
      <AdjustBillDialog
        job={detail({ bill_adjustment_rupees: -50, bill_note: 'old customer' })}
        onClose={() => undefined}
      />,
    );
    const amount = await screen.findByLabelText(/^Amount/);
    await user.clear(amount);
    await user.type(amount, '100/-');
    await user.click(screen.getByRole('button', { name: 'Save final bill' }));
    expect(screen.getByText('Enter a whole number, for example 1000')).toBeInTheDocument();
    expect(calls.filter((c) => !c.key.startsWith('GET'))).toEqual([]);
  });
});
