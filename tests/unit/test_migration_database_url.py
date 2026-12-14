"""MIGRATION_DATABASE_URL: which database `alembic` connects to, and the production checks."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

ROOT = Path(__file__).resolve().parent.parent.parent
APP = "postgresql+asyncpg://jobradar_app:a-long-random-one@db:5432/jobradar"
OWNER = "postgresql+asyncpg://jobradar_owner:another-long-one@db:5432/jobradar"
PRODUCTION = {
    "env": "production",
    "redis_url": "redis://:a-long-random-one@redis:6379/0",
    "secret_key": "x" * 40,
    "registration_enabled": False,
}


def settings(**overrides: object) -> Settings:
    values = {"database_url": APP, **PRODUCTION, **overrides}
    return Settings(_env_file=None, **values)  # type: ignore[call-arg, arg-type]


def test_it_is_empty_by_default_so_nothing_changes_without_it() -> None:
    assert settings().migration_database_url == ""


def test_production_accepts_a_separate_migration_role() -> None:
    assert settings(migration_database_url=OWNER).migration_database_url == OWNER


@pytest.mark.parametrize("password", ["postgres", "change-me"])
def test_production_refuses_an_example_password_in_it(password: str) -> None:
    url = f"postgresql+asyncpg://jobradar_owner:{password}@db:5432/jobradar"

    with pytest.raises(ValidationError, match="MIGRATION_DATABASE_URL must not use an example"):
        settings(migration_database_url=url)


def test_production_refuses_one_that_is_not_a_database_url_without_echoing_it() -> None:
    with pytest.raises(ValidationError) as error:
        settings(migration_database_url="not a url with secret-pass")

    assert "not a valid database URL" in str(error.value)
    assert "secret-pass" not in str(error.value)


def test_development_does_not_check_it() -> None:
    url = "postgresql+asyncpg://postgres:postgres@localhost:5432/jobradar"

    assert settings(env="development", migration_database_url=url).migration_database_url == url


def test_migrations_use_the_migration_url_when_one_is_set() -> None:
    assert settings(migration_database_url=OWNER).schema_database_url == OWNER


def test_migrations_use_database_url_when_there_is_no_migration_url() -> None:
    assert settings().schema_database_url == APP


def test_migrations_env_asks_the_settings_and_lets_an_explicit_url_win() -> None:
    source = (ROOT / "migrations" / "env.py").read_text(encoding="utf-8")

    assert 'explicit = config.get_main_option("sqlalchemy.url")' in source
    assert "return get_settings().schema_database_url" in source
    assert source.index("if explicit:") < source.index("get_settings().schema_database_url")
