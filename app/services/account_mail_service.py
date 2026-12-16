"""The worker's side of account email: turn a stored token row into an email and send it.

The queue carries only an id. Here the row is read, the token is made from it (the one place a
token exists in memory, besides the mailbox it goes to), and the message is sent through
`deliver()`, which applies the daily cap. The database transaction is ended BEFORE the send: an
SMTP conversation must not hold one open.

A message that is no longer wanted is dropped without error: the link was used, replaced by a newer
one, or expired while it waited in the queue (`STALE`); the user was deleted (`NOT_FOUND`).

Nothing here logs an address, a link or a token.
"""

import logging
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.email_token_codec import token_key
from app.email import templates
from app.email.base import EmailMessage, Mailer
from app.models import EmailToken, EmailTokenPurpose, User
from app.services import email_token_service
from app.services.email_delivery import DailyCounter, Delivery, deliver

logger = logging.getLogger(__name__)


class MailOutcome(StrEnum):
    SENT = "sent"
    OVER_CAP = "over_cap"  # the daily cap is used up: dropped on purpose
    STALE = "stale"  # the link was used, replaced or expired before it was sent
    NOT_FOUND = "not_found"  # the row or the user is gone
    DISABLED = "disabled"  # email is switched off: nothing to send with


async def send_token_email(
    session: AsyncSession,
    settings: Settings,
    mailer: Mailer | None,
    counter: DailyCounter,
    token_id: uuid.UUID,
    now: datetime | None = None,
) -> MailOutcome:
    """Send the confirmation or reset email for one token row.

    Raises:
        EmailError: the mailer could not send it (the task retries only a transient one).
    """
    now = now or datetime.now(UTC)
    if mailer is None:
        logger.warning("Email is switched off: a queued account email was dropped")
        return MailOutcome.DISABLED
    row = (
        await session.execute(
            select(EmailToken, User.email)
            .join(User, User.id == EmailToken.user_id)
            .where(EmailToken.id == token_id)
        )
    ).one_or_none()
    # Plain values out of the rows, then the transaction ends before anything slow happens.
    if row is None:
        await session.rollback()
        return MailOutcome.NOT_FOUND
    token, address = row
    if token.used_at is not None or token.expires_at <= now:
        await session.rollback()
        return MailOutcome.STALE
    raw = email_token_service.build_token(token_key(settings.secret_key.get_secret_value()), token)
    purpose = token.purpose
    await session.rollback()

    build = (
        templates.verification_email
        if purpose is EmailTokenPurpose.VERIFY
        else templates.password_reset_email
    )
    message = build(address, settings.public_app_url, raw)
    return await _deliver(mailer, message, counter, settings, now)


async def send_already_registered_email(
    session: AsyncSession,
    settings: Settings,
    mailer: Mailer | None,
    counter: DailyCounter,
    user_id: uuid.UUID,
    now: datetime | None = None,
) -> MailOutcome:
    """Tell the owner of an address that someone tried to sign up with it. No link, no token.

    Raises:
        EmailError: the mailer could not send it.
    """
    if mailer is None:
        logger.warning("Email is switched off: a queued account email was dropped")
        return MailOutcome.DISABLED
    address = await session.scalar(select(User.email).where(User.id == user_id))
    await session.rollback()
    if address is None:
        return MailOutcome.NOT_FOUND
    message = templates.already_registered_email(address, settings.public_app_url)
    return await _deliver(mailer, message, counter, settings, now)


async def _deliver(
    mailer: Mailer,
    message: EmailMessage,
    counter: DailyCounter,
    settings: Settings,
    now: datetime | None,
) -> MailOutcome:
    delivery = await deliver(mailer, message, counter, settings.email_daily_cap, now)
    return MailOutcome.SENT if delivery is Delivery.SENT else MailOutcome.OVER_CAP
