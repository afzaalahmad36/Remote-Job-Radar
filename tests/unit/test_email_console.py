"""The development mailer: it writes the whole email to the log so a link can be clicked."""

import logging

import pytest

from app.email.base import EmailMessage, Purpose
from app.email.console import ConsoleMailer


async def test_the_console_mailer_writes_the_whole_email_to_the_log_and_says_it_was_not_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    message = EmailMessage(
        to="ann@example.com",
        subject="Reset your password",
        body="Open https://localhost:3000/reset-password#token=DEV-LINK-1\n",
        purpose=Purpose.RESET_PASSWORD,
    )

    with caplog.at_level(logging.INFO):
        await ConsoleMailer().send(message)

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "not sent" in logged  # nobody should think a real email went out
    assert "ann@example.com" in logged and "Reset your password" in logged
    assert "reset-password#token=DEV-LINK-1" in logged  # the point of it: a link to click
