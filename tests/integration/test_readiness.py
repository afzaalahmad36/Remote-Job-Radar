"""`GET /health/ready`: the real test database, and a fake or unreachable Redis."""

import asyncio
import logging

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.api_deps import get_redis_check
from app.db.session import get_session
from app.services import readiness
from app.tasks.readiness import redis_check_for
from tests.fakes import UNREACHABLE_REDIS_URL

READY = "/api/v1/health/ready"
SECRET = "CANARY-password-in-a-url"


async def answers() -> None:
    return None


async def refuses() -> None:
    raise ConnectionError(f"redis://user:{SECRET}@host refused")


async def hangs() -> None:
    await asyncio.sleep(60)


async def test_ready_when_the_database_and_redis_answer(
    app: FastAPI, db_client: AsyncClient
) -> None:
    app.dependency_overrides[get_redis_check] = lambda: answers

    response = await db_client.get(READY)

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok", "redis": "ok"}}


async def test_not_ready_when_redis_refuses_and_the_reason_is_never_told(
    app: FastAPI, db_client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    app.dependency_overrides[get_redis_check] = lambda: refuses

    with caplog.at_level(logging.DEBUG):
        response = await db_client.get(READY)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The service is not ready.",
        "code": "not_ready",
        "checks": {"database": "ok", "redis": "unavailable"},
    }
    assert "Readiness check redis failed: ConnectionError" in caplog.text
    assert SECRET not in response.text + caplog.text


async def test_not_ready_when_the_database_does_not_answer(
    app: FastAPI, client: AsyncClient
) -> None:
    # A database where nothing listens: the same port the tests use as an absent Redis.
    engine = create_async_engine(
        "postgresql+asyncpg://nobody:nothing@127.0.0.1:6399/absent", poolclass=NullPool
    )

    async def absent_session() -> object:
        async with AsyncSession(engine) as session:
            yield session

    app.dependency_overrides[get_session] = absent_session
    app.dependency_overrides[get_redis_check] = lambda: answers
    try:
        response = await client.get(READY)
    finally:
        await engine.dispose()

    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "unavailable", "redis": "ok"}
    assert "nobody" not in response.text and "6399" not in response.text


async def test_the_real_redis_check_fails_fast_when_nothing_listens(
    app: FastAPI, db_client: AsyncClient
) -> None:
    app.dependency_overrides[get_redis_check] = lambda: redis_check_for(UNREACHABLE_REDIS_URL)

    response = await asyncio.wait_for(db_client.get(READY), 10)

    assert response.json()["checks"] == {"database": "ok", "redis": "unavailable"}


async def test_a_check_that_hangs_counts_as_down_and_does_not_hold_the_others() -> None:
    started = asyncio.get_running_loop().time()

    results = await readiness.run_checks({"slow": hangs, "fast": answers}, deadline_seconds=0.05)

    assert results == {"slow": False, "fast": True}
    assert asyncio.get_running_loop().time() - started < 2


async def test_liveness_stays_ok_when_nothing_else_does(app: FastAPI, client: AsyncClient) -> None:
    app.dependency_overrides[get_redis_check] = lambda: refuses

    assert (await client.get("/api/v1/health")).status_code == 200
