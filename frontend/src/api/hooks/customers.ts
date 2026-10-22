import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { CustomerListItem, Page } from '../types';

/** Customer autocomplete: `GET /customers?q=` (an empty q lists the first few by name). */
export function useCustomerSearch(q: string, enabled = true, limit = 8) {
  return useQuery({
    queryKey: ['customers', 'search', q, limit],
    queryFn: () => api.get<Page<CustomerListItem>>('/customers', { q: q.trim() || undefined, limit }),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 10_000,
  });
}
