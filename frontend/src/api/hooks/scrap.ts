import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type { ScrapSaleCreate, ScrapSaleOut, ScrapSales, ScrapSalesQuery } from '../types';
import { invalidateMoney, type Keyed } from './invalidate';

/** Owner only. Totals cover the whole range (not just the page) and never include voided sales. */
export function useScrapSales(query: ScrapSalesQuery) {
  return useQuery({
    queryKey: ['scrap', 'list', query],
    queryFn: () => api.get<ScrapSales>('/scrap-sales', { ...query }),
    placeholderData: keepPreviousData,
  });
}

/** Scrap sold changes profit and scrap on hand, so every money screen refetches. */
export function useCreateScrapSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<ScrapSaleCreate>) =>
      api.post<ScrapSaleOut>('/scrap-sales', body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

export function useVoidScrapSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      api.post<ScrapSaleOut>(`/scrap-sales/${id}/void`, { reason }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}
