import { useState } from 'react';
import type { Params } from '../api/client';
import { downloadFile } from '../lib/download';
import { errorMessage } from './ErrorState';
import { useToast } from './Toast';

/** Owner-only "Export Excel": asks the API for the .xlsx with these filters and saves it under the server's filename. */
export function ExportButton({
  path,
  params,
  label = 'Export Excel',
  disabled,
}: {
  path: string;
  params?: Params;
  label?: string;
  disabled?: boolean;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      className="btn no-print"
      disabled={busy || disabled}
      onClick={() => {
        setBusy(true);
        downloadFile(path, params)
          .then((name) => toast.success(`Downloaded ${name}`))
          .catch((e: unknown) => toast.error(errorMessage(e)))
          .finally(() => setBusy(false));
      }}
    >
      {busy ? 'Preparing...' : label}
    </button>
  );
}
