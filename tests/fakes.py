"""Test doubles that keep tests off the network."""

import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx

from app.core.rate_limit import AttemptStoreUnavailable
from app.services.cooldown import CooldownUnavailable
from tests.network_guard import UNREACHABLE_PORT

FEEDS_DIR = Path(__file__).parent / "fixtures" / "feeds"

# Where tests point the app's Redis/broker setting. Nothing listens here, on purpose: tests must
# never depend on, or touch, a real Redis (this machine, and CI, may have one on 6379).
UNREACHABLE_REDIS_URL = f"redis://127.0.0.1:{UNREACHABLE_PORT}/0"


def feed_bytes(name: str) -> bytes:
    """A recorded feed from tests/fixtures/feeds."""
    return (FEEDS_DIR / name).read_bytes()


Handler = Callable[[httpx.Request], httpx.Response | Awaitable[httpx.Response]]


class FakeFeedServer:
    """An in-memory web server for httpx: URLs map to responses, and every request is recorded.

    Use `.transport` as the transport of an httpx client; no socket is ever opened.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self._routes: dict[str, Handler] = {}
        self.transport = httpx.MockTransport(self._handle)

    def add(
        self,
        url: str,
        content: bytes | str = b"",
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.add_handler(
            url, lambda request: httpx.Response(status, content=content, headers=headers)
        )

    def redirect(self, url: str, to: str, status: int = 302) -> None:
        self.add(url, status=status, headers={"Location": to})

    def add_handler(self, url: str, handler: Handler) -> None:
        self._routes[str(httpx.URL(url))] = handler  # httpx normalizes ("https://a.com" -> ".../")

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        handler = self._routes.get(str(request.url))
        if handler is None:
            return httpx.Response(404)
        response = handler(request)
        return await response if isinstance(response, Awaitable) else response

    @property
    def urls(self) -> list[str]:
        return [str(request.url) for request in self.requests]


class FakeTaskQueue:
    """Stands in for the Celery queue in API tests: nothing is published anywhere."""

    def __init__(self) -> None:
        self.enqueued: list[uuid.UUID] = []
        self.syncing: set[uuid.UUID] = set()  # sources that "have a sync in progress"
        self.is_syncing_calls: list[uuid.UUID] = []
        self.fail_with: Exception | None = None  # set to simulate Redis being down
        # The extraction side of the queue (the retry endpoint): what was queued, with its delay.
        self.extraction_enqueued: list[tuple[uuid.UUID, float]] = []
        self.extracting: set[uuid.UUID] = set()  # jobs that "have an extraction in progress"
        self.fail_extraction_enqueue_with: Exception | None = None
        # The CV embedding side (PUT /cv): which users' CVs were queued for embedding.
        self.cv_embedding_enqueued: list[uuid.UUID] = []
        self.fail_cv_embedding_enqueue_with: Exception | None = None
        # The scoring side: one entry per request to score a user's matches (user ids only).
        self.match_enqueued: list[uuid.UUID] = []
        self.fail_match_enqueue_with: Exception | None = None
        # The account email side: token row ids and user ids only (never an address or a link).
        self.token_emails: list[uuid.UUID] = []
        self.already_registered_emails: list[uuid.UUID] = []
        self.fail_account_mail_with: Exception | None = None

    async def is_syncing(self, source_id: uuid.UUID) -> bool:
        self.is_syncing_calls.append(source_id)
        if self.fail_with:
            raise self.fail_with
        return source_id in self.syncing

    async def enqueue_sync(self, source_id: uuid.UUID) -> None:
        if self.fail_with:
            raise self.fail_with
        self.enqueued.append(source_id)

    async def is_extracting(self, job_id: uuid.UUID) -> bool:
        if self.fail_with:
            raise self.fail_with
        return job_id in self.extracting

    async def enqueue_extraction(self, job_id: uuid.UUID, countdown: float = 0.0) -> None:
        if self.fail_extraction_enqueue_with:
            raise self.fail_extraction_enqueue_with
        self.extraction_enqueued.append((job_id, countdown))

    async def enqueue_match_scoring(self, user_id: uuid.UUID) -> None:
        if self.fail_match_enqueue_with:
            raise self.fail_match_enqueue_with
        self.match_enqueued.append(user_id)

    async def enqueue_cv_embedding(self, user_id: uuid.UUID) -> None:
        if self.fail_cv_embedding_enqueue_with:
            raise self.fail_cv_embedding_enqueue_with
        self.cv_embedding_enqueued.append(user_id)

    async def enqueue_token_email(self, token_id: uuid.UUID) -> None:
        if self.fail_account_mail_with:
            raise self.fail_account_mail_with
        self.token_emails.append(token_id)

    async def enqueue_already_registered_email(self, user_id: uuid.UUID) -> None:
        if self.fail_account_mail_with:
            raise self.fail_account_mail_with
        self.already_registered_emails.append(user_id)


class FakeSourceLocks:
    """In-memory SourceLocks that records every acquire and release."""

    def __init__(self) -> None:
        self.held: set[uuid.UUID] = set()
        self.events: list[tuple[str, uuid.UUID]] = []

    def acquire(self, source_id: uuid.UUID) -> bool:
        self.events.append(("acquire", source_id))
        if source_id in self.held:
            return False
        self.held.add(source_id)
        return True

    def release(self, source_id: uuid.UUID) -> None:
        self.events.append(("release", source_id))
        self.held.discard(source_id)

    def is_locked(self, source_id: uuid.UUID) -> bool:
        return source_id in self.held


# Pretend DNS zone. The addresses mirror what the real names would resolve to.
DEFAULT_DNS_RECORDS: dict[str, list[str]] = {
    "example.com": ["93.184.216.34"],
    "feeds.example.org": ["93.184.216.35", "2606:2800:220:1:248:1893:25c8:1946"],
    "internal.example.com": ["10.0.0.5"],  # a public-looking name pointing at a private IP
    "metadata.example.com": ["169.254.169.254"],
    "loopback.example.com": ["127.0.0.1"],
    "rebind.example.com": ["93.184.216.34", "10.0.0.5"],  # one good record, one bad
    "ipv6-loopback.example.com": ["::1"],
    "mapped.example.com": ["::ffff:10.0.0.5"],
    "nat64.example.com": ["64:ff9b::7f00:1"],  # NAT64 wrapping 127.0.0.1
    "sixtofour.example.com": ["2002:7f00:1::"],  # 6to4 wrapping 127.0.0.1
    "ula.example.com": ["fc00::1"],
    "linklocal.example.com": ["fe80::1"],
    "multicast.example.com": ["224.0.0.1"],
    "cgnat.example.com": ["100.64.0.1"],
    "empty.example.com": [],
    # What Docker's DNS would answer for the Compose service names:
    "db": ["172.21.0.2"],
    "redis": ["172.21.0.3"],
}


class FakeResolver:
    """A DNS resolver that answers from a dict and records which names were asked for."""

    def __init__(self, records: dict[str, list[str]] | None = None) -> None:
        self.records = DEFAULT_DNS_RECORDS | (records or {})
        self.calls: list[str] = []

    async def __call__(self, host: str) -> list[str]:
        self.calls.append(host)
        if host not in self.records:
            raise OSError(f"cannot resolve {host}")  # what a failed DNS lookup raises
        return self.records[host]


class FakeCooldown:
    """In-memory Cooldown: `seconds_left` is the pause in effect, `started` records every pause
    that was begun. `unavailable` simulates Redis being down for reads and writes alike;
    `fail_start` only for writes."""

    def __init__(
        self,
        seconds_left: float | None = None,
        *,
        unavailable: bool = False,
        fail_start: bool = False,
    ) -> None:
        self.seconds_left = seconds_left
        self.unavailable = unavailable
        self.fail_start = fail_start
        self.started: list[float] = []

    async def remaining(self) -> float | None:
        if self.unavailable:
            raise CooldownUnavailable("down")
        return self.seconds_left

    async def start(self, seconds: float) -> None:
        if self.unavailable or self.fail_start:
            raise CooldownUnavailable("down")
        self.started.append(seconds)
        self.seconds_left = max(self.seconds_left or 0.0, seconds)


class ScoringRequests:
    """Records the "re-score this user" requests the embed and extract tasks make after their
    work, so those tests need neither a database for the status table nor a broker. Tests about
    scoring itself call the real functions in `app.tasks.matching` with their own arguments."""

    def __init__(self) -> None:
        self.after_extraction: list[tuple[uuid.UUID, str]] = []
        self.after_job_embedding: list[tuple[uuid.UUID, str]] = []
        self.after_cv_embedding: list[tuple[uuid.UUID, str]] = []

    def on_extraction(self, job_id: uuid.UUID, outcome: str) -> bool:
        self.after_extraction.append((job_id, outcome))
        return False

    def on_job_embedding(self, job_id: uuid.UUID, outcome: str) -> bool:
        self.after_job_embedding.append((job_id, outcome))
        return False

    def on_cv_embedding(self, user_id: uuid.UUID, outcome: str) -> bool:
        self.after_cv_embedding.append((user_id, outcome))
        return False


class FakeFailureStreaks:
    """The sweep failure counts, in memory."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def add_failure(self, sweep: str) -> int:
        self.counts[sweep] = self.counts.get(sweep, 0) + 1
        return self.counts[sweep]

    def clear(self, sweep: str) -> int:
        return self.counts.pop(sweep, 0)


