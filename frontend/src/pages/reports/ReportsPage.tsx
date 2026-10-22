import { Link, useSearchParams } from 'react-router-dom';
import { useReport } from '../../api/hooks/reports';
import type { Granularity, ReportSummary } from '../../api/types';
import { ChartCard } from '../../components/ChartCard';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { ExportButton } from '../../components/ExportButton';
import { FormField } from '../../components/FormField';
import { PageHeader } from '../../components/PageHeader';
import { BilledCollectedChart, chartPoints } from '../../components/seriesCharts';
import { Select } from '../../components/Select';
import { Tabs } from '../../components/Tabs';
import { Tile } from '../../components/Tile';
import { addDaysISO, isISODate, isMonth } from '../../lib/dates';
import { formatDate } from '../../lib/format';
import { DailyLists, ROUNDING_FOOTER, SeriesTable, periodText, summaryFigures } from './ReportParts';
import {
  parseReportSearch,
  printHref,
  reportRange,
  toSearchParams,
  type ReportRange,
  type ReportState,
  type ReportTab,
} from './reportPeriod';

export default function ReportsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseReportSearch(searchParams);
  const update = (patch: Partial<ReportState>) => setSearchParams(toSearchParams({ ...state, ...patch }));
  const range = reportRange(state);

  const body = <ReportBody state={state} update={update} range={range} />;
  return (
    <>
      <PageHeader
        title="Reports"
        actions={
          <>
            <ExportButton
              path="/export/report.xlsx"
              params={
                range ? { start: range.start, end: range.end, granularity: range.granularity } : undefined
              }
              disabled={range === null}
            />
            {range ? (
              <Link className="btn" to={printHref(range)}>
                Print
              </Link>
            ) : (
              <button type="button" className="btn" disabled>
                Print
              </button>
            )}
          </>
        }
      />
      <Tabs
        label="Report period"
        value={state.tab}
        onChange={(tab) => update({ tab: tab as ReportTab })}
        tabs={[
          { id: 'daily', label: 'Daily', content: state.tab === 'daily' ? body : null },
          { id: 'weekly', label: 'Weekly', content: state.tab === 'weekly' ? body : null },
          { id: 'monthly', label: 'Monthly', content: state.tab === 'monthly' ? body : null },
          { id: 'custom', label: 'Custom range', content: state.tab === 'custom' ? body : null },
        ]}
      />
    </>
  );
}

function PeriodControls({
  state,
  update,
}: {
  state: ReportState;
  update: (p: Partial<ReportState>) => void;
}) {
  if (state.tab === 'daily')
    return (
      <FormField label="Day">
        {(p) => (
          <input
            {...p}
            className="control"
            type="date"
            value={state.date}
            onChange={(e) => isISODate(e.target.value) && update({ date: e.target.value })}
          />
        )}
      </FormField>
    );
  if (state.tab === 'weekly')
    return (
      <FormField label="Week starting" hint={`Seven days: up to ${formatDate(addDaysISO(state.week, 6))}`}>
        {(p) => (
          <input
            {...p}
            className="control"
            type="date"
            value={state.week}
            onChange={(e) => isISODate(e.target.value) && update({ week: e.target.value })}
          />
        )}
      </FormField>
    );
  if (state.tab === 'monthly')
    return (
      <FormField label="Month">
        {(p) => (
          <input
            {...p}
            className="control"
            type="month"
            value={state.month}
            onChange={(e) => isMonth(e.target.value) && update({ month: e.target.value })}
          />
        )}
      </FormField>
    );
  return (
    <div className="filter-grid">
      <FormField label="From date">
        {(p) => (
          <input
            {...p}
            className="control"
            type="date"
            value={state.from}
            max={state.to}
            onChange={(e) => isISODate(e.target.value) && update({ from: e.target.value })}
          />
        )}
      </FormField>
      <FormField label="To date">
        {(p) => (
          <input
            {...p}
            className="control"
            type="date"
            value={state.to}
            min={state.from}
            onChange={(e) => isISODate(e.target.value) && update({ to: e.target.value })}
          />
        )}
      </FormField>
      <FormField label="Group by">
        {(p) => (
          <Select
            {...p}
            value={state.gran}
            onChange={(v) => update({ gran: v as Granularity })}
            options={[
              { value: 'day', label: 'Day' },
              { value: 'week', label: 'Week' },
              { value: 'month', label: 'Month' },
            ]}
          />
        )}
      </FormField>
    </div>
  );
}

