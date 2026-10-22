import { ApiError } from '../api/client';

/** '45 seconds', '1 minute', '3 minutes' */
export function waitPhrase(seconds: number): string {
  if (seconds < 60) return `${Math.max(1, Math.ceil(seconds))} second${seconds <= 1 ? '' : 's'}`;
  const minutes = Math.ceil(seconds / 60);
  return `${minutes} minute${minutes === 1 ? '' : 's'}`;
}

/** What to tell the person when POST /login failed. */
export function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Wrong username or password.';
    if (error.status === 429) {
      return error.retryAfter
        ? `Too many failed attempts. Try again in ${waitPhrase(error.retryAfter)}.`
        : 'Too many failed attempts. Try again later.';
    }
  }
  return error instanceof Error ? error.message : 'Could not log in';
}
