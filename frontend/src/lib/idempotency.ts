import { useRef } from 'react';
import { NetworkError } from '../api/client';
import { errorMessage } from '../components/ErrorState';

export const LOST_REPLY_MESSAGE =
  'The server may have received this. Check the payments/orders list before saving again - pressing Save again is safe and will not create a duplicate.';

/** What to show when a money POST failed: the lost-reply advice for a network failure, else the error text. */
export function submitErrorMessage(error: unknown): string {
  return error instanceof NetworkError ? LOST_REPLY_MESSAGE : errorMessage(error);
}

/**
 * One Idempotency-Key per submission. Retrying the same unchanged body reuses the key (the server then replays
 * its first answer instead of writing again); any change to the body, or `reset()` after a success, gives a new one.
 */
export function useIdempotencyKey() {
  const current = useRef<{ key: string; fingerprint: string } | null>(null);
  return {
    keyFor(body: unknown): string {
      const fingerprint = JSON.stringify(body);
      if (current.current?.fingerprint !== fingerprint) {
        current.current = { key: crypto.randomUUID(), fingerprint };
      }
      return current.current.key;
    },
    reset(): void {
      current.current = null;
    },
  };
}
