"""The least-privilege database roles (deploy/postgres/): what the application's role can and
cannot do, using the same SQL files the production database is set up with.

A scratch database is made next to the test database, set up with `roles.sql` and `grants.sql`,
migrated as the OWNER role (so the migrations are proven to run without a superuser), and then the
application role is used. The roles exist for the length of this module only.
"""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.session import get_session
from tests.auth_helpers import auth_headers
from tests.db_utils import alembic_config

DEPLOY = Path(__file__).resolve().parent.parent.parent / "deploy" / "postgres"
DATABASE = "jobradar_roles_check"
APP_PASSWORD, OWNER_PASSWORD = "app-pass-for-the-test", "owner-pass-for-the-test"
INSUFFICIENT_PRIVILEGE = "42501"


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _roles_sql() -> str:
    """roles.sql with the two psql variables filled in, as psql itself would quote them."""
    sql = (DEPLOY / "roles.sql").read_text(encoding="utf-8")
    return sql.replace(":'owner_pw'", _literal(OWNER_PASSWORD)).replace(
        ":'app_pw'", _literal(APP_PASSWORD)
    )


async def _admin(url: URL, sql_in: str, database: str | None = None) -> None:
    """Run a script as the test database's superuser. asyncpg's simple protocol takes several
    statements at once (SQLAlchemy's prepared statements would not)."""
    engine = create_async_engine(
        url.set(database=database or url.database), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    try:
        async with engine.connect() as connection:
            raw = await connection.get_raw_connection()
            await raw.driver_connection.execute(sql_in)  # type: ignore[union-attr]
    finally:
        await engine.dispose()


async def _drop(url: URL) -> None:
    await _admin(url, f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    await _admin(url, "DROP ROLE IF EXISTS jobradar_app; DROP ROLE IF EXISTS jobradar_owner")


@pytest.fixture(scope="module")
def urls(test_database_url: str, migrated_db: None) -> Iterator[dict[str, URL]]:
    admin = make_url(test_database_url)
    asyncio.run(_drop(admin))  # leftovers of an interrupted run
    asyncio.run(_admin(admin, f"CREATE DATABASE {DATABASE}"))
    asyncio.run(_admin(admin, _roles_sql(), DATABASE))
    asyncio.run(_admin(admin, (DEPLOY / "grants.sql").read_text(encoding="utf-8"), DATABASE))
    owner = admin.set(database=DATABASE, username="jobradar_owner", password=OWNER_PASSWORD)
    app = admin.set(database=DATABASE, username="jobradar_app", password=APP_PASSWORD)
    # The migrations, as the owner: this proves they need no superuser (the extension was made
    # by roles.sql, so the first migration's CREATE EXTENSION IF NOT EXISTS has nothing to do).
    command.upgrade(alembic_config(owner.render_as_string(hide_password=False)), "head")
    try:
        yield {"admin": admin.set(database=DATABASE), "owner": owner, "app": app}
    finally:
        asyncio.run(_drop(admin))


def _engine(url: URL) -> AsyncEngine:
    return create_async_engine(url, poolclass=NullPool)


@pytest.fixture
async def app_engine(urls: dict[str, URL]) -> AsyncIterator[AsyncEngine]:
    engine = _engine(urls["app"])
    yield engine
    await engine.dispose()


async def _sqlstate(engine: AsyncEngine, statement: str) -> str | None:
    """The SQLSTATE the database refused `statement` with, or None if it was allowed."""
    try:  # autocommit: CREATE DATABASE cannot run inside a transaction block
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text(statement))
    except DBAPIError as error:
        return getattr(error.orig, "sqlstate", None)
    return None


@pytest.mark.parametrize(
    "statement",
    [
        "DROP TABLE users CASCADE",
        "TRUNCATE users CASCADE",
        "ALTER TABLE users ADD COLUMN extra text",
        "CREATE TABLE sneaky (id int)",
        "CREATE INDEX sneaky_ix ON users (email)",
        "DROP TYPE application_status CASCADE",
        "CREATE ROLE intruder LOGIN",
        "ALTER ROLE jobradar_app SUPERUSER",
        "COPY (SELECT 1) TO PROGRAM 'true'",
        "CREATE EXTENSION IF NOT EXISTS pg_trgm",
        "DROP EXTENSION vector",
        "CREATE DATABASE intruder",
    ],
)
async def test_the_application_role_cannot_change_anything_but_rows(
    app_engine: AsyncEngine, statement: str
) -> None:
    assert await _sqlstate(app_engine, statement) == INSUFFICIENT_PRIVILEGE


async def test_the_application_role_is_no_superuser_and_cannot_create_anything(
    app_engine: AsyncEngine,
) -> None:
    async with app_engine.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            )
        ).one()
        assert tuple(row) == (False, False, False, False, False)
        can_create = await connection.scalar(
            text("SELECT has_schema_privilege(current_user, 'public', 'CREATE')")
        )
    assert can_create is False


