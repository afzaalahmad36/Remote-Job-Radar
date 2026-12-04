"""Does Redis answer? Used by the readiness endpoint."""

import asyncio
from functools import lru_cache

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.services.readiness import CHECK_TIMEOUT_SECONDS, Check


@lru_cache
def redis_check_for(redis_url: str) -> Check:
    """A check that sends one PING. One client per process, and no retries: a probe reports what
    happens now, and the next probe is the retry."""
    client = Redis.from_url(
        redis_url,
        socket_connect_timeout=CHECK_TIMEOUT_SECONDS,
        socket_timeout=CHECK_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 0),
    )

    async def check() -> None:
        await asyncio.to_thread(client.ping)  # redis-py's sync client, off the event loop

    return check
