import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import { api } from '../client';
import type {
  BillOut,
  DrawingList,
  ExpenseCategoryOut,
  ExpenseDetail,
  ExpenseList,
  ExpenseQuery,
  GenerateResult,
  LedgerCall,
  SalaryPeriodDetail,
  SalaryPeriodOut,
  SupplierAccount,
  SupplierOut,
  WorkerDetail,
  WorkerOut,
} from '../ledgerTypes';
import type { Balances, CashFlow, Statement } from '../financeTypes';
import type { AttachmentOut, RecurringOut, SystemHealth } from '../ledgerTypes';
import type {
  BillLineOut,
  JobMaterial,
  NeedsReview,
  OffcutOut,
  ShortageOut,
  InventoryItemOut,
  InventoryList,
  MaterialOut,
  MovementOut,
  OpeningSession,
} from '../inventoryTypes';
import { invalidateMoney } from './invalidate';

const LEDGER_KEYS = [
  'suppliers',
  'bills',
  'expenses',
  'expense-categories',
  'workers',
  'salary',
  'drawings',
  'inventory',
  'finance',
  'audit',
];

/** After any ledger write, every ledger screen (and the audit list) refetches. Orders and customers do not change. */
export function invalidateLedgers(queryClient: QueryClient): Promise<void> {
  return queryClient.invalidateQueries({ predicate: (q) => LEDGER_KEYS.includes(String(q.queryKey[0])) });
}

/**
 * One mutation for every phase 4 write: `{ path, body, method, idempotencyKey }`. Cash events pass an
 * idempotency key (a retried save is replayed, never written twice); edits use `method: 'patch'`.
 */
export function useLedger<T = unknown>() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ path, body, method = 'post', idempotencyKey }: LedgerCall) =>
      method === 'patch'
        ? api.patch<T>(path, body)
        : method === 'put'
          ? api.put<T>(path, body)
          : api.post<T>(path, body, idempotencyKey ? { idempotencyKey } : undefined),
    onSuccess: async () => {
      await invalidateLedgers(queryClient);
      await invalidateMoney(queryClient);
    },
  });
}

// ---------------------------------------------------------------- suppliers (owner)
export function useSuppliers(q = '', includeInactive = false) {
  return useQuery({
    queryKey: ['suppliers', 'list', q, includeInactive],
    queryFn: () =>
      api.get<{ items: SupplierOut[]; total: number }>('/suppliers', {
        q,
        include_inactive: includeInactive,
      }),
  });
}
export function useSupplier(id: number) {
  return useQuery({
    queryKey: ['suppliers', 'one', id],
    queryFn: () => api.get<SupplierAccount>(`/suppliers/${id}`),
  });
}
export function useOpenBills(enabled = true) {
  return useQuery({
    queryKey: ['bills', 'open'],
    queryFn: () =>
      api.get<{ items: BillOut[]; total: number }>('/purchases', { open_only: true, limit: 200 }),
    enabled,
  });
}

// ---------------------------------------------------------------- expenses (owner and worker)
export function useExpenses(query: ExpenseQuery) {
  return useQuery({
    queryKey: ['expenses', 'list', query],
    queryFn: () => api.get<ExpenseList>('/expenses', { ...query }),
    placeholderData: keepPreviousData,
  });
}
export function useExpense(id: number | null) {
  return useQuery({
    queryKey: ['expenses', 'one', id],
    queryFn: () => api.get<ExpenseDetail>(`/expenses/${id}`),
    enabled: id !== null,
  });
}
export function useExpenseCategories() {
  return useQuery({
    queryKey: ['expense-categories'],
    queryFn: () => api.get<{ items: ExpenseCategoryOut[] }>('/expense-categories'),
  });
}
export function usePayrollLookalikes(enabled: boolean) {
  return useQuery({
    queryKey: ['expenses', 'lookalikes'],
    queryFn: () => api.get<{ items: ExpenseDetail[]; total: number }>('/expenses/payroll-lookalikes'),
    enabled,
  });
}

// ---------------------------------------------------------------- workers and salary (owner)
export function useWorkers(includeInactive = false) {
  return useQuery({
    queryKey: ['workers', 'list', includeInactive],
    queryFn: () =>
      api.get<{ items: WorkerOut[]; total: number }>('/workers', { include_inactive: includeInactive }),
  });
}
export function useWorker(id: number) {
  return useQuery({
    queryKey: ['workers', 'one', id],
    queryFn: () => api.get<WorkerDetail>(`/workers/${id}`),
  });
}
export function useSalaryPeriods(period: string) {
  return useQuery({
    queryKey: ['salary', 'month', period],
    queryFn: () => api.get<{ items: SalaryPeriodOut[]; total: number }>('/salary-periods', { period }),
  });
}
export function useSalaryPeriod(id: number) {
  return useQuery({
    queryKey: ['salary', 'one', id],
    queryFn: () => api.get<SalaryPeriodDetail>(`/salary-periods/${id}`),
  });
}
export function useGeneratePeriods() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (period: string) => api.post<GenerateResult>('/salary-periods/generate', { period }),
    onSuccess: () => invalidateLedgers(queryClient),
  });
}

