/**
 * Response and request shapes of the backend, one type per item in docs/API.md (names follow the contract).
 * Money is integer paise in `*_paise` fields; `amount_rupees`, `margin`, `profit` and rates are rupee numbers.
 * Weights, dimensions and rates are JSON numbers, dates are 'YYYY-MM-DD', timestamps ISO-8601 UTC.
 * Owner-only fields are optional here: they are absent from every assistant response.
 */

export type Role = 'owner' | 'assistant';
export type IsoDate = string;
export type IsoTimestamp = string;

/** `{items, total}` envelope of every list that can grow. */
export interface Page<T> {
  items: T[];
  total: number;
}
export interface PageParams {
  limit?: number;
  offset?: number;
}
export interface Ok {
  ok: true;
}

/**
 * Error bodies: every error is `{detail}`; a request that fails validation (422) also carries
 * `errors`, one entry per problem (`field` is the last name of the location, `body` when unreadable).
 */
export interface FieldError {
  field: string;
  message: string;
}
export interface ErrorBody {
  detail: string;
  errors?: FieldError[];
}

// ---------- auth and session ----------
export interface LoginRequest {
  username: string;
  password: string;
}
export interface LoginResponse {
  username: string;
  role: Role;
  expires_at: IsoTimestamp;
}
export interface Me extends LoginResponse {
  id: number;
}
export interface PasswordChange {
  current: string;
  new: string;
}
export interface Health {
  status: 'ok';
  schema_version: number;
}

// ---------- reference data and settings ----------
export interface Business {
  name: string;
  address: string;
  phone: string;
  quote_footer: string;
}
export interface PaymentModeRef {
  id: number;
  name: string;
}
export interface Reference {
  density: number;
  thickness_mm: number[];
  payment_modes: PaymentModeRef[];
  business: Business;
  rates_configured: boolean;
  rounding: string;
}
export interface PaymentModeSetting extends PaymentModeRef {
  active: boolean;
}
export interface Settings {
  density: number;
  business: Business;
  default_sheet_cost_per_kg: number | null;
  default_scrap_per_kg: number | null;
  thickness: { id: number; mm: number }[];
  payment_modes: PaymentModeSetting[];
  session_hours: number;
  backup_dir: string | null;
}
export interface SettingsUpdate {
  density?: number;
  business?: Partial<Business>;
  default_sheet_cost_per_kg?: number;
  default_scrap_per_kg?: number;
}
export interface ThicknessAdd {
  mm: number;
}
export interface PaymentModeAdd {
  name: string;
}
export interface PaymentModePatch {
  name?: string;
  active?: boolean;
}
export interface UserOut {
  id: number;
  username: string;
  role: Role;
  active: boolean;
  created_at: IsoTimestamp;
}
export interface UserCreate {
  username: string;
  password: string;
  role: 'assistant';
}
export interface UserPatch {
  active?: boolean;
  password?: string;
}

// ---------- orders ----------
export type JobKind = 'cut' | 'extra_cutting';
/** PAID / DUE for a billed order; OPEN while it has no bill yet (pending, in progress) or was cancelled */
export type JobStatus = 'PAID' | 'DUE' | 'OPEN';
/** legacy = recorded as a billed order before lifecycle tracking (true production status unknown) */
export type JobLifecycle = 'legacy' | 'pending' | 'in_progress' | 'completed' | 'cancelled';
export type RatesSource = 'entered' | 'default';