async def test_the_application_role_can_read_and_write_every_table(
    app_engine: AsyncEngine,
) -> None:
    async with app_engine.connect() as connection:
        tables = (
            await connection.scalars(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            )
        ).all()
        assert len(tables) >= 10  # the whole schema, not an empty one
        for table in tables:
            await connection.execute(text(f'SELECT count(*) FROM "{table}"'))
            for privilege in ("INSERT", "UPDATE", "DELETE"):
                allowed = await connection.scalar(
                    text(f"SELECT has_table_privilege(current_user, 'public.\"{table}\"', :p)"),
                    {"p": privilege},
                )
                assert allowed is True, (table, privilege)


async def test_the_migration_history_is_not_the_applications_to_read_or_edit(
    app_engine: AsyncEngine,
) -> None:
    assert await _sqlstate(app_engine, "SELECT * FROM alembic_version") == INSUFFICIENT_PRIVILEGE
    assert (
        await _sqlstate(app_engine, "UPDATE alembic_version SET version_num = 'x'")
        == INSUFFICIENT_PRIVILEGE
    )


async def test_what_the_application_uses_besides_plain_rows_works(app_engine: AsyncEngine) -> None:
    """pgvector's operator, advisory locks, row locks and the clock: the things the code does
    beyond SELECT/INSERT/UPDATE/DELETE."""
    async with app_engine.begin() as connection:
        distance = await connection.scalar(text("SELECT '[1,0,0]'::vector <=> '[0,1,0]'::vector"))
        await connection.execute(text("SELECT pg_advisory_xact_lock(42)"))
        await connection.execute(text("SELECT id FROM users LIMIT 1 FOR UPDATE"))
        await connection.execute(text("SELECT id FROM users LIMIT 1 FOR SHARE"))
        stamp = await connection.scalar(text("SELECT clock_timestamp()"))
    assert distance == 1.0 and stamp is not None


async def test_a_table_the_owner_creates_later_is_open_to_the_application_at_once(
    urls: dict[str, URL], app_engine: AsyncEngine
) -> None:
    owner = _engine(urls["owner"])
    try:
        async with owner.begin() as connection:
            await connection.execute(text("CREATE TABLE later_table (id int)"))
        assert await _sqlstate(app_engine, "INSERT INTO later_table VALUES (1)") is None
        assert await _sqlstate(app_engine, "DROP TABLE later_table") == INSUFFICIENT_PRIVILEGE
        async with owner.begin() as connection:
            await connection.execute(text("DROP TABLE later_table"))
    finally:
        await owner.dispose()


