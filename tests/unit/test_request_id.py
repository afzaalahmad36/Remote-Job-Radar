"""A request's ID: in the response header and on its log lines. No database, no network."""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.logging import JsonFormatter, request_id_var

HEX32 = re.compile(r"^[0-9a-f]{32}$")
logger = logging.getLogger("app.request_id_test")


class Lines(logging.Handler):
    """Each record as the app would write it, formatted while the request is still running."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.written: list[dict[str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.written.append(json.loads(self.format(record)))


@pytest.fixture
def lines() -> Iterator[Lines]:
    handler = Lines()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield handler
    logger.removeHandler(handler)


@pytest.fixture
async def probe(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """The real app with two extra routes; an unhandled error becomes a response, as in a server."""

    @app.get("/probe/{name}")
    async def log_twice(name: str) -> None:
        logger.info("start %s", name)
        await asyncio.sleep(0.02)  # the other request runs meanwhile
        logger.info("end %s", name)

    @app.get("/boom")
    async def boom() -> None:
        logger.info("about to fail")
        raise RuntimeError("boom")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_every_response_carries_a_new_id(client: AsyncClient) -> None:
    first = await client.get("/api/v1/health")
    second = await client.get("/api/v1/health")
    missing = await client.get("/api/v1/nowhere")

    ids = [r.headers["x-request-id"] for r in (first, second, missing)]
    assert all(HEX32.match(i) for i in ids)
    assert len(set(ids)) == 3
    assert missing.status_code == 404


async def test_an_id_sent_by_the_client_is_ignored(client: AsyncClient) -> None:
    sent = "0" * 32

    response = await client.get("/api/v1/health", headers={"X-Request-ID": sent})

    assert response.headers["x-request-id"] != sent


async def test_log_lines_carry_the_id_of_their_own_request(
    probe: AsyncClient, lines: Lines
) -> None:
    a, b = await asyncio.gather(probe.get("/probe/a"), probe.get("/probe/b"))

    by_name = {"a": a.headers["x-request-id"], "b": b.headers["x-request-id"]}
    assert len(lines.written) == 4
    for line in lines.written:
        assert line["request_id"] == by_name[line["message"].split()[1]]


async def test_an_unhandled_error_answers_as_before_plus_the_id(
    probe: AsyncClient, lines: Lines
) -> None:
    response = await probe.get("/boom")

    assert (response.status_code, response.text) == (500, "Internal Server Error")
    assert response.headers["x-request-id"] == lines.written[0]["request_id"]


async def test_a_line_outside_a_request_has_no_id(client: AsyncClient, lines: Lines) -> None:
    await client.get("/api/v1/health")

    logger.info("later")

    assert "request_id" not in lines.written[-1]
    assert request_id_var.get() is None
