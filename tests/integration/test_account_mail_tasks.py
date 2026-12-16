"""The Celery side of account email: what is published, retries, and the daily clean-up."""

import threading
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from celery.exceptions import Retry
from kombu.exceptions import OperationalError as KombuOperationalError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import QueueUnavailableError
from app.email.base import EmailError, FailureKind
from app.models import EmailToken, EmailTokenPurpose
from app.tasks import account_mail
from app.tasks.queue import CeleryTaskQueue
from tests.fakes import FakeDailyCounter, FakeMailer, FakeSourceLocks
from tests.settings_helpers import settings_with
from tests.task_helpers import Seeder

ID = uuid.UUID("11111111-2222-3333-4444-555555555555")


class RecordingTask:
    def __init__(self, error: Exception | None = None, hang: threading.Event | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.error, self.hang = error, hang

    def apply_async(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)
        if self.hang is not None:
            self.hang.wait(timeout=2)
        if self.error:
            raise self.error


def queue() -> CeleryTaskQueue:
    return CeleryTaskQueue(FakeSourceLocks(), call_timeout=0.2)


# --- publishing: only an id travels --------------------------------------------------------------


async def test_the_token_email_message_carries_the_id_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recording = RecordingTask()
    monkeypatch.setattr("app.tasks.queue.send_token_email", recording)

    await queue().enqueue_token_email(ID)

    assert recording.calls == [{"args": [str(ID)]}]


async def test_the_already_registered_message_carries_the_user_id_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recording = RecordingTask()
    monkeypatch.setattr("app.tasks.queue.send_already_registered_email", recording)

    await queue().enqueue_already_registered_email(ID)

    assert recording.calls == [{"args": [str(ID)]}]


@pytest.mark.parametrize(
    "error",
    [KombuOperationalError("down"), RedisConnectionError("down")],
    ids=["kombu", "redis"],
)
@pytest.mark.parametrize("which", ["token", "notice"])
async def test_an_unreachable_broker_is_queue_unavailable(
    monkeypatch: pytest.MonkeyPatch, error: Exception, which: str
) -> None:
    monkeypatch.setattr("app.tasks.queue.send_token_email", RecordingTask(error))
    monkeypatch.setattr("app.tasks.queue.send_already_registered_email", RecordingTask(error))

    with pytest.raises(QueueUnavailableError):
        if which == "token":
            await queue().enqueue_token_email(ID)
        else:
            await queue().enqueue_already_registered_email(ID)


async def test_a_publish_that_hangs_is_cut_off_by_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()
    monkeypatch.setattr("app.tasks.queue.send_token_email", RecordingTask(hang=release))

    try:
        with pytest.raises(QueueUnavailableError):
            await queue().enqueue_token_email(ID)
    finally:
        release.set()


# --- the tasks -----------------------------------------------------------------------------------


def configured(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "email_provider": "console",
            "email_from": "noreply@jobs.example.com",
            "public_app_url": "https://jobs.example.com",
        }
    )


