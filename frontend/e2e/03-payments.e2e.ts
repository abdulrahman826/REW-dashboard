import { api, customerByName, expect, figure, loginApi, makeOrder, test, type Json } from './fixtures';
import type { Page } from '@playwright/test';

async function addPayment(page: Page, rupees: string): Promise<void> {
  await page.getByRole('button', { name: 'Add payment' }).click();
  await page.getByLabel('Amount received (whole rupees)').fill(rupees);
  await page.getByRole('button', { name: 'Save payment' }).click();
}

const dueRow = (page: Page, name: string) =>
  page.getByRole('table', { name: 'Dues' }).getByRole('row', { name: new RegExp(name) });

test('partial payment then the remainder: DUE, then PAID, dues follow', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const order = await makeOrder(request, 'Test Customer B');
  const calc = page.getByRole('region', { name: 'Calculation' });

  await page.goto(`/orders/${order.id}`);
  await addPayment(page, '500');
  await expect(page.getByRole('dialog')).toContainText('No credit was created');
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(figure(page.getByRole('region', { name: 'Order' }), 'Status')).toHaveText('DUE');
  await expect(figure(calc, 'Due')).toHaveText('₹950');
  await page.goto('/payments');
  await expect(dueRow(page, 'Test Customer B')).toContainText('₹950');
  expect((await customerByName(request, 'Test Customer B')).outstanding_paise).toBe(95000);

  await page.goto(`/orders/${order.id}`);
  await addPayment(page, '950');
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(figure(page.getByRole('region', { name: 'Order' }), 'Status')).toHaveText('PAID');
  await expect(figure(calc, 'Due')).toHaveText('₹0');
  await page.goto('/payments');
  await expect(page.getByRole('table', { name: 'Dues' }).or(page.getByText('Nobody owes anything'))).toBeVisible();
  await expect(page.getByText('Test Customer B')).toHaveCount(0);
  expect((await customerByName(request, 'Test Customer B')).outstanding_paise).toBe(0);
});

test('overpayment becomes separate credit; apply credit only on click; void updates totals', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const first = await makeOrder(request, 'Test Customer C');

  await page.goto(`/orders/${first.id}`);
  await addPayment(page, '2000');
  await expect(page.getByRole('dialog')).toContainText('Customer credit created: ₹550');
  await page.getByRole('button', { name: 'Done' }).click();
  const customer = await customerByName(request, 'Test Customer C');
  expect(customer.credit_paise).toBe(55000);
  expect(customer.outstanding_paise).toBe(0);

  // a new bill: the credit is NOT used by itself
  const second = await makeOrder(request, 'Test Customer C');
  await page.goto(`/customers/${customer.id}`);
  const balances = page.getByRole('region', { name: 'Balances' });
  await expect(figure(balances, 'Outstanding')).toHaveText('₹1,450');
  await expect(figure(balances, 'Credit')).toHaveText('₹550');
  await page.goto('/payments');
  const row = dueRow(page, 'Test Customer C');
  await expect(row).toContainText('₹1,450');
  await expect(row).toContainText('₹550');

  // explicit click, exact amount
  await row.getByRole('button', { name: /Apply credit/ }).click();
  await expect(page.getByRole('dialog')).toContainText('Move ₹550');
  const applied = page.waitForResponse((r) => r.url().endsWith(`/customers/${customer.id}/apply-credit`));
  await page.getByRole('dialog').getByRole('button', { name: 'Apply credit' }).click();
  expect(((await (await applied).json()) as Json).applied_paise).toBe(55000);
  await expect(row).toContainText('₹900');
  const after = await customerByName(request, 'Test Customer C');
  expect([after.outstanding_paise, after.credit_paise]).toEqual([90000, 0]);

  // void the payment that went onto the second order: it stops counting everywhere
  await page.goto(`/customers/${customer.id}`);
  await expect(figure(balances, 'Collected')).toHaveText('₹2,000');
  const target = page.getByRole('row', { name: new RegExp(`Order #${second.order_no}`) }).first();
  await target.getByRole('button', { name: 'Void' }).click();
  await page.getByLabel('Reason for voiding').fill('e2e: entered by mistake');
  await page.getByRole('button', { name: 'Void payment' }).click();
  await expect(figure(balances, 'Collected')).toHaveText('₹1,450');
  await expect(figure(balances, 'Outstanding')).toHaveText('₹1,450');
  await expect(page.getByText('VOIDED', { exact: true })).toBeVisible();
});

test('deleting an order that has a payment keeps the money as customer credit', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const order = await makeOrder(request, 'Test Customer D');
  const customer = await customerByName(request, 'Test Customer D');
  await api(request).post('/payments', { customer_id: customer.id, job_id: order.id, amount_rupees: 600 });

  await page.goto(`/orders/${order.id}`);
  await page.getByRole('button', { name: 'Delete', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('stay as credit');
  await expect(dialog).toContainText('₹600');
  await dialog.getByLabel('Reason for deleting').fill('e2e: duplicate entry');
  await dialog.getByRole('button', { name: 'Delete order' }).click();
  await expect(page).toHaveURL(/\/orders$/);

  await page.goto(`/customers/${customer.id}`);
  await expect(figure(page.getByRole('region', { name: 'Balances' }), 'Credit')).toHaveText('₹600');
  const after = await customerByName(request, 'Test Customer D');
  expect([after.credit_paise, after.outstanding_paise, after.collected_paise]).toEqual([60000, 0, 60000]);
});

test('a lost reply then Save again records exactly one payment', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const order = await makeOrder(request, 'Test Customer L');
  await page.goto(`/orders/${order.id}`);

  let lost = false;
  await page.route('**/api/payments', async (route) => {
    if (route.request().method() !== 'POST' || lost) return route.continue();
    lost = true;
    await route.fetch(); // the server receives and records it...
    await route.abort('failed'); // ...but the browser never sees the answer
  });
  await addPayment(page, '300');
  await expect(page.getByRole('alert').filter({ hasText: 'The server may have received this' })).toBeVisible();

  await page.getByRole('button', { name: 'Save payment' }).click(); // same key: replayed, not repeated
  await expect(page.getByRole('dialog')).toContainText('Payment recorded');
  await page.getByRole('button', { name: 'Done' }).click();

  const list = (await api(request).get(`/payments?customer_id=${(await customerByName(request, 'Test Customer L')).id}`)) as Json;
  expect(list.items).toHaveLength(1);
  expect(list.items[0].amount_paise).toBe(30000);
});
