import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createReachability } from './reachability';

describe('reachability', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('ignores a single failure and goes down on the second in a row', () => {
    const r = createReachability({ probe: () => Promise.reject(new Error('down')) });
    r.noteFailure();
    expect(r.isUnreachable()).toBe(false);
    r.noteSuccess();
    r.noteFailure();
    expect(r.isUnreachable()).toBe(false); // the success reset the count
    r.noteFailure();
    expect(r.isUnreachable()).toBe(true);
  });

  it('probes while down and recovers by itself when the server answers', async () => {
    let up = false;
    const probe = vi.fn(() => (up ? Promise.resolve() : Promise.reject(new Error('down'))));
    const r = createReachability({ probe, intervalMs: 1000 });
    const seen = vi.fn();
    r.subscribe(seen);
    r.noteFailure();
    r.noteFailure();
    expect(seen).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(3000);
    expect(probe).toHaveBeenCalledTimes(3);
    expect(r.isUnreachable()).toBe(true);
    up = true;
    await vi.advanceTimersByTimeAsync(1000);
    expect(r.isUnreachable()).toBe(false);
    expect(seen).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(5000);
    expect(probe).toHaveBeenCalledTimes(4); // probing stopped
  });

  it('a successful request while down also clears it', () => {
    const r = createReachability({ probe: () => Promise.reject(new Error('down')) });
    r.noteFailure();
    r.noteFailure();
    r.noteSuccess();
    expect(r.isUnreachable()).toBe(false);
  });
});
