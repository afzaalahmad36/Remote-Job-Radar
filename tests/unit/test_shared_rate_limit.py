"""Rate limits counted in Redis, and in memory when Redis cannot answer. No real Redis: a double
that knows the few sorted-set commands, and the port where nothing listens."""

import asyncio
import logging
import threading
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi import Request
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from app import api_deps
from app.core.exceptions import AuthenticationError, RateLimitError
from app.core.rate_limit import AttemptStoreUnavailable, RateLimiter, counting_failures, enforce
from app.models import User
from app.tasks.rate_limits import (
    KEY_PREFIX,
    PAUSE_SECONDS,
    RedisAttemptStore,
    redis_attempt_store_for,
)
from tests.fakes import UNREACHABLE_REDIS_URL, FakeAttemptStore

CANARY = "CANARY-in-the-redis-error"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeSortedSets:
    """Redis as far as `RedisAttemptStore` knows it. Commands of one pipeline run together."""

    def __init__(self) -> None:
        self.sets: dict[str, dict[str, float]] = {}
        self.expiry_ms: dict[str, int] = {}
        self.error: Exception | None = None
        self.zrem_error: Exception | None = None
        self.transactions = 0
        self._queued: list[Callable[[], object]] = []

    def pipeline(self) -> "FakeSortedSets":
        return self

    def __enter__(self) -> "FakeSortedSets":
        self._queued = []
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def zremrangebyscore(self, name: str, low: str, high: float) -> None:
        def run() -> int:
            entries = self.sets.setdefault(name, {})
            gone = [member for member, score in entries.items() if score <= high]
            for member in gone:
                del entries[member]
            return len(gone)

        self._queued.append(run)

    def zadd(self, name: str, mapping: dict[str, float]) -> None:
        self._queued.append(lambda: self.sets[name].update(mapping))

    def zcard(self, name: str) -> None:
        self._queued.append(lambda: len(self.sets[name]))

    def zrange(self, name: str, start: int, end: int, withscores: bool) -> None:
        def run() -> list[tuple[bytes, float]]:
            ordered = sorted(self.sets[name].items(), key=lambda item: item[1])
            return [(member.encode(), score) for member, score in ordered[start : end + 1]]

        self._queued.append(run)

    def pexpire(self, name: str, milliseconds: int) -> None:
        self._queued.append(lambda: self.expiry_ms.__setitem__(name, milliseconds))

    def execute(self) -> list[object]:
        if self.error:
            raise self.error
        self.transactions += 1
        return [command() for command in self._queued]

    def zpopmax(self, name: str) -> None:
        if self.error:
            raise self.error
        entries = self.sets.get(name, {})
        if entries:
            del entries[max(entries, key=lambda member: entries[member])]

    def zrem(self, name: str, member: str) -> None:
        if self.zrem_error:
            raise self.zrem_error
        del self.sets[name][member]


def store_on(
    redis: FakeSortedSets, clock: FakeClock, pause_clock: FakeClock | None = None
) -> RedisAttemptStore:
    return RedisAttemptStore(cast(Redis, redis), clock=clock, pause_clock=pause_clock or clock)


async def test_allows_up_to_the_limit_then_says_how_long_to_wait() -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    store = store_on(redis, clock)

    assert [await store.hit("k", 2, 60) for _ in range(2)] == [None, None]
    clock.now += 20

    assert await store.hit("k", 2, 60) == 40
    assert redis.expiry_ms == {KEY_PREFIX + "k": 60_000}  # an idle key goes away by itself


async def test_a_refused_attempt_is_not_counted() -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    store = store_on(redis, clock)
    await store.hit("k", 1, 60)
    for _ in range(5):
        clock.now += 10
        assert await store.hit("k", 1, 60) is not None

    clock.now += 10  # 60 s after the one attempt that counted

    assert await store.hit("k", 1, 60) is None
    assert len(redis.sets[KEY_PREFIX + "k"]) == 1


async def test_processes_share_the_count_and_keys_stay_apart() -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    first, second = store_on(redis, clock), store_on(redis, clock)

    await first.hit("login:1.1.1.1", 1, 60)

    assert await second.hit("login:1.1.1.1", 1, 60) is not None
    assert await second.hit("login:2.2.2.2", 1, 60) is None


async def test_a_refusal_stands_when_it_cannot_be_undone() -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    store = store_on(redis, clock)
    await store.hit("k", 1, 60)
    redis.zrem_error = RedisConnectionError(CANARY)

    assert await store.hit("k", 1, 60) is not None


