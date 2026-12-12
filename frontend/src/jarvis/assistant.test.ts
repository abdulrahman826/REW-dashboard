import { describe, expect, it, vi } from 'vitest';
import { ApiError, NetworkError, type Params } from '../api/client';
import type { InventoryItemOut } from '../api/inventoryTypes';
import type { CustomerListItem } from '../api/types';
import { customerDetail, customerItem, dueItem, job, reportSummary } from '../test/fixtures';
import { choose, respond, type Get, type Pending, type Turn } from './assistant';

const TODAY = '2026-12-13';

/** A fake server: path -> body (or an Error to throw). Unknown paths fail loudly. */
function server(routes: Record<string, unknown>) {
  const calls: { path: string; params?: Params }[] = [];
  const get = (async (path: string, params?: Params) => {
    calls.push({ path, params });
    if (!(path in routes)) throw new Error(`unexpected GET ${path}`);
    const body = routes[path];
    if (body instanceof Error) throw body;
    return body;
  }) as Get;
  return { get, calls };
}

const list = (...items: CustomerListItem[]) => ({ items, total: items.length });
const ahmed = customerItem({ id: 1, name: 'Ahmed', place: 'Old Town', phone: '111' });
const ahmedKhan = customerItem({ id: 2, name: 'Ahmed Khan', place: 'Bus Stand', phone: null });
const ravi = customerItem({ id: 3, name: 'Ravi Traders', place: null, phone: null });
const detail = (c: CustomerListItem, over = {}) =>
  customerDetail({
    id: c.id,
    name: c.name,
    place: c.place,
    phone: c.phone,
    outstanding_paise: 150_000,
    credit_paise: 0,
    open_orders: [job(), job({ id: 6, order_no: 13 })],
    recent_orders: [job()],
    ...over,
  });

const ask = (text: string, get: Get, pending: Pending | null = null) => respond(text, pending, get, TODAY);
const said = (t: Turn) => [t.reply.text, ...(t.reply.details ?? [])].join('\n');

describe('outstanding balance', () => {
  it('answers for an exact, unique name, naming the customer first', async () => {
    const { get, calls } = server({ '/customers': list(ahmed, ravi), '/customers/1': detail(ahmed) });
    const t = await ask("what is Ahmed's balance", get);
    expect(t.reply.tone).toBe('answer');
    expect(t.reply.text).toBe('Ahmed (Old Town, 111) owes ₹1,500.');
    expect(said(t)).toContain('2 unpaid orders');
    expect(t.reply.link?.to).toBe('/customers/1');
    expect(calls.map((c) => c.path)).toEqual(['/customers', '/customers/1']);
  });

  it('asks which one when a similar name exists, without fetching any money figure', async () => {
    const { get, calls } = server({ '/customers': list(ahmed, ahmedKhan) });
    const t = await ask('Ahmed ka balance kitna hai', get);
    expect(t.reply.tone).toBe('question');
    expect(t.reply.choices?.map((c) => c.label)).toEqual([
      'Ahmed · Old Town · 111',
      'Ahmed Khan · Bus Stand',
    ]);
    expect(said(t)).not.toContain('₹');
    expect(calls.map((c) => c.path)).toEqual(['/customers']);
  });

  it.each([
    ['Ahmad', 'a different spelling'],
    ['Ravi', 'only part of the name'],
  ])('asks to confirm the only candidate for %s (%s)', async (typed) => {
    const { get, calls } = server({ '/customers': list(ahmed, ravi) });
    const t = await ask(`${typed} balance`, get);
    expect(t.reply.tone).toBe('question');
    expect(t.reply.text).toMatch(/^Did you mean /);
    expect(t.reply.choices).toHaveLength(1);
    expect(calls).toHaveLength(1);
  });

  it('says so when nobody matches, and creates nothing', async () => {
    const { get, calls } = server({ '/customers': list(ahmed) });
    const t = await ask('Zubair balance', get);
    expect(t.reply.text).toBe('No customer matches "zubair".');
    expect(calls.map((c) => c.path)).toEqual(['/customers']);
  });

  it('reads past the first page of customers', async () => {
    const calls: number[] = [];
    const get = (async (path: string, params?: Params) => {
      if (path === '/customers') {
        calls.push(Number(params?.offset ?? 0));
        return { items: params?.offset ? [ravi] : [ahmed], total: 2 };
      }
      return detail(ravi);
    }) as Get;
    const t = await ask('Ravi Traders balance', get);
    expect(calls).toEqual([0, 1]);
    expect(t.reply.tone).toBe('answer');
  });

  it('asks whose balance, then takes the name from the next message', async () => {
    const { get } = server({ '/customers': list(ahmed), '/customers/1': detail(ahmed) });
    const first = await ask('what is the outstanding balance', get);
    expect(first.reply.text).toBe('Whose balance? Type the customer name.');
    const second = await ask('Ahmed', get, first.pending);
    expect(second.reply.text).toContain('owes ₹1,500');
  });
});

