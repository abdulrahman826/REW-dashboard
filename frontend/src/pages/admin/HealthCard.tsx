import { useSystemHealth } from '../../api/hooks/ledgers';
import { Badge } from '../../components/Badge';
import { formatBytes, formatDateTime } from '../../lib/format';

/** Owner only: is the safety net intact? Plain words, problems first, and what to do if something goes wrong. */
export function HealthCard() {
  const q = useSystemHealth();
  const h = q.data;
  if (!h) return null;
  return (
    <section className="card stack" aria-label="Safety check">
      <h2 className="section-title">
        Safety check{' '}
        {h.ok ? (
          <Badge tone="ok">ALL GOOD</Badge>
        ) : (
          <Badge tone={h.problems.some((p) => p.level === 'danger') ? 'danger' : 'warn'}>
            NEEDS ATTENTION
          </Badge>
        )}
      </h2>
      {h.problems.length > 0 ? (
        <ul className="plain" role="list">
          {h.problems.map((p) => (
            <li key={p.code} className={p.level === 'danger' ? 'banner banner-danger' : 'banner banner-warn'}>
              {p.message}
            </li>
          ))}
        </ul>
      ) : null}
      <ul className="plain">
        <li>
          Newest backup:{' '}
          {h.backup.newest ? (
            <>
              {formatDateTime(h.backup.newest.created_at)} ({h.backup.newest_age_hours} hours ago,{' '}
              {h.backup.count} kept)
            </>
          ) : (
            'none'
          )}
        </li>
        <li>
          Second copy:{' '}
          {h.second_copy.configured ? (
            <>
              {h.second_copy.folder}
              {h.second_copy.newest_present ? ' (up to date)' : ''}
            </>
          ) : (
            'not set up'
          )}
        </li>
        <li>
          Automatic backup after your changes: {h.automatic_backup.enabled ? 'on' : 'off'}
          {h.automatic_backup.last_at ? `, last at ${formatDateTime(h.automatic_backup.last_at)}` : ''}
        </li>
        <li>
          Disk: {h.disk.free_mb != null ? `${h.disk.free_mb} MB free` : 'unknown'} · Database:{' '}
          {h.database.size_bytes != null ? formatBytes(h.database.size_bytes) : 'unknown'}
        </li>
      </ul>
      <details>
        <summary>If something goes wrong</summary>
        <ol>
          <li>Your data is in one file on this computer and is not lost when the program stops.</li>
          <li>If the page does not open, start the program again (the start script, or log out and in).</li>
          <li>
            If it still does not start, run the status and diagnose scripts and send the report to your
            maintainer.
          </li>
          <li>
            If the data file is damaged, restore the newest backup with the restore script. You lose only what
            was entered after that backup.
          </li>
          <li>
            Keep a copy of the backups on a USB drive or another disk, and check this panel now and then.
          </li>
        </ol>
        <p className="muted">The one-page guide is in docs/IF_SOMETHING_GOES_WRONG.md.</p>
      </details>
    </section>
  );
}
