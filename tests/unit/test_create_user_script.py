"""The guards of `scripts/create_user.py`: no database, no network."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from scripts import create_user
from scripts.db_guard import ScriptError

LOCAL = "postgresql+asyncpg://u:p@localhost:5434/jobradar"
REMOTE = "postgresql+asyncpg://u:p@db:5432/jobradar"


def settings(url: str = LOCAL, env: str = "development") -> Settings:
    values = {
        "env": env,
        "database_url": url,
        "redis_url": "redis://redis:6379/0",
        "secret_key": "x" * 32,
        "registration_enabled": "false",
    }
    try:
        return Settings(_env_file=None, **values)  # type: ignore[arg-type]
    except ValidationError as error:  # a production example password would be refused here
        raise AssertionError("test settings are invalid") from error


def test_an_email_is_cleaned_like_the_signup_request_does() -> None:
    assert create_user.clean_email("  Ann@Example.COM ") == "ann@example.com"


@pytest.mark.parametrize("raw", ["", "not-an-email", "a@b", "x" * 300 + "@example.com"])
def test_a_bad_email_is_refused_without_repeating_it(raw: str) -> None:
    with pytest.raises(ScriptError) as error:
        create_user.clean_email(raw)

    assert raw not in str(error.value) or raw == ""


def test_development_may_only_write_to_this_machine() -> None:
    assert create_user.check_target(settings(), allow_production=False).endswith("/jobradar")
    with pytest.raises(ScriptError, match="this machine"):
        create_user.check_target(settings(REMOTE), allow_production=False)


def test_production_is_refused_unless_it_is_allowed_on_purpose() -> None:
    live = settings(env="production", url=REMOTE.replace(":p@", ":a-real-password@"))

    with pytest.raises(ScriptError, match="--allow-production"):
        create_user.check_target(live, allow_production=False)

    # allowed: the database may then be on another host (the server's own container network)
    assert create_user.check_target(live, allow_production=True) == "db:5432/jobradar"


def test_the_flag_does_not_lift_the_database_name_check() -> None:
    live = settings(env="production", url=REMOTE.replace("/jobradar", "/jobradar_test"))

    with pytest.raises(ScriptError, match="named 'jobradar'"):
        create_user.check_target(live, allow_production=True)


@pytest.mark.parametrize(
    ("typed", "expected"), [("a@example.com", True), (" A@Example.com ", True)]
)
def test_a_deletion_needs_the_email_typed_back(typed: str, expected: bool) -> None:
    assert create_user.confirmed("a@example.com", ask=lambda _prompt: typed) is expected


@pytest.mark.parametrize("typed", ["", "y", "yes", "b@example.com"])
def test_anything_else_deletes_nothing(typed: str) -> None:
    assert create_user.confirmed("a@example.com", ask=lambda _prompt: typed) is False


def test_without_a_terminal_nothing_is_deleted() -> None:
    def no_terminal(_prompt: str) -> str:
        raise EOFError

    assert create_user.confirmed("a@example.com", ask=no_terminal) is False


def test_main_prints_a_refusal_and_exits_with_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    live = settings(env="production", url=REMOTE.replace(":p@", ":a-real-password@"))
    monkeypatch.setattr(create_user, "get_settings", lambda: live)

    code = create_user.main(["someone@example.com"])

    captured = capsys.readouterr()
    assert code == 2
    assert "--allow-production" in captured.err
    assert "a-real-password" not in captured.out + captured.err


def test_the_parser_has_the_documented_options() -> None:
    args = create_user.build_parser().parse_args(["a@example.com", "--delete", "--yes"])

    assert (args.email, args.delete, args.yes, args.allow_production) == (
        "a@example.com",
        True,
        True,
        False,
    )
