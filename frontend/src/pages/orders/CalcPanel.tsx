import { useMemo } from 'react';
import { useCalcOrder } from '../../api/hooks/orders';
import type { CalcOrderRequest } from '../../api/types';
import { errorMessage } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { useDebouncedValue } from '../../lib/debounce';
import { formatKg } from '../../lib/format';

export const CALC_DELAY_MS = 250;

interface Props {
  /** what the form holds right now; null while it cannot be calculated yet */
  payload: CalcOrderRequest | null;
  isOwner: boolean;
}

/**
 * The live calculation. Every number comes from `POST /calc/order` (nothing is computed here), 250 ms after the
 * last keystroke. Results are cached per request body, so a slow answer for older input can never replace the
 * answer for what is on screen now.
 */
export function CalcPanel({ payload, isOwner }: Props) {
  const key = payload ? JSON.stringify(payload) : '';
  const settledKey = useDebouncedValue(key, CALC_DELAY_MS);
  const settled = useMemo(
    () => (settledKey ? (JSON.parse(settledKey) as CalcOrderRequest) : null),
    [settledKey],
  );
  const calc = useCalcOrder(settled);

  let body;
  if (!payload) {
    body = (
      <p className="muted">
        Enter the size, thickness, pieces, measured weight and price to see the calculation.
      </p>
    );
  } else if (calc.isError && settledKey === key) {
    body = (
      <p className="field-error" role="alert">
        {errorMessage(calc.error)}
      </p>
    );
  } else if (!calc.data) {
    body = <p className="muted">Calculating...</p>;
  } else {
    const r = calc.data;
    body = (
      <>
        <dl className="details calc-figures">
          <dt>Sheet weight</dt>
          <dd className="num" title={`${r.sheet_weight_kg} kg`}>
            {formatKg(r.sheet_weight_kg)}
          </dd>
          <dt>Waste</dt>
          <dd className={`num${r.negative_waste ? ' neg' : ''}`} title={`${r.waste_kg} kg`}>
            {formatKg(r.waste_kg)}
          </dd>
          <dt>Amount</dt>
          <dd className="num calc-amount">
            <Money rupees={r.amount_rupees} /> <span className="muted">rounded</span>
          </dd>
          {isOwner && r.margin !== undefined ? (
            <>
              <dt>Sheet cost</dt>
              <dd className="num">
                <Money rupees={r.sheet_cost} />
              </dd>
              <dt>Margin</dt>
              <dd className="num">
                <Money rupees={r.margin} />
              </dd>
              <dt>Unsold scrap value (estimate)</dt>
              <dd className="num">
                <Money rupees={r.est_scrap_value} />
              </dd>
              <dt>Profit including unsold scrap</dt>
              <dd className="num">
                <Money rupees={r.excel_profit} />
              </dd>
            </>
          ) : null}
        </dl>
        {r.negative_waste ? (
          <p className="banner banner-warn" role="alert">
            Negative waste: the measured weight is more than the sheet weight. Check the size, thickness and
            weight.
          </p>
        ) : null}
        {isOwner && r.margin !== undefined ? (
          <p className="hint">
            Estimated scrap is not counted as profit until scrap is sold. Profit including unsold scrap is margin plus
            estimated scrap and is not used in any total.
          </p>
        ) : null}
      </>
    );
  }

  const stale = payload !== null && (settledKey !== key || calc.isFetching);
  return (
    <section
      className={`card calc-panel${stale && calc.data ? ' stale' : ''}`}
      aria-label="Live calculation"
      aria-busy={stale}
    >
      <div className="calc-head">
        <h2>Live calculation</h2>
        <span className="muted" role="status">
          {stale ? 'Updating...' : ''}
        </span>
      </div>
      {body}
    </section>
  );
}
