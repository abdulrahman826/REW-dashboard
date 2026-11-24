/** Phase 4 ledgers: suppliers and bills, expenses, workers and the salary ledger, owner drawings. Money is integer paise. */

/** A cash event (payment, advance, drawing, recovery ...) as the server shapes it. */
export interface CashRow {
  id: number;
  date: string | null;
  amount_paise: number;
  mode_id: number | null;
  mode: string | null;
  reference: string | null;
  note: string | null;
  voided: boolean;
  void_reason: string | null;
  created_at: string | null;
}

// ---------------------------------------------------------------- suppliers
export interface SupplierBalances {
  outstanding_paise: number;
  overdue_paise: number;
  bills_open: number;
  advance_remaining_paise: number;
  /** > 0: the shop owes the supplier; < 0: the supplier holds the shop's advance */
  net_paise: number;
}
export interface SupplierOut extends Partial<SupplierBalances> {
  id: number;
  name: string;
  phone: string | null;
  place: string | null;
  notes: string | null;
  active: boolean;
}
export type BillStatus = 'unpaid' | 'part' | 'paid' | 'overdue' | 'void';
export interface BillOut {
  id: number;
  supplier_id: number;
  supplier: string | null;
  invoice_no: string;
  purchase_date: string;
  received_on: string | null;
  due_date: string | null;
  additional_charges_paise: number;
  charges_note: string | null;
  bill_total_paise: number;
  notes: string | null;
  voided: boolean;
  void_reason: string | null;
  paid_paise: number;
  allocated_paise: number;
  outstanding_paise: number;
  status: BillStatus;
  overdue: boolean;
  /** only on the supplier account: the bill already has its sheets */
  has_lines?: boolean;
}
export interface SupplierAccount extends Omit<SupplierOut, keyof SupplierBalances>, SupplierBalances {
  bills: BillOut[];
  payments: (CashRow & { purchase_id: number; invoice_no: string })[];
  advances: (CashRow & { remaining_paise: number })[];
  allocations: (CashRow & { advance_id: number; purchase_id: number })[];
}
export interface BillCreate {
  supplier_id: number;
  invoice_no: string;
  purchase_date: string;
  bill_total_rupees: string;
  due_date?: string | null;
  received_on?: string | null;
  additional_charges_rupees?: string | null;
  charges_note?: string | null;
  notes?: string | null;
}

// ---------------------------------------------------------------- expenses
export type ExpenseStatus = 'unpaid' | 'part' | 'paid' | 'overdue' | 'void';
export interface ExpenseCategoryOut {
  id: number;
  name: string;
  /** owner view only */
  kind?: 'ordinary' | 'payroll';
  active?: boolean;
  is_system?: boolean;
  entries?: number;
}
export interface ExpenseOut {
  id: number;
  expense_date: string;
  category_id: number;
  category: string | null;
  description: string;
  amount_paise: number;
  vendor: string | null;
  due_date: string | null;
  job_id: number | null;
  order_no?: number | null;
  paid_paise: number;
  status: ExpenseStatus;
  version: number;
  created_by: string | null;
  created_at: string | null;
  updated_by: string | null;
  updated_at: string | null;
  voided: boolean;
  /** owner only */
  supplier_id?: number | null;
  void_reason?: string | null;
  edited?: boolean;
  warnings?: string[];
}
export interface ExpenseTotals {
  amount_paise: number;
  paid_paise: number;
  unpaid_paise: number;
}
/** `totals` is present for the owner only: a worker never receives an aggregate. */
export interface ExpenseList {
  items: ExpenseOut[];
  total: number;
  totals?: ExpenseTotals;
}
export interface ExpenseRevision {
  revision_no: number;
  before: Record<string, unknown> | null;
  after: Record<string, unknown>;
  reason: string | null;
  edited_by: string | null;
  edited_at: string | null;
}
export interface ExpenseDetail extends ExpenseOut {
  payments: CashRow[];
  /** owner only */
  revisions?: ExpenseRevision[];
}
export interface ExpenseQuery {
  start?: string;
  end?: string;
  category_id?: number;
  unpaid?: boolean;
  q?: string;
  limit?: number;
  offset?: number;
  include_voided?: boolean;
}
export interface ExpenseBody {
  expense_date?: string;
  category_id?: number;
  description?: string;
  amount_rupees?: string;
  vendor?: string | null;
  due_date?: string | null;
  job_id?: number | null;
  reason?: string | null;
  paid?: { paid_on?: string; mode_id?: number | null; reference?: string | null } | null;
}

// ---------------------------------------------------------------- workers and salary
export interface WorkerOut {
  id: number;
  name: string;
  phone: string | null;
  joined_on: string;
  left_on: string | null;
  active: boolean;
  monthly_paise?: number | null;
  advance_outstanding_paise?: number;
  salary_outstanding_paise?: number;
}
export interface SalaryFigures {
  base_paise: number;
  bonus_paise: number;
  incentive_paise: number;
  deduction_paise: number;
  recovered_paise: number;
  paid_paise: number;
  cost_paise: number;
  payable_paise: number;
  outstanding_paise: number;
}
export interface SalaryPeriodOut extends SalaryFigures {
  id: number;
  worker_id: number;
  worker: string | null;
  period: string;
  status: 'open' | 'closed';
  closed_at: string | null;
}
export interface WorkerDetail extends WorkerOut {
  salary_history: { effective_from: string; monthly_paise: number; set_at: string | null }[];
  periods: SalaryPeriodOut[];
  advances: CashRow[];
}
export interface SalaryAdjustmentOut {
  id: number;
  kind: 'bonus' | 'incentive' | 'deduction';
  amount_paise: number;
  reason: string;
  voided: boolean;
  void_reason: string | null;
  created_at: string | null;
}
export interface SalaryPeriodDetail extends SalaryPeriodOut {
  advance_outstanding_paise: number;
  adjustments: SalaryAdjustmentOut[];
  recoveries: CashRow[];
  payments: CashRow[];
}
export interface GenerateResult {
  created: SalaryPeriodOut[];
  existing: number;
  skipped: { worker_id: number; name: string; reason: string }[];
}

// ---------------------------------------------------------------- owner drawings
export interface DrawingList {
  items: CashRow[];
  total: number;
  total_paise: number;
}

/** What the generic ledger mutation sends. */
export interface LedgerCall {
  path: string;
  body?: unknown;
  method?: 'post' | 'patch' | 'put';
  /** money-creating posts carry one; see lib/idempotency */
  idempotencyKey?: string;
}

// ---------------------------------------------------------------- receipts and recurring expenses (phase 8)
export interface AttachmentOut {
  id: number;
  entity: 'expense' | 'purchase';
  entity_id: number;
  filename: string;
  mime: string;
  size_bytes: number;
  added_by: string | null;
  added_at: string | null;
}
export interface RecurringOut {
  id: number;
  category_id: number;
  description: string;
  amount_paise: number;
  day_of_month: number;
  active: boolean;
}

// ---------------------------------------------------------------- the safety check (owner)
export interface SystemHealth {
  ok: boolean;
  problems: { level: 'warn' | 'danger'; code: string; message: string }[];
  checked_at: string;
  backup: {
    count: number;
    newest: { name: string; created_at: string; verified: boolean } | null;
    newest_age_hours: number | null;
  };
  second_copy: { configured: boolean; folder: string | null; newest_present: boolean | null };
  disk: { free_mb: number | null };
  database: { size_bytes: number | null };
  automatic_backup: { enabled: boolean; last_at: string | null; last_error: string | null };
}
