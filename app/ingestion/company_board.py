"""Fetches the jobs a company publishes on Greenhouse, Lever or Ashby (their public listings)."""

import asyncio
import html
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.url_safety import Resolver, system_resolver
from app.ingestion.base import FetchError, FetchResult, RawJob
from app.ingestion.board_address import BoardProvider, parse_board_address
from app.ingestion.download import NotFoundAtSourceError, download
from app.ingestion.text import MAX_TEXT_CHARS, html_to_text, safe_post_url
from app.models import Source

# A listing holds every job with its full text: 3.7 MB was seen for a company with 244 jobs.
MAX_BOARD_BYTES = 10 * 1024 * 1024
MAX_POSTS = 200  # stored per sync, counted after the user's filter; the newest ones are kept
MAX_LINE_CHARS = 300  # one line of the header we write above a post
MAX_COMPANY_CHARS = 80  # the longest name the extraction rules read
MAX_SALARY = 1_000_000_000
MAX_ID_CHARS = 255  # the jobs.external_id column size
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)  # for a post without a date: the oldest

_WORKPLACES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site", "on-site": "On-site"}


@dataclass(frozen=True)
class Post:
    """One job, the same shape whichever site it came from."""

    id: str
    title: str
    company: str | None  # only Greenhouse says it
    locations: tuple[str, ...]
    workplace: str | None  # Remote, Hybrid, On-site, or None when the site does not say
    salary: str | None
    apply_url: str | None
    post_url: str | None
    posted_at: datetime | None
    body_html: str

    @property
    def location_text(self) -> str:
        places = ", ".join(self.locations)
        if self.workplace is None or self.workplace.lower() in places.lower():
            return places
        return f"{places} ({self.workplace})" if places else self.workplace


