import { useDocumentTitle } from '../../lib/useDocumentTitle';
import { Link, useSearchParams } from 'react-router-dom';
import { useReport } from '../../api/hooks/reports';
import { useReference } from '../../api/hooks/reference';
import type { Granularity } from '../../api/types';
import { ErrorState } from '../../components/ErrorState';
import { PrintButton } from '../../components/PrintButton';
import { Spinner } from '../../components/Spinner';
import { addDaysISO, isISODate, todayISO } from '../../lib/dates';
import { formatDate } from '../../lib/format';
import { DailyLists, ROUNDING_FOOTER, SeriesTable, SummaryTable, periodText } from './ReportParts';
import type { ReportRange } from './reportPeriod';

/** `/print/report?start&end&granularity` -> the API range, or null when the link is not valid. */
export function printRange(sp: URLSearchParams): ReportRange | null {
  const start = sp.get('start') ?? '';
  const end = sp.get('end') ?? '';
  const g = sp.get('granularity') ?? 'day';
  const granularity: Granularity | null = g === 'day' || g === 'week' || g === 'month' ? g : null;
  if (!isISODate(start) || !isISODate(end) || end <= start || granularity === null) return null;
  return { start, end, granularity };
}

/**
 * Printable report (outside the app layout): business header, period, the summary figures, the series table
 * (or, for one day, that day's orders, payments and scrap sales) and the rounding footer. The numbers come from
 * the same API calls and the same table components as the Reports screen.
 */
export default function ReportPrint() {
  useDocumentTitle('Business report');
  const [searchParams] = useSearchParams();
  const range = printRange(searchParams);
  const reference = useReference();
  const { single, daily, summary, series } = useReport(range);

  if (range === null)
    return (
      <main className="quote-page">
        <div className="state-box" role="alert">
          <h1>This report link is not valid</h1>
          <p>It needs a start date, an end date after it and a grouping of day, week or month.</p>
          <Link className="btn" to="/reports">
            Back to Reports
          </Link>
        </div>
      </main>
    );

  const queries = single ? [daily] : [summary, series];
  const failed = queries.find((q) => q.isError);
  if (failed)
    return (
      <ErrorState
        error={failed.error}
        title="Could not load this report"
        onRetry={() => void Promise.all(queries.map((q) => q.refetch()))}
      />
    );
  if (reference.isError)
    return (
      <ErrorState
        error={reference.error}
        title="Could not load the business details"
        onRetry={() => void reference.refetch()}
      />
    );
  const summaryData = single ? daily.data?.summary : summary.data;
  if (!reference.data || !summaryData || (!single && !series.data) || (single && !daily.data))
    return <Spinner label="Loading report" />;

  const business = reference.data.business;
  const lastDay = addDaysISO(range.end, -1);
  const back = new URLSearchParams();
  back.set('tab', 'custom');
  back.set('from', range.start);
  back.set('to', lastDay);
  back.set('gran', range.granularity);

  return (
    <main className="quote-page statement-page">
      <div className="quote-toolbar no-print">
        <Link to={`/reports?${back.toString()}`} className="btn">
          Back to Reports
        </Link>
        <PrintButton label="Print" />
      </div>
      {!business.name ? (
        <div className="banner banner-warn no-print" role="status">
          The business name is not set, so the top of the report is empty. The owner can add it in Settings.
        </div>
      ) : null}

      <article className="quote-sheet" aria-label="Report">
        <header className="quote-head">
          {business.name ? <strong className="quote-business">{business.name}</strong> : null}
          {business.address ? <div>{business.address}</div> : null}
          {business.phone ? <div>{business.phone}</div> : null}
        </header>

        <h1 className="quote-title">Business report</h1>
        <div className="quote-meta">
          <p>
            Period: <strong>{periodText(range.start, lastDay)}</strong>
          </p>
          <p>
            Printed on <strong>{formatDate(todayISO())}</strong>
          </p>
        </div>

        <h2 className="statement-heading">Summary</h2>
        <SummaryTable summary={summaryData} />

        {single && daily.data ? (
          <DailyLists daily={daily.data} links={false} className="quote-table" />
        ) : series.data ? (
          <>
            <h2 className="statement-heading">By {range.granularity}</h2>
            <SeriesTable rows={series.data} granularity={range.granularity} className="quote-table" />
          </>
        ) : null}

        <p className="quote-small">
          Estimated unsold scrap is an estimate and is not counted in profit. Outstanding, customer credit and
          scrap on hand are today&apos;s totals, not limited to the period.
        </p>
        <p className="quote-small">{ROUNDING_FOOTER}</p>
      </article>
    </main>
  );
}