export interface JobOut {
  id: number;
  order_no: number;
  kind: JobKind;
  customer_id: number;
  customer: string;
  order_date: IsoDate;
  /** null on extra-cutting orders */
  width_in: number | null;
  height_in: number | null;
  thickness_mm: number | null;
  pieces: number | null;
  weight_kg: number | null;
  price_per_kg: number | null;
  density: number | null;
  amount_rupees: number;
  payment_mode_id: number | null;
  status: JobStatus;
  paid_paise: number;
  due_paise: number;
  notes: string | null;
  sheet_weight_kg: number | null;
  waste_kg: number | null;
  negative_waste: boolean;
  estimate_id: number | null;
  created_at: IsoTimestamp;
  lifecycle: JobLifecycle;
  /** the estimate's sell value when the order was confirmed (whole rupees); null on older orders */
  expected_amount_rupees: number | null;
  /** money held on an order that has no bill yet */
  advance_paise: number;
  confirmed_at: IsoTimestamp | null;
  started_at: IsoTimestamp | null;
  completed_at: IsoTimestamp | null;
  cancelled_at: IsoTimestamp | null;
  cancel_reason: string | null;
  final_weight_kg: number | null;
  final_price_per_kg: number | null;
  dim_v: number;
  // owner only
  bill_adjustment_rupees?: number | null;
  bill_note?: string | null;
  sheet_cost_per_kg?: number | null;
  scrap_per_kg?: number | null;
  sheet_cost?: number | null;
  margin?: number;
  est_scrap_value?: number;
  excel_profit?: number;
  rates_source?: RatesSource | null;
}
export interface JobDetail extends JobOut {
  payments: PaymentOut[];
}
export interface JobCreate {
  customer_name: string;
  order_date?: IsoDate;
  width_in: number | string;
  height_in: number | string;
  thickness_mm: number | string;
  pieces: number;
  weight_kg: number | string;
  price_per_kg: number | string;
  payment_mode_id?: number | null;
  paid?: boolean;
  estimate_id?: number | null;
  notes?: string | null;
  // owner only
  sheet_cost_per_kg?: number | string;
  scrap_per_kg?: number | string;
  density?: number | string;
}
export interface ExtraJobCreate {
  customer_name: string;
  order_date?: IsoDate;
  amount_rupees: number;
  payment_mode_id?: number | null;
  paid?: boolean;
  notes?: string | null;
}
export interface JobPatch {
  order_date?: IsoDate;
  width_in?: number | string;
  height_in?: number | string;
  thickness_mm?: number | string;
  pieces?: number;
  weight_kg?: number | string;
  price_per_kg?: number | string;
  payment_mode_id?: number | null;
  notes?: string | null;
  amount_rupees?: number;
  // owner only
  density?: number | string;
  sheet_cost_per_kg?: number | string;
  scrap_per_kg?: number | string;
}
export interface JobsQuery extends PageParams {
  q?: string;
  status?: JobStatus;
  start?: IsoDate;
  end?: IsoDate;
  customer_id?: number;
  kind?: JobKind;
  rates_source?: RatesSource;
  lifecycle?: JobLifecycle;
  sort?: 'order_date' | 'order_no' | 'amount';
  order?: 'asc' | 'desc';
}
export interface ReasonBody {
  reason: string;
}
/** `POST /jobs/{id}/complete`: the final bill is set from the actual finished weight. */
export interface CompleteOrderBody {
  final_weight_kg: number | string;
  /** omitted: the order's own price */
  final_price_per_kg?: number | string;
  completed_on?: IsoDate;
}
/** `POST /jobs/{id}/adjust-bill` (owner): the last step on a finished order. Negative = discount; 0 removes it. */
export interface AdjustBillBody {
  adjustment_rupees: number;
  note?: string | null;
}
/** `POST /jobs/{id}/cancel` (owner): the advances become customer credit. */
export interface CancelledOrder extends JobOut {
  advance_to_credit_paise: number;
}
/** `GET /jobs/{id}/events`: an order's life, oldest first. */
export interface JobEvent {
  id: number;
  at: IsoTimestamp;
  user: string | null;
  kind: 'confirmed' | 'status' | 'bill_changed' | 'spec_change' | 'note' | 'cancelled';
  from_status: JobLifecycle | null;
  to_status: JobLifecycle | null;
  details: Record<string, unknown> | null;
}
/** `GET /jobs/{id}/history` (owner): audit rows of one order, newest first. */
export type JobHistory = Page<AuditItem>;
export interface JobPrefill {
  sheet_cost_per_kg: number | null;
  scrap_per_kg: number | null;
  source: 'last_order' | 'settings' | null;
  from_order_no: number | null;
}

