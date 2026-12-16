"""The worker's side: from a queued id to one email in a mailbox, with nothing leaking."""

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email_token_codec import token_key
from app.email.base import EmailError, EmailMessage, FailureKind, Purpose
from app.models import EmailToken, EmailTokenPurpose, User
from app.services import email_token_service as tokens
from app.services.account_mail_service import (
    MailOutcome,
    send_already_registered_email,
    send_token_email,
)
from tests.fakes import FakeDailyCounter, FakeMailer
from tests.settings_helpers import settings_with

SETTINGS = settings_with(
    email_provider="console",
    email_from="noreply@jobs.example.com",
    public_app_url="https://jobs.example.com",
    secret_key="a-test-secret-that-is-long-enough-1234567890",
    email_daily_cap=2,
)
KEY = token_key(SETTINGS.secret_key.get_secret_value())
ADDRESS = "canary.reader@example.com"
VERIFY, RESET = EmailTokenPurpose.VERIFY, EmailTokenPurpose.RESET


@pytest.fixture
async def user(db_session: AsyncSession) -> User:
    user = User(email=ADDRESS, hashed_password="x")
    db_session.add(user)
    await db_session.commit()  # the worker ends its transaction: what it reads must be committed
    return user


async def issued(
    session: AsyncSession, user_id: uuid.UUID, purpose: EmailTokenPurpose
) -> uuid.UUID:
    token_id = await tokens.issue(session, user_id, purpose)
    await session.commit()
    return token_id


def link_token(message: EmailMessage) -> str:
    found = re.search(r"#token=([0-9a-f.]+)", message.body)
    assert found
    return found.group(1)


async def test_a_confirmation_email_goes_to_the_address_with_a_link_that_redeems(
    db_session: AsyncSession, user: User
) -> None:
    user_id = user.id
    token_id = await issued(db_session, user_id, VERIFY)
    mailer = FakeMailer()

    outcome = await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)

    [message] = mailer.sent
    assert outcome is MailOutcome.SENT
    assert message.to == ADDRESS and message.purpose is Purpose.VERIFY_EMAIL
    assert "https://jobs.example.com/verify#token=" in message.body
    assert await tokens.redeem(db_session, KEY, link_token(message), VERIFY) == user_id


async def test_a_reset_email_has_a_reset_link_that_redeems_only_as_a_reset(
    db_session: AsyncSession, user: User
) -> None:
    user_id = user.id
    token_id = await issued(db_session, user_id, RESET)
    mailer = FakeMailer()

    await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)

    [message] = mailer.sent
    assert message.purpose is Purpose.RESET_PASSWORD
    assert "https://jobs.example.com/reset-password#token=" in message.body
    from app.core.exceptions import InvalidTokenError

    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, link_token(message), VERIFY)
    assert await tokens.redeem(db_session, KEY, link_token(message), RESET) == user_id


async def test_a_link_that_was_used_replaced_or_expired_is_not_sent(
    db_session: AsyncSession, user: User
) -> None:
    user_id = user.id
    used = await issued(db_session, user_id, VERIFY)
    await tokens.redeem(db_session, KEY, await _raw(db_session, used), VERIFY)
    replaced = await issued(db_session, user_id, RESET)
    await issued(db_session, user_id, RESET)  # a newer request voids `replaced`
    expired = EmailToken(
        user_id=user_id, purpose=VERIFY, expires_at=datetime.now(UTC) - timedelta(minutes=1)
    )
    db_session.add(expired)
    await db_session.commit()
    expired_id = expired.id
    mailer = FakeMailer()

    outcomes = [
        await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)
        for token_id in (used, replaced, expired_id)
    ]

    assert outcomes == [MailOutcome.STALE] * 3 and mailer.sent == []


async def _raw(session: AsyncSession, token_id: uuid.UUID) -> str:
    row = await session.get(EmailToken, token_id)
    assert row is not None
    return tokens.build_token(KEY, row)


async def test_an_unknown_token_or_a_deleted_user_sends_nothing(
    db_session: AsyncSession, user: User
) -> None:
    token_id = await issued(db_session, user.id, VERIFY)
    await db_session.delete(user)
    await db_session.commit()
    mailer = FakeMailer()

    gone = await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)
    never = await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), uuid.uuid4())
    nobody = await send_already_registered_email(
        db_session, SETTINGS, mailer, FakeDailyCounter(), user.id
    )

    assert [gone, never, nobody] == [MailOutcome.NOT_FOUND] * 3 and mailer.sent == []


