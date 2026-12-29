"""The user's details for job forms: read, save, delete.

They are personal data stored as written, so this module logs nothing at all and imports no LLM
client, HTTP library or task (tests check it). Nothing else in the app reads them.
"""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApplicationProfile
from app.schemas.profile import ProfileWrite


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> ApplicationProfile | None:
    """The saved details, or None when the user never saved any."""
    return await session.scalar(
        select(ApplicationProfile).where(ApplicationProfile.user_id == user_id)
    )


async def save_profile(
    session: AsyncSession, user_id: uuid.UUID, data: ProfileWrite
) -> ApplicationProfile:
    """Store the details, replacing earlier ones, in one INSERT ... ON CONFLICT."""
    values = data.model_dump()
    statement = (
        insert(ApplicationProfile)
        .values(user_id=user_id, **values)
        .on_conflict_do_update(
            index_elements=[ApplicationProfile.user_id],
            set_={**values, "updated_at": func.now()},
        )
        .returning(ApplicationProfile)
        .execution_options(populate_existing=True)
    )
    saved = await session.scalar(statement)
    await session.commit()
    assert saved is not None  # RETURNING always yields the inserted or updated row
    return saved


async def delete_profile(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Delete the details. Deleting what is not there is fine: the result is the same."""
    await session.execute(delete(ApplicationProfile).where(ApplicationProfile.user_id == user_id))
    await session.commit()
