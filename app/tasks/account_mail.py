"""Celery tasks that send account emails, and clear out old links.

Each task's only argument is a UUID (a token row's id, or a user id): the broker, the task log and
a worker's crash report never hold an address or a link. The worker reads the row, makes the link
(`services/account_mail_service.py`) and sends.

Idempotent in the way that matters: a message that is redelivered after it was sent (`acks_late`)
may send the same email twice, which is harmless; one whose link was used or replaced meanwhile is
dropped. A transient mail failure is retried with a growing delay; a refused or misconfigured one
is not (trying again cannot help), and is logged by `deliver()` with its kind only.
"""

from __future__ import annotations  # `Task[...]` is only a type here: Celery's class is not generic

import asyncio
import logging
import uuid

from celery import Task

from app.core.config import Settings, get_settings
from app.email.base import EmailError, FailureKind, Mailer
from app.email.factory import build_mailer
from app.services import account_mail_service, email_token_service
from app.services.email_delivery import DailyCounter
from app.tasks.celery_app import celery_app
from app.tasks.common import RETRYABLE_ERRORS, session_factory
from app.tasks.email_cap import redis_daily_counter_for

logger = logging.getLogger(__name__)

# A send is one SMTP conversation (10 s by default) plus two short reads.
SEND_SOFT_TIME_LIMIT_SECONDS = 40
SEND_HARD_TIME_LIMIT_SECONDS = 60
MAX_SEND_RETRIES = 3
RETRY_BASE_SECONDS = 30  # 30 s, 60 s, 120 s

PURGE_SOFT_TIME_LIMIT_SECONDS = 240
PURGE_HARD_TIME_LIMIT_SECONDS = 300


def run_send_token_email(
    token_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    mailer: Mailer | None = None,
    counter: DailyCounter | None = None,
) -> str:
    """Send one confirmation or reset email. Returns the outcome's name. `mailer` and `counter`
    are for tests; a real run builds them from the settings."""
    settings = settings or get_settings()
    return asyncio.run(
        _send(settings, mailer or build_mailer(settings), counter, token_id=token_id)
    )


def run_send_already_registered_email(
    user_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    mailer: Mailer | None = None,
    counter: DailyCounter | None = None,
) -> str:
    settings = settings or get_settings()
    return asyncio.run(_send(settings, mailer or build_mailer(settings), counter, user_id=user_id))


async def _send(
    settings: Settings,
    mailer: Mailer | None,
    counter: DailyCounter | None,
    *,
    token_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> str:
    counter = counter or redis_daily_counter_for(settings.redis_url)
    async with session_factory(settings) as factory, factory() as session:
        if token_id is not None:
            outcome = await account_mail_service.send_token_email(
                session, settings, mailer, counter, token_id
            )
        else:
            assert user_id is not None
            outcome = await account_mail_service.send_already_registered_email(
                session, settings, mailer, counter, user_id
            )
    return outcome.value


def _retry_delay(retries: int) -> int:
    return RETRY_BASE_SECONDS << retries  # doubles each time


@celery_app.task(
    name="send_token_email",
    bind=True,
    soft_time_limit=SEND_SOFT_TIME_LIMIT_SECONDS,
    time_limit=SEND_HARD_TIME_LIMIT_SECONDS,
    autoretry_for=RETRYABLE_ERRORS,
    retry_backoff=True,
    max_retries=MAX_SEND_RETRIES,
)
def send_token_email(self: Task[..., str], token_id: str) -> str:
    """Celery task: send the confirmation or reset email for the token row `token_id`."""
    try:
        return run_send_token_email(uuid.UUID(token_id))
    except EmailError as error:
        return _after_mail_error(self, error)


@celery_app.task(
    name="send_already_registered_email",
    bind=True,
    soft_time_limit=SEND_SOFT_TIME_LIMIT_SECONDS,
    time_limit=SEND_HARD_TIME_LIMIT_SECONDS,
    autoretry_for=RETRYABLE_ERRORS,
    retry_backoff=True,
    max_retries=MAX_SEND_RETRIES,
)
def send_already_registered_email(self: Task[..., str], user_id: str) -> str:
    """Celery task: tell the owner of an address that someone tried to sign up with it."""
    try:
        return run_send_already_registered_email(uuid.UUID(user_id))
    except EmailError as error:
        return _after_mail_error(self, error)


def _after_mail_error(task: Task[..., str], error: EmailError) -> str:
    """Retry a transient failure; give up on any other (the failure was already logged)."""
    if error.kind is FailureKind.TRANSIENT and task.request.retries < MAX_SEND_RETRIES:
        raise task.retry(countdown=_retry_delay(task.request.retries))
    return f"failed_{error.kind.value}"


# --- housekeeping ----------------------------------------------------------------------------


def run_purge_expired_email_tokens(*, settings: Settings | None = None) -> int:
    deleted: int = asyncio.run(_purge(settings or get_settings()))
    return deleted


async def _purge(settings: Settings) -> int:
    async with session_factory(settings) as factory, factory() as session:
        deleted = await email_token_service.purge_expired(session)
    logger.info("Purged %d expired email tokens", deleted)
    return deleted


@celery_app.task(
    name="purge_expired_email_tokens",
    soft_time_limit=PURGE_SOFT_TIME_LIMIT_SECONDS,
    time_limit=PURGE_HARD_TIME_LIMIT_SECONDS,
    autoretry_for=RETRYABLE_ERRORS,
    retry_backoff=True,
    max_retries=3,
)
def purge_expired_email_tokens() -> int:
    """Celery task, run daily by beat: delete email tokens that expired over a day ago."""
    return run_purge_expired_email_tokens()
