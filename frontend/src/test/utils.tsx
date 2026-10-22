import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../auth/AuthContext';
import { ToastProvider } from '../components/Toast';

export interface Reply {
  status?: number;
  body?: unknown;
  headers?: Record<string, string>;
}
type Handler = Reply | ((init?: RequestInit) => Reply);

/** Stubs fetch with per-route replies keyed 'METHOD /path' (query string ignored). Unknown routes fail loudly. */
export function stubApi(routes: Record<string, Handler>) {
  const calls: { key: string; url: string; init?: RequestInit }[] = [];
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.replace(/^\/api/, '').split('?')[0]}`;
    calls.push({ key, url, init });
    const handler = routes[key];
    if (!handler) throw new Error(`unexpected request ${key}`);
    const { status = 200, body, headers = {} } = typeof handler === 'function' ? handler(init) : handler;
    return new Response(body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json', ...headers },
    });
  });
  vi.stubGlobal('fetch', fn);
  return { fn, calls };
}

export const session = (role: 'owner' | 'assistant', expiresAt = '2099-01-01T00:00:00Z') => ({
  id: 1,
  username: role === 'owner' ? 'owner-test' : 'assistant-test',
  role,
  expires_at: expiresAt,
});

export function renderApp(ui: ReactElement, { route = '/' }: { route?: string } = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter
        initialEntries={[route]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <ToastProvider>
          <AuthProvider>{ui}</AuthProvider>
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
