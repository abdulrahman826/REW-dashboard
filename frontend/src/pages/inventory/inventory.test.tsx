import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import type { SupplierAccount } from '../../api/ledgerTypes';
import type { InventoryItemOut } from '../../api/inventoryTypes';
import { reference } from '../../test/fixtures';
import { renderApp, session, stubApi } from '../../test/utils';
import SupplierDetail from '../suppliers/SupplierDetail';
import InventoryPage from './InventoryPage';

afterEach(() => vi.unstubAllGlobals());

const bodyOf = (calls: { key: string; init?: RequestInit }[], key: string) => {
  const c = calls.find((x) => x.key === key);
  return c ? (JSON.parse(String(c.init?.body ?? 'null')) as Record<string, unknown>) : null;
};
const item = (over: Partial<InventoryItemOut> = {}): InventoryItemOut => ({
  id: 1,
  label: 'Test Mild Steel 2 mm 96 x 48 in',
  material_id: 1,
  material: 'Test Mild Steel',
  thickness_mm: 2,
  length_in: 96,
  width_in: 48,
  kind: 'sheet',
  on_hand: 3,
  min_stock_qty: 5,
  low: true,
  active: true,
  ...over,
});
const owner = (extra = {}) => ({
  'GET /me': { body: session('owner') },
  'GET /reference': { body: reference },
  'GET /inventory/items': {
    body: {
      items: [item({ value_paise: 330000, average_cost_paise: 110000, unpriced_qty: 0 })],
      total: 1,
      total_value_paise: 330000,
    },
  },
  'GET /inventory/movements': { body: { items: [], total: 0 } },
  'GET /inventory/opening': { body: { items: [] } },
  'GET /inventory/materials': {
    body: { items: [{ id: 1, name: 'Test Mild Steel', density: 7.85, kind: 'sheet metal', active: true }] },
  },
  ...extra,
});

describe('Inventory', () => {
  it('a worker sees quantities and the low-stock flag only: no value, no cost, no owner tabs', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /inventory/items': { body: { items: [item()], total: 1 } },
    });
    renderApp(<InventoryPage />);
    expect(await screen.findByText('Test Mild Steel 2 mm 96 x 48 in')).toBeInTheDocument();
    expect(screen.getByText('LOW')).toBeInTheDocument();
    expect(screen.queryByLabelText('Stock value')).not.toBeInTheDocument();
    for (const name of ['Value', 'Average cost', 'Cost unknown'])
      expect(screen.queryByRole('columnheader', { name })).not.toBeInTheDocument();
    for (const name of ['Movements', 'Opening stock', 'Materials'])
      expect(screen.queryByRole('tab', { name })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add item' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Adjust/ })).not.toBeInTheDocument();
  });

  it('the owner sees value and average cost, and the other tabs', async () => {
    stubApi(owner());
    renderApp(<InventoryPage />);
    expect(await screen.findByText('Test Mild Steel 2 mm 96 x 48 in')).toBeInTheDocument();
    expect(screen.getByLabelText('Stock value')).toHaveTextContent('₹3,300');
    expect(screen.getByRole('columnheader', { name: 'Average cost' })).toBeInTheDocument();
    for (const name of ['Stock', 'Movements', 'Opening stock', 'Materials'])
      expect(screen.getByRole('tab', { name })).toBeInTheDocument();
  });

  it('removing stock is capped at what is on hand and needs a reason', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner(),
      'POST /inventory/adjustments': { status: 201, body: { movements: [] } },
    });
    renderApp(<InventoryPage />);
    await user.click(await screen.findByRole('button', { name: /^Adjust Test Mild Steel/ }));
    const dialog = await screen.findByRole('dialog', { name: /Adjust stock/ });
    await user.selectOptions(within(dialog).getByLabelText(/What happened/), 'minus');
    await user.type(within(dialog).getByLabelText(/^Sheets/), '4');
    await user.click(within(dialog).getByRole('button', { name: 'Save adjustment' }));
    expect(await within(dialog).findByText('Only 3 in stock')).toBeInTheDocument();
    expect(within(dialog).getByText('Say why')).toBeInTheDocument();
    const qty = within(dialog).getByLabelText(/^Sheets/);
    await user.clear(qty);
    await user.type(qty, '2');
    await user.type(within(dialog).getByLabelText(/^Reason/), 'cut for a job');
    await user.click(within(dialog).getByRole('button', { name: 'Save adjustment' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /inventory/adjustments')).toMatchObject({
        item_id: 1,
        kind: 'minus',
        qty: 2,
        reason: 'cut for a job',
      }),
    );
  });

  it('a count asks for a reason for each difference and sends only the lines entered', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      ...owner(),
      'POST /inventory/counts': { status: 201, body: { id: 1, lines: [] } },
    });
    renderApp(<InventoryPage />);
    await user.click(await screen.findByRole('button', { name: 'Record a count' }));
    const dialog = await screen.findByRole('dialog', { name: 'Record a stock count' });
    await user.type(await within(dialog).findByLabelText(/^Counted Test Mild Steel/), '2');
    await user.click(within(dialog).getByRole('button', { name: 'Record count' }));
    expect(await within(dialog).findByText('Give a reason for every difference.')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /inventory/counts')).toBe(false);
    await user.type(within(dialog).getByLabelText(/^Reason for Test Mild Steel/), 'one missing');
    await user.click(within(dialog).getByRole('button', { name: 'Record count' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /inventory/counts')).toMatchObject({
        lines: [{ item_id: 1, counted_qty: 2, reason: 'one missing' }],
      }),
    );
  });

  it('opening stock: start a draft, fill a line, save, and finalize only after the warning', async () => {
    const user = userEvent.setup();
    let sessions: unknown[] = [];
    const { calls } = stubApi({
      ...owner(),
      'GET /inventory/opening': () => ({ body: { items: sessions } }),
      'POST /inventory/opening': () => {
        sessions = [
          { id: 7, count_date: '2026-11-24', status: 'draft', note: null, finalized_at: null, lines: [] },
        ];
        return { status: 201, body: sessions[0] };
      },
      'PUT /inventory/opening/7/lines': () => {
        sessions = [
          {
            id: 7,
            count_date: '2026-11-24',
            status: 'draft',
            note: null,
            finalized_at: null,
            lines: [
              {
                item_id: 1,
                item: 'Test Mild Steel 2 mm 96 x 48 in',
                qty: 4,
                unit_cost_paise: 150050,
                priced: true,
                weight_kg: null,
                note: null,
              },
            ],
          },
        ];
        return { body: {} };
      },
      'POST /inventory/opening/7/finalize': { body: {} },
    });
    renderApp(<InventoryPage />);
    await user.click(await screen.findByRole('tab', { name: 'Opening stock' }));
    await user.click(await screen.findByRole('button', { name: 'Start opening stock' }));
    await user.click(await screen.findByRole('button', { name: 'Add a line' }));
    await user.selectOptions(await screen.findByLabelText('Item 1'), '1');
    await user.type(screen.getByLabelText('Sheets 1'), '4');
    await user.type(screen.getByLabelText('Cost 1'), '1500/-');
    await user.click(screen.getByRole('button', { name: 'Save draft' }));
    await user.click(screen.getByRole('button', { name: 'Finalize...' }));
    // a cost that cannot be read is never saved as "cost not set"
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(calls.some((c) => c.key === 'PUT /inventory/opening/7/lines')).toBe(false);
    await user.clear(screen.getByLabelText('Cost 1'));
    await user.type(screen.getByLabelText('Cost 1'), '1500.50');
    await user.click(screen.getByRole('button', { name: 'Save draft' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'PUT /inventory/opening/7/lines')).toEqual({
        lines: [{ item_id: 1, qty: 4, unit_cost_rupees: '1500.50' }],
      }),
    );
    await user.click(screen.getByRole('button', { name: 'Finalize...' }));
    const confirm = await screen.findByRole('dialog', { name: 'Finalize the opening stock' });
    expect(confirm).toHaveTextContent('cannot be edited afterwards');
    expect(calls.some((c) => c.key === 'POST /inventory/opening/7/finalize')).toBe(false);
    await user.click(within(confirm).getByRole('button', { name: 'Finalize' }));
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /inventory/opening/7/finalize')).toBe(true));
  });
});

