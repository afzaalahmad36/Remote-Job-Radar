"""What one user may own, and how often one may write: sources, tracked jobs, stored posts."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api_deps import get_quotas, get_resolver
from app.core.config import Settings
from app.core.exceptions import QuotaExceededError
from app.core.quotas import DEFAULT_QUOTAS, Quotas
from app.core.rate_limit import RateLimiter
from app.ingestion.base import FetchResult, RawJob
from app.models import ApplicationEvent, Job, Source, SourceType, User
from app.schemas.source import SourceCreate
from app.services import source_service
from app.services.ingestion_service import JOB_LIMIT_NOTICE, ingest_source
from tests.auth_helpers import auth_headers
from tests.fakes import FakeAttemptStore, FakeResolver

SOURCES = "/api/v1/sources"
APPLICATIONS = "/api/v1/applications"
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def limit(app: FastAPI, **numbers: int) -> None:
    """Run this test's app with small limits."""
    app.dependency_overrides[get_quotas] = lambda: Quotas(**numbers)
    app.dependency_overrides[get_resolver] = lambda: FakeResolver()


def rss(n: int) -> dict[str, Any]:
    return {"type": "rss", "name": f"feed {n}", "config": {"url": f"https://example.com/{n}.xml"}}


async def add_source(client: AsyncClient, headers: dict[str, str], n: int) -> Response:
    return await client.post(SOURCES, json=rss(n), headers=headers)


@pytest.fixture
async def ann(db_client: AsyncClient) -> dict[str, str]:
    return await auth_headers(db_client, "ann@example.com")


@pytest.fixture
async def bob(db_client: AsyncClient) -> dict[str, str]:
    return await auth_headers(db_client, "bob@example.com")


async def user_id(session: AsyncSession, email: str) -> uuid.UUID:
    found = await session.scalar(select(User.id).where(User.email == email))
    assert found is not None
    return found


# --- the defaults and the settings ---------------------------------------------------------------


def test_the_settings_defaults_are_the_defaults_of_the_quotas_object(settings: Settings) -> None:
    """A service called without quotas uses DEFAULT_QUOTAS: it must be what production runs with
    unless someone chose otherwise."""
    assert settings.quotas == DEFAULT_QUOTAS == Quotas(20, 1_000, 5_000)


def test_the_limits_come_from_the_environment(settings: Settings) -> None:
    changed = settings.model_copy(
        update={"max_sources_per_user": 3, "max_applications_per_user": 4, "max_jobs_per_user": 5}
    )

    assert changed.quotas == Quotas(max_sources=3, max_applications=4, max_jobs=5)


@pytest.mark.parametrize(
    "name",
    [
        "max_sources_per_user",
        "max_applications_per_user",
        "max_jobs_per_user",
        "write_rate_limit_attempts",
        "write_rate_limit_window_seconds",
    ],
)
def test_a_limit_must_be_at_least_one(settings: Settings, name: str) -> None:
    values = settings.model_dump() | {name: 0}

    with pytest.raises(ValueError):
        Settings.model_validate(values)


# --- sources -------------------------------------------------------------------------------------


async def test_the_source_after_the_limit_is_refused_with_what_the_client_needs(
    app: FastAPI, db_client: AsyncClient, ann: dict[str, str]
) -> None:
    limit(app, max_sources=2)

    first = await add_source(db_client, ann, 1)
    second = await add_source(db_client, ann, 2)
    third = await add_source(db_client, ann, 3)

    assert (first.status_code, second.status_code) == (201, 201)
    assert third.status_code == 409
    assert third.json() == {
        "detail": "You have reached the limit of 2 sources. Delete one to add another.",
        "code": "quota_exceeded",
        "quota": "sources",
        "limit": 2,
    }


async def test_deleting_a_source_makes_room_and_other_users_are_not_affected(
    app: FastAPI, db_client: AsyncClient, ann: dict[str, str], bob: dict[str, str]
) -> None:
    limit(app, max_sources=1)
    created = await add_source(db_client, ann, 1)
    assert (await add_source(db_client, ann, 2)).status_code == 409

    assert (await add_source(db_client, bob, 1)).status_code == 201  # bob has none yet
    await db_client.delete(f"{SOURCES}/{created.json()['id']}", headers=ann)
    again = await add_source(db_client, ann, 2)

    assert again.status_code == 201


async def test_an_inactive_source_still_counts(
    app: FastAPI, db_client: AsyncClient, ann: dict[str, str]
) -> None:
    """Otherwise "pause" would be a way round the limit, and then a bulk switch-on."""
    limit(app, max_sources=1)
    created = await add_source(db_client, ann, 1)
    await db_client.patch(
        f"{SOURCES}/{created.json()['id']}", json={"is_active": False}, headers=ann
    )

    assert (await add_source(db_client, ann, 2)).status_code == 409


