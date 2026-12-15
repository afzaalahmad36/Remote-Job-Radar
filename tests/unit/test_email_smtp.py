"""The SMTP adapter, against a real SMTP conversation on a loopback port (tests/smtp_server.py)."""

import asyncio
import email
import logging
from collections.abc import AsyncIterator
from email import policy
from typing import Any

import pytest

from app.email.base import EmailError, EmailMessage, FailureKind, Purpose
from app.email.smtp import SmtpMailer
from tests.fakes import UNREACHABLE_REDIS_URL  # noqa: F401  (the port nothing listens on)
from tests.network_guard import UNREACHABLE_PORT
from tests.smtp_server import FakeSmtpServer

TO = "ann.recipient@example.com"
SENDER = "Remote Job Radar <noreply@jobs.example.com>"


def message(body: str = "Open https://jobs.example.com/verify#token=T1\n") -> EmailMessage:
    return EmailMessage(
        to=TO, subject="Confirm your email", body=body, purpose=Purpose.VERIFY_EMAIL
    )


def mailer(port: int, **overrides: Any) -> SmtpMailer:
    settings: dict[str, Any] = {
        "host": "127.0.0.1",
        "port": port,
        "sender": SENDER,
        "tls": "none",  # a server on this machine, as the settings allow outside production
        "timeout_seconds": 2.0,
    }
    return SmtpMailer(**(settings | overrides))


@pytest.fixture
async def server() -> AsyncIterator[FakeSmtpServer]:
    running = await FakeSmtpServer().start()
    yield running
    await running.stop()


async def failure_of(mail: SmtpMailer) -> FailureKind:
    with pytest.raises(EmailError) as error:
        await mail.send(message())
    return error.value.kind


# --- what is sent ---------------------------------------------------------------------


async def test_a_message_arrives_with_the_right_envelope_headers_and_body(
    server: FakeSmtpServer,
) -> None:
    await mailer(server.port).send(message())

    [received] = server.messages
    parsed = email.message_from_string(received.data, policy=policy.default)
    assert received.mail_from == "noreply@jobs.example.com"  # the bare address, not the name
    assert received.rcpt_to == [TO]
    assert parsed["From"] == SENDER and parsed["To"] == TO
    assert parsed["Subject"] == "Confirm your email"
    assert parsed["Message-ID"].endswith("@jobs.example.com>")  # our own domain, not a hostname
    assert parsed["Date"]
    assert "https://jobs.example.com/verify#token=T1" in parsed.get_content()
    assert parsed.get_content_type() == "text/plain" and not parsed.is_multipart()


async def test_text_that_is_not_ascii_survives(server: FakeSmtpServer) -> None:
    await mailer(server.port).send(message("Grüße, 100 € – ünïcode ✓\n"))

    data = server.messages[0].data
    parsed = email.message_from_string(data, policy=policy.default)
    assert parsed.get_content().strip() == "Grüße, 100 € – ünïcode ✓"
    assert data.isascii()  # on the wire it is 7-bit: an old relay cannot damage it
    assert parsed["Content-Transfer-Encoding"] in ("quoted-printable", "base64")


async def test_a_plain_ascii_body_is_sent_as_it_is_not_encoded(server: FakeSmtpServer) -> None:
    await mailer(server.port).send(message("Open https://jobs.example.com/verify#token=T1\n"))

    data = server.messages[0].data
    assert "Content-Transfer-Encoding: 7bit" in data
    assert "https://jobs.example.com/verify#token=T1" in data  # readable, no =3D escapes


async def test_five_messages_at_once_all_arrive(server: FakeSmtpServer) -> None:
    mail = mailer(server.port)

    await asyncio.gather(*(mail.send(message(f"Message {n}\n")) for n in range(5)))

    assert len(server.messages) == 5


async def test_the_login_is_sent_when_there_is_one() -> None:
    running = await FakeSmtpServer(login=("mailer", "s3cret-pass")).start()
    try:
        await mailer(running.port, username="mailer", password="s3cret-pass").send(message())
    finally:
        await running.stop()

    assert running.logins == [("mailer", "s3cret-pass")] and len(running.messages) == 1


# --- what goes wrong, as kinds -----------------------------------------------------------------


async def test_a_login_the_server_refuses_is_a_configuration_failure() -> None:
    running = await FakeSmtpServer(login=("mailer", "right")).start()
    try:
        kind = await failure_of(mailer(running.port, username="mailer", password="wrong"))
    finally:
        await running.stop()

    assert kind is FailureKind.CONFIG and running.messages == []


async def test_a_login_when_the_server_offers_none_is_a_configuration_failure(
    server: FakeSmtpServer,
) -> None:
    assert (
        await failure_of(mailer(server.port, username="mailer", password="x")) is FailureKind.CONFIG
    )


