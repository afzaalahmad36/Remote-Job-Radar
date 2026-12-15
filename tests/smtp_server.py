"""A small SMTP server for tests: it listens on a loopback port, speaks enough SMTP for
`smtplib` (EHLO, AUTH PLAIN, MAIL, RCPT, DATA, RSET, QUIT) and keeps what it was sent.

Each behaviour a test needs is a constructor argument: a login it requires, a code to answer RCPT or
DATA with, a delay before the greeting. It runs in the test's own event loop; the code under test
sends from a worker thread (`asyncio.to_thread`), so the loop is free to answer.
"""

import asyncio
import base64
from dataclasses import dataclass, field


@dataclass
class Received:
    mail_from: str
    rcpt_to: list[str]
    data: str


@dataclass
class FakeSmtpServer:
    greeting: str = "220 test ESMTP ready"
    greeting_delay: float = 0.0
    login: tuple[str, str] | None = None  # (user, password): AUTH is offered and checked
    offer_starttls: bool = False
    rcpt_code: str | None = None  # e.g. "550 no such mailbox", instead of "250 ok"
    data_code: str | None = None
    messages: list[Received] = field(default_factory=list)
    logins: list[tuple[str, str]] = field(default_factory=list)
    port: int = 0
    _server: asyncio.Server | None = None

    async def start(self) -> "FakeSmtpServer":
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        def reply(text: str) -> None:
            writer.write(text.encode() + b"\r\n")

        try:
            if self.greeting_delay:
                await asyncio.sleep(self.greeting_delay)
            reply(self.greeting)
            await writer.drain()
            mail_from, rcpt_to = "", []
            while line := await reader.readline():
                command = line.decode(errors="replace").rstrip("\r\n")
                verb = command.split(" ", 1)[0].upper()
                if verb in ("EHLO", "HELO"):
                    extensions = ["8BITMIME"]
                    if self.login:
                        extensions.append("AUTH PLAIN")
                    if self.offer_starttls:
                        extensions.append("STARTTLS")
                    reply("250-test")
                    for extension in extensions[:-1]:
                        reply(f"250-{extension}")
                    reply(f"250 {extensions[-1]}")
                elif verb == "AUTH":
                    _, _, payload = command.split(" ", 2)  # AUTH PLAIN <base64>
                    _, user, password = base64.b64decode(payload).decode().split("\x00")
                    self.logins.append((user, password))
                    ok = self.login == (user, password)
                    reply("235 2.7.0 accepted" if ok else "535 5.7.8 Authentication failed")
                elif verb == "MAIL":
                    mail_from = command.split(":", 1)[1].strip().strip("<>").split(">")[0]
                    rcpt_to = []
                    reply("250 ok")
                elif verb == "RCPT":
                    if self.rcpt_code:
                        reply(self.rcpt_code)
                    else:
                        rcpt_to.append(command.split(":", 1)[1].strip().strip("<>"))
                        reply("250 ok")
                elif verb == "DATA":
                    reply("354 go ahead")
                    await writer.drain()
                    body = b""
                    while not body.endswith(b"\r\n.\r\n"):
                        body += await reader.readline()
                    if self.data_code:
                        reply(self.data_code)
                    else:
                        text = body[:-5].decode("utf-8", errors="replace")
                        self.messages.append(Received(mail_from, rcpt_to, text))
                        reply("250 queued")
                elif verb == "RSET":
                    reply("250 ok")
                elif verb == "QUIT":
                    reply("221 bye")
                    await writer.drain()
                    break
                else:
                    reply("502 not implemented")
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()
