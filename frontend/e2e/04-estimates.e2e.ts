import { api, expect, loginApi, test, type Json } from './fixtures';

test('estimate -> printable quotation without cost words -> order with the weight left to measure', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');

  await page.goto('/estimates/new');
  await page.getByRole('combobox', { name: 'Customer', exact: true }).fill('Test Customer E');
  await page.getByLabel('Pieces').fill('2');
  await page.getByLabel('Height (in)').fill('12');
  await page.getByLabel('Width (in)').fill('48');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  await page.getByLabel('Sell price per kg (₹)').fill('145');
  await page.getByRole('button', { name: 'Save estimate' }).click();
  await expect(page).toHaveURL(/\/estimates\/(\d+)$/);
  const estimateId = Number(/estimates\/(\d+)$/.exec(page.url())![1]);

  // the quotation: customer-facing figures only
  await page.getByRole('link', { name: 'Print quotation' }).click();
  await expect(page).toHaveURL(new RegExp(`/print/quote/${estimateId}$`));
  const sheet = page.getByRole('article', { name: 'Quotation' });
  await expect(sheet).toContainText('Estimate - not an invoice');
  await expect(sheet).toContainText('Test Customer E');
  await expect(sheet).toContainText('2 mm');
  const text = await page.locator('body').innerText();
  expect(text).not.toMatch(/cost|margin|scrap|density|profit/i);

  // estimate -> order
  await page.getByRole('link', { name: 'Back to estimate' }).click();
  await page.getByRole('link', { name: 'Create order' }).click();
  await expect(page).toHaveURL(new RegExp(`/orders/new\\?estimate=${estimateId}$`));
  await expect(page.getByText(`Prefilled from estimate #${estimateId}`)).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Customer', exact: true })).toHaveValue('Test Customer E');
  await expect(page.getByLabel('Height (in)')).toHaveValue('12');   // D-23: height stays height, width stays width
  await expect(page.getByLabel('Width (in)')).toHaveValue('48');
  await expect(page.getByLabel('Pieces')).toHaveValue('2');
  await expect(page.getByLabel(/^Price per kg/)).toHaveValue('145');
  await expect(page.getByLabel('Thickness (mm)')).toHaveValue('2');
  const weight = page.getByLabel('Measured weight (kg)');
  await expect(weight).toHaveValue('');
  await expect(page.getByText('forecast - enter the measured weight')).toBeVisible();

  // weight is required: nothing is saved without it
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Enter the measured weight in kg', { exact: true })).toBeVisible();
  expect(((await api(request).get('/jobs?q=Test%20Customer%20E')) as Json).total).toBe(0);

  await weight.fill('10');
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page).toHaveURL(/\/orders\/\d+$/);
  const order = ((await api(request).get('/jobs?q=Test%20Customer%20E')) as Json).items[0] as Json;
  expect(order.estimate_id).toBe(estimateId);
  expect(order.weight_kg).toBe(10);
  await expect(page.getByRole('link', { name: `#${estimateId}` })).toBeVisible();
});
