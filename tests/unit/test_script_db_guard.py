"""The database guard of the manual scripts: pure checks and test doubles, no connection."""

from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import NullPool

from scripts import db_guard, recompute_extractions, seed_demo
from scripts.db_guard import (
    ScriptError,
    connect_url,
    database_target,
    ensure_reachable,
    local_database_target,
    read_only_engine,
    writing_engine,
)

SCRIPTS = Path(__file__).resolve().parent.parent.parent / "scripts"

LOCAL = "postgresql+asyncpg://u:p@localhost:5434/jobradar"


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_a_database_on_this_machine_is_allowed(host: str) -> None:
    assert local_database_target(LOCAL.replace("localhost", host)).endswith(":5434/jobradar")


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        (LOCAL.replace("/jobradar", "/jobradar_test"), "named 'jobradar'"),
        (LOCAL.replace("/jobradar", "/other"), "named 'jobradar'"),
        (LOCAL.replace("localhost", "db.example.com"), "this machine"),
        (LOCAL.replace("localhost", "localhost,db.example.com"), "this machine|valid"),
        ("postgresql+asyncpg:///jobradar", "without a host"),  # PGHOST would decide
        ("not a url", "valid database URL"),
    ],
)
def test_a_wrong_name_or_a_host_that_may_be_remote_is_refused(url: str, reason: str) -> None:
    with pytest.raises(ScriptError, match=reason):
        local_database_target(url)


@pytest.mark.parametrize(
    "url",
    [
        f"{LOCAL}?host=db.example.com",
        "postgresql+asyncpg://u:p@/jobradar?host=db.example.com",
        f"{LOCAL}?database=other",
        f"{LOCAL}?dsn=postgresql://db.example.com/jobradar",
        f"{LOCAL}?password=secret-value",
    ],
)
def test_a_query_that_could_replace_the_checked_values_is_refused(url: str) -> None:
    for check in (database_target, local_database_target):
        with pytest.raises(ScriptError, match="must not have a query") as caught:
            check(url)
        assert "secret-value" not in str(caught.value)


def test_both_writing_scripts_use_the_local_guard() -> None:
    assert vars(seed_demo)["local_database_target"] is local_database_target
    assert vars(recompute_extractions)["local_database_target"] is local_database_target


@pytest.mark.parametrize(
    ("configured", "used"),
    [
        ("localhost", "127.0.0.1"),
        ("127.0.0.1", "127.0.0.1"),
        ("[::1]", "[::1]"),  # asked for by address: left alone
        ("localhost.example.com", "localhost.example.com"),
    ],
)
def test_only_the_name_localhost_is_rewritten(configured: str, used: str) -> None:
    assert connect_url(LOCAL.replace("localhost", configured)) == LOCAL.replace("localhost", used)


def test_the_password_survives_the_rewrite() -> None:
    url = "postgresql+asyncpg://u:p%40ss%3Aword@localhost:5434/jobradar"

    assert connect_url(url) == url.replace("localhost", "127.0.0.1")


EngineCalls = list[tuple[str, dict[str, Any]]]


@pytest.fixture
def engine_calls(monkeypatch: pytest.MonkeyPatch) -> EngineCalls:
    calls: EngineCalls = []
    monkeypatch.setattr(
        db_guard, "create_async_engine", lambda url, **kwargs: calls.append((url, kwargs))
    )
    return calls


def test_a_read_only_engine_connects_over_ipv4_with_a_time_limit(engine_calls: EngineCalls) -> None:
    read_only_engine(LOCAL)

    [(url, kwargs)] = engine_calls
    assert "@127.0.0.1:5434/" in url
    assert kwargs["connect_args"] == {
        "timeout": 10,
        "server_settings": {"default_transaction_read_only": "on"},
    }


def test_a_writing_engine_connects_the_same_way_and_is_not_read_only(
    engine_calls: EngineCalls,
) -> None:
    writing_engine(LOCAL)

    [(url, kwargs)] = engine_calls
    assert "@127.0.0.1:5434/" in url
    assert kwargs == {
        "poolclass": NullPool,
        "hide_parameters": True,
        "connect_args": {"timeout": 10},
    }


def test_no_script_opens_an_engine_of_its_own() -> None:
    opening = [
        path.name
        for path in sorted(SCRIPTS.glob("*.py"))
        if "create_async_engine" in path.read_text(encoding="utf-8")
    ]

    assert opening == ["db_guard.py"]


class _Unreachable:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def connect(self) -> "_Unreachable":
        return self

    async def __aenter__(self) -> None:
        raise self.error

    async def __aexit__(self, *args: object) -> None:
        return None


@pytest.mark.parametrize("error", [TimeoutError(), ConnectionRefusedError("secret-value")])
async def test_an_unreachable_database_is_a_short_message_without_details(error: Exception) -> None:
    with pytest.raises(ScriptError, match="could not connect to the database") as caught:
        await ensure_reachable(cast(AsyncEngine, _Unreachable(error)))

    assert type(error).__name__ in str(caught.value)
    assert "secret-value" not in str(caught.value)
