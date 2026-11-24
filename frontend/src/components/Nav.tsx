import { NavLink } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';

export interface NavItem {
  to: string;
  label: string;
  ownerOnly?: boolean;
}

/** Only sections that exist are listed; each later step adds its own entry (owner-only ones flagged). */
export const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Dashboard' },
  { to: '/orders', label: 'Orders' },
  { to: '/estimates', label: 'Estimates' },
  { to: '/customers', label: 'Customers' },
  { to: '/payments', label: 'Payments & Dues' },
  { to: '/inventory', label: 'Inventory' },
  { to: '/expenses', label: 'Expenses' },
  { to: '/suppliers', label: 'Suppliers', ownerOnly: true },
  { to: '/workers', label: 'Workers', ownerOnly: true },
  { to: '/drawings', label: 'Owner drawings', ownerOnly: true },
  { to: '/finance', label: 'Finance', ownerOnly: true },
  { to: '/reports', label: 'Reports', ownerOnly: true },
  { to: '/scrap', label: 'Scrap sales', ownerOnly: true },
  { to: '/settings', label: 'Settings', ownerOnly: true },
  { to: '/backups', label: 'Backups', ownerOnly: true },
  { to: '/audit', label: 'Audit log', ownerOnly: true },
  { to: '/account', label: 'Account' },
];

export function Nav({
  items = NAV_ITEMS,
  id,
  onNavigate,
}: {
  items?: NavItem[];
  id?: string;
  onNavigate?: () => void;
}) {
  const { isOwner } = useAuth();
  return (
    <nav id={id} className="nav" aria-label="Main">
      <ul>
        {items
          .filter((i) => isOwner || !i.ownerOnly)
          .map((i) => (
            <li key={i.to}>
              <NavLink
                to={i.to}
                end={i.to === '/'}
                onClick={onNavigate}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
              >
                {i.label}
              </NavLink>
            </li>
          ))}
      </ul>
    </nav>
  );
}
