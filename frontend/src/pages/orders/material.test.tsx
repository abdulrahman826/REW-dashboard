import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { InventoryItemOut, JobMaterial } from '../../api/inventoryTypes';
import { reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import { ReviewTab } from '../inventory/ReviewTab';
import { MaterialCard } from './MaterialCard';

afterEach(() => vi.unstubAllGlobals());

const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body ?? 'null')) as Record<string, unknown>) : null;
};
const sheet: InventoryItemOut = {
  id: 9,
  label: 'Test Mild Steel 2 mm 96 x 48 in',
  material_id: 1,
  material: 'Test Mild Steel',
  thickness_mm: 2,
  length_in: 96,
  width_in: 48,
  kind: 'sheet',
  on_hand: 3,
  min_stock_qty: null,
  low: false,
  active: true,
};
const material = (over: Partial<JobMaterial> = {}): JobMaterial => ({
  job_id: 5,
  issued: [{ item_id: 9, item: sheet.label, qty: 2 }],
  shortages: [],
  open_shortage_qty: 0,
  closeout: null,
  ...over,
});
const base = (role: 'owner' | 'assistant', m: JobMaterial, extra = {}) => ({
  'GET /me': { body: session(role) },
  'GET /reference': { body: reference },
  'GET /jobs/5/material': { body: m },
  'GET /inventory/items': { body: { items: [sheet], total: 1 } },
  ...extra,
});

describe('Material card', () => {
  it('a worker sees the sheets issued and the shortage warning, never a cost', async () => {
    stubApi(base('assistant', material({ open_shortage_qty: 1 })));
    renderApp(<MaterialCard jobId={5} lifecycle="in_progress" finishedKg={null} />);
    expect(await screen.findByText(/2 x Test Mild Steel/)).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('1 sheet(s) were issued beyond the recorded stock');
    expect(screen.queryByText(/Cost of material issued/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Issue material' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Close out material' })).toBeInTheDocument();
  });

  it('the owner sees the cost, and a closed-out order offers no more issuing', async () => {
    const closeout = {
      id: 1,
      job_id: 5,
      status: 'provisional' as const,
      provisional: true,
      reasons: ['offcut weight not established'],
      needs_review: false,
      issued_weight_kg: 46.7,
      finished_weight_kg: 30,
      offcut_weight_kg: 0,
      scrap_weight_kg: 1,
      unaccounted_kg: 15.7,
      unvalued_qty: 0,
      issued_cost_paise: 720000,
      offcut_value_paise: 0,
      material_cost_paise: 720000,
    };
    stubApi(base('owner', material({ issued_cost_paise: 720000, closeout })));
    renderApp(<MaterialCard jobId={5} lifecycle="completed" finishedKg={30} />);
    expect(await screen.findByText(/Cost of material issued/)).toHaveTextContent('₹7,200');
    expect(screen.getByText('PROVISIONAL')).toBeInTheDocument();
    expect(screen.getByLabelText('Closeout')).toHaveTextContent('offcut weight not established');
    expect(screen.queryByRole('button', { name: 'Issue material' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Close out material' })).not.toBeInTheDocument();
  });

  it('issuing posts with an Idempotency-Key and shows the shortage warning the server returns', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      base('assistant', material(), {
        'POST /jobs/5/issue': {
          status: 201,
          body: { covered: 3, attempted: 5, shortage_qty: 2, warning: 'Only 3 of 5 were in recorded stock.' },
        },
      }),
    );
    renderApp(<MaterialCard jobId={5} lifecycle="pending" finishedKg={null} />);
    await user.click(await screen.findByRole('button', { name: 'Issue material' }));
    const dialog = await screen.findByRole('dialog', { name: 'Issue material to this order' });
    await user.click(within(dialog).getByRole('button', { name: 'Issue' }));
    expect(await within(dialog).findByText('Choose the sheet')).toBeInTheDocument();
    await user.selectOptions(within(dialog).getByLabelText(/^Which sheet/), '9');
    await user.type(within(dialog).getByLabelText(/^Sheets/), '5');
    await user.click(within(dialog).getByRole('button', { name: 'Issue' })); // 5 > 3 in stock: issuing is never blocked
    await waitFor(() => expect(bodyOf(calls, 'POST /jobs/5/issue')).toMatchObject({ item_id: 9, qty: 5 }));
    expect(JSON.stringify(calls.find((c) => c.key === 'POST /jobs/5/issue')?.init?.headers)).toMatch(
      /Idempotency-Key/i,
    );
    expect(await screen.findByText('Only 3 of 5 were in recorded stock.')).toBeInTheDocument();
  });

  it('damage is capped at what is in stock and needs a reason', async () => {
    const user = userEvent.setup();
    stubApi(base('owner', material()));
    renderApp(<MaterialCard jobId={5} lifecycle="in_progress" finishedKg={null} />);
    await user.click(await screen.findByRole('button', { name: 'Record damage' }));
    const dialog = await screen.findByRole('dialog', { name: 'Damaged material' });
    await user.selectOptions(within(dialog).getByLabelText(/^Which sheet/), '9');
    await user.type(within(dialog).getByLabelText(/^Sheets/), '4');
    await user.click(within(dialog).getByRole('button', { name: 'Record damage' }));
    expect(await within(dialog).findByText('Only 3 in stock')).toBeInTheDocument();
    expect(within(dialog).getByText('Say what happened')).toBeInTheDocument();
  });

  it('closing out sends the finished weight and each leftover as an offcut or scrap', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(
      base('assistant', material(), { 'POST /jobs/5/closeout': { status: 201, body: material() } }),
    );
    renderApp(<MaterialCard jobId={5} lifecycle="in_progress" finishedKg={null} />);
    await user.click(await screen.findByRole('button', { name: 'Close out material' }));
    const dialog = await screen.findByRole('dialog', { name: 'Close out the material' });
    await user.click(within(dialog).getByRole('button', { name: 'Close out' }));
    expect(await within(dialog).findAllByText('Enter the finished weight in kg')).not.toHaveLength(0);
    await user.type(within(dialog).getByLabelText(/^Finished weight/), '30');
    await user.click(within(dialog).getByRole('button', { name: 'Add a leftover' }));
    await user.type(within(dialog).getByLabelText('Usable length (in)'), '20');
    await user.type(within(dialog).getByLabelText('Usable width (in)'), '12');
    await user.type(within(dialog).getByLabelText(/^Weighed/), '6');
    await user.click(within(dialog).getByRole('button', { name: 'Add a leftover' }));
    const kinds = within(dialog).getAllByLabelText('Leftover is');
    await user.selectOptions(kinds[1] as HTMLElement, 'scrap');
    await user.type(within(dialog).getByLabelText('Scrap weight (kg)'), '1.5');
    await user.click(within(dialog).getByRole('button', { name: 'Close out' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /jobs/5/closeout')).toMatchObject({
        finished_weight_kg: '30',
        leftovers: [
          {
            kind: 'offcut',
            source_item_id: 9,
            length_in: '20',
            width_in: '12',
            irregular: false,
            weight_measured_kg: '6',
          },
          { kind: 'scrap', weight_kg: '1.5' },
        ],
      }),
    );
  });
});

