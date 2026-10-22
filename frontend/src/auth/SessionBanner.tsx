import { useEffect, useState, type FormEvent } from 'react';
import { Modal } from '../components/Modal';
import { formatRemaining } from '../lib/dates';
import { formatDateTime } from '../lib/format';
import { useAuth } from './AuthContext';
import { loginErrorMessage } from './loginMessage';

const WARN_MS = 5 * 60_000;

export function useNow(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

/**
 * Warns 5 minutes before the session ends. At expiry a login dialog opens on top of the page: nothing under it
 * is unmounted, so a half-filled form survives; logging in again simply continues.
 */
export function SessionBanner() {
  const { expiresAt } = useAuth();
  const now = useNow(1000);
  if (!expiresAt) return null;
  const left = expiresAt.getTime() - now;
  if (left <= 0) return <ReloginModal />;
  if (left > WARN_MS) return null;
  return (
    <div className="banner banner-warn no-print" role="status">
      Your session ends in {formatRemaining(left)} (at {formatDateTime(expiresAt.toISOString())}). Finish and
      save what you are doing; you can log in again afterwards.
    </div>
  );
}

function ReloginModal() {
  const { user, login, logout } = useAuth();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!user) return null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(user.username, password);
    } catch (err) {
      setError(loginErrorMessage(err));
      setBusy(false);
    }
  };

  return (
    <Modal open title="Session ended" onClose={() => undefined} dismissible={false}>
      <form onSubmit={submit} className="stack">
        <p>
          Your session has ended. Log in again as <strong>{user.username}</strong> to carry on: what is on the
          page behind has not been lost.
        </p>
        <div className="field">
          <label htmlFor="relogin-password">Password</label>
          <input
            id="relogin-password"
            className="control"
            type="password"
            autoComplete="current-password"
            data-autofocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? 'relogin-error' : undefined}
          />
        </div>
        {error ? (
          <div id="relogin-error" className="field-error" role="alert">
            {error}
          </div>
        ) : null}
        <div className="row">
          <button type="submit" className="btn btn-primary" disabled={busy || password === ''}>
            Log in
          </button>
          <button type="button" className="btn" onClick={() => void logout()}>
            Log out instead
          </button>
        </div>
      </form>
    </Modal>
  );
}
