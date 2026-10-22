import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type {
  CalcOrderRequest,
  CalcOrderResult,
  ExtraJobCreate,
  JobCreate,
  JobDetail,
  JobHistory,
  JobOut,
  JobPatch,
  JobPrefill,
  JobsQuery,
  Ok,
  OrderDraft,
  Page,
} from '../types';
import { invalidateMoney, type Keyed } from './invalidate';

export function useOrders(query: JobsQuery) {
  return useQuery({
    queryKey: ['orders', 'list', query],
    queryFn: () => api.get<Page<JobOut>>('/jobs', { ...query }),
    placeholderData: keepPreviousData,
  });
}

export function useOrder(id: number) {
  return useQuery({
    queryKey: ['orders', 'detail', id],
    queryFn: () => api.get<JobDetail>(`/jobs/${id}`),
    // a 404 (deleted or never existed) will not change by asking again
    retry: false,
  });
}

/** Owner only. */
export function useOrderHistory(id: number, enabled: boolean) {
  return useQuery({
    queryKey: ['orders', 'history', id],
    queryFn: () => api.get<JobHistory>(`/jobs/${id}/history`),
    enabled,
  });
}

/** Owner only: rates of the previous order (or the Settings defaults) for a new order (D-7). */
export function useOrderPrefill(enabled: boolean) {
  return useQuery({
    queryKey: ['orders', 'prefill'],
    queryFn: () => api.get<JobPrefill>('/jobs/prefill'),
    enabled,
    staleTime: 0,
    gcTime: 0,
  });
}

/** `/orders/new?estimate=ID`: the estimate's inputs; the forecast weight is a hint only (D-11). */
export function useOrderDraft(estimateId: number | null) {
  return useQuery({
    queryKey: ['estimates', 'order-draft', estimateId],
    queryFn: () => api.get<OrderDraft>(`/estimates/${estimateId}/order-draft`),
    enabled: estimateId !== null,
    retry: false,
  });
}

/**
 * The live calculation. Results are cached per request body, so a response that arrives late for older input
 * is stored under its own key and never shown in place of the current one.
 */
export function useCalcOrder(payload: CalcOrderRequest | null) {
  return useQuery({
    queryKey: ['calc', 'order', payload],
    queryFn: () => api.post<CalcOrderResult>('/calc/order', payload),
    enabled: payload !== null,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: 60_000,
    gcTime: 60_000,
  });
}

export function useCreateOrder() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<JobCreate>) =>
      api.post<JobOut>('/jobs', body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

export function useCreateExtraOrder() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<ExtraJobCreate>) =>
      api.post<JobOut>('/jobs/extra', body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

export function useUpdateOrder(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: JobPatch) => api.patch<JobOut>(`/jobs/${id}`, patch),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Owner only. The order's payments become customer credit (D-4). */
export function useDeleteOrder(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) => api.post<Ok>(`/jobs/${id}/delete`, { reason }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}
