import { api, type Params } from '../api/client';

/** Fetches a file from the API (owner exports, backups) and hands it to the browser's save dialog. */
export async function downloadFile(path: string, params?: Params): Promise<string> {
  const { blob, filename } = await api.download(path, params);
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return filename;
}
