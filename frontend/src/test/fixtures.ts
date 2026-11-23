import type {
  CustomerDetail,
  DashboardAssistant,
  DashboardOwner,
  ReportDaily,
  ReportSeriesRow,
  ReportSummary,
  ScrapSaleOut,
  CustomerListItem,
  DueItem,
  EstimateOut,
  JobDetail,
  JobOut,
  PaymentOut,
  Reference,
  AuditItem,
  BackupItem,
  Settings,
  UserOut,
} from '../api/types';
import { addDaysISO } from '../lib/dates';

export const reference: Reference = {
  density: 8.2,
  thickness_mm: [1, 1.5, 2, 3],
  payment_modes: [
    { id: 1, name: 'Cash' },
    { id: 2, name: 'UPI' },
  ],
  business: { name: 'Test Workshop', address: '1 Test Road', phone: '000', quote_footer: '' },
  rates_configured: true,
  rounding: 'half-up (provisional)',
};

/** an order as the OWNER receives it; use `asAssistant` for what an assistant receives */
export function job(over: Partial<JobOut> = {}): JobOut {
  return {
    id: 5,
    order_no: 12,
    kind: 'cut',
    customer_id: 7,
    customer: 'Test Customer A',
    order_date: '2026-10-20',
    width_in: 12,
    height_in: 48,
    thickness_mm: 2,
    pieces: 2,
    weight_kg: 10,
    price_per_kg: 145,
    density: 7.9,
    amount_rupees: 1450,
    payment_mode_id: 1,
    status: 'DUE',
    paid_paise: 50000,
    due_paise: 95000,
    notes: null,
    sheet_weight_kg: 11.742944256,
    waste_kg: 1.742944256,
    negative_waste: false,
    estimate_id: null,
    created_at: '2026-10-20T09:30:00Z',
    lifecycle: 'legacy',
    expected_amount_rupees: null,
    advance_paise: 0,
    confirmed_at: null,
    started_at: null,
    completed_at: null,
    cancelled_at: null,
    cancel_reason: null,
    final_weight_kg: null,
    final_price_per_kg: null,
    dim_v: 2,
    sheet_cost_per_kg: 70,
    scrap_per_kg: 33,
    sheet_cost: 822,
    margin: 628,
    est_scrap_value: 57.5,
    excel_profit: 685.5,
    rates_source: 'entered',
    ...over,
  };
}

const OWNER_ONLY = [
  'sheet_cost_per_kg',
  'scrap_per_kg',
  'sheet_cost',
  'margin',
  'est_scrap_value',
  'excel_profit',
  'rates_source',
] as const;

export function asAssistant<T extends JobOut>(j: T): T {
  const copy: Partial<T> = { ...j };
  for (const key of OWNER_ONLY) delete copy[key];
  return copy as T;
}

export function payment(over: Partial<PaymentOut> = {}): PaymentOut {
  return {
    id: 1,
    customer_id: 7,
    customer: 'Test Customer A',
    job_id: 5,
    order_no: 12,
    paid_on: '2026-10-21',
    amount_paise: 50000,
    mode_id: 1,
    mode: 'Cash',
    note: null,
    reference: null,
    purpose: 'part',
    voided: false,
    void_reason: null,
    created_at: '2026-10-21T10:00:00Z',
    created_by: 'owner-test',
    ...over,
  };
}

export function jobDetail(over: Partial<JobOut> = {}, payments: PaymentOut[] = [payment()]): JobDetail {
  return { ...job(over), payments };
}

export const auditCreate = {
  id: 1,
  at: '2026-10-20T09:30:00Z',
  user: 'owner-test',
  entity: 'job',
  entity_id: 5,
  action: 'create',
  before: null,
  after: { weight_kg: '10' },
  changes: [{ field: 'weight_kg', before: null, after: '10' }],
};

