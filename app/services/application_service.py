"""Tracking jobs the user is applying for: the application, its notes and draft, its history.

Every function takes the `user_id` and reaches jobs only through their owner (a job belongs to a
user through its source). Someone else's application or job is the same `NotFoundError` as a
missing one. Nothing here sends anything: the user applies by hand and moves the card.

The notes and the draft are personal data: they are read and written here, and never logged.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.core.exceptions import AlreadyTrackedError, NotFoundError
from app.core.quotas import DEFAULT_QUOTAS, Quotas
from app.models import Application, ApplicationEvent, ApplicationStatus, Job, JobMatch
from app.schemas.application import ApplicationUpdate
from app.schemas.pagination import PageParams
from app.services.application_snapshot import refresh_snapshots
from app.services.job_service import get_owned_job
from app.services.quota_service import ensure_application_room

FOLLOW_UP_AFTER = timedelta(days=7)


@dataclass(frozen=True)
class Tracking:
    """That the user tracks a job, and where it stands. Never the notes or the draft."""

    application_id: uuid.UUID
    status: ApplicationStatus


@dataclass(frozen=True)
class ApplicationRow:
    """One card: the application (without its text), its job and the job's score. `job` is None
    once the post was deleted; the application's own `job_*` fields are what is left of it."""

    application: Application
    job: Job | None
    score: int | None
    has_notes: bool
    has_draft: bool


@dataclass(frozen=True)
class ApplicationPageData:
    rows: list[ApplicationRow]
    total: int
    counts: dict[ApplicationStatus, int]


@dataclass(frozen=True)
class ApplicationDetail:
    row: ApplicationRow
    notes: str | None
    email_draft: str | None
    events: list[ApplicationEvent]


def _today() -> date:
    """The date in UTC. The user's own may differ by one near midnight; the API does not know
    their time zone, and a day more or less does not matter to a reminder a week away."""
    return datetime.now(UTC).date()


def default_follow_up(status: ApplicationStatus, today: date) -> date | None:
    """The reminder a status starts with: a week after applying, none for any other. So a move
    away from applied removes a reminder that no longer makes sense."""
    return today + FOLLOW_UP_AFTER if status is ApplicationStatus.APPLIED else None


async def create_application(
    session: AsyncSession,
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    status: ApplicationStatus,
    quotas: Quotas = DEFAULT_QUOTAS,
) -> ApplicationDetail:
    """Start tracking one of the user's jobs, and record the first event.

    Raises NotFoundError for a job that is not the user's, QuotaExceededError when they already
    track `quotas.max_applications`, and AlreadyTrackedError (carrying the existing
    application's id) when the job is tracked already. The unique constraint is what
    decides, so two requests racing for one job cannot both win.
    """
    await get_owned_job(session, user_id, job_id)
    await ensure_application_room(session, user_id, quotas.max_applications)
    application = Application(
        user_id=user_id,
        job_id=job_id,
        status=status,
        follow_up_on=default_follow_up(status, _today()),
    )
    try:
        # A savepoint: a refused insert undoes only itself and leaves the session usable.
        async with session.begin_nested():
            session.add(application)
            await session.flush()
    except IntegrityError:
        existing = await session.scalar(
            select(Application.id).where(
                Application.user_id == user_id, Application.job_id == job_id
            )
        )
        if existing is None:
            raise  # not the duplicate we know about: let it be a 500, never hide it
        raise AlreadyTrackedError(existing) from None
    await refresh_snapshots(session, Application.id == application.id)
    session.add(ApplicationEvent(application_id=application.id, to_status=status))
    await session.commit()
    return await _detail(session, user_id, application.id)