class FakeAttemptStore:
    """Rate-limit attempts in memory, with no sense of time: nothing ever leaves a window."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.down = False

    async def hit(self, key: str, max_attempts: int, window_seconds: float) -> float | None:
        if self.down:
            raise AttemptStoreUnavailable("down")
        if self.counts.get(key, 0) >= max_attempts:
            return window_seconds
        self.counts[key] = self.counts.get(key, 0) + 1
        return None

    async def forget(self, key: str) -> None:
        if self.down:
            raise AttemptStoreUnavailable("down")
        if self.counts.get(key, 0) > 0:
            self.counts[key] -= 1


class FakeMailer:
    """Keeps every message it is asked to send. `fail_with` makes the next sends fail."""

    name = "fake"

    def __init__(self) -> None:
        self.sent: list[Any] = []
        self.fail_with: Any = None  # an EmailError to raise instead of sending
        self.attempts = 0

    async def send(self, message: Any) -> None:
        self.attempts += 1
        if self.fail_with is not None:
            raise self.fail_with
        self.sent.append(message)


class FakeDailyCounter:
    """The daily email count in memory, by day. `down` makes it raise, as Redis being down would."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.down = False

    async def increment(self, day: str) -> int:
        if self.down:
            raise ConnectionError("redis is down")
        self.counts[day] = self.counts.get(day, 0) + 1
        return self.counts[day]
