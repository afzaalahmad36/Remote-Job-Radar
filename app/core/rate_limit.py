"""Rate limits: counted in a store all API processes share, and in this process's memory when
that store cannot answer. The Redis store is in app/tasks/rate_limits.py."""

import math
import time
from collections import deque
from collections.abc import Callable
from typing import Protocol

from app.core.exceptions import RateLimitError

_SWEEP_THRESHOLD = 10_000  # when this many keys are tracked, drop the idle ones


class RateLimiter:
    """Sliding-window limiter: at most `max_attempts` calls per key within `window_seconds`.

    It holds the two numbers of one limit, and counts in this process's memory. `enforce` uses
    that count only while the shared store is unavailable.
    """

    def __init__(
        self,
        max_attempts: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> None:
        """Record one attempt for `key`, or raise RateLimitError if it is over the limit."""
        now = self._clock()
        if len(self._hits) >= _SWEEP_THRESHOLD:
            self._sweep(now)
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window_seconds:
            hits.popleft()  # forget attempts that have left the window
        if len(hits) >= self.max_attempts:
            raise _refusal(hits[0] + self.window_seconds - now)
        hits.append(now)

    def _sweep(self, now: float) -> None:
        cutoff = now - self.window_seconds
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            del self._hits[key]


class AttemptStoreUnavailable(Exception):
    """The shared store cannot count this attempt right now."""


class AttemptStore(Protocol):
    async def hit(self, key: str, max_attempts: int, window_seconds: float) -> float | None:
        """Record one attempt. None means it is allowed; a number means it is refused (and not
        counted), and is how many seconds pass before one would be allowed.

        Raises:
            AttemptStoreUnavailable: nothing could be counted.
        """
        ...


async def enforce(limiter: RateLimiter, store: AttemptStore, key: str) -> None:
    """Count one attempt for `key` against `limiter`'s numbers, or raise RateLimitError.

    If the store is unavailable, this process counts by itself: a limit that is weaker for a while
    is better than nobody being able to sign in.
    """
    try:
        wait = await store.hit(key, limiter.max_attempts, limiter.window_seconds)
    except AttemptStoreUnavailable:
        limiter.check(key)
        return
    if wait is not None:
        raise _refusal(wait)


def _refusal(wait_seconds: float) -> RateLimitError:
    return RateLimitError(max(math.ceil(wait_seconds), 1))
