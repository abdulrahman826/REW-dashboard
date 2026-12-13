import { expect, loginUi, test } from './fixtures';

// a made-up microphone, and a stand-in for the voice program: the real one needs the speech model
test.use({
  launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] },
  permissions: ['microphone'],
});

test('records with Speak and Stop and answers what was heard', async ({ page }) => {
  let sent = 0;
  await page.route('http://127.0.0.1:8765/**', async (route) => {
    const cors = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Content-Type' };
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    if (route.request().url().endsWith('/health'))
      return route.fulfill({ json: { ok: true }, headers: cors });
    sent = route.request().postDataBuffer()?.length ?? 0;
    return route.fulfill({ json: { text: 'Who owes us money?' }, headers: cors });
  });
  await loginUi(page, 'owner');
  await page.getByRole('button', { name: 'JARVIS', exact: true }).click();
  const panel = page.getByRole('complementary', { name: 'JARVIS' });
  await panel.getByRole('button', { name: 'Speak' }).click();
  await page.waitForTimeout(700);
  await panel.getByRole('button', { name: 'Stop' }).click();
  await expect(panel).toContainText('You: Who owes us money?');
  await expect(panel).toContainText(/owes?/i);
  await expect(panel.locator('.jarvis-reply')).toHaveCount(1);
  expect(sent).toBeGreaterThan(0); // real audio left the browser
});
