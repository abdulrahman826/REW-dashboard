import fs from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { api, expect, loginApi, test, type Json } from './fixtures';

/**
 * The sweep: real data of every kind, then every screen opened in a real browser as the owner and as a worker. A screen passes
 * only if it shows its heading and the browser reports no console error, no uncaught exception and no failed API call.
 * Screenshots go to RINAAZ_SHOTS (when set) so the screens can be looked at.
 */
const SHOTS = process.env.RINAAZ_SHOTS;
const ESTIMATE = {
  pieces: 2,
  height_in: 12,
  width_in: 48,
  thickness_mm: 2,
  sell_per_kg: 145,
  loss_share: 0.3,
  sheet_cost_per_kg: 70,
  scrap_per_kg: 33,
  density: 7.9,
};
let n = 0;
const key = () => ({ 'Idempotency-Key': `sweep-${Date.now()}-${++n}` });

function watch(page: Page) {
  const problems: string[] = [];
  page.on('pageerror', (e) => problems.push(`exception: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.text().includes('Failed to load resource'))
      problems.push(`console: ${m.text()}`);
  });
  page.on('response', (r) => {
    if (r.url().includes('/api/') && r.status() >= 400)
      problems.push(`api ${r.status()}: ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  return problems;
}

async function visit(page: Page, problems: string[], url: string, heading: string | RegExp, shot?: string) {
  const before = problems.length;
  await page.goto(url);
  await expect(page.getByRole('heading', { level: 1, name: heading }).first(), url).toBeVisible();
  await page.waitForLoadState('networkidle');
  if (shot && SHOTS) {
    fs.mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(SHOTS, `${shot}.png`), fullPage: true });
  }
  expect(problems.slice(before), `problems on ${url}`).toEqual([]);
}

