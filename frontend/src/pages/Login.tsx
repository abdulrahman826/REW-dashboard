import { useDocumentTitle } from '../lib/useDocumentTitle';
import { useState, type FormEvent } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { loginErrorMessage } from '../auth/loginMessage';
import { Spinner } from '../components/Spinner';

/** Only same-site paths are accepted as a post-login destination. */
function safeNext(raw: string | null): string {
  return raw && raw.startsWith('/') && !raw.startsWith('//') && !raw.startsWith('/login') ? raw : '/';
}

export default function Login() {
  useDocumentTitle('Log in');
  const { user, loading, login } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const next = safeNext(params.get('next'));

  if (loading) return <Spinner label="Starting" />;
  if (user) return <Navigate to={next} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(next, { replace: true });
    } catch (err) {
      setError(loginErrorMessage(err));
      setPassword('');
      setBusy(false);
    }
  };

  return (
    <main className="login-page">
      <form className="login-card stack" onSubmit={submit} aria-labelledby="login-title">
        <h1 id="login-title">RINAAZ Workshop</h1>
        {params.get('expired') === '1' ? (
          <div className="banner banner-warn" role="status">
            Your session has ended. Please log in again.
          </div>
        ) : null}
        <div className="field">
          <label htmlFor="login-username">Username</label>
          <input
            id="login-username"
            className="control"
            autoComplete="username"
            autoCapitalize="none"
            autoFocus
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="login-password">Password</label>
          <input
            id="login-password"
            className="control"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? 'login-error' : undefined}
          />
        </div>
        {error ? (
          <div id="login-error" className="field-error" role="alert">
            {error}
          </div>
        ) : null}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? 'Logging in…' : 'Log in'}
        </button>
      </form>
    </main>
  );
}
