import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app import models  # noqa: F401  (importing the models registers their tables on Base)
from app.core.config import get_settings
from app.db.base import Base

config = context.config

if config.config_file_name is not None:
    # disable_existing_loggers=False so running migrations doesn't silence the app's own loggers.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Alembic compares this metadata with the database to autogenerate migrations.
target_metadata = Base.metadata


APP_ROLE = "jobradar_app"  # the role of the running application, see deploy/postgres/grants.sql


def get_url() -> str:
    """The database to migrate: an explicit `sqlalchemy.url` (tests set one), else
    MIGRATION_DATABASE_URL (a role that may change the schema), else DATABASE_URL."""
    explicit = config.get_main_option("sqlalchemy.url")
    if explicit:  # read no settings at all, so a test needs no environment
        return explicit
    return get_settings().schema_database_url


def keep_migration_history_read_only(connection: Connection) -> None:
    """Take `alembic_version` away from the application's role, if that role exists.

    The default privileges set for the owner (deploy/postgres/grants.sql) give the application
    every table a migration creates, this one included, and it has no business editing the record
    of which migrations ran. Without that role (local development, CI) this does nothing.
    """
    connection.execute(
        text(
            "DO $$ BEGIN "
            f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN "
            f"REVOKE ALL ON alembic_version FROM {APP_ROLE}; "
            "END IF; END $$"
        )
    )


def run_migrations_offline() -> None:
    """Emit the SQL as text instead of running it (`alembic upgrade head --sql`)."""
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)

    with context.begin_transaction():
        context.run_migrations()
        keep_migration_history_read_only(connection)


async def run_async_migrations() -> None:
    # Alembic itself is synchronous, so we open an async connection and hand Alembic a sync
    # view of it with `run_sync`. NullPool: a one-off connection, closed right after.
    connectable = create_async_engine(get_url(), poolclass=pool.NullPool, hide_parameters=True)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
