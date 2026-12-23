/**
 * The only place JARVIS writes. A change is first described on screen as an `Action`; `perform` sends it, and it is
 * reached only from a "confirm" the person typed, said or clicked. The server checks permissions and values again.
 */
import { ApiError } from '../api/client';
import type { Get, Turn } from './assistant';

export type WritePath = '/payments' | '/inventory/adjustments';
export type Post = (path: WritePath, body: object, idempotencyKey: string) => Promise<unknown>;

export interface Action {
  path: WritePath;
  /** exactly what will be sent */
  body: object;
  /** one per card: however often it is sent, the server writes it once */
  key: string;
  /** said once it is saved */
  saved: string;
  link: { to: string; label: string };
  /** how things stand afterwards */
  after: (get: Get) => Promise<string[]>;
}

export const MAYBE_SAVED = 'The first try may already be saved: check before entering it again.';

/** `unsure`: an earlier try got no reply, so it may be saved already whatever this one says. */
export async function perform(action: Action, post: Post, get: Get, unsure = false): Promise<Turn> {
  try {
    await post(action.path, action.body, action.key);
  } catch (e) {
    // no reply, or the server failed part-way: it may or may not be saved, so keep the same key for a retry
    if (!(e instanceof ApiError) || e.status >= 500) {
      return {
        reply: {
          tone: 'error',
          text: 'I could not tell whether that was saved. Confirm again: it will not be recorded twice.',
          confirm: action,
        },
        pending: { choices: [], action, unsure: true },
      };
    }
    const why =
      e.status === 401
        ? 'Your session has ended. Please log in again.'
        : e.status === 403
          ? 'Your account is not allowed to do that.'
          : e.detail;
    return {
      reply: { tone: 'error', text: `${unsure ? MAYBE_SAVED : 'Nothing was saved.'} ${why}` },
      pending: null,
    };
  }
  // it is saved from here on, whatever happens to the follow-up read
  const details = await action.after(get).catch(() => []);
  return {
    reply: { tone: 'answer', text: action.saved, details, link: action.link },
    pending: null,
    saved: true,
  };
}
