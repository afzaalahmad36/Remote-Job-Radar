"""Counting what a user owns, and refusing one more when the limit is reached.

Two requests at once must not both slip under a limit, so a check first takes a lock on the
user's row. `FOR NO KEY UPDATE` is the weak form: it makes other quota checks of the same user
wait, but not the foreign-key checks of inserts into other tables (`FOR UPDATE` would). The lock
lasts until the caller commits, so the count and the insert are one step.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import QuotaExceededError
from app.models import Application, Job, Source, User


async def lock_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Wait for any other quota check of this user to finish, then hold the place."""
    await session.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True))


async def ensure_source_room(session: AsyncSession, user_id: uuid.UUID, limit: int) -> None:
    """Raise QuotaExceededError if the user already has `limit` sources. Locks the user."""
    await lock_user(session, user_id)
    owned = await session.scalar(
        select(func.count()).select_from(Source).where(Source.user_id == user_id)
    )
    if (owned or 0) >= limit:
        raise QuotaExceededError("sources", limit, "sources")


async def ensure_application_room(session: AsyncSession, user_id: uuid.UUID, limit: int) -> None:
    """Raise QuotaExceededError if the user already tracks `limit` jobs. Locks the user."""
    await lock_user(session, user_id)
    owned = await session.scalar(
        select(func.count()).select_from(Application).where(Application.user_id == user_id)
    )
    if (owned or 0) >= limit:
        raise QuotaExceededError("applications", limit, "tracked jobs")


async def job_room(session: AsyncSession, user_id: uuid.UUID, limit: int) -> int:
    """How many more posts the user may store (0 or more). A user over the limit has none.

    Not locked: ingestion of two of one user's sources at the same moment may store a little over
    the limit, by at most what one feed brings. That is accepted, and the next run sees it.
    """
    owned = await session.scalar(
        select(func.count())
        .select_from(Job)
        .join(Source, Source.id == Job.source_id)
        .where(Source.user_id == user_id)
    )
    return max(limit - (owned or 0), 0)
