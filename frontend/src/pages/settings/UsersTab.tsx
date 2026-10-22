import { useState, type FormEvent } from 'react';
import { ApiError } from '../../api/client';
import { useCreateUser, usePatchUser, useUsers } from '../../api/hooks/admin';
import type { UserOut } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Badge } from '../../components/Badge';
import { ConfirmDialog } from '../../components/ConfirmDialog';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { FormField } from '../../components/FormField';
import { Modal } from '../../components/Modal';
import { Table, type Column } from '../../components/Table';
import { useToast } from '../../components/Toast';
import { formatDateTime } from '../../lib/format';
import { MAX_PASSWORD, MIN_PASSWORD, passwordProblem, passwordStrength } from '../account/passwordModel';
import { validateNewUser } from './settingsModel';

export function UsersTab() {
  const toast = useToast();
  const { user: me } = useAuth();
  const users = useUsers();
  const patch = usePatchUser();
  const [ruleMessage, setRuleMessage] = useState<string | null>(null);
  const [resetting, setResetting] = useState<UserOut | null>(null);
  const [deactivating, setDeactivating] = useState<UserOut | null>(null);

  const activate = (u: UserOut, active: boolean, done?: () => void) => {
    setRuleMessage(null);
    patch.mutate(
      { id: u.id, active },
      {
        onSuccess: () => toast.success(`${u.username} ${active ? 'activated' : 'deactivated'}`),
        // the API's safety rules (cannot deactivate yourself / the last owner) are shown as they come
        onError: (err) => setRuleMessage(errorMessage(err)),
        onSettled: done,
      },
    );
  };

  const columns: Column<UserOut>[] = [
    {
      key: 'username',
      header: 'Username',
      render: (u) => (
        <span className="cell-wide">
          {u.username}
          {me?.username === u.username ? <span className="muted"> (you)</span> : null}
        </span>
      ),
    },
    {
      key: 'role',
      header: 'Role',
      render: (u) => <Badge tone={u.role === 'owner' ? 'info' : 'neutral'}>{u.role.toUpperCase()}</Badge>,
    },
    {
      key: 'status',
      header: 'Status',
      render: (u) => (u.active ? <Badge tone="ok">ACTIVE</Badge> : <Badge tone="danger">INACTIVE</Badge>),
    },
    {
      key: 'created',
      header: 'Created',
      render: (u) => <span className="nowrap">{formatDateTime(u.created_at)}</span>,
    },
    {
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      render: (u) => (
        <span className="row-actions">
          <button
            type="button"
            className="btn"
            aria-label={`Reset password for ${u.username}`}
            onClick={() => setResetting(u)}
          >
            Reset password
          </button>
          {u.active ? (
            <button
              type="button"
              className="btn"
              aria-label={`Deactivate ${u.username}`}
              onClick={() => {
                setRuleMessage(null);
                setDeactivating(u);
              }}
            >
              Deactivate
            </button>
          ) : (
            <button
              type="button"
              className="btn"
              aria-label={`Activate ${u.username}`}
              disabled={patch.isPending}
              onClick={() => activate(u, true)}
            >
              Activate
            </button>
          )}
        </span>
      ),
    },
  ];

  return (
    <div className="stack">
      <section className="card stack" aria-label="Users">
        <h2 className="section-title">Users</h2>
        <p className="muted">
          Resetting a password or deactivating a user signs them out everywhere. You cannot deactivate
          yourself or the last active owner.
        </p>
        {ruleMessage ? (
          <div className="banner banner-danger" role="alert">
            {ruleMessage}
          </div>
        ) : null}
        {users.isError && !users.data ? (
          <ErrorState
            error={users.error}
            title="Could not load the users"
            onRetry={() => void users.refetch()}
          />
        ) : (
          <Table
            caption="Users"
            columns={columns}
            rows={users.data ?? []}
            rowKey={(u) => u.id}
            loading={users.isPending}
          />
        )}
      </section>
      <AddAssistant />
      <ResetDialog
        user={resetting}
        onClose={() => setResetting(null)}
        onSave={(password) => {
          if (!resetting) return;
          patch.mutate(
            { id: resetting.id, password },
            {
              onSuccess: () => {
                toast.success(`Password reset for ${resetting.username}; they are signed out`);
                setResetting(null);
              },
              onError: (err) => toast.error(errorMessage(err)),
            },
          );
        }}
        busy={patch.isPending}
      />
      <ConfirmDialog
        open={deactivating !== null}
        title="Deactivate user"
        confirmLabel="Deactivate"
        danger
        busy={patch.isPending}
        onCancel={() => setDeactivating(null)}
        onConfirm={() => deactivating && activate(deactivating, false, () => setDeactivating(null))}
      >
        Deactivate {deactivating?.username}? They are signed out and cannot log in until you activate them
        again.
      </ConfirmDialog>
    </div>
  );
}

