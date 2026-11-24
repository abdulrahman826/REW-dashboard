/** Phase 7 finance (owner only). Every amount is integer paise. */
export interface OperatingExpenses {
  salaries_paise: number;
  bonuses_paise: number;
  categories: { name: string; amount_paise: number }[];
  general_damage_paise: number;
  loss_on_cancelled_jobs_paise: number;
  stock_adjustments_paise: number;
  reclassification_paise: number;
  total_paise: number;
}
export interface Statement {
  start: string;
  end: string;
  revenue_paise: number;
  material_cost_paise: number;
  material_estimated_paise: number;
  direct_job_costs_paise: number;
  direct_expenses_paise: number;
  direct_damage_paise: number;
  gross_profit_paise: number;
  scrap_revenue_paise: number;
  other_income_paise: number;
  operating_expenses: OperatingExpenses;
  operating_profit_paise: number;
  owner_drawings_paise: number;
  retained_paise: number;
  provisional: boolean;
  provisional_reasons: string[];
  notes: string[];
}
export interface CashFlow {
  start: string;
  end: string;
  in: { customer_collections_paise: number; scrap_sales_paise: number; total_paise: number };
  out: {
    supplier_payments_paise: number;
    supplier_advances_paise: number;
    direct_job_costs_paise: number;
    operating_expenses_paise: number;
    salary_payments_paise: number;
    worker_advances_paise: number;
    customer_refunds_paise: number;
    owner_drawings_paise: number;
    total_paise: number;
  };
  net_paise: number;
  bridge: {
    operating_profit_paise: number;
    items: { label: string; amount_paise: number }[];
    total_paise: number;
    net_cash_paise: number;
    unreconciled_paise: number;
  };
}
export interface Balances {
  customer_dues_paise: number;
  customer_credit_paise: number;
  supplier_payable_paise: number;
  supplier_overdue_paise: number;
  supplier_advances_paise: number;
  salary_payable_paise: number;
  worker_advances_paise: number;
  unpaid_expenses_paise: number;
  stock_value_paise: number;
  stock_unpriced_units: number;
  work_in_progress_paise: number;
}
