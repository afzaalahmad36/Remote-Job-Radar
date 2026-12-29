"""Changing the password and deleting the account: `POST` and `DELETE /api/v1/users/me`."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.core.security import create_access_token
from app.db.base import Base
from app.models import (
    Application,
    ApplicationEvent,
    ApplicationStatus,
    Job,
    LlmUsageEntry,
    RefreshToken,
    Source,
    SourceType,
    User,
)
from app.services import match_runner
from tests.auth_helpers import EMAIL, PASSWORD, bearer, login, refresh, register

NEW_PASSWORD = "a-brand-new-passphrase"
ME = "/api/v1/users/me"
PASSWORD_URL = f"{ME}/password"


async def sign_in(client: AsyncClient, email: str = EMAIL) -> dict[str, str]:
    await register(client, email=email)
    response = await login(client, email=email)
    assert response.status_code == 200
    tokens: dict[str, str] = response.json()
    return tokens


async def change(
    client: AsyncClient, access: str, current: str = PASSWORD, new: str = NEW_PASSWORD
) -> Response:
    return await client.post(
        PASSWORD_URL,
        json={"current_password": current, "new_password": new},
        headers=bearer(access),
    )


async def delete_account(client: AsyncClient, access: str, password: str = PASSWORD) -> Response:
    return await client.request("DELETE", ME, json={"password": password}, headers=bearer(access))


def old_token(user_id: uuid.UUID, settings: Settings, seconds_ago: int = 5) -> str:
    """An access token issued a few seconds ago, as one from before a password change would be."""
    return create_access_token(
        user_id,
        settings.secret_key.get_secret_value(),
        settings.access_token_expire_minutes,
        now=datetime.now(UTC) - timedelta(seconds=seconds_ago),
    )


# --- change the password ----------------------------------------------------------------------


async def test_the_new_password_works_and_the_old_one_does_not(db_client: AsyncClient) -> None:
    tokens = await sign_in(db_client)

    response = await change(db_client, tokens["access_token"])

    assert response.status_code == 204 and response.content == b""
    assert (await login(db_client, password=PASSWORD)).status_code == 401
    assert (await login(db_client, password=NEW_PASSWORD)).status_code == 200


async def test_every_session_ends_not_only_the_current_one(db_client: AsyncClient) -> None:
    tokens = await sign_in(db_client)
    other_device = (await login(db_client)).json()  # a second login: its own refresh family
    assert (await refresh(db_client, other_device["refresh_token"])).status_code == 200  # alive

    await change(db_client, tokens["access_token"])

    again = other_device["refresh_token"]
    assert (await refresh(db_client, tokens["refresh_token"])).status_code == 401
    assert (await refresh(db_client, again)).status_code == 401  # even the rotated one


async def test_an_access_token_from_before_the_change_is_refused_and_a_new_one_works(
    db_client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    tokens = await sign_in(db_client)
    user_id = await db_session.scalar(select(User.id).where(User.email == EMAIL))
    assert user_id is not None
    before = old_token(user_id, settings)
    assert (await db_client.get(ME, headers=bearer(before))).status_code == 200

    await change(db_client, tokens["access_token"])

    stale = await db_client.get(ME, headers=bearer(before))
    fresh = await db_client.get(
        ME, headers=bearer((await login(db_client, password=NEW_PASSWORD)).json()["access_token"])
    )
    assert stale.status_code == 401
    assert stale.json()["code"] == "authentication_failed"
    assert fresh.status_code == 200


async def test_a_token_issued_in_the_same_second_as_a_change_is_the_documented_window(
    db_client: AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    """Both times are whole seconds, so this is accepted. It is a window of under a second, and
    this test is here so that it stays a known, visible fact."""
    tokens = await sign_in(db_client)
    await change(db_client, tokens["access_token"])
    changed = await db_session.scalar(select(User.password_changed_at).where(User.email == EMAIL))
    assert changed is not None
    user_id = await db_session.scalar(select(User.id).where(User.email == EMAIL))
    assert user_id is not None
    same_second = create_access_token(
        user_id,
        settings.secret_key.get_secret_value(),
        settings.access_token_expire_minutes,
        now=changed.replace(microsecond=0),
    )

    assert (await db_client.get(ME, headers=bearer(same_second))).status_code == 200


async def test_a_wrong_current_password_is_a_403_and_changes_nothing(
    db_client: AsyncClient,
) -> None:
    tokens = await sign_in(db_client)

    response = await change(db_client, tokens["access_token"], current="not-my-password")

    assert response.status_code == 403  # not 401: the web app would end the session for that
    assert response.json() == {"detail": "The password is not correct.", "code": "wrong_password"}
    assert "www-authenticate" not in response.headers
    assert (await login(db_client, password=PASSWORD)).status_code == 200  # still the old one
    assert (await refresh(db_client, tokens["refresh_token"])).status_code == 200  # still signed in


async def test_wrong_current_passwords_use_up_the_same_limit_as_failed_sign_ins(
    app: FastAPI, db_client: AsyncClient
) -> None:
    app.state.login_failure_limiter = RateLimiter(max_attempts=3, window_seconds=900)
    tokens = await sign_in(db_client)
    access = tokens["access_token"]

    wrong = [(await change(db_client, access, current="nope")).status_code for _ in range(2)]
    one_sign_in_failure = (await login(db_client, password="nope")).status_code  # the 3rd, shared
    blocked = await change(db_client, access)  # the right password too, until the window passes

    assert wrong == [403, 403] and one_sign_in_failure == 401
    assert blocked.status_code == 429 and blocked.json()["code"] == "rate_limited"
    assert (await login(db_client)).status_code == 429  # sign-in is blocked by the same budget


async def test_a_successful_change_does_not_use_up_the_limit(
    app: FastAPI, db_client: AsyncClient
) -> None:
    app.state.login_failure_limiter = RateLimiter(max_attempts=1, window_seconds=900)
    tokens = await sign_in(db_client)

    first = await change(db_client, tokens["access_token"])
    second = await change(
        db_client,
        (await login(db_client, password=NEW_PASSWORD)).json()["access_token"],
        current=NEW_PASSWORD,
        new="yet-another-passphrase",
    )

    assert [first.status_code, second.status_code] == [204, 204]


@pytest.mark.parametrize(
    ("current", "new", "code"),
    [
        (PASSWORD, PASSWORD, "password_unchanged"),  # the same one
        (PASSWORD, "short", "validation_error"),  # under 8 characters
        (PASSWORD, "x" * 129, "validation_error"),  # over 128: argon2 hashes whatever it gets
    ],
)
async def test_an_unusable_new_password_is_a_422_and_changes_nothing(
    db_client: AsyncClient, current: str, new: str, code: str
) -> None:
    tokens = await sign_in(db_client)

    response = await change(db_client, tokens["access_token"], current=current, new=new)

    assert response.status_code == 422 and response.json()["code"] == code
    assert (await login(db_client, password=PASSWORD)).status_code == 200


async def test_the_same_password_is_not_reported_to_someone_who_does_not_know_it(
    db_client: AsyncClient,
) -> None:
    """The check comes after the password check, so "new equals current" cannot be used to learn
    whether a guess at the current password was right."""
    tokens = await sign_in(db_client)

    response = await change(db_client, tokens["access_token"], current="guess-one", new="guess-one")

    assert response.status_code == 403 and response.json()["code"] == "wrong_password"


@pytest.mark.parametrize("method", ["POST", "DELETE"])
async def test_both_need_a_signed_in_user(db_client: AsyncClient, method: str) -> None:
    url = PASSWORD_URL if method == "POST" else ME
    body = (
        {"current_password": "x", "new_password": NEW_PASSWORD}
        if method == "POST"
        else {"password": "x"}
    )

    response = await db_client.request(method, url, json=body)

    assert response.status_code == 401


async def test_a_body_with_unknown_fields_is_refused(db_client: AsyncClient) -> None:
    tokens = await sign_in(db_client)

    response = await db_client.post(
        PASSWORD_URL,
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD, "admin": True},
        headers=bearer(tokens["access_token"]),
    )

    assert response.status_code == 422


# --- delete the account -----------------------------------------------------------------------


def tables_with_a_user_column() -> list[str]:
    return sorted(t.name for t in Base.metadata.tables.values() if "user_id" in t.columns)


async def rows_of_user(session: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    counts = {}
    for name in tables_with_a_user_column():
        counts[name] = int(
            await session.scalar(
                text(f'SELECT count(*) FROM "{name}" WHERE user_id = :u'), {"u": user_id}
            )
            or 0
        )
    return counts


async def seed(session: AsyncSession, user_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """A source with a job, a tracked application with its event, and an LLM usage row. Returns
    the job id and the application id."""
    source = Source(user_id=user_id, type=SourceType.RSS, name="feed")
    session.add(source)
    await session.flush()
    job = Job(
        source_id=source.id, external_id=str(uuid.uuid4()), raw_text="Hiring. " * 10, title="Dev"
    )
    session.add(job)
    await session.flush()
    application = Application(user_id=user_id, job_id=job.id, status=ApplicationStatus.APPLIED)
    session.add(application)
    await session.flush()
    session.add(
        ApplicationEvent(application_id=application.id, to_status=ApplicationStatus.APPLIED)
    )
    session.add(
        LlmUsageEntry(
            user_id=user_id,
            job_id=job.id,
            provider="fake",
            model="m",
            prompt_version="v1",
            outcome="ok",
        )
    )
    await session.flush()
    return job.id, application.id


async def test_deleting_the_account_removes_everything_the_user_owns(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    tokens = await sign_in(db_client)
    other = await sign_in(db_client, "bob@example.com")
    ann = await db_session.scalar(select(User.id).where(User.email == EMAIL))
    bob = await db_session.scalar(select(User.id).where(User.email == "bob@example.com"))
    assert ann is not None and bob is not None
    job_id, application_id = await seed(db_session, ann)
    await seed(db_session, bob)
    for access in (tokens["access_token"], other["access_token"]):
        headers = {**bearer(access), "content-type": "text/plain"}
        await db_client.put(
            "/api/v1/cv", content=b"Python developer\nSkills: Python", headers=headers
        )
        await db_client.put(
            "/api/v1/preferences", json={"seniority_levels": ["senior"]}, headers=bearer(access)
        )
        await db_client.put(
            "/api/v1/profile", json={"full_name": "Alex Example"}, headers=bearer(access)
        )
    before = await rows_of_user(db_session, ann)
    # the user really has data in these tables: the check below means something
    for name in ("applications", "cvs", "job_preferences", "llm_usage", "match_status", "sources"):
        assert before[name] >= 1, name
    assert before["application_profiles"] == 1
    assert before["refresh_tokens"] >= 1

    response = await delete_account(db_client, tokens["access_token"])

    assert response.status_code == 204 and response.content == b""
    assert await rows_of_user(db_session, ann) == {name: 0 for name in before}
    assert (
        await db_session.scalar(select(func.count()).select_from(Job).where(Job.id == job_id)) == 0
    )
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ApplicationEvent)
            .where(ApplicationEvent.application_id == application_id)
        )
        == 0
    )
    assert await db_session.scalar(select(User.id).where(User.id == ann)) is None
    bobs = await rows_of_user(db_session, bob)  # nobody else lost anything
    assert bobs["sources"] == 1 and bobs["cvs"] == 1 and bobs["applications"] == 1
    assert bobs["job_preferences"] == 1 and bobs["llm_usage"] == 1
    assert bobs["application_profiles"] == 1


async def test_a_session_and_a_sign_in_for_a_deleted_account_fail(db_client: AsyncClient) -> None:
    tokens = await sign_in(db_client)

    await delete_account(db_client, tokens["access_token"])

    assert (await db_client.get(ME, headers=bearer(tokens["access_token"]))).status_code == 401
    assert (await refresh(db_client, tokens["refresh_token"])).status_code == 401
    assert (await login(db_client)).status_code == 401
    assert (await register(db_client)).status_code == 201  # the email is free to use again


async def test_a_wrong_password_deletes_nothing(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    tokens = await sign_in(db_client)

    response = await delete_account(db_client, tokens["access_token"], password="not-my-password")

    assert response.status_code == 403 and response.json()["code"] == "wrong_password"
    assert await db_session.scalar(select(User.id).where(User.email == EMAIL)) is not None
    assert (await db_client.get(ME, headers=bearer(tokens["access_token"]))).status_code == 200


async def test_wrong_passwords_on_deletion_use_the_same_limit(
    app: FastAPI, db_client: AsyncClient
) -> None:
    app.state.login_failure_limiter = RateLimiter(max_attempts=2, window_seconds=900)
    tokens = await sign_in(db_client)
    access = tokens["access_token"]

    first = await delete_account(db_client, access, password="nope")
    second = await delete_account(db_client, access, password="nope")
    blocked = await delete_account(db_client, access)  # the right password: still blocked

    assert [first.status_code, second.status_code, blocked.status_code] == [403, 403, 429]


async def test_every_table_with_a_user_is_removed_with_the_user() -> None:
    """A new table with a `user_id` must cascade, or deletion would leave a person's data behind
    (or fail). Read from the schema, so adding a table without it fails here."""
    users_table = Base.metadata.tables["users"]
    checked = []
    for table in Base.metadata.tables.values():
        for column in table.columns:
            for key in column.foreign_keys:
                if key.column.table is users_table:
                    assert key.ondelete == "CASCADE", f"{table.name}.{column.name}"
                    checked.append(table.name)
    assert {"sources", "cvs", "job_preferences", "applications", "llm_usage"} <= set(checked)
    assert set(tables_with_a_user_column()) <= set(checked)  # no user_id without the foreign key


async def test_the_scoring_of_a_deleted_user_does_nothing(factory, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    """A task queued before the deletion runs after it: there is no status row, so it skips."""
    result = await match_runner.run_user_scoring(factory, uuid.uuid4(), settings)

    assert result.outcome is match_runner.RunOutcome.SKIPPED


# --- what is never written down ---------------------------------------------------------------


async def test_no_password_reaches_a_response_or_a_log(
    db_client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    secrets = ("canary-current-8f3a", "canary-new-91bd7c", "canary-delete-4e22")
    await register(db_client, password=secrets[0])
    tokens = (await login(db_client, password=secrets[0])).json()
    access = tokens["access_token"]
    bodies = []
    with caplog.at_level(logging.DEBUG):
        bodies.append(
            await change(db_client, access, current="wrong-" + secrets[0], new=secrets[1])
        )
        bodies.append(await change(db_client, access, current=secrets[0], new="short"))  # a 422
        bodies.append(await change(db_client, access, current=secrets[0], new=secrets[1]))
        fresh = (await login(db_client, password=secrets[1])).json()["access_token"]
        bodies.append(await delete_account(db_client, fresh, password="wrong-" + secrets[2]))
        bodies.append(await delete_account(db_client, fresh, password=secrets[1]))

    texts = [r.getMessage() + (r.exc_text or "") for r in caplog.records]
    for secret in (*secrets, "wrong-" + secrets[0], "wrong-" + secrets[2]):
        assert not any(secret in text for text in texts), secret
        assert not any(secret in response.text for response in bodies), secret
    assert any("Account deleted: user=" in text for text in texts)  # the id only, no email
    assert not any(EMAIL in text for text in texts)


async def test_a_rejected_body_does_not_echo_the_password(db_client: AsyncClient) -> None:
    tokens = await sign_in(db_client)

    response = await change(db_client, tokens["access_token"], new="tiny-1")

    assert response.status_code == 422
    assert "tiny-1" not in response.text and PASSWORD not in response.text


async def test_the_rows_of_the_user_include_the_refresh_tokens_it_revokes(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    tokens = await sign_in(db_client)
    await login(db_client)  # a second family

    await change(db_client, tokens["access_token"])

    revoked = await db_session.scalars(select(RefreshToken.revoked_at))
    assert all(stamp is not None for stamp in revoked.all())
