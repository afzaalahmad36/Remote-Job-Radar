"""The links in account emails: issuing, redeeming and purging their rows.

The row holds no token material (see `app/models/email_token.py`); the token a user holds is made
from the row's id with `app/core/email_token_codec.py`. Nothing here commits: the caller commits
`redeem` together with what the token allows, so a failure in between does not burn the link.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email_token_codec import make_token, parse_token, signature_matches
from app.core.exceptions import InvalidTokenError
from app.email.templates import RESET_VALID_HOURS, VERIFY_VALID_HOURS
from app.models import EmailToken, EmailTokenPurpose

# One place for the lifetimes, and they are the numbers the email text says.
VALID_FOR = {
    EmailTokenPurpose.VERIFY: timedelta(hours=VERIFY_VALID_HOURS),
    EmailTokenPurpose.RESET: timedelta(hours=RESET_VALID_HOURS),
}
# An expired row is useless at once; it is kept a day only so a person can look into a complaint.
PURGE_GRACE = timedelta(days=1)
PURGE_BATCH_SIZE = 5_000


async def issue(
    session: AsyncSession,
    user_id: uuid.UUID,
    purpose: EmailTokenPurpose,
    now: datetime | None = None,
) -> uuid.UUID:
    """Make a new token for the user and return its id. The user's older open tokens of this
    purpose stop working, so only the newest email is good."""
    now = now or datetime.now(UTC)
    await session.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user_id,
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    token = EmailToken(user_id=user_id, purpose=purpose, expires_at=now + VALID_FOR[purpose])
    session.add(token)
    await session.flush()
    return token.id


async def redeem(
    session: AsyncSession,
    key: bytes,
    raw_token: str,
    purpose: EmailTokenPurpose,
    now: datetime | None = None,
) -> uuid.UUID:
    """Use up a token and return the id of the user it belongs to.

    The row is locked first, so two simultaneous clicks on one link cannot both win. Every way a
    token can be wrong (not shaped like one, unknown id, bad signature, the other purpose, used,
    expired) is the same `InvalidTokenError`.

    Raises:
        InvalidTokenError: the token cannot be used.
    """
    now = now or datetime.now(UTC)
    parsed = parse_token(raw_token)
    if parsed is None:
        raise InvalidTokenError
    token_id, signature = parsed
    row = await session.scalar(
        select(EmailToken).where(EmailToken.id == token_id).with_for_update()
    )
    if (
        row is None
        or not signature_matches(key, row.purpose.value, row.id, row.user_id, signature)
        or row.purpose is not purpose
        or row.used_at is not None
        or row.expires_at <= now
    ):
        raise InvalidTokenError
    row.used_at = now
    return row.user_id


async def void_open_tokens(
    session: AsyncSession, user_id: uuid.UUID, now: datetime | None = None
) -> None:
    """Stop every open token of the user, of both purposes."""
    await session.execute(
        update(EmailToken)
        .where(EmailToken.user_id == user_id, EmailToken.used_at.is_(None))
        .values(used_at=now or datetime.now(UTC))
    )


def build_token(key: bytes, token: EmailToken) -> str:
    """The string that goes into the email, made from a stored row."""
    return make_token(key, token.purpose.value, token.id, token.user_id)


async def purge_expired(
    session: AsyncSession,
    now: datetime | None = None,
    grace: timedelta = PURGE_GRACE,
    batch_size: int = PURGE_BATCH_SIZE,
) -> int:
    """Delete tokens that expired more than `grace` ago; return how many. In batches, committing
    after each, so a backlog never holds a long lock."""
    cutoff = (now or datetime.now(UTC)) - grace
    deleted = 0
    while True:
        batch = select(EmailToken.id).where(EmailToken.expires_at < cutoff).limit(batch_size)
        result = await session.execute(delete(EmailToken).where(EmailToken.id.in_(batch)))
        await session.commit()
        removed = int(result.rowcount)  # type: ignore[attr-defined]
        deleted += removed
        if removed < batch_size:
            return deleted