async def list_applications(
    session: AsyncSession,
    user_id: uuid.UUID,
    page: PageParams,
    status: ApplicationStatus | None = None,
    due_by: date | None = None,
) -> ApplicationPageData:
    """One page of the user's applications, most recently changed first, and the count of each
    status (the counts ignore the filters, so a board can label every column from one request).

    With `due_by`, only those to follow up on that day or before, the longest waiting first.
    """
    wanted = [Application.user_id == user_id]
    if status is not None:
        wanted.append(Application.status == status)
    order: ColumnElement[Any] = Application.updated_at.desc()
    if due_by is not None:
        wanted.append(Application.follow_up_on <= due_by)  # NULL (no reminder) never matches
        order = Application.follow_up_on.asc()
    total = await session.scalar(select(func.count()).select_from(Application).where(*wanted))
    rows = await session.execute(
        _card_query()
        .where(*wanted)
        # id breaks ties, so pages are stable
        .order_by(order, Application.id.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    return ApplicationPageData(
        rows=[_row(*row) for row in rows],
        total=total or 0,
        counts=await _counts(session, user_id),
    )


async def tracking_for_jobs(
    session: AsyncSession, user_id: uuid.UUID, job_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Tracking]:
    """Which of these jobs the user tracks: one query for a whole page of a list.

    Lists of jobs and matches show a "tracked" state with it. Only the id and the status are
    selected, so the text columns are never read.
    """
    if not job_ids:
        return {}
    rows = await session.execute(
        select(Application.job_id, Application.id, Application.status).where(
            Application.user_id == user_id, Application.job_id.in_(job_ids)
        )
    )
    # A row found by its job id has one; the test is for the type checker.
    return {job_id: Tracking(app_id, status) for job_id, app_id, status in rows if job_id}


async def get_application(
    session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> ApplicationDetail:
    """The user's application with its notes, draft and events, or NotFoundError."""
    return await _detail(session, user_id, application_id)


async def update_application(
    session: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    changes: ApplicationUpdate,
) -> ApplicationDetail:
    """Apply the fields the user sent. A new status adds one event, in the same transaction, and
    sets the reminder that status starts with; sending the current status again does neither.

    The row is locked (`FOR UPDATE`) while it changes, so two moves at once are applied one after
    the other and each event records the status that was really there before it. The copy of the
    job is refreshed in the same transaction (extraction may have filled it in since).
    """
    application = await session.scalar(
        select(Application)
        .where(Application.id == application_id, Application.user_id == user_id)
        .with_for_update()
    )
    if application is None:
        raise NotFoundError("Application not found")
    sent = changes.model_fields_set
    if "notes" in sent:
        application.notes = changes.notes
    if "email_draft" in sent:
        application.email_draft = changes.email_draft
    if changes.status is not None and changes.status != application.status:
        session.add(
            ApplicationEvent(
                application_id=application.id,
                from_status=application.status,
                to_status=changes.status,
            )
        )
        application.status = changes.status
        application.follow_up_on = default_follow_up(changes.status, _today())
    if "follow_up_on" in sent:  # after the status, so the user's own date wins
        application.follow_up_on = changes.follow_up_on
    await refresh_snapshots(session, Application.id == application.id)
    await session.commit()
    return await _detail(session, user_id, application_id)


async def delete_application(
    session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> None:
    """Stop tracking the job. Its events go with it; the job itself stays."""
    application = await session.scalar(
        select(Application).where(Application.id == application_id, Application.user_id == user_id)
    )
    if application is None:
        raise NotFoundError("Application not found")
    await session.delete(application)
    await session.commit()


def _card_query() -> Select[Any]:
    """The card's columns. The notes and the draft are deferred (not loaded): a list needs only
    to know whether they exist. The job is NULL once deleted, and the score (the user's own: a
    match row is per user and job) NULL without a match: outer joins, which the column types
    cannot say, hence `Any`.

    `populate_existing` re-reads an application the session already holds: the copy of the job is
    written by a bulk UPDATE, which does not change loaded objects."""
    return (
        select(
            Application,
            Job,
            JobMatch.score,
            Application.notes.is_not(None),
            Application.email_draft.is_not(None),
        )
        .outerjoin(Job, Job.id == Application.job_id)
        .outerjoin(
            JobMatch,
            and_(JobMatch.job_id == Application.job_id, JobMatch.user_id == Application.user_id),
        )
        .options(defer(Application.notes), defer(Application.email_draft))
        .execution_options(populate_existing=True)
    )


def _row(
    application: Application, job: Job | None, score: int | None, has_notes: bool, has_draft: bool
) -> ApplicationRow:
    return ApplicationRow(application, job, score, has_notes, has_draft)


async def _counts(session: AsyncSession, user_id: uuid.UUID) -> dict[ApplicationStatus, int]:
    rows = await session.execute(
        select(Application.status, func.count())
        .where(Application.user_id == user_id)
        .group_by(Application.status)
    )
    found = {status: count for status, count in rows}
    return {status: found.get(status, 0) for status in ApplicationStatus}


async def _detail(
    session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> ApplicationDetail:
    result = await session.execute(
        _card_query().where(Application.id == application_id, Application.user_id == user_id)
    )
    found = result.first()
    if found is None:
        raise NotFoundError("Application not found")
    # The text is read on its own, fresh from the database, so a card never carries it.
    text_columns = (
        await session.execute(
            select(Application.notes, Application.email_draft).where(
                Application.id == application_id
            )
        )
    ).one()
    events = await session.scalars(
        select(ApplicationEvent)
        .where(ApplicationEvent.application_id == application_id)
        .order_by(ApplicationEvent.created_at, ApplicationEvent.id)
    )
    return ApplicationDetail(
        row=_row(*found),
        notes=text_columns.notes,
        email_draft=text_columns.email_draft,
        events=list(events),
    )
