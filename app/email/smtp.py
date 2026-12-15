"""Sending through an SMTP server, with Python's own `smtplib` (no extra dependency).

`smtplib` blocks, so each message is sent in a worker thread (`asyncio.to_thread`), under a timeout.
What the server answers is never kept or logged: an SMTP error often repeats the address it
refused. Only the kind of failure survives (see `FailureKind`).

TLS: `starttls` (port 587) and `tls` (port 465, implicit) verify the server's certificate with the
system's trusted authorities. `none` sends in clear text and is for a server on this machine only
(app/core/config.py refuses it in production).
"""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage as MimeMessage
from email.policy import SMTP
from email.utils import formatdate, make_msgid, parseaddr
from typing import Literal

from app.email.base import EmailError, EmailMessage, FailureKind

logger = logging.getLogger(__name__)

TlsMode = Literal["starttls", "tls", "none"]
# 7bit: a body that is not plain ASCII is encoded (quoted-printable or base64) instead of being
# sent as raw 8-bit text, which an old relay without 8BITMIME may damage. Plain ASCII stays plain.
SMTP_POLICY = SMTP.clone(cte_type="7bit")


class SmtpMailer:
    name = "smtp"

    def __init__(
        self,
        *,
        host: str,
        port: int,
        sender: str,
        username: str = "",
        password: str = "",
        tls: TlsMode = "starttls",
        timeout_seconds: float = 10.0,
    ) -> None:
        self._host, self._port = host, port
        self._sender = sender  # `Name <address>` or a bare address; checked by the settings
        self._username, self._password = username, password
        self._tls = tls
        self._timeout = timeout_seconds

    async def send(self, message: EmailMessage) -> None:
        # Slightly over the socket timeout, so the socket's own error is the one that is seen.
        try:
            await asyncio.wait_for(
                asyncio.to_thread(self._send_blocking, message), self._timeout * 3
            )
        except TimeoutError:
            raise EmailError(FailureKind.TRANSIENT) from None

    def _build(self, message: EmailMessage) -> MimeMessage:
        """The MIME message. Header values go through `email.policy.SMTP`, which refuses a line
        break in a value: a second layer behind `EmailMessage`'s own checks."""
        mime = MimeMessage(policy=SMTP_POLICY)
        mime["From"] = self._sender
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime["Date"] = formatdate(localtime=False)
        domain = parseaddr(self._sender)[1].rpartition("@")[2] or "localhost"
        mime["Message-ID"] = make_msgid(domain=domain)
        mime.set_content(message.body, charset="utf-8")
        return mime

    def _send_blocking(self, message: EmailMessage) -> None:
        try:
            mime = self._build(message)
        except ValueError:  # a header value with a line break: our own EMAIL_FROM is wrong
            raise EmailError(FailureKind.CONFIG) from None
        envelope_from = parseaddr(self._sender)[1]
        try:
            with self._connect() as server:
                if self._tls == "starttls":
                    server.ehlo()
                    server.starttls(context=ssl.create_default_context())
                server.ehlo()
                if self._username:
                    server.login(self._username, self._password)
                server.send_message(mime, from_addr=envelope_from, to_addrs=[message.to])
        except EmailError:
            raise
        except Exception as error:  # every failure becomes a kind: the text is dropped
            kind = _classify(error)
            logger.warning(
                "Email not sent: kind=%s error=%s", kind.value, type(error).__name__
            )  # the type only: its message can hold the address
            raise EmailError(kind) from None

    def _connect(self) -> smtplib.SMTP:
        if self._tls == "tls":
            return smtplib.SMTP_SSL(
                self._host,
                self._port,
                timeout=self._timeout,
                context=ssl.create_default_context(),
            )
        return smtplib.SMTP(self._host, self._port, timeout=self._timeout)


def _classify(error: BaseException) -> FailureKind:
    """The kind of failure, from the exception alone (never from its text)."""
    if isinstance(error, smtplib.SMTPAuthenticationError | smtplib.SMTPNotSupportedError):
        return FailureKind.CONFIG  # login refused, or STARTTLS/AUTH not offered
    if isinstance(error, ssl.SSLError):
        return FailureKind.CONFIG  # a certificate that does not verify, or no TLS where TLS is set
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in error.recipients.values()]
        return FailureKind.TRANSIENT if all(400 <= c < 500 for c in codes) else FailureKind.REJECTED
    if isinstance(error, smtplib.SMTPSenderRefused):
        return FailureKind.CONFIG  # our From address is not accepted: a setting, not the recipient
    if isinstance(error, smtplib.SMTPResponseException):
        return FailureKind.TRANSIENT if 400 <= error.smtp_code < 500 else FailureKind.REJECTED
    # Connection refused or reset, DNS failure, timeout, the server hanging up: try again later.
    return FailureKind.TRANSIENT
