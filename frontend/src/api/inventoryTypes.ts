/** Phase 5 inventory. A worker's item rows have no cost keys (they are optional here). */
export interface InventoryItemOut {
  id: number;
  label: string;
  material_id: number;
  material: string | null;
  thickness_mm: number;
  length_in: number;
  width_in: number;
  kind: 'sheet' | 'offcut';
  on_hand: number;
  min_stock_qty: number | null;
  low: boolean;
  active: boolean;
  /** owner only */
  irregular?: boolean;
  unpriced_qty?: number;
  value_paise?: number;
  average_cost_paise?: number | null;
  movements?: MovementOut[];
}
export interface InventoryList {
  items: InventoryItemOut[];
  total: number;
  /** owner only */
  total_value_paise?: number;
}
export interface MovementOut {
  id: number;
  item_id: number;
  item: string | null;
  moved_on: string;
  type: string;
  qty: number;
  unit_cost_paise: number | null;
  total_cost_paise: number | null;
  cost_status: 'priced' | 'unpriced';
  reason: string | null;
  created_by: string | null;
}
export interface MaterialOut {
  id: number;
  name: string;
  density: number;
  kind: string;
  active: boolean;
}
export interface OpeningLine {
  item_id: number;
  item: string | null;
  qty: number;
  unit_cost_paise: number | null;
  priced: boolean;
  weight_kg: number | null;
  note: string | null;
}
export interface OpeningSession {
  id: number;
  count_date: string;
  status: 'draft' | 'finalized';
  note: string | null;
  finalized_at: string | null;
  lines: OpeningLine[];
}
export interface BillLineOut {
  id: number;
  item_id: number;
  item: string | null;
  billing_unit: 'kg' | 'sheet';
  billed_qty: number;
  unit_price: number;
  line_amount_paise: number;
  received_sheets: number;
  weight_calc_kg: number;
  weight_measured_kg: number | null;
  weight_basis: 'calculated' | 'measured';
  estimated_weight: boolean;
  allocated_charges_paise: number;
  landed_cost_paise: number;
  cost_per_sheet_paise: number;
}

export const MOVEMENT_LABEL: Record<string, string> = {
  opening: 'Opening stock',
  purchase: 'Purchase',
  purchase_reversal: 'Purchase voided',
  issue: 'Issued to an order',
  offcut_in: 'Offcut returned',
  adjust_plus: 'Found / added',
  adjust_minus: 'Removed',
  damage_job: 'Damaged (order)',
  damage_general: 'Damaged (write-off)',
  count_correction: 'Count correction',
  return_unused: 'Returned unused',
  reclass_out: 'Reclassified out',
  reclass_in: 'Reclassified in',
};

export interface ShortageOut {
  id: number;
  job_id: number;
  order_no?: number | null;
  item_id: number;
  item: string | null;
  issued_on: string;
  attempted_qty: number;
  covered_qty: number;
  shortage_qty: number;
  open_qty: number;
  note: string | null;
  /** owner only */
  resolutions?: {
    id: number;
    action: string;
    qty: number;
    unit_cost_paise: number | null;
    valuation_basis: string | null;
    reason: string;
    reverses_resolution_id: number | null;
  }[];
}
export interface CloseoutOut {
  id: number;
  job_id: number;
  status: 'provisional' | 'final';
  provisional: boolean;
  reasons: string[];
  needs_review: boolean;
  issued_weight_kg: number;
  finished_weight_kg: number;
  offcut_weight_kg: number;
  scrap_weight_kg: number;
  unaccounted_kg: number;
  unvalued_qty: number;
  /** owner only */
  issued_cost_paise?: number;
  offcut_value_paise?: number;
  material_cost_paise?: number;
}
export interface OffcutOut {
  id: number;
  item: string | null;
  job_id: number;
  length_in: number;
  width_in: number;
  irregular: boolean;
  weight_calc_kg: number | null;
  weight_measured_kg: number | null;
  weight_basis: 'calculated' | 'measured';
  provisional: boolean;
  provisional_reason: string | null;
  value_paise: number;
}
export interface JobMaterial {
  job_id: number;
  issued: { item_id: number; item: string | null; qty: number }[];
  shortages: ShortageOut[];
  open_shortage_qty: number;
  closeout: CloseoutOut | null;
  /** owner only */
  issued_cost_paise?: number;
  unpriced_qty?: number;
  damage_paise?: number;
  offcuts?: OffcutOut[];
}
export interface NeedsReview {
  open_shortages: number;
  provisional_offcuts: number;
  provisional_closeouts: number;
  total: number;
}