/** The workbook vector as the OWNER receives a stored estimate (decimal strings). Distinct rates so a leak is detectable. */
export function estimate(over: Partial<EstimateOut> = {}): EstimateOut {
  return {
    id: 4,
    customer_id: 7,
    customer: 'Test Customer A',
    created_at: '2026-10-20T09:30:00Z',
    inputs: {
      pieces: '2',
      height_in: '9',
      width_in: '88',
      dim_v: '2',
      thickness_mm: '3',
      sell_per_kg: '200',
      loss_share: '0.3',
      density: '8.2',
      sheet_cost_per_kg: '86.37',
      scrap_per_kg: '33.41',
    },
    results: {
      total_weight_kg: '25.139562624',
      usable_weight_kg: '17.5976938368',
      loss_weight_kg: '7.5418687872',
      sell_value: '3519.53876736',
      material_cost: '2171.51',
      margin: '1348.03',
      est_scrap_value: '251.97',
      margin_incl_est_scrap: '1600.00',
    },
    note: 'Internal note about the job',
    converted_order_no: null,
    ...over,
  };
}

/** what an assistant receives: weights and the sell value only, no rates or density */
export function estimateAsAssistant(e: EstimateOut = estimate()): EstimateOut {
  const inputs = { ...e.inputs };
  delete inputs.density;
  delete inputs.sheet_cost_per_kg;
  delete inputs.scrap_per_kg;
  return {
    ...e,
    inputs,
    results: {
      total_weight_kg: e.results.total_weight_kg,
      usable_weight_kg: e.results.usable_weight_kg,
      loss_weight_kg: e.results.loss_weight_kg,
      sell_value: e.results.sell_value,
    },
  };
}

export function customerItem(over: Partial<CustomerListItem> = {}): CustomerListItem {
  return {
    id: 7,
    name: 'Test Customer A',
    phone: '000 111',
    place: 'Test Town',
    outstanding_paise: 95000,
    credit_paise: 30000,
    open_orders: 1,
    orders: 3,
    ...over,
  };
}

/** a customer as the API returns it; balances are distinct numbers so a netted figure would be visible */
export function customerDetail(over: Partial<CustomerDetail> = {}): CustomerDetail {
  return {
    id: 7,
    name: 'Test Customer A',
    phone: '000 111',
    place: 'Test Town',
    notes: null,
    invoiced_paise: 345000,
    collected_paise: 250000,
    outstanding_paise: 95000,
    credit_paise: 30000,
    refunded_paise: 0,
    forfeited_paise: 0,
    open_orders: [job()],
    recent_orders: [job(), job({ id: 4, order_no: 11, status: 'PAID', paid_paise: 100000, due_paise: 0 })],
    payments: [
      payment(),
      payment({ id: 2, job_id: null, order_no: null, amount_paise: 30000, paid_on: '2026-10-19' }),
    ],
    merged_into: null,
    ...over,
  };
}

export function dueItem(over: Partial<DueItem> = {}): DueItem {
  return {
    customer_id: 7,
    name: 'Test Customer A',
    phone: '000 111',
    outstanding_paise: 95000,
    credit_paise: 30000,
    oldest_due_date: '2026-10-05',
    open_orders: 2,
    ...over,
  };
}

/** a report summary with figures that are all different, so a mix-up between two tiles shows */
export function reportSummary(over: Partial<ReportSummary> = {}): ReportSummary {
  return {
    orders: 14,
    billed_paise: 123456700,
    collected_paise: 98765400,
    outstanding_now_paise: 2468000,
    credit_now_paise: 135000,
    paid_on_period_orders_paise: 100000000,
    due_on_period_orders_paise: 23456700,
    margin: 45678,
    scrap_sold: { weight_kg: 31.5, amount_paise: 780000 },
    est_unsold_scrap_value: 3210,
    est_scrap_weight_kg: 97.25,
    scrap_on_hand_kg: 64.75,
    profit: 53478,
    sheet_weight_kg: 800.5,
    income_paise: 123456700,
    paid_paise: 100000000,
    due_paise: 23456700,
    refunded_paise: 0,
    forfeited_paise: 0,
    ...over,
  };
}

