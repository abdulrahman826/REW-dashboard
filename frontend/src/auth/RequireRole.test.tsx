import { screen } from '@testing-library/react';
import { stubApi, renderApp, session } from '../test/utils';
import { useAuth } from './AuthContext';
import { RequireRole } from './RequireRole';

afterEach(() => vi.unstubAllGlobals());

function Wait({ children }: { children: React.ReactNode }) {
  return useAuth().loading ? <p>loading</p> : <>{children}</>;
}
const page = (
  <Wait>
    <RequireRole role="owner">
      <p>Secret numbers</p>
    </RequireRole>
  </Wait>
);

describe('RequireRole', () => {
  it('shows the owner-only content to the owner', async () => {
    stubApi({ 'GET /me': { body: session('owner') } });
    renderApp(page);
    expect(await screen.findByText('Secret numbers')).toBeInTheDocument();
  });

  it('shows a visible owner-only page to an assistant and renders nothing of the content', async () => {
    stubApi({ 'GET /me': { body: session('assistant') } });
    renderApp(page);
    expect(await screen.findByRole('heading', { name: 'Owner only' })).toBeInTheDocument();
    expect(screen.getByText(/only available to the owner/i)).toBeInTheDocument();
    expect(screen.queryByText('Secret numbers')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to Account' })).toHaveAttribute('href', '/account');
  });
});
