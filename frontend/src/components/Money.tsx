import { formatRupees } from '../lib/format';

/** One money figure. Pass `paise` (integer) or `rupees`; nothing is rendered for a missing value. */
export function Money({ paise, rupees }: { paise?: number | null; rupees?: number | null }) {
  if (paise != null)
    return <span className={`num${paise < 0 ? ' neg' : ''}`}>{formatRupees(paise, 'paise')}</span>;
  if (rupees != null) return <span className={`num${rupees < 0 ? ' neg' : ''}`}>{formatRupees(rupees)}</span>;
  return null;
}
