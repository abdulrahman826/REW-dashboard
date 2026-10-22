import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { stubApi, renderApp, session } from '../test/utils';
import Login from './Login';

afterEach(() => vi.unstubAllGlobals());

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}
const app = (
  <Routes>
    <Route path="/login" element={<Login />} />
    <Route path="*" element={<Where />} />
  </Routes>
);
const signedOut = { 'GET /me': { status: 401, body: { detail: 'login required' } } };

async function submit(user: string, password: string) {
  await userEvent.type(await screen.findByLabelText('Username'), user);
  await userEvent.type(screen.getByLabelText('Password'), password);
  await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
}

describe('Login page', () => {
  it('shows the expired-session notice for ?expired=1 only', async () => {
    stubApi(signedOut);
    const { unmount } = renderApp(app, { route: '/login?expired=1' });
    expect(await screen.findByText(/session has ended/i)).toBeInTheDocument();
    unmount();
    renderApp(app, { route: '/login' });
    await screen.findByLabelText('Username');
    expect(screen.queryByText(/session has ended/i)).not.toBeInTheDocument();
  });

  it('shows a wrong-password message and clears the password', async () => {
    stubApi({ ...signedOut, 'POST /login': { status: 401, body: { detail: 'wrong username or password' } } });
    renderApp(app, { route: '/login' });
    await submit('owner-test', 'not-the-password');
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.');
    expect(screen.getByLabelText('Password')).toHaveValue('');
  });

  it('shows the wait from Retry-After when throttled', async () => {
    stubApi({
      ...signedOut,
      'POST /login': {
        status: 429,
        body: { detail: 'too many attempts, try again later' },
        headers: { 'Retry-After': '540' },
      },
    });
    renderApp(app, { route: '/login' });
    await submit('owner-test', 'x');
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Too many failed attempts. Try again in 9 minutes.',
    );
  });

  it('reports an unreachable server', async () => {
    const { fn } = stubApi(signedOut);
    renderApp(app, { route: '/login' });
    await screen.findByLabelText('Username');
    fn.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await submit('owner-test', 'x');
    expect(await screen.findByRole('alert')).toHaveTextContent(/Cannot reach the server/);
  });

  it('logs in and goes to the requested page', async () => {
    stubApi({ ...signedOut, 'POST /login': { body: session('owner') } });
    renderApp(app, { route: '/login?next=%2Faccount' });
    await submit('owner-test', 'a-throwaway-pass');
    expect(await screen.findByTestId('where')).toHaveTextContent('/account');
  });

  it('ignores an off-site next target', async () => {
    stubApi({ ...signedOut, 'POST /login': { body: session('owner') } });
    renderApp(app, { route: '/login?next=%2F%2Fevil.example' });
    await submit('owner-test', 'a-throwaway-pass');
    expect(await screen.findByTestId('where')).toHaveTextContent('/');
  });
});
