"""`scripts/seed_demo.py` against a real Postgres. No provider, no network, no Redis."""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.security import verify_password
from app.matching.embeddings import text_hash
from app.models import (
    Application,
    ApplicationEvent,
    ApplicationStatus,
    ExtractionMethod,
    Job,
    JobMatch,
    LlmEnrichment,
    Source,
    User,
)
from app.services.match_service import score_jobs_for_user
from scripts import seed_demo
from tests.integration.test_match_service import NOW, add_cv, make_settings, vector_of


@pytest.fixture
async def demo_factory(
    test_database_url: str, migrated_db: None
) -> AsyncIterator[async_sessionmaker]:  # type: ignore[type-arg]
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    await seed_demo.delete_demo_user(factory)
    yield factory
    await seed_demo.delete_demo_user(factory)
    await engine.dispose()


async def count(factory: async_sessionmaker, model: type) -> int:  # type: ignore[type-arg]
    async with factory() as session:
        return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def test_seeding_creates_the_user_one_inactive_source_and_twenty_extracted_posts(
    demo_factory: async_sessionmaker,  # type: ignore[type-arg]
    settings: Settings,
) -> None:
    jobs = seed_demo.load_fixture()

    result = await seed_demo.seed(demo_factory, jobs, settings=settings, password="a-test-pass-1")

    assert (result.user_created, result.inserted, result.total) == (True, 20, 20)
    assert result.extracted == 20
    async with demo_factory() as session:
        user = await session.scalar(select(User).where(User.email == seed_demo.DEMO_EMAIL))
        assert user is not None
        assert await verify_password("a-test-pass-1", user.hashed_password)
        assert user.email_verified_at is not None  # the demo has no mailbox
        sources = (await session.scalars(select(Source).where(Source.user_id == user.id))).all()
        assert len(sources) == 1 and sources[0].is_active is False
        assert sources[0].config == {"url": seed_demo.SOURCE_URL}
        stored = (await session.scalars(select(Job).where(Job.source_id == sources[0].id))).all()
    assert {j.extraction_method for j in stored} == {ExtractionMethod.RULES}  # no model ran
    # a post missing a key field waits for a model that is off: pending, never done
    assert LlmEnrichment.DONE not in {j.llm_enrichment for j in stored}
    assert all(j.embedding is None for j in stored)  # embeddings come from the running stack


async def test_seeding_twice_adds_nothing_and_keeps_the_first_password(
    demo_factory: async_sessionmaker,  # type: ignore[type-arg]
    settings: Settings,
) -> None:
    jobs = seed_demo.load_fixture()
    await seed_demo.seed(demo_factory, jobs, settings=settings, password="first-password-1")

    again = await seed_demo.seed(demo_factory, jobs, settings=settings, password="other-password-2")

    assert (again.user_created, again.inserted, again.total) == (False, 0, 20)
    assert again.password is None  # nothing to print: the password was not changed
    async with demo_factory() as session:
        user = await session.scalar(select(User).where(User.email == seed_demo.DEMO_EMAIL))
        assert user is not None
        assert await verify_password("first-password-1", user.hashed_password)
        assert not await verify_password("other-password-2", user.hashed_password)
    assert await count(demo_factory, Source) >= 1


async def test_reset_deletes_only_the_demo_user_and_its_posts(
    demo_factory: async_sessionmaker,  # type: ignore[type-arg]
    settings: Settings,
) -> None:
    await seed_demo.seed(
        demo_factory, seed_demo.load_fixture(), settings=settings, password="x" * 12
    )
    before_other_users = await count(demo_factory, User) - 1

    deleted = await seed_demo.delete_demo_user(demo_factory)

    assert deleted == 1
    assert await count(demo_factory, User) == before_other_users
    async with demo_factory() as session:
        assert (
            await session.scalar(select(User.id).where(User.email == seed_demo.DEMO_EMAIL)) is None
        )


