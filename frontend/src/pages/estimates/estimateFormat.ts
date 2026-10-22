import type { EstimateOut } from '../../api/types';
import { todayISO } from '../../lib/dates';
import { formatDate } from '../../lib/format';

/** A stored decimal string for display: '9.0000' -> '9', '0.30' -> '0.3' (formatting only). */
export function plain(decimal: string): string {
  const n = Number(decimal);
  return Number.isFinite(n) ? String(n) : decimal;
}

export function sizeText(e: EstimateOut): string {
  const i = e.inputs;
  return `${plain(i.side_a_in)} × ${plain(i.side_b_in)} in`;
}

export function sizeLine(e: EstimateOut): string {
  return `${sizeText(e)}, ${plain(e.inputs.thickness_mm)} mm × ${plain(e.inputs.pieces)}`;
}

/** The date an estimate was made, in the PC's local calendar, as DD-MMM-YYYY. */
export function estimateDate(e: EstimateOut): string {
  return formatDate(todayISO(new Date(e.created_at)));
}
