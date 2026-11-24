import type { QueryClient } from '@tanstack/react-query';

/** A money-creating POST body plus the Idempotency-Key that makes retrying it safe. */
export interface Keyed<T> {
  body: T;
  idempotencyKey: string;
}

/** After anything that changes an order, a payment or a customer balance, every screen showing money refetches. */
export function invalidateMoney(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({
    predicate: (q) =>
      [
        'orders',
        'customers',
        'payments',
        'dues',
        'dashboard',
        'reports',
        'estimates',
        'scrap',
        'finance',
        'inventory',
        'audit',
      ].includes(String(q.queryKey[0])),
  });
}