def make_token(seed: Seeder, user_id: uuid.UUID, purpose: EmailTokenPurpose) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        row = EmailToken(
            user_id=user_id, purpose=purpose, expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
        session.add(row)
        await session.commit()
        return row.id

    token_id: uuid.UUID = seed.run(work)
    return token_id


def test_the_task_function_sends_the_email_for_a_stored_token(
    seed: Seeder, settings: Settings
) -> None:
    user = seed.user()
    token_id = make_token(seed, user, EmailTokenPurpose.RESET)
    mailer = FakeMailer()

    outcome = account_mail.run_send_token_email(
        token_id, settings=configured(settings), mailer=mailer, counter=FakeDailyCounter()
    )

    assert outcome == "sent" and len(mailer.sent) == 1
    assert "reset-password#token=" in mailer.sent[0].body


def test_the_task_function_sends_the_already_registered_notice(
    seed: Seeder, settings: Settings
) -> None:
    user = seed.user()
    mailer = FakeMailer()

    outcome = account_mail.run_send_already_registered_email(
        user, settings=configured(settings), mailer=mailer, counter=FakeDailyCounter()
    )

    assert outcome == "sent" and "#token" not in mailer.sent[0].body


def test_a_task_for_a_token_that_is_gone_is_not_an_error(seed: Seeder, settings: Settings) -> None:
    assert (
        account_mail.run_send_token_email(
            uuid.uuid4(),
            settings=configured(settings),
            mailer=FakeMailer(),
            counter=FakeDailyCounter(),
        )
        == "not_found"
    )


class FakeCeleryTask:
    """What the retry helper needs of a bound task."""

    def __init__(self, retries: int) -> None:
        self.request = SimpleNamespace(retries=retries)
        self.countdowns: list[int] = []

    def retry(self, countdown: int) -> Retry:
        self.countdowns.append(countdown)
        return Retry()


@pytest.mark.parametrize(("retries", "delay"), [(0, 30), (1, 60), (2, 120)])
def test_a_transient_failure_is_retried_with_a_growing_delay(retries: int, delay: int) -> None:
    task = FakeCeleryTask(retries)

    with pytest.raises(Retry):
        account_mail._after_mail_error(task, EmailError(FailureKind.TRANSIENT))  # type: ignore[arg-type]

    assert task.countdowns == [delay]


def test_a_transient_failure_stops_being_retried_after_three_retries() -> None:
    task = FakeCeleryTask(account_mail.MAX_SEND_RETRIES)

    result = account_mail._after_mail_error(task, EmailError(FailureKind.TRANSIENT))  # type: ignore[arg-type]

    assert result == "failed_transient" and task.countdowns == []


@pytest.mark.parametrize("kind", [FailureKind.REJECTED, FailureKind.CONFIG])
def test_a_refused_or_misconfigured_send_is_never_retried(kind: FailureKind) -> None:
    task = FakeCeleryTask(0)

    result = account_mail._after_mail_error(task, EmailError(kind))  # type: ignore[arg-type]

    assert result == f"failed_{kind.value}" and task.countdowns == []


def test_the_task_wrapper_turns_a_transient_error_into_a_retry_and_a_refusal_into_a_result(
    celery_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(kind: FailureKind) -> Any:
        def run(token_id: uuid.UUID) -> str:
            raise EmailError(kind)

        return run

    monkeypatch.setattr(account_mail, "run_send_token_email", fail(FailureKind.TRANSIENT))
    with pytest.raises(Retry):
        account_mail.send_token_email.run(str(ID))
    monkeypatch.setattr(account_mail, "run_send_token_email", fail(FailureKind.REJECTED))
    assert account_mail.send_token_email.run(str(ID)) == "failed_rejected"


def test_both_send_tasks_take_one_string_argument_that_is_a_uuid() -> None:
    import inspect

    for task in (account_mail.send_token_email, account_mail.send_already_registered_email):
        parameters = list(inspect.signature(task.run).parameters.values())
        assert [p.name for p in parameters] in (["token_id"], ["user_id"])
        assert parameters[0].annotation in ("str", str)


# --- the daily clean-up --------------------------------------------------------------------------


def test_the_purge_task_deletes_long_expired_tokens_and_keeps_the_rest(
    seed: Seeder, settings: Settings
) -> None:
    user = seed.user()
    now = datetime.now(UTC)

    async def add(session: AsyncSession) -> list[uuid.UUID]:
        rows = [
            EmailToken(user_id=user, purpose=EmailTokenPurpose.VERIFY, expires_at=when)
            for when in (
                now - timedelta(days=30),
                now - timedelta(hours=2),
                now + timedelta(hours=1),
            )
        ]
        session.add_all(rows)
        await session.commit()
        return [row.id for row in rows]

    long_gone, recent, valid = seed.run(add)

    deleted = account_mail.run_purge_expired_email_tokens(settings=settings)

    async def left(session: AsyncSession) -> set[uuid.UUID]:
        return set((await session.scalars(select(EmailToken.id))).all())

    assert deleted >= 1
    remaining = seed.run(left)
    assert long_gone not in remaining and {recent, valid} <= remaining


def test_the_purge_task_wrapper_calls_the_function(
    celery_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.tasks.account_mail.run_purge_expired_email_tokens", lambda: 7)

    assert account_mail.purge_expired_email_tokens.run() == 7


def test_settings_helper_is_importable_for_the_email_tests() -> None:
    assert settings_with(
        email_provider="console", email_from="a@b.co", public_app_url="https://x.co"
    )