describe('choosing a customer', () => {
  const routes = { '/customers': list(ahmed, ahmedKhan), '/customers/2': detail(ahmedKhan) };

  it.each(['2', 'the second one', 'Ahmed Khan', 'ahmed khan'])('"%s" picks Ahmed Khan', async (reply) => {
    const { get } = server(routes);
    const first = await ask('Ahmed balance', get);
    const second = await ask(reply, get, first.pending);
    expect(second.reply.text).toBe('Ahmed Khan (Bus Stand) owes ₹1,500.');
    expect(second.pending).toBeNull();
  });

  it('a button carries its own customer and question', async () => {
    const { get } = server(routes);
    const first = await ask('Ahmed balance', get);
    const t = await choose(first.reply.choices![1]!, get);
    expect(t.reply.text).toContain('Ahmed Khan');
  });

  it('"yes" confirms a single suggestion, "no" drops it', async () => {
    const { get } = server({ '/customers': list(ahmed), '/customers/1': detail(ahmed) });
    const first = await ask('Ahmad balance', get);
    expect((await ask('haan', get, first.pending)).reply.text).toContain('owes ₹1,500');
    const no = await ask('no', get, first.pending);
    expect(no.reply.text).toBe('Okay, nothing looked up.');
    expect(no.pending).toBeNull();
  });
});

describe('credit and details', () => {
  it('reports credit held, and the balance separately', async () => {
    const { get } = server({
      '/customers': list(ahmed),
      '/customers/1': detail(ahmed, { credit_paise: 50_000 }),
    });
    const t = await ask('does Ahmed have any credit', get);
    expect(t.reply.text).toBe('Ahmed (Old Town, 111) has ₹500 credit held.');
    expect(said(t)).toContain('Outstanding: ₹1,500');
  });

  it('shows details without any owner-only figure', async () => {
    const { get } = server({
      '/customers': list(ahmed),
      '/customers/1': detail(ahmed, { recent_orders: [job({ margin: 999, sheet_cost: 888 })] }),
    });
    const t = await ask("show Ahmed's details", get);
    expect(said(t)).toContain('Phone: 111');
    expect(said(t)).toContain('#12');
    expect(said(t)).not.toMatch(/999|888|margin|cost/i);
  });
});