test('every screen opens cleanly as the owner and as a worker', async ({ page }) => {
  test.setTimeout(180_000);
  const request = page.request;
  await loginApi(request, 'owner');
  const post = async (p: string, data: unknown) => {
    const res = await request.post(`/api${p}`, { data, headers: key() });
    expect(res.ok(), `${p}: ${await res.text()}`).toBeTruthy();
    return (await res.json()) as Json;
  };
  await api(request).put('/settings', { default_sheet_cost_per_kg: 70, default_scrap_per_kg: 33 });

  // ---- stock, a supplier bill with freight, payments, an advance applied
  const mat = await api(request).post('/inventory/materials', { name: 'Test Sweep Steel', density: 7.85 });
  const item = await api(request).post('/inventory/items', {
    material_id: mat.id,
    thickness_mm: 2,
    length_in: 96,
    width_in: 48,
    min_stock_qty: 50,
  });
  const sup = await api(request).post('/suppliers', { name: 'Test Sweep Supplier', place: 'Hyderabad' });
  const bill = await post('/purchases', {
    supplier_id: sup.id,
    invoice_no: 'SWEEP-1',
    purchase_date: '2026-11-02',
    bill_total_rupees: 36400,
    additional_charges_rupees: 400,
    due_date: '2026-12-02',
  });
  await post(`/purchases/${bill.id}/lines`, {
    lines: [
      { item_id: item.id, billing_unit: 'sheet', billed_qty: 10, unit_price: 3600, received_sheets: 10 },
    ],
  });
  await post(`/purchases/${bill.id}/payments`, { amount_rupees: 20000, paid_on: '2026-11-05' });
  const adv = await post(`/suppliers/${sup.id}/advances`, { amount_rupees: 5000, paid_on: '2026-11-03' });
  await api(request).post(`/supplier-advances/${adv.id}/allocations`, {
    purchase_id: bill.id,
    amount_rupees: 2000,
  });

  // ---- orders: finished with an offcut, one with a shortage, one waiting
  const make = async (customer: string, advance?: number) => {
    const est = await api(request).post('/estimates', { ...ESTIMATE, customer_name: customer });
    const order = (
      await post(`/estimates/${est.id}/confirm`, advance ? { advance: { amount_rupees: advance } } : {})
    ).order;
    await api(request).post(`/jobs/${order.id}/start`);
    return { est, order };
  };
  const a = await make('Test Sweep Customer A', 1500);
  await post(`/jobs/${a.order.id}/issue`, { item_id: item.id, qty: 1 });
  await post(`/jobs/${a.order.id}/closeout`, {
    finished_weight_kg: 30,
    leftovers: [
      { kind: 'offcut', source_item_id: item.id, length_in: 20, width_in: 12, weight_measured_kg: 6 },
      { kind: 'scrap', weight_kg: 1.5 },
    ],
  });
  await api(request).post(`/jobs/${a.order.id}/complete`, { final_weight_kg: 42 });
  const b = await make('Test Sweep Customer B');
  const c = await make('Test Sweep Customer C');
  await post(`/jobs/${c.order.id}/issue`, { item_id: item.id, qty: 1 });
  await post(`/jobs/${c.order.id}/closeout`, {
    finished_weight_kg: 20,
    leftovers: [{ kind: 'offcut', source_item_id: item.id, length_in: 30, width_in: 20, irregular: true }],
  });
  await post(`/jobs/${b.order.id}/issue`, { item_id: item.id, qty: 40 }); // more than the stock: a shortage for the review screen
  const customerA = ((await api(request).get('/customers?q=Sweep%20Customer%20A')) as Json).items[0];
  await api(request).post('/payments', { customer_id: customerA.id, amount_rupees: 100 });
  await api(request).post('/scrap-sales', { sold_on: '2026-11-15', weight_kg: 1, amount_rupees: 60 });

  // ---- expenses with a receipt, a recurring template, workers and salary, a drawing
  const cats = ((await api(request).get('/expense-categories')) as Json).items as Json[];
  const exp = await post('/expenses', {
    category_id: cats.find((x) => x.name === 'Electricity')!.id,
    description: 'Test sweep power bill',
    amount_rupees: 2500,
  });
  await post(`/expenses/${exp.id}/attachments`, {
    filename: 'bill.pdf',
    data_base64: Buffer.from('%PDF-1.4\nsweep\n%%EOF\n').toString('base64'),
  });
  await api(request).post('/recurring-expenses', {
    category_id: cats.find((x) => x.name === 'Rent')!.id,
    description: 'Test sweep rent',
    amount_rupees: 8000,
    day_of_month: 5,
  });
  const worker = await api(request).post('/workers', {
    name: 'Test Sweep Worker',
    joined_on: '2026-01-01',
    monthly_salary_rupees: 15000,
  });
  const periods = (await api(request).post('/salary-periods/generate', { period: '2026-11' }))
    .created as Json[];
  const periodId = periods.find((p) => p.worker_id === worker.id)!.id;
  await post('/drawings', { amount_rupees: 1000 });
  const estimateId = a.est.id;

  // ---- the owner opens every screen
  const owner = watch(page);
  const month = new Date().toISOString().slice(0, 7);
  await visit(page, owner, '/', 'Dashboard', 'owner-dashboard');
  await visit(page, owner, '/orders', 'Orders', 'owner-orders');
  await visit(page, owner, `/orders/${a.order.id}`, /Order #/, 'owner-order-finished');
  await visit(page, owner, `/orders/${b.order.id}`, /Order #/, 'owner-order-shortage');
  await visit(page, owner, '/orders/new', /New order|Order/);
  await visit(page, owner, '/estimates', 'Estimates');
  await visit(page, owner, `/estimates/${estimateId}`, /Estimate #/);
  await visit(page, owner, '/estimates/new', /new estimate/i);
  await visit(page, owner, '/customers', 'Customers', 'owner-customers');
  await visit(page, owner, `/customers/${customerA.id}`, 'Test Sweep Customer A');
  await visit(page, owner, '/payments', 'Payments & Dues');
  await visit(page, owner, '/inventory', 'Inventory', 'owner-inventory');
  for (const tab of ['Movements', 'Opening stock', 'Needs review', 'Materials']) {
    await page.getByRole('tab', { name: tab }).click();
    await page.waitForLoadState('networkidle');
    if (tab === 'Needs review' && SHOTS)
      await page.screenshot({ path: path.join(SHOTS, 'owner-inventory-review.png'), fullPage: true });
    expect(owner, `problems on the ${tab} tab`).toEqual([]);
  }
  await visit(page, owner, '/expenses', 'Expenses', 'owner-expenses');
  await visit(page, owner, '/suppliers', 'Suppliers');
  await visit(page, owner, `/suppliers/${sup.id}`, 'Test Sweep Supplier', 'owner-supplier');
  await visit(page, owner, '/workers', 'Workers');
  await page.getByRole('tab', { name: 'Salary by month' }).click();
  await page.waitForLoadState('networkidle');
  expect(owner).toEqual([]);
  await visit(page, owner, `/workers/${worker.id}`, 'Test Sweep Worker');
  await visit(page, owner, `/salary/${periodId}`, /Test Sweep Worker/);
  await visit(page, owner, '/drawings', 'Owner drawings');
  await visit(page, owner, '/finance', 'Finance', 'owner-finance');
  for (const tab of ['Cash flow', 'Balances']) {
    await page.getByRole('tab', { name: tab }).click();
    await page.waitForLoadState('networkidle');
    if (tab === 'Cash flow' && SHOTS)
      await page.screenshot({ path: path.join(SHOTS, 'owner-finance-cash.png'), fullPage: true });
    expect(owner, `problems on the ${tab} tab`).toEqual([]);
  }
  await visit(page, owner, `/reports`, 'Reports');
  await visit(page, owner, '/scrap', 'Scrap sales');
  await visit(page, owner, '/settings', 'Settings');
  await visit(page, owner, '/backups', 'Backups', 'owner-backups');
  await visit(page, owner, '/audit', 'Audit log');
  await visit(page, owner, '/account', 'Account');
  await page.goto(`/print/quote/${estimateId}`);
  await page.waitForLoadState('networkidle');
  await page.goto(`/print/statement/${customerA.id}`);
  await page.waitForLoadState('networkidle');
  expect(owner, 'print views').toEqual([]);
  void month;

  // ---- a phone-sized owner screen (the shop uses phones)
  await page.setViewportSize({ width: 390, height: 844 });
  await visit(page, owner, '/', 'Dashboard', 'phone-dashboard');
  await visit(page, owner, `/orders/${a.order.id}`, /Order #/, 'phone-order');
  await visit(page, owner, '/inventory', 'Inventory', 'phone-inventory');
  await page.setViewportSize({ width: 1280, height: 800 });

  // ---- the worker
  await request.post('/api/logout');
  await loginApi(request, 'assistant');
  const worker1 = watch(page);
  await visit(page, worker1, '/', 'Dashboard', 'worker-dashboard');
  await visit(page, worker1, '/orders', 'Orders');
  await visit(page, worker1, `/orders/${b.order.id}`, /Order #/, 'worker-order');
  await visit(page, worker1, '/estimates', 'Estimates');
  await visit(page, worker1, '/customers', 'Customers');
  await visit(page, worker1, '/payments', 'Payments & Dues');
  await visit(page, worker1, '/inventory', 'Inventory', 'worker-inventory');
  await visit(page, worker1, '/expenses', 'Expenses', 'worker-expenses');
  await visit(page, worker1, '/account', 'Account');
  for (const owned of [
    '/suppliers',
    '/workers',
    '/drawings',
    '/finance',
    '/reports',
    '/scrap',
    '/settings',
    '/backups',
    '/audit',
  ]) {
    await visit(page, worker1, owned, 'Owner only');
  }
  for (const gone of ['Suppliers', 'Workers', 'Finance', 'Owner drawings', 'Reports', 'Backups']) {
    await expect(
      page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: gone }),
    ).toHaveCount(0);
  }
});