async def test_with_email_off_nothing_is_sent_and_nothing_is_read(db_session: AsyncSession) -> None:
    outcome = await send_token_email(db_session, SETTINGS, None, FakeDailyCounter(), uuid.uuid4())
    notice = await send_already_registered_email(
        db_session, SETTINGS, None, FakeDailyCounter(), uuid.uuid4()
    )

    assert (outcome, notice) == (MailOutcome.DISABLED, MailOutcome.DISABLED)


async def test_the_daily_cap_drops_the_email_without_an_error(
    db_session: AsyncSession, user: User
) -> None:
    user_id = user.id
    mailer, counter = FakeMailer(), FakeDailyCounter()  # the cap in SETTINGS is 2
    token_id = await issued(db_session, user_id, RESET)

    outcomes = [await send_token_email(db_session, SETTINGS, mailer, counter, token_id)]
    for _ in range(2):
        outcomes.append(
            await send_already_registered_email(db_session, SETTINGS, mailer, counter, user_id)
        )

    assert outcomes == [MailOutcome.SENT, MailOutcome.SENT, MailOutcome.OVER_CAP]
    assert len(mailer.sent) == 2


async def test_a_failed_send_is_raised_with_its_kind_for_the_task_to_decide(
    db_session: AsyncSession, user: User, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    token_id = await tokens.issue(db_session, user.id, VERIFY)
    mailer = FakeMailer()
    mailer.fail_with = EmailError(FailureKind.TRANSIENT)

    with pytest.raises(EmailError) as raised:
        await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)

    assert raised.value.kind is FailureKind.TRANSIENT
    assert ADDRESS not in caplog.text


async def test_no_transaction_is_open_while_the_message_is_being_sent(
    db_session: AsyncSession, user: User
) -> None:
    """An SMTP conversation can take seconds; the connection must be free meanwhile."""
    open_during_send: list[bool] = []

    class WatchingMailer(FakeMailer):
        async def send(self, message: EmailMessage) -> None:
            open_during_send.append(db_session.in_transaction())
            await super().send(message)

    mailer = WatchingMailer()
    user_id = user.id
    token_id = await issued(db_session, user_id, VERIFY)
    await db_session.commit()

    await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)
    await send_already_registered_email(db_session, SETTINGS, mailer, FakeDailyCounter(), user_id)

    assert open_during_send == [False, False]


async def test_the_already_registered_notice_has_no_token_and_points_to_sign_in_and_reset(
    db_session: AsyncSession, user: User
) -> None:
    mailer = FakeMailer()

    await send_already_registered_email(db_session, SETTINGS, mailer, FakeDailyCounter(), user.id)

    [message] = mailer.sent
    assert message.to == ADDRESS and message.purpose is Purpose.ALREADY_REGISTERED
    assert "#token" not in message.body
    assert "https://jobs.example.com/login" in message.body
    assert "https://jobs.example.com/forgot-password" in message.body
    assert await db_session.scalar(select(EmailToken)) is None


async def test_neither_the_address_nor_the_link_is_logged(
    db_session: AsyncSession, user: User, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    user_id = user.id
    mailer, counter = FakeMailer(), FakeDailyCounter()
    token_id = await issued(db_session, user_id, RESET)

    await send_token_email(db_session, SETTINGS, mailer, counter, token_id)
    await send_already_registered_email(db_session, SETTINGS, mailer, counter, user_id)

    raw = link_token(mailer.sent[0])
    assert ADDRESS not in caplog.text and raw not in caplog.text
    assert raw.split(".")[1] not in caplog.text


async def test_the_link_survives_a_real_smtp_conversation_and_still_redeems(
    db_session: AsyncSession, user: User
) -> None:
    """The whole chain on the wire: stored row, template, SMTP, the bytes a mail client receives."""
    import email
    from email import policy

    from app.email.smtp import SmtpMailer
    from tests.smtp_server import FakeSmtpServer

    user_id = user.id
    token_id = await issued(db_session, user_id, RESET)
    server = await FakeSmtpServer().start()
    try:
        mailer = SmtpMailer(
            host="127.0.0.1",
            port=server.port,
            sender="noreply@jobs.example.com",
            username="",
            password="",
            tls="none",
            timeout_seconds=2.0,
        )
        await send_token_email(db_session, SETTINGS, mailer, FakeDailyCounter(), token_id)
    finally:
        await server.stop()

    [received] = server.messages
    assert received.data.isascii() and received.rcpt_to == [ADDRESS]
    body = email.message_from_string(received.data, policy=policy.default).get_content()
    found = re.search(r"https://jobs\.example\.com/reset-password#token=([0-9a-f.]+)", body)
    assert found, "the link was damaged on the wire"
    assert await tokens.redeem(db_session, KEY, found.group(1), RESET) == user_id