// ---------- payments ----------
export interface PaymentOut {
  id: number;
  customer_id: number;
  customer: string;
  job_id: number | null;
  order_no: number | null;
  paid_on: IsoDate;
  amount_paise: number;
  mode_id: number | null;
  mode: string | null;
  note: string | null;
  /** UPI / UTR / cheque / transaction number */
  reference: string | null;
  /** fixed when recorded: advance (before the bill), part, final (settled the bill) or credit */
  purpose: 'advance' | 'part' | 'final' | 'credit';
  voided: boolean;
  void_reason: string | null;
  created_at: IsoTimestamp;
  created_by: string | null;
}
export interface PaymentCreate {
  customer_id: number;
  amount_rupees: number;
  paid_on?: IsoDate;
  mode_id?: number | null;
  job_id?: number | null;
  note?: string | null;
  reference?: string | null;
}
/** `POST /estimates/{id}/confirm` */
export interface ConfirmEstimateBody {
  /** only needed when the estimate has no customer */
  customer_name?: string;
  order_date?: IsoDate;
  notes?: string | null;
  advance?: {
    amount_rupees: number;
    paid_on?: IsoDate;
    mode_id?: number | null;
    reference?: string | null;
    note?: string | null;
  };
}
export interface ConfirmedEstimate {
  order: JobOut;
  payments: PaymentOut[];
}
/** `POST /customers/{id}/refunds` (owner): a real payout of credit, cash out. */
export interface RefundCreate {
  amount_rupees: number;
  reason: string;
  refunded_on?: IsoDate;
  mode_id?: number | null;
  reference?: string | null;
  origin_job_id?: number | null;
}
/** `POST /customers/{id}/forfeitures` (owner): the credit becomes the shop's income. Reason required. */
export interface ForfeitCreate {
  amount_rupees: number;
  reason: string;
  decided_on?: IsoDate;
  origin_job_id?: number | null;
}
export interface RefundOut {
  id: number;
  customer_id: number;
  origin_job_id: number | null;
  refunded_on: IsoDate;
  amount_paise: number;
  mode_id: number | null;
  mode: string | null;
  reference: string | null;
  reason: string;
  voided: boolean;
  void_reason: string | null;
  created_at: IsoTimestamp;
}
export interface ForfeitureOut {
  id: number;
  customer_id: number;
  origin_job_id: number | null;
  decided_on: IsoDate;
  amount_paise: number;
  reason: string;
  voided: boolean;
  void_reason: string | null;
  created_at: IsoTimestamp;
}
export interface CreditMoves {
  refunds: RefundOut[];
  forfeitures: ForfeitureOut[];
}
export interface PaymentCreated {
  payments: PaymentOut[];
  credit_created_paise: number;
}
export interface PaymentsQuery extends PageParams {
  customer_id?: number;
  job_id?: number;
  start?: IsoDate;
  end?: IsoDate;
  include_voided?: boolean;
}
export interface DueItem {
  customer_id: number;
  name: string;
  phone: string | null;
  outstanding_paise: number;
  credit_paise: number;
  oldest_due_date: IsoDate;
  open_orders: number;
}
export interface Dues extends Page<DueItem> {
  total_outstanding_paise: number;
  total_credit_paise: number;
}

// ---------- customers ----------
export interface CustomerListItem {
  id: number;
  name: string;
  phone: string | null;
  place: string | null;
  outstanding_paise: number;
  credit_paise: number;
  open_orders: number;
  orders: number;
}
export interface CustomerCreate {
  name: string;
  phone?: string | null;
  place?: string | null;
}
export interface CustomerCreated {
  id: number;
  name: string;
}
export interface CustomerPatch {
  name?: string;
  phone?: string | null;
  place?: string | null;
  notes?: string | null;
}
export interface CustomerPatched extends CustomerCreated {
  phone: string | null;
  place: string | null;
  notes: string | null;
}
/** invoiced, collected, outstanding and credit are separate figures and are never netted. */
export interface CustomerDetail {
  id: number;
  name: string;
  phone: string | null;
  place: string | null;
  notes: string | null;
  invoiced_paise: number;
  collected_paise: number;
  outstanding_paise: number;
  /** unlinked payments minus refunds and forfeitures */
  credit_paise: number;
  refunded_paise: number;
  forfeited_paise: number;
  open_orders: JobOut[];
  recent_orders: JobOut[];
  payments: PaymentOut[];
  /** null, or the target id of a merged-away customer (owner only) */
  merged_into: number | null;
}
export interface MergeBody {
  into_id: number;
}
export interface MergeResult {
  moved: { orders: number; payments: number; estimates: number; refunds: number; kept_credit: number };
}
export interface ApplyCreditResult {
  applied_paise: number;
  payments: PaymentOut[];
}

