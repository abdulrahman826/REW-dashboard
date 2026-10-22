interface Props {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
  onLimitChange?: (limit: number) => void;
  limits?: number[];
}

export function Pagination({ total, limit, offset, onChange, onLimitChange, limits = [25, 50, 100] }: Props) {
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + limit, total);
  return (
    <nav className="pagination no-print" aria-label="Pagination">
      <span className="muted" aria-live="polite">
        {first}-{last} of {total}
      </span>
      {onLimitChange ? (
        <label className="pagination-size">
          Rows
          <select className="control" value={limit} onChange={(e) => onLimitChange(Number(e.target.value))}>
            {limits.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <button
        type="button"
        className="btn"
        disabled={offset <= 0}
        onClick={() => onChange(Math.max(0, offset - limit))}
      >
        Previous
      </button>
      <button
        type="button"
        className="btn"
        disabled={offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        Next
      </button>
    </nav>
  );
}
