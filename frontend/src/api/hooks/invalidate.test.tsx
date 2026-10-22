import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { api } from '../client';
import { stubApi } from '../../test/utils';
import { useCreateBackup, useUpdateSettings } from './admin';
import { invalidateMoney } from './invalidate';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function setup() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  for (const key of [['audit', 'list'], ['orders', 'prefill'], ['settings']])
    queryClient.setQueryData(key, {});
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const stale = (key: string[]) => queryClient.getQueryState(key)?.isInvalidated === true;
  return { queryClient, wrapper, stale };
}

describe('query invalidation', () => {
  it('money mutations also refresh the audit log', async () => {
    const { queryClient, stale } = setup();
    await invalidateMoney(queryClient);
    expect(stale(['audit', 'list'])).toBe(true);
  });

  it.each([{ default_scrap_per_kg: 30 }, { default_sheet_cost_per_kg: 70 }, { density: 7.9 }])(
    'changing %j refreshes the owner order prefill',
    async (body) => {
      const { wrapper, stale } = setup();
      stubApi({ 'PUT /settings': { body: {} } });
      const { result } = renderHook(() => useUpdateSettings(), { wrapper });
      await act(() => result.current.mutateAsync(body));
      await waitFor(() => expect(stale(['orders', 'prefill'])).toBe(true));
    },
  );

  it('changing only the business header leaves the prefill alone', async () => {
    const { wrapper, stale } = setup();
    stubApi({ 'PUT /settings': { body: {} } });
    const { result } = renderHook(() => useUpdateSettings(), { wrapper });
    await act(() => result.current.mutateAsync({ business: { name: 'Test Works' } }));
    expect(stale(['orders', 'prefill'])).toBe(false);
  });

  it('creating a backup waits up to 60 seconds', async () => {
    const { wrapper } = setup();
    const post = vi.spyOn(api, 'post').mockResolvedValue({});
    const { result } = renderHook(() => useCreateBackup(), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(post).toHaveBeenCalledWith('/backups', undefined, { timeoutMs: 60_000 });
  });
});
