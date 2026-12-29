"""The copy of a job that an application keeps, so its history survives the job.

A job disappears with its feed. Its title, company, apply link, apply email, feed name and the link
to the original post are copied onto the application when tracking starts, again on every change to
the application, and once more just before a feed is deleted. Only these public post fields are
written here.
"""

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models import Application, Job, Source


async def refresh_snapshots(session: AsyncSession, *where: ColumnElement[bool]) -> None:
    """Copy the job's current fields onto the matching applications that still have their job.

    One UPDATE in the caller's transaction (it does not commit). `updated_at` is kept: a refreshed
    copy is not a change the user made, so it must not reorder the board. Objects already loaded in
    the session are not refreshed.
    """
    await session.execute(
        update(Application)
        .where(Application.job_id == Job.id, Source.id == Job.source_id, *where)
        .values(
            job_title=Job.title,
            job_company=Job.company,
            job_apply_url=Job.apply_url,
            job_apply_email=Job.apply_email,
            job_source_name=Source.name,
            job_post_url=Job.post_url,
            updated_at=Application.updated_at,
        )
        .execution_options(synchronize_session=False)
    )
