"""Sign-up with a confirmed address, forgotten passwords and the login gate, with email switched on.

The worker is not run by a broker: a test hands the queued ids to the worker's own function with a
`FakeMailer`, reads the email, and takes the token out of the link, as a person would."""

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import QueueUnavailableError
from app.core.security import create_access_token
from app.models import EmailToken, EmailTokenPurpose, RefreshToken, User
from app.services import account_mail_service, account_recovery_service
from tests.auth_helpers import EMAIL, PASSWORD, bearer, login, refresh
from tests.fakes import UNREACHABLE_REDIS_URL, FakeDailyCounter, FakeMailer, FakeTaskQueue

AUTH = "/api/v1/auth"
NEW_PASSWORD = "a-brand-new-passphrase"
OTHER = "bob@example.com"
SIGNED_UP = {"status": "check_your_email"}


@pytest.fixture
def settings(test_database_url: str) -> Settings:
    """Email is on (the console adapter: only its settings matter, nothing is sent here)."""
    return Settings(
        _env_file=None,
        env="test",
        database_url=test_database_url,
        redis_url=UNREACHABLE_REDIS_URL,
        secret_key=SecretStr("test-secret-key-at-least-32-characters-long"),
        cors_origins="http://localhost:3000",
        email_provider="console",
        email_from="Job Radar <noreply@jobs.example.com>",
        public_app_url="https://jobs.example.com",
        login_failure_limit_attempts=3,
    )


