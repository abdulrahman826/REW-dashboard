import { lazy } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { RequireAuth } from './auth/RequireAuth';
import { Layout } from './components/Layout';
import Login from './pages/Login';
import NotFound from './pages/NotFound';

// Later steps register their routes here (and their entry in components/Nav.tsx); owner-only ones sit inside
// <RequireRole role="owner">. Nothing is registered for a section that does not exist yet.
const AccountPage = lazy(() => import('./pages/account/AccountPage'));

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route index element={<Navigate to="/account" replace />} />
          <Route path="account" element={<AccountPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
