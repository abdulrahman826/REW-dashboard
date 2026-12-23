import { api, credentials, expect, loginApi, startBackend, stopBackend, test, type Json } from './fixtures';

test('backend stopped mid-session: friendly banner, then recovery after restart', async ({ page }) => {
  await loginApi(page.request, 'owner');
  await page.goto('/customers');
  await expect(page.getByRole('heading', { name: 'Customers', exact: true })).toBeVisible();

  stopBackend();
  try {
    // a search needs fresh data from the server (the page code itself is already loaded)
    await page.getByRole('searchbox', { name: 'Search' }).fill('no such customer');
    await expect(page.getByRole('alert').filter({ hasText: 'Cannot reach the server' }).first()).toBeVisible({ timeout: 30_000 });
  } finally {
    await startBackend();
  }
  // the app probes the server and recovers on its own; the data is still there
  await expect(page.getByRole('alert').filter({ hasText: 'Cannot reach the server' }).first()).toHaveCount(0, { timeout: 30_000 });
  await expect(page.getByText('Connection restored')).toBeVisible();
  await expect(page.getByText('No customers match this search')).toBeVisible();
});

test('session end: expiry shows the re-login dialog (page kept); a revoked session shows the notice', async ({
  page,
  browser,
}) => {
  // 1) the clock passes the 12 h expiry: a dialog opens over the page, logging in again carries on
  await page.clock.install();
  await loginApi(page.request, 'owner');
  await page.goto('/customers');
  await expect(page.getByRole('heading', { name: 'Customers', exact: true })).toBeVisible();
  await page.clock.fastForward(13 * 3_600_000);
  const dialog = page.getByRole('dialog', { name: 'Session ended' });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel('Password').fill(credentials('owner').password);
  const relogin = page.waitForResponse((r) => r.url().endsWith('/api/login'));
  await dialog.getByRole('button', { name: 'Log in' }).click();
  expect((await relogin).status()).toBe(200);
  await page.clock.setSystemTime(new Date()); // the browser's pretend 13 h later ends; the new session is 12 h from now
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Customers', exact: true })).toBeVisible();

  // 2) the server stops accepting the cookie (password changed from another session): back to the login page
  const owner = api(page.request);
  const victim = (await owner.post('/users', { username: 'e2e-victim', password: 'Victim-pass-1', role: 'assistant' })) as Json;
  const other = await browser.newContext({ baseURL: page.url().split('/').slice(0, 3).join('/') });
  try {
    const p2 = await other.newPage();
    const res = await p2.request.post('/api/login', { data: { username: 'e2e-victim', password: 'Victim-pass-1' } });
    expect(res.ok()).toBeTruthy();
    await p2.goto('/orders');
    await expect(p2.getByRole('heading', { name: 'Orders' })).toBeVisible();
    await owner.patch(`/users/${victim.id}`, { password: 'Victim-pass-2' });
    await p2.getByRole('link', { name: 'Estimates', exact: true }).click();
    await expect(p2).toHaveURL(/\/login\?.*expired=1/);
    await expect(p2.getByText('Your session has ended. Please log in again.')).toBeVisible();
  } finally {
    await other.close();
  }
});

test('invalid and extreme input is refused with field messages and creates nothing', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  await page.goto('/orders/new');
  await page.getByRole('combobox', { name: 'Customer', exact: true }).fill('Test Customer K');
  await page.getByLabel('Width (in)').fill('12');
  await page.getByLabel('Height (in)').fill('48');
  await page.getByLabel('Thickness (mm)').selectOption({ label: '2 mm' });
  await page.getByLabel('Pieces').fill('0');
  await page.getByLabel('Measured weight (kg)').fill('10');
  await page.getByLabel(/^Price per kg/).fill('145');
  const save = page.getByRole('button', { name: 'Save', exact: true });
  const errors = page.locator('.field-error:visible');
  const errorOf = (label: string | RegExp) =>
    page.locator('.field', { has: page.getByLabel(label) }).locator('.field-error:visible');

  await save.click();
  await expect(errors).toHaveCount(1);
  await expect(errors.first()).toContainText(/pieces/i);

  await page.getByLabel('Pieces').fill('2');
  await page.getByLabel(/^Price per kg/).fill('1000000000'); // far above any real price
  await save.click();
  await expect(errors).toHaveCount(1);
  await expect(errors.first()).toContainText(/price per kg/i);

  await page.getByLabel(/^Price per kg/).fill('1e9'); // not a number as typed
  await save.click();
  await expect(errors).toHaveCount(1);
  await expect(errorOf(/^Price per kg/)).toHaveText('Enter the number only, for example 1000.50');
  await page.getByLabel(/^Price per kg/).fill('145');
  await page.getByLabel('Measured weight (kg)').fill('ten');
  await save.click();
  await expect(errors).toHaveCount(1);
  await expect(errorOf('Measured weight (kg)')).toHaveText('Enter the number only, for example 1000.50');

  await expect(page).toHaveURL(/\/orders\/new$/);
  expect(((await api(request).get('/jobs?q=Test%20Customer%20K')) as Json).total).toBe(0);
  expect(((await api(request).get('/customers?q=Test%20Customer%20K')) as Json).total).toBe(0);

  // the server refuses the same values on its own (no UI in between)
  const res = await request.post('/api/jobs', {
    data: { customer_name: 'Test Customer K', width_in: 12, height_in: 48, thickness_mm: 2, pieces: 0, weight_kg: 10, price_per_kg: 1e9, sheet_cost_per_kg: 70, scrap_per_kg: 33 },
  });
  expect(res.status()).toBe(422);
  const body = (await res.json()) as Json;
  expect((body.errors as Json[]).map((e) => e.field)).toEqual(expect.arrayContaining(['pieces']));
  expect(((await api(request).get('/jobs?q=Test%20Customer%20K')) as Json).total).toBe(0);
});
