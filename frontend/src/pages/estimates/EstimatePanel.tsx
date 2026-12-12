import { useMemo } from 'react';
import { useCalcEstimate } from '../../api/hooks/estimates';
import type { EstimateRequest } from '../../api/types';
import { errorMessage } from '../../components/ErrorState';
import { Money } from '../../components/Money';
import { useDebouncedValue } from '../../lib/debounce';
import { formatKg } from '../../lib/format';

export const ESTIMATE_DELAY_MS = 250;

interface Props {
  /** what the form holds right now; null while it cannot be calculated yet */
  payload: EstimateRequest | null;
  isOwner: boolean;
  /** when set, nothing is requested and this is shown instead (assistant before the owner has set default rates) */
  blockedMessage?: string;
}

/**
 * The live results. Every number comes from `POST /calc/estimate` (nothing is computed here), 250 ms after the
 * last keystroke. Results are cached per request body, so a slow answer for older input can never replace the
 * answer for what is on screen now.
 */
export function EstimatePanel({ payload, isOwner, blockedMessage }: Props) {
  const wanted = blockedMessage ? null : payload;
  const key = wanted ? JSON.stringify(wanted) : '';
  const settledKey = useDebouncedValue(key, ESTIMATE_DELAY_MS);
  const settled = useMemo(
    () => (settledKey ? (JSON.parse(settledKey) as EstimateRequest) : null),
    [settledKey],
  );
  const calc = useCalcEstimate(settled);

  let body;
  if (blockedMessage) {
    body = (
      <p className="field-error" role="alert">
        {blockedMessage}
      </p>
    );
  } else if (!wanted) {
    body = (
      <p className="muted">
        Enter the pieces, both sides, the thickness and the sell price to see the result.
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
    const ownerRows = isOwner && r.margin !== undefined;
    body = (
      <>
        <dl className="details calc-figures">
          <dt>Number of sheets</dt>
          <dd className="num">{r.pieces}</dd>
          <dt>Weight per sheet</dt>
          <dd className="num" title={`${r.weight_per_sheet_kg} kg`}>
            {formatKg(r.weight_per_sheet_kg)}
          </dd>
          <dt>Total weight</dt>
          <dd className="num" title={`${r.total_weight_kg} kg`}>
            {formatKg(r.total_weight_kg)}
          </dd>
          <dt>Final weight</dt>
          <dd className="num" title={`${r.usable_weight_kg} kg`}>
            {formatKg(r.usable_weight_kg)}
          </dd>
          <dt>Waste weight</dt>
          <dd className="num" title={`${r.loss_weight_kg} kg`}>
            {formatKg(r.loss_weight_kg)}
          </dd>
          <dt>Sell value</dt>
          <dd className="num calc-amount">
            <Money rupees={r.sell_value} />
          </dd>
          {ownerRows ? (
            <>
              <dt>Material cost</dt>
              <dd className="num">
                <Money rupees={r.material_cost} />
              </dd>
              <dt>Margin</dt>
              <dd className="num">
                <Money rupees={r.margin} />
              </dd>
              <dt>Unsold scrap value (estimate)</dt>
              <dd className="num">
                <Money rupees={r.est_scrap_value} />
              </dd>
              <dt>Margin if the scrap is sold (estimate)</dt>
              <dd className="num">
                <Money rupees={r.margin_incl_est_scrap} />
              </dd>
            </>
          ) : null}
        </dl>
        <p className="hint">
          Total, final and waste weight are for all the sheets together. Final weight = total weight - waste;
          the sell value is the final weight times the price per kg.
        </p>
        {ownerRows ? (
          <p className="hint">
            Estimated scrap is not counted as profit until scrap is sold; it is a forecast, not money
            received.
          </p>
        ) : null}
      </>
    );
  }

  const stale = wanted !== null && (settledKey !== key || calc.isFetching);
  return (
    <section
      className={`card calc-panel${stale && calc.data ? ' stale' : ''}`}
      aria-label="Live results"
      aria-busy={stale}
    >
      <div className="calc-head">
        <h2>Live results</h2>
        <span className="muted" role="status">
          {stale ? 'Updating...' : ''}
        </span>
      </div>
      {body}
    </section>
  );
}