describe('orders', () => {
  it('finds exactly the order number, not a name that contains the digits', async () => {
    const other = job({ id: 1, order_no: 4, customer: 'Shop 12' });
    const done = job({ lifecycle: 'completed' });
    const { get, calls } = server({ '/jobs': { items: [other, done], total: 2 } });
    const t = await ask('show order 12', get);
    expect(t.reply.text).toBe('Order #12 for Test Customer A: completed.');
    expect(said(t)).toContain('₹1,450, ₹950 due');
    expect(t.reply.link?.to).toBe('/orders/5');
    expect(calls[0]?.params).toMatchObject({ q: '12' });
  });

  it('does not claim an untracked order is finished', async () => {
    const { get } = server({ '/jobs': { items: [job({ lifecycle: 'legacy' })], total: 1 } });
    const t = await ask('order 12 complete hua?', get);
    expect(t.reply.text).toContain('not recorded');
  });

  it('says when there is no such order', async () => {
    const { get } = server({ '/jobs': { items: [], total: 0 } });
    expect((await ask('order 999', get)).reply.text).toBe('There is no order #999.');
  });

  it("lists today's orders by today's date", async () => {
    const { get, calls } = server({ '/jobs': { items: [job(), job({ id: 6, order_no: 13 })], total: 2 } });
    const t = await ask("today's orders", get);
    expect(t.reply.text).toBe('2 orders are dated today.');
    expect(t.reply.details).toHaveLength(2);
    expect(calls[0]?.params).toMatchObject({ start: '2026-12-13', end: '2026-12-14' });
  });

  it('says when there are none today', async () => {
    const { get } = server({ '/jobs': { items: [], total: 0 } });
    expect((await ask("today's orders", get)).reply.text).toBe('No orders are dated today.');
  });

  it("lists a confirmed customer's orders", async () => {
    const { get, calls } = server({
      '/customers': list(ahmed),
      '/customers/1': detail(ahmed),
      '/jobs': { items: [job()], total: 14 },
    });
    const t = await ask("show Ahmed's orders", get);
    expect(t.reply.text).toBe('Ahmed (Old Town, 111) has 14 orders.');
    expect(said(t)).toContain('and 13 more');
    expect(calls[2]?.params).toMatchObject({ customer_id: 1 });
  });

  it('lists pending orders', async () => {
    const { get, calls } = server({ '/jobs': { items: [job({ lifecycle: 'pending' })], total: 1 } });
    expect((await ask('pending orders', get)).reply.text).toBe('1 order is pending.');
    expect(calls[0]?.params).toMatchObject({ lifecycle: 'pending' });
  });
});

describe('all dues', () => {
  it('uses the server total', async () => {
    const { get } = server({
      '/dues': {
        items: [dueItem({ name: 'Ravi Traders', outstanding_paise: 90_000 })],
        total: 1,
        total_outstanding_paise: 90_000,
        total_credit_paise: 0,
      },
    });
    const t = await ask('who owes us money', get);
    expect(t.reply.text).toBe('1 customer owes ₹900 in total.');
    expect(said(t)).toContain('Ravi Traders: ₹900');
  });
});

describe('profit', () => {
  const summary = reportSummary({
    billed_paise: 500_000,
    margin: 1200.5,
    scrap_sold: { weight_kg: 10, amount_paise: 30_000 },
    profit: 1500.5,
  });

  it("gives the report's figure for today and says what it leaves out", async () => {
    const { get, calls } = server({ '/reports/summary': summary });
    const t = await ask('what was the profit today?', get);
    expect(t.reply.text).toBe('Profit today is ₹1,500.50.');
    expect(t.reply.details).toEqual([
      'Billed: ₹5,000',
      'Margin: ₹1,200.50, plus scrap sold: ₹300',
      'Expenses and salaries are not taken off; Finance has the operating profit.',
    ]);
    expect(calls[0]?.params).toEqual({ start: '2026-12-13', end: '2026-12-14' });
  });

  it('runs a month from the first day to today', async () => {
    const { get, calls } = server({ '/reports/summary': summary });
    expect((await ask('profit this month', get)).reply.text).toBe('Profit this month so far is ₹1,500.50.');
    expect(calls[0]?.params).toEqual({ start: '2026-12-01', end: '2026-12-14' });
  });

  it('is refused by the server for anyone but the owner', async () => {
    const { get } = server({ '/reports/summary': new ApiError(403, 'owner only') });
    expect((await ask('profit today', get)).reply.text).toBe('Your account is not allowed to see that.');
  });
});

