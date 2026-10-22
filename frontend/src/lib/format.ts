/** Display formatting only. The UI never does money or weight arithmetic (every figure comes from the API). */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const rupeeWhole = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});
const rupeePaise = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const kgFormat = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 3, maximumFractionDigits: 3 });

/** `unit` says what `amount` is: whole 'rupees' (default) or integer 'paise'. Paise are shown only when non-zero. */
export function formatRupees(amount: number, unit: 'rupees' | 'paise' = 'rupees'): string {
  const rupees = unit === 'paise' ? amount / 100 : amount;
  const out = Number.isInteger(rupees) ? rupeeWhole.format(rupees) : rupeePaise.format(rupees);
  return out.replace('-₹0', '₹0');
}

/**
 * A money value shown as whole rupees, rounded half-up (the rule of bills and quotations). A decimal STRING is
 * rounded by its digits, so '1000.4999999999999999' is not pushed to 1001 by float conversion.
 */
export function formatRupeesWhole(value: string | number): string {
  const m = typeof value === 'string' ? /^(\d+)(?:\.(\d))?\d*$/.exec(value.trim()) : null;
  if (m) return rupeeWhole.format(Number(m[1]) + (Number(m[2] ?? 0) >= 5 ? 1 : 0));
  return rupeeWhole.format(Number(value));
}

export function formatKg(kg: number, withUnit = true): string {
  const out = kgFormat.format(kg).replace(/^-(0\.000)$/, '$1');
  return withUnit ? `${out} kg` : out;
}

/** 'YYYY-MM-DD' -> 'DD-MMM-YYYY' by string arithmetic, so no timezone can shift the day. */
export function formatDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return iso;
  const [year, month, day] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const probe = new Date(Date.UTC(year, month - 1, day));
  if (month < 1 || month > 12 || probe.getUTCMonth() !== month - 1 || probe.getUTCDate() !== day) return iso;
  return `${m[3]}-${MONTHS[month - 1]}-${m[1]}`;
}

const two = (n: number) => String(n).padStart(2, '0');

/** ISO-8601 timestamp (UTC) -> 'DD-MMM-YYYY HH:mm' in the PC's local time. */
export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${two(d.getDate())}-${MONTHS[d.getMonth()]}-${d.getFullYear()} ${two(d.getHours())}:${two(d.getMinutes())}`;
}

const NUMBER_SHAPE = /^(\d+|\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})+,\d{3})?(\.\d*)?$/;

export interface DecimalOptions {
  allowNegative?: boolean;
  /** maximum number of decimal places (0 = integers only) */
  decimals?: number;
}

/**
 * Typed text -> canonical decimal string ('1,234.5' -> '1234.5'), or null when it is not a number.
 * Works on the text only, so large values never pass through a float.
 */
export function parseDecimalInput(
  text: string,
  { allowNegative = false, decimals }: DecimalOptions = {},
): string | null {
  let s = text.trim();
  const negative = s.startsWith('-');
  if (negative) {
    if (!allowNegative) return null;
    s = s.slice(1);
  }
  if (!NUMBER_SHAPE.test(s) || !/\d/.test(s)) return null;
  const [intRaw = '', fracRaw = ''] = s.replace(/,/g, '').split('.');
  if (decimals !== undefined && fracRaw.length > decimals) return null;
  const int = intRaw.replace(/^0+(?=\d)/, '') || '0';
  const out = fracRaw ? `${int}.${fracRaw}` : int;
  return negative && /[1-9]/.test(out) ? `-${out}` : out;
}

/** File size: '812 B', '48.2 KB', '3.4 MB'. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i++;
  }
  return `${value.toFixed(1)} ${units[i]}`;
}
