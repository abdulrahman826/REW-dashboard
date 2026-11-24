import { useState } from 'react';
import { useBackups, useCreateBackup } from '../../api/hooks/admin';
import type { BackupItem } from '../../api/types';
import { Badge } from '../../components/Badge';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState, errorMessage } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { HealthCard } from './HealthCard';
import { Table, type Column } from '../../components/Table';
import { useToast } from '../../components/Toast';
import { downloadFile } from '../../lib/download';
import { formatBytes, formatDateTime } from '../../lib/format';

export default function BackupsPage() {
  const toast = useToast();
  const backups = useBackups();
  const create = useCreateBackup();
  const [downloading, setDownloading] = useState<string | null>(null);
  const [copyWarning, setCopyWarning] = useState<string | null>(null);

  const rows = [...(backups.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at));

  const backUp = () => {
    setCopyWarning(null);
    create.mutate(undefined, {
      onSuccess: (item) => {
        toast.success(`Backup ${item.name} created`);
        if (item.copy_error) setCopyWarning(`The backup was made, but ${item.copy_error}.`);
      },
      onError: (err) => toast.error(errorMessage(err)),
    });
  };

  const download = (name: string) => {
    setDownloading(name);
    downloadFile(`/backups/${encodeURIComponent(name)}/download`)
      .then((file) => toast.success(`Downloaded ${file}`))
      .catch((e: unknown) => toast.error(errorMessage(e)))
      .finally(() => setDownloading(null));
  };

  const columns: Column<BackupItem>[] = [
    { key: 'name', header: 'File', render: (b) => <span className="cell-wide">{b.name}</span> },
    {
      key: 'time',
      header: 'Made on',
      render: (b) => <span className="nowrap">{formatDateTime(b.created_at)}</span>,
    },
    { key: 'size', header: 'Size', numeric: true, render: (b) => formatBytes(b.size_bytes) },
    {
      key: 'verified',
      header: 'Integrity check',
      render: (b) =>
        b.verified ? <Badge tone="ok">VERIFIED</Badge> : <Badge tone="danger">NOT VERIFIED</Badge>,
    },
    {
      key: 'actions',
      header: <span className="sr-only">Actions</span>,
      render: (b) => (
        <button
          type="button"
          className="btn"
          disabled={downloading === b.name}
          aria-label={`Download ${b.name}`}
          onClick={() => download(b.name)}
        >
          {downloading === b.name ? 'Preparing...' : 'Download'}
        </button>
      ),
    },
  ];

  return (
    <>
      <PageHeader
        title="Backups"
        subtitle="A backup is a complete copy of all your data. Keep a copy off this computer (USB drive) now and then."
        actions={
          <button type="button" className="btn btn-primary" disabled={create.isPending} onClick={backUp}>
            {create.isPending ? 'Backing up...' : 'Back up now'}
          </button>
        }
      />
      <div className="stack">
        <HealthCard />
        {copyWarning ? (
          <div className="banner banner-warn" role="alert">
            {copyWarning}
          </div>
        ) : null}
        {backups.isError && !backups.data ? (
          <ErrorState
            error={backups.error}
            title="Could not load the backups"
            onRetry={() => void backups.refetch()}
          />
        ) : !backups.isPending && rows.length === 0 ? (
          <EmptyState title="No backups yet">Press Back up now to make the first one.</EmptyState>
        ) : (
          <Table
            caption="Backups"
            columns={columns}
            rows={rows}
            rowKey={(b) => b.name}
            loading={backups.isPending}
          />
        )}
        <RestoreSteps example={rows[0]?.name} />
      </div>
    </>
  );
}

function RestoreSteps({ example }: { example?: string }) {
  const file = example ?? '<backup file name>';
  return (
    <section className="card stack" aria-label="How to restore">
      <h2 className="section-title">How to restore</h2>
      <p>
        Restoring replaces all current data with the backup, so it is done on the shop computer with the app
        stopped. It cannot be done from this page.
      </p>
      <ol className="steps">
        <li>Make sure nobody is using RINAAZ, then stop the app (run stop.ps1).</li>
        <li>Open PowerShell in the RINAAZ folder on the shop computer.</li>
        <li>
          Run: <code className="code-block">restore.ps1 -Name {file}</code>
        </li>
        <li>Type RESTORE when asked to confirm. A safety copy of the current data is kept first.</li>
        <li>Start the app again and check your latest orders.</li>
      </ol>
      <p className="muted">Full instructions: docs/OPERATIONS.md</p>
    </section>
  );
}
