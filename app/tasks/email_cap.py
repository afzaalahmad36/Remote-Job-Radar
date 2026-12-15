"""The daily email count in Redis, so every worker counts the same day."""

import asyncio
from functools import lru_cache

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.tasks.celery_app import REDIS_CONNECT_TIMEOUT_SECONDS, REDIS_SOCKET_TIMEOUT_SECONDS

KEY_PREFIX = "email:sent:"
KEEP_SECONDS = 2 * 24 * 3600  # a day's count is only read on that day; the extra day is slack


class RedisDailyCounter:
    """redis-py is blocking, so each call runs in a worker thread, like the other Redis helpers."""

    def __init__(self, client: Redis) -> None:
        self._client = client

    async def increment(self, day: str) -> int:
        return await asyncio.to_thread(self._increment, KEY_PREFIX + day)

    def _increment(self, key: str) -> int:
        with self._client.pipeline() as pipeline:  # the count and its expiry, or neither
            pipeline.incr(key)
            pipeline.expire(key, KEEP_SECONDS)
            total, _ = pipeline.execute()
        return int(total)


@lru_cache
def redis_daily_counter_for(redis_url: str) -> RedisDailyCounter:
    return RedisDailyCounter(
        Redis.from_url(
            redis_url,
            socket_connect_timeout=REDIS_CONNECT_TIMEOUT_SECONDS,
            socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
            retry=Retry(NoBackoff(), 0),
        )
    )
