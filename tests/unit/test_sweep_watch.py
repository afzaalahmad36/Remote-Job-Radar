"""The line that says a sweep keeps failing. No Redis: the counts are a test double."""

import logging
from types import ModuleType
from typing import cast

import pytest
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import Settings
from app.tasks import embedding, jobs, matching, sweep_watch
from app.tasks.sweep_watch import (
    ALERT_AFTER,
    REPEAT_EVERY,
    STREAK_TTL_SECONDS,
    RedisFailureStreaks,
    watched,
)
from tests.fakes import FakeFailureStreaks

CANARY = "CANARY-in-the-error"


@pytest.fixture
def streaks(monkeypatch: pytest.MonkeyPatch) -> FakeFailureStreaks:
    fake = FakeFailureStreaks()
    monkeypatch.setattr(sweep_watch, "current_streaks", lambda: fake)
    return fake


def run(sweep: str = "sweep_matches", error: Exception | None = None) -> None:
    with watched(sweep):
        if error:
            raise error


def fail(times: int, sweep: str = "sweep_matches") -> None:
    for _ in range(times):
        with pytest.raises(ValueError, match=CANARY):  # the run's own error, unchanged
            run(sweep, ValueError(CANARY))


def errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def test_one_or_two_failures_are_not_reported(
    streaks: FakeFailureStreaks, caplog: pytest.LogCaptureFixture
) -> None:
    fail(ALERT_AFTER - 1)

    assert errors(caplog) == []


def test_the_third_failure_in_a_row_is_one_line_without_the_message(
    streaks: FakeFailureStreaks, caplog: pytest.LogCaptureFixture
) -> None:
    fail(ALERT_AFTER)

    assert errors(caplog) == ["Sweep sweep_matches has failed 3 times in a row (ValueError)"]
    assert CANARY not in caplog.text


def test_a_long_outage_repeats_the_line_now_and_then(
    streaks: FakeFailureStreaks, caplog: pytest.LogCaptureFixture
) -> None:
    fail(ALERT_AFTER + 2 * REPEAT_EVERY)

    assert [line.split()[4] for line in errors(caplog)] == ["3", "15", "27"]


def test_a_good_run_ends_the_streak(
    streaks: FakeFailureStreaks, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    fail(2)
    run()
    fail(2)

    assert errors(caplog) == []
    assert "works again" not in caplog.text  # nothing had been reported

    fail(1)
    run()
    assert "Sweep sweep_matches works again after 3 failed runs" in caplog.text


def test_each_sweep_is_counted_on_its_own(
    streaks: FakeFailureStreaks, caplog: pytest.LogCaptureFixture
) -> None:
    fail(2, "sweep_matches")
    fail(2, "sweep_extraction")

    assert errors(caplog) == []


@pytest.mark.parametrize("error", [RedisConnectionError(CANARY), OSError(CANARY)])
def test_a_count_that_cannot_be_kept_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    def unreachable() -> None:
        raise error

    monkeypatch.setattr(sweep_watch, "current_streaks", unreachable)

    run()  # a good run stays good
    with pytest.raises(KeyError):
        run(error=KeyError("the sweep's own error"))

    assert "Could not count runs of sweep sweep_matches" in caplog.text
    assert CANARY not in caplog.text


# Named, not imported as objects: touching a task makes Celery read the settings, which must not
# happen while tests are being collected (CI has no .env).
@pytest.mark.parametrize(
    ("module", "name"),
    [(jobs, "sweep_extraction"), (embedding, "sweep_embeddings"), (matching, "sweep_matches")],
    ids=["sweep_extraction", "sweep_embeddings", "sweep_matches"],
)
def test_every_sweep_task_is_watched(
    streaks: FakeFailureStreaks,
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    module: ModuleType,
    name: str,
) -> None:
    monkeypatch.setattr("app.tasks.celery_app.get_settings", lambda: settings)
    task = getattr(module, name)

    def broken() -> dict[str, int]:
        raise ValueError(CANARY)

    monkeypatch.setattr(module, f"run_{name}", broken)
    with pytest.raises(ValueError, match=CANARY):
        task()
    assert streaks.counts == {name: 1}

    monkeypatch.setattr(module, f"run_{name}", lambda: {"queued": 0})
    assert task() == {"queued": 0}
    assert streaks.counts == {}


class RecordingRedis:
    """Only what `RedisFailureStreaks` uses."""

    def __init__(self) -> None:
        self.commands: list[tuple[object, ...]] = []

    def pipeline(self) -> "RecordingRedis":
        return self

    def __enter__(self) -> "RecordingRedis":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def incr(self, key: str) -> None:
        self.commands.append(("incr", key))

    def expire(self, key: str, seconds: int) -> None:
        self.commands.append(("expire", key, seconds))

    def execute(self) -> list[object]:
        return [4, True]

    def getdel(self, key: str) -> bytes:
        self.commands.append(("getdel", key))
        return b"4"


def test_the_redis_count_expires_and_is_taken_away_by_a_good_run() -> None:
    client = RecordingRedis()
    store = RedisFailureStreaks(cast(Redis, client))

    assert store.add_failure("sweep_matches") == 4
    assert store.clear("sweep_matches") == 4

    key = "sweep:failures:sweep_matches"
    assert client.commands == [
        ("incr", key),
        ("expire", key, STREAK_TTL_SECONDS),
        ("getdel", key),
    ]
