import fs from 'node:fs';
import { api, expect, loginApi, test, type Json } from './fixtures';

test('settings: a new density is used by the next order; add a user', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');

  await page.goto('/settings?tab=rates');
  await page.getByLabel(/^Steel density/).fill('7.5');
  await page.getByRole('button', { name: 'Save rates & density' }).click();
  await expect(page.getByText('Rates and density saved')).toBeVisible();
  expect(((await api(request).get('/reference')) as Json).density).toBe(7.5);

  await page.goto('/orders/new');
  await expect(page.getByLabel('Density (g/cm³)')).toHaveValue('7.5');
  await page.getByRole('combobox', { name: 'Customer', exact: true }).fill('Test Customer J');
  await page.getByLabel('Width (in)').fill('12');
  await page.getByLabel('Height (in)').fill('48');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  await page.getByLabel('Pieces').fill('2');
  await page.getByLabel('Measured weight (kg)').fill('10');
  await page.getByLabel(/^Price per kg/).fill('145');
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page).toHaveURL(/\/orders\/\d+$/);
  const [order] = ((await api(request).get('/jobs?q=Test%20Customer%20J')) as Json).items as Json[];
  expect(order.density).toBe(7.5);
  // 7.5 instead of 8.2 changes the sheet weight: 12 x 48 in, 2 mm, 2 pcs
  expect(order.sheet_weight_kg).toBeCloseTo((11.742944256 / 7.9) * 7.5, 6);
  await api(request).put('/settings', { density: 8.2 });

  await page.goto('/settings?tab=users');
  await page.getByLabel('Username').fill('e2e-extra');
  await page.getByLabel(/^Temporary password/).fill(`Tmp-${Date.now()}-x`);
  await page.getByRole('button', { name: 'Add assistant' }).click();
  await expect(page.getByText('Assistant e2e-extra added')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reset password for e2e-extra' })).toBeVisible();
  // the owner cannot lock themselves out: the API's rule is shown and nothing changes
  await page.getByRole('button', { name: 'Deactivate e2e-owner' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Deactivate', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: /yourself|last/i })).toBeVisible();
  await expect(page.getByRole('row', { name: /e2e-owner/ })).toContainText('ACTIVE');
});

test('backup: create, download a real SQLite file; the audit log shows what was done', async ({ page }, testInfo) => {
  await loginApi(page.request, 'owner');
  await page.goto('/backups');
  await page.getByRole('button', { name: 'Back up now' }).click();
  await expect(page.getByText(/Backup .* created/)).toBeVisible();
  const row = page.getByRole('table', { name: 'Backups' }).getByRole('row').nth(1);
  await expect(row).toContainText('VERIFIED');

  const download = page.waitForEvent('download');
  await row.getByRole('button', { name: /^Download / }).click();
  const target = testInfo.outputPath('backup.db');
  await (await download).saveAs(target);
  const head = fs.readFileSync(target).subarray(0, 15).toString('latin1');
  expect(head).toBe('SQLite format 3');

  await page.goto('/audit');
  const log = page.getByRole('region', { name: 'Audit log' });
  await expect(log).toContainText('e2e-owner');
  for (const what of [/setting/i, /user #/i, /backup/i, /order #/i]) {
    await expect(log).toContainText(what);
  }
});
