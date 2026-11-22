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
  if (i.height_in === undefined || i.width_in === undefined) {
    // saved before the Height / Width change: the two sizes were typed as "Side A" and "Side B", meaning unknown
    return `Side A ${plain(i.side_a_in ?? '')} × Side B ${plain(i.side_b_in ?? '')} in (entered before the Height/Width change - check the sizes before ordering)`;
  }
  return `H ${plain(i.height_in)} × W ${plain(i.width_in)} in`;
}

export function sizeLine(e: EstimateOut): string {
  return `${sizeText(e)}, ${plain(e.inputs.thickness_mm)} mm × ${plain(e.inputs.pieces)}`;
}

/** The date an estimate was made, in the PC's local calendar, as DD-MMM-YYYY. */
export function estimateDate(e: EstimateOut): string {
  return formatDate(todayISO(new Date(e.created_at)));
}
