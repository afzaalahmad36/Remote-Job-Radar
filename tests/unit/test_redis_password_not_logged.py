"""The Redis password lives in REDIS_URL (redis://:password@host/0), so it is passed through
Celery, the locks, the cooldown and the rate limiter by one setting. It must never appear in a log
line. Each test makes one real path that touches Redis fail, with a canary as the password, and
looks at every character the app's own log formatter wrote (and at what Celery would print about
its broker)."""

import io
import logging
from collections.abc import Iterator

import pytest
from celery import Celery

from app.core.config import Settings
from app.core.logging import setup_logging
from app.core.rate_limit import RateLimiter, enforce
from app.services.readiness import run_checks
from app.tasks import sweep_watch
from app.tasks.celery_app import build_config
from app.tasks.rate_limits import redis_attempt_store_for
from app.tasks.readiness import redis_check_for
from tests.network_guard import UNREACHABLE_PORT

CANARY = "CANARY-redis-pw-4f9a1c"
URL = f"redis://:{CANARY}@127.0.0.1:{UNREACHABLE_PORT}/0"


@pytest.fixture
def written() -> Iterator[io.StringIO]:
    """Everything the app's formatter writes, as it would go to stdout in production."""
    root = logging.getLogger()
    before = (root.handlers[:], root.level)
    setup_logging("production")
    stream = io.StringIO()
    handler = root.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)
    yield stream
    root.handlers, level = before
    root.setLevel(level)


def settings_with_the_password() -> Settings:
    return Settings(  # type: ignore[call-arg]
        _env_file=None,
        database_url="postgresql+asyncpg://postgres:db-pw@db:5432/jobradar",
        redis_url=URL,
        secret_key="x" * 40,  # type: ignore[arg-type]
    )


async def test_the_rate_limit_outage_line_has_no_password(written: io.StringIO) -> None:
    store = redis_attempt_store_for(URL)

    await enforce(RateLimiter(5, 60), store, "login:203.0.113.7")

    assert "counted in this process only" in written.getvalue()  # the path really ran
    assert CANARY not in written.getvalue()


async def test_the_readiness_failure_line_has_no_password(written: io.StringIO) -> None:
    result = await run_checks({"redis": redis_check_for(URL)})

    assert result == {"redis": False}
    assert "Readiness check redis failed" in written.getvalue()
    assert CANARY not in written.getvalue()


def test_a_sweep_count_failure_line_has_no_password(
    written: io.StringIO, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sweep_watch, "current_streaks", lambda: sweep_watch._streaks_for(URL))

    with pytest.raises(RuntimeError), sweep_watch.watched("extraction"):
        raise RuntimeError(f"a failing sweep that quotes {CANARY}")  # a message is never logged

    assert "Could not count runs of sweep extraction" in written.getvalue()
    assert CANARY not in written.getvalue()


def test_celery_shows_no_password_about_its_broker() -> None:
    celery = Celery("password-test")
    celery.config_from_object(build_config(settings_with_the_password()))

    shown = celery.conf.humanize() + celery.connection_for_write().as_uri()

    assert "127.0.0.1" in shown  # the broker is described...
    assert CANARY not in shown  # ...without its password


def test_the_password_is_part_of_the_one_setting_every_redis_user_reads() -> None:
    """A guard on the premise: if a module started reading another variable, this test and the
    ones above would no longer cover it."""
    settings = settings_with_the_password()

    assert build_config(settings)["broker_url"] == settings.redis_url
    assert CANARY in settings.redis_url