function Definitions() {
  return (
    <details className="card definitions">
      <summary>How these numbers are calculated</summary>
      <dl className="definition-list">
        <dt>Billed</dt>
        <dd>
          The total of the live orders dated in the period. A bill is billed even when nothing has been paid
          yet.
        </dd>
        <dt>Collected</dt>
        <dd>
          Payments actually recorded (not voided) with a payment date in the period. An unpaid bill adds
          nothing here.
        </dd>
        <dt>Outstanding now</dt>
        <dd>
          What customers still owe today across all orders, never below zero for a customer. It is not limited
          to the period.
        </dd>
        <dt>Customer credit now</dt>
        <dd>
          Money customers have paid that is not on any order. It is a separate figure and is never subtracted
          from outstanding.
        </dd>
        <dt>Margin on billed orders</dt>
        <dd>Billed amount minus the sheet cost of the orders billed in the period. Scrap is not included.</dd>
        <dt>Scrap sold (realized)</dt>
        <dd>Scrap sales you recorded with a sale date in the period.</dd>
        <dt>Estimated unsold scrap</dt>
        <dd>
          An estimate of the value of the scrap not yet sold. It is shown separately and is never added to
          profit.
        </dd>
        <dt>Profit</dt>
        <dd>Margin on the billed orders plus the scrap sold in the period.</dd>
      </dl>
      <p className="muted">{ROUNDING_FOOTER}.</p>
    </details>
  );
}

function SummaryTiles({ summary }: { summary: ReportSummary }) {
  return (
    <div className="tiles" aria-label="Summary">
      {summaryFigures(summary).map((f) => (
        <Tile key={f.key} label={f.label} value={f.value} note={f.note} />
      ))}
    </div>
  );
}

function TileSkeleton() {
  return (
    <div className="tiles" aria-hidden="true">
      {Array.from({ length: 6 }, (_, i) => (
        <Tile key={i} label="" value={null} loading />
      ))}
    </div>
  );
}

function ReportBody({
  state,
  update,
  range,
}: {
  state: ReportState;
  update: (p: Partial<ReportState>) => void;
  range: ReportRange | null;
}) {
  const { single, daily, summary, series } = useReport(range);
  const lastDay = range ? addDaysISO(range.end, -1) : '';
  const failed = (single ? [daily] : [summary, series]).find((q) => q.isError);
  const hasData = single ? daily.data !== undefined : summary.data !== undefined && series.data !== undefined;
  const firstLoad = single ? daily.isPending : summary.isPending || series.isPending;
  const summaryData = single ? daily.data?.summary : summary.data;
  const retry = () => void (single ? daily.refetch() : Promise.all([summary.refetch(), series.refetch()]));

  return (
    <div className="stack">
      <section className="card filters" aria-label="Period">
        <PeriodControls state={state} update={update} />
        {range ? (
          <p className="muted">
            Period: <strong>{periodText(range.start, lastDay)}</strong>
          </p>
        ) : (
          <div className="field-error" role="alert">
            The From date must not be after the To date
          </div>
        )}
      </section>

      <Definitions />

      {range === null ? null : failed && !hasData ? (
        <ErrorState error={failed.error} title="Could not load this report" onRetry={retry} />
      ) : (
        <div className="stack" aria-busy={firstLoad}>
          {summaryData ? <SummaryTiles summary={summaryData} /> : <TileSkeleton />}

          {single ? (
            daily.data ? (
              <DailyLists daily={daily.data} />
            ) : null
          ) : series.data ? (
            series.data.length === 0 ? (
              <EmptyState title="Nothing in this period" />
            ) : (
              <>
                <ChartCard
                  title={`Billed and collected by ${range.granularity}`}
                  summary={`Bar chart of billed and collected money for each ${range.granularity} of the period. The table below has the same figures.`}
                  chart={<BilledCollectedChart points={chartPoints(series.data, range.granularity)} />}
                />
                <div className="table-scroll" role="region" aria-label="Report table" tabIndex={0}>
                  <SeriesTable rows={series.data} granularity={range.granularity} />
                </div>
              </>
            )
          ) : null}
          {failed ? (
            <div className="banner banner-danger" role="alert">
              <span>Could not refresh the report: {failed.error.message}</span>
              <button type="button" className="btn" onClick={retry}>
                Retry
              </button>
            </div>
          ) : null}
          <p className="muted rounding-note">{ROUNDING_FOOTER}</p>
        </div>
      )}
    </div>
  );
}
