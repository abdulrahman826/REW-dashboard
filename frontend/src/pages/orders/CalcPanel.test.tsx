import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import type { CalcOrderRequest } from '../../api/types';
import { renderApp } from '../../test/utils';
import { CalcPanel } from './CalcPanel';

afterEach(() => vi.unstubAllGlobals());

const base: CalcOrderRequest = {
  width_in: '12',
  height_in: '48',
  thickness_mm: '2',
  pieces: 2,
  weight_kg: '10',
  price_per_kg: '145',
};
const result = (over: object = {}) => ({
  sheet_weight_kg: 11.742944256,
  amount_rupees: 1450,
  waste_kg: 1.742944256,
  negative_waste: false,
  ...over,
});
const ownerResult = { sheet_cost: 822, margin: 628, est_scrap_value: 57.5, excel_profit: 685.5 };

/** fetch whose answers are released by hand, so the order of responses can be controlled */
function controlledFetch() {
  const requests: { body: CalcOrderRequest; reply: (r: object, status?: number) => void }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(
      (url: string, init?: RequestInit) =>
        new Promise<Response>((resolve) => {
          if (url !== '/api/calc/order') {
            resolve(
              new Response(
                JSON.stringify({ id: 1, username: 'o', role: 'owner', expires_at: '2099-01-01T00:00:00Z' }),
                { status: 200, headers: { 'Content-Type': 'application/json' } },
              ),
            );
            return;
          }
          requests.push({
            body: JSON.parse(String(init?.body)) as CalcOrderRequest,
            reply: (r, status = 200) =>
              resolve(
                new Response(JSON.stringify(r), { status, headers: { 'Content-Type': 'application/json' } }),
              ),
          });
        }),
    ),
  );
  return requests;
}

function Harness({ owner = false, start = base }: { owner?: boolean; start?: CalcOrderRequest | null }) {
  const [payload, setPayload] = useState<CalcOrderRequest | null>(start);
  return (
    <>
      <button onClick={() => setPayload({ ...base, weight_kg: '11' })}>weight 11</button>
      <button onClick={() => setPayload({ ...base, weight_kg: '12' })}>weight 12</button>
      <button onClick={() => setPayload({ ...base, weight_kg: '13' })}>weight 13</button>
      <button onClick={() => setPayload(null)}>clear</button>
      <CalcPanel payload={payload} isOwner={owner} />
    </>
  );
}
const settle = (ms = 400) => act(() => new Promise((r) => setTimeout(r, ms)));

describe('CalcPanel', () => {
  it('waits for the keystrokes to stop (250 ms) and sends one request for the final input', async () => {
    const user = userEvent.setup();
    const requests = controlledFetch();
    renderApp(<Harness start={null} />);
    await user.click(screen.getByText('weight 11'));
    await user.click(screen.getByText('weight 12'));
    await user.click(screen.getByText('weight 13'));
    expect(requests).toHaveLength(0);
    await settle();
    expect(requests).toHaveLength(1);
    expect(requests[0]!.body.weight_kg).toBe('13');
  });

  it('shows the API figures: sheet weight, waste, rounded amount', async () => {
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    requests[0]!.reply(result());
    expect(await screen.findByText('11.743 kg')).toBeInTheDocument();
    expect(screen.getByText('1.743 kg')).toBeInTheDocument();
    expect(screen.getByText('₹1,450')).toBeInTheDocument();
    expect(screen.getByText('rounded')).toBeInTheDocument();
    // full precision stays available to hover and to the owner who checks it against the workbook
    expect(screen.getByText('11.743 kg')).toHaveAttribute('title', '11.742944256 kg');
    expect(screen.queryByText(/margin/i)).not.toBeInTheDocument();
  });

  it('ignores a late response for older input', async () => {
    const user = userEvent.setup();
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle(); // request for weight 10 is in flight
    await user.click(screen.getByText('weight 11'));
    await settle(); // request for weight 11 is in flight too
    expect(requests.map((r) => r.body.weight_kg)).toEqual(['10', '11']);

    requests[1]!.reply(result({ amount_rupees: 1595 })); // the newer answer arrives first
    expect(await screen.findByText('₹1,595')).toBeInTheDocument();
    requests[0]!.reply(result({ amount_rupees: 1450 })); // the stale answer arrives late
    await settle(100);
    expect(screen.getByText('₹1,595')).toBeInTheDocument();
    expect(screen.queryByText('₹1,450')).not.toBeInTheDocument();
  });

  it('marks the numbers as updating while new input is being calculated, without blocking', async () => {
    const user = userEvent.setup();
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    requests[0]!.reply(result());
    await screen.findByText('₹1,450');
    await user.click(screen.getByText('weight 11'));
    expect(await screen.findByText('Updating...')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Live calculation' })).toHaveAttribute('aria-busy', 'true');
    await settle();
    requests[1]!.reply(result({ amount_rupees: 1595 }));
    await screen.findByText('₹1,595');
    await waitFor(() => expect(screen.queryByText('Updating...')).not.toBeInTheDocument());
  });

  it('warns about negative waste', async () => {
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    requests[0]!.reply(result({ negative_waste: true, waste_kg: -0.5 }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/negative waste/i);
    expect(screen.getByText('-0.500 kg')).toBeInTheDocument();
  });

  it('owner rows: margin, estimated scrap labelled unrealized, Profit including unsold scrap', async () => {
    const requests = controlledFetch();
    renderApp(<Harness owner />);
    await settle();
    requests[0]!.reply(result(ownerResult));
    expect(await screen.findByText('Margin')).toBeInTheDocument();
    expect(screen.getByText('Unsold scrap value (estimate)')).toBeInTheDocument();
    expect(screen.getByText('Profit including unsold scrap')).toBeInTheDocument();
    expect(screen.getByText('₹628')).toBeInTheDocument();
  });

  it('shows an API error (rates not set) clearly instead of numbers', async () => {
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    requests[0]!.reply({ detail: 'default rates have not been set by the owner' }, 422);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'default rates have not been set by the owner',
    );
  });

  it('asks for the missing inputs instead of calling the API', async () => {
    const requests = controlledFetch();
    renderApp(<Harness start={null} />);
    expect(screen.getByText(/enter the size, thickness, pieces/i)).toBeInTheDocument();
    await settle();
    expect(requests).toHaveLength(0);
  });
});
