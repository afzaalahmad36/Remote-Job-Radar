"""Tracking jobs against a real Postgres: ownership, the unique job, events, counts, and the text
that stays out of lists."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AlreadyTrackedError, NotFoundError
from app.models import (
    Application,
    ApplicationEvent,
    ApplicationStatus,
    Job,
    JobMatch,
    Source,
    SourceType,
    User,
)
from app.schemas.application import ApplicationUpdate
from app.schemas.pagination import PageParams
from app.services import application_service as service

S = ApplicationStatus
FIRST_PAGE = PageParams(limit=20, offset=0)


async def make_user(session: AsyncSession) -> User:
    user = User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    session.add(user)
    await session.flush()
    return user


async def make_job(session: AsyncSession, owner: User, title: str = "Python developer") -> Job:
    source = Source(user_id=owner.id, type=SourceType.RSS, name="feed")
    session.add(source)
    await session.flush()
    job = Job(
        source_id=source.id,
        external_id=str(uuid.uuid4()),
        raw_text="Hiring a Python dev. " * 5,
        title=title,
    )
    session.add(job)
    await session.flush()
    return job


async def track(
    session: AsyncSession, user: User, job: Job, status: ApplicationStatus = S.SHORTLISTED
) -> uuid.UUID:
    return (await service.create_application(session, user.id, job.id, status)).row.application.id


async def event_pairs(session: AsyncSession, application_id: uuid.UUID) -> list[tuple[S | None, S]]:
    rows = await session.execute(
        select(ApplicationEvent.from_status, ApplicationEvent.to_status)
        .where(ApplicationEvent.application_id == application_id)
        .order_by(ApplicationEvent.created_at)
    )
    return [(a, b) for a, b in rows]


# --- create -------------------------------------------------------------------------------------


async def test_tracking_a_job_starts_shortlisted_with_one_event(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)

    detail = await service.create_application(db_session, user.id, job.id, S.SHORTLISTED)

    assert detail.row.application.status is S.SHORTLISTED
    assert detail.row.job.id == job.id
    assert detail.row.score is None  # no match row for this job
    assert (detail.notes, detail.email_draft) == (None, None)
    assert [(e.from_status, e.to_status) for e in detail.events] == [(None, S.SHORTLISTED)]


async def test_a_job_can_be_tracked_as_already_applied(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)

    detail = await service.create_application(db_session, user.id, job.id, S.APPLIED)

    assert detail.row.application.status is S.APPLIED
    assert [(e.from_status, e.to_status) for e in detail.events] == [(None, S.APPLIED)]


async def test_the_card_shows_the_users_own_match_score(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    other = await make_user(db_session)
    job = await make_job(db_session, user)
    for owner, score in ((user, 77), (other, 12)):
        db_session.add(
            JobMatch(
                user_id=owner.id,
                job_id=job.id,
                score=score,
                reasons={},
                scorer_version="score_v1",
                inputs_hash="0" * 64,
            )
        )
    await db_session.flush()

    detail = await service.create_application(db_session, user.id, job.id, S.SHORTLISTED)

    assert detail.row.score == 77


async def test_tracking_someone_elses_or_a_missing_job_is_not_found(
    db_session: AsyncSession,
) -> None:
    owner = await make_user(db_session)
    stranger = await make_user(db_session)
    job = await make_job(db_session, owner)

    with pytest.raises(NotFoundError):
        await service.create_application(db_session, stranger.id, job.id, S.SHORTLISTED)
    with pytest.raises(NotFoundError):
        await service.create_application(db_session, owner.id, uuid.uuid4(), S.SHORTLISTED)

    assert (await db_session.scalar(select(func.count()).select_from(Application))) == 0


async def test_tracking_a_job_twice_names_the_existing_application(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    first = await track(db_session, user, job)

    with pytest.raises(AlreadyTrackedError) as caught:
        await service.create_application(db_session, user.id, job.id, S.APPLIED)

    assert caught.value.extra == {"application_id": str(first)}
    # The refused insert undid only itself: the first application and its event are intact, and
    # the session still works.
    assert await event_pairs(db_session, first) == [(None, S.SHORTLISTED)]
    assert (await service.get_application(db_session, user.id, first)).row.application.id == first


# --- list ---------------------------------------------------------------------------------------


async def test_the_list_holds_only_the_users_own_applications(db_session: AsyncSession) -> None:
    me = await make_user(db_session)
    other = await make_user(db_session)
    mine = await track(db_session, me, await make_job(db_session, me))
    await track(db_session, other, await make_job(db_session, other))

    page = await service.list_applications(db_session, me.id, FIRST_PAGE)

    assert [row.application.id for row in page.rows] == [mine]
    assert page.total == 1
    assert sum(page.counts.values()) == 1


async def test_the_list_filters_by_status_but_the_counts_do_not(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    for status in (S.SHORTLISTED, S.SHORTLISTED, S.APPLIED, S.REJECTED):
        await track(db_session, user, await make_job(db_session, user), status)

    page = await service.list_applications(db_session, user.id, FIRST_PAGE, S.SHORTLISTED)

    assert len(page.rows) == 2 and page.total == 2
    assert {row.application.status for row in page.rows} == {S.SHORTLISTED}
    assert page.counts == {
        S.SHORTLISTED: 2,
        S.APPLIED: 1,
        S.REPLIED: 0,
        S.INTERVIEW: 0,
        S.OFFER: 0,
        S.REJECTED: 1,
    }


async def test_the_most_recently_changed_application_comes_first_and_pages_are_stable(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    ids = [await track(db_session, user, await make_job(db_session, user)) for _ in range(3)]
    # The test runs in one transaction, where now() never changes: spread the clocks by hand, then
    # move the oldest one so that it becomes the newest.
    for hours, application_id in ((1, ids[1]), (2, ids[2]), (3, ids[0])):
        await db_session.execute(
            update(Application)
            .where(Application.id == application_id)
            .values(updated_at=func.now() - timedelta(hours=hours))
        )
    await service.update_application(
        db_session, user.id, ids[0], ApplicationUpdate(status=S.APPLIED)
    )

    everything = await service.list_applications(db_session, user.id, FIRST_PAGE)
    first = await service.list_applications(db_session, user.id, PageParams(limit=2, offset=0))
    second = await service.list_applications(db_session, user.id, PageParams(limit=2, offset=2))

    assert [row.application.id for row in everything.rows] == [ids[0], ids[1], ids[2]]
    paged = [row.application.id for row in (*first.rows, *second.rows)]
    assert paged == [row.application.id for row in everything.rows]
    assert first.total == second.total == 3


async def test_a_list_card_says_whether_there_are_notes_and_a_draft_but_carries_neither(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    with_text = await track(db_session, user, await make_job(db_session, user))
    await service.update_application(
        db_session,
        user.id,
        with_text,
        ApplicationUpdate(notes="CANARY-NOTES", email_draft="CANARY-DRAFT"),
    )
    await track(db_session, user, await make_job(db_session, user))
    db_session.expunge_all()  # forget what the updates loaded: read the list from scratch

    page = await service.list_applications(db_session, user.id, FIRST_PAGE)

    flags = {row.application.id: (row.has_notes, row.has_draft) for row in page.rows}
    assert sorted(flags.values()) == [(False, False), (True, True)]
    assert flags[with_text] == (True, True)
    for row in page.rows:  # the text was never loaded into the objects the list returns
        assert {"notes", "email_draft"} <= inspect(row.application).unloaded


# --- detail -------------------------------------------------------------------------------------


async def test_the_detail_has_the_text_and_the_history_oldest_first(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    application_id = await track(db_session, user, await make_job(db_session, user))
    await service.update_application(
        db_session,
        user.id,
        application_id,
        ApplicationUpdate(status=S.APPLIED, notes="Sent on Monday", email_draft="Dear team"),
    )
    await service.update_application(
        db_session, user.id, application_id, ApplicationUpdate(status=S.REPLIED)
    )

    detail = await service.get_application(db_session, user.id, application_id)

    assert (detail.notes, detail.email_draft) == ("Sent on Monday", "Dear team")
    assert [(e.from_status, e.to_status) for e in detail.events] == [
        (None, S.SHORTLISTED),
        (S.SHORTLISTED, S.APPLIED),
        (S.APPLIED, S.REPLIED),
    ]


async def test_another_users_application_is_not_found(db_session: AsyncSession) -> None:
    owner = await make_user(db_session)
    stranger = await make_user(db_session)
    application_id = await track(db_session, owner, await make_job(db_session, owner))

    with pytest.raises(NotFoundError):
        await service.get_application(db_session, stranger.id, application_id)
    with pytest.raises(NotFoundError):
        await service.get_application(db_session, owner.id, uuid.uuid4())


# --- update -------------------------------------------------------------------------------------


async def test_any_status_can_move_to_any_other_and_each_move_is_an_event(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    application_id = await track(db_session, user, await make_job(db_session, user))

    for target in (S.REJECTED, S.SHORTLISTED, S.OFFER):  # backwards and skipping steps
        detail = await service.update_application(
            db_session, user.id, application_id, ApplicationUpdate(status=target)
        )
        assert detail.row.application.status is target

    assert await event_pairs(db_session, application_id) == [
        (None, S.SHORTLISTED),
        (S.SHORTLISTED, S.REJECTED),
        (S.REJECTED, S.SHORTLISTED),
        (S.SHORTLISTED, S.OFFER),
    ]


async def test_sending_the_current_status_again_adds_no_event(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    application_id = await track(db_session, user, await make_job(db_session, user))

    await service.update_application(
        db_session, user.id, application_id, ApplicationUpdate(status=S.SHORTLISTED)
    )

    assert await event_pairs(db_session, application_id) == [(None, S.SHORTLISTED)]


async def test_only_the_fields_that_were_sent_change(db_session: AsyncSession) -> None:
    user = await make_user(db_session)
    application_id = await track(db_session, user, await make_job(db_session, user))
    await service.update_application(
        db_session,
        user.id,
        application_id,
        ApplicationUpdate(notes="first notes", email_draft="first draft"),
    )

    detail = await service.update_application(
        db_session, user.id, application_id, ApplicationUpdate(notes="second notes")
    )
    assert (detail.notes, detail.email_draft) == ("second notes", "first draft")
    assert detail.row.application.status is S.SHORTLISTED

    cleared = await service.update_application(
        db_session, user.id, application_id, ApplicationUpdate(email_draft=None)
    )
    assert (cleared.notes, cleared.email_draft) == ("second notes", None)
    assert (cleared.row.has_notes, cleared.row.has_draft) == (True, False)


async def test_updating_someone_elses_application_is_not_found_and_changes_nothing(
    db_session: AsyncSession,
) -> None:
    owner = await make_user(db_session)
    stranger = await make_user(db_session)
    application_id = await track(db_session, owner, await make_job(db_session, owner))

    with pytest.raises(NotFoundError):
        await service.update_application(
            db_session, stranger.id, application_id, ApplicationUpdate(status=S.OFFER, notes="x")
        )

    detail = await service.get_application(db_session, owner.id, application_id)
    assert detail.row.application.status is S.SHORTLISTED and detail.notes is None
    assert len(detail.events) == 1


# --- delete -------------------------------------------------------------------------------------


async def test_deleting_an_application_removes_its_events_and_keeps_the_job(
    db_session: AsyncSession,
) -> None:
    user = await make_user(db_session)
    job = await make_job(db_session, user)
    application_id = await track(db_session, user, job)
    await service.update_application(
        db_session, user.id, application_id, ApplicationUpdate(status=S.APPLIED)
    )

    await service.delete_application(db_session, user.id, application_id)

    assert (await db_session.scalar(select(func.count()).select_from(ApplicationEvent))) == 0
    assert await db_session.get(Job, job.id) is not None
    # ...and the job can be tracked again, from the start.
    again = await service.create_application(db_session, user.id, job.id, S.SHORTLISTED)
    assert len(again.events) == 1


async def test_deleting_someone_elses_application_is_not_found_and_keeps_it(
    db_session: AsyncSession,
) -> None:
    owner = await make_user(db_session)
    stranger = await make_user(db_session)
    application_id = await track(db_session, owner, await make_job(db_session, owner))

    with pytest.raises(NotFoundError):
        await service.delete_application(db_session, stranger.id, application_id)
    with pytest.raises(NotFoundError):
        await service.delete_application(db_session, owner.id, uuid.uuid4())

    assert (await service.get_application(db_session, owner.id, application_id)).row
