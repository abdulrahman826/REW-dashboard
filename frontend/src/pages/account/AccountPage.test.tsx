import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { renderApp, session, stubApi } from '../../test/utils';
import AccountPage from './AccountPage';
import { passwordStrength, validatePasswordForm } from './passwordModel';

afterEach(() => vi.unstubAllGlobals());

const owner = { 'GET /me': { body: session('owner') } };
function page() {
  return renderApp(
    <Routes>
      <Route path="/account" element={<AccountPage />} />
    </Routes>,
    { route: '/account' },
  );
}
async function fill(
  user: ReturnType<typeof userEvent.setup>,
  current: string,
  next: string,
  confirm: string,
) {
  await user.type(await screen.findByLabelText(/Current password/), current);
  await user.type(screen.getByLabelText(/^New password/), next);
  await user.type(screen.getByLabelText(/Repeat the new password/), confirm);
  await user.click(screen.getByRole('button', { name: 'Change password' }));
}

describe('password rules', () => {
  it('checks length, difference and confirmation', () => {
    expect(validatePasswordForm({ current: '', next: 'short', confirm: 'other' })).toEqual({
      current: 'Enter your current password',
      next: 'Use at least 8 characters',
      confirm: 'The two new passwords do not match',
    });
    expect(
      validatePasswordForm({ current: 'same-password', next: 'same-password', confirm: 'same-password' })
        .next,
    ).toBe('Choose a password different from the current one');
    expect(
      validatePasswordForm({ current: 'old-password', next: 'x'.repeat(129), confirm: 'x'.repeat(129) }).next,
    ).toBe('Use at most 128 characters');
    expect(passwordStrength('abc').label).toBe('Too short');
    expect(passwordStrength('Longer-pass-1234').label).toBe('Strong');
  });
});

describe('Change password form', () => {
  it('shows validation messages and sends nothing', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi(owner);
    page();
    await fill(user, 'old-password', 'short', 'different');
    expect(await screen.findByText('Use at least 8 characters')).toBeInTheDocument();
    expect(screen.getByText('The two new passwords do not match')).toBeInTheDocument();
    expect(calls.some((c) => c.key === 'POST /me/password')).toBe(false);
  });

  it('sends current and new once, then clears the form', async () => {
    const user = userEvent.setup();
    const { calls } = stubApi({ ...owner, 'POST /me/password': { body: { ok: true } } });
    page();
    await fill(user, 'old-password', 'brand-new-pass', 'brand-new-pass');
    await waitFor(() =>
      expect(
        calls.filter((c) => c.key === 'POST /me/password').map((c) => JSON.parse(String(c.init?.body))),
      ).toEqual([{ current: 'old-password', new: 'brand-new-pass' }]),
    );
    expect(await screen.findByText(/Password changed/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Current password/)).toHaveValue('');
  });

  it('marks the current-password field when the API says it is wrong', async () => {
    const user = userEvent.setup();
    stubApi({
      ...owner,
      'POST /me/password': { status: 422, body: { detail: 'current password is wrong' } },
    });
    page();
    await fill(user, 'old-password', 'brand-new-pass', 'brand-new-pass');
    expect(await screen.findByText('Your current password is wrong')).toBeInTheDocument();
    expect(screen.getByLabelText(/Current password/)).toHaveAttribute('aria-invalid', 'true');
  });

  it('tells the person how long to wait after too many wrong attempts (429)', async () => {
    const user = userEvent.setup();
    stubApi({
      ...owner,
      'POST /me/password': {
        status: 429,
        body: { detail: 'too many attempts' },
        headers: { 'Retry-After': '240' },
      },
    });
    page();
    await fill(user, 'old-password', 'brand-new-pass', 'brand-new-pass');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Too many wrong attempts. Try again in 4 minutes.',
    );
  });
});
