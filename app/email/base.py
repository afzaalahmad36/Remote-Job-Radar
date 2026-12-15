"""What an email is, and the one interface every way of sending it implements.

An email here is plain text to ONE address with a fixed subject. It can carry a link that lets
whoever holds it reset a password, so it is treated like a secret: `repr` hides the address and the
body, and nothing in this package ever logs either (a test checks).
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

MAX_ADDRESS_CHARS = 320
MAX_SUBJECT_CHARS = 200
MAX_BODY_CHARS = 10_000
# Characters that could end an address or start another header: they are never part of the one
# address we send to, whatever a client typed.
_NOT_IN_AN_ADDRESS = frozenset(' \t\r\n<>,;:"\\()[]')


class Purpose(StrEnum):
    """Why an email is sent. Used for the daily count and the log line, never for the text."""

    VERIFY_EMAIL = "verify_email"
    RESET_PASSWORD = "reset_password"
    ALREADY_REGISTERED = "already_registered"
    TEST = "test"


class FailureKind(StrEnum):
    """What went wrong, in terms of what to do about it. The provider's own words are never kept:
    an SMTP server's answer often repeats the address it refused."""

    TRANSIENT = "transient"  # try again later: the server was busy, slow or unreachable
    REJECTED = "rejected"  # this message will never be accepted (for example, no such mailbox)
    CONFIG = "config"  # our settings are wrong (login refused, no TLS): trying again will not help


class EmailError(Exception):
    """An email could not be sent. The message is the fixed name of the kind, nothing else."""

    def __init__(self, kind: FailureKind) -> None:
        super().__init__(kind.value)
        self.kind = kind


def is_plain_address(value: str) -> bool:
    """One bare address (`name@example.com`): no display name, no list, no comment, no spaces."""
    if not value or len(value) > MAX_ADDRESS_CHARS or not value.isascii():
        return False
    if any(ch in _NOT_IN_AN_ADDRESS or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return False
    local, at, domain = value.rpartition("@")
    return bool(local) and bool(at) and "." in domain and not domain.startswith((".", "-"))


@dataclass(frozen=True)
class EmailMessage:
    to: str = field(repr=False)
    subject: str
    body: str = field(repr=False)
    purpose: Purpose

    def __post_init__(self) -> None:
        # Refused here, so nothing that reaches an adapter can add a header or a second recipient.
        if not is_plain_address(self.to):
            raise ValueError("the recipient must be one plain email address")
        if not self.subject or len(self.subject) > MAX_SUBJECT_CHARS:
            raise ValueError("the subject is empty or too long")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in self.subject):
            raise ValueError("the subject must be one line")
        if not self.body or len(self.body) > MAX_BODY_CHARS or "\x00" in self.body:
            raise ValueError("the body is empty, too long or holds a NUL byte")

    def __repr__(self) -> str:
        return f"EmailMessage(purpose={self.purpose.value})"


class Mailer(Protocol):
    """Sends one message, or raises EmailError. Adapters are in this package and `factory.py`
    picks one from the settings; nothing else imports an adapter."""

    name: str

    async def send(self, message: EmailMessage) -> None: ...
