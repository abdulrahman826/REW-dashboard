import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type {
  AdjustBillBody,
  CalcOrderRequest,
  CalcOrderResult,
  CancelledOrder,
  CompleteOrderBody,
  ExtraJobCreate,
  JobCreate,
  JobDetail,
  JobEvent,
  JobHistory,
  JobOut,
  JobPatch,
  JobPrefill,
  JobsQuery,
  Ok,
  OrderDraft,
  Page,
  ReasonBody,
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

// ---------- lifecycle: confirm (on the estimate) -> start -> complete, or cancel ----------

/** An order's life, oldest first (confirmed, started, completed, cancelled, specification and bill changes). */
export function useOrderEvents(id: number) {
  return useQuery({
    queryKey: ['orders', 'events', id],
    queryFn: () => api.get<{ items: JobEvent[]; total: number }>(`/jobs/${id}/events`),
  });
}

export function useStartOrder(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<JobOut>(`/jobs/${id}/start`),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Sets the final bill from the actual finished weight. Advances stay linked; cash above a lower bill becomes credit. */
export function useCompleteOrder(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CompleteOrderBody) => api.post<JobOut>(`/jobs/${id}/complete`, body),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Owner only: a discount or extra charge on a finished order's bill. Payments above a lowered bill become credit. */
export function useAdjustBill(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AdjustBillBody) => api.post<JobOut>(`/jobs/${id}/adjust-bill`, body),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Owner only. Advances become customer credit; nothing is refunded and nothing becomes income. */
export function useCancelOrder(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ReasonBody) => api.post<CancelledOrder>(`/jobs/${id}/cancel`, body),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Owner only: an order recorded before tracking is marked completed (nothing about its bill changes). */
export function useMarkCompleted(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (completedOn?: string) =>
      api.post<JobOut>(`/jobs/${id}/mark-completed`, completedOn ? { completed_on: completedOn } : {}),
    onSuccess: () => invalidateMoney(queryClient),
  });
}
