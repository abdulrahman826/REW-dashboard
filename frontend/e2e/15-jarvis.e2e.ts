import type { Page } from '@playwright/test';
import { api, customerByName, expect, loginApi, loginUi, makeOrder, recordApi, test } from './fixtures';

/** JARVIS against the real backend: right figures, asks when unsure, and writes only what was confirmed. */
const panel = (page: Page) => page.getByRole('complementary', { name: 'JARVIS' });

async function ask(page: Page, text: string) {
  const box = panel(page).getByRole('textbox', { name: 'Ask JARVIS' });
  await box.fill(text);
  await box.press('Enter');
}

test('answers from real data for both roles and changes nothing', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  const order = await makeOrder(request, 'Test Jarvis Zubair'); // 10 kg x ₹145 = ₹1,450
  await makeOrder(request, 'Test Jarvis Zubair Khan');
  const material = await api(request).post('/inventory/materials', {
    name: 'Test Jarvis Copper',
    density: 8.9,
  });
  const item = await api(request).post('/inventory/items', {
    material_id: material.id,
    thickness_mm: 4,
    length_in: 96,
    width_in: 48,
  });
  const added = await request.post('/api/inventory/adjustments', {
    data: { item_id: item.id, kind: 'plus', qty: 6, reason: 'test stock', unit_cost_rupees: 100 },
    headers: { 'Idempotency-Key': `jarvis-${Date.now()}` },
  });
  expect(added.ok(), await added.text()).toBeTruthy();
  await request.post('/api/logout');

  for (const who of ['owner', 'assistant'] as const) {
    await loginUi(page, who);
    const seen = recordApi(page);
    await page.getByRole('button', { name: 'JARVIS', exact: true }).click();

    await ask(page, 'Test Jarvis Zubair ka balance kitna hai?');
    await expect(panel(page)).toContainText('2 customers could be "test jarvis zubair". Which one?');
    await expect(panel(page)).not.toContainText('₹');
    await panel(page).getByRole('button', { name: 'Test Jarvis Zubair', exact: true }).click();
    await expect(panel(page)).toContainText('Test Jarvis Zubair owes ₹1,450.');

    await ask(page, `Order ${order.order_no} complete hua?`);
    await expect(panel(page)).toContainText(`Order #${order.order_no} for Test Jarvis Zubair`);

    await ask(page, "What are today's orders?");
    await expect(panel(page)).toContainText(/\d+ orders? (is|are) dated today\./);

    await ask(page, 'copper sheets');
    await expect(panel(page)).toContainText('6 sheets in stock (Test Jarvis Copper).');

    await ask(page, 'what was the profit today?');
    await expect(panel(page)).toContainText(
      who === 'owner' ? /Profit today is ₹[\d,.]+\./ : 'Your account is not allowed to see that.',
    );

    await ask(page, `mark order ${order.order_no} as completed`);
    await expect(panel(page)).toContainText('I can’t do that one.');

    await panel(page).getByRole('link', { name: 'Open inventory' }).click();
    await expect(page.getByRole('heading', { level: 1, name: /Inventory/ })).toBeVisible();
    await expect(panel(page)).toContainText('copper sheets'); // the conversation survived the page change

    // logging in and out are the only POSTs allowed, and neither happens while JARVIS is used
    expect(seen.seen().filter((line) => !line.startsWith('GET '))).toEqual([]);
    if (who === 'assistant') expect(await seen.forbiddenKeys()).toEqual([]);

    await page.setViewportSize({ width: 360, height: 700 });
    await expect(panel(page)).toBeInViewport();
    await panel(page).getByRole('button', { name: 'Close JARVIS' }).click();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, 'no sideways scrolling on a phone').toBeLessThanOrEqual(0);
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByRole('button', { name: 'Log out' }).click();
    await expect(page.getByRole('button', { name: 'Log in' })).toBeVisible();
    page.removeAllListeners('response');
  }
});

test('saves a payment or a stock correction only after confirm, and only once', async ({ page }) => {
  const request = page.request;
  await loginApi(request, 'owner');
  await makeOrder(request, 'Test Jarvis Payer'); // ₹1,450
  const material = await api(request).post('/inventory/materials', { name: 'Test Jarvis Tin', density: 7.3 });
  const item = await api(request).post('/inventory/items', {
    material_id: material.id,
    thickness_mm: 6,
    length_in: 96,
    width_in: 48,
  });
  const first = await request.post('/api/inventory/adjustments', {
    data: { item_id: item.id, kind: 'plus', qty: 1, reason: 'test stock', unit_cost_rupees: 100 },
    headers: { 'Idempotency-Key': `jarvis-tin-${Date.now()}` },
  });
  expect(first.ok(), await first.text()).toBeTruthy();
  await request.post('/api/logout');

  await loginUi(page, 'owner');
  const owed = async () => (await customerByName(request, 'Test Jarvis Payer')).outstanding_paise;
  await page.getByRole('button', { name: 'JARVIS', exact: true }).click();

  await ask(page, 'Test Jarvis Payer paid 500');
  await expect(panel(page)).toContainText('Record ₹500 received from Test Jarvis Payer?');
  expect(await owed()).toBe(145_000);
  await ask(page, 'confirm');
  await expect(panel(page)).toContainText('Recorded ₹500 received from Test Jarvis Payer.');
  await expect(panel(page)).toContainText('Outstanding now: ₹950');
  await ask(page, 'confirm');
  await expect(panel(page)).toContainText('There is nothing waiting to be saved.');
  expect(await owed()).toBe(95_000);

  await ask(page, 'add 4 sheets tin to stock');
  await expect(panel(page)).toContainText('Add 4 sheets to Test Jarvis Tin 6 mm 96 x 48 in?');
  await panel(page).getByRole('button', { name: 'Confirm' }).click();
  await expect(panel(page)).toContainText('On hand now: 5');

  await ask(page, 'new order for Test Jarvis Payer');
  await panel(page).getByRole('link', { name: 'Open the order form' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'New order' })).toBeVisible();
  await expect(page.getByLabel(/^Customer/)).toHaveValue('Test Jarvis Payer');
  await expect(panel(page)).toHaveCount(0); // out of the way of the form

  await page.getByRole('button', { name: 'Log out' }).click();
  await loginUi(page, 'assistant');
  await page.getByRole('button', { name: 'JARVIS', exact: true }).click();
  await ask(page, 'add 1 sheets tin to stock');
  await panel(page).getByRole('button', { name: 'Confirm' }).click();
  await expect(panel(page)).toContainText('Nothing was saved. Your account is not allowed to do that.');
});
