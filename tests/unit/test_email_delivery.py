"""Sending one email: the daily cap, the failure kinds, and what is written to the log."""

import logging
from datetime import UTC, datetime

import pytest

from app.email.base import EmailError, EmailMessage, FailureKind, Purpose
from app.services.email_delivery import Delivery, deliver
from app.tasks.email_cap import KEEP_SECONDS, KEY_PREFIX, RedisDailyCounter
from tests.fakes import FakeDailyCounter, FakeMailer

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
TO = "ann@example.com"


def message(body: str = "Open https://x.example/reset-password#token=T\n") -> EmailMessage:
    return EmailMessage(to=TO, subject="Reset", body=body, purpose=Purpose.RESET_PASSWORD)


async def test_an_email_is_sent_and_counted_for_its_day() -> None:
    mailer, counter = FakeMailer(), FakeDailyCounter()

    result = await deliver(mailer, message(), counter, cap=5, now=NOW)

    assert result is Delivery.SENT and len(mailer.sent) == 1
    assert counter.counts == {"2026-12-14": 1}


async def test_the_cap_itself_is_still_allowed_and_the_next_one_is_dropped() -> None:
    mailer, counter = FakeMailer(), FakeDailyCounter()

    results = [await deliver(mailer, message(), counter, cap=3, now=NOW) for _ in range(5)]

    assert results == [Delivery.SENT] * 3 + [Delivery.OVER_CAP] * 2
    assert (
        len(mailer.sent) == 3 and mailer.attempts == 3
    )  # a dropped email never reaches the mailer


async def test_the_cap_is_warned_about_once_not_for_every_dropped_email(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mailer, counter = FakeMailer(), FakeDailyCounter()

    with caplog.at_level(logging.INFO):
        for _ in range(6):
            await deliver(mailer, message(), counter, cap=2, now=NOW)

    warnings = [r for r in caplog.records if "cap of 2 is reached" in r.getMessage()]
    assert len(warnings) == 1


async def test_a_new_day_starts_a_new_count() -> None:
    mailer, counter = FakeMailer(), FakeDailyCounter()
    await deliver(mailer, message(), counter, cap=1, now=NOW)
    over = await deliver(mailer, message(), counter, cap=1, now=NOW)

    tomorrow = await deliver(
        mailer, message(), counter, cap=1, now=datetime(2026, 12, 15, 0, 0, tzinfo=UTC)
    )

    assert (over, tomorrow) == (Delivery.OVER_CAP, Delivery.SENT)


async def test_the_day_is_the_utc_day_whatever_the_clock_of_the_machine() -> None:
    counter = FakeDailyCounter()
    late_in_utc = datetime(2026, 12, 14, 23, 59, tzinfo=UTC)

    await deliver(FakeMailer(), message(), counter, cap=9, now=late_in_utc)

    assert list(counter.counts) == ["2026-12-14"]


async def test_a_failed_send_still_counts_so_a_retry_loop_cannot_pass_the_cap() -> None:
    mailer, counter = FakeMailer(), FakeDailyCounter()
    mailer.fail_with = EmailError(FailureKind.TRANSIENT)

    for _ in range(2):  # the two allowed attempts fail, and each is counted
        with pytest.raises(EmailError):
            await deliver(mailer, message(), counter, cap=2, now=NOW)
    third = await deliver(mailer, message(), counter, cap=2, now=NOW)

    assert third is Delivery.OVER_CAP  # a retry loop is stopped by the cap, not run for ever
    assert counter.counts["2026-12-14"] == 3 and mailer.attempts == 2


async def test_a_failure_is_raised_with_its_kind_and_logged_without_the_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mailer = FakeMailer()
    mailer.fail_with = EmailError(FailureKind.REJECTED)

    with caplog.at_level(logging.DEBUG), pytest.raises(EmailError) as error:
        await deliver(mailer, message(), FakeDailyCounter(), cap=5, now=NOW)

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert error.value.kind is FailureKind.REJECTED
    assert "purpose=reset_password kind=rejected" in logged
    assert TO not in logged and "token=T" not in logged


async def test_a_sent_email_is_logged_by_purpose_and_never_by_address_or_link(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        await deliver(FakeMailer(), message("CANARY-LINK-77\n"), FakeDailyCounter(), cap=5, now=NOW)

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "Email sent: purpose=reset_password via=fake" in logged
    assert TO not in logged and "CANARY-LINK-77" not in logged


async def test_when_the_counter_is_down_the_email_is_sent_anyway_and_a_warning_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The cap protects a plan and a reputation; the reset is what the user is waiting for."""
    mailer, counter = FakeMailer(), FakeDailyCounter()
    counter.down = True

    with caplog.at_level(logging.WARNING):
        result = await deliver(mailer, message(), counter, cap=1, now=NOW)

    assert result is Delivery.SENT and len(mailer.sent) == 1
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "unavailable (ConnectionError)" in logged and "redis is down" not in logged


# --- the Redis counter ---------------------------------------------------------------------------


class FakePipeline:
    def __init__(self, store: dict[str, int], expiries: dict[str, int]) -> None:
        self.store, self.expiries, self.queued = store, expiries, []

    def __enter__(self) -> "FakePipeline":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def incr(self, key: str) -> None:
        self.queued.append(("incr", key))

    def expire(self, key: str, seconds: int) -> None:
        self.queued.append(("expire", key, seconds))

    def execute(self) -> list[int]:
        results = []
        for command in self.queued:
            if command[0] == "incr":
                self.store[command[1]] = self.store.get(command[1], 0) + 1
                results.append(self.store[command[1]])
            else:
                self.expiries[command[1]] = command[2]
                results.append(1)
        self.queued = []
        return results


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, int] = {}
        self.expiries: dict[str, int] = {}

    def pipeline(self) -> FakePipeline:
        return FakePipeline(self.store, self.expiries)


async def test_the_redis_counter_counts_per_day_and_lets_the_key_expire() -> None:
    redis = FakeRedis()
    counter = RedisDailyCounter(redis)  # type: ignore[arg-type]

    totals = [await counter.increment("2026-12-14") for _ in range(3)] + [
        await counter.increment("2026-12-15")
    ]

    assert totals == [1, 2, 3, 1]
    assert set(redis.store) == {KEY_PREFIX + "2026-12-14", KEY_PREFIX + "2026-12-15"}
    assert set(redis.expiries.values()) == {KEEP_SECONDS}  # no key is left behind for ever
