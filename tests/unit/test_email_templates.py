"""The text of the emails: fixed wording, one link, the token only in the fragment."""

import pytest

from app.email import templates
from app.email.base import Purpose
from app.email.templates import (
    RESET_VALID_HOURS,
    VERIFY_VALID_HOURS,
    already_registered_email,
    check_email,
    link,
    password_reset_email,
    verification_email,
)

BASE = "https://jobs.example.com"
TOKEN = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b.AbCdEf0123456789"
TO = "ann@example.com"


def test_a_link_puts_the_token_in_the_fragment_which_a_server_never_sees() -> None:
    assert link(BASE, "/verify", TOKEN) == f"{BASE}/verify#token={TOKEN}"
    assert "?" not in link(BASE, "/verify", TOKEN)  # a query string would reach logs and referers


def test_a_link_without_a_token_is_a_plain_address() -> None:
    assert link(BASE, "/login") == f"{BASE}/login"


@pytest.mark.parametrize("base", [BASE, BASE + "/"])
def test_a_trailing_slash_on_the_base_address_is_harmless(base: str) -> None:
    assert link(base, "/verify", "t") == f"{BASE}/verify#token=t"


def test_the_verification_email_has_one_link_and_says_how_long_it_works() -> None:
    message = verification_email(TO, BASE, TOKEN)

    assert message.purpose is Purpose.VERIFY_EMAIL and message.to == TO
    assert message.body.count(BASE) == 1
    assert f"{BASE}/verify#token={TOKEN}" in message.body
    assert f"{VERIFY_VALID_HOURS} hours and only once" in message.body
    assert "ignore this email" in message.body


def test_the_reset_email_says_it_signs_out_everywhere_and_that_ignoring_it_changes_nothing() -> (
    None
):
    message = password_reset_email(TO, BASE, TOKEN)

    assert message.purpose is Purpose.RESET_PASSWORD
    assert f"{BASE}/reset-password#token={TOKEN}" in message.body
    assert f"{RESET_VALID_HOURS} hour and only once" in message.body
    assert "signs you out everywhere" in message.body
    assert "Your password stays as it is" in message.body


def test_the_already_registered_email_carries_no_token() -> None:
    message = already_registered_email(TO, BASE)

    assert message.purpose is Purpose.ALREADY_REGISTERED
    assert "token" not in message.body and "#" not in message.body
    assert f"{BASE}/login" in message.body and f"{BASE}/forgot-password" in message.body


@pytest.mark.parametrize(
    "message",
    [
        verification_email(TO, BASE, TOKEN),
        password_reset_email(TO, BASE, TOKEN),
        already_registered_email(TO, BASE),
        check_email(TO),
    ],
)
def test_nothing_the_user_typed_or_a_secret_is_in_a_subject_and_the_address_is_not_in_the_body(
    message: object,
) -> None:
    assert TOKEN not in message.subject  # type: ignore[attr-defined]
    assert TO not in message.subject and TO not in message.body  # type: ignore[attr-defined]


def test_the_test_email_has_nothing_to_click() -> None:
    message = check_email(TO)

    assert message.purpose is Purpose.TEST
    assert "http" not in message.body


def test_the_numbers_in_the_text_are_the_numbers_the_tokens_use() -> None:
    """The token code imports these two names: what an email says is what is true."""
    assert (VERIFY_VALID_HOURS, RESET_VALID_HOURS) == (24, 1)
    assert templates.VERIFY_VALID_HOURS is VERIFY_VALID_HOURS
