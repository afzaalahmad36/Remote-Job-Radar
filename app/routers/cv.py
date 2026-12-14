import logging

from fastapi import APIRouter, Depends, Request, Response, status

from app.api_deps import (
    CurrentUserDep,
    CvEmbeddingQueueDep,
    MatchQueueDep,
    SessionDep,
    SettingsDep,
    rate_limit_cv,
    rate_limit_write,
)
from app.core.exceptions import CvTooLargeError, QueueUnavailableError
from app.schemas.cv import (
    CvRead,
    CvSkillsRead,
    CvSkillsWrite,
    CvSuggestionsOut,
    SenioritySuggestionOut,
    YearsSuggestionOut,
)
from app.services import cv_service, match_status_service
from app.services.cv_service import CvLimits, SkillsView

logger = logging.getLogger(__name__)

# Every endpoint takes CurrentUserDep, so all of them answer 401 without a valid access token.
router = APIRouter(prefix="/cv", tags=["cv"])

# The body is the file itself (not multipart/form-data). Starlette's multipart parser would
# write any upload over 1 MB to a temporary file on disk; reading the raw body ourselves keeps
# the CV in memory only and lets us stop at the byte limit.
_UPLOAD_BODY_DOC = {
    "requestBody": {
        "required": True,
        "content": {
            "application/pdf": {"schema": {"type": "string", "format": "binary"}},
            "text/plain": {"schema": {"type": "string"}},
        },
    }
}


async def read_limited_body(request: Request, max_bytes: int) -> bytes:
    """The request body, or CvTooLargeError as soon as it is known to exceed `max_bytes`."""
    too_large = CvTooLargeError(f"The CV is larger than {max_bytes // 1024} KB.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise too_large
    body = bytearray()
    async for chunk in request.stream():  # a chunk at a time, so a huge body is never buffered
        body += chunk
        if len(body) > max_bytes:
            raise too_large
    return bytes(body)


@router.put("", dependencies=[Depends(rate_limit_cv)], openapi_extra=_UPLOAD_BODY_DOC)
async def put_cv(
    request: Request,
    user: CurrentUserDep,
    session: SessionDep,
    settings: SettingsDep,
    embedding_queue: CvEmbeddingQueueDep,
    match_queue: MatchQueueDep,
) -> CvRead:
    """Upload (or replace) your CV: send the PDF or plain text itself as the request body, with
    `Content-Type: application/pdf` or `text/plain`. Only the text is kept, with emails, phone
    numbers and links masked; the file is discarded. Uploading again replaces the CV and also
    **discards any skills you edited** (they are read from the new text)."""
    # The sign-in lookup opened a transaction. Close it before the slow part (a body that
    # arrives over a slow link, then a PDF read of up to 10 s): the database ends a transaction
    # that sits idle for 30 s (app/db/engine_options.py). `user` stays readable (see
    # expire_on_commit in app/db/session.py).
    await session.commit()
    data = await read_limited_body(request, settings.cv_max_file_bytes)
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    limits = CvLimits(
        max_pages=settings.cv_max_pages,
        max_chars=settings.cv_max_chars,
        pdf_timeout_seconds=settings.cv_pdf_timeout_seconds,
        pdf_memory_limit_mb=settings.cv_pdf_memory_limit_mb,
    )
    cv = await cv_service.save_cv(session, user.id, data, content_type, limits)
    # The embedding is made later, on this machine, by the embed worker; a failed publish never
    # fails the upload (the embedding sweep finds a CV without a vector).
    try:
        await embedding_queue.enqueue_cv_embedding(user.id)
    except QueueUnavailableError:
        logger.warning("The CV of user %s was not queued for embedding; the sweep will", user.id)
    if settings.embedding_provider == "none":
        # Nothing will be embedded, so nothing else will ask for scoring: ask now (skills
        # only). With embeddings on, the embedding task asks when the vector is stored.
        await match_status_service.publish_request(match_queue, user.id)
    return CvRead.model_validate(cv)


@router.get("")
async def get_cv(user: CurrentUserDep, session: SessionDep) -> CvRead:
    return CvRead.model_validate(await cv_service.get_cv(session, user.id))


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit_write)])
async def delete_cv(
    user: CurrentUserDep, session: SessionDep, match_queue: MatchQueueDep
) -> Response:
    """Delete your CV (its text included) permanently, and the matches ranked against it."""
    await cv_service.delete_cv(session, user.id)
    await match_status_service.publish_request(match_queue, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _skills_read(view: SkillsView) -> CvSkillsRead:
    years, level = view.suggestions.years_of_experience, view.suggestions.seniority
    return CvSkillsRead(
        skills=view.skills,
        edited=view.edited,
        suggestions=CvSuggestionsOut(
            years_of_experience=(
                YearsSuggestionOut(value=years.value, match=years.match) if years else None
            ),
            seniority=(
                SenioritySuggestionOut(value=level.value, match=level.match) if level else None
            ),
        ),
        updated_at=view.updated_at,
    )


@router.get("/skills")
async def get_skills(user: CurrentUserDep, session: SessionDep) -> CvSkillsRead:
    """Your skills (found in the CV, or the list you saved) and suggestions for years of
    experience and seniority. The suggestions are only shown to you; nothing scores with them.
    A CV stored before skills existed has an empty list until you save one or upload again."""
    return _skills_read(await cv_service.get_skills(session, user.id))


@router.put("/skills", dependencies=[Depends(rate_limit_write)])
async def put_skills(
    body: CvSkillsWrite, user: CurrentUserDep, session: SessionDep, match_queue: MatchQueueDep
) -> CvSkillsRead:
    """Replace your skills with this list. Names the dictionary knows are spelled its way.
    Uploading a new CV later discards this list and reads the skills from the new text.
    Your matches are scored again in the background."""
    view = await cv_service.save_skills(session, user.id, body.skills)
    await match_status_service.publish_request(match_queue, user.id)
    return _skills_read(view)