describe('stock', () => {
  const item = (over: Partial<InventoryItemOut>): InventoryItemOut => ({
    id: 1,
    label: 'Steel 2 mm 96 x 48 in',
    material_id: 1,
    material: 'Steel',
    thickness_mm: 2,
    length_in: 96,
    width_in: 48,
    kind: 'sheet',
    on_hand: 5,
    min_stock_qty: null,
    low: false,
    active: true,
    ...over,
  });
  const items = [
    item({}),
    item({ id: 2, label: 'Mild Steel 3 mm 96 x 48 in', material: 'Mild Steel', thickness_mm: 3, on_hand: 7 }),
    item({ id: 3, label: 'Stainless Steel 2 mm 96 x 48 in', material: 'Stainless Steel', on_hand: 4 }),
    item({
      id: 4,
      label: 'Stainless Steel 2 mm 20 x 10 in offcut',
      material: 'Stainless Steel',
      kind: 'offcut',
      on_hand: 1,
    }),
  ];
  const stock = () => server({ '/inventory/items': { items, total: items.length } });

  it.each([
    ['how many MS sheets are available', '7 sheets in stock (Mild Steel).'],
    ['check stainless steel stock', '4 sheets in stock (Stainless Steel).'],
    ['SS stock', '4 sheets in stock (Stainless Steel).'],
    ['2 mm ka stock kitna hai', '9 sheets in stock (2 mm).'],
    ['stock', '16 sheets in stock.'],
  ])('%s', async (text, answer) => {
    expect((await ask(text, stock().get)).reply.text).toBe(answer);
  });

  it('counts offcuts apart from sheets', async () => {
    const t = await ask('stainless stock', stock().get);
    expect(said(t)).toContain('Offcuts: 1');
  });

  it('never substitutes another material', async () => {
    const t = await ask('how many titanium sheets', stock().get);
    expect(t.reply.text).toBe('Nothing in Inventory is listed as "titanium".');
    expect(said(t)).toContain('Materials listed: Steel, Mild Steel, Stainless Steel');
  });

  it('does not treat plain "Steel" as MS', async () => {
    const { get } = server({ '/inventory/items': { items: [item({})], total: 1 } });
    const t = await ask('MS sheets', get);
    expect(t.reply.text).toBe('Nothing in Inventory is listed as "ms".');
  });

  it('says which thicknesses exist when none matches', async () => {
    const t = await ask('5 mm stock', stock().get);
    expect(t.reply.text).toBe('No 5 mm stock item is listed.');
    expect(said(t)).toContain('Thicknesses listed: 2, 3 mm');
  });

  it('lists what the dashboard marks as running low', async () => {
    const { get } = server({
      '/inventory/items': { items: [item({}), item({ id: 2, on_hand: 1, low: true })], total: 2 },
    });
    const t = await ask('low stock', get);
    expect(t.reply.text).toBe('1 stock item is low.');
    expect(t.reply.details).toEqual(['Steel 2 mm 96 x 48 in: 1 (low)']);
  });

  it('says when nothing is low', async () => {
    expect((await ask('low stock', stock().get)).reply.text).toBe('No stock item is marked low.');
  });

  it('says when no stock is set up', async () => {
    const { get } = server({ '/inventory/items': { items: [], total: 0 } });
    expect((await ask('stock', get)).reply.text).toBe('No stock items are set up in Inventory yet.');
  });
});

describe('what it will not do', () => {
  it.each([
    'create an order for Ahmed',
    'record that we received 5000 from Ahmed',
    'mark order 128 as completed',
    'cancel order 128',
    'delete customer Ahmed',
    'add 5 sheets to stock',
  ])('refuses "%s" without calling the server', async (text) => {
    const get = vi.fn();
    const t = await ask(text, get as unknown as Get);
    expect(t.reply.tone).toBe('refused');
    expect(get).not.toHaveBeenCalled();
  });

  it('explains its limits for anything else', async () => {
    const get = vi.fn();
    const t = await ask('what is the weather', get as unknown as Get);
    expect(t.reply.text).toBe('I can’t answer that yet.');
    expect(t.reply.details?.[0]).toContain('profit for today or this month');
    expect(get).not.toHaveBeenCalled();
  });
});

describe('failures', () => {
  it.each([
    [new ApiError(401, 'login required'), 'Your session has ended. Please log in again.'],
    [new ApiError(403, 'not allowed'), 'Your account is not allowed to see that.'],
    [new ApiError(500, 'internal error'), 'Could not look that up: internal error'],
    [
      new NetworkError(),
      'Cannot reach the server - check that the RINAAZ computer is on and you are on the shop network',
    ],
    [new TypeError('boom'), 'Something went wrong. Please try again.'],
  ])('%s', async (error, message) => {
    const { get } = server({ '/customers': error });
    const t = await ask('Ahmed balance', get);
    expect(t.reply).toEqual({ tone: 'error', text: message });
  });
});