// ---------- calculations and estimates ----------
export type CalcOrderRequest = Omit<
  JobCreate,
  'customer_name' | 'order_date' | 'payment_mode_id' | 'paid' | 'estimate_id' | 'notes'
>;
export interface CalcOrderResult {
  sheet_weight_kg: number;
  amount_rupees: number;
  waste_kg: number;
  negative_waste: boolean;
  // owner only
  sheet_cost?: number;
  margin?: number;
  est_scrap_value?: number;
  excel_profit?: number;
}
export interface EstimateRequest {
  pieces: number;
  height_in: number | string;
  width_in: number | string;
  thickness_mm: number | string;
  sell_per_kg: number | string;
  loss_share?: number | string;
  // owner only
  density?: number | string;
  sheet_cost_per_kg?: number | string;
  scrap_per_kg?: number | string;
}
export interface EstimateCreate extends EstimateRequest {
  customer_name?: string | null;
  note?: string | null;
}
export interface EstimateResult {
  pieces: number;
  weight_per_sheet_kg: number;
  total_weight_kg: number;
  usable_weight_kg: number;
  loss_weight_kg: number;
  sell_value: number;
  // owner only
  material_cost?: number;
  margin?: number;
  est_scrap_value?: number;
  margin_incl_est_scrap?: number;
}
/** Stored estimates keep their inputs and results as decimal STRINGS (exact), assistant copies are masked. */
export interface EstimateOut {
  id: number;
  customer_id: number | null;
  customer: string | null;
  created_at: IsoTimestamp;
  inputs: {
    pieces: string;
    /** estimates saved since the Height / Width change (`dim_v` 2) */
    height_in?: string;
    width_in?: string;
    dim_v?: string;
    /** estimates saved before it: "Side A" / "Side B", meaning unknown */
    side_a_in?: string;
    side_b_in?: string;
    thickness_mm: string;
    sell_per_kg: string;
    loss_share: string;
    density?: string;
    sheet_cost_per_kg?: string;
    scrap_per_kg?: string;
  };
  results: {
    total_weight_kg: string;
    usable_weight_kg: string;
    loss_weight_kg: string;
    sell_value: string;
    material_cost?: string;
    margin?: string;
    est_scrap_value?: string;
    margin_incl_est_scrap?: string;
  };
  note: string | null;
  converted_order_no: number | null;
}
export interface OrderDraft {
  customer_name: string | null;
  width_in: number;
  height_in: number;
  thickness_mm: number;
  pieces: number;
  price_per_kg: number;
  estimate_id: number;
  forecast_weight_kg: number;
  /** true when the estimate was saved before the Height / Width change: the sizes need checking */
  legacy_sizes?: boolean;
}

// ---------- scrap sales (owner) ----------
export interface ScrapSaleOut {
  id: number;
  sold_on: IsoDate;
  weight_kg: number;
  amount_paise: number;
  buyer: string | null;
  note: string | null;
  voided: boolean;
  void_reason: string | null;
}
export interface ScrapSaleCreate {
  sold_on: IsoDate;
  weight_kg: number | string;
  amount_rupees: number;
  buyer?: string | null;
  note?: string | null;
}
export interface ScrapSales extends Page<ScrapSaleOut> {
  total_weight_kg: number;
  total_amount_paise: number;
}
export interface ScrapSalesQuery extends PageParams {
  start?: IsoDate;
  end?: IsoDate;
  include_voided?: boolean;
}

