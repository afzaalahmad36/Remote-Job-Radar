"""The database time limits: what each profile sets, and that both engines use them."""

from typing import Any

import pytest

from app.core.config import Settings
from app.db import session as db_session_module
from app.db.engine_options import API, TASK, engine_options
from app.tasks import common


def test_the_api_profile_sets_every_limit() -> None:
    options = engine_options(API)

    assert options["hide_parameters"] is True
    assert options["pool_timeout"] == 5
    connect = options["connect_args"]
    assert connect["timeout"] == 5
    assert connect["server_settings"] == {
        "statement_timeout": "15000",  # milliseconds, as a string: Postgres setting values
        "idle_in_transaction_session_timeout": "30000",
    }


def test_the_client_side_deadline_is_just_after_the_servers() -> None:
    for profile in (API, TASK):
        connect = engine_options(profile)["connect_args"]
        assert connect["command_timeout"] > profile.statement_seconds


def test_a_task_gets_the_celery_soft_limit_and_no_pool_wait() -> None:
    options = engine_options(TASK)

    assert options["connect_args"]["server_settings"]["statement_timeout"] == "60000"
    assert "pool_timeout" not in options  # NullPool has no pool to wait for


def test_the_api_engine_is_built_with_the_api_profile(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(db_session_module, "get_settings", lambda: settings)
    monkeypatch.setattr(
        db_session_module, "create_async_engine", lambda url, **kwargs: seen.append(kwargs)
    )
    db_session_module.get_engine.cache_clear()
    try:
        db_session_module.get_engine()
    finally:
        db_session_module.get_engine.cache_clear()

    assert seen[0]["pool_timeout"] == 5
    assert seen[0]["connect_args"] == engine_options(API)["connect_args"]
    assert seen[0]["pool_pre_ping"] is True


async def test_a_task_engine_is_built_with_the_task_profile(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, Any]] = []
    real = common.create_async_engine

    def spy(url: str, **kwargs: Any) -> Any:
        seen.append(kwargs)
        return real(url, **kwargs)

    monkeypatch.setattr(common, "create_async_engine", spy)
    async with common.session_factory(settings):
        pass

    assert seen[0]["connect_args"] == engine_options(TASK)["connect_args"]
