import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type {
  Dues,
  PageParams,
  PaymentCreate,
  PaymentCreated,
  PaymentOut,
  Page,
  PaymentsQuery,
} from '../types';
import { invalidateMoney, type Keyed } from './invalidate';

/** `POST /payments`: with `job_id` it pays that order (excess becomes credit), without it settles oldest orders first. */
export function useCreatePayment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<PaymentCreate>) =>
      api.post<PaymentCreated>('/payments', body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Owner only, reason required (D-5). */
export function useVoidPayment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      api.post<PaymentOut>(`/payments/${id}/void`, { reason }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** `GET /payments`, newest first. Voided payments are left out unless `include_voided`. */
export function usePayments(query: PaymentsQuery, enabled = true) {
  return useQuery({
    queryKey: ['payments', 'list', query],
    queryFn: () => api.get<Page<PaymentOut>>('/payments', { ...query }),
    enabled,
    placeholderData: keepPreviousData,
  });
}

/** `GET /dues`: customers who owe, with the totals the API computed. */
export function useDues(page: PageParams) {
  return useQuery({
    queryKey: ['dues', 'list', page],
    queryFn: () => api.get<Dues>('/dues', { ...page }),
    placeholderData: keepPreviousData,
  });
}