// ---------------------------------------------------------------- owner drawings
export function useDrawings(query: { start?: string; end?: string; include_voided?: boolean }) {
  return useQuery({
    queryKey: ['drawings', 'list', query],
    queryFn: () => api.get<DrawingList>('/drawings', { ...query }),
    placeholderData: keepPreviousData,
  });
}

// ---------------------------------------------------------------- inventory (quantities for everyone, cost for the owner)
export function useInventoryItems(
  params: { q?: string; low_only?: boolean; include_inactive?: boolean } = {},
) {
  return useQuery({
    queryKey: ['inventory', 'items', params],
    queryFn: () => api.get<InventoryList>('/inventory/items', { ...params }),
    placeholderData: keepPreviousData,
  });
}
export function useInventoryItem(id: number | null) {
  return useQuery({
    queryKey: ['inventory', 'item', id],
    queryFn: () => api.get<InventoryItemOut>(`/inventory/items/${id}`),
    enabled: id !== null,
  });
}
export function useMovements(params: { item_id?: number; type?: string; limit: number; offset: number }) {
  return useQuery({
    queryKey: ['inventory', 'movements', params],
    queryFn: () => api.get<{ items: MovementOut[]; total: number }>('/inventory/movements', { ...params }),
    placeholderData: keepPreviousData,
  });
}
export function useMaterials(enabled = true) {
  return useQuery({
    queryKey: ['inventory', 'materials'],
    queryFn: () => api.get<{ items: MaterialOut[] }>('/inventory/materials'),
    enabled,
  });
}
export function useOpeningStock() {
  return useQuery({
    queryKey: ['inventory', 'opening'],
    queryFn: () => api.get<{ items: OpeningSession[] }>('/inventory/opening'),
  });
}
export function useBillLines(purchaseId: number | null) {
  return useQuery({
    queryKey: ['bills', 'lines', purchaseId],
    queryFn: () => api.get<{ items: BillLineOut[] }>(`/purchases/${purchaseId}/lines`),
    enabled: purchaseId !== null,
  });
}

// ---------------------------------------------------------------- material for an order, and the owner's review
export function useJobMaterial(jobId: number, enabled = true) {
  return useQuery({
    queryKey: ['inventory', 'job', jobId],
    queryFn: () => api.get<JobMaterial>(`/jobs/${jobId}/material`),
    enabled,
  });
}
export function useShortages(enabled = true) {
  return useQuery({
    queryKey: ['inventory', 'shortages'],
    queryFn: () => api.get<{ items: ShortageOut[]; total: number }>('/inventory/shortages'),
    enabled,
  });
}
export function useOffcuts(enabled = true) {
  return useQuery({
    queryKey: ['inventory', 'offcuts'],
    queryFn: () =>
      api.get<{ items: OffcutOut[]; total: number }>('/inventory/offcuts', { provisional_only: true }),
    enabled,
  });
}
export function useNeedsReview(enabled = true) {
  return useQuery({
    queryKey: ['inventory', 'needs-review'],
    queryFn: () => api.get<NeedsReview>('/inventory/needs-review'),
    enabled,
  });
}

// ---------------------------------------------------------------- finance (owner)
export function useStatement(start: string, end: string, enabled = true) {
  return useQuery({
    queryKey: ['finance', 'statement', start, end],
    queryFn: () => api.get<Statement>('/finance/statement', { start, end }),
    enabled,
  });
}
export function useCashFlow(start: string, end: string, enabled = true) {
  return useQuery({
    queryKey: ['finance', 'cash-flow', start, end],
    queryFn: () => api.get<CashFlow>('/finance/cash-flow', { start, end }),
    enabled,
  });
}
export function useBalances() {
  return useQuery({
    queryKey: ['finance', 'balances'],
    queryFn: () => api.get<Balances>('/finance/balances'),
  });
}

// ---------------------------------------------------------------- receipts and recurring expenses
export function useExpenseAttachments(expenseId: number) {
  return useQuery({
    queryKey: ['expenses', 'attachments', expenseId],
    queryFn: () => api.get<{ items: AttachmentOut[] }>(`/expenses/${expenseId}/attachments`),
  });
}
export function useRecurring(enabled = true) {
  return useQuery({
    queryKey: ['expenses', 'recurring'],
    queryFn: () => api.get<{ items: RecurringOut[] }>('/recurring-expenses'),
    enabled,
  });
}

export function useSystemHealth(enabled = true) {
  return useQuery({
    queryKey: ['system', 'health'],
    queryFn: () => api.get<SystemHealth>('/system/health'),
    enabled,
    refetchInterval: 5 * 60 * 1000,
  });
}
