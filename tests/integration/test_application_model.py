"""The `applications` and `application_events` tables: what the database itself guarantees."""

import uuid

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Application,
    ApplicationEvent,
    ApplicationStatus,
    Job,
    Source,
    SourceType,
    User,
)
from app.models.application import MAX_DRAFT_CHARS, MAX_NOTES_CHARS


async def make_user(session: AsyncSession) -> User:
    user = User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    session.add(user)
    await session.flush()
    return user


async def make_job(session: AsyncSession, owner: User) -> Job:
    source = Source(user_id=owner.id, type=SourceType.RSS, name="feed")
    session.add(source)
    await session.flush()
    job = Job(source_id=source.id, external_id=str(uuid.uuid4()), raw_text="Hiring a Python dev")
    session.add(job)
    await session.flush()
    return job


async def make_application(
    session: AsyncSession, user: User, job: Job, **fields: object
) -> Application:
    application = Application(
        user_id=user.id, job_id=job.id, status=ApplicationStatus.SHORTLISTED, **fields
    )
    session.add(application)
    await session.flush()
    return application


async def test_a_user_tracks_a_job_only_once(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await make_application(db_session, user, job)
    db_session.add(Application(user_id=user.id, job_id=job.id, status=ApplicationStatus.APPLIED))

    with pytest.raises(IntegrityError, match="uq_applications_user_job"):
        await db_session.flush()


async def test_two_users_can_track_the_same_job(db_session: AsyncSession) -> None:
    owner = await make_user(db_session)
    other = await make_user(db_session)
    job = await make_job(db_session, owner)

    await make_application(db_session, owner, job)
    await make_application(db_session, other, job)  # no error


async def test_the_status_is_stored_as_its_value_and_must_be_one_of_the_enum(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await make_application(db_session, user, job)

    stored = (await db_session.execute(text("SELECT status::text FROM applications"))).scalar_one()
    assert stored == "shortlisted"

    with pytest.raises(DBAPIError, match="invalid input value for enum application_status"):
        await db_session.execute(text("UPDATE applications SET status = 'new'"))


async def test_notes_and_draft_have_a_size_limit_in_the_database(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await make_application(
        db_session, user, job, notes="n" * MAX_NOTES_CHARS, email_draft="d" * MAX_DRAFT_CHARS
    )  # exactly at the limit is fine

    with pytest.raises(IntegrityError, match="ck_applications_notes_size"):
        await db_session.execute(
            text("UPDATE applications SET notes = repeat('n', :n)"), {"n": MAX_NOTES_CHARS + 1}
        )


async def test_the_draft_limit_is_checked_too(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await make_application(db_session, user, job)

    with pytest.raises(IntegrityError, match="ck_applications_draft_size"):
        await db_session.execute(
            text("UPDATE applications SET email_draft = repeat('d', :n)"),
            {"n": MAX_DRAFT_CHARS + 1},
        )


async def test_deleting_the_job_keeps_the_application_and_its_events(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    application = await make_application(db_session, user, job, job_source_name="feed")
    db_session.add(ApplicationEvent(application_id=application.id, to_status=application.status))
    await db_session.flush()

    await db_session.execute(delete(Job).where(Job.id == job.id))

    job_ids = (await db_session.execute(select(Application.job_id))).scalars().all()
    assert job_ids == [None]
    assert len((await db_session.scalars(select(ApplicationEvent))).all()) == 1


async def test_a_job_cannot_go_from_under_an_application_that_has_no_copy_of_it(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await make_application(db_session, user, job)  # written around the service: no copy

    with pytest.raises(IntegrityError, match="ck_applications_job_or_snapshot"):
        await db_session.execute(delete(Job).where(Job.id == job.id))


async def test_two_applications_that_lost_their_jobs_do_not_collide(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    for _ in range(2):  # the unique (user, job) pair ignores NULL jobs
        job = await make_job(db_session, user)
        await make_application(db_session, user, job, job_source_name="feed")
        await db_session.execute(delete(Job).where(Job.id == job.id))

    assert len((await db_session.scalars(select(Application))).all()) == 2


async def test_deleting_the_user_deletes_the_application(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    await make_application(db_session, user, job)

    await db_session.execute(delete(User).where(User.id == user.id))

    assert (await db_session.scalars(select(Application))).all() == []


async def test_events_keep_their_order_inside_one_transaction(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    application = await make_application(db_session, user, job)
    steps = [
        (None, ApplicationStatus.SHORTLISTED),
        (ApplicationStatus.SHORTLISTED, ApplicationStatus.APPLIED),
        (ApplicationStatus.APPLIED, ApplicationStatus.REPLIED),
    ]
    for source_status, target in steps:
        db_session.add(
            ApplicationEvent(
                application_id=application.id, from_status=source_status, to_status=target
            )
        )
        await db_session.flush()

    rows = await db_session.execute(
        select(ApplicationEvent.from_status, ApplicationEvent.to_status)
        .where(ApplicationEvent.application_id == application.id)
        .order_by(ApplicationEvent.created_at)
    )

    assert [tuple(row) for row in rows] == steps


async def test_repr_never_shows_the_notes_or_the_draft(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    application = await make_application(
        db_session, user, job, notes="CANARY-NOTES", email_draft="CANARY-DRAFT"
    )

    shown = repr(application)

    assert "CANARY" not in shown
    assert str(application.id) in shown