async def test_a_duplicate_url_is_still_reported_as_a_duplicate(
    app: FastAPI, db_client: AsyncClient, ann: dict[str, str]
) -> None:
    limit(app, max_sources=1)
    await add_source(db_client, ann, 1)

    response = await add_source(db_client, ann, 1)  # the same URL again, at the limit

    assert response.json()["code"] == "duplicate_source"


async def test_two_requests_at_once_cannot_both_pass_the_limit(factory: Any) -> None:
    """Two real transactions: without the lock on the user, both count zero and both insert."""
    async with factory() as session, session.begin():
        user = User(email=f"{uuid.uuid4()}@extraction.test", hashed_password="x")
        session.add(user)
    owner = user.id

    class Slow:
        """Answers after a moment, so that all the requests reach the count together."""

        async def __call__(self, host: str) -> list[str]:
            await asyncio.sleep(0.3)
            return await FakeResolver()(host)

    async def create(n: int) -> str:
        async with factory() as session:
            try:
                await source_service.create_source(
                    session,
                    owner,
                    SourceCreate.model_validate(rss(n)),
                    Slow(),
                    Quotas(max_sources=1),
                )
            except QuotaExceededError:
                return "refused"
        return "created"

    outcomes = await asyncio.gather(*(create(n) for n in range(4)))

    assert sorted(outcomes) == ["created", "refused", "refused", "refused"]
    async with factory() as session:
        count = await session.scalar(
            select(func.count()).select_from(Source).where(Source.user_id == owner)
        )
    assert count == 1


# --- tracked jobs --------------------------------------------------------------------------------


async def make_jobs(session: AsyncSession, owner: uuid.UUID, count: int) -> list[uuid.UUID]:
    source = Source(user_id=owner, type=SourceType.RSS, name="feed")
    session.add(source)
    await session.flush()
    jobs = [
        Job(
            source_id=source.id,
            external_id=str(uuid.uuid4()),
            raw_text="Hiring. " * 10,
            title="Dev",
        )
        for _ in range(count)
    ]
    session.add_all(jobs)
    await session.flush()
    return [job.id for job in jobs]


async def track(client: AsyncClient, headers: dict[str, str], job: uuid.UUID) -> Response:
    return await client.post(APPLICATIONS, json={"job_id": str(job)}, headers=headers)


async def test_the_job_after_the_limit_cannot_be_tracked(
    app: FastAPI, db_client: AsyncClient, db_session: AsyncSession, ann: dict[str, str]
) -> None:
    limit(app, max_applications=2)
    jobs = await make_jobs(db_session, await user_id(db_session, "ann@example.com"), 3)

    statuses = [(await track(db_client, ann, job)).status_code for job in jobs]
    refused = await track(db_client, ann, jobs[2])

    assert statuses == [201, 201, 409]
    assert refused.json() == {
        "detail": "You have reached the limit of 2 tracked jobs. Delete one to add another.",
        "code": "quota_exceeded",
        "quota": "applications",
        "limit": 2,
    }


async def test_stopping_to_track_one_makes_room_and_others_are_not_affected(
    app: FastAPI,
    db_client: AsyncClient,
    db_session: AsyncSession,
    ann: dict[str, str],
    bob: dict[str, str],
) -> None:
    limit(app, max_applications=1)
    ann_jobs = await make_jobs(db_session, await user_id(db_session, "ann@example.com"), 2)
    bob_jobs = await make_jobs(db_session, await user_id(db_session, "bob@example.com"), 1)
    first = await track(db_client, ann, ann_jobs[0])
    assert (await track(db_client, ann, ann_jobs[1])).status_code == 409

    assert (await track(db_client, bob, bob_jobs[0])).status_code == 201
    await db_client.delete(f"{APPLICATIONS}/{first.json()['id']}", headers=ann)

    assert (await track(db_client, ann, ann_jobs[1])).status_code == 201
    events = await db_session.scalar(select(func.count()).select_from(ApplicationEvent))
    # three were tracked and one was stopped (its event goes with it); the refused one left nothing
    assert events == 2


async def test_a_job_already_tracked_is_still_reported_as_tracked_below_the_limit(
    app: FastAPI, db_client: AsyncClient, db_session: AsyncSession, ann: dict[str, str]
) -> None:
    limit(app, max_applications=5)
    [job] = await make_jobs(db_session, await user_id(db_session, "ann@example.com"), 1)
    await track(db_client, ann, job)

    assert (await track(db_client, ann, job)).json()["code"] == "already_tracked"


# --- stored posts --------------------------------------------------------------------------------


class Fetcher:
    """A source that returns the posts it was given."""

    def __init__(self, posts: list[RawJob]) -> None:
        self.posts = posts

    async def fetch(self, source: Source) -> FetchResult:
        return FetchResult(jobs=list(self.posts), fetched=len(self.posts))


