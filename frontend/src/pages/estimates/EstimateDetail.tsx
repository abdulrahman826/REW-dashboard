import { useState, type ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { useEstimate } from '../../api/hooks/estimates';
import type { EstimateOut } from '../../api/types';
import { Badge } from '../../components/Badge';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { Spinner } from '../../components/Spinner';
import { formatKg, formatRupees } from '../../lib/format';
import { RemoveDialog } from '../ledgerUi';
import { ConfirmOrderDialog } from './ConfirmOrderDialog';
import NotFound from '../NotFound';
import { estimateDate, plain, sizeText } from './estimateFormat';
import { fractionToPercent } from './estimateModel';

const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <>
    <dt>{label}</dt>
    <dd className="num">{children}</dd>
  </>
);

/** A stored decimal string as money (formatting only): '3519.5387' -> ₹3,519.54, '200' -> ₹200. */
const money = (decimal: string) => formatRupees(Number(decimal));
const kg = (decimal: string) => <span title={`${decimal} kg`}>{formatKg(Number(decimal))}</span>;

export default function EstimateDetail() {
  const { id } = useParams();
  const estimateId = id !== undefined && /^\d+$/.test(id) && Number(id) > 0 ? Number(id) : null;
  const estimate = useEstimate(estimateId);

  if (estimateId === null) return <NotFound />;
  if (estimate.isPending) return <Spinner label="Loading estimate" />;
  if (estimate.isError) {
    if (estimate.error instanceof ApiError && estimate.error.status === 404) return <NotFound />;
    return (
      <ErrorState
        error={estimate.error}
        title="Could not load this estimate"
        onRetry={() => void estimate.refetch()}
      />
    );
  }
  return <Detail e={estimate.data} />;
}

function Detail({ e }: { e: EstimateOut }) {
  const { inputs: i, results: r } = e;
  const ownerInputs = i.sheet_cost_per_kg !== undefined || i.density !== undefined;
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const navigate = useNavigate();
  return (
    <>
      <PageHeader
        title={`Estimate #${e.id}`}
        subtitle={
          <>
            {e.customer ?? 'No customer'} · {estimateDate(e)}
          </>
        }
        actions={
          <>
            {e.converted_order_no == null ? (
              <>
                <button type="button" className="btn btn-primary" onClick={() => setConfirming(true)}>
                  Confirm order
                </button>
                <Link
                  to={`/orders/new?estimate=${e.id}`}
                  className="btn"
                  title="For work that is already finished and weighed: records the bill at once"
                >
                  Create order
                </Link>
                <button type="button" className="btn btn-quiet" onClick={() => setRemoving(true)}>
                  Delete estimate
                </button>
              </>
            ) : null}
            <Link to={`/print/quote/${e.id}`} className="btn">
              Print quotation
            </Link>
          </>
        }
      />

      <RemoveDialog
        open={removing}
        path={`/estimates/${e.id}/delete`}
        title="Delete this estimate"
        confirmLabel="Delete estimate"
        onClose={() => setRemoving(false)}
        onDone={() => navigate('/estimates')}
      >
        <p>
          Use this for an estimate made by mistake. It disappears from the lists; the history keeps who
          removed it and why.
        </p>
      </RemoveDialog>

      {e.converted_order_no != null ? (
        <div className="banner banner-info spaced" role="status">
          <Badge tone="ok">Converted to order #{e.converted_order_no}</Badge>
          <Link to={`/orders?q=${e.converted_order_no}`}>Open the order</Link>
          <span>An estimate has one live order. Cancel or delete that order to use the estimate again.</span>
        </div>
      ) : null}

      <div className="detail-grid spaced">
        <section className="card" aria-label="Inputs">
          <h2>Inputs</h2>
          <dl className="details">
            <Row label="Size">{sizeText(e)}</Row>
            <Row label="Thickness">{plain(i.thickness_mm)} mm</Row>
            <Row label="Pieces">{plain(i.pieces)}</Row>
            <Row label="Sell price per kg">{money(i.sell_per_kg)}</Row>
            <Row label="Loss share">{fractionToPercent(i.loss_share)} %</Row>
            {ownerInputs ? (
              <>
                {i.density !== undefined ? <Row label="Density">{plain(i.density)}</Row> : null}
                {i.sheet_cost_per_kg !== undefined ? (
                  <Row label="Sheet cost per kg">{money(i.sheet_cost_per_kg)}</Row>
                ) : null}
                {i.scrap_per_kg !== undefined ? (
                  <Row label="Scrap price per kg">{money(i.scrap_per_kg)}</Row>
                ) : null}
              </>
            ) : null}
          </dl>
        </section>

        <section className="card" aria-label="Results">
          <h2>Results</h2>
          <dl className="details">
            <Row label="Total weight">{kg(r.total_weight_kg)}</Row>
            <Row label="Usable weight">{kg(r.usable_weight_kg)}</Row>
            <Row label="Loss weight">{kg(r.loss_weight_kg)}</Row>
            <Row label="Sell value">{money(r.sell_value)}</Row>
            {r.margin !== undefined ? (
              <>
                {r.material_cost !== undefined ? (
                  <Row label="Material cost">{money(r.material_cost)}</Row>
                ) : null}
                <Row label="Margin">{money(r.margin)}</Row>
                {r.est_scrap_value !== undefined ? (
                  <Row label="Estimated scrap value (unrealized)">{money(r.est_scrap_value)}</Row>
                ) : null}
                {r.margin_incl_est_scrap !== undefined ? (
                  <Row label="Margin including estimated scrap (unrealized)">
                    {money(r.margin_incl_est_scrap)}
                  </Row>
                ) : null}
              </>
            ) : null}
          </dl>
          {r.margin !== undefined ? (
            <p className="hint">
              Estimated scrap is not counted as profit until scrap is sold; it is a forecast, not money
              received.
            </p>
          ) : null}
        </section>
      </div>

      <section className="card spaced" aria-label="Note">
        <h2>Note</h2>
        {e.note ? <p className="note-text">{e.note}</p> : <p className="muted">No note.</p>}
      </section>

      <ConfirmOrderDialog
        open={confirming}
        estimate={{ id: e.id, customer: e.customer, sellValue: Number(r.sell_value) }}
        onClose={() => setConfirming(false)}
      />
    </>
  );
}
