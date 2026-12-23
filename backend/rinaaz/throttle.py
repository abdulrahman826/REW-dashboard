"""Failed-login throttle (D-13): `limit` failures within `window_s` lock a key until enough of them have expired.
Keys are (username.lower(), client ip). Thread-safe; memory is bounded by `max_keys`."""
import math
import threading
import time
from collections import deque


class LoginThrottle:
    def __init__(self, limit: int = 5, window_s: int = 600, clock=time.monotonic, max_keys: int = 10_000):
        self.limit, self.window_s, self.clock, self.max_keys = limit, window_s, clock, max_keys
        self._failures: dict[tuple, deque] = {}
        self._lock = threading.RLock()

    def _live(self, key, now) -> deque | None:
        """The key's failures still inside the window (expired ones dropped; an empty key is forgotten)."""
        fails = self._failures.get(key)
        if fails is None:
            return None
        while fails and fails[0] <= now - self.window_s:
            fails.popleft()
        if not fails:
            del self._failures[key]
            return None
        return fails

    def retry_after(self, key) -> int | None:
        """Whole seconds until `key` may try again, or None when it is not locked."""
        with self._lock:
            now = self.clock()
            fails = self._live(key, now)
            if fails is None or len(fails) < self.limit:
                return None
            return max(1, math.ceil(fails[-self.limit] + self.window_s - now))

    def fail(self, key) -> bool:
        """Record a failure; True when this failure locks the key. Attempts refused while locked are not recorded."""
        with self._lock:
            now = self.clock()
            if key not in self._failures and len(self._failures) >= self.max_keys:
                for k in list(self._failures):
                    self._live(k, now)
                if len(self._failures) >= self.max_keys:   # ponytail: evicts the oldest key; a flood of fake names can
                    del self._failures[next(iter(self._failures))]  # push a real one out - fine on a LAN
            fails = self._live(key, now)
            if fails is None:
                fails = self._failures[key] = deque()
            fails.append(now)
            return len(fails) >= self.limit

    def attempt(self, key) -> int | None:
        """Count an attempt BEFORE its password is checked, so guesses sent together cannot all slip in under the limit.
        Returns the seconds to wait when `key` is locked (nothing is counted then); `clear` it when the password was right."""
        with self._lock:
            wait = self.retry_after(key)
            if wait is None:
                self.fail(key)
            return wait

    def clear(self, key) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def size(self) -> int:
        return len(self._failures)
