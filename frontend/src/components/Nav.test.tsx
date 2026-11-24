import { screen } from '@testing-library/react';
import { stubApi, renderApp, session } from '../test/utils';
import type { ReactNode } from 'react';
import { useAuth } from '../auth/AuthContext';
import { Nav, NAV_ITEMS, type NavItem } from './Nav';

/** renders children once the session has been read, so role-based output is final */
function Ready({ children }: { children: ReactNode }) {
  return useAuth().loading ? null : <>{children}</>;
}

afterEach(() => vi.unstubAllGlobals());

const items: NavItem[] = [
  { to: '/orders', label: 'Orders' },
  { to: '/reports', label: 'Reports', ownerOnly: true },
];

describe('Nav', () => {
  it('lists owner-only entries for the owner', async () => {
    stubApi({ 'GET /me': { body: session('owner') } });
    renderApp(
      <Ready>
        <Nav items={items} />
      </Ready>,
    );
    expect(await screen.findByRole('link', { name: 'Reports' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Orders' })).toBeInTheDocument();
  });

  it('hides owner-only entries from an assistant', async () => {
    stubApi({ 'GET /me': { body: session('assistant') } });
    renderApp(
      <Ready>
        <Nav items={items} />
      </Ready>,
    );
    expect(await screen.findByRole('link', { name: 'Orders' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Reports' })).not.toBeInTheDocument();
  });

  it('Customers and Payments & Dues are open to both roles', () => {
    for (const to of ['/customers', '/payments']) {
      expect(NAV_ITEMS.find((i) => i.to === to)?.ownerOnly).toBeFalsy();
    }
    expect(NAV_ITEMS.find((i) => i.to === '/payments')?.label).toBe('Payments & Dues');
  });

  it('only lists sections that are built', () => {
    expect(NAV_ITEMS.map((i) => i.to)).toEqual([
      '/',
      '/orders',
      '/estimates',
      '/customers',
      '/payments',
      '/inventory',
      '/expenses',
      '/suppliers',
      '/workers',
      '/drawings',
      '/finance',
      '/reports',
      '/scrap',
      '/settings',
      '/backups',
      '/audit',
      '/account',
    ]);
  });

  it('a worker sees Expenses (entry) but never Suppliers, Workers or Owner drawings', () => {
    const owner = (to: string) => NAV_ITEMS.find((i) => i.to === to)?.ownerOnly;
    expect(owner('/expenses')).toBeFalsy();
    for (const to of ['/suppliers', '/workers', '/drawings']) expect(owner(to)).toBe(true);
  });

  it('Reports and Scrap sales are owner only, the Dashboard is open to both', () => {
    const owner = (to: string) => NAV_ITEMS.find((i) => i.to === to)?.ownerOnly;
    expect(owner('/reports')).toBe(true);
    expect(owner('/scrap')).toBe(true);
    for (const to of ['/settings', '/backups', '/audit']) expect(owner(to)).toBe(true);
    expect(owner('/account')).toBeFalsy();
    expect(owner('/')).toBeFalsy();
  });
});
