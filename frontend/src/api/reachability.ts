/**
 * "Is the server reachable?" as a tiny state machine. One failed request is a blip (the page shows its own
 * error); `failuresBeforeDown` failures in a row flip to unreachable, then the server is probed every
 * `intervalMs` until it answers, and any success (a request or a probe) flips back.
 */
export interface Reachability {
  subscribe(listener: () => void): () => void;
  isUnreachable(): boolean;
  noteFailure(): void;
  noteSuccess(): void;
}

export function createReachability(opts: {
  /** resolves when the server answers at all, rejects when it cannot be reached */
  probe: () => Promise<void>;
  failuresBeforeDown?: number;
  intervalMs?: number;
}): Reachability {
  const { probe, failuresBeforeDown = 2, intervalMs = 5000 } = opts;
  const listeners = new Set<() => void>();
  let failures = 0;
  let down = false;
  let timer: ReturnType<typeof setInterval> | undefined;

  const set = (value: boolean) => {
    if (down === value) return;
    down = value;
    listeners.forEach((l) => l());
  };
  const stopProbing = () => {
    clearInterval(timer);
    timer = undefined;
  };
  const noteSuccess = () => {
    failures = 0;
    stopProbing();
    set(false);
  };
  const noteFailure = () => {
    failures += 1;
    if (failures < failuresBeforeDown || timer !== undefined) return;
    set(true);
    timer = setInterval(() => void probe().then(noteSuccess, () => undefined), intervalMs);
  };
  return {
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    isUnreachable: () => down,
    noteFailure,
    noteSuccess,
  };
}
