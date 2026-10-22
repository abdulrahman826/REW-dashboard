import type {
  CustomerDetail,
  CustomerListItem,
  DueItem,
  EstimateOut,
  JobDetail,
  JobOut,
  PaymentOut,
  Reference,
} from '../api/types';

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
      side_a_in: '9',
      side_b_in: '88',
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
