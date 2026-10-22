import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { Link, useParams } from 'react-router-dom';
import { ApiError } from '../../api/client';
import { useEstimate } from '../../api/hooks/estimates';
import { useReference } from '../../api/hooks/reference';
import { ErrorState } from '../../components/ErrorState';
import { PrintButton } from '../../components/PrintButton';
import { Spinner } from '../../components/Spinner';
import { formatKg, formatRupees, formatRupeesWhole } from '../../lib/format';
import NotFound from '../NotFound';
import { estimateDate, plain, sizeText } from './estimateFormat';

/**
 * The printable quotation (D-10), outside the app layout. It reads only what a customer may see: the size,
 * thickness, pieces, the estimated (usable) weight, the sell price per kg and the sell value rounded to whole
 * rupees. Cost, margin, scrap, density, rates, the loss share and the internal note are never rendered, even
 * though the owner's copy of the estimate contains them.
 */
export default function Quotation() {
  useDocumentTitle('Quotation');
  const { id } = useParams();
  const estimateId = id !== undefined && /^\d+$/.test(id) && Number(id) > 0 ? Number(id) : null;
  const estimate = useEstimate(estimateId);
  const reference = useReference();

  if (estimateId === null) return <NotFound />;
  if (estimate.isPending || reference.isPending) return <Spinner label="Loading quotation" />;
  if (estimate.isError) {
    if (estimate.error instanceof ApiError && estimate.error.status === 404) return <NotFound />;
    return (
      <ErrorState
        error={estimate.error}
        title="Could not load this quotation"
        onRetry={() => void estimate.refetch()}
      />
    );
  }
  if (reference.isError) {
    return (
      <ErrorState
        error={reference.error}
        title="Could not load the business details"
        onRetry={() => void reference.refetch()}
      />
    );
  }
  const e = estimate.data;
  const business = reference.data.business;
  return (
    <main className="quote-page">
      <div className="quote-toolbar no-print">
        <Link to={`/estimates/${e.id}`} className="btn">
          Back to estimate
        </Link>
        <PrintButton label="Print" />
      </div>
      {!business.name ? (
        <div className="banner banner-warn no-print" role="status">
          The business name is not set, so the top of the quotation is empty. The owner can add it in
          Settings.
        </div>
      ) : null}

      <article className="quote-sheet" aria-label="Quotation">
        <header className="quote-head">
          {business.name ? <strong className="quote-business">{business.name}</strong> : null}
          {business.address ? <div>{business.address}</div> : null}
          {business.phone ? <div>{business.phone}</div> : null}
        </header>

        <h1 className="quote-title">Quotation</h1>
        <p className="quote-mark">Estimate - not an invoice</p>

        <div className="quote-meta">
          <p>
            Estimate no. <strong>{e.id}</strong>
          </p>
          <p>
            Date: <strong>{estimateDate(e)}</strong>
          </p>
          {e.customer ? (
            <p>
              Customer: <strong>{e.customer}</strong>
            </p>
          ) : null}
        </div>

        <table className="quote-table" aria-label="Quoted items" tabIndex={0}>
          <thead>
            <tr>
              <th scope="col">Size</th>
              <th scope="col">Thickness</th>
              <th scope="col" className="num">
                Pieces
              </th>
              <th scope="col" className="num">
                Estimated weight
              </th>
              <th scope="col" className="num">
                Price per kg
              </th>
              <th scope="col" className="num">
                Total
              </th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>{sizeText(e)}</td>
              <td>{plain(e.inputs.thickness_mm)} mm</td>
              <td className="num">{plain(e.inputs.pieces)}</td>
              <td className="num">{formatKg(Number(e.results.usable_weight_kg))}</td>
              <td className="num">{formatRupees(Number(e.inputs.sell_per_kg))}</td>
              <td className="num quote-total">{formatRupeesWhole(e.results.sell_value)}</td>
            </tr>
          </tbody>
        </table>
        <p className="quote-small">The total is rounded to whole rupees. Weights are estimates.</p>

        {business.quote_footer ? <p className="quote-footer">{business.quote_footer}</p> : null}
      </article>
    </main>
  );
}
