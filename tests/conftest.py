from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.api_deps import (
    get_account_mail_queue,
    get_attempt_store,
    get_cv_embedding_queue,
    get_extraction_queue,
    get_match_queue,
    get_resolver,
    get_task_queue,
)
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.ingestion.base import SourceFetcher
from app.ingestion.company_board import CompanyBoardFetcher
from app.ingestion.rss import RssFetcher
from app.main import create_app
from app.models import SourceType
from tests import network_guard
from tests.db_utils import UnsafeDatabaseError, alembic_config, get_test_database_url
from tests.extraction_helpers import factory  # noqa: F401  (fixture)
from tests.fakes import (
    UNREACHABLE_REDIS_URL,
    FakeAttemptStore,
    FakeFailureStreaks,
    FakeFeedServer,
    FakeResolver,
    FakeTaskQueue,
    ScoringRequests,
)
from tests.task_helpers import celery_env, seed  # noqa: F401  (fixtures, registered for all tests)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--reverse-order",
        action="store_true",
        help="run the collected tests in reverse order, to expose hidden test dependencies",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--reverse-order"):
        items.reverse()


@pytest.fixture(scope="session", autouse=True)
def _block_real_network() -> Iterator[None]:
    """Every test runs with outbound connections blocked (except the test DB): see the module."""
    uninstall = network_guard.install()
    yield
    uninstall()


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """The only database tests may use. Aborts the whole run if it isn't `jobradar_test`."""
    try:
        return get_test_database_url()
    except UnsafeDatabaseError as error:
        pytest.exit(str(error), returncode=2)


@pytest.fixture
def settings(test_database_url: str) -> Settings:
    """Explicit test settings: no env vars or .env file needed."""
    return Settings(
        _env_file=None,
        env="test",
        database_url=test_database_url,
        redis_url=UNREACHABLE_REDIS_URL,
        secret_key=SecretStr("test-secret-key-at-least-32-characters-long"),
        cors_origins="http://localhost:3000",
    )


@pytest.fixture
def resolver() -> FakeResolver:
    """DNS for tests: a fixed zone, never the network. Tests can inspect `resolver.calls`."""
    return FakeResolver()


@pytest.fixture
def feed_server() -> FakeFeedServer:
    """The "internet" feeds are fetched from: tests register URLs on it and inspect requests."""
    return FakeFeedServer()


@pytest.fixture
def fetchers(
    resolver: FakeResolver, feed_server: FakeFeedServer
) -> dict[SourceType, SourceFetcher]:
    return {
        SourceType.RSS: RssFetcher(resolver=resolver, transport=feed_server.transport),
        SourceType.COMPANY_BOARD: CompanyBoardFetcher(
            resolver=resolver, transport=feed_server.transport
        ),
    }


@pytest.fixture
def task_queue() -> FakeTaskQueue:
    """The background-job queue for API tests: records what was queued, publishes nothing."""
    return FakeTaskQueue()


@pytest.fixture(autouse=True)
def sweep_streaks(monkeypatch: pytest.MonkeyPatch) -> FakeFailureStreaks:
    """Every sweep task counts its failures in Redis; in tests the counts stay in memory."""
    streaks = FakeFailureStreaks()
    monkeypatch.setattr("app.tasks.sweep_watch.current_streaks", lambda: streaks)
    return streaks


@pytest.fixture(autouse=True)
def scoring_requests(monkeypatch: pytest.MonkeyPatch) -> ScoringRequests:
    """The embed and extract tasks ask for a re-score when they finish; in tests that only call
    those tasks, the request is recorded here instead of touching the database or a broker."""
    requests = ScoringRequests()
    monkeypatch.setattr("app.tasks.jobs.request_scoring_after_extraction", requests.on_extraction)
    monkeypatch.setattr(
        "app.tasks.embedding.request_scoring_after_job_embedding", requests.on_job_embedding
    )
    monkeypatch.setattr(
        "app.tasks.embedding.request_scoring_after_cv_embedding", requests.on_cv_embedding
    )
    return requests


@pytest.fixture
def attempt_store() -> FakeAttemptStore:
    """Where API tests count rate-limited attempts, instead of Redis."""
    return FakeAttemptStore()


@pytest.fixture
def app(
    settings: Settings,
    resolver: FakeResolver,
    task_queue: FakeTaskQueue,
    attempt_store: FakeAttemptStore,
) -> FastAPI:
    app = create_app(settings)
    app.dependency_overrides[get_attempt_store] = lambda: attempt_store
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_resolver] = lambda: resolver
    app.dependency_overrides[get_task_queue] = lambda: task_queue
    app.dependency_overrides[get_extraction_queue] = lambda: task_queue
    app.dependency_overrides[get_cv_embedding_queue] = lambda: task_queue
    app.dependency_overrides[get_match_queue] = lambda: task_queue
    app.dependency_overrides[get_account_mail_queue] = lambda: task_queue
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """An HTTP client that calls the app in-process (no server, no network)."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def db_client(app: FastAPI, db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """Like `client`, but the API uses the rollback-per-test session, so its data disappears."""

    async def override_get_session() -> AsyncSession:
        return db_session

    app.dependency_overrides[get_session] = override_get_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session")
def migrated_db(test_database_url: str) -> None:
    """Bring the test database to the latest schema once per run, using the real migrations."""
    command.upgrade(alembic_config(test_database_url), "head")


@pytest.fixture
async def db_session(test_database_url: str, migrated_db: None) -> AsyncIterator[AsyncSession]:
    """A session whose work is rolled back after each test, so tests never leave data behind.

    The session joins an outer transaction that is never committed. With
    `create_savepoint`, a `session.commit()` inside a test only releases a savepoint, and the
    outer transaction is rolled back at the end.
    """
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        outer = await connection.begin()
        session = AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await engine.dispose()