describe('Sheets on a supplier bill', () => {
  const account: SupplierAccount = {
    id: 2,
    name: 'Test Supplier A',
    phone: null,
    place: null,
    notes: null,
    active: true,
    outstanding_paise: 1000000,
    overdue_paise: 0,
    bills_open: 1,
    advance_remaining_paise: 0,
    net_paise: 1000000,
    payments: [],
    advances: [],
    allocations: [],
    bills: [
      {
        id: 5,
        supplier_id: 2,
        supplier: 'Test Supplier A',
        invoice_no: 'INV-1',
        purchase_date: '2026-11-01',
        received_on: null,
        due_date: null,
        additional_charges_paise: 0,
        charges_note: null,
        bill_total_paise: 1000000,
        notes: null,
        voided: false,
        void_reason: null,
        paid_paise: 0,
        allocated_paise: 0,
        outstanding_paise: 1000000,
        status: 'unpaid',
        overdue: false,
        has_lines: false,
      },
    ],
  };
  it('shows the running total against the bill total and posts the lines with a key', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'GET /reference': { body: reference },
      'GET /suppliers/2': { body: account },
      'GET /inventory/items': { body: { items: [item({ id: 9 })], total: 1 } },
      'POST /purchases/5/lines': { status: 201, body: { items: [] } },
    });
    renderApp(
      <Routes>
        <Route path="/suppliers/:id" element={<SupplierDetail />} />
      </Routes>,
      { route: '/suppliers/2' },
    );
    await user.click(await screen.findByRole('button', { name: 'Add sheets to invoice INV-1' }));
    const dialog = await screen.findByRole('dialog', { name: /Sheets on invoice INV-1/ });
    expect(dialog).toHaveTextContent('they now add up to ₹0');
    await user.selectOptions(await within(dialog).findByLabelText('Item 1'), '9');
    await user.type(within(dialog).getByLabelText('Billed quantity 1'), '5');
    await user.type(within(dialog).getByLabelText('Price 1'), '2000');
    await user.type(within(dialog).getByLabelText('Received sheets 1'), '5');
    expect(dialog).toHaveTextContent('they now add up to ₹10,000');
    await user.click(within(dialog).getByRole('button', { name: 'Save lines' }));
    await waitFor(() =>
      expect(bodyOf(calls, 'POST /purchases/5/lines')).toEqual({
        lines: [
          { item_id: 9, billing_unit: 'sheet', billed_qty: '5', unit_price: '2000', received_sheets: 5 },
        ],
      }),
    );
    expect(JSON.stringify(calls.find((c) => c.key === 'POST /purchases/5/lines')?.init?.headers)).toMatch(
      /Idempotency-Key/i,
    );
  });
});
