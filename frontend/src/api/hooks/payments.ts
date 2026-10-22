import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type { PaymentCreate, PaymentCreated, PaymentOut } from '../types';
import { invalidateMoney } from './invalidate';

/** `POST /payments`: with `job_id` it pays that order (excess becomes credit), without it settles oldest orders first. */
export function useCreatePayment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: PaymentCreate) => api.post<PaymentCreated>('/payments', body),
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
