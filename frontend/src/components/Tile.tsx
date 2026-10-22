import type { ReactNode } from 'react';

interface Props {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  /** a help button (see HelpTip) shown next to the label */
  help?: ReactNode;
  /** skeleton instead of the value while the first response is on its way */
  loading?: boolean;
}

/** One figure with its label and a short note. The value is already formatted API data. */
export function Tile({ label, value, note, help, loading }: Props) {
  return (
    <section className="tile" aria-label={label} aria-busy={loading ? true : undefined}>
      <h3 className="tile-label">
        {label}
        {help}
      </h3>
      <p className="tile-value">
        {loading ? <span className="skeleton tile-skeleton" aria-hidden="true" /> : value}
      </p>
      {note ? <p className="muted tile-note">{note}</p> : null}
    </section>
  );
}
