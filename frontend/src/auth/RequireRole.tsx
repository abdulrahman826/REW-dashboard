import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { Role } from '../api/types';
import { PageHeader } from '../components/PageHeader';
import { useAuth } from './AuthContext';

/** Renders its children for `role` only; anyone else sees a visible "owner only" page (the API enforces it too). */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { user } = useAuth();
  if (!user) return null; // RequireAuth sends signed-out visitors to the login page
  if (user.role !== role) {
    return (
      <>
        <PageHeader title="Owner only" />
        <div className="state-box" role="alert">
          <p>This section is only available to the owner account.</p>
          <Link className="btn" to="/account">
            Back to Account
          </Link>
        </div>
      </>
    );
  }
  return <>{children}</>;
}