async def test_starttls_when_the_server_does_not_offer_it_is_a_configuration_failure(
    server: FakeSmtpServer,
) -> None:
    """A downgrade must fail, not fall back to clear text."""
    assert await failure_of(mailer(server.port, tls="starttls")) is FailureKind.CONFIG
    assert server.messages == []


async def test_implicit_tls_against_a_plain_server_is_a_configuration_failure(
    server: FakeSmtpServer,
) -> None:
    assert await failure_of(mailer(server.port, tls="tls")) is FailureKind.CONFIG


@pytest.mark.parametrize(
    ("rcpt_code", "kind"),
    [
        ("550 5.1.1 no such mailbox", FailureKind.REJECTED),
        ("553 5.1.3 bad address", FailureKind.REJECTED),
        ("451 4.3.0 try again later", FailureKind.TRANSIENT),
        ("452 4.2.2 mailbox full", FailureKind.TRANSIENT),
    ],
)
async def test_a_refused_recipient_is_rejected_for_good_or_to_be_tried_again(
    rcpt_code: str, kind: FailureKind
) -> None:
    running = await FakeSmtpServer(rcpt_code=rcpt_code).start()
    try:
        assert await failure_of(mailer(running.port)) is kind
    finally:
        await running.stop()


@pytest.mark.parametrize(
    ("data_code", "kind"),
    [
        ("554 5.6.0 message refused", FailureKind.REJECTED),
        ("451 4.3.0 busy", FailureKind.TRANSIENT),
    ],
)
async def test_a_refused_message_body_is_classified_by_its_code(
    data_code: str, kind: FailureKind
) -> None:
    running = await FakeSmtpServer(data_code=data_code).start()
    try:
        assert await failure_of(mailer(running.port)) is kind
    finally:
        await running.stop()


async def test_a_server_that_says_it_is_busy_at_the_door_is_transient() -> None:
    running = await FakeSmtpServer(greeting="421 4.3.2 shutting down").start()
    try:
        assert await failure_of(mailer(running.port)) is FailureKind.TRANSIENT
    finally:
        await running.stop()


async def test_nothing_listening_is_transient_and_quick() -> None:
    started = asyncio.get_running_loop().time()

    kind = await failure_of(mailer(UNREACHABLE_PORT))

    assert kind is FailureKind.TRANSIENT
    assert asyncio.get_running_loop().time() - started < 3


async def test_a_server_that_does_not_answer_in_time_is_transient() -> None:
    running = await FakeSmtpServer(greeting_delay=2.0).start()
    try:
        started = asyncio.get_running_loop().time()
        kind = await failure_of(mailer(running.port, timeout_seconds=0.3))
        took = asyncio.get_running_loop().time() - started  # before the server is stopped
    finally:
        await running.stop()

    assert kind is FailureKind.TRANSIENT
    assert took < 1.5  # the server waits 2 s; our own deadline was 0.3 s


async def test_an_address_with_a_line_break_in_the_senders_setting_is_a_configuration_failure(
    server: FakeSmtpServer,
) -> None:
    """The settings refuse it too; this is the second layer, in the MIME policy itself."""
    kind = await failure_of(mailer(server.port, sender="noreply@jobs.example.com\r\nBcc: eve@x.io"))

    assert kind is FailureKind.CONFIG and server.messages == []


# --- what is never written down ----------------------------------------------------------------


async def test_a_failure_is_logged_without_the_address_the_servers_words_or_the_body(
    caplog: pytest.LogCaptureFixture,
) -> None:
    running = await FakeSmtpServer(
        rcpt_code=f"550 5.1.1 <{TO}> user unknown (SECRET-SERVER-TEXT)"
    ).start()
    secret_body = "link https://jobs.example.com/reset-password#token=CANARY-TOKEN-91\n"
    try:
        with caplog.at_level(logging.DEBUG), pytest.raises(EmailError) as error:
            await mailer(running.port).send(message(secret_body))
    finally:
        await running.stop()

    logged = "\n".join(r.getMessage() + (r.exc_text or "") for r in caplog.records)
    assert "kind=rejected" in logged  # something was written, so the check below means something
    for secret in (TO, "ann.recipient", "SECRET-SERVER-TEXT", "CANARY-TOKEN-91", "5.1.1"):
        assert secret not in logged, secret
        assert secret not in str(error.value) and secret not in repr(error.value)
    assert error.value.__cause__ is None and error.value.__suppress_context__


async def test_the_password_is_not_in_the_mailers_repr_or_in_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    running = await FakeSmtpServer(login=("mailer", "right")).start()
    try:
        with caplog.at_level(logging.DEBUG), pytest.raises(EmailError):
            await mailer(running.port, username="mailer", password="WRONG-PASS-7").send(message())
    finally:
        await running.stop()

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "WRONG-PASS-7" not in logged and "mailer" not in logged.replace("kind=config", "")
