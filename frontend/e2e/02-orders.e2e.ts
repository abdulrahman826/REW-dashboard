import { api, expect, figure, loginApi, test, type Json } from './fixtures';

test('owner: workbook vector through the order form (live panel, saved order, API)', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  await page.goto('/orders/new');
  await page.getByRole('combobox', { name: 'Customer', exact: true }).fill('Test Customer A');
  await page.getByLabel('Width (in)').fill('12');
  await page.getByLabel('Height (in)').fill('48');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  await page.getByLabel('Pieces').fill('2');
  await page.getByLabel('Measured weight (kg)').fill('10');
  await page.getByLabel(/^Price per kg/).fill('145');
  await page.getByLabel('Sheet cost per kg (₹)').fill('70');
  await page.getByLabel('Scrap price per kg (₹)').fill('33');
  await page.getByLabel('Density (g/cm³)').fill('7.9');

  const panel = page.getByRole('region', { name: 'Live calculation' });
  await expect(figure(panel, 'Sheet weight')).toHaveText('11.743 kg');
  await expect(figure(panel, 'Amount')).toContainText('₹1,450');
  await expect(figure(panel, 'Margin')).toHaveText('₹627.99');
  await expect(panel).toContainText('Estimated scrap value (unrealized)');

  const saved = page.waitForResponse((r) => r.url().endsWith('/api/jobs') && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  const created = (await (await saved).json()) as Json;
  expect(created.sheet_weight_kg).toBeCloseTo(11.742944256, 9);
  expect(created.amount_rupees).toBe(1450);
  expect(created.margin).toBeCloseTo(627.9939, 3);
  expect(created.rates_source).toBe('entered');

  await expect(page).toHaveURL(new RegExp(`/orders/${created.id}$`));
  const calc = page.getByRole('region', { name: 'Calculation' });
  await expect(figure(calc, 'Sheet weight')).toHaveText('11.743 kg');
  await expect(figure(calc, 'Amount (rounded to whole rupees)')).toContainText('₹1,450');
  await expect(figure(calc, 'Margin')).toHaveText('₹627.99');
  await expect(figure(calc, 'Density')).toHaveText('7.9');

  const fresh = await api(request).get(`/jobs/${created.id}`);
  expect(fresh.sheet_weight_kg).toBeCloseTo(11.742944256, 9);
  expect(fresh.amount_rupees).toBe(1450);
  expect(fresh.margin).toBeCloseTo(627.9939, 3);
  expect(fresh.est_scrap_value).toBeCloseTo(57.5171, 3);
});

test('owner: editing the weight recalculates the amount and keeps the date', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const [order] = ((await api(request).get('/jobs?q=Test%20Customer%20A')) as Json).items as Json[];
  expect(order.order_date).toBeTruthy();

  await page.goto(`/orders/${order.id}/edit`);
  await page.getByLabel('Measured weight (kg)').fill('9');
  const panel = page.getByRole('region', { name: 'Live calculation' });
  await expect(figure(panel, 'Amount')).toContainText('₹1,305');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order.id}$`));
  await expect(figure(page.getByRole('region', { name: 'Calculation' }), 'Amount (rounded to whole rupees)')).toContainText('₹1,305');

  const after = await api(request).get(`/jobs/${order.id}`);
  expect(after.amount_rupees).toBe(1305);
  expect(after.weight_kg).toBe(9);
  expect(after.order_date).toBe(order.order_date);
  expect(after.margin).toBeCloseTo(1305 - 11.742944256 * 70, 3);
  // the order history lists the edit
  await expect(page.getByRole('region', { name: 'History' })).toContainText('Edited');
});
