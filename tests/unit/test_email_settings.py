"""EMAIL_* settings: what is accepted, what production refuses, and which mailer they give."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.email.console import ConsoleMailer
from app.email.factory import build_mailer
from app.email.smtp import SmtpMailer
from tests.settings_helpers import settings_with

SMTP: dict[str, Any] = {
    "email_provider": "smtp",
    "email_from": "Remote Job Radar <noreply@jobs.example.com>",
    "public_app_url": "https://jobs.example.com",
    "smtp_host": "smtp.example.com",
}
PRODUCTION: dict[str, Any] = {
    "env": "production",
    "secret_key": "x" * 40,
    "database_url": "postgresql+asyncpg://u:a-long-random-one@db:5432/x",
    "redis_url": "redis://:a-long-random-one@redis:6379/0",
    "registration_enabled": False,
}


def refused(**overrides: Any) -> str:
    with pytest.raises(ValidationError) as error:
        settings_with(**overrides)
    return str(error.value)


def test_email_is_off_by_default_and_a_blank_provider_means_off() -> None:
    assert settings_with().email_provider == "none"
    assert settings_with(email_provider="").email_provider == "none"
    assert build_mailer(settings_with()) is None


def test_nothing_else_is_checked_while_email_is_off() -> None:
    """A half-filled .env must not stop an app that sends no email."""
    settings = settings_with(email_from="garbage", public_app_url="not a url", smtp_port=25)

    assert build_mailer(settings) is None


def test_a_complete_smtp_setup_gives_an_smtp_mailer() -> None:
    mailer = build_mailer(settings_with(**SMTP, smtp_username="u", smtp_password="p"))

    assert isinstance(mailer, SmtpMailer) and mailer.name == "smtp"


def test_the_console_mailer_needs_a_from_address_and_a_public_url_too() -> None:
    assert isinstance(
        build_mailer(
            settings_with(
                email_provider="console",
                email_from="noreply@jobs.example.com",
                public_app_url="http://localhost:3000",
            )
        ),
        ConsoleMailer,
    )
    assert "EMAIL_FROM" in refused(email_provider="console", public_app_url="http://localhost:3000")


@pytest.mark.parametrize(
    "email_from",
    [
        "",
        "not an address",
        "Name <>",
        "ann@example.com, bob@example.com",
        "Remote <noreply@jobs.example.com>\r\nBcc: eve@example.com",
        "noreply@jobs.example.com\nBcc: eve@example.com",
    ],
)
def test_the_from_address_must_be_one_address_with_no_line_break(email_from: str) -> None:
    assert "EMAIL_FROM" in refused(**{**SMTP, "email_from": email_from})


@pytest.mark.parametrize(
    "email_from", ["noreply@jobs.example.com", "Jobs <noreply@jobs.example.com>"]
)
def test_a_bare_address_or_a_name_and_an_address_is_accepted(email_from: str) -> None:
    assert settings_with(**{**SMTP, "email_from": email_from}).email_from == email_from


@pytest.mark.parametrize(
    "url",
    [
        "",
        "jobs.example.com",  # no scheme
        "ftp://jobs.example.com",
        "https://",
        "https://jobs.example.com/app",  # a path: links are built by adding one
        "https://jobs.example.com?x=1",
        "https://jobs.example.com/#frag",
        "https://user:pw@jobs.example.com",  # credentials in a link in an email
        "https://jobs.example.com:notaport",
        "http://jobs.example.com",  # http is for this machine only
    ],
)
def test_the_public_address_must_be_an_origin(url: str) -> None:
    assert "PUBLIC_APP_URL" in refused(**{**SMTP, "public_app_url": url})


@pytest.mark.parametrize(
    "url", ["https://jobs.example.com", "https://jobs.example.com/", "http://localhost:3000"]
)
def test_an_https_origin_or_this_machine_over_http_is_accepted(url: str) -> None:
    assert settings_with(**{**SMTP, "public_app_url": url}).public_app_url == url


def test_smtp_needs_a_host() -> None:
    assert "SMTP_HOST" in refused(**{**SMTP, "smtp_host": "  "})


@pytest.mark.parametrize(("user", "password"), [("u", ""), ("", "p")])
def test_the_smtp_login_is_both_parts_or_neither(user: str, password: str) -> None:
    assert "go together" in refused(**{**SMTP, "smtp_username": user, "smtp_password": password})


def test_the_port_and_timeout_have_limits() -> None:
    for bad in (
        {"smtp_port": 0},
        {"smtp_port": 70000},
        {"smtp_timeout_seconds": 0},
        {"smtp_timeout_seconds": 60},
    ):
        with pytest.raises(ValidationError):
            settings_with(**SMTP, **bad)
    with pytest.raises(ValidationError):
        settings_with(email_daily_cap=0)


def test_the_smtp_password_is_hidden_when_the_settings_are_printed() -> None:
    settings = settings_with(**SMTP, smtp_username="u", smtp_password="HUNTER2-SECRET")

    assert "HUNTER2-SECRET" not in repr(settings) and "HUNTER2-SECRET" not in str(settings)


def test_production_accepts_a_proper_smtp_setup() -> None:
    settings = Settings(
        _env_file=None, **(PRODUCTION | SMTP | {"smtp_username": "u", "smtp_password": "p"})
    )  # type: ignore[arg-type]

    assert settings.email_provider == "smtp" and settings.smtp_tls == "starttls"


@pytest.mark.parametrize(
    ("extra", "words"),
    [
        ({"email_provider": "console"}, "console is not allowed in production"),
        ({"smtp_tls": "none"}, "not in production"),  # clear text passwords and mail
        ({"public_app_url": "http://jobs.example.com"}, "https"),
    ],
)
def test_production_refuses_what_would_leak_or_send_in_clear_text(
    extra: dict[str, Any], words: str
) -> None:
    with pytest.raises(ValidationError, match=words):
        Settings(_env_file=None, **(PRODUCTION | SMTP | extra))  # type: ignore[arg-type]


def test_the_default_daily_cap_is_200_and_smtp_defaults_are_the_usual_ones() -> None:
    settings = settings_with()

    assert (settings.email_daily_cap, settings.smtp_port, settings.smtp_tls) == (
        200,
        587,
        "starttls",
    )
