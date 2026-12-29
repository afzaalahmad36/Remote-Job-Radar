"""An application outlives its job: the copy it keeps, and what deleting a feed or a user does."""

import logging
import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application, ApplicationEvent, ApplicationStatus, Job, Source, User
from app.schemas.application import ApplicationUpdate
from app.services import application_service as service
from app.services import source_service
from tests.integration.test_application_service import make_job, make_user, track
from tests.integration.test_applications_api import APPLICATIONS, CANARY, new_job, signed_in
from tests.integration.test_applications_api import track as track_over_http

S = ApplicationStatus
SNAPSHOT = (
    Application.job_title,
    Application.job_company,
    Application.job_apply_url,
    Application.job_apply_email,
    Application.job_source_name,
    Application.job_post_url,
)


async def full_job(session: AsyncSession, user_id: uuid.UUID) -> Job:
    owner = await session.get(User, user_id)
    assert owner is not None
    job = await make_job(session, owner)
    job.company = "Example Co"
    job.apply_url = "https://example.com/apply"
    job.apply_email = "jobs@example.com"
    job.post_url = POST_URL
    await session.flush()
    return job


async def stored(session: AsyncSession, application_id: uuid.UUID) -> tuple[object, ...]:
    """The job reference and the six copied fields, read from the database."""
    row = await session.execute(
        select(Application.job_id, *SNAPSHOT).where(Application.id == application_id)
    )
    return tuple(row.one())


async def count(session: AsyncSession, model: type) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


POST_URL = "https://news.example.com/item?id=1"
COPY = (
    "Python developer",
    "Example Co",
    "https://example.com/apply",
    "jobs@example.com",
    "feed",
    POST_URL,
)


async def test_tracking_a_job_copies_it_onto_the_application(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await full_job(db_session, user.id)

    application_id = await track(db_session, user, job)

    assert await stored(db_session, application_id) == (job.id, *COPY)


async def test_every_change_to_the_application_refreshes_the_copy(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user, title="Untitled")
    application_id = await track(db_session, user, job)
    # Extraction fills the job in after tracking started.
    await db_session.execute(
        update(Job).where(Job.id == job.id).values(title="Senior developer", company="Later Co")
    )

    await service.update_application(
        db_session, user.id, application_id, ApplicationUpdate(notes="called them")
    )

    assert (await stored(db_session, application_id))[1:3] == ("Senior developer", "Later Co")


async def test_deleting_the_feed_keeps_the_application_with_the_latest_copy(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await full_job(db_session, user.id)
    application_id = await track(db_session, user, job, S.APPLIED)
    long_ago = datetime(2026, 1, 1, tzinfo=UTC)
    await db_session.execute(update(Application).values(updated_at=long_ago))
    # The job and the feed change after the last time the application did.
    await db_session.execute(update(Job).where(Job.id == job.id).values(title="Final title"))
    await db_session.execute(update(Source).values(name="Renamed feed"))

    await source_service.delete_source(db_session, user.id, job.source_id)

    assert await stored(db_session, application_id) == (
        None,
        "Final title",
        *COPY[1:4],
        "Renamed feed",
        POST_URL,
    )
    assert await count(db_session, Job) == 0
    assert await count(db_session, ApplicationEvent) == 1
    # Refreshing the copy is not a change the user made.
    assert await db_session.scalar(select(Application.updated_at)) == long_ago


async def test_a_feed_can_be_deleted_when_a_tracked_job_has_no_title_and_no_company(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await db_session.execute(update(Job).where(Job.id == job.id).values(title=None))
    application_id = await track(db_session, user, job)

    await source_service.delete_source(db_session, user.id, job.source_id)

    assert await stored(db_session, application_id) == (
        None,
        None,
        None,
        None,
        None,
        "feed",
        None,
    )


async def test_deleting_one_feed_leaves_other_applications_alone(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    gone = await make_job(db_session, user, title="Gone")
    kept = await make_job(db_session, user, title="Kept")
    await track(db_session, user, gone)
    kept_id = await track(db_session, user, kept)

    await source_service.delete_source(db_session, user.id, gone.source_id)

    assert (await stored(db_session, kept_id))[:2] == (kept.id, "Kept")


async def test_deleting_the_source_with_plain_sql_leaves_the_application_without_a_job(
    db_session: AsyncSession,
) -> None:
    """The database alone keeps the history: no service code runs here."""
    user = await make_user(db_session)
    job = await full_job(db_session, user.id)
    application_id = await track(db_session, user, job)

    await db_session.execute(text("DELETE FROM sources WHERE id = :id"), {"id": job.source_id})

    assert await stored(db_session, application_id) == (None, *COPY)
    assert await count(db_session, ApplicationEvent) == 1


async def test_deleting_the_user_deletes_everything_including_applications_without_a_job(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    orphaned = await make_job(db_session, user)
    live = await make_job(db_session, user)
    await track(db_session, user, orphaned)
    await track(db_session, user, live)
    await source_service.delete_source(db_session, user.id, orphaned.source_id)

    await db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})

    for model in (Application, ApplicationEvent, Job, Source):
        assert await count(db_session, model) == 0


async def test_the_users_notes_never_reach_the_copy_or_the_logs(
    db_client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    headers, user_id = await signed_in(db_client, db_session)
    created = await track_over_http(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"
    await db_client.patch(url, headers=headers, json={"notes": CANARY, "email_draft": CANARY})
    source_id = await db_session.scalar(select(Source.id).where(Source.user_id == user_id))

    deleted = await db_client.delete(f"/api/v1/sources/{source_id}", headers=headers)

    assert deleted.status_code == 204
    copy = await stored(db_session, uuid.UUID(created["id"]))
    assert copy[0] is None and CANARY not in repr(copy)
    assert CANARY not in caplog.text
