import { useAuth } from '../../auth/AuthContext';
import { useNow } from '../../auth/SessionBanner';
import { Badge } from '../../components/Badge';
import { PageHeader } from '../../components/PageHeader';
import { formatRemaining } from '../../lib/dates';
import { formatDateTime } from '../../lib/format';

export default function AccountPage() {
  const { user, expiresAt, logout } = useAuth();
  const now = useNow(30_000);
  if (!user) return null;
  return (
    <>
      <PageHeader title="Account" />
      <section className="card" aria-label="Signed-in user">
        <dl className="details">
          <dt>Signed in as</dt>
          <dd>{user.username}</dd>
          <dt>Role</dt>
          <dd>
            <Badge tone={user.role === 'owner' ? 'info' : 'neutral'}>
              {user.role === 'owner' ? 'OWNER' : 'ASSISTANT'}
            </Badge>
          </dd>
          {expiresAt ? (
            <>
              <dt>Session ends</dt>
              <dd>
                {formatDateTime(expiresAt.toISOString())}{' '}
                <span className="muted nowrap">({formatRemaining(expiresAt.getTime() - now)} left)</span>
              </dd>
            </>
          ) : null}
        </dl>
        <button type="button" className="btn" onClick={() => void logout()}>
          Log out
        </button>
      </section>
    </>
  );
}
