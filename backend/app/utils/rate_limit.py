"""In-memory sliding window rate limiter."""

import threading
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    """Limit repeated failures per key within a time window.

    State is process-local. For multi-worker deployments a shared store
    (Redis or similar) is required later.
    """

    def __init__(self, max_attempts: int = 5, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        failures = self._failures[key]
        while failures and now - failures[0] >= self.window_seconds:
            failures.popleft()
        if not failures:
            self._failures.pop(key, None)
            return deque()
        return failures

    def is_blocked(self, key: str) -> tuple[bool, int]:
        """Return (blocked, retry_after_seconds)."""
        now = time.monotonic()
        with self._lock:
            failures = self._prune(key, now)
            if len(failures) < self.max_attempts:
                return False, 0
            retry_after = max(
                1, int(self.window_seconds - (now - failures[0])) + 1
            )
            return True, retry_after

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            failures = self._prune(key, now)
            failures.append(now)
            self._failures[key] = failures

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


login_rate_limiter = SlidingWindowRateLimiter(
    max_attempts=5, window_seconds=300
)

two_factor_rate_limiter = SlidingWindowRateLimiter(
    max_attempts=5, window_seconds=300
)