async def test_grants_can_be_run_again_and_hand_a_restored_database_to_the_owner(
    urls: dict[str, URL], app_engine: AsyncEngine
) -> None:
    """A restore runs as the superuser, so what it creates belongs to the superuser."""
    grants = (DEPLOY / "grants.sql").read_text(encoding="utf-8")
    await _admin(
        urls["admin"],
        "CREATE TYPE restored_kind AS ENUM ('a'); CREATE TABLE restored_table (k restored_kind);",
    )
    await _admin(urls["admin"], grants)  # the run after the restore
    await _admin(urls["admin"], grants)  # and nothing breaks when it is run again

    as_super = _engine(urls["admin"])
    try:
        async with as_super.connect() as connection:
            owners = {
                name: owner
                for name, owner in (
                    await connection.execute(
                        text(
                            "SELECT c.relname, pg_get_userbyid(c.relowner) FROM pg_class c "
                            "WHERE c.relname IN ('restored_table', 'users')"
                        )
                    )
                ).all()
            }
            type_owner = await connection.scalar(
                text(
                    "SELECT pg_get_userbyid(typowner) FROM pg_type WHERE typname = 'restored_kind'"
                )
            )
            extension_owner = await connection.scalar(
                text("SELECT pg_get_userbyid(typowner) FROM pg_type WHERE typname = 'vector'")
            )
    finally:
        await as_super.dispose()
    assert owners == {"restored_table": "jobradar_owner", "users": "jobradar_owner"}
    assert type_owner == "jobradar_owner"
    assert extension_owner != "jobradar_owner"  # pgvector's own objects are left alone
    assert await _sqlstate(app_engine, "SELECT * FROM restored_table") is None
    await _admin(urls["admin"], "DROP TABLE restored_table; DROP TYPE restored_kind")


async def test_the_api_works_end_to_end_as_the_application_role(
    app: FastAPI, app_engine: AsyncEngine
) -> None:
    sessions = async_sessionmaker(app_engine, expire_on_commit=False)

    async def session_as_the_application_role() -> AsyncIterator[object]:
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = session_as_the_application_role
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await auth_headers(client, "roles@example.com")  # register + sign in + refresh
        me = await client.get("/api/v1/users/me", headers=headers)
        cv = await client.put(
            "/api/v1/cv",
            content=b"Python developer\nSkills: Python, SQL",
            headers={**headers, "content-type": "text/plain"},
        )
        skills = await client.put(
            "/api/v1/cv/skills", json={"skills": ["Python", "SQL"]}, headers=headers
        )
        preferences = await client.put(
            "/api/v1/preferences", json={"seniority_levels": ["senior"]}, headers=headers
        )
        profile = await client.put(
            "/api/v1/profile", json={"full_name": "Alex Example"}, headers=headers
        )
        matches = await client.get("/api/v1/matches", headers=headers)
        deleted = await client.delete("/api/v1/cv", headers=headers)
    assert [r.status_code for r in (me, cv, skills, preferences, profile, matches, deleted)] == [
        200,
        200,
        200,
        200,
        200,
        200,
        204,
    ]
    async with app_engine.begin() as connection:  # leave nothing behind in the scratch database
        await connection.execute(text("DELETE FROM users WHERE email = 'roles@example.com'"))


def test_the_init_script_closes_the_network_to_the_superuser_before_the_images_own_rules() -> None:
    lines = (DEPLOY / "init" / "10-roles.sh").read_text(encoding="utf-8").splitlines()
    echoes = [line.strip() for line in lines if line.strip().startswith('echo "host')]

    assert echoes[:2] == [
        'echo "host all postgres 0.0.0.0/0 reject"',
        'echo "host all postgres ::/0 reject"',
    ]
    assert 'echo "host all jobradar_owner,jobradar_app 0.0.0.0/0 reject"' in echoes
    assert echoes.index('echo "host all jobradar_owner,jobradar_app 0.0.0.0/0 reject"') > (
        echoes.index('echo "host jobradar jobradar_owner,jobradar_app 0.0.0.0/0 scram-sha-256"')
    )
    last_echo = max(i for i, line in enumerate(lines) if line.strip() == echoes[-1])
    assert lines.index('  cat "$hba"') > last_echo  # ours first: the first matching line wins
