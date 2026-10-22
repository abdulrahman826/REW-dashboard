import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Dashboard } from '../types';

export const DASHBOARD_REFRESH_MS = 60_000;

/**
 * `GET /dashboard`: the owner or the assistant shape, decided by the server from the session. It refetches every
 * 60 s (TanStack pauses the timer while the tab is hidden) and whenever `invalidateMoney` runs after a mutation.
 */
export function useDashboard() {
  return useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api.get<Dashboard>('/dashboard'),
    refetchInterval: DASHBOARD_REFRESH_MS,
    refetchIntervalInBackground: false,
  });
}
