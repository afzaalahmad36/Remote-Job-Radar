"""With email switched off (the default) nothing about sign-up changes, and the new endpoints say so
plainly without telling anything about any account."""

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import EmailToken, User
from tests.auth_helpers import EMAIL, PASSWORD, login, register
from tests.fakes import FakeTaskQueue
from tests.settings_helpers import settings_with

AUTH = "/api/v1/auth"


async def post(client: AsyncClient, path: str, **body: object) -> Response:
    return await client.post(f"{AUTH}/{path}", json=body)


def test_email_is_off_by_default_and_on_with_any_provider(settings: Settings) -> None:
    assert settings.email_provider == "none" and settings.email_enabled is False
    for provider in ("console", "smtp"):
        on = settings_with(
            email_provider=provider,
            email_from="noreply@jobs.example.com",
            public_app_url="https://jobs.example.com",
            smtp_host="smtp.example.com",
        )
        assert on.email_enabled is True


async def test_sign_up_is_the_old_201_and_the_account_is_confirmed_and_nothing_is_queued(
    db_client: AsyncClient, db_session: AsyncSession, task_queue: FakeTaskQueue
) -> None:
    response = await register(db_client)

    assert response.status_code == 201
    assert set(response.json()) == {"id", "email", "created_at"}
    user = await db_session.scalar(select(User).where(User.email == EMAIL))
    assert user is not None and user.email_verified_at is not None
    assert task_queue.token_emails == [] and task_queue.already_registered_emails == []
    assert await db_session.scalar(select(func.count()).select_from(EmailToken)) == 0
    assert (await login(db_client)).status_code == 200


async def test_a_taken_address_is_still_the_old_409(db_client: AsyncClient) -> None:
    await register(db_client)

    again = await register(db_client)

    assert again.status_code == 409


async def test_an_unconfirmed_account_may_sign_in_while_email_is_off(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    await register(db_client)
    user = await db_session.scalar(select(User).where(User.email == EMAIL))
    assert user is not None
    user.email_verified_at = None  # as an account made before the gate would be
    await db_session.flush()

    assert (await login(db_client)).status_code == 200


async def test_forgot_password_says_email_is_not_set_up_for_any_address(
    db_client: AsyncClient, task_queue: FakeTaskQueue
) -> None:
    await register(db_client)

    known = await post(db_client, "forgot-password", email=EMAIL)
    unknown = await post(db_client, "forgot-password", email="nobody@example.com")

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert known.status_code == 503 and known.json()["code"] == "email_unavailable"
    assert task_queue.token_emails == []


async def test_resend_is_a_202_that_sends_nothing(
    db_client: AsyncClient, task_queue: FakeTaskQueue
) -> None:
    response = await post(db_client, "resend-verification", email=EMAIL)

    assert response.status_code == 202 and response.json() == {"status": "check_your_email"}
    assert task_queue.token_emails == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("verify", {"token": "0" * 32 + "." + "0" * 32}),
        ("reset-password", {"token": "0" * 32 + "." + "0" * 32, "new_password": "long-enough-pw"}),
    ],
)
async def test_no_token_can_exist_so_redeeming_one_is_a_400(
    db_client: AsyncClient, path: str, body: dict[str, str]
) -> None:
    response = await post(db_client, path, **body)

    assert response.status_code == 400 and response.json()["code"] == "invalid_token"


async def test_the_new_endpoints_refuse_unknown_fields_and_bad_shapes(
    db_client: AsyncClient,
) -> None:
    extra = await post(db_client, "verify", token="x", admin=True)
    no_body = await db_client.post(f"{AUTH}/forgot-password", json={})
    huge = await post(db_client, "verify", token="x" * 500)
    short = await post(db_client, "reset-password", token="x", new_password="short")

    assert [r.status_code for r in (extra, no_body, huge, short)] == [422] * 4


async def test_the_password_is_checked_before_the_unknown_link(db_client: AsyncClient) -> None:
    """Whatever a stranger sends, a body that is not valid is a 422, and a valid-shaped one with
    a wrong token is a 400: nothing in between depends on an account."""
    response = await post(
        db_client, "reset-password", token="0" * 32 + "." + "0" * 32, new_password=PASSWORD
    )

    assert response.status_code == 400
