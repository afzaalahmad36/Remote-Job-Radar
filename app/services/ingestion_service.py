import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.quotas import DEFAULT_QUOTAS, Quotas
from app.ingestion.base import FetchError, RawJob, SourceFetcher
from app.ingestion.company_board import CompanyBoardFetcher
from app.ingestion.rss import RssFetcher
from app.ingestion.text import MAX_TEXT_CHARS
from app.models import ExtractionStatus, Job, Source, SourceType
from app.services.quota_service import job_room

logger = logging.getLogger(__name__)

MAX_ERROR_LENGTH = 500  # the sources.last_error column size
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)  # for a post that gives no date: the oldest
# Shown on the source when posts were left out. Not an error of the feed: the sync still counts as
# a success (last_synced_at moves), only this notice replaces the usual empty `last_error`.
JOB_LIMIT_NOTICE = (
    "Job limit reached ({limit}). New posts are not stored: delete a source to make room."
)


@dataclass(frozen=True)
class IngestionSummary:
    fetched: int  # posts the source returned
    inserted: int  # new jobs stored
    skipped: int  # posts not stored: already known, repeated inside the feed, or empty
    error: str | None  # short sanitized reason if the sync failed, else None
    new_job_ids: tuple[uuid.UUID, ...] = ()  # the jobs this sync actually inserted
    over_quota: bool = False  # posts were left out because the user's job limit is reached


def default_fetchers() -> dict[SourceType, SourceFetcher]:
    """One fetcher per supported source type. Telegram is added here in a later step."""
    return {
        SourceType.RSS: RssFetcher(),
        SourceType.COMPANY_BOARD: CompanyBoardFetcher(),
    }


async def ingest_source(
    session: AsyncSession,
    source: Source,
    fetchers: Mapping[SourceType, SourceFetcher] | None = None,
    now: datetime | None = None,
    quotas: Quotas = DEFAULT_QUOTAS,
) -> IngestionSummary:
    """Fetch one source and store its new posts as jobs. Never raises for a failing source.

    Safe to run again at any time (idempotent): a post is identified by `external_id`, and the
    insert skips posts that already exist for this source (ON CONFLICT DO NOTHING), so re-runs,
    retries and overlapping runs cannot create duplicates.

    A failure (timeout, oversize, bad XML, unsafe URL, HTTP error, ...) is recorded in
    `source.last_error` as a short sanitized message and returned in the summary; it does not
    raise, so one broken source cannot affect the others. A success clears `last_error`.
    Database errors are not caught: they are infrastructure problems, not a source's fault.

    The user may own `quotas.max_jobs` posts in all. When a sync would pass that, only the newest
    of the new posts that fit are stored, the rest are left out (nothing is deleted), and the
    source shows `JOB_LIMIT_NOTICE`.

    Two syncs of the same source at once are safe: both may fetch, but the unique constraint
    plus ON CONFLICT DO NOTHING means each post is stored exactly once (by whichever insert
    gets there first), and rows are inserted in a fixed order so the two cannot deadlock.
    """
    now = now or datetime.now(UTC)
    # End the transaction the caller's lookups started *before* waiting on the network, so no
    # database connection sits "idle in transaction" for up to ~20 s while a slow feed answers.
    # (The session keeps `source` loaded: expire_on_commit is off.) Writing starts a new one.
    await session.commit()
    fetcher = (fetchers if fetchers is not None else default_fetchers()).get(source.type)
    try:
        if fetcher is None:
            raise FetchError("Unsupported source type")
        result = await fetcher.fetch(source)
    except FetchError as error:
        return await _record_failure(session, source, str(error))
    except Exception:  # last resort for a fetcher bug; the real cause goes to the log only
        logger.exception("Unexpected error while fetching source %s", source.id)
        return await _record_failure(session, source, "Unexpected error while fetching")

    jobs, over_quota = await _within_job_quota(session, source, result.jobs, quotas.max_jobs)
    new_job_ids = await _insert_jobs(session, source.id, jobs)
    inserted = len(new_job_ids)
    source.last_synced_at = now
    source.last_error = JOB_LIMIT_NOTICE.format(limit=quotas.max_jobs) if over_quota else None
    if not result.not_modified:  # on a 304 we keep the validators we already have
        source.etag = result.etag
        source.last_modified = result.last_modified
    await session.commit()
    return IngestionSummary(
        fetched=result.fetched,
        inserted=inserted,
        skipped=max(result.fetched - inserted, 0),
        error=None,
        new_job_ids=new_job_ids,
        over_quota=over_quota,
    )


async def _within_job_quota(
    session: AsyncSession, source: Source, jobs: list[RawJob], limit: int
) -> tuple[list[RawJob], bool]:
    """The posts to store, and whether some were left out because of the user's job limit.

    Posts already stored do not use room (the insert skips them), so only the new ones are
    counted. If they do not all fit, the newest ones that do are kept.
    """
    if not jobs:
        return jobs, False
    known = set(
        await session.scalars(
            select(Job.external_id).where(
                Job.source_id == source.id, Job.external_id.in_([j.external_id for j in jobs])
            )
        )
    )
    new = [job for job in jobs if job.external_id not in known]
    room = await job_room(session, source.user_id, limit)
    if len(new) <= room:
        return jobs, False
    newest_first = sorted(new, key=lambda job: job.posted_at or EPOCH, reverse=True)
    return newest_first[:room], True


async def _record_failure(session: AsyncSession, source: Source, message: str) -> IngestionSummary:
    source.last_error = message[:MAX_ERROR_LENGTH]
    await session.commit()
    return IngestionSummary(fetched=0, inserted=0, skipped=0, error=source.last_error)


async def _insert_jobs(
    session: AsyncSession, source_id: uuid.UUID, jobs: list[RawJob]
) -> tuple[uuid.UUID, ...]:
    """Insert the posts that are new for this source and return the ids of the new rows."""
    if not jobs:
        return ()
    rows = [
        {
            "id": uuid.uuid4(),
            "source_id": source_id,
            "external_id": job.external_id,
            # Capped here too, so no fetcher (RSS today, Telegram later) can store a huge text.
            "raw_text": job.raw_text[:MAX_TEXT_CHARS],
            "posted_at": job.posted_at,
            "post_url": job.post_url,
            "extraction_status": ExtractionStatus.PENDING,
        }
        # A fixed order means two overlapping syncs take their row locks in the same order,
        # which rules out a deadlock between them.
        for job in sorted(jobs, key=lambda j: j.external_id)
    ]
    statement = (
        insert(Job)
        .values(rows)
        # (source_id, external_id) is unique: an existing post is silently skipped, not an error.
        .on_conflict_do_nothing(index_elements=["source_id", "external_id"])
        .returning(Job.id)
    )
    return tuple((await session.execute(statement)).scalars().all())  # RETURNING: new rows only