class CompanyBoardFetcher:
    """Downloads a board's public listing and keeps the posts the user's words ask for.

    Only the three sites' own API hosts are ever contacted: the address is rebuilt from the
    board's name, and a redirect is refused rather than followed.
    """

    def __init__(
        self,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._resolver = resolver
        self._transport = transport  # tests pass a MockTransport; None means the real network

    async def fetch(self, source: Source) -> FetchResult:
        board = parse_board_address(str(source.config.get("url", "")))
        if board is None:
            raise FetchError("Not a Greenhouse, Lever or Ashby jobs page")
        try:
            found = await download(
                board.api_url,
                accept="application/json",
                max_bytes=MAX_BOARD_BYTES,
                max_redirects=0,
                etag=source.etag,
                last_modified=source.last_modified,
                resolver=self._resolver,
                transport=self._transport,
            )
        except NotFoundAtSourceError as error:
            raise FetchError("No jobs page was found for this company (HTTP 404)") from error
        if found.not_modified:
            return FetchResult(not_modified=True)
        # Megabytes of JSON and HTML are CPU work: a worker thread keeps the event loop free.
        fetched, jobs = await asyncio.to_thread(
            parse_board,
            found.body,
            board.provider,
            fallback_company=source.name,
            title_words=source.config.get("title_words", []),
            location_words=source.config.get("location_words", []),
        )
        return FetchResult(
            jobs=jobs, fetched=fetched, etag=found.etag, last_modified=found.last_modified
        )


def parse_board(
    body: bytes,
    provider: BoardProvider,
    *,
    fallback_company: str,
    title_words: Iterable[str] = (),
    location_words: Iterable[str] = (),
) -> tuple[int, list[RawJob]]:
    """(posts the board has, the wanted ones as jobs). Raises FetchError if it is not a listing."""
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as error:  # not JSON, not UTF-8, or absurdly nested
        raise FetchError("Not a valid list of jobs") from error
    items = data.get("jobs") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise FetchError("Not a valid list of jobs")
    title_filter, location_filter = _filter(title_words), _filter(location_words)
    wanted: dict[str, Post] = {}
    for item in items:
        post = _READERS[provider](item) if isinstance(item, dict) else None
        if post is None or not post.id or not post.title:
            continue
        if title_filter(post.title) and location_filter(post.location_text):
            wanted.setdefault(post.id, post)
    newest = sorted(wanted.values(), key=lambda post: post.posted_at or EPOCH, reverse=True)
    return len(items), [_to_job(post, fallback_company) for post in newest[:MAX_POSTS]]


def _filter(words: Iterable[str]) -> Callable[[str], bool]:
    """A test for "contains at least one of the words"; with no words everything passes.

    Whole words, ignoring case, with an optional plural "s": "java" does not find JavaScript. A
    space or hyphen inside a phrase matches either or nothing: "full stack" finds "Full-Stack"
    and "Fullstack".
    """
    patterns = []
    for word in words:
        parts = [re.escape(part) for part in re.split(r"[\s-]+", word) if part]
        if parts:
            patterns.append(r"[\s-]?".join(parts))
    if not patterns:
        return lambda text: True
    pattern = re.compile(rf"(?<!\w)(?:{'|'.join(patterns)})s?(?!\w)", re.IGNORECASE)
    return lambda text: pattern.search(re.sub(r"\s+", " ", text)) is not None


def _to_job(post: Post, fallback_company: str) -> RawJob:
    """The post as text, with what the site told us on labelled lines the extraction rules read.

    The rules know "Headquarters:" as the line saying where a job is and whether it is remote.
    """
    header = [
        ("Position", post.title),
        ("Company", (post.company or fallback_company)[:MAX_COMPANY_CHARS]),
        ("Headquarters", post.location_text),
        ("Salary", post.salary),
        ("To apply", post.apply_url),
    ]
    lines = [
        # A link is never cut: `safe_post_url` has already limited its length.
        f"{label}: {value if label == 'To apply' else _one_line(value)}"
        for label, value in header
        if value
    ]
    text = "\n\n".join([_one_line(post.title), "\n".join(lines), html_to_text(post.body_html)])
    return RawJob(
        external_id=post.id,
        raw_text=text.strip()[:MAX_TEXT_CHARS],
        posted_at=post.posted_at,
        post_url=post.post_url,
    )


# --- one reader per site: what came from outside may miss any field or hold any type ------------


def _greenhouse(item: dict[str, Any]) -> Post:
    link = safe_post_url(item.get("absolute_url"))  # the page has the form on it
    return Post(
        id=_id(item),
        title=_text(item.get("title")),
        company=_text(item.get("company_name")) or None,
        locations=_texts([_dict(item.get("location")).get("name")]),
        workplace=None,  # it is only in the location's name ("Remote, Netherlands")
        salary=None,
        apply_url=link,
        post_url=link,
        posted_at=_date(item.get("first_published")) or _date(item.get("updated_at")),
        body_html=html.unescape(_text(item.get("content"))),  # HTML, escaped once more
    )


def _lever(item: dict[str, Any]) -> Post:
    categories, pay = _dict(item.get("categories")), _dict(item.get("salaryRange"))
    sections = [
        f"<h3>{_text(part.get('text'))}</h3><ul>{_text(part.get('content'))}</ul>"
        for part in _dicts(item.get("lists"))
    ]
    return Post(
        id=_id(item),
        title=_text(item.get("text")),
        company=None,
        locations=_texts([categories.get("location"), *_list(categories.get("allLocations"))]),
        workplace=_WORKPLACES.get(_text(item.get("workplaceType")).lower()),
        salary=_salary(pay.get("min"), pay.get("max"), pay.get("currency"), pay.get("interval")),
        apply_url=safe_post_url(item.get("applyUrl")),
        post_url=safe_post_url(item.get("hostedUrl")),
        posted_at=_date(item.get("createdAt")),
        body_html="".join(
            [_text(item.get("description")), *sections, _text(item.get("additional"))]
        ),
    )


def _ashby(item: dict[str, Any]) -> Post | None:
    if item.get("isListed") is False:  # reachable by its link only: not meant to be found
        return None
    workplace = _WORKPLACES.get(_text(item.get("workplaceType")).lower())
    others = [place.get("location") for place in _dicts(item.get("secondaryLocations"))]
    summary = _dicts(_dict(item.get("compensation")).get("summaryComponents"))
    pay = next((part for part in summary if part.get("compensationType") == "Salary"), {})
    return Post(
        id=_id(item),
        title=_text(item.get("title")),
        company=None,
        locations=_texts([item.get("location"), *others]),
        workplace=workplace or ("Remote" if item.get("isRemote") is True else None),
        salary=_salary(
            pay.get("minValue"), pay.get("maxValue"), pay.get("currencyCode"), pay.get("interval")
        ),
        apply_url=safe_post_url(item.get("applyUrl")),
        post_url=safe_post_url(item.get("jobUrl")),
        posted_at=_date(item.get("publishedAt")),
        body_html=_text(item.get("descriptionHtml")),
    )


_READERS: dict[BoardProvider, Callable[[dict[str, Any]], Post | None]] = {
    BoardProvider.GREENHOUSE: _greenhouse,
    BoardProvider.LEVER: _lever,
    BoardProvider.LEVER_EU: _lever,
    BoardProvider.ASHBY: _ashby,
}


def _salary(low: object, high: object, currency: object, interval: object) -> str | None:
    """USD 85,000 - 175,000 per year, or None unless both amounts are believable and
    the currency is there.

    The period is written only for plain ones ("per-year-salary" on Lever, "1 YEAR" on Ashby):
    "bi-week-salary" must not become a weekly wage.
    """
    if not isinstance(low, int | float) or not isinstance(high, int | float):
        return None
    if not currency or not 0 < low <= high < MAX_SALARY:
        return None
    period = re.match(r"(?:per-|1 )(year|month|week|day|hour)\b", _text(interval), re.IGNORECASE)
    return f"{_text(currency)} {low:,.0f} - {high:,.0f}" + (
        f" per {period[1].lower()}" if period else ""
    )


def _id(item: dict[str, Any]) -> str:
    value = item.get("id")
    text = str(value) if isinstance(value, int) else _text(value)
    return text if len(text) <= MAX_ID_CHARS else ""


def _text(value: object) -> str:
    """The text without what JSON allows and Postgres refuses: NUL and half of a character pair."""
    if not isinstance(value, str):
        return ""
    return value.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8").strip()


def _one_line(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()[:MAX_LINE_CHARS]


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _dicts(value: object) -> list[dict[str, Any]]:
    return [item for item in _list(value) if isinstance(item, dict)]


def _texts(values: Iterable[object]) -> tuple[str, ...]:
    """The non-empty texts, each once, in order."""
    return tuple(dict.fromkeys(text for value in values if (text := _text(value))))


def _date(value: object) -> datetime | None:
    """An ISO text (Greenhouse, Ashby) or milliseconds since 1970 (Lever), as UTC."""
    try:
        if isinstance(value, str):
            date = datetime.fromisoformat(value)
            return date.astimezone(UTC) if date.tzinfo else date.replace(tzinfo=UTC)
        if isinstance(value, int):
            return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (ValueError, OverflowError, OSError):
        pass
    return None
