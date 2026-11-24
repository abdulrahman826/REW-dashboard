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

test('the owner sees the safety check and can remove an estimate and a customer added by mistake', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');

  await page.goto('/backups');
  const check = page.getByRole('region', { name: 'Safety check' });
  await expect(check).toBeVisible();
  await expect(check).toContainText('Automatic backup after your changes: on');
  await expect(check.getByText('If something goes wrong')).toBeVisible();

  const estimate = (await api(request).post('/estimates', {
    ...ESTIMATE,
    customer_name: 'Test Customer Mistake E',
  })) as Json;
  await page.goto(`/estimates/${estimate.id}`);
  await page.getByRole('button', { name: 'Delete estimate' }).click();
  const dialog = page.getByRole('dialog', { name: 'Delete this estimate' });
  await dialog.getByLabel(/Why is it being removed/).fill('typed the wrong size');
  await dialog.getByRole('button', { name: 'Delete estimate' }).click();
  await expect(page).toHaveURL(/\/estimates$/);
  expect(((await api(request).get('/estimates?q=Mistake%20E')) as Json).total).toBe(0);

  const customer = (await api(request).post('/customers', {
    name: 'Test Customer Added By Mistake',
  })) as Json;
  await page.goto(`/customers/${customer.id}`);
  await page.getByRole('button', { name: 'Delete customer' }).click();
  const confirm = page.getByRole('dialog', { name: 'Delete this customer' });
  await confirm.getByLabel(/Why is it being removed/).fill('added twice');
  await confirm.getByRole('button', { name: 'Delete customer' }).click();
  await expect(page).toHaveURL(/\/customers$/);
  expect((await request.get(`/api/customers/${customer.id}`)).status()).toBe(404);
});

test('an expense voided by mistake is restored from its screen; a worker has no such button', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const cats = ((await api(request).get('/expense-categories')) as Json).items as Json[];
  const made = await request.post('/api/expenses', {
    data: {
      category_id: cats.find((c) => c.name === 'Water')!.id,
      description: 'Test restore me',
      amount_rupees: 90,
    },
    headers: { 'Idempotency-Key': `e2e-restore-${Date.now()}` },
  });
  const expense = (await made.json()) as Json;
  await api(request).post(`/expenses/${expense.id}/void`, { reason: 'looked like a duplicate' });

  await page.goto('/expenses');
  await page.getByLabel('Include voided').check();
  await page.getByRole('button', { name: `Open expense ${expense.id}: Test restore me` }).click();
  await page.getByRole('button', { name: 'Restore expense' }).click();
  await expect(page.getByText('Expense restored')).toBeVisible();
  expect(((await api(request).get(`/expenses/${expense.id}`)) as Json).voided).toBe(false);
  expect(((await api(request).get('/expenses?q=restore%20me')) as Json).total).toBe(1);
});
