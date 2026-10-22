import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { estimate, estimateAsAssistant, reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import Estimator from './Estimator';

afterEach(() => vi.unstubAllGlobals());

type Routes_ = Parameters<typeof stubApi>[0];
type UserEvt = ReturnType<typeof userEvent.setup>;

const prefill = { sheet_cost_per_kg: 70, scrap_per_kg: 33, source: 'last_order', from_order_no: 7 };
const calcAssistant = {
  total_weight_kg: 25.139562624,
  usable_weight_kg: 17.5976938368,
  loss_weight_kg: 7.5418687872,
  sell_value: 3519.54,
};
const calcOwner = {
  ...calcAssistant,
  material_cost: 2162,
  margin: 1357.54,
  est_scrap_value: 248.88,
  margin_incl_est_scrap: 1606.42,
};

const owner = (extra: Routes_ = {}): Routes_ => ({
  'GET /me': { body: session('owner') },
  'GET /reference': { body: reference },
  'GET /jobs/prefill': { body: prefill },
  'GET /customers': { body: { items: [], total: 0 } },
  'POST /calc/estimate': { body: calcOwner },
  ...extra,
});
const assistant = (extra: Routes_ = {}): Routes_ => ({
  'GET /me': { body: session('assistant') },
  'GET /reference': { body: reference },
  'GET /customers': { body: { items: [], total: 0 } },
  'POST /calc/estimate': { body: calcAssistant },
  ...extra,
});

function page() {
  return renderApp(
    <Routes>
      <Route path="/estimates/new" element={<Estimator />} />
      <Route path="/estimates/:id" element={<p>detail page</p>} />
      <Route path="/estimates" element={<p>estimates list page</p>} />
    </Routes>,
    { route: '/estimates/new' },
  );
}
const field = (name: RegExp) => screen.getByLabelText(name);
const bodies = (calls: { key: string; init?: RequestInit }[], key: string) =>
  calls.filter((c) => c.key === key).map((c) => JSON.parse(String(c.init?.body)) as Record<string, unknown>);
const ready = () => screen.findByRole('heading', { name: 'New estimate' });

async function fill(user: UserEvt) {
  await user.type(field(/^Pieces/), '2');
  await user.type(field(/^Side A/), '9');
  await user.type(field(/^Side B/), '88');
  await user.selectOptions(field(/^Thickness \(mm\)/), '3');
  await user.type(field(/^Sell price per kg/), '200');
}

describe('estimator: roles', () => {
  it('assistant has no density or rate inputs, and sends none', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      assistant({ 'POST /estimates': { status: 201, body: estimateAsAssistant(estimate({ id: 9 })) } }),
    );
    page();
    await ready();
    expect(screen.queryByLabelText(/sheet cost/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/scrap/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/density/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: /cost rates/i })).not.toBeInTheDocument();
    await fill(user);
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /calc/estimate')).toBe(true));
    await user.click(screen.getByRole('button', { name: 'Save estimate' }));
    await screen.findByText('detail page');
    for (const key of ['POST /calc/estimate', 'POST /estimates']) {
      const sent = bodies(calls, key);
      expect(sent.length).toBeGreaterThan(0);
      for (const body of sent) {
        expect(body).not.toHaveProperty('density');
        expect(body).not.toHaveProperty('sheet_cost_per_kg');
        expect(body).not.toHaveProperty('scrap_per_kg');
      }
    }
    expect(bodies(calls, 'POST /estimates')[0]).toEqual({
      pieces: 2,
      side_a_in: '9',
      side_b_in: '88',
      thickness_mm: '3',
      sell_per_kg: '200',
      loss_share: '0.3',
      customer_name: null,
      note: null,
    });
  });

  it('assistant output panel shows weights and the sell value, no owner rows', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    await fill(user);
    expect(await screen.findByText('₹3,519.54')).toBeInTheDocument();
    const panel = screen.getByRole('region', { name: 'Live results' });
    expect(within(panel).queryByText(/cost|margin|scrap/i)).not.toBeInTheDocument();
  });

  it('owner: prefilled rates with the confirm label, density, and the full request shape', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner({ 'POST /estimates': { status: 201, body: estimate({ id: 9 }) } }));
    page();
    await ready();
    const block = screen.getByRole('region', { name: /cost rates/i });
    expect(within(block).getByText('prefilled from order #7 - confirm')).toBeInTheDocument();
    expect(field(/^Sheet cost per kg/)).toHaveValue('70');
    expect(field(/^Scrap price per kg/)).toHaveValue('33');
    expect(field(/^Density/)).toHaveValue('8.2');
    expect(field(/^Loss share/)).toHaveValue('30');
    await fill(user);
    await user.type(field(/^Customer/), 'Test Customer A');
    await user.type(field(/^Note/), 'for the gate');
    expect(await screen.findByText('Material cost')).toBeInTheDocument();
    expect(screen.getByText('Estimated scrap value (unrealized)')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save estimate' }));
    await screen.findByText('detail page');
    expect(bodies(calls, 'POST /estimates')[0]).toEqual({
      pieces: 2,
      side_a_in: '9',
      side_b_in: '88',
      thickness_mm: '3',
      sell_per_kg: '200',
      loss_share: '0.3',
      density: '8.2',
      sheet_cost_per_kg: '70',
      scrap_per_kg: '33',
      customer_name: 'Test Customer A',
      note: 'for the gate',
    });
  });

  it('owner label when the rates come from Settings', async () => {
    stubApi(
      owner({ 'GET /jobs/prefill': { body: { ...prefill, source: 'settings', from_order_no: null } } }),
    );
    page();
    await ready();
    expect(screen.getByText('from Settings defaults - confirm')).toBeInTheDocument();
  });

  it('owner may clear both rates: the Settings defaults apply and neither is sent', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner());
    page();
    await ready();
    await user.clear(field(/^Sheet cost per kg/));
    await user.clear(field(/^Scrap price per kg/));
    await fill(user);
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /calc/estimate')).toBe(true));
    const sent = bodies(calls, 'POST /calc/estimate').at(-1)!;
    expect(sent).not.toHaveProperty('sheet_cost_per_kg');
    expect(sent).not.toHaveProperty('scrap_per_kg');
    expect(sent.density).toBe('8.2');
  });
});

