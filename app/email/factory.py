"""The mailer the settings ask for: one place that knows which adapter is which."""

from app.core.config import Settings
from app.email.base import Mailer
from app.email.console import ConsoleMailer
from app.email.smtp import SmtpMailer


def build_mailer(settings: Settings) -> Mailer | None:
    """The configured mailer, or None when email is off (`EMAIL_PROVIDER=none`, the default).

    None is a normal answer, not an error: callers then do what they did before email existed
    (sign-up needs no verification, and a reset request says email is not set up).
    """
    if settings.email_provider == "smtp":
        return SmtpMailer(
            host=settings.smtp_host.strip(),
            port=settings.smtp_port,
            sender=settings.email_from,
            username=settings.smtp_username,
            password=settings.smtp_password.get_secret_value(),
            tls=settings.smtp_tls,
            timeout_seconds=settings.smtp_timeout_seconds,
        )
    if settings.email_provider == "console":
        return ConsoleMailer()
    return None
