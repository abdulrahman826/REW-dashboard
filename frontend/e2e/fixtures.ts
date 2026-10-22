import { expect, test as base, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { ASSISTANT, OWNER, readState, startServer, stopPid, writeState } from './harness/state';

export { expect };

/** The harness picks the port at run time, so the base URL comes from its state file rather than the config. */
export const test = base.extend({
  // eslint-disable-next-line no-empty-pattern
  baseURL: async ({}, provide) => {
    await provide(readState().baseURL);
  },
});

export type Who = 'owner' | 'assistant';

export function credentials(who: Who): { username: string; password: string } {
  const s = readState();
  return who === 'owner'
    ? { username: OWNER, password: s.ownerPassword }
    : { username: ASSISTANT, password: s.assistantPassword };
}

/** Signs in through the API (cookie lands in the browser context) when a test is not about the login screen. */
export async function loginApi(request: APIRequestContext, who: Who): Promise<void> {
  const res = await request.post('/api/login', { data: credentials(who) });
  expect(res.ok(), `login as ${who}`).toBeTruthy();
}

export async function loginUi(page: Page, who: Who): Promise<void> {
  const { username, password } = credentials(who);
  await page.goto('/login');
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Log in' }).click();
  await expect(page.getByRole('link', { name: 'Dashboard' })).toBeVisible();
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any;

/** JSON helpers over the browser context's own session. */
export function api(request: APIRequestContext) {
  const call = async (method: 'get' | 'post' | 'put' | 'patch', path: string, data?: unknown, status?: number) => {
    const res = await request[method](`/api${path}`, data === undefined ? {} : { data });
    if (status !== undefined) expect(res.status(), `${method} ${path}`).toBe(status);
    else expect(res.ok(), `${method} ${path}: ${await res.text()}`).toBeTruthy();
    return (await res.json().catch(() => null)) as Json;
  };
  return {
    get: (path: string) => call('get', path),
    post: (path: string, data?: unknown, status?: number) => call('post', path, data, status),
    put: (path: string, data?: unknown) => call('put', path, data),
    patch: (path: string, data?: unknown) => call('patch', path, data),
  };
}

/** A cut order through the API (setup only; the flows under test go through the UI). */
export function makeOrder(
  request: APIRequestContext,
  customer: string,
  extra: Record<string, unknown> = {},
): Promise<Json> {
  return api(request).post('/jobs', {
    customer_name: customer,
    width_in: 12,
    height_in: 48,
    thickness_mm: 2,
    pieces: 2,
    weight_kg: 10,
    price_per_kg: 145,
    sheet_cost_per_kg: 70,
    scrap_per_kg: 33,
    density: 7.9,
    ...extra,
  });
}

export async function customerByName(request: APIRequestContext, name: string): Promise<Json> {
  const list = await api(request).get(`/customers?q=${encodeURIComponent(name)}&limit=100`);
  const found = (list.items as Json[]).find((c) => c.name === name);
  expect(found, `customer ${name}`).toBeTruthy();
  return api(request).get(`/customers/${found.id}`);
}

/** The value next to a label in a `<dl>` (calculation panels, order and customer details). */
export function figure(scope: Locator, label: string): Locator {
  const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return scope.locator('dt', { hasText: new RegExp(`^${escaped}$`) }).locator('xpath=following-sibling::dd[1]');
}

/** Stops the backend by its recorded PID. */
export function stopBackend(): void {
  const s = readState();
  stopPid(s.pid);
  s.pid = 0;
  writeState(s);
}

/** Starts it again with the same database and settings (the data survives a restart). */
export async function startBackend(): Promise<void> {
  const s = readState();
  s.pid = await startServer(s);
  writeState(s);
}

const FORBIDDEN =
  /profit|margin|sheet_cost|scrap_per_kg|scrap_value|est_scrap|rates_source|material_cost|excel_profit/i;

/** Records every /api response of a page; `forbiddenKeys()` lists any owner-only key that appeared in one. */
export function recordApi(page: Page) {
  const pending: Promise<void>[] = [];
  const seen: string[] = [];
  const bad = new Set<string>();
  const walk = (value: unknown, url: string) => {
    if (Array.isArray(value)) value.forEach((v) => walk(v, url));
    else if (value && typeof value === 'object') {
      for (const [k, v] of Object.entries(value)) {
        if (FORBIDDEN.test(k)) bad.add(`${k} in ${url}`);
        walk(v, url);
      }
    }
  };
  page.on('response', (res) => {
    const url = res.url();
    if (!url.includes('/api/')) return;
    seen.push(`${res.request().method()} ${new URL(url).pathname}`);
    pending.push(
      res
        .json()
        .then((body: unknown) => walk(body, url))
        .catch(() => undefined),
    );
  });
  return {
    async forbiddenKeys(): Promise<string[]> {
      await Promise.all(pending);
      return [...bad];
    },
    seen: () => seen,
  };
}
