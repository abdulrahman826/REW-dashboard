import { useQueryClient } from '@tanstack/react-query';
import { Suspense, useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { NETWORK_MESSAGE, networkStatus } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { Jarvis } from '../jarvis/JarvisPanel';
import { SessionBanner, useNow } from '../auth/SessionBanner';
import { formatRemaining } from '../lib/dates';
import { SHORTCUT_LIST, useShortcuts } from '../lib/shortcuts';
import { Badge } from './Badge';
import { ErrorBoundary } from './ErrorBoundary';
import { Modal } from './Modal';
import { Nav } from './Nav';
import { Spinner } from './Spinner';
import { useToast } from './Toast';

function NetworkBanner() {
  const down = useSyncExternalStore(networkStatus.subscribe, networkStatus.isUnreachable);
  const queryClient = useQueryClient();
  const toast = useToast();
  const wasDown = useRef(false);
  // the server answered again (a request or the background probe): reload what the screens show
  useEffect(() => {
    if (wasDown.current && !down) {
      toast.success('Connection restored');
      void queryClient.invalidateQueries();
    }
    wasDown.current = down;
  }, [down, queryClient, toast]);
  if (!down) return null;
  return (
    <div className="banner banner-danger no-print" role="alert">
      <span>{NETWORK_MESSAGE}. Trying again automatically.</span>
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

function ShortcutHelp({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Modal
      open={open}
      title="Keyboard shortcuts"
      onClose={onClose}
      footer={
        <button type="button" className="btn btn-primary" data-autofocus onClick={onClose}>
          Close
        </button>
      }
    >
      <dl className="definition-list">
        {SHORTCUT_LIST.map((s) => (
          <div key={s.keys} className="contents">
            <dt>
              <kbd>{s.keys}</kbd>
            </dt>
            <dd>{s.does}</dd>
          </div>
        ))}
      </dl>
      <p className="hint">The single-key shortcuts do not work while you are typing in a field.</p>
    </Modal>
  );
}

export function Layout() {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const navigate = useNavigate();
  const { pathname } = useLocation();
  useShortcuts({
    help: useCallback(() => setHelpOpen(true), []),
    newOrder: useCallback(() => navigate('/orders/new'), [navigate]),
    focusSearch: useCallback(
      () => document.querySelector<HTMLInputElement>('input[type="search"]')?.focus(),
      [],
    ),
  });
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
          {/* keyed: a different person logging in starts an empty conversation */}
          <Jarvis key={user?.id} />
          <button type="button" className="btn btn-quiet" onClick={() => setHelpOpen(true)}>
            Shortcuts
          </button>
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
          <ErrorBoundary key={pathname}>
            <Suspense fallback={<Spinner />}>
              <Outlet />
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>
      <ShortcutHelp open={helpOpen} onClose={() => setHelpOpen(false)} />
    </div>
  );
}