async def test_after_a_failure_redis_is_left_alone_for_a_while(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    redis, clock = FakeSortedSets(), FakeClock()
    store = store_on(redis, clock)
    redis.error = RedisConnectionError(CANARY)

    for _ in range(3):  # fails once, then does not even try
        with pytest.raises(AttemptStoreUnavailable):
            await store.hit("k", 5, 60)
    redis.error = None
    with pytest.raises(AttemptStoreUnavailable):
        await store.hit("k", 5, 60)
    assert redis.transactions == 0

    clock.now += PAUSE_SECONDS
    assert await store.hit("k", 5, 60) is None

    messages = [r.getMessage() for r in caplog.records if r.name == "app.tasks.rate_limits"]
    assert messages == [
        "Rate limits are counted in this process only: Redis is unavailable (ConnectionError)",
        "Rate limits are shared through Redis again",
    ]
    assert CANARY not in caplog.text


async def test_a_long_outage_is_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    store = store_on(redis, clock)
    redis.error = RedisConnectionError(CANARY)

    for _ in range(3):
        with pytest.raises(AttemptStoreUnavailable):
            await store.hit("k", 5, 60)
        clock.now += PAUSE_SECONDS

    assert caplog.text.count("Redis is unavailable") == 1


async def test_an_unreachable_redis_is_unavailable_not_an_error() -> None:
    redis_attempt_store_for.cache_clear()
    store = redis_attempt_store_for(UNREACHABLE_REDIS_URL)

    with pytest.raises(AttemptStoreUnavailable):
        await store.hit("k", 5, 60)

    redis_attempt_store_for.cache_clear()


async def test_a_redis_that_hangs_is_given_up_on() -> None:
    release = threading.Event()

    class HangingRedis(FakeSortedSets):
        def execute(self) -> list[object]:
            release.wait(5)
            raise RedisConnectionError("released")

    store = RedisAttemptStore(cast(Redis, HangingRedis()), call_timeout=0.05)
    try:
        with pytest.raises(AttemptStoreUnavailable):
            await asyncio.wait_for(store.hit("k", 5, 60), 2)
    finally:
        release.set()


async def test_the_store_decides_while_it_answers() -> None:
    limiter, store = RateLimiter(max_attempts=1, window_seconds=30), FakeAttemptStore()
    await enforce(limiter, store, "k")

    with pytest.raises(RateLimitError) as error:
        await enforce(limiter, store, "k")

    assert error.value.headers == {"Retry-After": "30"}


async def test_this_process_counts_while_the_store_cannot() -> None:
    limiter, store = RateLimiter(max_attempts=2, window_seconds=30), FakeAttemptStore()
    store.down = True

    await enforce(limiter, store, "k")
    await enforce(limiter, store, "k")

    with pytest.raises(RateLimitError):
        await enforce(limiter, store, "k")


async def test_forgetting_takes_back_the_newest_attempt_only() -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    store = store_on(redis, clock)
    await store.hit("k", 2, 60)
    clock.now += 30
    await store.hit("k", 2, 60)

    await store.forget("k")

    assert list(redis.sets[KEY_PREFIX + "k"].values()) == [1000.0]
    await store.forget("never-seen")  # no error


async def test_forgetting_needs_redis_too() -> None:
    redis, clock = FakeSortedSets(), FakeClock()
    redis.error = RedisConnectionError(CANARY)

    with pytest.raises(AttemptStoreUnavailable):
        await store_on(redis, clock).forget("k")


@pytest.mark.parametrize("store_down", [False, True])
@pytest.mark.parametrize(
    ("outcome", "counted"),
    [(None, False), (AuthenticationError("no"), True), (OSError("database down"), False)],
    ids=["success", "wrong-credentials", "our-fault"],
)
async def test_only_wrong_credentials_use_up_the_limit(
    store_down: bool, outcome: Exception | None, counted: bool
) -> None:
    limiter, store = RateLimiter(max_attempts=1, window_seconds=60), FakeAttemptStore()
    store.down = store_down

    async def attempt() -> None:
        async with counting_failures(limiter, store, "k"):
            if outcome:
                raise outcome

    if outcome:
        with pytest.raises(type(outcome)):
            await attempt()
    else:
        await attempt()

    if counted:
        with pytest.raises(RateLimitError):
            await enforce(limiter, store, "k")
    else:
        await enforce(limiter, store, "k")


async def test_attempts_sent_together_cannot_pass_the_limit() -> None:
    limiter, store = RateLimiter(max_attempts=3, window_seconds=60), FakeAttemptStore()
    checked = 0

    async def guess() -> None:
        nonlocal checked
        async with counting_failures(limiter, store, "k"):
            await asyncio.sleep(0)  # all are in flight at once
            checked += 1
            raise AuthenticationError("no")

    results = await asyncio.gather(*(guess() for _ in range(10)), return_exceptions=True)

    assert checked == 3
    assert sum(isinstance(result, RateLimitError) for result in results) == 7


async def test_an_attempt_that_cannot_be_taken_back_stays_counted() -> None:
    limiter, store = RateLimiter(max_attempts=1, window_seconds=60), FakeAttemptStore()

    async with counting_failures(limiter, store, "k"):
        store.down = True  # the store goes away while the password is being checked

    assert store.counts == {"k": 1}


USER_ID = uuid.UUID(int=7)


@pytest.mark.parametrize(
    ("dependency", "limiter_name", "key"),
    [
        (api_deps.rate_limit_sync, "sync_rate_limiter", f"sync:{USER_ID}"),
        (api_deps.rate_limit_extract, "extract_rate_limiter", f"extract:{USER_ID}"),
        (api_deps.rate_limit_rescore, "rescore_rate_limiter", f"rescore:{USER_ID}"),
        (api_deps.rate_limit_cv, "cv_rate_limiter", f"cv:{USER_ID}"),
    ],
)
async def test_every_per_user_limit_is_counted_in_the_shared_store(
    dependency: Callable[[Request, User, FakeAttemptStore], Awaitable[None]],
    limiter_name: str,
    key: str,
) -> None:
    state = SimpleNamespace(**{limiter_name: RateLimiter(max_attempts=1, window_seconds=60)})
    request = cast(Request, SimpleNamespace(app=SimpleNamespace(state=state)))
    store = FakeAttemptStore()

    await dependency(request, cast(User, SimpleNamespace(id=USER_ID)), store)

    assert store.counts == {key: 1}
    with pytest.raises(RateLimitError):
        await dependency(request, cast(User, SimpleNamespace(id=USER_ID)), store)
