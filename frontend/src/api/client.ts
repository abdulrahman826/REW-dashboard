/** The only place that talks to the backend. Same-origin `/api`, cookie session, JSON in and out. */
import { createReachability } from './reachability';

export const NETWORK_MESSAGE =
  'Cannot reach the server - check that the RINAAZ computer is on and you are on the shop network';
const TIMEOUT_MESSAGE = 'The server took too long to answer - check the shop network and try again';
const TIMEOUT_MS = 10_000;
const DOWNLOAD_TIMEOUT_MS = 60_000;
/** Creating a backup copies and verifies the whole database: slower than an ordinary request. */
export const BACKUP_TIMEOUT_MS = 60_000;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly retryAfter?: number;
  /** field name -> message, from the `errors` list of a 422 validation response */
  readonly fieldErrors?: Record<string, string>;
  constructor(status: number, detail: string, retryAfter?: number, fieldErrors?: Record<string, string>) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.retryAfter = retryAfter;
    this.fieldErrors = fieldErrors;
  }
}

export class NetworkError extends Error {
  readonly timedOut: boolean;
  constructor(timedOut = false) {
    super(timedOut ? TIMEOUT_MESSAGE : NETWORK_MESSAGE);
    this.name = 'NetworkError';
    this.timedOut = timedOut;
  }
}

// ---- 401 hook (AuthProvider registers it) ----
let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

// ---- reachability, for the "server unreachable" banner (two failures in a row; probes /api/health to recover) ----
const PROBE_TIMEOUT_MS = 4_000;
const reachability = createReachability({
  probe: async () => {
    await fetch('/api/health', {
      cache: 'no-store',
      credentials: 'same-origin',
      signal: AbortSignal.timeout(PROBE_TIMEOUT_MS),
    });
  },
});
export const networkStatus = {
  subscribe: reachability.subscribe,
  isUnreachable: reachability.isUnreachable,
};

export type Params = Record<string, string | number | boolean | null | undefined>;
export interface RequestOptions {
  /** false: a 401 is just an error (used by the session bootstrap). `/login` never redirects. */
  redirectOn401?: boolean;
  timeoutMs?: number;
  /** sent as the Idempotency-Key header: a retry with the same key never writes twice (money POSTs only) */
  idempotencyKey?: string;
}

function buildUrl(path: string, params?: Params): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value === undefined || value === null || value === '') continue;
    query.append(key, String(value));
  }
  const qs = query.toString();
  return `/api${path}${qs ? `?${qs}` : ''}`;
}

/**
 * Error body -> message + per-field messages. 422 from request validation is
 * `{detail: "<first problem>", errors: [{field, message}]}`; every other error is `{detail: "..."}`.
 */
function readError(body: unknown): { text: string; fields?: Record<string, string> } | null {
  if (typeof body !== 'object' || body === null) return null;
  const { detail, errors } = body as { detail?: unknown; errors?: unknown };
  const fields: Record<string, string> = {};
  if (Array.isArray(errors)) {
    for (const item of errors) {
      if (typeof item !== 'object' || item === null) continue;
      const { field, message } = item as { field?: unknown; message?: unknown };
      if (typeof field !== 'string' || typeof message !== 'string') continue;
      if (!(field in fields)) fields[field] = message; // the first message of a field wins
    }
  }
  const hasFields = Object.keys(fields).length > 0;
  if (typeof detail === 'string' && detail) return { text: detail, fields: hasFields ? fields : undefined };
  return null;
}

async function toApiError(res: Response): Promise<ApiError> {
  let parsed: ReturnType<typeof readError> = null;
  try {
    parsed = readError(await res.json());
  } catch {
    /* not JSON */
  }
  const retry = Number(res.headers.get('Retry-After'));
  const fallback = res.status >= 500 ? 'Server error - please try again' : `Request failed (${res.status})`;
  return new ApiError(
    res.status,
    parsed?.text ?? fallback,
    Number.isFinite(retry) && retry > 0 ? retry : undefined,
    parsed?.fields,
  );
}

async function send(
  method: string,
  path: string,
  params: Params | undefined,
  body: unknown,
  opts: RequestOptions,
) {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, opts.timeoutMs ?? TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(buildUrl(path, params), {
      method,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(opts.idempotencyKey ? { 'Idempotency-Key': opts.idempotencyKey } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch {
    reachability.noteFailure();
    throw new NetworkError(timedOut);
  } finally {
    clearTimeout(timer);
  }
  reachability.noteSuccess();
  if (!res.ok) {
    const error = await toApiError(res);
    if (res.status === 401 && path !== '/login' && opts.redirectOn401 !== false) onUnauthorized?.();
    throw error;
  }
  return res;
}

async function json<T>(
  method: string,
  path: string,
  params?: Params,
  body?: unknown,
  opts: RequestOptions = {},
): Promise<T> {
  const res = await send(method, path, params, body, opts);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** Filename from a Content-Disposition header (RFC 5987 `filename*` wins), or null. */
export function parseContentDisposition(header: string | null): string | null {
  if (!header) return null;
  const star = /filename\*\s*=\s*[^']*'[^']*'([^;]+)/i.exec(header);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1].trim());
    } catch {
      /* fall through to the plain form */
    }
  }
  const plain = /filename\s*=\s*(?:"([^"]*)"|([^;]+))/i.exec(header);
  const name = (plain?.[1] ?? plain?.[2] ?? '').trim();
  return name || null;
}

export const api = {
  get: <T>(path: string, params?: Params, opts?: RequestOptions) =>
    json<T>('GET', path, params, undefined, opts),
  post: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    json<T>('POST', path, undefined, body ?? {}, opts),
  put: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    json<T>('PUT', path, undefined, body ?? {}, opts),
  patch: <T>(path: string, body?: unknown, opts?: RequestOptions) =>
    json<T>('PATCH', path, undefined, body ?? {}, opts),
  delete: <T>(path: string, params?: Params, opts?: RequestOptions) =>
    json<T>('DELETE', path, params, undefined, opts),
  async download(path: string, params?: Params): Promise<{ blob: Blob; filename: string }> {
    const res = await send('GET', path, params, undefined, { timeoutMs: DOWNLOAD_TIMEOUT_MS });
    return {
      blob: await res.blob(),
      filename: parseContentDisposition(res.headers.get('Content-Disposition')) ?? 'download',
    };
  },
};
