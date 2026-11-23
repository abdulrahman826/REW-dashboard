import { api, customerByName, expect, loginApi, test, type Json } from './fixtures';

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

test('estimate -> confirm with an advance -> start -> complete with the actual weight -> pay the rest', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const estimate = (await api(request).post('/estimates', {
    ...ESTIMATE,
    customer_name: 'Test Customer Lifecycle',
  })) as Json;

  await page.goto(`/estimates/${estimate.id}`);
  await page.getByRole('button', { name: 'Confirm order' }).click();
  const confirm = page.getByRole('dialog', { name: /confirm order from estimate/i });
  await expect(confirm).toContainText('Nothing is billed until it is completed');
  await confirm.getByLabel(/advance received now/i).fill('1000');
  await confirm.getByLabel(/^reference/i).fill('UTR-E2E');
  await confirm.getByRole('button', { name: 'Confirm order' }).click();

  // a pending order: expected value and the advance, no bill
  await expect(page).toHaveURL(/\/orders\/\d+$/);
  const orderId = Number(/orders\/(\d+)$/.exec(page.url())![1]);
  await expect(page.getByText('PENDING', { exact: true })).toBeVisible();
  const calc = page.getByRole('region', { name: 'Calculation' });
  await expect(calc).toContainText('Advance held');
  await expect(calc).toContainText('₹1,000');
  await expect(calc).toContainText('Not billed yet');
  await expect(page.getByRole('table', { name: 'Payments' })).toContainText('UTR-E2E');
  const lathe = await customerByName(request, 'Test Customer Lifecycle');
  expect(((await api(request).get(`/customers/${lathe.id}`)) as Json).outstanding_paise).toBe(0); // nobody owes anything yet

  // a second confirmation of the same estimate is refused
  const again = await request.post(`/api/estimates/${estimate.id}/confirm`, {
    data: {},
    headers: { 'Idempotency-Key': 'e2e-second' },
  });
  expect(again.status()).toBe(409);

  await page.getByRole('button', { name: 'Start work' }).click();
  await expect(page.getByText('IN PROGRESS', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Complete and bill' }).click();
  const complete = page.getByRole('dialog', { name: /complete order/i });
  await complete.getByLabel(/actual finished weight/i).fill('10');
  await complete.getByRole('button', { name: 'Complete and bill' }).click();

  // billed from the actual weight; the advance is still linked, so only the rest is due
  await expect(page.getByText('DUE', { exact: true })).toBeVisible();
  await expect(calc).toContainText('₹1,450');
  await expect(calc).toContainText('₹450');
  const order = (await api(request).get(`/jobs/${orderId}`)) as Json;
  expect(order).toMatchObject({
    lifecycle: 'completed',
    amount_rupees: 1450,
    paid_paise: 100000,
    due_paise: 45000,
  });
  await expect(page.getByText(/Completed - final bill/)).toBeVisible();

  await page.getByRole('button', { name: 'Add payment' }).click();
  const pay = page.getByRole('dialog', { name: /add payment/i });
  await pay.getByLabel(/amount received/i).fill('450');
  await pay.getByRole('button', { name: 'Save payment' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Done' }).click();
  await expect(page.getByText('PAID', { exact: true })).toBeVisible();
  const payments = ((await api(request).get(`/jobs/${orderId}`)) as Json).payments as Json[];
  expect(payments.map((p) => p.purpose).sort()).toEqual(['advance', 'final']);
});

test('cancelling keeps the advance as customer credit; the owner then refunds it', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const estimate = (await api(request).post('/estimates', {
    ...ESTIMATE,
    customer_name: 'Test Customer Lifecycle Cancel',
  })) as Json;
  const made = await request.post(`/api/estimates/${estimate.id}/confirm`, {
    data: { advance: { amount_rupees: 1500 } },
    headers: { 'Idempotency-Key': 'e2e-cancel' },
  });
  expect(made.status()).toBe(201);
  const orderId = ((await made.json()) as Json).order.id as number;

  await page.goto(`/orders/${orderId}`);
  await page.getByRole('button', { name: 'Cancel order' }).click();
  const dialog = page.getByRole('dialog', { name: /cancel order/i });
  await expect(dialog).toContainText('becomes customer credit');
  await dialog.getByLabel(/reason for cancelling/i).fill('customer withdrew');
  await dialog.getByRole('button', { name: 'Cancel order' }).click();
  await expect(page.getByText('CANCELLED', { exact: true })).toBeVisible();

  const customer = await customerByName(request, 'Test Customer Lifecycle Cancel');
  await page.goto(`/customers/${customer.id}`);
  const balances = page.getByRole('region', { name: 'Balances' });
  await expect(balances).toContainText('₹1,500'); // credit, not income and not refunded
  expect(((await api(request).get(`/customers/${customer.id}`)) as Json).outstanding_paise).toBe(0);

  await page.getByRole('button', { name: 'Refund credit' }).click();
  const refund = page.getByRole('dialog', { name: /refund credit/i });
  await refund.getByLabel(/^reason/i).fill('paid back in cash');
  await refund.getByRole('button', { name: 'Record refund' }).click();
  await expect(page.getByRole('table', { name: 'Refunds and kept credit' })).toContainText(
    'paid back in cash',
  );
  const after = (await api(request).get(`/customers/${customer.id}`)) as Json;
  expect(after).toMatchObject({ credit_paise: 0, refunded_paise: 150000, collected_paise: 150000 });
});
