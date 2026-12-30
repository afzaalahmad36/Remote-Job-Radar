import uuid
from datetime import date

from fastapi import APIRouter, Depends, Response, status

from app.api_deps import CurrentUserDep, PageDep, QuotasDep, SessionDep, rate_limit_write
from app.models.application import ApplicationStatus
from app.schemas.application import (
    ApplicationCreate,
    ApplicationDetailOut,
    ApplicationEventOut,
    ApplicationOut,
    ApplicationPage,
    ApplicationSnapshotOut,
    ApplicationUpdate,
    DraftOut,
    StatusCountsOut,
)
from app.schemas.match import MatchJobOut
from app.services import application_service as service
from app.services import draft_service

# Every endpoint takes CurrentUserDep, so all of them answer 401 without a valid access token.
# Someone else's application or job is a 404, never a 403.
router = APIRouter(prefix="/applications", tags=["applications"])


def _card(row: service.ApplicationRow) -> ApplicationOut:
    return ApplicationOut(
        id=row.application.id,
        status=row.application.status,
        job=MatchJobOut.model_validate(row.job) if row.job is not None else None,
        snapshot=ApplicationSnapshotOut(
            title=row.application.job_title,
            company=row.application.job_company,
            apply_url=row.application.job_apply_url,
            apply_email=row.application.job_apply_email,
            source_name=row.application.job_source_name,
            post_url=row.application.job_post_url,
        ),
        score=row.score,
        has_notes=row.has_notes,
        has_draft=row.has_draft,
        follow_up_on=row.application.follow_up_on,
        created_at=row.application.created_at,
        updated_at=row.application.updated_at,
    )


def _detail(detail: service.ApplicationDetail) -> ApplicationDetailOut:
    return ApplicationDetailOut(
        **_card(detail.row).model_dump(),
        notes=detail.notes,
        email_draft=detail.email_draft,
        events=[
            ApplicationEventOut(
                from_status=event.from_status,
                to_status=event.to_status,
                created_at=event.created_at,
            )
            for event in detail.events
        ],
    )


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limit_write)])
async def track_job(
    body: ApplicationCreate, user: CurrentUserDep, session: SessionDep, quotas: QuotasDep
) -> ApplicationDetailOut:
    """Start tracking one of your jobs (first status: shortlisted, unless you say otherwise).

    A job you already track is 409 `already_tracked`, and the body carries its `application_id`.
    A job that is not yours, or does not exist, is 404. You may track a limited number of jobs:
    409 `quota_exceeded`, with `quota` and `limit` in the body.
    """
    detail = await service.create_application(session, user.id, body.job_id, body.status, quotas)
    return _detail(detail)


@router.get("")
async def list_applications(
    user: CurrentUserDep,
    session: SessionDep,
    page: PageDep,
    status: ApplicationStatus | None = None,
    due_by: date | None = None,
) -> ApplicationPage:
    """Your applications, most recently changed first; optionally only one status.

    `due_by` (a date, such as your today) keeps only those with a `follow_up_on` on that day or
    before, oldest first. `counts` gives the number in every status whatever the filters are,
    so a board can label all its columns from one request. A card carries no notes and no draft,
    only whether they exist.
    """
    data = await service.list_applications(session, user.id, page, status, due_by)
    return ApplicationPage(
        items=[_card(row) for row in data.rows],
        total=data.total,
        limit=page.limit,
        offset=page.offset,
        counts=StatusCountsOut(**{key.value: count for key, count in data.counts.items()}),
    )


@router.get("/{application_id}")
async def get_application(
    application_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> ApplicationDetailOut:
    """One application with its notes, its draft and its history (oldest event first)."""
    return _detail(await service.get_application(session, user.id, application_id))


@router.patch("/{application_id}", dependencies=[Depends(rate_limit_write)])
async def update_application(
    application_id: uuid.UUID,
    body: ApplicationUpdate,
    user: CurrentUserDep,
    session: SessionDep,
) -> ApplicationDetailOut:
    """Change the status, the notes, the draft or the reminder; only the fields you send change.

    Any status may move to any other, and each move is recorded as an event. `notes` or
    `email_draft` set to null (or blank) clears it. A move to applied sets `follow_up_on` to a
    week from now and any other move removes it, unless you send your own date (or null) with it.
    Nothing is ever sent by the app.
    """
    return _detail(await service.update_application(session, user.id, application_id, body))


@router.delete(
    "/{application_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit_write)],
)
async def delete_application(
    application_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> Response:
    """Stop tracking the job: the application, its notes, draft and history are deleted. The job
    stays where it is."""
    await service.delete_application(session, user.id, application_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{application_id}/draft")
async def draft_email(
    application_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> DraftOut:
    """A template email for this application, for you to edit and send yourself.

    Built from the job's public fields, the skills your CV and the job both name, and the name,
    links and projects saved in your profile (at most 2 projects, those that share skills with
    the job). No model is used and nothing is stored or sent: save what you keep with PATCH
    `email_draft`.
    """
    draft = await draft_service.draft_email(session, user.id, application_id)
    return DraftOut(subject=draft.subject, body=draft.body, mailto=draft.mailto)