async def sign_up(client: AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return await client.post(f"{AUTH}/register", json={"email": email, "password": password})


async def post(client: AsyncClient, path: str, **body: Any) -> Response:
    return await client.post(f"{AUTH}/{path}", json=body)


async def deliver(session: AsyncSession, settings: Settings, queue: FakeTaskQueue) -> list[Any]:
    """Run the worker on everything queued so far, and return the emails it sent."""
    mailer, counter = FakeMailer(), FakeDailyCounter()
    for token_id in queue.token_emails:
        await account_mail_service.send_token_email(session, settings, mailer, counter, token_id)
    for user_id in queue.already_registered_emails:
        await account_mail_service.send_already_registered_email(
            session, settings, mailer, counter, user_id
        )
    queue.token_emails.clear()
    queue.already_registered_emails.clear()
    return list(mailer.sent)


def token_in(message: Any) -> str:
    found = re.search(r"#token=([0-9a-f.]+)", message.body)
    assert found, "the email has no link with a token"
    return found.group(1)


async def confirmed_account(
    client: AsyncClient, session: AsyncSession, settings: Settings, queue: FakeTaskQueue
) -> None:
    await sign_up(client)
    [message] = await deliver(session, settings, queue)
    assert (await post(client, "verify", token=token_in(message))).status_code == 204


async def user_row(session: AsyncSession, email: str = EMAIL) -> User:
    user = await session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


# --- sign-up -------------------------------------------------------------------------------------


async def test_a_new_address_gets_202_and_an_unconfirmed_account_and_one_email_queued(
    db_client: AsyncClient, db_session: AsyncSession, task_queue: FakeTaskQueue
) -> None:
    response = await sign_up(db_client)

    assert response.status_code == 202 and response.json() == SIGNED_UP
    user = await user_row(db_session)
    assert user.email_verified_at is None
    assert len(task_queue.token_emails) == 1 and task_queue.already_registered_emails == []
    token = await db_session.get(EmailToken, task_queue.token_emails[0])
    assert token is not None and token.user_id == user.id
    assert token.purpose is EmailTokenPurpose.VERIFY


async def test_a_taken_address_gets_the_very_same_answer(
    db_client: AsyncClient, db_session: AsyncSession, task_queue: FakeTaskQueue
) -> None:
    first = await sign_up(db_client)
    task_queue.token_emails.clear()

    again = await sign_up(db_client, password="another-long-password")

    assert (again.status_code, again.json(), again.headers.get("content-type")) == (
        first.status_code,
        first.json(),
        first.headers.get("content-type"),
    )
    assert again.json() == SIGNED_UP


async def test_a_taken_address_is_told_by_email_and_gets_no_token_and_no_new_account(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    task_queue.token_emails.clear()
    user = await user_row(db_session)
    tokens_before = await db_session.scalar(select(func.count()).select_from(EmailToken))

    await sign_up(db_client, password="another-long-password")

    assert task_queue.already_registered_emails == [user.id] and task_queue.token_emails == []
    assert await db_session.scalar(select(func.count()).select_from(EmailToken)) == tokens_before
    assert await db_session.scalar(select(func.count()).select_from(User)) == 1
    [notice] = await deliver(db_session, settings, task_queue)
    assert notice.to == EMAIL and "#token" not in notice.body and "token" not in notice.body.lower()
    assert "another-long-password" not in notice.body


async def test_the_password_of_a_second_sign_up_does_not_replace_the_first(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    await sign_up(db_client)
    old_hash = (await user_row(db_session)).hashed_password

    await sign_up(db_client, password="another-long-password")

    assert (await user_row(db_session)).hashed_password == old_hash


@pytest.mark.parametrize("taken", [False, True], ids=["new address", "taken address"])
async def test_a_password_is_hashed_on_both_paths_so_the_time_is_alike(
    db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, taken: bool
) -> None:
    if taken:
        await sign_up(db_client)
    calls: list[int] = []
    real = account_recovery_service.hash_password

    async def counting(password: str) -> str:
        calls.append(1)
        return await real(password)

    monkeypatch.setattr(account_recovery_service, "hash_password", counting)

    await sign_up(db_client)

    assert calls == [1]


async def test_a_bad_body_is_still_a_422_for_anyone(db_client: AsyncClient) -> None:
    response = await sign_up(db_client, password="short")

    assert response.status_code == 422


async def test_a_queue_that_is_down_still_gives_202_and_the_resend_recovers_it(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
    caplog: pytest.LogCaptureFixture,
) -> None:
    task_queue.fail_account_mail_with = QueueUnavailableError("down")

    response = await sign_up(db_client)

    assert response.status_code == 202 and response.json() == SIGNED_UP
    assert (await user_row(db_session)).email_verified_at is None
    assert task_queue.token_emails == []
    assert "was not queued" in caplog.text
    task_queue.fail_account_mail_with = None
    assert (await post(db_client, "resend-verification", email=EMAIL)).status_code == 202
    assert len(task_queue.token_emails) == 1


# --- confirming ----------------------------------------------------------------------------------


async def test_the_whole_confirmation_flow_ends_with_a_working_sign_in(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    [message] = await deliver(db_session, settings, task_queue)
    assert message.to == EMAIL
    assert message.body.count("https://jobs.example.com/verify#token=") == 1
    assert (await login(db_client)).status_code == 403  # not yet

    confirmed = await post(db_client, "verify", token=token_in(message))

    assert confirmed.status_code == 204 and confirmed.content == b""
    assert (await user_row(db_session)).email_verified_at is not None
    assert (await login(db_client)).status_code == 200


async def test_a_link_works_once(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    [message] = await deliver(db_session, settings, task_queue)
    token = token_in(message)

    first = await post(db_client, "verify", token=token)
    second = await post(db_client, "verify", token=token)

    assert (first.status_code, second.status_code) == (204, 400)
    assert second.json()["code"] == "invalid_token"


async def test_every_bad_token_gets_the_same_400(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    [message] = await deliver(db_session, settings, task_queue)
    token = token_in(message)
    flipped = token[:-1] + ("1" if token[-1] == "0" else "0")  # one wrong character
    answers = [
        await post(db_client, "verify", token=bad)
        for bad in ("", "garbage", "0" * 32 + "." + "0" * 32, flipped)
    ]
    row = await db_session.scalar(select(EmailToken))
    assert row is not None
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)  # the real token, now expired
    await db_session.flush()
    answers.append(await post(db_client, "verify", token=token))

    assert {(r.status_code, str(r.json())) for r in answers} == {(400, str(answers[0].json()))}
    assert answers[0].json()["code"] == "invalid_token"


async def test_a_reset_link_is_not_a_confirmation_link_and_the_other_way_round(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    [welcome] = await deliver(db_session, settings, task_queue)
    await post(db_client, "forgot-password", email=EMAIL)
    [reset] = await deliver(db_session, settings, task_queue)

    wrong_way = await post(db_client, "verify", token=token_in(reset))
    other_way = await post(
        db_client, "reset-password", token=token_in(welcome), new_password=NEW_PASSWORD
    )

    assert (wrong_way.status_code, other_way.status_code) == (400, 400)
    assert (await user_row(db_session)).email_verified_at is None  # nothing happened
    assert (await post(db_client, "verify", token=token_in(welcome))).status_code == 204


async def test_a_new_confirmation_email_replaces_the_old_link(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    [first] = await deliver(db_session, settings, task_queue)

    await post(db_client, "resend-verification", email=EMAIL)
    [second] = await deliver(db_session, settings, task_queue)

    assert (await post(db_client, "verify", token=token_in(first))).status_code == 400
    assert (await post(db_client, "verify", token=token_in(second))).status_code == 204


# --- resend --------------------------------------------------------------------------------------


async def test_resend_answers_alike_for_unconfirmed_confirmed_and_unknown_addresses(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client, EMAIL)
    await confirmed_account_for(db_client, db_session, settings, task_queue, OTHER)
    task_queue.token_emails.clear()

    answers = [
        await post(db_client, "resend-verification", email=address)
        for address in (EMAIL, OTHER, "nobody@example.com")
    ]

    assert {(r.status_code, str(r.json())) for r in answers} == {(202, str(SIGNED_UP))}
    assert len(task_queue.token_emails) == 1  # only the unconfirmed account gets a link


async def confirmed_account_for(
    client: AsyncClient,
    session: AsyncSession,
    settings: Settings,
    queue: FakeTaskQueue,
    email: str,
) -> None:
    await sign_up(client, email)
    for message in await deliver(session, settings, queue):
        if message.to == email:
            assert (await post(client, "verify", token=token_in(message))).status_code == 204


# --- the sign-in gate ----------------------------------------------------------------------------


async def test_an_unconfirmed_account_with_the_right_password_gets_403_email_not_verified(
    db_client: AsyncClient,
) -> None:
    await sign_up(db_client)

    response = await login(db_client)

    assert response.status_code == 403
    assert response.json()["code"] == "email_not_verified"
    assert "WWW-Authenticate" not in response.headers


async def test_a_wrong_password_and_an_unknown_address_look_alike_and_never_say_unconfirmed(
    db_client: AsyncClient,
) -> None:
    await sign_up(db_client)

    wrong = await login(db_client, password="not-the-password")
    unknown = await login(db_client, email="nobody@example.com")

    assert (wrong.status_code, wrong.json()) == (unknown.status_code, unknown.json())
    assert wrong.status_code == 401


async def test_the_gate_does_not_use_up_the_failed_sign_in_limit(
    db_client: AsyncClient,
) -> None:
    await sign_up(db_client)  # the limit is 3 failures in the window (see `settings`)

    refusals = [(await login(db_client)).status_code for _ in range(6)]

    assert refusals == [403] * 6
    assert (await login(db_client, password="wrong-one")).status_code == 401
    assert (await login(db_client, password="wrong-two")).status_code == 401


async def test_a_confirmed_account_signs_in_as_before(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await confirmed_account(db_client, db_session, settings, task_queue)

    response = await login(db_client)

    assert response.status_code == 200 and "access_token" in response.json()


# --- forgotten passwords -------------------------------------------------------------------------


async def test_forgot_answers_alike_for_a_known_and_an_unknown_address(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await confirmed_account(db_client, db_session, settings, task_queue)

    known = await post(db_client, "forgot-password", email=EMAIL)
    unknown = await post(db_client, "forgot-password", email="nobody@example.com")

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert known.status_code == 202 and known.json() == SIGNED_UP
    assert len(task_queue.token_emails) == 1  # only the known address gets mail


async def test_forgot_sends_a_reset_link_even_to_an_unconfirmed_account(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    await deliver(db_session, settings, task_queue)

    await post(db_client, "forgot-password", email=EMAIL)

    [message] = await deliver(db_session, settings, task_queue)
    assert "reset-password#token=" in message.body


async def test_a_reset_sets_the_password_ends_every_session_and_uses_the_link_up(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await confirmed_account(db_client, db_session, settings, task_queue)
    old = (await login(db_client)).json()
    other_device = (await login(db_client)).json()
    user = await user_row(db_session)
    stale_access = create_access_token(
        user.id,
        settings.secret_key.get_secret_value(),
        settings.access_token_expire_minutes,
        now=datetime.now(UTC) - timedelta(seconds=5),
    )
    await post(db_client, "forgot-password", email=EMAIL)
    [message] = await deliver(db_session, settings, task_queue)

    done = await post(
        db_client, "reset-password", token=token_in(message), new_password=NEW_PASSWORD
    )

    assert done.status_code == 204 and done.content == b""
    assert (await login(db_client, password=PASSWORD)).status_code == 401
    assert (await login(db_client, password=NEW_PASSWORD)).status_code == 200
    assert (await refresh(db_client, old["refresh_token"])).status_code == 401
    assert (await refresh(db_client, other_device["refresh_token"])).status_code == 401
    assert (
        await db_client.get("/api/v1/users/me", headers=bearer(stale_access))
    ).status_code == 401
    again = await post(
        db_client, "reset-password", token=token_in(message), new_password="yet-another-pass"
    )
    assert again.status_code == 400
    assert (await login(db_client, password="yet-another-pass")).status_code == 401


async def test_a_reset_confirms_the_address_and_stops_every_other_open_link(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await sign_up(db_client)
    [welcome] = await deliver(db_session, settings, task_queue)
    await post(db_client, "forgot-password", email=EMAIL)
    [first] = await deliver(db_session, settings, task_queue)
    await post(db_client, "forgot-password", email=EMAIL)
    [second] = await deliver(db_session, settings, task_queue)

    assert (
        await post(db_client, "reset-password", token=token_in(second), new_password=NEW_PASSWORD)
    ).status_code == 204

    assert (await user_row(db_session)).email_verified_at is not None
    assert (await login(db_client, password=NEW_PASSWORD)).status_code == 200
    assert (await post(db_client, "verify", token=token_in(welcome))).status_code == 400
    old_reset = await post(
        db_client, "reset-password", token=token_in(first), new_password="third-passphrase-1"
    )
    assert old_reset.status_code == 400  # replaced by the second request


async def test_a_bad_new_password_is_a_422_and_does_not_use_the_link_up(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await confirmed_account(db_client, db_session, settings, task_queue)
    await post(db_client, "forgot-password", email=EMAIL)
    [message] = await deliver(db_session, settings, task_queue)

    short = await post(db_client, "reset-password", token=token_in(message), new_password="short")

    assert short.status_code == 422
    ok = await post(db_client, "reset-password", token=token_in(message), new_password=NEW_PASSWORD)
    assert ok.status_code == 204


async def test_a_reset_link_of_a_deleted_account_is_just_invalid(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await confirmed_account(db_client, db_session, settings, task_queue)
    await post(db_client, "forgot-password", email=EMAIL)
    [message] = await deliver(db_session, settings, task_queue)
    await db_session.delete(await user_row(db_session))
    await db_session.flush()

    response = await post(
        db_client, "reset-password", token=token_in(message), new_password=NEW_PASSWORD
    )

    assert response.status_code == 400 and response.json()["code"] == "invalid_token"


async def test_a_failed_reset_ends_no_session(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
) -> None:
    await confirmed_account(db_client, db_session, settings, task_queue)
    tokens = (await login(db_client)).json()

    await post(
        db_client, "reset-password", token="0" * 32 + "." + "0" * 32, new_password=NEW_PASSWORD
    )

    assert (await refresh(db_client, tokens["refresh_token"])).status_code == 200
    revoked = await db_session.scalar(
        select(func.count()).select_from(RefreshToken).where(RefreshToken.revoked_at.is_not(None))
    )
    assert revoked == 1  # only the one the refresh itself rotated


# --- limits --------------------------------------------------------------------------------------


@pytest.mark.parametrize("known", [True, False], ids=["has an account", "no account"])
async def test_the_fourth_email_request_for_one_address_in_the_window_is_a_429(
    db_client: AsyncClient, task_queue: FakeTaskQueue, known: bool
) -> None:
    if known:
        await sign_up(db_client, OTHER)  # one of its three
    address = OTHER if known else "nobody@example.com"
    codes = [
        (await post(db_client, "forgot-password", email=address)).status_code
        for _ in range(3 if not known else 2)
    ]

    refused = await post(db_client, "forgot-password", email=address)

    assert codes == [202] * len(codes)
    assert refused.status_code == 429 and refused.json()["code"] == "rate_limited"
    assert "Retry-After" in refused.headers


async def test_the_limit_is_the_same_for_a_known_and_an_unknown_address(
    db_client: AsyncClient,
) -> None:
    await sign_up(db_client, OTHER)
    results = {}
    for address in (OTHER, "nobody@example.com"):
        sent = [
            (await post(db_client, "resend-verification", email=address)).status_code
            for _ in range(5)
        ]
        results[address] = sent

    assert results["nobody@example.com"] == [202, 202, 202, 429, 429]
    assert results[OTHER] == [202, 202, 429, 429, 429]  # sign-up counted as the first of three


async def test_sign_up_resend_and_forgot_share_one_count_per_address(
    db_client: AsyncClient,
) -> None:
    first = await sign_up(db_client, OTHER)
    second = await post(db_client, "resend-verification", email=OTHER)
    third = await post(db_client, "forgot-password", email=OTHER)
    fourth = await sign_up(db_client, OTHER)

    assert [r.status_code for r in (first, second, third, fourth)] == [202, 202, 202, 429]


async def test_another_address_is_not_affected_by_the_limit_on_this_one(
    db_client: AsyncClient,
) -> None:
    for _ in range(4):
        await post(db_client, "forgot-password", email=OTHER)

    assert (await post(db_client, "forgot-password", email="carol@example.com")).status_code == 202


async def test_the_address_is_not_kept_in_the_limit_store(
    db_client: AsyncClient, attempt_store: Any
) -> None:
    await post(db_client, "forgot-password", email=OTHER)

    keys = [key for key in attempt_store.counts if key.startswith("mail-to:")]
    assert len(keys) == 1 and OTHER not in keys[0] and "example" not in keys[0]


async def test_confirming_and_resetting_have_their_own_per_visitor_limit(
    db_client: AsyncClient,
) -> None:
    statuses = [(await post(db_client, "verify", token="x")).status_code for _ in range(11)]

    assert statuses[:10] == [400] * 10 and statuses[10] == 429


# --- nothing private leaks -----------------------------------------------------------------------


async def test_no_address_password_or_token_reaches_a_log_a_queue_or_an_error(
    db_client: AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    task_queue: FakeTaskQueue,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    secret_address = "canary.person@example.com"
    secret_password = "canary-password-123"
    responses = [await sign_up(db_client, secret_address, secret_password)]
    await sign_up(db_client, secret_address, secret_password)  # the taken path
    await post(db_client, "forgot-password", email=secret_address)
    await post(db_client, "forgot-password", email="canary.nobody@example.com")
    messages = await deliver(db_session, settings, task_queue)
    token = token_in(messages[0])
    responses.append(await post(db_client, "verify", token=token))
    responses.append(await post(db_client, "verify", token=token))  # a 400
    responses.append(await login(db_client, secret_address, "canary-wrong-password"))

    everything = caplog.text + "".join(r.text + str(r.headers) for r in responses)
    for private in (secret_address, "canary.nobody", secret_password, token, token.split(".")[1]):
        assert private not in everything
    assert all(isinstance(item, uuid.UUID) for item in task_queue.token_emails)
