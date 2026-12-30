import asyncio
import calendar
import hashlib
import io
from datetime import UTC, datetime
from typing import Any

import feedparser
import httpx

from app.core.url_safety import Resolver, system_resolver
from app.ingestion.base import FetchError, FetchResult, RawJob
from app.ingestion.download import download
from app.ingestion.text import MAX_TEXT_CHARS, html_to_text, safe_post_url
from app.models import Source

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_ENTRIES = 200
MAX_REDIRECTS = 3
MAX_EXTERNAL_ID_LENGTH = 255  # the jobs.external_id column size

ACCEPT = (
    "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.5"
)


class RssFetcher:
    """Fetches and parses an RSS/Atom feed. We do the HTTP; feedparser only parses the bytes.

    The request's safety (SSRF checks on every hop, time and size limits, sanitized errors) is in
    `download.py`; here is only the cap on the number of entries.
    """

    def __init__(
        self,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._resolver = resolver
        self._transport = transport  # tests pass a MockTransport; None means the real network

    async def fetch(self, source: Source) -> FetchResult:
        url = str(source.config.get("url", ""))
        found = await download(
            url,
            accept=ACCEPT,
            max_bytes=MAX_RESPONSE_BYTES,
            max_redirects=MAX_REDIRECTS,
            etag=source.etag,
            last_modified=source.last_modified,
            resolver=self._resolver,
            transport=self._transport,
        )
        if found.not_modified:
            return FetchResult(not_modified=True)
        # Parsing is CPU work (up to ~2 MB of XML): a worker thread keeps the event loop free.
        fetched, jobs = await asyncio.to_thread(parse_feed, found.body)
        return FetchResult(
            jobs=jobs, fetched=fetched, etag=found.etag, last_modified=found.last_modified
        )


def parse_feed(body: bytes) -> tuple[int, list[RawJob]]:
    """Parse feed bytes into (entries seen, valid unique posts). Raises FetchError if not a feed."""
    # Pass a file-like object, never the bytes or a string: feedparser.parse() treats a str with an
    # http/ftp/file scheme as a URL to fetch itself, and any other value as a possible local file
    # path to open, either of which would bypass our SSRF checks.
    parsed = feedparser.parse(io.BytesIO(body))
    entries = parsed.get("entries", [])[:MAX_ENTRIES]
    # `version` is missing (not just empty) when the input was empty or unreadable.
    if not entries and (parsed.get("bozo") or not parsed.get("version")):
        raise FetchError("Not a valid RSS or Atom feed")  # malformed XML, or not a feed at all
    unique: dict[str, RawJob] = {}
    for entry in entries:
        job = _entry_to_job(entry)
        if job is not None:
            unique.setdefault(job.external_id, job)  # a repeated id inside one feed keeps the first
    return len(entries), list(unique.values())


def _entry_to_job(entry: Any) -> RawJob | None:
    title = html_to_text(str(entry.get("title") or ""))
    body = html_to_text(_entry_html(entry))
    raw_text = f"{title}\n\n{body}" if title and body else title or body
    if not raw_text:
        return None  # nothing to store
    return RawJob(
        external_id=_external_id(entry),
        raw_text=raw_text[:MAX_TEXT_CHARS],
        posted_at=_posted_at(entry),
        post_url=safe_post_url(entry.get("link")),
    )


def _entry_html(entry: Any) -> str:
    content = entry.get("content")  # Atom <content> and RSS <content:encoded>
    if content:
        return str(content[0].get("value") or "")
    return str(entry.get("summary") or "")  # RSS <description> and Atom <summary>


def _external_id(entry: Any) -> str:
    """The post's stable id: its GUID, else its link, else a hash of title + link + date."""
    candidate = _clean(entry.get("id")) or _clean(entry.get("link"))
    if candidate is None:
        parts = (
            _clean(entry.get("title")),
            "",
            _clean(_date_field(entry, "published") or _date_field(entry, "updated")),
        )
        candidate = "\n".join(part or "" for part in parts)
        return _sha256(candidate)
    if len(candidate) > MAX_EXTERNAL_ID_LENGTH:  # does not fit the column: use its hash instead
        return _sha256(candidate)
    return candidate


def _sha256(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def _clean(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _date_field(entry: Any, key: str) -> Any:
    """Read a date key exactly as stored. feedparser's own `.get()` silently falls back from a
    missing `updated_parsed` to `published_parsed` (and warns about it); we choose explicitly."""
    return dict.get(entry, key)


def _posted_at(entry: Any) -> datetime | None:
    # feedparser has already converted the feed's date (with its own timezone offset) to UTC.
    parsed = _date_field(entry, "published_parsed") or _date_field(entry, "updated_parsed")
    if not parsed:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)
    except (OverflowError, ValueError, OSError, TypeError):
        return None  # an impossible date in the feed
