"""A pulse that proves the scheduler and a worker are both alive.

Beat sends `beat_heartbeat` every minute and a worker runs it, so the Redis key it writes exists
only while beat is scheduling AND a worker on the main queue is taking tasks.
`deploy/health-check.sh` reads that key from outside (a sweep or an ingest cannot report that it
never ran).

It does not touch the database and it is not part of `/api/v1/health/ready`: a stalled worker must
not make the API look down.
"""

import logging
import time
from functools import lru_cache
from typing import Protocol

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.core.config import get_settings
from app.tasks.celery_app import (
    HEARTBEAT_INTERVAL_SECONDS,
    REDIS_CONNECT_TIMEOUT_SECONDS,
    REDIS_SOCKET_TIMEOUT_SECONDS,
    celery_app,
)

logger = logging.getLogger(__name__)

# deploy/health-check.sh asks for exactly this key (a test keeps the two equal).
HEARTBEAT_KEY = "heartbeat:beat"
# Five missed beats: one lost message or a slow restart is not an alert, a stall is.
HEARTBEAT_TTL_SECONDS = 5 * HEARTBEAT_INTERVAL_SECONDS
HEARTBEAT_SOFT_TIME_LIMIT_SECONDS = 10
HEARTBEAT_HARD_TIME_LIMIT_SECONDS = 20


class HeartbeatStore(Protocol):
    def beat(self, key: str, value: str, ttl_seconds: int) -> None:
        """Write `value` at `key`, replacing it and restarting its expiry."""
        ...


class RedisHeartbeatStore:
    def __init__(self, client: Redis) -> None:
        self._client = client

    def beat(self, key: str, value: str, ttl_seconds: int) -> None:
        self._client.set(key, value, ex=ttl_seconds)


@lru_cache
def _store_for(redis_url: str) -> RedisHeartbeatStore:
    return RedisHeartbeatStore(
        Redis.from_url(
            redis_url,
            socket_connect_timeout=REDIS_CONNECT_TIMEOUT_SECONDS,
            socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
            retry=Retry(NoBackoff(), 0),
        )
    )


def current_store() -> HeartbeatStore:
    """Where the pulse is written. Tests replace this."""
    return _store_for(get_settings().redis_url)


def run_heartbeat(store: HeartbeatStore | None = None, now: float | None = None) -> int:
    """Write one pulse. The value is the time, for a person looking in Redis; only the key's
    existence is used. Returns the time written."""
    stamp = int(time.time() if now is None else now)
    (store or current_store()).beat(HEARTBEAT_KEY, str(stamp), HEARTBEAT_TTL_SECONDS)
    return stamp


@celery_app.task(
    name="beat_heartbeat",
    soft_time_limit=HEARTBEAT_SOFT_TIME_LIMIT_SECONDS,
    time_limit=HEARTBEAT_HARD_TIME_LIMIT_SECONDS,
)
def beat_heartbeat() -> int:
    """Celery task, run by beat every minute. If Redis is down the error is raised and shows as a
    failed task; the missing key is the alert, so nothing retries."""
    return run_heartbeat()
