import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes, useLocation } from 'react-router-dom';
import { api } from '../api/client';
import Login from '../pages/Login';
import { stubApi, renderApp, session } from '../test/utils';
import { useAuth } from './AuthContext';
import { RequireAuth } from './RequireAuth';

afterEach(() => vi.unstubAllGlobals());

function Protected() {
  const { user, logout } = useAuth();
  return (
    <div>
      <p>Hello {user?.username}</p>
      <button onClick={() => void api.get('/jobs').catch(() => undefined)}>Load</button>
      <button onClick={() => void logout()}>Bye</button>
    </div>
  );
}
function LoginSpy() {
  const { search } = useLocation();
  return (
    <>
      <p data-testid="login-search">{search}</p>
      <Login />
    </>
  );
}
const app = (
  <Routes>
    <Route path="/login" element={<LoginSpy />} />
    <Route element={<RequireAuth />}>
      <Route path="/orders" element={<Protected />} />
    </Route>
  </Routes>
);

describe('AuthProvider', () => {
  it('starts from GET /me and exposes the user', async () => {
    stubApi({ 'GET /me': { body: session('owner') } });
    renderApp(app, { route: '/orders' });
    expect(await screen.findByText('Hello owner-test')).toBeInTheDocument();
  });

  it('sends a signed-out visitor to the login page and remembers the page', async () => {
    stubApi({ 'GET /me': { status: 401, body: { detail: 'login required' } } });
    renderApp(app, { route: '/orders' });
    expect(await screen.findByTestId('login-search')).toHaveTextContent('?next=%2Forders');
    expect(screen.queryByText(/session has ended/i)).not.toBeInTheDocument();
  });

  it('on a 401 from the API clears the session and routes to /login?expired=1', async () => {
    stubApi({
      'GET /me': { body: session('assistant') },
      'GET /jobs': { status: 401, body: { detail: 'login required' } },
    });
    renderApp(app, { route: '/orders' });
    await userEvent.click(await screen.findByRole('button', { name: 'Load' }));
    const search = await screen.findByTestId('login-search');
    expect(search).toHaveTextContent('expired=1');
    expect(search).toHaveTextContent('next=%2Forders');
    expect(screen.getByText(/session has ended/i)).toBeInTheDocument();
  });

  it('logout calls the API and lands on a clean login page', async () => {
    const { calls } = stubApi({
      'GET /me': { body: session('owner') },
      'POST /logout': { body: { ok: true } },
    });
    renderApp(app, { route: '/orders' });
    await userEvent.click(await screen.findByRole('button', { name: 'Bye' }));
    expect(await screen.findByTestId('login-search')).toHaveTextContent(/^$/);
    expect(calls.map((c) => c.key)).toContain('POST /logout');
  });
});
