import { QueryClient } from '@tanstack/react-query';
import { NetworkError } from './client';

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        // the server is on this PC or the shop network: "no internet" must not hold requests back
        networkMode: 'always',
        // one quiet retry for a network blip; API errors (4xx/5xx) are shown straight away
        retry: (count, error) => error instanceof NetworkError && count < 1,
      },
      mutations: { networkMode: 'always' },
    },
  });
}
