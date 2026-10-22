import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import type { EstimateRequest } from '../../api/types';
import { renderApp } from '../../test/utils';
import { EstimatePanel } from './EstimatePanel';

afterEach(() => vi.unstubAllGlobals());

const base: EstimateRequest = {
  pieces: 2,
  side_a_in: '9',
  side_b_in: '88',
  thickness_mm: '3',
  sell_per_kg: '200',
  loss_share: '0.3',
};
const result = (over: object = {}) => ({
  total_weight_kg: 25.139562624,
  usable_weight_kg: 17.5976938368,
  loss_weight_kg: 7.5418687872,
  sell_value: 3519.54,
  ...over,
});
const ownerResult = {
  material_cost: 2162,
  margin: 1357.54,
  est_scrap_value: 248.88,
  margin_incl_est_scrap: 1606.42,
};

/** fetch whose answers are released by hand, so the order of responses can be controlled */
function controlledFetch() {
  const requests: { body: EstimateRequest; reply: (r: object, status?: number) => void }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(
      (url: string, init?: RequestInit) =>
        new Promise<Response>((resolve) => {
          if (url !== '/api/calc/estimate') {
            resolve(
              new Response(
                JSON.stringify({ id: 1, username: 'o', role: 'owner', expires_at: '2099-01-01T00:00:00Z' }),
                { status: 200, headers: { 'Content-Type': 'application/json' } },
              ),
            );
            return;
          }
          requests.push({
            body: JSON.parse(String(init?.body)) as EstimateRequest,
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

function Harness({
  owner = false,
  start = base,
  blocked,
}: {
  owner?: boolean;
  start?: EstimateRequest | null;
  blocked?: string;
}) {
  const [payload, setPayload] = useState<EstimateRequest | null>(start);
  return (
    <>
      <button onClick={() => setPayload({ ...base, sell_per_kg: '210' })}>sell 210</button>
      <button onClick={() => setPayload({ ...base, sell_per_kg: '220' })}>sell 220</button>
      <button onClick={() => setPayload({ ...base, sell_per_kg: '230' })}>sell 230</button>
      <EstimatePanel payload={payload} isOwner={owner} blockedMessage={blocked} />
    </>
  );
}
const settle = (ms = 400) => act(() => new Promise((r) => setTimeout(r, ms)));

describe('EstimatePanel', () => {
  it('waits for the keystrokes to stop and sends one request for the final input', async () => {
    const user = userEvent.setup();
    const requests = controlledFetch();
    renderApp(<Harness start={null} />);
    await user.click(screen.getByText('sell 210'));
    await user.click(screen.getByText('sell 220'));
    await user.click(screen.getByText('sell 230'));
    expect(requests).toHaveLength(0);
    await settle();
    expect(requests).toHaveLength(1);
    expect(requests[0]!.body.sell_per_kg).toBe('230');
  });

  it('assistant sees weights and the sell value only', async () => {
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    requests[0]!.reply(result());
    expect(await screen.findByText('25.140 kg')).toBeInTheDocument();
    expect(screen.getByText('17.598 kg')).toBeInTheDocument();
    expect(screen.getByText('7.542 kg')).toBeInTheDocument();
    expect(screen.getByText('₹3,519.54')).toBeInTheDocument();
    expect(screen.queryByText(/cost|margin|scrap/i)).not.toBeInTheDocument();
    // exact value stays available on hover
    expect(screen.getByText('25.140 kg')).toHaveAttribute('title', '25.139562624 kg');
  });

  it('owner rows: material cost, margin, estimated scrap labelled unrealized, never called profit', async () => {
    const requests = controlledFetch();
    renderApp(<Harness owner />);
    await settle();
    requests[0]!.reply(result(ownerResult));
    expect(await screen.findByText('Material cost')).toBeInTheDocument();
    expect(screen.getByText('₹2,162')).toBeInTheDocument();
    expect(screen.getByText('₹1,357.54')).toBeInTheDocument();
    expect(screen.getByText('Estimated scrap value (unrealized)')).toBeInTheDocument();
    expect(screen.getByText('₹248.88')).toBeInTheDocument();
    expect(screen.getByText(/Margin including estimated scrap \(unrealized\)/)).toBeInTheDocument();
    expect(screen.queryByText(/profit/i, { selector: 'dt' })).not.toBeInTheDocument();
  });

  it('ignores a late response for older input', async () => {
    const user = userEvent.setup();
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    await user.click(screen.getByText('sell 210'));
    await settle();
    expect(requests.map((r) => r.body.sell_per_kg)).toEqual(['200', '210']);

    requests[1]!.reply(result({ sell_value: 3695.51 }));
    expect(await screen.findByText('₹3,695.51')).toBeInTheDocument();
    requests[0]!.reply(result({ sell_value: 3519.54 }));
    await settle(100);
    expect(screen.getByText('₹3,695.51')).toBeInTheDocument();
    expect(screen.queryByText('₹3,519.54')).not.toBeInTheDocument();
  });

  it('marks the numbers as updating while new input is calculated', async () => {
    const user = userEvent.setup();
    const requests = controlledFetch();
    renderApp(<Harness />);
    await settle();
    requests[0]!.reply(result());
    await screen.findByText('₹3,519.54');
    await user.click(screen.getByText('sell 210'));
    expect(await screen.findByText('Updating...')).toBeInTheDocument();
    await settle();
    requests[1]!.reply(result({ sell_value: 3695.51 }));
    await screen.findByText('₹3,695.51');
    await waitFor(() => expect(screen.queryByText('Updating...')).not.toBeInTheDocument());
  });

  it('shows an API error clearly instead of numbers', async () => {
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
    expect(screen.getByText(/enter the pieces, both sides/i)).toBeInTheDocument();
    await settle();
    expect(requests).toHaveLength(0);
  });

  it('a blocked panel shows the reason and makes no request', async () => {
    const requests = controlledFetch();
    renderApp(<Harness blocked="The owner has not set the default rates yet." />);
    expect(screen.getByRole('alert')).toHaveTextContent('The owner has not set the default rates yet.');
    await settle();
    expect(requests).toHaveLength(0);
  });
});
