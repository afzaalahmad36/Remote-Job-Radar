"""What a signed-in user does to their own account: change the password, delete the account.

Both ask for the current password again: a session (or a stolen access token) is not enough to
lock the owner out or to erase everything they have. A wrong password is `WrongPasswordError`,
which the failed-sign-in limiter counts, so the password cannot be guessed through these either.

The password is never logged, and neither is the email: a deletion logs the user id and nothing
else.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import PasswordUnchangedError, WrongPasswordError
from app.core.security import hash_password, verify_password
from app.models import RefreshToken, User

logger = logging.getLogger(__name__)


async def change_password(
    session: AsyncSession,
    user: User,
    current_password: str,
    new_password: str,
    now: datetime | None = None,
) -> None:
    """Replace the password and end every session of the user.

    Every refresh token is revoked (all families, so every device), and `password_changed_at`
    makes access tokens issued before this moment fail as well.

    Raises:
        WrongPasswordError: `current_password` is not the user's password.
        PasswordUnchangedError: the new password equals the current one.
    """
    now = now or datetime.now(UTC)
    # Two changes at once are applied one after the other, each against the password that was
    # really there.
    locked = await session.scalar(select(User).where(User.id == user.id).with_for_update())
    if locked is None or not await verify_password(current_password, locked.hashed_password):
        raise WrongPasswordError
    if new_password == current_password:  # checked after the password, so it cannot be probed
        raise PasswordUnchangedError("Choose a password that is different from the current one.")
    await set_password(session, locked, new_password, now)
    await session.commit()
    logger.info("Password changed: user=%s", locked.id)


async def set_password(
    session: AsyncSession, user: User, new_password: str, now: datetime | None = None
) -> None:
    """Store a new password and end every session of the user. Does not commit.

    The one place that does this, used by a change (which checked the current password) and by a
    reset (which checked an emailed link), so the two can never differ in what they end: every
    refresh token (all families, so every device) is revoked, and `password_changed_at` makes
    access tokens issued before this moment fail as well.
    """
    now = now or datetime.now(UTC)
    user.hashed_password = await hash_password(new_password)
    user.password_changed_at = now
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def delete_account(session: AsyncSession, user: User, password: str) -> None:
    """Delete the user and everything they own, for good.

    One `DELETE FROM users`: every table that holds a user's data references `users.id` with
    `ON DELETE CASCADE` (sources and their jobs, the CV, preferences, matches, applications with
    their events, LLM usage, refresh tokens). A test fails if a table with a `user_id` is ever
    added without that. Backups made earlier still hold the account until they age out.

    Raises:
        WrongPasswordError: `password` is not the user's password; nothing is deleted.
    """
    if not await verify_password(password, user.hashed_password):
        raise WrongPasswordError
    user_id = user.id
    await session.execute(delete(User).where(User.id == user_id))
    await session.commit()
    logger.info("Account deleted: user=%s", user_id)
