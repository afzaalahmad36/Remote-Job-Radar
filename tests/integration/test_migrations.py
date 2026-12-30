import asyncio
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.db_utils import alembic_config

# These tests are sync on purpose: Alembic's env.py calls asyncio.run(), which cannot run inside
# an already-running event loop (the one an `async def` test would be in).


@pytest.fixture
def config(test_database_url: str) -> Iterator[Config]:
    """Alembic config for the test DB. Whatever a test does, the DB is back at head afterwards,
    so these tests cannot affect the order-sensitive DB tests that run after them."""
    cfg = alembic_config(test_database_url)
    command.upgrade(cfg, "head")
    yield cfg
    command.upgrade(cfg, "head")


def query(database_url: str, sql: str) -> list[str]:
    async def run() -> list[str]:
        engine = create_async_engine(database_url, poolclass=NullPool)
        async with engine.connect() as connection:
            rows = (await connection.execute(text(sql))).scalars().all()
        await engine.dispose()
        return [str(row) for row in rows]

    return asyncio.run(run())


def test_upgrade_head_creates_the_schema(config: Config, test_database_url: str) -> None:
    command.downgrade(config, "base")

    command.upgrade(config, "head")

    tables = query(test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname='public'")
    assert {"users", "sources", "jobs", "cvs", "job_preferences"} <= set(tables)


def test_migrations_match_the_models(config: Config) -> None:
    command.check(config)  # raises if the models differ from what the migrations build


def test_downgrade_removes_tables_and_enum_types(config: Config, test_database_url: str) -> None:
    command.downgrade(config, "base")

    tables = query(test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname='public'")
    enum_types = query(test_database_url, "SELECT typname FROM pg_type WHERE typtype = 'e'")
    assert tables == ["alembic_version"]
    assert enum_types == []


def test_upgrade_after_downgrade_lands_on_the_latest_revision(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    version = query(test_database_url, "SELECT version_num FROM alembic_version")
    assert version == [ScriptDirectory.from_config(config).get_current_head()]


# --- the extraction-state migration -------------------------------------------------------------

BEFORE_STATE = "7bb837af91cb"  # the revision just before extraction state was added
INSERT_JOB = (
    "WITH u AS (INSERT INTO users (id, email, hashed_password) "
    "  VALUES (gen_random_uuid(), 'm@example.com', 'x') RETURNING id), "
    "s AS (INSERT INTO sources (id, user_id, type, name) "
    "  SELECT gen_random_uuid(), id, 'rss', 'feed' FROM u RETURNING id) "
    "INSERT INTO jobs (id, source_id, external_id, raw_text{columns}) "
    "SELECT gen_random_uuid(), id, 'post-1', 'Hiring a Python developer'{values} FROM s"
)


def execute(database_url: str, sql: str) -> None:
    async def run() -> None:
        engine = create_async_engine(database_url, poolclass=NullPool)
        async with engine.begin() as connection:
            await connection.execute(text(sql))
        await engine.dispose()

    asyncio.run(run())


def clear_data(database_url: str) -> None:
    execute(database_url, "DELETE FROM users")  # cascades to sources and jobs


def test_existing_jobs_keep_their_data_and_wait_for_the_rules(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_STATE)
    try:
        execute(test_database_url, INSERT_JOB.format(columns="", values=""))

        command.upgrade(config, "head")

        row = query(
            test_database_url,
            "SELECT concat_ws('|', extraction_status, llm_enrichment, extraction_attempts, "
            "extraction_retries, coalesce(extraction_method::text, 'NULL'), raw_text) FROM jobs",
        )
        assert row == ["pending|not_needed|0|0|NULL|Hiring a Python developer"]
        # ...and the partial index predicate matches it: this is how the sweep finds it.
        waiting = query(
            test_database_url, "SELECT count(*) FROM jobs WHERE extraction_method IS NULL"
        )
        assert waiting == ["1"]
    finally:
        clear_data(test_database_url)


def test_the_upgrade_stops_if_a_job_already_has_a_seniority(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_STATE)
    try:
        execute(
            test_database_url,
            INSERT_JOB.format(columns=", seniority", values=", 'senior'"),
        )

        with pytest.raises(Exception, match="jobs.seniority has values"):
            command.upgrade(config, "head")

        # Nothing was half-applied: still on the old revision, and seniority is still text.
        assert query(test_database_url, "SELECT version_num FROM alembic_version") == [BEFORE_STATE]
        assert query(test_database_url, "SELECT seniority FROM jobs") == ["senior"]
    finally:
        clear_data(test_database_url)


def test_a_one_step_downgrade_undoes_the_schema_but_keeps_the_not_a_job_label(
    config: Config, test_database_url: str
) -> None:
    execute(
        test_database_url,
        INSERT_JOB.format(columns=", extraction_status", values=", 'not_a_job'"),
    )
    try:
        command.downgrade(config, BEFORE_STATE)

        assert "llm_usage" not in query(
            test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname='public'"
        )
        columns = query(
            test_database_url,
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'jobs'",
        )
        assert not {"salary_period", "llm_enrichment", "extraction_retries"} & set(columns)
        # Older code never sees an unknown status: the row moved to extraction_failed.
        assert query(test_database_url, "SELECT extraction_status FROM jobs") == [
            "extraction_failed"
        ]
        # The enum value cannot be removed from the type (documented in the migration).
        labels = query(
            test_database_url,
            "SELECT enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
            "WHERE t.typname = 'extraction_status'",
        )
        assert "not_a_job" in labels
        # The new enum types are gone, and the seniority column is text again.
        assert (
            query(
                test_database_url,
                "SELECT typname FROM pg_type WHERE typname IN "
                "('salary_period', 'extraction_method', 'llm_enrichment', 'seniority')",
            )
            == []
        )
        assert query(
            test_database_url,
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'jobs' AND column_name = 'seniority'",
        ) == ["character varying"]

        command.upgrade(config, "head")  # ADD VALUE IF NOT EXISTS: the leftover label is fine
    finally:
        clear_data(test_database_url)


# --- the skills and preferences migration -------------------------------------------------------

BEFORE_SKILLS = "f29a32b4831a"  # the revision just before cv skills and job preferences
INSERT_CV = (
    "WITH u AS (INSERT INTO users (id, email, hashed_password) "
    "  VALUES (gen_random_uuid(), 'cv@example.com', 'x') RETURNING id) "
    "INSERT INTO cvs (id, user_id, text, source_format, char_count, content_hash) "
    "SELECT gen_random_uuid(), id, 'Python developer', 'text', 16, repeat('0', 64) FROM u"
)


def test_a_cv_stored_before_the_migration_gets_no_skills_and_is_not_marked_edited(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_SKILLS)
    try:
        execute(test_database_url, INSERT_CV)

        command.upgrade(config, "head")

        row = query(
            test_database_url, "SELECT concat_ws('|', skills, skills_edited, text) FROM cvs"
        )
        assert row == ["{}|f|Python developer"]
    finally:
        clear_data(test_database_url)


def test_downgrading_the_skills_migration_drops_its_columns_and_table_but_not_the_job_enums(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_SKILLS)

    tables = query(test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname='public'")
    columns = query(
        test_database_url,
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'cvs'",
    )
    enums = query(test_database_url, "SELECT typname FROM pg_type WHERE typtype = 'e'")
    assert "job_preferences" not in tables and "cvs" in tables
    assert not {"skills", "skills_edited"} & set(columns)
    assert {"seniority", "remote_policy", "salary_period"} <= set(enums)  # still used by jobs


# --- applications outlive their job -------------------------------------------------------------

BEFORE_HISTORY = "a4d7e19c2b60"  # applications that were deleted with their job
TRACKED_JOB = (
    "WITH u AS (INSERT INTO users (id, email, hashed_password) "
    "  VALUES (gen_random_uuid(), 'h@example.com', 'x') RETURNING id), "
    "s AS (INSERT INTO sources (id, user_id, type, name) "
    "  SELECT gen_random_uuid(), id, 'rss', repeat('f', 255) FROM u RETURNING id, user_id), "
    "j AS (INSERT INTO jobs (id, source_id, external_id, raw_text, title, company, apply_url, "
    "  apply_email) SELECT gen_random_uuid(), id, 'post-1', 'Hiring', repeat('t', 500), "
    "  repeat('c', 255), 'https://example.com/' || repeat('u', 3000), repeat('e', 320) FROM s "
    "  RETURNING id) "
    "INSERT INTO applications (id, user_id, job_id, status, updated_at) "
    "SELECT gen_random_uuid(), s.user_id, j.id, 'applied', '2026-01-01T00:00:00Z' FROM s, j"
)


def test_existing_applications_get_a_copy_of_their_job_even_at_the_longest_values(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_HISTORY)
    try:
        execute(test_database_url, TRACKED_JOB)

        command.upgrade(config, "head")

        row = query(
            test_database_url,
            "SELECT concat_ws('|', length(job_title), length(job_company), "
            "length(job_apply_url), length(job_apply_email), length(job_source_name), "
            "updated_at = '2026-01-01T00:00:00Z') FROM applications",
        )
        assert row == ["500|255|3020|320|255|t"]
    finally:
        command.upgrade(config, "head")
        clear_data(test_database_url)


def test_the_downgrade_works_while_every_application_has_its_job(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_HISTORY)
    try:
        execute(test_database_url, TRACKED_JOB)
        command.upgrade(config, "head")

        command.downgrade(config, BEFORE_HISTORY)

        assert query(test_database_url, "SELECT status::text FROM applications") == ["applied"]
        execute(test_database_url, "DELETE FROM jobs")  # the old rule is back: it cascades
        assert query(test_database_url, "SELECT count(*) FROM applications") == ["0"]
    finally:
        command.upgrade(config, "head")
        clear_data(test_database_url)


def test_the_downgrade_refuses_to_throw_away_an_application_that_lost_its_job(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_HISTORY)
    try:
        execute(test_database_url, TRACKED_JOB)
        command.upgrade(config, "head")
        execute(test_database_url, "DELETE FROM sources")

        with pytest.raises(RuntimeError, match="1 application\\(s\\) have no job"):
            command.downgrade(config, BEFORE_HISTORY)

        # Nothing was half-applied: still at head, and the application is there.
        version = query(test_database_url, "SELECT version_num FROM alembic_version")
        assert version == [ScriptDirectory.from_config(config).get_current_head()]
        assert query(test_database_url, "SELECT count(*) FROM applications") == ["1"]
    finally:
        clear_data(test_database_url)


# --- the email-confirmation migration -----------------------------------------------------------

BEFORE_EMAIL_TOKENS = "d5a8c2f1b9e3"  # the revision just before email_tokens and email_verified_at


def test_existing_users_are_confirmed_by_the_migration_so_nobody_is_locked_out(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_EMAIL_TOKENS)
    try:
        execute(
            test_database_url,
            "INSERT INTO users (id, email, hashed_password, created_at) VALUES "
            "(gen_random_uuid(), 'old@example.com', 'x', '2026-01-02 03:04:05+00')",
        )

        command.upgrade(config, "head")

        rows = query(
            test_database_url,
            "SELECT (email_verified_at = created_at)::text FROM users",
        )
        assert rows == ["true"]
        tables = query(
            test_database_url, "SELECT tablename FROM pg_tables WHERE tablename = 'email_tokens'"
        )
        assert tables == ["email_tokens"]
    finally:
        clear_data(test_database_url)


def test_a_user_made_after_the_migration_starts_unconfirmed(
    config: Config, test_database_url: str
) -> None:
    try:
        execute(
            test_database_url,
            "INSERT INTO users (id, email, hashed_password) "
            "VALUES (gen_random_uuid(), 'new@example.com', 'x')",
        )

        assert query(test_database_url, "SELECT email_verified_at IS NULL FROM users") == ["True"]
    finally:
        clear_data(test_database_url)


def test_the_downgrade_removes_the_table_the_enum_and_the_column(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_EMAIL_TOKENS)

    assert (
        query(test_database_url, "SELECT tablename FROM pg_tables WHERE tablename = 'email_tokens'")
        == []
    )
    assert (
        query(
            test_database_url, "SELECT typname FROM pg_type WHERE typname = 'email_token_purpose'"
        )
        == []
    )
    columns = query(
        test_database_url,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'users' AND column_name = 'email_verified_at'",
    )
    assert columns == []


# --- the link to the original post ----------------------------------------------------------------

BEFORE_POST_URL = "a9c3e5f7b1d4"  # the revision just before jobs.post_url
IDS_AND_LINKS = {
    "https://example.com/jobs/1?a=b#c": "kept",
    "HTTP://example.com": "kept",
    "https://news.example.com/item?id=1@2": "kept",
    "demo-01": "none",
    "sha256:abc": "none",
    "javascript:alert(1)//https://example.com": "none",
    "https://bank.example@evil.example/": "none",
    "https://example.com/a b": "none",
    r"https://example.com\@evil.example/": "none",
}


def test_old_posts_get_their_link_from_an_id_that_is_a_web_address(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, BEFORE_POST_URL)
    try:
        execute(test_database_url, TRACKED_JOB)
        # `\\:` is how SQLAlchemy's text() writes a colon that does not start a parameter.
        values = ", ".join(f"('{external_id}')" for external_id in IDS_AND_LINKS)
        execute(
            test_database_url,
            "INSERT INTO jobs (id, source_id, external_id, raw_text) "
            "SELECT gen_random_uuid(), s.id, v.id, 'x' "
            f"FROM sources s, (VALUES {values}) AS v(id)".replace(":", r"\:"),
        )
        execute(
            test_database_url,
            r"UPDATE jobs SET external_id = 'https\://example.com/tracked' "
            "WHERE external_id = 'post-1'",
        )

        command.upgrade(config, "head")

        rows = query(
            test_database_url,
            "SELECT external_id || ' ' || CASE WHEN post_url IS NULL THEN 'none' "
            "WHEN post_url = external_id THEN 'kept' ELSE 'wrong' END FROM jobs "
            "WHERE title IS NULL",
        )
        assert sorted(rows) == sorted(f"{key} {value}" for key, value in IDS_AND_LINKS.items())
        copies = query(
            test_database_url,
            "SELECT job_post_url || ' ' || (updated_at = '2026-01-01T00:00:00Z') FROM applications",
        )
        assert copies == ["https://example.com/tracked true"]

        command.downgrade(config, BEFORE_POST_URL)
        assert query(test_database_url, "SELECT count(*) FROM jobs") == ["10"]
        assert query(test_database_url, "SELECT count(*) FROM applications") == ["1"]
    finally:
        command.upgrade(config, "head")
        clear_data(test_database_url)


def test_the_downgrade_removes_the_details_for_job_forms(
    config: Config, test_database_url: str
) -> None:
    command.downgrade(config, "c6f1d8a3e472")

    tables = query(test_database_url, "SELECT tablename FROM pg_tables WHERE schemaname='public'")
    assert "application_profiles" not in tables and "applications" in tables


def test_the_projects_column_keeps_details_that_were_already_saved(
    config: Config, test_database_url: str
) -> None:
    try:
        command.downgrade(config, "e8b2f4c6a019")
        execute(
            test_database_url,
            "INSERT INTO users (id, email, hashed_password) "
            "VALUES (gen_random_uuid(), 'ann@example.com', 'x')",
        )
        execute(
            test_database_url,
            "INSERT INTO application_profiles (id, user_id, full_name) "
            "SELECT gen_random_uuid(), id, 'Ann Example' FROM users",
        )
        command.upgrade(config, "head")

        saved = query(
            test_database_url, "SELECT full_name || ' ' || projects FROM application_profiles"
        )
        assert saved == ["Ann Example []"]

        command.downgrade(config, "e8b2f4c6a019")
        assert query(test_database_url, "SELECT full_name FROM application_profiles") == [
            "Ann Example"
        ]
    finally:
        command.upgrade(config, "head")
        clear_data(test_database_url)


def test_applications_that_already_exist_get_no_reminder(
    config: Config, test_database_url: str
) -> None:
    try:
        command.downgrade(config, "f3a9d2c7b581")
        execute(
            test_database_url,
            "INSERT INTO users (id, email, hashed_password) "
            "VALUES (gen_random_uuid(), 'ann@example.com', 'x')",
        )
        execute(
            test_database_url,
            "INSERT INTO applications (id, user_id, status, job_source_name) "
            "SELECT gen_random_uuid(), id, 'applied', 'A feed' FROM users",
        )
        command.upgrade(config, "head")

        reminders = "SELECT count(*) FROM applications WHERE follow_up_on IS NULL"
        assert query(test_database_url, reminders) == ["1"]

        command.downgrade(config, "f3a9d2c7b581")
        assert query(test_database_url, "SELECT status FROM applications") == ["applied"]
    finally:
        command.upgrade(config, "head")
        clear_data(test_database_url)


def test_the_downgrade_refuses_to_strand_a_company_board(
    config: Config, test_database_url: str
) -> None:
    try:
        command.downgrade(config, "a7c4e1f9b362")  # nothing uses the type: allowed
        command.upgrade(config, "head")
        execute(
            test_database_url,
            "INSERT INTO users (id, email, hashed_password) "
            "VALUES (gen_random_uuid(), 'ann@example.com', 'x')",
        )
        execute(
            test_database_url,
            "INSERT INTO sources (id, user_id, type, name) "
            "SELECT gen_random_uuid(), id, 'company_board', 'Acme' FROM users",
        )

        with pytest.raises(DBAPIError, match="Delete the company_board sources first"):
            command.downgrade(config, "a7c4e1f9b362")

        assert query(test_database_url, "SELECT name FROM sources") == ["Acme"]
    finally:
        clear_data(test_database_url)
