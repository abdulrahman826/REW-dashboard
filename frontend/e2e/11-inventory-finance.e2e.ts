import { api, expect, loginApi, test, type Json } from './fixtures';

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
let keys = 0;
const key = () => ({ 'Idempotency-Key': `e2e-inv-${Date.now()}-${++keys}` });

test('stock, an order that issues more than the stock, the owner resolving it, and finance that reconciles', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const post = async (path: string, data: unknown) => {
    const res = await request.post(`/api${path}`, { data, headers: key() });
    expect(res.ok(), `${path}: ${await res.text()}`).toBeTruthy();
    return (await res.json()) as Json;
  };

  const material = await api(request).post('/inventory/materials', { name: 'Test E2E Steel', density: 7.85 });
  const item = await api(request).post('/inventory/items', {
    material_id: material.id,
    thickness_mm: 2,
    length_in: 96,
    width_in: 48,
  });
  const supplier = await api(request).post('/suppliers', { name: 'Test Supplier Stock' });
  const bill = await post('/purchases', {
    supplier_id: supplier.id,
    invoice_no: 'E2E-STK-1',
    purchase_date: '2026-11-02',
    bill_total_rupees: 10800,
  });
  await post(`/purchases/${bill.id}/lines`, {
    lines: [{ item_id: item.id, billing_unit: 'sheet', billed_qty: 3, unit_price: 3600, received_sheets: 3 }],
  });
  const estimate = await api(request).post('/estimates', {
    ...ESTIMATE,
    customer_name: 'Test Customer Stock',
  });
  const order = (await post(`/estimates/${estimate.id}/confirm`, {})).order;
  await api(request).post(`/jobs/${order.id}/start`);

  // inventory: three sheets worth 10,800
  await page.goto('/inventory');
  await expect(page.getByRole('table', { name: 'Stock' })).toContainText('Test E2E Steel 2 mm 96 x 48 in');
  await expect(page.getByLabel('Stock value')).toContainText('₹10,800');

  // the order: issue 5 sheets when 3 are recorded: never blocked, the rest is a shortage
  await page.goto(`/orders/${order.id}`);
  await page.getByRole('button', { name: 'Issue material' }).click();
  const issue = page.getByRole('dialog', { name: 'Issue material to this order' });
  await issue.getByLabel(/^Which sheet/).selectOption({ label: 'Test E2E Steel 2 mm 96 x 48 in' });
  await issue.getByLabel(/^Sheets/).fill('5');
  await issue.getByRole('button', { name: 'Issue' }).click();
  await expect(page.getByRole('region', { name: 'Material' })).toContainText('3 x Test E2E Steel');
  await expect(
    page.getByRole('status').filter({ hasText: 'issued beyond the recorded stock' }),
  ).toBeVisible();
  await expect(page.getByRole('region', { name: 'Material' })).toContainText('₹10,800'); // 3 sheets at the average: the 2 missing have no cost

  // the owner reviews it
  await page.goto('/inventory');
  await page.getByRole('tab', { name: 'Needs review' }).click();
  await expect(page.getByRole('region', { name: 'Open stock shortages' })).toContainText('2 unverified');
  await page.getByRole('button', { name: /^Resolve shortage/ }).click();
  const resolve = page.getByRole('dialog', { name: /Resolve shortage/ });
  await resolve.getByLabel(/^Cost per sheet/).fill('3500');
  await resolve.getByLabel(/^Basis of the cost/).fill('supplier quote');
  await resolve.getByLabel(/^Reason/).fill('bought before the records began');
  await resolve.getByRole('button', { name: 'Resolve' }).click();
  await expect(page.getByText('Nothing needs review')).toBeVisible();
  const material1 = (await api(request).get(`/jobs/${order.id}/material`)) as Json;
  expect(material1.issued_cost_paise).toBe(1080000 + 2 * 350000); // 3 at the average + 2 at the owner's valuation
  expect(material1.open_shortage_qty).toBe(0);

  // close out, complete, and read the finance pages: the bridge reconciles
  const closed = await request.post(`/api/jobs/${order.id}/closeout`, {
    data: { finished_weight_kg: 120, leftovers: [{ kind: 'scrap', weight_kg: 5 }] },
    headers: key(),
  });
  expect(closed.ok()).toBeTruthy();
  await request.post(`/api/jobs/${order.id}/complete`, { data: { final_weight_kg: 120 } });
  await page.goto('/finance');
  await expect(page.getByRole('table', { name: 'Operating profit statement' })).toContainText(
    'Operating profit',
  );
  await page.getByRole('tab', { name: 'Cash flow' }).click();
  await expect(page.getByText('RECONCILED')).toBeVisible();
  await page.getByRole('tab', { name: 'Balances' }).click();
  await expect(page.getByLabel('We owe suppliers')).toBeVisible();
  expect(((await api(request).get(`/suppliers/${supplier.id}`)) as Json).outstanding_paise).toBe(1080000); // this supplier alone
});

test('a worker sees stock quantities only and can attach a receipt; the owner can create a recurring entry', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const material = await api(request).post('/inventory/materials', { name: 'Test E2E Alloy', density: 2.7 });
  await api(request).post('/inventory/items', {
    material_id: material.id,
    thickness_mm: 3,
    length_in: 96,
    width_in: 48,
    min_stock_qty: 2,
  });
  const cats = ((await api(request).get('/expense-categories')) as Json).items as Json[];
  const expense = await (
    await request.post('/api/expenses', {
      data: {
        category_id: cats.find((c) => c.name === 'Tea and food')!.id,
        description: 'Test receipt expense',
        amount_rupees: 75,
      },
      headers: key(),
    })
  ).json();
  await request.post('/api/logout');

  await loginApi(request, 'assistant');
  await page.goto('/inventory');
  await expect(page.getByRole('table', { name: 'Stock' })).toContainText('Test E2E Alloy 3 mm 96 x 48 in');
  await expect(page.getByLabel('Stock value')).toHaveCount(0);
  await expect(page.getByRole('tab', { name: 'Movements' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Finance' })).toHaveCount(0);
  expect((await request.get('/api/finance/balances')).status()).toBe(403);

  await page.goto('/expenses');
  await page.getByRole('button', { name: `Open expense ${expense.id}: Test receipt expense` }).click();
  await page.getByLabel('Attach a receipt').setInputFiles({
    name: 'tea-bill.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4\ne2e\n%%EOF\n'),
  });
  await expect(page.getByRole('link', { name: 'tea-bill.pdf' })).toBeVisible();
  const list = (await api(request).get(`/expenses/${expense.id}/attachments`)) as Json;
  expect(list.items).toHaveLength(1);
  await page.keyboard.press('Escape');
  await request.post('/api/logout');

  await loginApi(request, 'owner');
  await page.goto('/expenses');
  const card = page.getByRole('region', { name: 'Recurring expenses' });
  await card.getByLabel(/^Category/).selectOption({ label: 'Rent' });
  await card.getByLabel(/^Description/).fill('Test recurring rent');
  await card.getByLabel(/^Amount/).fill('8000');
  await card.getByRole('button', { name: 'Add recurring expense' }).click();
  await expect(card).toContainText('Test recurring rent (Rent)');
  await card.locator('#rec-month').fill('2026-12');
  await card.getByRole('button', { name: /Create this month's entries/ }).click();
  await expect(page.getByText(/Created 1, already there 0/)).toBeVisible();
  await card.getByRole('button', { name: /Create this month's entries/ }).click();
  await expect(page.getByText(/Created 0, already there 1/)).toBeVisible();
});
