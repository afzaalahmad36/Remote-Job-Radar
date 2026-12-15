"""The text of every email we send: plain text, fixed wording, one link.

Nothing a user typed is put in a subject, and the only thing put in a body is a link built from
the configured PUBLIC_APP_URL. The token is in the link's `#fragment`: a browser never sends a
fragment to a server, puts it in a Referer header or an access log, so the token reaches only the
page that reads it.
"""

from app.email.base import EmailMessage, Purpose

# How long a link works. The tokens use the same numbers (the API's token code imports them), so
# what an email says is what is true.
VERIFY_VALID_HOURS = 24
RESET_VALID_HOURS = 1

APP_NAME = "Remote Job Radar"
_IGNORE = "If you did not ask for this, ignore this email: nothing will change."


def link(base_url: str, path: str, token: str | None = None) -> str:
    """`https://host/path` or `https://host/path#token=...`. `base_url` is an origin (checked in
    the settings); a trailing slash is tolerated."""
    url = f"{base_url.rstrip('/')}{path}"
    return f"{url}#token={token}" if token else url


def verification_email(to: str, base_url: str, token: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject=f"Confirm your email for {APP_NAME}",
        purpose=Purpose.VERIFY_EMAIL,
        body=(
            f"Welcome to {APP_NAME}.\n\n"
            "Open this link to confirm that this is your email address:\n\n"
            f"{link(base_url, '/verify', token)}\n\n"
            f"The link works for {VERIFY_VALID_HOURS} hours and only once.\n\n"
            f"{_IGNORE}\n"
        ),
    )


def password_reset_email(to: str, base_url: str, token: str) -> EmailMessage:
    return EmailMessage(
        to=to,
        subject=f"Reset your {APP_NAME} password",
        purpose=Purpose.RESET_PASSWORD,
        body=(
            "Someone asked to reset the password of this account.\n\n"
            "Open this link to choose a new password:\n\n"
            f"{link(base_url, '/reset-password', token)}\n\n"
            f"The link works for {RESET_VALID_HOURS} hour and only once. Using it signs you out "
            "everywhere.\n\n"
            f"{_IGNORE} Your password stays as it is.\n"
        ),
    )


def already_registered_email(to: str, base_url: str) -> EmailMessage:
    """Sent when someone signs up with an address that already has an account. It carries no
    token: it tells the owner what happened and where to go, and gives the one asking nothing."""
    return EmailMessage(
        to=to,
        subject=f"Someone tried to sign up to {APP_NAME} with your address",
        purpose=Purpose.ALREADY_REGISTERED,
        body=(
            f"Someone tried to create a {APP_NAME} account with this email address, which "
            "already has one.\n\n"
            f"If it was you, sign in: {link(base_url, '/login')}\n"
            f"If you forgot your password: {link(base_url, '/forgot-password')}\n\n"
            "If it was not you, you can ignore this email: your account is unchanged.\n"
        ),
    )


def check_email(to: str) -> EmailMessage:
    """What `scripts/send_test_email.py` sends: it proves the settings work, and nothing else."""
    return EmailMessage(
        to=to,
        subject=f"{APP_NAME}: test email",
        purpose=Purpose.TEST,
        body=(
            f"This is a test from {APP_NAME}. If you can read it, the email settings work.\n"
            "There is nothing to click.\n"
        ),
    )
