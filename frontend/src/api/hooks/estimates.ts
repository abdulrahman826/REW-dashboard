import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type {
  ConfirmedEstimate,
  ConfirmEstimateBody,
  EstimateCreate,
  EstimateOut,
  EstimateRequest,
  EstimateResult,
  Page,
} from '../types';
import { invalidateMoney, type Keyed } from './invalidate';

export interface EstimatesQuery {
  q?: string;
  limit: number;
  offset: number;
}

export function useEstimates(query: EstimatesQuery) {
  return useQuery({
    queryKey: ['estimates', 'list', query],
    queryFn: () => api.get<Page<EstimateOut>>('/estimates', { ...query }),
    placeholderData: keepPreviousData,
  });
}

export function useEstimate(id: number | null) {
  return useQuery({
    queryKey: ['estimates', 'detail', id],
    queryFn: () => api.get<EstimateOut>(`/estimates/${id}`),
    enabled: id !== null,
    // a 404 will not change by asking again
    retry: false,
  });
}

/**
 * The live estimate. Results are cached per request body, so a response that arrives late for older input is
 * stored under its own key and never shown in place of the current one.
 */
export function useCalcEstimate(payload: EstimateRequest | null) {
  return useQuery({
    queryKey: ['calc', 'estimate', payload],
    queryFn: () => api.post<EstimateResult>('/calc/estimate', payload),
    enabled: payload !== null,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: 60_000,
    gcTime: 60_000,
  });
}

export function useCreateEstimate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: EstimateCreate) => api.post<EstimateOut>('/estimates', body),
    // the estimate may have created a customer, and lists of estimates change
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Estimate -> pending order, with an optional advance, in one step. Retrying with the same key never writes twice. */
export function useConfirmEstimate(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<ConfirmEstimateBody>) =>
      api.post<ConfirmedEstimate>(`/estimates/${id}/confirm`, body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}
