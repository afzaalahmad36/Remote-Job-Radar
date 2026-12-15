"""Send ONE test email, to check the email settings. Run it by hand; app code never imports it and
CI never runs it.

    uv run python -m scripts.send_test_email you@example.com

It reads the same settings as the app (EMAIL_PROVIDER, EMAIL_FROM, SMTP_*), shows where it will
send, asks before sending, and sends a fixed text that holds no link. The answer is only whether it
worked and, if not, which kind of failure it was (the server's own words are never printed: they
often repeat the address). It does not need Redis or the database, and it does not count towards
the daily cap.

Exit status: 0 sent, 1 failed, 2 not configured or a bad address, 3 you said no.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable

from app.core.config import Settings, get_settings
from app.email.base import EmailError, FailureKind, Mailer, is_plain_address
from app.email.factory import build_mailer
from app.email.templates import check_email

WHAT_TO_DO = {
    FailureKind.TRANSIENT: "The server could not be reached or was busy. Check SMTP_HOST and "
    "SMTP_PORT, your network, and try again.",
    FailureKind.REJECTED: "The server refused this recipient. Check the address.",
    FailureKind.CONFIG: "The server refused our settings: the login (SMTP_USERNAME / "
    "SMTP_PASSWORD), the From address (EMAIL_FROM), or the TLS mode (SMTP_TLS and SMTP_PORT).",
}


def describe(settings: Settings, to: str) -> str:
    lines = [f"Provider:  {settings.email_provider}"]
    if settings.email_provider == "smtp":
        lines.append(
            f"Server:    {settings.smtp_host}:{settings.smtp_port} (TLS: {settings.smtp_tls})"
        )
        lines.append(f"Login:     {'yes' if settings.smtp_username else 'none'}")
    lines.append(f"From:      {settings.email_from}")
    lines.append(f"To:        {to}")
    return "\n".join(lines)


def main(
    argv: list[str],
    *,
    settings: Settings | None = None,
    mailer: Mailer | None = None,
    ask: Callable[[str], str] = input,
) -> int:
    parser = argparse.ArgumentParser(description="Send one test email to check the email settings.")
    parser.add_argument("to", help="the address to send the test to")
    parser.add_argument("--yes", action="store_true", help="do not ask first")
    args = parser.parse_args(argv)

    settings = settings or get_settings()
    if settings.email_provider == "none":
        print("EMAIL_PROVIDER is none: nothing is sent. Set it to smtp (or console) first.")
        return 2
    if not is_plain_address(args.to):
        print("That is not one plain email address.")
        return 2
    mailer = mailer or build_mailer(settings)
    assert mailer is not None  # the provider is not "none", checked above

    print(describe(settings, args.to))
    if not args.yes and ask("Send one test email? [y/N] ").strip().lower() not in {"y", "yes"}:
        print("Nothing sent.")
        return 3
    try:
        asyncio.run(mailer.send(check_email(args.to)))
    except EmailError as error:
        print(f"Failed ({error.kind.value}). {WHAT_TO_DO[error.kind]}")
        return 1
    print("Sent. Look in the inbox (and the spam folder) of that address.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
