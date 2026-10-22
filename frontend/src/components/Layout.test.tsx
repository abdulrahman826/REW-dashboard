import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../routes';
import { job, reference } from '../test/fixtures';
import { renderApp, session, stubApi } from '../test/utils';

afterEach(() => vi.unstubAllGlobals());

const api = {
  'GET /me': { body: session('owner') },
  'GET /reference': { body: reference },
  'GET /jobs': { body: { items: [job()], total: 1 } },
  'GET /jobs/prefill': {
    body: { sheet_cost_per_kg: 60, scrap_per_kg: 30, source: 'settings', from_order_no: null },
  },
};

describe('layout shortcuts and titles', () => {
  it('? opens the shortcut list and Esc closes it', async () => {
    stubApi(api);
    renderApp(<AppRoutes />, { route: '/orders' });
    await screen.findByRole('heading', { level: 1, name: 'Orders' });
    await userEvent.keyboard('?');
    expect(await screen.findByRole('dialog', { name: 'Keyboard shortcuts' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('/ focuses the search box and n opens a new order with its own page title', async () => {
    stubApi(api);
    renderApp(<AppRoutes />, { route: '/orders' });
    await screen.findByRole('heading', { level: 1, name: 'Orders' });
    expect(document.title).toBe('Orders - RINAAZ Workshop');
    await userEvent.keyboard('/');
    expect(screen.getByRole('searchbox')).toHaveFocus();
    expect(screen.getByRole('searchbox')).toHaveValue('');
    (document.activeElement as HTMLElement).blur();
    await userEvent.keyboard('n');
    expect(await screen.findByRole('heading', { level: 1, name: 'New order' })).toBeInTheDocument();
    expect(document.title).toBe('New order - RINAAZ Workshop');
  });
});
