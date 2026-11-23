import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import type {
  ApplyCreditResult,
  CustomerCreate,
  CustomerCreated,
  CustomerDetail,
  CustomerListItem,
  CustomerPatch,
  CustomerPatched,
  CreditMoves,
  ForfeitCreate,
  ForfeitureOut,
  MergeResult,
  Page,
  PageParams,
  ReasonBody,
  RefundCreate,
  RefundOut,
} from '../types';
import { invalidateMoney, type Keyed } from './invalidate';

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

export interface CustomersQuery extends PageParams {
  q?: string;
}

export function useCustomers(query: CustomersQuery, enabled = true) {
  return useQuery({
    queryKey: ['customers', 'list', query],
    queryFn: () => api.get<Page<CustomerListItem>>('/customers', { ...query }),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function useCustomer(id: number | null) {
  return useQuery({
    queryKey: ['customers', 'detail', id],
    queryFn: () => api.get<CustomerDetail>(`/customers/${id}`),
    enabled: id !== null,
    // a 404 (unknown, or merged away for the assistant) will not change by asking again
    retry: false,
  });
}

/** `POST /customers` creates a customer, or updates the contact of one with the same name (status 200 both ways). */
export function useCreateCustomer() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CustomerCreate) => api.post<CustomerCreated>('/customers', body),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

export function useUpdateCustomer(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (patch: CustomerPatch) => api.patch<CustomerPatched>(`/customers/${id}`, patch),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** Owner only (D-12). `id` is the customer that disappears; `into_id` keeps. */
export function useMergeCustomer(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (intoId: number) => api.post<MergeResult>(`/customers/${id}/merge`, { into_id: intoId }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** D-3: moves credit onto the oldest open orders; only ever on a person's explicit action. */
export function useApplyCredit() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (customerId: number) => api.post<ApplyCreditResult>(`/customers/${customerId}/apply-credit`),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

// ---------- customer credit that leaves or is kept (owner only) ----------

export function useCreditMoves(customerId: number, enabled: boolean) {
  return useQuery({
    queryKey: ['customers', 'credit-moves', customerId],
    queryFn: () => api.get<CreditMoves>(`/customers/${customerId}/credit-moves`),
    enabled,
  });
}

/** A real payout of credit: cash out. */
export function useRefundCredit(customerId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<RefundCreate>) =>
      api.post<RefundOut>(`/customers/${customerId}/refunds`, body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

/** The owner keeps the credit as income. A reason is required. */
export function useForfeitCredit(customerId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ body, idempotencyKey }: Keyed<ForfeitCreate>) =>
      api.post<ForfeitureOut>(`/customers/${customerId}/forfeitures`, body, { idempotencyKey }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}

export function useVoidCreditMove(kind: 'refund' | 'forfeiture') {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: number } & ReasonBody) =>
      api.post<RefundOut | ForfeitureOut>(`/${kind === 'refund' ? 'refunds' : 'forfeitures'}/${id}/void`, {
        reason,
      }),
    onSuccess: () => invalidateMoney(queryClient),
  });
}
