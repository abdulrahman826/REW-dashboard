import { useId, useState, type ReactNode } from 'react';

interface Props {
  title: string;
  /** one sentence read by screen readers instead of the drawing */
  summary: string;
  chart: ReactNode;
  /** the same data as a table; when given, a "Show as table" toggle appears and the table is always in the page */
  table?: ReactNode;
}

/** A chart with an accessible twin: the data table is in the page for screen readers and can be shown on screen. */
export function ChartCard({ title, summary, chart, table }: Props) {
  const id = useId();
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="card chart-card" aria-labelledby={`${id}-title`}>
      <div className="chart-head">
        <h3 id={`${id}-title`}>{title}</h3>
        {table ? (
          <button type="button" className="btn btn-quiet no-print" onClick={() => setAsTable((v) => !v)}>
            {asTable ? 'Show as chart' : 'Show as table'}
          </button>
        ) : null}
      </div>
      {!asTable ? (
        <div role="img" aria-label={summary} className="chart-box">
          {chart}
        </div>
      ) : null}
      {table ? <div className={asTable ? undefined : 'sr-only'}>{table}</div> : null}
    </section>
  );
}