def posts(*days_old: int) -> list[RawJob]:
    return [
        RawJob(f"post-{age}", f"Hiring {age}. " * 20, NOW - timedelta(days=age)) for age in days_old
    ]


async def new_source(session: AsyncSession, owner: User | None = None) -> Source:
    owner = owner or User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    session.add(owner)
    await session.flush()
    source = Source(
        user_id=owner.id, type=SourceType.RSS, name="feed", config={"url": "https://e.com/f"}
    )
    session.add(source)
    await session.flush()
    return source


async def stored(session: AsyncSession, source: Source) -> set[str]:
    rows = await session.scalars(select(Job.external_id).where(Job.source_id == source.id))
    return set(rows)


async def sync(session: AsyncSession, source: Source, found: list[RawJob], cap: int) -> Any:
    fetchers = {SourceType.RSS: Fetcher(found)}
    return await ingest_source(session, source, fetchers, now=NOW, quotas=Quotas(max_jobs=cap))  # type: ignore[arg-type]


async def test_posts_that_do_not_fit_are_left_out_newest_first_with_a_notice(
    db_session: AsyncSession,
) -> None:
    source = await new_source(db_session)

    summary = await sync(db_session, source, posts(1, 5, 3, 9, 2), cap=3)

    assert await stored(db_session, source) == {"post-1", "post-2", "post-3"}  # the 3 newest
    assert (summary.inserted, summary.over_quota, summary.error) == (3, True, None)
    assert source.last_error == JOB_LIMIT_NOTICE.format(limit=3)
    assert source.last_synced_at == NOW  # still a successful sync


async def test_at_the_limit_nothing_new_is_stored_and_old_posts_are_not_deleted(
    db_session: AsyncSession,
) -> None:
    source = await new_source(db_session)
    await sync(db_session, source, posts(1, 2, 3), cap=3)

    summary = await sync(db_session, source, posts(0, 1, 2, 3), cap=3)  # a newer post appears

    assert await stored(db_session, source) == {"post-1", "post-2", "post-3"}
    assert (summary.inserted, summary.over_quota) == (0, True)
    assert source.last_error == JOB_LIMIT_NOTICE.format(limit=3)


async def test_posts_already_stored_use_no_room_and_clear_the_notice(
    db_session: AsyncSession,
) -> None:
    source = await new_source(db_session)
    await sync(db_session, source, posts(1, 2, 3, 4), cap=3)
    assert source.last_error is not None

    summary = await sync(db_session, source, posts(1, 2, 3), cap=3)  # only what is stored

    assert (summary.over_quota, source.last_error) == (False, None)


async def test_lowering_the_limit_deletes_nothing(db_session: AsyncSession) -> None:
    source = await new_source(db_session)
    await sync(db_session, source, posts(1, 2, 3, 4, 5), cap=100)

    summary = await sync(db_session, source, posts(0, 1, 2, 3, 4, 5), cap=2)

    assert len(await stored(db_session, source)) == 5  # over the new limit, all still there
    assert (summary.inserted, summary.over_quota) == (0, True)


async def test_the_limit_counts_all_of_the_users_sources_and_nobody_elses(
    db_session: AsyncSession,
) -> None:
    owner = User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    first = await new_source(db_session, owner)
    second = await new_source(db_session, owner)
    stranger = await new_source(db_session)
    await sync(db_session, stranger, posts(1, 2, 3, 4), cap=100)  # not this user's
    await sync(db_session, first, posts(1, 2), cap=3)

    summary = await sync(db_session, second, posts(7, 8, 9), cap=3)  # room for one

    assert await stored(db_session, second) == {"post-7"}  # the newest of the three
    assert summary.over_quota is True


async def test_a_deleted_source_gives_its_room_back(db_session: AsyncSession) -> None:
    owner = User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    first = await new_source(db_session, owner)
    second = await new_source(db_session, owner)
    await sync(db_session, first, posts(1, 2, 3), cap=3)
    assert (await sync(db_session, second, posts(7), cap=3)).inserted == 0

    await db_session.execute(delete(Job).where(Job.source_id == first.id))
    summary = await sync(db_session, second, posts(7), cap=3)

    assert (summary.inserted, summary.over_quota, second.last_error) == (1, False, None)


# --- the rate limit on writes --------------------------------------------------------------------

UUID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b"
# Every write the limit is for. Each one is made twice: the first call (whatever it answers) uses
# the only place there is, so the second must be refused.
WRITES = [
    ("POST", SOURCES, rss(1)),
    ("PATCH", f"{SOURCES}/{UUID}", {"name": "x"}),
    ("DELETE", f"{SOURCES}/{UUID}", None),
    ("POST", APPLICATIONS, {"job_id": UUID}),
    ("PATCH", f"{APPLICATIONS}/{UUID}", {"notes": "x"}),
    ("DELETE", f"{APPLICATIONS}/{UUID}", None),
    ("PUT", "/api/v1/preferences", {"seniority_levels": []}),
    ("PUT", "/api/v1/cv/skills", {"skills": ["Python"]}),
    ("DELETE", "/api/v1/cv", None),
]


