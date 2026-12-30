"""Reads the address of a company's jobs page on Greenhouse, Lever or Ashby. Pure text, no I/O."""

import enum
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, unquote, urlsplit


class BoardProvider(enum.StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    LEVER_EU = "lever_eu"  # Lever keeps its European customers on separate servers
    ASHBY = "ashby"


# Where people find a company's jobs. Only these exact hosts are accepted.
_HOSTS = {
    "boards.greenhouse.io": BoardProvider.GREENHOUSE,
    "job-boards.greenhouse.io": BoardProvider.GREENHOUSE,
    "boards.eu.greenhouse.io": BoardProvider.GREENHOUSE,
    "job-boards.eu.greenhouse.io": BoardProvider.GREENHOUSE,
    "jobs.lever.co": BoardProvider.LEVER,
    "jobs.eu.lever.co": BoardProvider.LEVER_EU,
    "jobs.ashbyhq.com": BoardProvider.ASHBY,
}
_API = {
    BoardProvider.GREENHOUSE: "https://boards-api.greenhouse.io/v1/boards/{name}/jobs?content=true",
    BoardProvider.LEVER: "https://api.lever.co/v0/postings/{name}?mode=json",
    BoardProvider.LEVER_EU: "https://api.eu.lever.co/v0/postings/{name}?mode=json",
    BoardProvider.ASHBY: (
        "https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true"
    ),
}
# Starts with a letter or digit, so it can never be "." or "..", and it holds no "/" or "?".
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._&-]{0,99}")


@dataclass(frozen=True)
class Board:
    provider: BoardProvider
    name: str  # the company's name in the address, as the site spells it
    page_url: str  # the page for people, without anything after the company's name

    @property
    def api_url(self) -> str:
        """The public listing. The host is one of ours; only the name comes from the user."""
        return _API[self.provider].format(name=quote(self.name, safe=""))

    @property
    def key(self) -> tuple[BoardProvider, str]:
        """Two addresses with the same key are the same board."""
        return self.provider, self.name.casefold()


def parse_board_address(url: str) -> Board | None:
    """The board an address belongs to, or None. The address of one job on the board works too."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    provider = _HOSTS.get(host)
    if provider is None or parts.scheme not in ("http", "https") or port is not None:
        return None
    if "@" in parts.netloc:
        return None
    name = unquote(parts.path.strip("/").split("/")[0])
    if provider is BoardProvider.GREENHOUSE and name == "embed":  # .../embed/job_board?for=acme
        name = parse_qs(parts.query).get("for", [""])[0]
    if not _NAME.fullmatch(name):
        return None
    return Board(provider, name, f"https://{host}/{quote(name, safe='')}")
