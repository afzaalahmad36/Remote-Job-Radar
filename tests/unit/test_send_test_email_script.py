"""scripts/send_test_email.py: asks first, never prints a secret, and says what a failure means."""

import re

import pytest

from app.email.base import EmailError, FailureKind, Purpose
from scripts.send_test_email import WHAT_TO_DO, main
from tests.fakes import FakeMailer
from tests.settings_helpers import settings_with

SMTP = {
    "email_provider": "smtp",
    "email_from": "Remote Job Radar <noreply@jobs.example.com>",
    "public_app_url": "https://jobs.example.com",
    "smtp_host": "smtp.example.com",
    "smtp_username": "mailer",
    "smtp_password": "HUNTER2-SECRET",
}
TO = "you@example.com"


def run(argv: list[str], mailer: FakeMailer | None = None, answer: str = "y", **settings: object):  # type: ignore[no-untyped-def]
    mailer = mailer or FakeMailer()
    code = main(
        argv, settings=settings_with(**(SMTP | settings)), mailer=mailer, ask=lambda _: answer
    )
    return code, mailer


def test_with_email_off_it_sends_nothing_and_says_how_to_turn_it_on(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, mailer = run([TO], email_provider="none")

    assert code == 2 and mailer.attempts == 0
    assert "EMAIL_PROVIDER is none" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["not-an-address", "a@b.co, c@d.co", "a@b.co\nBcc: e@f.gh"])
def test_a_bad_address_is_refused_before_anything_is_asked_or_sent(bad: str) -> None:
    code, mailer = run([bad])

    assert code == 2 and mailer.attempts == 0


def test_it_shows_where_it_will_send_asks_and_sends_one_fixed_email_with_no_link(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, mailer = run([TO])

    out = capsys.readouterr().out
    assert code == 0
    assert re.search(r"Server:\s+smtp\.example\.com:587", out) and TO in out
    assert "noreply@jobs.example.com" in out
    [sent] = mailer.sent
    assert sent.to == TO and sent.purpose is Purpose.TEST and "http" not in sent.body


def test_it_never_prints_the_password_or_the_login_name(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run([TO])
    run([TO], mailer=_failing(FailureKind.CONFIG))

    out = capsys.readouterr().out
    assert "HUNTER2-SECRET" not in out and "mailer" not in out.replace("smtp.example.com", "")
    assert "Login:     yes" in out  # it says there is a login, not which


@pytest.mark.parametrize("answer", ["", "n", "no", "maybe"])
def test_anything_but_yes_sends_nothing(answer: str) -> None:
    code, mailer = run([TO], answer=answer)

    assert code == 3 and mailer.attempts == 0


def test_yes_on_the_command_line_skips_the_question() -> None:
    mailer = FakeMailer()

    code = main([TO, "--yes"], settings=settings_with(**SMTP), mailer=mailer, ask=_never_asked)

    assert code == 0 and len(mailer.sent) == 1


def _never_asked(_: str) -> str:
    raise AssertionError("it must not ask with --yes")


def _failing(kind: FailureKind) -> FakeMailer:
    mailer = FakeMailer()
    mailer.fail_with = EmailError(kind)
    return mailer


@pytest.mark.parametrize("kind", list(FailureKind))
def test_a_failure_says_its_kind_and_what_to_check_and_exits_1(
    kind: FailureKind, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = run([TO], mailer=_failing(kind))

    out = capsys.readouterr().out
    assert code == 1 and f"Failed ({kind.value})" in out and WHAT_TO_DO[kind] in out


def test_every_failure_kind_has_advice() -> None:
    assert set(WHAT_TO_DO) == set(FailureKind)