// ---------- reports and dashboard (owner, except the assistant dashboard) ----------
export interface ReportSummary {
  orders: number;
  billed_paise: number;
  collected_paise: number;
  outstanding_now_paise: number;
  credit_now_paise: number;
  paid_on_period_orders_paise: number;
  due_on_period_orders_paise: number;
  /** rupees, billed orders, excludes scrap */
  margin: number;
  scrap_sold: { weight_kg: number; amount_paise: number };
  /** unrealized estimate, never counted as profit */
  est_unsold_scrap_value: number;
  est_scrap_weight_kg: number;
  scrap_on_hand_kg: number;
  /** margin + scrap sold, rupees */
  profit: number;
  sheet_weight_kg: number;
  // legacy keys
  income_paise: number;
  paid_paise: number;
  due_paise: number;
  /** refunds paid out of customer credit in the period (cash out, never revenue) */
  refunded_paise: number;
  /** credit the owner decided to keep in the period (other income) */
  forfeited_paise: number;
}
export type Granularity = 'day' | 'week' | 'month';
export interface ReportSeriesRow {
  period_start: IsoDate;
  period_end: IsoDate;
  orders: number;
  billed_paise: number;
  collected_paise: number;
  margin: number;
  scrap_sold_paise: number;
  profit: number;
}
export interface ReportDaily {
  date: IsoDate;
  summary: ReportSummary;
  orders: JobOut[];
  payments: PaymentOut[];
  scrap_sales: ScrapSaleOut[];
}
export interface ReportWeeklyRow {
  week_start: IsoDate;
  profit: number;
}
export interface ReportMonthlyRow {
  month: number;
  income_paise: number;
}
export interface DashboardToday {
  orders: number;
  billed_paise: number;
  collected_paise: number;
}
export interface DashboardAssistant {
  today: DashboardToday;
  outstanding_total_paise: number;
  recent_orders: JobOut[];
  top_dues: DueItem[];
  /** orders waiting or being worked on, and stock that is low (item and quantity only) */
  orders_in_work?: { pending: number; in_progress: number };
  low_stock?: { label: string; on_hand: number; min_stock_qty: number | null }[];
}
export interface DashboardOwner extends DashboardAssistant {
  month: ReportSummary;
  credit_total_paise: number;
  rates_to_review: number;
  series_weekly: ReportSeriesRow[];
  orders_by_status?: Record<'pending' | 'in_progress' | 'completed' | 'cancelled' | 'legacy', number>;
  finance_month?: {
    operating_profit_paise: number;
    provisional: boolean;
    net_cash_paise: number;
    supplier_payable_paise: number;
    supplier_overdue_paise: number;
    salary_payable_paise: number;
    stock_value_paise: number;
  };
  needs_review?: { open_shortages: number; unweighed_offcuts: number };
  /** owner only: a hole in the safety net (no recent backup, no second copy, low disk ...) */
  system_health?: { ok: boolean; problems: { level: 'warn' | 'danger'; code: string; message: string }[] };
}
export type Dashboard = DashboardOwner | DashboardAssistant;

// ---------- audit and backups (owner) ----------
export interface AuditChange {
  field: string;
  before: unknown;
  after: unknown;
}
export interface AuditItem {
  id: number;
  at: IsoTimestamp;
  user: string | null;
  entity:
    | 'job'
    | 'payment'
    | 'customer'
    | 'estimate'
    | 'scrap_sale'
    | 'setting'
    | 'user'
    | 'backup'
    | (string & {});
  entity_id: number;
  action: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  changes: AuditChange[];
}
export interface AuditQuery extends PageParams {
  entity?: string;
  entity_id?: number;
  user_id?: number;
  action?: string;
  start?: IsoDate;
  end?: IsoDate;
}
export interface BackupItem {
  name: string;
  created_at: IsoTimestamp;
  size_bytes: number;
  sha256: string;
  verified: boolean;
  schema_version: number;
  /** set on POST /backups when the second-folder copy failed */
  copy_error?: string;
}
