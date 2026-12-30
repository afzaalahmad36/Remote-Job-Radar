"""Downloads what a user's source points at. Every kind of source goes through `download`."""

import asyncio
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.core.url_safety import Resolver, UnsafeUrlError, validate_public_url
from app.ingestion.base import FetchError

CONNECT_TIMEOUT_SECONDS = 5.0
READ_TIMEOUT_SECONDS = 10.0
OVERALL_DEADLINE_SECONDS = 20.0  # the whole download, however many redirects it takes
MAX_ETAG_LENGTH = 255  # sources.etag
MAX_LAST_MODIFIED_LENGTH = 100  # sources.last_modified

USER_AGENT = "RemoteJobRadar/0.1 (feed reader for a personal job search)"


class NotFoundAtSourceError(FetchError):
    """The server answered 404: a separate type, so a fetcher can say it in better words."""


@dataclass(frozen=True)
class Download:
    body: bytes = b""
    not_modified: bool = False
    etag: str | None = None
    last_modified: str | None = None


async def download(
    start_url: str,
    *,
    accept: str,
    max_bytes: int,
    max_redirects: int,
    etag: str | None,
    last_modified: str | None,
    resolver: Resolver,
    transport: httpx.AsyncBaseTransport | None,
) -> Download:
    """GET a URL safely, conditionally when we have validators. Raises FetchError.

    Safety, in order of what happens to a request:
      * the URL passes `url_safety.validate_public_url` before the first request AND before
        every redirect hop (httpx's automatic redirects are off; we follow them ourselves);
      * `trust_env=False`, so proxy settings in the environment cannot route around those checks;
      * connect/read timeouts plus an overall deadline and a cap on the decoded body size, so one
        slow or huge source cannot tie up the server;
      * every error becomes a FetchError with fixed, sanitized text (see FetchError).

    Not covered: DNS can answer differently when httpx opens the connection than it did during
    our check (DNS rebinding). Pinning the connection to the checked address is Phase 7 work.

    `transport` None means the real network; tests pass a MockTransport.
    """
    try:
        async with asyncio.timeout(OVERALL_DEADLINE_SECONDS):
            return await _follow(
                start_url,
                accept,
                max_bytes,
                max_redirects,
                etag,
                last_modified,
                resolver,
                transport,
            )
    except TimeoutError as error:
        raise FetchError("Timed out") from error


async def _follow(
    start_url: str,
    accept: str,
    max_bytes: int,
    max_redirects: int,
    etag: str | None,
    last_modified: str | None,
    resolver: Resolver,
    transport: httpx.AsyncBaseTransport | None,
) -> Download:
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    timeout = httpx.Timeout(
        connect=CONNECT_TIMEOUT_SECONDS,
        read=READ_TIMEOUT_SECONDS,
        write=READ_TIMEOUT_SECONDS,
        pool=CONNECT_TIMEOUT_SECONDS,
    )
    try:
        async with httpx.AsyncClient(
            transport=transport, timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            url = start_url
            redirects = 0
            while True:  # ends by returning the body or raising; every hop is checked first
                await _check_url(url, resolver, is_redirect=redirects > 0)
                async with client.stream("GET", url, headers=headers) as response:
                    # Not `is_redirect`: that is true for every 3xx, including 304 (which has
                    # no Location) and 3xx responses that forgot the header.
                    if not response.has_redirect_location:
                        return await _read(response, max_bytes)
                    if redirects == max_redirects:
                        raise FetchError("Too many redirects")
                    redirects += 1
                    url = urljoin(url, response.headers["location"])  # may be relative
    except httpx.TimeoutException as error:
        raise FetchError("Timed out") from error
    except httpx.DecodingError as error:
        raise FetchError("Response could not be decoded") from error
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        # No details in the message: they can include hostnames and addresses.
        raise FetchError("Could not connect to the server") from error


async def _check_url(url: str, resolver: Resolver, is_redirect: bool) -> None:
    try:
        await validate_public_url(url, resolver)
    except UnsafeUrlError as error:
        # `error.detail` is fixed text from url_safety (it never contains the URL or an IP).
        prefix = "Redirect not allowed" if is_redirect else "URL not allowed"
        raise FetchError(f"{prefix}: {error.detail}") from error


async def _read(response: httpx.Response, max_bytes: int) -> Download:
    """Turn the final response into a body, enforcing the size cap while streaming."""
    if response.status_code == 304:  # "not modified": a successful no-op
        return Download(not_modified=True)
    if response.status_code == 404:
        raise NotFoundAtSourceError("HTTP 404")
    if not 200 <= response.status_code < 300:
        raise FetchError(f"HTTP {response.status_code}")
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise FetchError("Response too large")
    chunks: list[bytes] = []
    size = 0
    # aiter_bytes yields *decoded* bytes, so the cap also stops compressed "bombs" that are tiny
    # on the wire. We stop reading as soon as the cap is passed.
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > max_bytes:
            raise FetchError("Response too large")
        chunks.append(chunk)
    return Download(
        body=b"".join(chunks),
        etag=_validator(response.headers.get("etag"), MAX_ETAG_LENGTH),
        last_modified=_validator(response.headers.get("last-modified"), MAX_LAST_MODIFIED_LENGTH),
    )


def _validator(value: str | None, max_length: int) -> str | None:
    """Keep an ETag / Last-Modified value only if it fits its column and is plain printable ASCII
    (it is sent back verbatim in a request header next time)."""
    if value and len(value) <= max_length and value.isascii() and value.isprintable():
        return value
    return None
