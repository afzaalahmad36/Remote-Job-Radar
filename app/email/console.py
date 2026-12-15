"""The development mailer: writes the whole email to the log, so you can click its link.

It exists because a password-reset link has to be seen by someone to be tried, and a development
machine has no mailbox. It is refused in production (app/core/config.py), because the log would then
hold working reset links.
"""

import logging

from app.email.base import EmailMessage

logger = logging.getLogger(__name__)


class ConsoleMailer:
    name = "console"

    async def send(self, message: EmailMessage) -> None:
        logger.info(
            "EMAIL (development, not sent) to=%s subject=%s\n%s",
            message.to,
            message.subject,
            message.body,
        )
