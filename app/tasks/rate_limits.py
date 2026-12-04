"""Rate-limit attempts in Redis, so every API process counts the same ones.

One sorted set per key holds the times of the attempts still inside the window (a sliding window,
like the in-memory limiter). Keys hold a user id, a client address or a keyed digest of an email,
and expire with the window.

When Redis cannot answer, the store says so and then stays quiet for a few seconds, so that an
outage costs one slow request now and then instead of a timeout on every sign-in.
"""

import asyncio
import logging
import math
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from functools import lru_cache
from typing import cast

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.core.rate_limit import AttemptStoreUnavailable

logger = logging.getLogger(__name__)

KEY_PREFIX = "ratelimit:"
SOCKET_TIMEOUT_SECONDS = 0.5  # a request is waiting for this answer
CALL_TIMEOUT_SECONDS = 1.0  # connecting and both round trips together
PAUSE_SECONDS = 10.0  # after a failure, do not ask Redis again for this long


class RedisAttemptStore:
    """redis-py is a blocking library, so each call runs in a worker thread (`asyncio.to_thread`)
    under an overall deadline."""

    def __init__(
        self,
        client: Redis,
        clock: Callable[[], float] = time.time,  # shared by processes, unlike a monotonic clock
        pause_clock: Callable[[], float] = time.monotonic,
        call_timeout: float = CALL_TIMEOUT_SECONDS,
    ) -> None:
        self._client = client
        self._clock = clock
        self._pause_clock = pause_clock
        self._call_timeout = call_timeout
        self._paused_until: float | None = None  # None: the last call worked

    async def hit(self, key: str, max_attempts: int, window_seconds: float) -> float | None:
        return await self._call(
            lambda: self._record(KEY_PREFIX + key, max_attempts, window_seconds)
        )

    async def forget(self, key: str) -> None:
        # The newest entry. If others arrived meanwhile, the count still goes down by exactly one.
        await self._call(lambda: self._client.zpopmax(KEY_PREFIX + key))

    async def _call[Answer](self, command: Callable[[], Answer]) -> Answer:
        if self._paused_until is not None and self._pause_clock() < self._paused_until:
            raise AttemptStoreUnavailable("the shared store failed a moment ago")
        try:
            answer = await asyncio.wait_for(asyncio.to_thread(command), self._call_timeout)
        except (RedisError, OSError, TimeoutError) as error:
            self._failed(error)
            raise AttemptStoreUnavailable("the shared store is unavailable") from error
        self._recovered()
        return answer

    def _record(self, name: str, max_attempts: int, window_seconds: float) -> float | None:
        now = self._clock()
        member = uuid.uuid4().hex
        # A transaction (MULTI/EXEC): no other client's command runs in between, so attempts
        # arriving together each see a different count and none slips past the limit.
        with self._client.pipeline() as pipeline:
            pipeline.zremrangebyscore(name, "-inf", now - window_seconds)
            pipeline.zadd(name, {member: now})
            pipeline.zcard(name)
            pipeline.zrange(name, 0, 0, withscores=True)
            pipeline.pexpire(name, math.ceil(window_seconds * 1000))
            _, _, count, oldest, _ = pipeline.execute()
        if cast(int, count) <= max_attempts:
            return None
        with suppress(RedisError, OSError):  # the refusal stands even if this cannot be undone
            self._client.zrem(name, member)  # a refused attempt does not count
        oldest_time = cast(list[tuple[bytes, float]], oldest)[0][1]
        return oldest_time + window_seconds - now

    def _failed(self, error: Exception) -> None:
        if self._paused_until is None:  # once per outage
            logger.warning(
                "Rate limits are counted in this process only: Redis is unavailable (%s)",
                type(error).__name__,
            )
        self._paused_until = self._pause_clock() + PAUSE_SECONDS

    def _recovered(self) -> None:
        if self._paused_until is not None:
            logger.info("Rate limits are shared through Redis again")
            self._paused_until = None


@lru_cache
def redis_attempt_store_for(redis_url: str) -> RedisAttemptStore:
    """One client per process. No retries: the in-memory limiter is the fallback."""
    return RedisAttemptStore(
        Redis.from_url(
            redis_url,
            socket_connect_timeout=SOCKET_TIMEOUT_SECONDS,
            socket_timeout=SOCKET_TIMEOUT_SECONDS,
            retry=Retry(NoBackoff(), 0),
        )
    )
