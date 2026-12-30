"""Company boards: the address, one reader per site, the filter and the download. Invented jobs."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from app.extraction.rules import extract_with_rules
from app.ingestion.base import FetchError, RawJob
from app.ingestion.board_address import BoardProvider, parse_board_address
from app.ingestion.company_board import MAX_POSTS, CompanyBoardFetcher, parse_board
from app.models import RemotePolicy, SalaryPeriod, Source, SourceType
from tests.fakes import FakeFeedServer, FakeResolver

GREENHOUSE = {
    "id": 8985068002,
    "title": "Senior Backend Engineer",
    "company_name": "Acme Corp",
    "location": {"name": "Remote, Poland"},
    "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/8985068002",
    "first_published": "2026-12-16T04:49:42-05:00",
    "updated_at": "2026-12-22T11:47:01-05:00",
    "content": "&lt;p&gt;You will write &lt;b&gt;Python&lt;/b&gt; &amp;amp; Django.&lt;/p&gt;",
}
LEVER = {
    "id": "ad208490-4052-4f91-a57e-433f2d1e484b",
    "text": "Senior Backend Engineer",
    "categories": {"location": "Berlin", "allLocations": ["Berlin", "Madrid"]},
    "workplaceType": "hybrid",
    "createdAt": 1788199939703,
    "description": "<div>We build things.</div>",
    "lists": [{"text": "Skills:", "content": "<li>Python</li><li>Django</li>"}],
    "additional": "<div>Equal opportunity.</div>",
    "salaryRange": {
        "min": 85000,
        "max": 175000,
        "currency": "USD",
        "interval": "per-year-salary",
    },
    "hostedUrl": "https://jobs.lever.co/acme/ad208490",
    "applyUrl": "https://jobs.lever.co/acme/ad208490/apply",
}
ASHBY = {
    "id": "7458d4e9-da2e-47bd-98cb-adfda43d42b2",
    "title": "Senior Backend Engineer",
    "location": "European Union",
    "secondaryLocations": [{"location": "Spain"}],
    "publishedAt": "2026-03-04T14:29:08.532+00:00",
    "isListed": True,
    "isRemote": True,
    "workplaceType": "Remote",
    "jobUrl": "https://jobs.ashbyhq.com/Acme/7458d4e9",
    "applyUrl": "https://jobs.ashbyhq.com/Acme/7458d4e9/application",
    "descriptionHtml": "<p>Python and Django. A $100 per month learning budget.</p>",
    "compensation": {
        "summaryComponents": [
            {"compensationType": "EquityPercentage", "minValue": None},
            {
                "compensationType": "Salary",
                "interval": "1 YEAR",
                "currencyCode": "EUR",
                "minValue": 110000,
                "maxValue": 145000,
            },
        ]
    },
}


def parse(
    provider: BoardProvider, *items: Any, title: Any = (), location: Any = ()
) -> list[RawJob]:
    data = list(items) if provider is BoardProvider.LEVER else {"jobs": list(items)}
    return parse_board(
        json.dumps(data).encode(),
        provider,
        fallback_company="My Acme",
        title_words=title,
        location_words=location,
    )[1]


def titles(jobs: list[RawJob]) -> list[str]:
    return [job.raw_text.split("\n", 1)[0] for job in jobs]


# --- the address ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "page", "api"),
    [
        (
            "https://boards.greenhouse.io/acme/jobs/123?gh_src=x",
            "https://boards.greenhouse.io/acme",
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
        ),
        (
            "https://boards.greenhouse.io/embed/job_board?for=acme",
            "https://boards.greenhouse.io/acme",
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
        ),
        (
            "http://jobs.lever.co/acme/",
            "https://jobs.lever.co/acme",
            "https://api.lever.co/v0/postings/acme?mode=json",
        ),
        (
            "https://jobs.eu.lever.co/acme",
            "https://jobs.eu.lever.co/acme",
            "https://api.eu.lever.co/v0/postings/acme?mode=json",
        ),
        (
            " https://JOBS.ashbyhq.com/Acme%20Inc/7458d4e9 ",
            "https://jobs.ashbyhq.com/Acme%20Inc",
            "https://api.ashbyhq.com/posting-api/job-board/Acme%20Inc?includeCompensation=true",
        ),
    ],
)
def test_the_address_of_a_board_or_of_a_job_on_it(address: str, page: str, api: str) -> None:
    board = parse_board_address(address)

    assert board is not None
    assert (board.page_url, board.api_url) == (page, api)
    assert parse_board_address(board.page_url) == board  # what we store reads back the same


@pytest.mark.parametrize(
    "address",
    [
        "",
        "acme",
        "https://example.com/acme",
        "https://jobs.lever.co.example.com/acme",
        "https://example.com/?u=https://jobs.lever.co/acme",
        "https://user@jobs.lever.co/acme",
        "https://jobs.lever.co:8443/acme",
        "https://jobs.lever.co",
        "https://jobs.lever.co/..",
        "https://jobs.lever.co/%2e%2e%2fadmin",
        "https://jobs.lever.co/a%2fb",
        "https://jobs.lever.co/a%3Fb=1",
        "https://jobs.lever.co/a%00b",
        "https://boards.greenhouse.io/embed/job_board",
        "ftp://jobs.lever.co/acme",
        "https://[jobs.lever.co/acme",
        "https://jobs.lever.co/" + "a" * 101,
    ],
)
def test_any_other_address_is_refused(address: str) -> None:
    assert parse_board_address(address) is None


# --- reading the three sites ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("provider", "item", "company", "remote", "salary", "posted", "links"),
    [
        (
            BoardProvider.GREENHOUSE,
            GREENHOUSE,
            "Acme Corp",
            RemotePolicy.REMOTE,
            None,
            datetime(2026, 12, 16, 9, 49, 42, tzinfo=UTC),
            (GREENHOUSE["absolute_url"], GREENHOUSE["absolute_url"]),
        ),
        (
            BoardProvider.LEVER,
            LEVER,
            "My Acme",
            RemotePolicy.HYBRID,
            (85000, 175000, "USD", SalaryPeriod.YEAR),
            datetime(2026, 8, 31, 18, 12, 19, 703000, tzinfo=UTC),
            (LEVER["applyUrl"], LEVER["hostedUrl"]),
        ),
        (
            BoardProvider.ASHBY,
            ASHBY,
            "My Acme",
            RemotePolicy.REMOTE,
            (110000, 145000, "EUR", SalaryPeriod.YEAR),  # not the $100 learning budget
            datetime(2026, 3, 4, 14, 29, 8, 532000, tzinfo=UTC),
            (ASHBY["applyUrl"], ASHBY["jobUrl"]),
        ),
    ],
)
def test_the_rules_read_what_the_site_said(
    provider: BoardProvider,
    item: dict[str, Any],
    company: str,
    remote: RemotePolicy,
    salary: tuple[Any, ...] | None,
    posted: datetime,
    links: tuple[str, str],
) -> None:
    (job,) = parse(provider, item)

    found = extract_with_rules(job.raw_text)
    assert found.title and found.title.value == "Senior Backend Engineer"
    assert found.company and found.company.value == company
    assert found.remote_policy and found.remote_policy.value is remote
    assert found.stack == ("Python", "Django")
    pay = found.salary.value if found.salary else None
    assert (pay and (pay.minimum, pay.maximum, pay.currency, pay.period)) == salary
    assert found.apply_url and (found.apply_url.value, job.post_url) == links
    assert job.posted_at == posted
    assert job.external_id == str(item["id"])
    assert "<" not in job.raw_text and "&amp;" not in job.raw_text


def test_a_title_the_rules_cannot_split_is_still_found() -> None:
    (job,) = parse(BoardProvider.ASHBY, ASHBY | {"title": "Community & Belonging Partner"})

    title = extract_with_rules(job.raw_text).title
    assert title and title.value == "Community & Belonging Partner"


def test_an_unlisted_ashby_job_is_left_out() -> None:
    assert parse(BoardProvider.ASHBY, ASHBY | {"isListed": False}) == []


@pytest.mark.parametrize(
    "pay",
    [
        {"min": 1, "max": None, "currency": "USD"},
        {"min": 1, "max": 2, "currency": None},
        {"min": 9, "max": 2, "currency": "USD"},
        {"min": 1, "max": 10**400, "currency": "USD"},
        {"min": "1", "max": "2", "currency": "USD"},
    ],
)
def test_half_a_salary_is_not_written(pay: dict[str, Any]) -> None:
    (job,) = parse(BoardProvider.LEVER, LEVER | {"salaryRange": pay})

    assert "Salary:" not in job.raw_text


def test_a_two_weekly_wage_is_not_called_weekly() -> None:
    pay = LEVER["salaryRange"] | {"interval": "bi-week-salary"}  # type: ignore[operator]
    (job,) = parse(BoardProvider.LEVER, LEVER | {"salaryRange": pay})

    assert "Salary: USD 85,000 - 175,000\n" in job.raw_text


# --- untrusted input -----------------------------------------------------------------------------


@pytest.mark.parametrize("body", [b"", b"<html>", b"3", b'{"jobs": {}}', b"\xff\xfe", b"[" * 10**5])
def test_a_body_that_is_not_a_list_of_jobs(body: bytes) -> None:
    with pytest.raises(FetchError, match="^Not a valid list of jobs$"):
        parse_board(body, BoardProvider.LEVER, fallback_company="x")


@pytest.mark.parametrize("provider", list(BoardProvider))
def test_items_with_missing_or_wrong_fields_never_raise(provider: BoardProvider) -> None:
    keys = {**GREENHOUSE, **LEVER, **ASHBY}
    wrong: list[Any] = [None, 3, -(10**30), True, "x", [], {}, [None], {"a": 1}]
    items = [None, 3, "x", {}, *({**keys, key: value} for key in keys for value in wrong)]

    fetched, jobs = parse_board(json.dumps(items).encode(), provider, fallback_company="x")

    assert fetched == len(items)
    assert jobs


def test_unsafe_links_and_characters_do_not_reach_the_database() -> None:
    (job,) = parse(
        BoardProvider.LEVER,
        LEVER
        | {
            "id": "a\x00b",
            "text": "Backend\x00 Engineer \ud800",
            "description": "<script>alert(1)</script>Hi\x00",
            "hostedUrl": "javascript:alert(1)",
            "applyUrl": "https://user@example.com/x",
        },
    )

    assert (job.external_id, job.post_url) == ("ab", None)
    assert "user@" not in job.raw_text and "alert" not in job.raw_text
    assert "\x00" not in job.raw_text
    job.raw_text.encode()  # no lone surrogate


# --- which posts are kept ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "kept"),
    [
        ([], ["Java Engineers", "Fullstack JavaScript Dev", "Full-Stack C++ Engineer", "Dentist"]),
        (["engineer"], ["Java Engineers", "Full-Stack C++ Engineer"]),
        (["java"], ["Java Engineers"]),
        (["full stack"], ["Fullstack JavaScript Dev", "Full-Stack C++ Engineer"]),
        (["c++", "DENTIST"], ["Full-Stack C++ Engineer", "Dentist"]),
        (["engine"], []),
    ],
)
def test_title_words(words: list[str], kept: list[str]) -> None:
    names = ["Java Engineers", "Fullstack JavaScript Dev", "Full-Stack C++ Engineer", "Dentist"]
    items = [LEVER | {"id": name, "text": name} for name in names]

    assert titles(parse(BoardProvider.LEVER, *items, title=words)) == kept


def test_location_words_see_every_location_and_the_workplace() -> None:
    assert parse(BoardProvider.LEVER, LEVER, location=["madrid"])
    assert parse(BoardProvider.LEVER, LEVER, location=["hybrid"])
    assert parse(BoardProvider.LEVER, LEVER, location=["remote", "paris"]) == []
    assert parse(BoardProvider.LEVER, LEVER, title=["engineer"], location=["paris"]) == []


def test_the_newest_posts_are_kept_and_a_repeated_one_once() -> None:
    items = [LEVER | {"id": str(n), "createdAt": n * 1000} for n in range(MAX_POSTS + 2)]
    undated = LEVER | {"id": "undated", "createdAt": None}

    jobs = parse(BoardProvider.LEVER, undated, *items, items[-1])

    assert len(jobs) == MAX_POSTS
    assert [jobs[0].external_id, jobs[-1].external_id] == [str(MAX_POSTS + 1), "2"]


# --- the download --------------------------------------------------------------------------------

API = "https://api.lever.co/v0/postings/acme?mode=json"


def source(**changes: Any) -> Source:
    config = {"url": "https://jobs.lever.co/acme", "title_words": [], "location_words": []}
    values = {"user_id": uuid.uuid4(), "type": SourceType.COMPANY_BOARD, "name": "Acme"}
    return Source(**(values | {"config": config} | changes))


@pytest.fixture
def fetcher(resolver: FakeResolver, feed_server: FakeFeedServer) -> CompanyBoardFetcher:
    resolver.records["api.lever.co"] = ["93.184.216.34"]
    return CompanyBoardFetcher(resolver=resolver, transport=feed_server.transport)


async def test_fetch_asks_the_public_api_conditionally(
    fetcher: CompanyBoardFetcher, feed_server: FakeFeedServer, resolver: FakeResolver
) -> None:
    feed_server.add(API, json.dumps([LEVER]), headers={"ETag": '"v2"'})

    result = await fetcher.fetch(source(etag='"v1"'))

    assert feed_server.urls == [API]
    assert feed_server.requests[0].headers["if-none-match"] == '"v1"'
    assert resolver.calls == ["api.lever.co"]  # the address check ran before the request
    assert (result.fetched, len(result.jobs), result.etag) == (1, 1, '"v2"')


async def test_not_modified_is_a_successful_no_op(
    fetcher: CompanyBoardFetcher, feed_server: FakeFeedServer
) -> None:
    feed_server.add(API, status=304)

    assert (await fetcher.fetch(source(etag='"v1"'))).not_modified


async def test_a_redirect_is_never_followed(
    fetcher: CompanyBoardFetcher, feed_server: FakeFeedServer
) -> None:
    feed_server.redirect(API, "https://example.com/elsewhere")

    with pytest.raises(FetchError, match="Too many redirects"):
        await fetcher.fetch(source())

    assert feed_server.urls == [API]


async def test_a_company_that_does_not_exist_is_said_plainly(
    fetcher: CompanyBoardFetcher, feed_server: FakeFeedServer
) -> None:
    with pytest.raises(FetchError, match=r"No jobs page was found for this company \(HTTP 404\)"):
        await fetcher.fetch(source())


async def test_a_listing_may_be_larger_than_a_feed_but_not_endless(
    fetcher: CompanyBoardFetcher, feed_server: FakeFeedServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    padded = json.dumps([LEVER]) + " " * (3 * 1024 * 1024)
    feed_server.add(API, padded)
    assert len((await fetcher.fetch(source())).jobs) == 1

    monkeypatch.setattr("app.ingestion.company_board.MAX_BOARD_BYTES", 1024 * 1024)
    with pytest.raises(FetchError, match="Response too large"):
        await fetcher.fetch(source())


async def test_a_stored_address_that_is_no_board_is_never_requested(
    fetcher: CompanyBoardFetcher, feed_server: FakeFeedServer
) -> None:
    with pytest.raises(FetchError, match="Not a Greenhouse, Lever or Ashby jobs page"):
        await fetcher.fetch(source(config={"url": "https://169.254.169.254/acme"}))

    assert feed_server.urls == []
