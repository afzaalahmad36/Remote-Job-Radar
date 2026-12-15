"""Sending one email: the daily cap, the log line, and nothing that could leak.

Used by the task that sends account emails (which has the message already built) and by the manual
test script. It never raises for a cap, only for a failed send, so a caller can tell "dropped on
purpose" from "could not be sent".

Counting happens BEFORE the send and a failed send still counts: a provider counts attempts, and a
loop of retries must not be able to go past the cap.
"""

import logging
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from app.email.base import EmailError, EmailMessage, Mailer

logger = logging.getLogger(__name__)


class Delivery(StrEnum):
    SENT = "sent"
    OVER_CAP = "over_cap"  # not sent: today's limit is used up


class DailyCounter(Protocol):
    async def increment(self, day: str) -> int:
        """Add one for this UTC day (`YYYY-MM-DD`) and return the new total.

        Raises:
            Exception: whatever it raises, delivery treats the counter as unavailable.
        """
        ...


async def deliver(
    mailer: Mailer,
    message: EmailMessage,
    counter: DailyCounter,
    cap: int,
    now: datetime | None = None,
) -> Delivery:
    """Send `message` unless today's cap is used up.

    If the counter itself cannot answer (Redis is down) the email is SENT and a warning is
    logged: the cap protects a free plan and a reputation, a password reset is what the user is
    waiting for, and an outage must not stop it.

    Raises:
        EmailError: the mailer could not send it (see `FailureKind`).
    """
    day = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
    try:
        sent_today = await counter.increment(day)
    except Exception as error:  # the type only: a Redis error can name hosts
        logger.warning(
            "The daily email count is unavailable (%s): sending anyway", type(error).__name__
        )
    else:
        if sent_today > cap:
            if sent_today == cap + 1:  # once a day, not once per dropped email
                logger.warning("The daily email cap of %d is reached: emails are dropped", cap)
            return Delivery.OVER_CAP
    try:
        await mailer.send(message)
    except EmailError as error:
        logger.warning("Email failed: purpose=%s kind=%s", message.purpose.value, error.kind.value)
        raise
    logger.info("Email sent: purpose=%s via=%s", message.purpose.value, mailer.name)
    return Delivery.SENT
