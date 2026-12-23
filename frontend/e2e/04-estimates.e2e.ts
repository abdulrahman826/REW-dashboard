import { api, expect, figure, loginApi, test, type Json } from './fixtures';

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

test('new estimate: weight per sheet, masked price, hidden cost rates, quotation without the price', async ({
  page,
}, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text());
  });
  await loginApi(page.request, 'owner');

  await page.goto('/estimates/new');
  // the owner's example: 2 sheets of 48 x 24 in, 2 mm, density 8.2
  await page.getByLabel('Pieces').fill('2');
  await page.getByLabel('Height (in)').fill('48');
  await page.getByLabel('Width (in)').fill('24');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  const price = page.getByLabel('Sell price per kg (₹)');
  const request = page.waitForRequest((r) => r.url().endsWith('/api/calc/estimate'));
  await price.pressSequentially('145');

  // private price: white dots on black, no visible label, still the typed number
  await expect(price).toHaveValue('145');
  await expect(price).toHaveCSS('background-color', 'rgb(0, 0, 0)');
  await expect(price).toHaveCSS('color', 'rgb(255, 255, 255)');
  await expect(price).toHaveCSS('-webkit-text-security', 'disc');
  await expect(price).toHaveAttribute('type', 'text');
  await expect(page.getByRole('textbox', { name: 'Sell price per kg (₹)' })).toHaveCount(1);
  // invisible to the eye, and not `visibility: hidden`, which would take it from screen readers as well
  await expect(page.getByText('Sell price per kg (₹)')).toHaveCSS('opacity', '0');
  await expect(page.getByText('Sell price per kg (₹)')).toHaveCSS('visibility', 'visible');

  // cost rates: not on screen, but still sent with the calculation
  await expect(page.getByRole('heading', { name: 'Cost rates' })).toHaveCount(0);
  await expect(page.getByText('Cost rates')).toBeHidden();
  for (const label of ['Sheet cost per kg (₹)', 'Scrap price per kg (₹)', 'Density (g/cm³)'])
    await expect(page.getByLabel(label)).toBeHidden();
  expect(Object.keys((await request).postDataJSON() as Json)).toEqual(
    expect.arrayContaining(['sheet_cost_per_kg', 'scrap_per_kg', 'density']),
  );

  const panel = page.getByRole('region', { name: 'Live results' });
  await expect(figure(panel, 'Number of sheets')).toHaveText('2');
  await expect(figure(panel, 'Weight per sheet')).toHaveText('12.189 kg');
  await expect(figure(panel, 'Total weight')).toHaveText('24.378 kg');
  await expect(figure(panel, 'Material cost')).toContainText('₹');
  await expect(figure(panel, 'Margin')).toContainText('₹');
  await page.screenshot({ path: testInfo.outputPath('new-estimate.png'), fullPage: true });

  await page.getByLabel('Pieces').fill('5');
  await expect(figure(panel, 'Number of sheets')).toHaveText('5');
  await expect(figure(panel, 'Weight per sheet')).toHaveText('12.189 kg');
  await expect(figure(panel, 'Total weight')).toHaveText('60.944 kg');
  await page.getByLabel('Pieces').fill('2');
  await expect(figure(panel, 'Total weight')).toHaveText('24.378 kg');

  // save, then open it again from the list and print
  await page.getByRole('combobox', { name: 'Customer', exact: true }).fill('Test Customer S');
  await page.getByRole('button', { name: 'Save estimate' }).click();
  await expect(page).toHaveURL(/\/estimates\/\d+$/);
  await page.goto('/estimates');
  await page.getByRole('cell', { name: 'Test Customer S' }).click();
  await expect(page).toHaveURL(/\/estimates\/\d+$/);
  await page.getByRole('link', { name: 'Print quotation' }).click();
  const sheet = page.getByRole('article', { name: 'Quotation' });
  await expect(sheet.getByRole('columnheader')).toHaveText(['Size', 'Thickness', 'Pieces', 'Estimated weight', 'Total']);
  await expect(sheet).toContainText('₹2,474');
  expect(await page.locator('body').innerText()).not.toMatch(/per kg|₹145|cost|margin|scrap|density/i);
  expect(errors).toEqual([]);
});
