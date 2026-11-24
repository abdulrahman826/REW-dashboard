import { screen } from '@testing-library/react';
import { dashboardAssistant, dashboardOwner, reference, reportDaily } from './test/fixtures';
import { renderApp, session, stubApi } from './test/utils';
import { AppRoutes } from './routes';

afterEach(() => vi.unstubAllGlobals());

const api = (role: 'owner' | 'assistant') => ({
  'GET /me': { body: session(role) },
  'GET /reference': { body: reference },
  'GET /dashboard': { body: role === 'owner' ? dashboardOwner() : dashboardAssistant() },
  'GET /reports/daily': { body: reportDaily() },
  'GET /scrap-sales': { body: { items: [], total: 0, total_weight_kg: 0, total_amount_paise: 0 } },
  'GET /reports/summary': { body: reportDaily().summary },
});

describe('landing page and owner-only routes', () => {
  it('the root path is the dashboard for both roles', async () => {
    stubApi(api('owner'));
    renderApp(<AppRoutes />, { route: '/' });
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument();
    expect(await screen.findByRole('region', { name: 'Profit this month' })).toBeInTheDocument();
  });

  it('owner navigation lists Dashboard, Reports and Scrap sales; the Dashboard link is current only on /', async () => {
    stubApi(api('owner'));
    renderApp(<AppRoutes />, { route: '/' });
    const nav = await screen.findByRole('navigation', { name: 'Main' });
    expect(await screen.findByRole('link', { name: 'Reports' })).toHaveAttribute('href', '/reports');
    expect(screen.getByRole('link', { name: 'Scrap sales' })).toHaveAttribute('href', '/scrap');
    expect(nav.querySelectorAll('a.active')).toHaveLength(1);
    expect(screen.getByRole('link', { name: 'Dashboard' })).toHaveClass('active');
  });

  it('the assistant sees the restricted dashboard and no Reports or Scrap in the navigation', async () => {
    stubApi(api('assistant'));
    renderApp(<AppRoutes />, { route: '/' });
    expect(await screen.findByRole('region', { name: 'Billed today' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Orders' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Reports' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Scrap/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Profit this month' })).not.toBeInTheDocument();
  });

  it.each([
    '/reports',
    '/scrap',
    '/settings',
    '/backups',
    '/audit',
    '/suppliers',
    '/suppliers/1',
    '/workers',
    '/workers/1',
    '/salary/1',
    '/drawings',
    '/finance',
    '/print/report?start=2026-10-01&end=2026-11-01&granularity=day',
  ])('a direct URL to %s shows "Owner only" to the assistant and asks the API for nothing', async (route) => {
    const { calls } = stubApi(api('assistant'));
    renderApp(<AppRoutes />, { route });
    expect(await screen.findByRole('heading', { name: 'Owner only' })).toBeInTheDocument();
    expect(calls.map((c) => c.key)).toEqual(['GET /me']);
  });

  it('the owner reaches Reports and Scrap sales', async () => {
    stubApi(api('owner'));
    const { unmount } = renderApp(<AppRoutes />, { route: '/reports' });
    expect(await screen.findByRole('heading', { level: 1, name: 'Reports' })).toBeInTheDocument();
    unmount();
    renderApp(<AppRoutes />, { route: '/scrap' });
    expect(await screen.findByRole('heading', { level: 1, name: 'Scrap sales' })).toBeInTheDocument();
  });

  it('Settings, Backups and Audit log are in the owner navigation only; Account is for everyone', async () => {
    stubApi(api('owner'));
    const { unmount } = renderApp(<AppRoutes />, { route: '/' });
    for (const [name, href] of [
      ['Settings', '/settings'],
      ['Backups', '/backups'],
      ['Audit log', '/audit'],
    ]) {
      expect(await screen.findByRole('link', { name })).toHaveAttribute('href', href);
    }
    unmount();
    stubApi(api('assistant'));
    renderApp(<AppRoutes />, { route: '/' });
    expect((await screen.findAllByRole('link', { name: 'Account' })).length).toBeGreaterThan(0);
    for (const name of ['Settings', 'Backups', 'Audit log']) {
      expect(screen.queryByRole('link', { name })).not.toBeInTheDocument();
    }
  });
});
