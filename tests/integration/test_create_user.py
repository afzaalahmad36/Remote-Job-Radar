"""`scripts/create_user.py` against a real Postgres. No network, no Redis."""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.security import verify_password
from app.models import Source, SourceType, User
from scripts import create_user
from scripts.db_guard import ScriptError

EMAIL = "reviewer@example.com"


@pytest.fixture
async def factory(test_database_url: str, migrated_db: None) -> AsyncIterator[async_sessionmaker]:  # type: ignore[type-arg]
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    await create_user.delete_user(sessions, EMAIL)
    yield sessions
    await create_user.delete_user(sessions, EMAIL)
    await engine.dispose()


async def stored(factory: async_sessionmaker, email: str = EMAIL) -> User | None:  # type: ignore[type-arg]
    async with factory() as session:
        return await session.scalar(select(User).where(User.email == email))


async def test_a_created_account_can_sign_in_with_the_returned_password(
    factory: async_sessionmaker,  # type: ignore[type-arg]
) -> None:
    password = await create_user.create_user(factory, EMAIL)

    user = await stored(factory)
    assert user is not None
    assert user.hashed_password.startswith("$argon2id$")
    assert password not in user.hashed_password
    assert len(password) >= 16
    assert await verify_password(password, user.hashed_password)
    assert user.email_verified_at is not None  # made by hand: there is no link to wait for


async def test_every_account_gets_its_own_random_password(
    factory: async_sessionmaker,  # type: ignore[type-arg]
) -> None:
    first = await create_user.create_user(factory, EMAIL)
    await create_user.delete_user(factory, EMAIL)

    second = await create_user.create_user(factory, EMAIL)

    assert first != second


async def test_an_existing_email_is_refused_and_its_password_is_kept(
    factory: async_sessionmaker,  # type: ignore[type-arg]
) -> None:
    password = await create_user.create_user(factory, EMAIL)

    with pytest.raises(ScriptError, match="already exists"):
        await create_user.create_user(factory, EMAIL)

    user = await stored(factory)
    assert user is not None
    assert await verify_password(password, user.hashed_password)


async def test_deleting_removes_the_account_and_what_it_owns(
    factory: async_sessionmaker,  # type: ignore[type-arg]
) -> None:
    await create_user.create_user(factory, EMAIL)
    user = await stored(factory)
    assert user is not None
    async with factory() as session, session.begin():
        session.add(
            Source(
                user_id=user.id,
                type=SourceType.RSS,
                name="feed",
                config={"url": "https://example.com/feed.xml"},
            )
        )

    assert await create_user.delete_user(factory, EMAIL) == 1

    assert await stored(factory) is None
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(Source)) == 0
    assert await create_user.delete_user(factory, EMAIL) == 0  # nothing left to delete


async def test_the_run_prints_the_password_once_and_never_the_hash(
    factory: async_sessionmaker,  # type: ignore[type-arg]
    test_database_url: str,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The guard refuses the test database by name, so only the guard is replaced.
    monkeypatch.setattr(create_user, "check_target", lambda *_a, **_k: "test-database")
    monkeypatch.setattr(
        create_user, "writing_engine", lambda _url: create_async_engine(test_database_url)
    )
    args = create_user.build_parser().parse_args([" Reviewer@Example.com "])

    code = await create_user._run(settings, args)

    out = capsys.readouterr().out
    user = await stored(factory)
    assert code == 0
    assert user is not None
    password = next(
        line.removeprefix("Password: ") for line in out.splitlines() if line.startswith("Password")
    )
    assert out.count(password) == 1
    assert user.hashed_password not in out
    assert await verify_password(password, user.hashed_password)


async def test_the_delete_run_asks_first_and_deletes_nothing_without_the_email(
    factory: async_sessionmaker,  # type: ignore[type-arg]
    test_database_url: str,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await create_user.create_user(factory, EMAIL)
    monkeypatch.setattr(create_user, "check_target", lambda *_a, **_k: "test-database")
    monkeypatch.setattr(
        create_user, "writing_engine", lambda _url: create_async_engine(test_database_url)
    )
    monkeypatch.setattr("builtins.input", lambda _prompt: "no")
    args = create_user.build_parser().parse_args([EMAIL, "--delete"])

    code = await create_user._run(settings, args)

    assert code == 1
    assert "Nothing was deleted" in capsys.readouterr().out
    assert await stored(factory) is not None

    args = create_user.build_parser().parse_args([EMAIL, "--delete", "--yes"])
    assert await create_user._run(settings, args) == 0
    assert await stored(factory) is None
