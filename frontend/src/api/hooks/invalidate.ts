import type { QueryClient } from '@tanstack/react-query';

/** After anything that changes an order, a payment or a customer balance, every screen showing money refetches. */
export function invalidateMoney(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({
    predicate: (q) =>
      ['orders', 'customers', 'payments', 'dues', 'dashboard', 'reports', 'estimates', 'scrap'].includes(
        String(q.queryKey[0]),
      ),
  });
}