export function seriesRow(over: Partial<ReportSeriesRow> = {}): ReportSeriesRow {
  return {
    period_start: '2026-10-19',
    period_end: '2026-10-26',
    orders: 3,
    billed_paise: 500000,
    collected_paise: 320000,
    margin: 1500,
    scrap_sold_paise: 100000,
    profit: 2500,
    ...over,
  };
}

/** 8 Monday-start weeks, each with its own numbers */
export function weeklySeries(): ReportSeriesRow[] {
  return Array.from({ length: 8 }, (_, i) => {
    const start = addDaysISO('2026-09-07', 7 * i);
    return seriesRow({
      period_start: start,
      period_end: addDaysISO(start, 7),
      orders: i + 1,
      billed_paise: (i + 1) * 100000,
      collected_paise: (i + 1) * 70000,
      profit: (i + 1) * 111,
    });
  });
}

export function dashboardOwner(over: Partial<DashboardOwner> = {}): DashboardOwner {
  return {
    today: { orders: 4, billed_paise: 650000, collected_paise: 210000 },
    month: reportSummary(),
    outstanding_total_paise: 2468000,
    credit_total_paise: 135000,
    rates_to_review: 3,
    series_weekly: weeklySeries(),
    recent_orders: [job(), job({ id: 6, order_no: 13, customer: 'Test Customer B', customer_id: 8 })],
    top_dues: [dueItem(), dueItem({ customer_id: 8, name: 'Test Customer B', outstanding_paise: 40000 })],
    ...over,
  };
}

/** what an assistant receives: today, outstanding, recent orders (masked) and top dues only */
export function dashboardAssistant(over: Partial<DashboardAssistant> = {}): DashboardAssistant {
  const o = dashboardOwner();
  return {
    today: o.today,
    outstanding_total_paise: o.outstanding_total_paise,
    recent_orders: o.recent_orders.map(asAssistant),
    top_dues: o.top_dues,
    ...over,
  };
}

export function scrapSale(over: Partial<ScrapSaleOut> = {}): ScrapSaleOut {
  return {
    id: 1,
    sold_on: '2026-10-21',
    weight_kg: 12.5,
    amount_paise: 40000,
    buyer: 'Test Buyer',
    note: null,
    voided: false,
    void_reason: null,
    ...over,
  };
}

export function reportDaily(over: Partial<ReportDaily> = {}): ReportDaily {
  return {
    date: '2026-10-21',
    summary: reportSummary(),
    orders: [job()],
    payments: [payment()],
    scrap_sales: [scrapSale()],
    ...over,
  };
}

export function settings(over: Partial<Settings> = {}): Settings {
  return {
    density: 7.9,
    business: { name: 'Test Workshop', address: '1 Test Road', phone: '000', quote_footer: 'Valid 7 days' },
    default_sheet_cost_per_kg: 70,
    default_scrap_per_kg: 33,
    thickness: [
      { id: 1, mm: 1 },
      { id: 2, mm: 2 },
    ],
    payment_modes: [
      { id: 1, name: 'Cash', active: true },
      { id: 2, name: 'UPI', active: true },
      { id: 3, name: 'Cheque', active: false },
    ],
    session_hours: 12,
    backup_dir: null,
    ...over,
  };
}

export function userOut(over: Partial<UserOut> = {}): UserOut {
  return {
    id: 2,
    username: 'assistant-test',
    role: 'assistant',
    active: true,
    created_at: '2026-10-01T05:00:00Z',
    ...over,
  };
}

export function auditItem(over: Partial<AuditItem> = {}): AuditItem {
  return {
    id: 1,
    at: '2026-10-21T06:30:00Z',
    user: 'owner-test',
    entity: 'job',
    entity_id: 5,
    action: 'update',
    before: { pieces: 2 },
    after: { pieces: 3 },
    changes: [{ field: 'pieces', before: 2, after: 3 }],
    ...over,
  };
}

export function backupItem(over: Partial<BackupItem> = {}): BackupItem {
  return {
    name: 'rinaaz-20261021-220000.db',
    created_at: '2026-10-21T16:30:00Z',
    size_bytes: 49152,
    sha256: 'abc',
    verified: true,
    schema_version: 3,
    ...over,
  };
}
