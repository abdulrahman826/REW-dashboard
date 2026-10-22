import { useQueryClient } from '@tanstack/react-query';
import { Suspense, useState, useSyncExternalStore } from 'react';
import { Link, Outlet } from 'react-router-dom';
import { NETWORK_MESSAGE, networkStatus } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { SessionBanner, useNow } from '../auth/SessionBanner';
import { formatRemaining } from '../lib/dates';
import { Badge } from './Badge';
import { Nav } from './Nav';
import { Spinner } from './Spinner';

function NetworkBanner() {
  const down = useSyncExternalStore(networkStatus.subscribe, networkStatus.isUnreachable);
  const queryClient = useQueryClient();
  if (!down) return null;
  return (
    <div className="banner banner-danger no-print" role="alert">
      <span>{NETWORK_MESSAGE}.</span>
      <button type="button" className="btn" onClick={() => void queryClient.invalidateQueries()}>
        Try again
      </button>
    </div>
  );
}

function SessionClock() {
  const { expiresAt } = useAuth();
  const now = useNow(30_000);
  if (!expiresAt) return null;
  return (
    <span className="muted session-time">Session: {formatRemaining(expiresAt.getTime() - now)} left</span>
  );
}

export function Layout() {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar no-print">
        <button
          type="button"
          className="btn menu-btn"
          aria-expanded={menuOpen}
          aria-controls="site-nav"
          onClick={() => setMenuOpen((o) => !o)}
        >
          Menu
        </button>
        <span className="brand">RINAAZ</span>
        <div className="topbar-user">
          <span className="user-name">{user?.username}</span>
          {user ? (
            <Badge tone={user.role === 'owner' ? 'info' : 'neutral'}>
              {user.role === 'owner' ? 'OWNER' : 'ASSISTANT'}
            </Badge>
          ) : null}
          <SessionClock />
          <Link to="/account">Account</Link>
          <button type="button" className="btn" onClick={() => void logout()}>
            Log out
          </button>
        </div>
      </header>
      <NetworkBanner />
      <SessionBanner />
      <div className="shell-body">
        <div className={`nav-wrap no-print${menuOpen ? ' open' : ''}`}>
          <Nav id="site-nav" onNavigate={() => setMenuOpen(false)} />
        </div>
        <main id="main" className="content" tabIndex={-1}>
          <Suspense fallback={<Spinner />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}
