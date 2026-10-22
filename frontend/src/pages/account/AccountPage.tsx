import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api/client';
import { useChangePassword } from '../../api/hooks/admin';
import { useAuth } from '../../auth/AuthContext';
import { waitPhrase } from '../../auth/loginMessage';
import { errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { useToast } from '../../components/Toast';
import {
  MAX_PASSWORD,
  MIN_PASSWORD,
  passwordStrength,
  validatePasswordForm,
  type PasswordField,
} from './passwordModel';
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
      <PasswordForm />
    </>
  );
}

function PasswordForm() {
  const toast = useToast();
  const change = useChangePassword();
  const [form, setForm] = useState({ current: '', next: '', confirm: '' });
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<Partial<Record<PasswordField, string>>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const problems = validatePasswordForm(form);
  const strength = passwordStrength(form.next);
  const error = (k: PasswordField) => serverErrors[k] ?? (submitted ? problems[k] : undefined);
  const set = (k: PasswordField) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setServerErrors((s) => ({ ...s, [k]: undefined }));
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    if (Object.keys(problems).length > 0) return;
    change.mutate(
      { current: form.current, new: form.next },
      {
        onSuccess: () => {
          setForm({ current: '', next: '', confirm: '' });
          setSubmitted(false);
          toast.success('Password changed. Other devices are signed out.');
        },
        onError: (err) => {
          if (err instanceof ApiError && err.status === 429) {
            setFormError(
              err.retryAfter
                ? `Too many wrong attempts. Try again in ${waitPhrase(err.retryAfter)}.`
                : 'Too many wrong attempts. Try again later.',
            );
          } else if (err instanceof ApiError && err.status === 422 && /current/i.test(err.detail)) {
            setServerErrors({ current: 'Your current password is wrong' });
          } else {
            const f = err instanceof ApiError ? err.fieldErrors : undefined;
            setServerErrors({ current: f?.current, next: f?.new });
            setFormError(errorMessage(err));
          }
        },
      },
    );
  };

  return (
    <form className="card stack" onSubmit={submit} noValidate aria-label="Change password">
      <h2 className="section-title">Change password</h2>
      {formError ? (
        <div className="banner banner-danger" role="alert">
          {formError}
        </div>
      ) : null}
      <FormField label="Current password" required error={error('current')}>
        {(p) => (
          <input
            {...p}
            className="control"
            type="password"
            autoComplete="current-password"
            value={form.current}
            onChange={set('current')}
          />
        )}
      </FormField>
      <FormField
        label="New password"
        required
        hint={`${MIN_PASSWORD}-${MAX_PASSWORD} characters.${strength.label ? ` ${strength.label}.` : ''}`}
        error={error('next')}
      >
        {(p) => (
          <input
            {...p}
            className="control"
            type="password"
            autoComplete="new-password"
            value={form.next}
            onChange={set('next')}
          />
        )}
      </FormField>
      <FormField label="Repeat the new password" required error={error('confirm')}>
        {(p) => (
          <input
            {...p}
            className="control"
            type="password"
            autoComplete="new-password"
            value={form.confirm}
            onChange={set('confirm')}
          />
        )}
      </FormField>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={change.isPending}>
          {change.isPending ? 'Saving...' : 'Change password'}
        </button>
      </div>
    </form>
  );
}