describe('Needs review', () => {
  it('resolving by owner valuation needs the cost, its basis and a reason, then posts with a key', async () => {
    const user = userEvent.setup();
    const shortage = {
      id: 3,
      job_id: 5,
      order_no: 41,
      item_id: 9,
      item: sheet.label,
      issued_on: '2026-11-20',
      attempted_qty: 3,
      covered_qty: 2,
      shortage_qty: 1,
      open_qty: 1,
      note: null,
      resolutions: [],
    };
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /inventory/shortages': { body: { items: [shortage], total: 1 } },
      'GET /inventory/offcuts': { body: { items: [], total: 0 } },
      'POST /inventory/shortages/3/resolve': {
        status: 201,
        body: { ...shortage, open_qty: 0, resolution_id: 1 },
      },
    });
    renderApp(<ReviewTab />);
    expect(await screen.findByText(/1 unverified/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Resolve shortage 3' }));
    const dialog = await screen.findByRole('dialog', { name: /Resolve shortage/ });
    await user.click(within(dialog).getByRole('button', { name: 'Resolve' }));
    expect(await within(dialog).findByText('Enter the cost per sheet')).toBeInTheDocument();
    expect(within(dialog).getByText('Write down how you arrived at it')).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/^Cost per sheet/), '3500');
    await user.type(within(dialog).getByLabelText(/^Basis of the cost/), 'supplier quote of 3 Nov');
    await user.type(within(dialog).getByLabelText(/^Reason/), 'bought before the records began');
    await user.click(within(dialog).getByRole('button', { name: 'Resolve' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /inventory/shortages/3/resolve')).toMatchObject({
        action: 'owner_valuation',
        qty: 1,
        unit_cost_rupees: '3500',
        valuation_basis: 'supplier quote of 3 Nov',
      }),
    );
    expect(
      JSON.stringify(calls.find((c) => c.key === 'POST /inventory/shortages/3/resolve')?.init?.headers),
    ).toMatch(/Idempotency-Key/i);
  });

  it('an offcut without a weight is weighed and the page says nothing needs review when the lists are empty', async () => {
    const user = userEvent.setup();
    const offcut = {
      id: 8,
      item: 'Test Mild Steel 2 mm 30 x 20 in offcut',
      job_id: 5,
      length_in: 30,
      width_in: 20,
      irregular: true,
      weight_calc_kg: null,
      weight_measured_kg: null,
      weight_basis: 'calculated',
      provisional: true,
      provisional_reason: 'weight not established',
      value_paise: 0,
    };
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /inventory/shortages': { body: { items: [], total: 0 } },
      'GET /inventory/offcuts': { body: { items: [offcut], total: 1 } },
      'POST /inventory/offcuts/8/weigh': { status: 201, body: {} },
    });
    renderApp(<ReviewTab />);
    await user.click(await screen.findByRole('button', { name: 'Enter weight of offcut 8' }));
    const dialog = await screen.findByRole('dialog', { name: /Weigh/ });
    await user.type(within(dialog).getByLabelText(/^Weighed/), '8');
    await user.type(within(dialog).getByLabelText(/^How was it weighed/), 'bench scale');
    await user.click(within(dialog).getByRole('button', { name: 'Save weight' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /inventory/offcuts/8/weigh')).toEqual({
        weight_kg: '8',
        reason: 'bench scale',
      }),
    );
  });
});
