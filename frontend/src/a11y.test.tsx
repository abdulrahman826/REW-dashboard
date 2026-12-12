import { cleanup, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axe from 'axe-core';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from './routes';
import {
  auditItem,
  backupItem,
  customerDetail,
  customerItem,
  dashboardAssistant,
  dashboardOwner,
  dueItem,
  estimate,
  job,
  jobDetail,
  payment,
  reference,
  reportDaily,
  scrapSale,
  seriesRow,
  settings,
  userOut,
} from './test/fixtures';
import { renderApp, session } from './test/utils';

beforeAll(() => {
  // axe probes canvas support; jsdom has none and would log "not implemented"
  HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const list = <T,>(items: T[]) => ({ items, total: items.length });
/** Answers every GET the screens make with realistic fixture data (any id). */
function body(path: string, owner: boolean): unknown {
  const rules: [RegExp, unknown][] = [
    [/^\/me$/, session(owner ? 'owner' : 'assistant')],
    [/^\/reference$/, reference],
    [/^\/dashboard$/, owner ? dashboardOwner() : dashboardAssistant()],
    [
      /^\/jobs\/prefill$/,
      { sheet_cost_per_kg: 60, scrap_per_kg: 30, source: 'settings', from_order_no: null },
    ],
    [/^\/jobs\/\d+\/history$/, list([auditItem()])],
    [/^\/jobs\/\d+$/, jobDetail()],
    [/^\/jobs$/, list([job()])],
    [/^\/customers\/\d+$/, customerDetail()],
    [/^\/customers$/, list([customerItem()])],
    [/^\/estimates\/\d+$/, estimate()],
    [/^\/estimates$/, list([estimate()])],
    [/^\/payments$/, list([payment()])],
    [/^\/dues$/, { ...list([dueItem()]), total_outstanding_paise: 1000, total_credit_paise: 0 }],
    [/^\/reports\/series$/, [seriesRow()]],
    [/^\/reports\/daily$/, reportDaily()],
    [/^\/reports\/summary$/, reportDaily().summary],
    [/^\/scrap-sales$/, { ...list([scrapSale()]), total_weight_kg: 1, total_amount_paise: 100 }],
    [/^\/settings$/, settings()],
    [/^\/users$/, [userOut()]],
    [/^\/audit$/, list([auditItem()])],
    [/^\/backups$/, [backupItem()]],
  ];
  const hit = rules.find(([re]) => re.test(path));
  return hit ? hit[1] : undefined;
}
function stubEverything(owner: boolean) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, '').split('?')[0] ?? '';
      const data = (init?.method ?? 'GET') === 'GET' ? body(path, owner) : undefined;
      return data === undefined
        ? new Response(JSON.stringify({ detail: 'not stubbed' }), { status: 404 })
        : new Response(JSON.stringify(data), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
    }),
  );
}

const OWNER_ROUTES = [
  '/',
  '/orders',
  '/orders/new',
  '/orders/1',
  '/orders/1/edit',
  '/estimates',
  '/estimates/new',
  '/estimates/1',
  '/customers',
  '/customers/1',
  '/payments',
  '/reports',
  '/scrap',
  '/settings',
  '/backups',
  '/audit',
  '/account',
  '/no-such-page',
  '/print/quote/1',
  '/print/statement/1',
  '/print/report?start=2026-10-01&end=2026-11-01&granularity=day',
];

// jsdom has no layout engine, so colour contrast is checked numerically in styles/contrast.test.ts instead.
async function violations(): Promise<string[]> {
  const result = await axe.run(document.body, {
    rules: { 'color-contrast': { enabled: false } },
    resultTypes: ['violations'],
  });
  return result.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(' ')).join(' | ')}`);
}

describe('axe: no serious or critical violations', () => {
  it('the checker itself catches an unlabelled field (so a pass means something)', async () => {
    document.body.innerHTML = '<main><input type="text" /></main>';
    expect((await violations()).join()).toContain('label');
    document.body.innerHTML = '';
  });

  it.each(OWNER_ROUTES)('owner %s', async (route) => {
    stubEverything(true);
    renderApp(<AppRoutes />, { route });
    await screen.findByRole('heading', { level: 1 });
    await waitFor(() => expect(document.querySelector('.spinner, .skeleton')).toBeNull(), { timeout: 4000 });
    expect(await violations()).toEqual([]);
  });

  it.each(['/', '/orders/new', '/estimates/new', '/payments'])('assistant %s', async (route) => {
    stubEverything(false);
    renderApp(<AppRoutes />, { route });
    await screen.findByRole('heading', { level: 1 });
    await waitFor(() => expect(document.querySelector('.spinner, .skeleton')).toBeNull(), { timeout: 4000 });
    expect(await violations()).toEqual([]);
  });

  it('the login page', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ detail: 'login required' }), { status: 401 })),
    );
    renderApp(<AppRoutes />, { route: '/login' });
    await screen.findByRole('heading', { level: 1 });
    expect(await violations()).toEqual([]);
  });

  it('the JARVIS panel with a customer question open', async () => {
    stubEverything(true);
    renderApp(<AppRoutes />, { route: '/orders' });
    await userEvent.click(await screen.findByRole('button', { name: 'JARVIS' }));
    await userEvent.type(screen.getByRole('textbox', { name: 'Ask JARVIS' }), 'test balance{Enter}');
    await screen.findByText(/^Did you mean /);
    await waitFor(() => expect(document.querySelector('.spinner, .skeleton')).toBeNull(), { timeout: 4000 });
    expect(await violations()).toEqual([]);
  });
});