async def test_seeding_puts_invented_applications_in_every_column_once(
    demo_factory: async_sessionmaker,  # type: ignore[type-arg]
    settings: Settings,
) -> None:
    jobs = seed_demo.load_fixture()

    first = await seed_demo.seed(demo_factory, jobs, settings=settings, password="a-test-pass-1")
    again = await seed_demo.seed(demo_factory, jobs, settings=settings, password="a-test-pass-1")

    assert (first.tracked, again.tracked) == (len(seed_demo.DEMO_APPLICATIONS), 0)
    async with demo_factory() as session:
        user_id = await session.scalar(select(User.id).where(User.email == seed_demo.DEMO_EMAIL))
        stored = (
            await session.scalars(select(Application).where(Application.user_id == user_id))
        ).all()
        events = await session.scalar(
            select(func.count())
            .select_from(ApplicationEvent)
            .join(Application)
            .where(Application.user_id == user_id)
        )
    assert len(stored) == len(seed_demo.DEMO_APPLICATIONS)
    assert {a.status for a in stored} == set(ApplicationStatus)  # no empty column
    assert events == sum(1 + len(w.moves) for w in seed_demo.DEMO_APPLICATIONS)
    drafts = [a.email_draft for a in stored if a.email_draft]
    assert len(drafts) == sum(w.draft for w in seed_demo.DEMO_APPLICATIONS)
    assert all(d.startswith("Subject: Application: ") and "[Your name]" in d for d in drafts)
    assert all(a.notes.startswith("Invented note:") for a in stored if a.notes)


async def test_seeding_leaves_an_application_the_user_changed_alone(
    demo_factory: async_sessionmaker,  # type: ignore[type-arg]
    settings: Settings,
) -> None:
    jobs = seed_demo.load_fixture()
    await seed_demo.seed(demo_factory, jobs, settings=settings, password="a-test-pass-1")
    async with demo_factory() as session, session.begin():
        await session.execute(update(Application).values(notes="mine now"))

    await seed_demo.seed(demo_factory, jobs, settings=settings, password="a-test-pass-1")

    async with demo_factory() as session:
        notes = set((await session.scalars(select(Application.notes))).all())
    assert notes == {"mine now"}


async def test_every_short_demo_post_is_scored_with_a_note_the_dashboard_flags(
    demo_factory: async_sessionmaker,  # type: ignore[type-arg]
    settings: Settings,
) -> None:
    """The headline-only posts are English but too list-like to look it, so their embedding is
    skipped (`not_english`) although embeddings are on. The match list calls such a score
    "Limited information"; this pins the stored code it relies on."""
    jobs = seed_demo.load_fixture()
    short = {j.external_id for j in jobs if len(j.text) < 300}
    await seed_demo.seed(demo_factory, jobs, settings=settings, password="a-test-pass-1")
    scoring = make_settings()  # fake embeddings, so every job and the CV can have a vector
    model = scoring.embedding_model_id
    async with demo_factory() as session, session.begin():
        user_id = await session.scalar(select(User.id).where(User.email == seed_demo.DEMO_EMAIL))
        assert user_id is not None
        await add_cv(session, user_id, skills=["Python", "React", "AWS", "SQL"])
        stored = await session.scalars(select(Job).join(Source).where(Source.user_id == user_id))
        for job in stored:
            job.embedding = vector_of(job.raw_text, model)
            job.embedding_model = model
            job.embedding_text_hash = text_hash(model, job.raw_text)
            job.embedded_at = NOW
    async with demo_factory() as session:
        await score_jobs_for_user(session, user_id, scoring)
        await session.commit()
    async with demo_factory() as session:
        rows = await session.execute(
            select(Job.external_id, JobMatch.reasons)
            .join(JobMatch, JobMatch.job_id == Job.id)
            .where(JobMatch.user_id == user_id)
        )
        notes = {external_id: reasons["notes"] for external_id, reasons in rows}

    assert len(short) == 4 and short <= set(notes)
    assert all("not_english" in notes[external_id] for external_id in short)
    # Not every post: the badge would say nothing if it were on all of them.
    assert any("not_english" not in found for found in notes.values())
