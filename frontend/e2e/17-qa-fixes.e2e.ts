import { api, expect, loginApi, makeOrder, test, type Json } from './fixtures';

/** Defects of the QA campaign that only a real browser shows. */

test('a discount typed as 100/- is refused, not saved as no discount', async ({ page }) => {
  await loginApi(page.request, 'owner');
  const order = await makeOrder(page.request, 'Test Customer Unreadable');
  await api(page.request).post(`/jobs/${order.id}/adjust-bill`, { adjustment_rupees: -50, note: 'regular' });
  await page.goto(`/orders/${order.id}`);
  await page.getByRole('button', { name: /change the final bill|discount/i }).click();
  const dialog = page.getByRole('dialog', { name: /change the final bill/i });
  const amount = dialog.getByLabel(/^amount/i);
  await amount.fill('100/-');
  await dialog.getByRole('button', { name: 'Save final bill' }).click();
  await expect(dialog.getByText('Enter a whole number, for example 1000')).toBeVisible();
  await expect(amount).toBeFocused();
  expect(((await api(page.request).get(`/jobs/${order.id}`)) as Json).bill_adjustment_rupees).toBe(-50);
  await amount.fill('100');
  await dialog.getByRole('button', { name: 'Save final bill' }).click();
  await expect(dialog).toBeHidden();
  expect(((await api(page.request).get(`/jobs/${order.id}`)) as Json).bill_adjustment_rupees).toBe(-100);
});

test('the first click on Cancel and on Save counts on a blank new order', async ({ page }) => {
  await loginApi(page.request, 'owner');
  await page.goto('/orders/new');
  await expect(page.getByLabel(/^Customer/)).toBeFocused();
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Check the highlighted fields.')).toBeVisible();
  await page.goto('/orders/new');
  await expect(page.getByLabel(/^Customer/)).toBeFocused();
  await page.getByRole('button', { name: 'Cancel' }).click();
  await expect(page).toHaveURL(/\/orders$/);
});

test('a form opened earlier does not undo what somebody else saved', async ({ page }) => {
  await loginApi(page.request, 'owner');
  const order = await makeOrder(page.request, 'Test Customer Two People');
  await page.goto(`/orders/${order.id}/edit`);
  await expect(page.getByLabel(/^Measured weight/)).toHaveValue('10');
  await api(page.request).patch(`/jobs/${order.id}`, { weight_kg: '20' });
  await page.getByLabel(/^Notes/).fill('call before delivery');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order.id}$`));
  const now = (await api(page.request).get(`/jobs/${order.id}`)) as Json;
  expect([Number(now.weight_kg), now.amount_rupees, now.notes]).toEqual([20, 2900, 'call before delivery']);
});