@pytest.mark.parametrize(("method", "url", "body"), WRITES)
async def test_every_write_uses_the_one_per_user_bucket(
    app: FastAPI,
    db_client: AsyncClient,
    ann: dict[str, str],
    method: str,
    url: str,
    body: Any,
) -> None:
    app.dependency_overrides[get_resolver] = lambda: FakeResolver()
    app.state.write_rate_limiter = RateLimiter(max_attempts=1, window_seconds=60)

    first = await db_client.request(method, url, json=body, headers=ann)
    second = await db_client.request(method, url, json=body, headers=ann)

    assert first.status_code != 429
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"
    assert 1 <= int(second.headers["retry-after"]) <= 60


async def test_the_bucket_is_shared_by_all_writes_of_one_user_and_not_by_two_users(
    app: FastAPI, db_client: AsyncClient, ann: dict[str, str], bob: dict[str, str]
) -> None:
    app.state.write_rate_limiter = RateLimiter(max_attempts=2, window_seconds=60)
    prefs = {"seniority_levels": []}

    one = await db_client.put("/api/v1/preferences", json=prefs, headers=ann)
    two = await db_client.put(
        "/api/v1/cv/skills", json={"skills": []}, headers=ann
    )  # another write
    three = await db_client.put("/api/v1/preferences", json=prefs, headers=ann)
    other = await db_client.put("/api/v1/preferences", json=prefs, headers=bob)

    assert [one.status_code, three.status_code] == [200, 429]
    assert two.status_code != 429 and other.status_code == 200


async def test_reading_is_never_limited(
    app: FastAPI, db_client: AsyncClient, ann: dict[str, str]
) -> None:
    app.state.write_rate_limiter = RateLimiter(max_attempts=1, window_seconds=60)
    await db_client.put("/api/v1/preferences", json={"seniority_levels": []}, headers=ann)

    reads = [
        await db_client.get(url, headers=ann)
        for url in (
            SOURCES,
            APPLICATIONS,
            "/api/v1/preferences",
            "/api/v1/jobs",
            "/api/v1/users/me",
        )
        for _ in range(3)
    ]

    assert {r.status_code for r in reads} == {200}


async def test_the_limit_still_holds_while_the_shared_store_is_down(
    app: FastAPI,
    db_client: AsyncClient,
    ann: dict[str, str],
    attempt_store: FakeAttemptStore,
) -> None:
    app.state.write_rate_limiter = RateLimiter(max_attempts=2, window_seconds=60)
    attempt_store.down = True

    statuses = [
        (
            await db_client.put("/api/v1/preferences", json={"seniority_levels": []}, headers=ann)
        ).status_code
        for _ in range(3)
    ]

    assert statuses == [200, 200, 429]  # counted in this process: weaker, but not open


def _dependency_names(route: Any) -> set[str]:
    """Every dependency of a route: the ones in its decorator or router, and those of its
    parameters (a limit given as `Depends(...)` on the router or on the route both count)."""
    names = {getattr(d.dependency, "__name__", "") for d in route.dependencies}
    names |= {getattr(d.call, "__name__", "") for d in route.dependant.dependencies}
    return names


def test_no_write_was_added_without_a_limit() -> None:
    """Every POST/PUT/PATCH/DELETE of the app has a rate limit of one kind or another. A new
    endpoint without one fails here: give it one, or name it below on purpose.

    Read from the routers themselves: FastAPI keeps an included router's routes private."""
    from fastapi.routing import APIRoute

    from app.routers import (
        applications,
        auth,
        cv,
        health,
        jobs,
        matches,
        preferences,
        sources,
        users,
    )

    unlimited_on_purpose = {
        # a template: nothing is written, stored or sent
        ("POST", "/applications/{application_id}/draft"),
        # limited by the failed-sign-in counter, which counts the wrong passwords
        ("POST", "/users/me/password"),
        ("DELETE", "/users/me"),
    }
    checked = 0
    missing = set()
    for module in (applications, auth, cv, health, jobs, matches, preferences, sources, users):
        for route in module.router.routes:
            assert isinstance(route, APIRoute)
            for method in route.methods & {"POST", "PUT", "PATCH", "DELETE"}:
                checked += 1
                if not any(name.startswith("rate_limit_") for name in _dependency_names(route)):
                    missing.add((method, route.path))
    assert checked >= 20  # it looked at the real routes (a guard that checks nothing passes)
    assert missing - unlimited_on_purpose == set()
