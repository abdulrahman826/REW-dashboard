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

test('the discount is the last step: the Complete step has no such field, the finished order does', async ({
  page,
}) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const estimate = (await api(request).post('/estimates', { ...ESTIMATE, customer_name: 'Test Customer Discount' })) as Json;
  const confirmed = await request.post(`/api/estimates/${estimate.id}/confirm`, {
    data: {},
    headers: { 'Idempotency-Key': `e2e-disc-${Date.now()}` },
  });
  const order = ((await confirmed.json()) as Json).order as Json;
  await api(request).post(`/jobs/${order.id}/start`);

  await page.goto(`/orders/${order.id}`);
  await page.getByRole('button', { name: 'Complete and bill' }).click();
  const complete = page.getByRole('dialog', { name: /complete order/i });
  await expect(complete.getByLabel(/adjustment|discount/i)).toHaveCount(0);
  await complete.getByLabel(/actual finished weight/i).fill('10');
  await complete.getByRole('button', { name: 'Complete and bill' }).click();

  const calc = page.getByRole('region', { name: 'Calculation' });
  await expect(calc).toContainText('₹1,450');
  await page.getByRole('button', { name: 'Give a discount or add an extra charge' }).click();
  const dialog = page.getByRole('dialog', { name: /change the final bill/i });
  await dialog.getByLabel(/amount \(whole rupees\)/i).fill('150');
  await expect(dialog).toContainText('Final bill: ₹1,300');
  await dialog.getByRole('button', { name: 'Save final bill' }).click();
  await expect(dialog.getByText(/say why the bill is changed/i)).toBeVisible();
  await dialog.getByLabel(/^reason/i).fill('regular customer');
  await dialog.getByRole('button', { name: 'Save final bill' }).click();

  await expect(calc).toContainText('Bill from weight and price');
  await expect(calc).toContainText('Discount');
  await expect(calc).toContainText('regular customer');
  await expect(calc).toContainText('₹1,300');
  expect(((await api(request).get(`/jobs/${order.id}`)) as Json).amount_rupees).toBe(1300);
  await expect(page.getByRole('region', { name: 'Progress' })).toContainText('Bill changed from ₹1,450 to ₹1,300');
});

test('a worker who left the shop is marked as left, disappears from the list and can come back', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const w = (await api(request).post('/workers', {
    name: 'Test Worker Leaver',
    joined_on: '2026-01-01',
    monthly_salary_rupees: 12000,
  })) as Json;
  await page.goto(`/workers/${w.id}`);
  await page.getByRole('button', { name: 'Worker left the shop' }).click();
  const dialog = page.getByRole('dialog', { name: /left the shop/i });
  await expect(dialog).toContainText('stay in the records');
  await dialog.getByRole('button', { name: 'Mark as left' }).click();
  await expect(page.getByText(/left \d/)).toBeVisible();

  await page.goto('/workers');
  await expect(page.getByRole('link', { name: 'Test Worker Leaver' })).toHaveCount(0);
  await page.getByLabel('Show workers who left').check();
  await expect(page.getByRole('link', { name: 'Test Worker Leaver (left)' })).toBeVisible();

  await page.goto(`/workers/${w.id}`);
  await page.getByRole('button', { name: 'Worker is back' }).click();
  await expect(page.getByRole('button', { name: 'Worker left the shop' })).toBeVisible();
  expect(((await api(request).get(`/workers/${w.id}`)) as Json).active).toBe(true);
});
