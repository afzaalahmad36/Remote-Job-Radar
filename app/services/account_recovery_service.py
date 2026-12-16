"""Sign-up with a confirmed address, and forgotten passwords: the requests the API takes.

Every request that names an address (sign-up, resend, forgot) is built so that the answer is the
same whether or not the address has an account: the caller learns nothing, and the real news goes
to the mailbox. What differs happens afterwards, in the background (`tasks/account_mail.py`).

Emails are never sent from here: a request stores a token row and hands the row's id (a UUID) to
the queue. The address and the link exist only in the worker that sends the email. If the queue is
down the request still succeeds, because what it can promise is only "if this address is ours, we
will email it"; resend and forgot are the retry.

Nothing here logs an address or a token. A log line names a user id at most.
"""

import logging
import uuid
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.email_token_codec import token_key
from app.core.exceptions import InvalidTokenError, QueueUnavailableError
from app.core.security import hash_password
from app.models import EmailTokenPurpose, User
from app.services import account_service, email_token_service

logger = logging.getLogger(__name__)


class AccountMailQueue(Protocol):
    """What the requests need from the background jobs. Ids only: never an address or a link."""

    async def enqueue_token_email(self, token_id: uuid.UUID) -> None: ...

    async def enqueue_already_registered_email(self, user_id: uuid.UUID) -> None: ...


def _normalize_email(email: str) -> str:
    return email.strip().lower()


async def sign_up(
    session: AsyncSession,
    queue: AccountMailQueue,
    email: str,
    password: str,
    now: datetime | None = None,
) -> None:
    """Create an UNCONFIRMED account and queue its confirmation email; or, if the address already
    has an account, queue a notice to that address instead. Returns nothing in both cases.

    The password is hashed in both paths, so the two cost the same time. The unique constraint
    decides which path it is (not a SELECT first), so two simultaneous sign-ups are safe.
    """
    now = now or datetime.now(UTC)
    address = _normalize_email(email)
    user = User(email=address, hashed_password=await hash_password(password))
    try:
        async with session.begin_nested():  # a savepoint: a duplicate undoes only this insert
            session.add(user)
    except IntegrityError:
        existing = await session.scalar(select(User.id).where(User.email == address))
        if existing is not None:
            await _publish(queue.enqueue_already_registered_email(existing))
        return
    token_id = await email_token_service.issue(session, user.id, EmailTokenPurpose.VERIFY, now)
    await session.commit()
    await _publish(queue.enqueue_token_email(token_id))


async def request_verification(
    session: AsyncSession, queue: AccountMailQueue, email: str, now: datetime | None = None
) -> None:
    """Send the confirmation link again, if the address has an unconfirmed account."""
    user = await session.scalar(select(User).where(User.email == _normalize_email(email)))
    if user is None or user.email_verified_at is not None:
        return
    token_id = await email_token_service.issue(session, user.id, EmailTokenPurpose.VERIFY, now)
    await session.commit()
    await _publish(queue.enqueue_token_email(token_id))


async def request_reset(
    session: AsyncSession, queue: AccountMailQueue, email: str, now: datetime | None = None
) -> None:
    """Send a reset link, if the address has an account (confirmed or not: a reset proves the
    mailbox too)."""
    user = await session.scalar(select(User).where(User.email == _normalize_email(email)))
    if user is None:
        return
    token_id = await email_token_service.issue(session, user.id, EmailTokenPurpose.RESET, now)
    await session.commit()
    await _publish(queue.enqueue_token_email(token_id))


async def verify_email(
    session: AsyncSession, settings: Settings, raw_token: str, now: datetime | None = None
) -> None:
    """Confirm the address a confirmation link was sent to.

    Raises:
        InvalidTokenError: the link is wrong, used, or expired.
    """
    now = now or datetime.now(UTC)
    key = token_key(settings.secret_key.get_secret_value())
    user_id = await email_token_service.redeem(
        session, key, raw_token, EmailTokenPurpose.VERIFY, now
    )
    await session.execute(
        update(User)
        .where(User.id == user_id, User.email_verified_at.is_(None))
        .values(email_verified_at=now)
    )
    await session.commit()
    logger.info("Email confirmed: user=%s", user_id)


async def reset_password(
    session: AsyncSession,
    settings: Settings,
    raw_token: str,
    new_password: str,
    now: datetime | None = None,
) -> None:
    """Set a new password with a reset link. Ends every session of the user, confirms the address
    (the link proves the mailbox), and stops every other open link.

    The link is used up in the same transaction as the change: if anything fails, it still works.

    Raises:
        InvalidTokenError: the link is wrong, used, or expired.
    """
    now = now or datetime.now(UTC)
    key = token_key(settings.secret_key.get_secret_value())
    user_id = await email_token_service.redeem(
        session, key, raw_token, EmailTokenPurpose.RESET, now
    )
    user = await session.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:  # deleted between the two statements; the token went with it
        raise InvalidTokenError
    await account_service.set_password(session, user, new_password, now)
    if user.email_verified_at is None:
        user.email_verified_at = now
    await email_token_service.void_open_tokens(session, user.id, now)
    await session.commit()
    logger.info("Password reset: user=%s", user.id)


async def _publish(call: Awaitable[None]) -> None:
    """Queue one email. A queue that is down is logged and swallowed: see the module docstring."""
    try:
        await call
    except QueueUnavailableError:
        logger.warning("The account email queue is unavailable: the email was not queued")
