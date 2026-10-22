import { api, expect, loginApi, makeOrder, test, type Json } from './fixtures';
import { readXlsx } from './xlsx';

const DAY = '2025-01-15'; // a day nothing else touches, so every figure of the day is known exactly
const rupees = (paise: number) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(paise / 100);

test('reports equal what the tests created; scrap sale; Excel export parsed', async ({ page }, testInfo) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const a = api(request);

  // two workbook-vector orders (1,450 billed, margin 627.9939 each), 1,000 collected, 5 kg of scrap sold for 200
  const o1 = await makeOrder(request, 'Test Customer H', { order_date: DAY });
  await makeOrder(request, 'Test Customer H', { order_date: DAY });
  const h = ((await a.get('/customers?q=Test%20Customer%20H')) as Json).items[0] as Json;
  await a.post('/payments', { customer_id: h.id, job_id: o1.id, amount_rupees: 1000, paid_on: DAY });

  await page.goto('/scrap');
  await page.getByRole('form', { name: 'Record a scrap sale' }).getByLabel('Date').fill(DAY);
  await page.getByLabel('Weight sold (kg)').fill('5');
  await page.getByLabel('Amount received (whole rupees)').fill('200');
  await page.getByLabel('Buyer (optional)').fill('Test Buyer');
  await page.getByRole('button', { name: 'Record sale' }).click();
  await expect(page.getByText('Scrap sale recorded')).toBeVisible();

  await page.goto(`/reports?tab=daily&date=${DAY}`);
  const tile = (label: string) => page.getByRole('region', { name: label, exact: true }).locator('.tile-value');
  await expect(tile('Orders')).toHaveText('2');
  await expect(tile('Billed')).toHaveText('₹2,900');
  await expect(tile('Collected')).toHaveText('₹1,000');
  await expect(tile('Margin on billed orders')).toHaveText('₹1,255.99'); // 2 x 627.9939, scrap excluded
  await expect(tile('Scrap sold (realized)')).toHaveText('₹200');
  await expect(tile('Profit')).toHaveText('₹1,455.99'); // margin + scrap sold
  await expect(tile('Estimated unsold scrap')).toContainText('₹115.03'); // 2 x 57.5171, shown but not counted
  await expect(page.getByRole('region', { name: 'Estimated unsold scrap' })).toContainText('NOT counted in profit');
  const dues = (await a.get('/dues')) as Json;
  await expect(tile('Outstanding now')).toHaveText(rupees(dues.total_outstanding_paise));
  await expect(tile('Customer credit now')).toHaveText(rupees(dues.total_credit_paise));

  // the API says the same
  const summary = (await a.get(`/reports/summary?start=${DAY}&end=2025-01-16`)) as Json;
  expect(summary.billed_paise).toBe(290000);
  expect(summary.collected_paise).toBe(100000);
  expect(summary.margin).toBeCloseTo(1255.9878, 2);
  expect(summary.profit).toBeCloseTo(1455.9878, 2);
  expect(summary.scrap_sold.amount_paise).toBe(20000);

  // Excel export through the browser
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export Excel' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^report-\d{8}\.xlsx$/);
  const saved = testInfo.outputPath('report.xlsx');
  await file.saveAs(saved);
  const rows = readXlsx(saved);
  expect(rows[0]?.map((c) => c.value)).toEqual(['Figure', 'Value']);
  const figureOf = (prefix: string) => Number(rows.find((r) => r[0]?.value.startsWith(prefix))?.[1]?.value);
  expect(figureOf('Orders')).toBe(2);
  expect(figureOf('Billed')).toBe(2900);
  expect(figureOf('Collected')).toBe(1000);
  expect(figureOf('Margin')).toBeCloseTo(1255.99, 2);
  expect(figureOf('Profit')).toBeCloseTo(1455.99, 2);

  // the dues export: header row, a data row for the customer, a SUM total
  await page.goto('/payments');
  const duesDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export Excel' }).click();
  const duesFile = testInfo.outputPath('dues.xlsx');
  await (await duesDownload).saveAs(duesFile);
  const dues2 = readXlsx(duesFile);
  expect(dues2[0]?.map((c) => c.value)).toContain('Customer');
  const row = dues2.find((r) => r.some((c) => c.value === 'Test Customer H'));
  expect(row?.some((c) => Number(c.value) === 1900)).toBeTruthy();
  expect(dues2.flat().some((c) => c.formula?.startsWith('SUM('))).toBeTruthy();
});
