import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { ErrorState } from '../components/ErrorState';
import { Spinner } from '../components/Spinner';
import { useAuth } from './AuthContext';

/** Gate for the signed-in part of the app. Signed-out visitors go to /login and come back afterwards. */
export function RequireAuth() {
  const { user, loading, bootError, retryBootstrap, sessionLost, loggedOut } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner label="Starting" />;
  if (bootError) return <ErrorState error={bootError} onRetry={retryBootstrap} />;
  if (!user) {
    const next = location.pathname + location.search;
    const query = new URLSearchParams();
    if (sessionLost) query.set('expired', '1');
    if (next !== '/' && !loggedOut) query.set('next', next);
    const qs = query.toString();
    return <Navigate to={`/login${qs ? `?${qs}` : ''}`} replace />;
  }
  return <Outlet />;
}
