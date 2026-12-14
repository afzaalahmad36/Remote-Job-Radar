"""A database that is down, too slow or out of connections gives a 503, not a bare 500.

Each test points a route at a real engine with a very short limit, so the failure is the driver's
own and not a stand-in.
"""

import dataclasses
import time
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.db.engine_options import API, engine_options
from tests.network_guard import UNREACHABLE_PORT

# The port the network guard allows because nothing listens there: a connection is refused for
# real. Any other low port is blocked by the guard on Linux (tests/network_guard.py).
NOTHING_LISTENS = (
    f"postgresql+asyncpg://postgres:postgres@127.0.0.1:{UNREACHABLE_PORT}/jobradar_test"
)


def _engine(url: str, **overrides: float) -> AsyncEngine:
    return create_async_engine(url, **engine_options(dataclasses.replace(API, **overrides)))


@pytest.fixture
async def failing(app: FastAPI, test_database_url: str) -> AsyncIterator[AsyncClient]:
    """A client whose app has routes that fail in different ways. Unhandled errors become a
    500 answer instead of being re-raised into the test."""
    slow = _engine(test_database_url, statement_seconds=0.2)
    one_connection = create_async_engine(
        test_database_url,
        pool_size=1,
        max_overflow=0,
        **engine_options(API) | {"pool_timeout": 0.3},
    )
    down = _engine(NOTHING_LISTENS)

    @app.get("/t/slow")
    async def slow_query() -> None:
        async with slow.connect() as connection:
            await connection.execute(text("SELECT pg_sleep(3)"))

    @app.get("/t/pool")
    async def exhausted_pool() -> None:
        async with one_connection.connect(), one_connection.connect():
            pass

    @app.get("/t/down")
    async def refused() -> None:
        async with down.connect():
            pass

    @app.get("/t/bad-sql")
    async def bad_sql() -> None:
        async with slow.connect() as connection:
            await connection.execute(text("SELEKT 1"))

    @app.get("/t/os-error")
    async def unrelated_os_error() -> None:
        raise ConnectionRefusedError("not a database")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    for engine in (slow, one_connection, down):
        await engine.dispose()


@pytest.mark.parametrize("path", ["/t/slow", "/t/pool", "/t/down"])
async def test_a_database_that_cannot_answer_is_a_503(failing: AsyncClient, path: str) -> None:
    started = time.monotonic()
    response = await failing.get(path)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The database is not answering. Try again shortly.",
        "code": "database_unavailable",
    }
    assert response.headers["Retry-After"] == "5"
    assert response.headers["X-Request-ID"]
    assert time.monotonic() - started < 3  # the query alone would have run for 3 s


async def test_a_wrong_statement_is_still_a_500(failing: AsyncClient) -> None:
    response = await failing.get("/t/bad-sql")

    assert response.status_code == 500  # a bug of ours, not an outage


async def test_an_os_error_from_elsewhere_is_still_a_500(failing: AsyncClient) -> None:
    response = await failing.get("/t/os-error")

    assert response.status_code == 500  # no driver code in its traceback


async def test_the_log_names_the_error_type_and_not_its_message(
    failing: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger="app.core.exceptions"):
        await failing.get("/t/slow")

    messages = [record.getMessage() for record in caplog.records]
    assert any("The database did not answer: " in m for m in messages)
    assert not any("pg_sleep" in m for m in messages)
