"""One clear line when a background sweep keeps failing.

A sweep is the safety net: it runs every few minutes and a single failure is normal (the next run
picks up). Several in a row mean work is silently piling up, so that gets its own ERROR line. The
count lives in Redis because a worker has several processes and any of them may run the sweep.

What is not noticed: a sweep that never runs (beat or the worker is down), and a run killed by the
hard time limit, which never reaches this code.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Protocol, cast

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.core.config import get_settings
from app.tasks.celery_app import REDIS_CONNECT_TIMEOUT_SECONDS, REDIS_SOCKET_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

KEY_PREFIX = "sweep:failures:"
ALERT_AFTER = 3  # failed runs in a row
REPEAT_EVERY = 12  # then again after this many more: hourly, at one run per five minutes
# A count that nothing has touched for a day belongs to an outage that is long over.
STREAK_TTL_SECONDS = 24 * 3600


class FailureStreaks(Protocol):
    def add_failure(self, sweep: str) -> int:
        """Count one more failed run; returns how many in a row that makes."""
        ...

    def clear(self, sweep: str) -> int:
        """Forget the count after a good run; returns what it was."""
        ...


class RedisFailureStreaks:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def add_failure(self, sweep: str) -> int:
        key = KEY_PREFIX + sweep
        with self._client.pipeline() as pipeline:  # both commands, or neither
            pipeline.incr(key)
            pipeline.expire(key, STREAK_TTL_SECONDS)
            count, _ = pipeline.execute()
        return int(count)

    def clear(self, sweep: str) -> int:
        previous = cast(bytes | None, self._client.getdel(KEY_PREFIX + sweep))
        return int(previous or 0)


@lru_cache
def _streaks_for(redis_url: str) -> RedisFailureStreaks:
    return RedisFailureStreaks(
        Redis.from_url(
            redis_url,
            socket_connect_timeout=REDIS_CONNECT_TIMEOUT_SECONDS,
            socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
            retry=Retry(NoBackoff(), 0),
        )
    )


def current_streaks() -> FailureStreaks:
    """Where the counts live. Tests replace this."""
    return _streaks_for(get_settings().redis_url)


def should_alert(count: int) -> bool:
    return count >= ALERT_AFTER and (count - ALERT_AFTER) % REPEAT_EVERY == 0


@contextmanager
def watched(sweep: str) -> Iterator[None]:
    """Wrap one run of a sweep. The run's own outcome is never changed: its error is raised as it
    was, and a count that cannot be kept is only a warning."""
    try:
        yield
    except Exception as error:  # whatever it was, the run failed (the error is raised again)
        count = _count(sweep, failed=True)
        if count is not None and should_alert(count):
            logger.error(
                "Sweep %s has failed %d times in a row (%s)", sweep, count, type(error).__name__
            )
        raise
    previous = _count(sweep, failed=False)
    if previous is not None and previous >= ALERT_AFTER:
        logger.info("Sweep %s works again after %d failed runs", sweep, previous)


def _count(sweep: str, *, failed: bool) -> int | None:
    try:
        streaks = current_streaks()
        return streaks.add_failure(sweep) if failed else streaks.clear(sweep)
    except (RedisError, OSError) as error:
        logger.warning("Could not count runs of sweep %s: %s", sweep, type(error).__name__)
        return None