function AddAssistant() {
  const toast = useToast();
  const create = useCreateUser();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [serverErrors, setServerErrors] = useState<{ username?: string; password?: string }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const problems = validateNewUser({ username, password });
  const strength = passwordStrength(password);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    setFormError(null);
    setServerErrors({});
    if (Object.keys(problems).length > 0) return;
    create.mutate(
      { username: username.trim(), password, role: 'assistant' },
      {
        onSuccess: (u) => {
          toast.success(`Assistant ${u.username} added`);
          setUsername('');
          setPassword('');
          setSubmitted(false);
        },
        onError: (err) => {
          const f = err instanceof ApiError ? err.fieldErrors : undefined;
          setServerErrors({ username: f?.username, password: f?.password });
          setFormError(errorMessage(err));
        },
      },
    );
  };

  return (
    <form className="card stack" onSubmit={submit} noValidate aria-label="Add assistant">
      <h2 className="section-title">Add an assistant</h2>
      {formError ? (
        <div className="banner banner-danger" role="alert">
          {formError}
        </div>
      ) : null}
      <div className="filter-grid">
        <FormField
          label="Username"
          required
          error={serverErrors.username ?? (submitted ? problems.username : undefined)}
        >
          {(p) => (
            <input
              {...p}
              className="control"
              value={username}
              autoComplete="off"
              onChange={(e) => setUsername(e.target.value)}
            />
          )}
        </FormField>
        <FormField
          label="Temporary password"
          required
          hint={`${MIN_PASSWORD}-${MAX_PASSWORD} characters.${strength.label ? ` ${strength.label}.` : ''}`}
          error={serverErrors.password ?? (submitted ? problems.password : undefined)}
        >
          {(p) => (
            <input
              {...p}
              className="control"
              type="password"
              value={password}
              autoComplete="new-password"
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </FormField>
      </div>
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={create.isPending}>
          {create.isPending ? 'Adding...' : 'Add assistant'}
        </button>
      </div>
    </form>
  );
}

function ResetDialog({
  user,
  busy,
  onClose,
  onSave,
}: {
  user: UserOut | null;
  busy: boolean;
  onClose: () => void;
  onSave: (password: string) => void;
}) {
  return user ? <ResetBody user={user} busy={busy} onClose={onClose} onSave={onSave} /> : null;
}

function ResetBody({
  user,
  busy,
  onClose,
  onSave,
}: {
  user: UserOut;
  busy: boolean;
  onClose: () => void;
  onSave: (password: string) => void;
}) {
  const [password, setPassword] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const problem = passwordProblem(password);
  const strength = passwordStrength(password);
  return (
    <Modal
      open
      title={`Reset password for ${user.username}`}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" form="reset-password-form" className="btn btn-primary" disabled={busy}>
            {busy ? 'Saving...' : 'Reset password'}
          </button>
        </>
      }
    >
      <form
        id="reset-password-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setSubmitted(true);
          if (!problem) onSave(password);
        }}
      >
        <FormField
          label="New password"
          required
          hint={`${MIN_PASSWORD}-${MAX_PASSWORD} characters.${strength.label ? ` ${strength.label}.` : ''} Their current sessions end.`}
          error={submitted ? problem : undefined}
        >
          {(p) => (
            <input
              {...p}
              className="control"
              type="password"
              value={password}
              autoComplete="new-password"
              onChange={(e) => setPassword(e.target.value)}
            />
          )}
        </FormField>
      </form>
    </Modal>
  );
}
