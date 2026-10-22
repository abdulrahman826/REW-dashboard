/** The PC's local calendar date as 'YYYY-MM-DD' (what the API expects for order/payment dates). */
export function todayISO(now: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** Remaining time as a short phrase: '3 h 5 min', '12 min', 'less than a minute'. */
export function formatRemaining(ms: number): string {
  if (ms <= 0) return 'expired';
  const minutes = Math.ceil(ms / 60_000);
  if (ms < 60_000) return 'less than a minute';
  const h = Math.floor(minutes / 60);
  return h > 0 ? `${h} h ${minutes % 60} min` : `${minutes} min`;
}

/** 'YYYY-MM-DD' plus n calendar days, by UTC arithmetic so no timezone or DST can shift the day. */
export function addDaysISO(iso: string, days: number): string {
  const [y = 0, m = 1, d = 1] = iso.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** true for a real calendar date written 'YYYY-MM-DD' */
export function isISODate(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  return addDaysISO(text, 0) === text;
}

/** The Monday on or before 'YYYY-MM-DD' (UTC arithmetic, no timezone shifts). */
export function mondayOf(iso: string): string {
  const [y = 0, m = 1, d = 1] = iso.split('-').map(Number);
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay(); // 0 = Sunday
  return addDaysISO(iso, -((weekday + 6) % 7));
}

/** true for 'YYYY-MM' naming a real month */
export function isMonth(text: string): boolean {
  return /^\d{4}-(0[1-9]|1[0-2])$/.test(text);
}

/** 'YYYY-MM' -> the first day of that month and of the next, i.e. the API range `start <= date < end`. */
export function monthRange(month: string): { start: string; end: string } {
  const [y = 0, m = 1] = month.split('-').map(Number);
  const next = m === 12 ? `${y + 1}-01` : `${y}-${String(m + 1).padStart(2, '0')}`;
  return { start: `${month}-01`, end: `${next}-01` };
}
