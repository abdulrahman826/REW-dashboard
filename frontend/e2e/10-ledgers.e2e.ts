import { api, expect, loginApi, test, type Json } from './fixtures';

test('a worker records an expense and sees entries only: no totals, no owner screens, no finance data', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'assistant');

  await page.goto('/expenses');
  await expect(page.getByRole('heading', { level: 1, name: 'Expenses' })).toBeVisible();
  await page.getByRole('button', { name: 'Add expense' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add expense' });
  await dialog.getByLabel(/^Category/).selectOption({ label: 'Tea and food' });
  await dialog.getByLabel(/^Description/).fill('Test tea for the workshop');
  await dialog.getByLabel(/^Amount/).fill('185.50');
  await dialog.getByRole('button', { name: 'Save expense' }).click();
  await expect(page.getByText('Expense recorded')).toBeVisible();
  await expect(page.getByRole('table', { name: 'Expenses' })).toContainText('Test tea for the workshop');

  // entries only: no totals tile, no categories card, no navigation to the owner's ledgers
  await expect(page.getByLabel('Expense totals')).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Categories' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Suppliers' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Workers' })).toHaveCount(0);
  const list = (await api(request).get('/expenses')) as Json;
  expect(Object.keys(list).sort()).toEqual(['items', 'total']);

  // the owner screens say so, and the API refuses the data
  await page.goto('/suppliers');
  await expect(page.getByRole('heading', { name: 'Owner only' })).toBeVisible();
  for (const path of [
    '/suppliers',
    '/workers',
    '/drawings',
    '/salary-periods?period=2026-11',
    '/expenses/payroll-lookalikes',
  ]) {
    expect((await request.get(`/api${path}`)).status(), path).toBe(403);
  }
});

test('supplier: bill, part payment, advance applied to the bill; none of it is an expense', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');

  await page.goto('/suppliers');
  await page.getByRole('button', { name: 'Add supplier' }).click();
  await page.getByRole('dialog').getByLabel(/^Name/).fill('Test Supplier E2E');
  await page.getByRole('dialog').getByRole('button', { name: 'Add supplier' }).click();
  await expect(page.getByRole('heading', { name: 'Test Supplier E2E' })).toBeVisible();

  await page.getByRole('button', { name: 'Add bill' }).click();
  const bill = page.getByRole('dialog', { name: /Add bill/ });
  await bill.getByLabel(/^Invoice number/).fill('E2E-1');
  await bill.getByLabel(/^Bill total/).fill('10000');
  await bill.getByRole('button', { name: 'Save bill' }).click();
  await expect(page.getByRole('table', { name: 'Bills' })).toContainText('E2E-1');
  await expect(page.getByLabel('We owe')).toContainText('₹10,000');

  await page.getByRole('button', { name: 'Pay invoice E2E-1' }).click();
  const pay = page.getByRole('dialog', { name: 'Pay invoice E2E-1' });
  await pay.getByLabel(/^Amount/).fill('4000');
  await pay.getByRole('button', { name: 'Record payment' }).click();
  await expect(page.getByLabel('We owe')).toContainText('₹6,000');

  await page.getByRole('button', { name: 'Give advance' }).click();
  const adv = page.getByRole('dialog', { name: /Advance to Test Supplier E2E/ });
  await adv.getByLabel(/^Amount/).fill('2500');
  await adv.getByRole('button', { name: 'Record advance' }).click();
  await expect(page.getByLabel('Advance held')).toContainText('₹2,500');

  await page.getByRole('button', { name: 'Apply to a bill' }).click();
  const alloc = page.getByRole('dialog', { name: 'Apply advance to a bill' });
  await alloc.getByLabel(/^Amount/).fill('2500');
  await alloc.getByRole('button', { name: 'Apply' }).click();
  await expect(page.getByLabel('We owe')).toContainText('₹3,500');
  await expect(page.getByLabel('Advance held')).toContainText('₹0');

  const accountId = Number(/suppliers\/(\d+)/.exec(page.url())![1]);
  const account = (await api(request).get(`/suppliers/${accountId}`)) as Json;
  expect(account).toMatchObject({ outstanding_paise: 350000, advance_remaining_paise: 0, net_paise: 350000 });
  expect(((await api(request).get('/expenses?q=E2E-1')) as Json).total).toBe(0);
});

test('salary: generate the month, add a bonus, take back an advance, pay; salary never becomes an expense', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const worker = (await api(request).post('/workers', {
    name: 'Test Worker E2E',
    joined_on: '2026-01-01',
    monthly_salary_rupees: 20000,
  })) as Json;
  const advance = await request.post(`/api/workers/${worker.id}/advances`, {
    data: { amount_rupees: 3000 },
    headers: { 'Idempotency-Key': 'e2e-worker-advance' },
  });
  expect(advance.status()).toBe(201);

  await page.goto('/workers');
  await page.getByRole('tab', { name: 'Salary by month' }).click();
  await page.getByLabel('Month', { exact: true }).fill('2026-11');
  await page.getByRole('button', { name: /Generate this month/ }).click();
  await expect(page.getByText(/Created \d+/)).toBeVisible();
  await page.getByRole('link', { name: 'Test Worker E2E' }).click();
  await expect(page.getByRole('heading', { name: /Test Worker E2E - 2026-11/ })).toBeVisible();

  await page.getByRole('button', { name: 'Add bonus or deduction' }).click();
  const adj = page.getByRole('dialog', { name: 'Bonus, incentive or deduction' });
  await adj.getByLabel(/^Amount/).fill('1000');
  await adj.getByLabel(/^Reason/).fill('Diwali');
  await adj.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByLabel('Salary cost')).toContainText('₹21,000');

  await page.getByRole('button', { name: 'Take back advance' }).click();
  const rec = page.getByRole('dialog', { name: 'Take back advance' });
  await rec.getByLabel(/^Amount/).fill('2000');
  await rec.getByRole('button', { name: 'Take back' }).click();
  // the cost is unchanged by a recovery; only what is payable falls
  await expect(page.getByLabel('Salary cost')).toContainText('₹21,000');
  await expect(page.getByLabel('Outstanding')).toContainText('₹19,000');

  await page.getByRole('button', { name: 'Pay salary' }).click();
  const salary = page.getByRole('dialog', { name: 'Pay salary' });
  await salary.getByLabel(/^Amount/).fill('19000');
  await salary.getByRole('button', { name: 'Record payment' }).click();
  await expect(page.getByLabel('Outstanding')).toContainText('₹0');

  const list = (await api(request).get('/salary-periods?period=2026-11')) as Json;
  const mine = (list.items as Json[]).find((p) => p.worker === 'Test Worker E2E')!;
  expect(mine).toMatchObject({
    cost_paise: 2100000,
    recovered_paise: 200000,
    paid_paise: 1900000,
    outstanding_paise: 0,
  });
  expect(((await api(request).get(`/workers/${worker.id}`)) as Json).advance_outstanding_paise).toBe(100000);
  expect(((await api(request).get('/expenses?q=Test%20Worker%20E2E')) as Json).total).toBe(0);
});