describe('estimator: loss share', () => {
  it('defaults to 30 %, shows a percentage and sends a fraction string', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner());
    page();
    await ready();
    expect(field(/^Loss share/)).toHaveValue('30');
    await fill(user);
    await user.clear(field(/^Loss share/));
    await user.type(field(/^Loss share/), '12.5');
    await waitFor(() => expect(bodies(calls, 'POST /calc/estimate').at(-1)?.loss_share).toBe('0.125'));
  });

  it('refuses 100 % and above: message next to the field, no calculation, no save', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner());
    page();
    await ready();
    await fill(user);
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /calc/estimate')).toBe(true));
    await user.clear(field(/^Loss share/));
    await user.type(field(/^Loss share/), '100');
    await user.tab();
    expect(await screen.findByText(/Loss share must be less than 100/)).toBeInTheDocument();
    const before = calls.filter((c) => c.key === 'POST /calc/estimate').length;
    await user.click(screen.getByRole('button', { name: 'Save estimate' }));
    expect(calls.some((c) => c.key === 'POST /estimates')).toBe(false);
    await new Promise((r) => setTimeout(r, 450));
    expect(calls.filter((c) => c.key === 'POST /calc/estimate').length).toBe(before);
    expect(field(/^Loss share/)).toHaveFocus();
  });

  it('accepts 0 %', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner());
    page();
    await ready();
    await fill(user);
    await user.clear(field(/^Loss share/));
    await user.type(field(/^Loss share/), '0');
    await waitFor(() => expect(bodies(calls, 'POST /calc/estimate').at(-1)?.loss_share).toBe('0'));
  });
});

describe('estimator: errors and gating', () => {
  it('maps a server 422 to the field and shows the rule', async () => {
    const user = userEvent.setup();
    stubApi(
      assistant({
        'POST /estimates': {
          status: 422,
          body: {
            detail: 'side_a_in: must be at most 10000',
            errors: [{ field: 'side_a_in', message: 'must be at most 10000' }],
          },
        },
      }),
    );
    page();
    await ready();
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Save estimate' }));
    expect(await screen.findByText('Side A must be at most 10000')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('side_a_in: must be at most 10000');
    expect(field(/^Side A/)).toHaveFocus();
  });

  it('a rule 422 (no field) is shown as a banner and keeps the form', async () => {
    const user = userEvent.setup();
    stubApi(
      owner({
        'POST /estimates': { status: 422, body: { detail: 'default rates have not been set by the owner' } },
      }),
    );
    page();
    await ready();
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Save estimate' }));
    expect(await screen.findByText('default rates have not been set by the owner')).toBeInTheDocument();
    expect(field(/^Pieces/)).toHaveValue('2');
  });

  it('assistant with rates_configured=false: clear message, no calculation request, Save disabled', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      assistant({ 'GET /reference': { body: { ...reference, rates_configured: false } } }),
    );
    page();
    await ready();
    await fill(user);
    expect(screen.getAllByRole('alert')[0]).toHaveTextContent(/owner has not set the default rates/i);
    expect(screen.getByRole('button', { name: 'Save estimate' })).toBeDisabled();
    await new Promise((r) => setTimeout(r, 450));
    expect(calls.some((c) => c.key === 'POST /calc/estimate')).toBe(false);
  });

  it('owner is not gated by rates_configured=false (can type rates)', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      owner({ 'GET /reference': { body: { ...reference, rates_configured: false } } }),
    );
    page();
    await ready();
    await fill(user);
    expect(screen.getByRole('button', { name: 'Save estimate' })).toBeEnabled();
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /calc/estimate')).toBe(true));
  });

  it('Enter in a field saves', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      assistant({ 'POST /estimates': { status: 201, body: estimateAsAssistant(estimate({ id: 9 })) } }),
    );
    page();
    await ready();
    await fill(user);
    await user.keyboard('{Enter}');
    await screen.findByText('detail page');
    expect(calls.some((c) => c.key === 'POST /estimates')).toBe(true);
  });

  it('inline message and focus for an empty required field on Save', async () => {
    const user = userEvent.setup();
    stubApi(assistant());
    page();
    await ready();
    await user.click(screen.getByRole('button', { name: 'Save estimate' }));
    expect(await screen.findByText('Enter the number of pieces')).toBeInTheDocument();
    expect(field(/^Pieces/)).toHaveFocus();
  });
});
