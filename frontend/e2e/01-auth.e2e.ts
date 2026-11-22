import { credentials, expect, loginUi, recordApi, test } from './fixtures';

test('owner: wrong password, login, 12 h session cookie, logout', async ({ page, context }) => {
  const { username, password } = credentials('owner');
  await page.goto('/login');
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Password').fill(`${password}-wrong`);
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('alert')).toHaveText('Wrong username or password.');

  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('link', { name: 'Reports' })).toBeVisible();
  await expect(page.getByText('OWNER', { exact: true })).toBeVisible();

  const cookies = await context.cookies();
  const session = cookies.find((c) => c.httpOnly && c.expires > 0);
  expect(session, 'session cookie').toBeTruthy();
  const hoursAhead = (session!.expires * 1000 - Date.now()) / 3_600_000;
  expect(hoursAhead).toBeGreaterThan(11.8);
  expect(hoursAhead).toBeLessThan(12.1);

  await page.getByRole('button', { name: 'Log out' }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto('/orders');
  await expect(page).toHaveURL(/\/login/); // the cookie is gone: protected pages send you back
});

test('assistant: no owner navigation, owner routes refused, no owner-only key in any API response', async ({ page }) => {
  const log = recordApi(page);
  await loginUi(page, 'assistant');
  await expect(page.getByText('ASSISTANT', { exact: true })).toBeVisible();
  for (const name of ['Reports', 'Scrap sales', 'Settings', 'Backups', 'Audit log']) {
    await expect(page.getByRole('link', { name, exact: true })).toHaveCount(0);
  }
  for (const route of ['/reports', '/settings', '/audit']) {
    await page.goto(route);
    await expect(page.getByRole('heading', { name: 'Owner only' })).toBeVisible();
  }

  // create an order the way an assistant does: no rates, no density
  await page.goto('/orders/new');
  await page.getByRole('combobox', { name: 'Customer', exact: true }).fill('Test Customer Z');
  await page.getByLabel('Width (in)').fill('12');
  await page.getByLabel('Height (in)').fill('48');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  await page.getByLabel('Pieces').fill('2');
  await page.getByLabel('Measured weight (kg)').fill('10');
  await page.getByLabel('Price per kg (₹)').fill('145');
  await expect(page.getByLabel(/Density/)).toHaveCount(0);
  await expect(page.getByLabel(/Sheet cost/)).toHaveCount(0);
  const panel = page.getByRole('region', { name: 'Live calculation' });
  await expect(panel).toContainText('Amount');
  await expect(panel).toContainText('₹1,450');
  await expect(panel).not.toContainText(/margin|profit|scrap value/i);
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page).toHaveURL(/\/orders\/\d+$/);
  await expect(page.getByText('Cost and margin')).toHaveCount(0);

  // a part payment, then the estimator, dashboard, customers, dues
  await page.getByRole('button', { name: 'Add payment' }).click();
  await page.getByLabel('Amount received (whole rupees)').fill('500');
  await page.getByRole('button', { name: 'Save payment' }).click();
  await page.getByRole('button', { name: 'Done' }).click();

  await page.goto('/estimates/new');
  await page.getByLabel('Pieces').fill('3');
  await page.getByLabel('Height (in)').fill('10');
  await page.getByLabel('Width (in)').fill('20');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  await page.getByLabel('Sell price per kg (₹)').fill('150');
  await page.getByRole('button', { name: 'Save estimate' }).click();
  await expect(page).toHaveURL(/\/estimates\/\d+$/);
  await expect(page.getByRole('heading', { name: /Estimate #\d+/ })).toBeVisible();

  // the heading renders before the data request goes out: wait for the response, or the next goto can cancel it
  const dashboard = page.waitForResponse((r) => new URL(r.url()).pathname === '/api/dashboard');
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  await dashboard;
  await page.goto('/customers');
  await expect(page.getByRole('cell', { name: 'Test Customer Z' })).toBeVisible();
  await page.goto('/payments');
  await expect(page.getByRole('table', { name: 'Dues' }).getByText('Test Customer Z')).toBeVisible();
  await page.goto('/payments?tab=history');
  await expect(page.getByRole('table', { name: 'Payment history' })).toBeVisible();

  const seen = log.seen().join('\n');
  for (const path of ['/api/calc/order', '/api/jobs', '/api/payments', '/api/estimates', '/api/dashboard', '/api/customers', '/api/dues']) {
    expect(seen, path).toContain(path);
  }
  expect(await log.forbiddenKeys()).toEqual([]);
});
