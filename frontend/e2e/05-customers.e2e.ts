import { api, customerByName, expect, figure, loginApi, makeOrder, test, type Json } from './fixtures';

test('customers: edit contact, duplicate-name conflict, merge conserves balances', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const a = api(request);

  // F owes 1,450. G owes 1,050 (part paid) and holds 550 credit (overpaid a second order).
  await makeOrder(request, 'Test Customer F');
  const g1 = await makeOrder(request, 'Test Customer G');
  const g2 = await makeOrder(request, 'Test Customer G');
  const g = await customerByName(request, 'Test Customer G');
  await a.post('/payments', { customer_id: g.id, job_id: g1.id, amount_rupees: 400 });
  await a.post('/payments', { customer_id: g.id, job_id: g2.id, amount_rupees: 2000 });
  const f = await customerByName(request, 'Test Customer F');
  const gBefore = await customerByName(request, 'Test Customer G');
  expect([f.outstanding_paise, f.credit_paise]).toEqual([145000, 0]);
  expect([gBefore.outstanding_paise, gBefore.credit_paise]).toEqual([105000, 55000]);

  // edit the contact
  await page.goto(`/customers/${f.id}`);
  await page.getByRole('button', { name: 'Edit contact' }).click();
  await page.getByLabel('Phone').fill('555-0100');
  await page.getByLabel('Place').fill('Test Town');
  await page.getByRole('button', { name: 'Save contact' }).click();
  const contact = page.getByRole('region', { name: 'Contact' });
  await expect(figure(contact, 'Phone')).toHaveText('555-0100');
  await expect(figure(contact, 'Place')).toHaveText('Test Town');
  expect((await customerByName(request, 'Test Customer F')).phone).toBe('555-0100');

  // renaming F to G's name is refused with a way forward
  await page.getByRole('button', { name: 'Edit contact' }).click();
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Test Customer G');
  await page.getByRole('button', { name: 'Save contact' }).click();
  await expect(page.getByRole('alert').filter({ hasText: /merg/i })).toBeVisible();
  await expect(page.getByText('Another customer already has this name')).toBeVisible();
  expect((await customerByName(request, 'Test Customer F')).id).toBe(f.id); // unchanged

  // merge F into G from that conflict
  await page.getByRole('button', { name: 'Merge instead' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('region', { name: 'Will be kept' })).toContainText('Test Customer G');
  await dialog.getByLabel(/Type the name of the customer to keep/).fill('Test Customer G');
  await dialog.getByRole('button', { name: 'Merge customers' }).click();

  await expect(page).toHaveURL(new RegExp(`/customers/${g.id}$`));
  await expect(page.getByText('Test Customer F was merged into Test Customer G')).toBeVisible();
  const balances = page.getByRole('region', { name: 'Balances' });
  await expect(figure(balances, 'Outstanding')).toHaveText('₹2,500'); // 1,450 + 1,050
  await expect(figure(balances, 'Credit')).toHaveText('₹550');
  const merged = await customerByName(request, 'Test Customer G');
  expect([merged.outstanding_paise, merged.credit_paise]).toEqual([250000, 55000]);
  expect(merged.invoiced_paise).toBe(f.invoiced_paise + gBefore.invoiced_paise);
  expect(merged.collected_paise).toBe(f.collected_paise + gBefore.collected_paise);
  const gone = (await a.get('/customers?q=Test%20Customer%20F')) as Json;
  expect(gone.total).toBe(0);
});
