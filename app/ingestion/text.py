import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

MAX_TEXT_CHARS = 20_000  # per post: bounds what one feed entry can store
MAX_POST_URL_LENGTH = 2_000  # longer links are dropped, not cut: half a link leads nowhere

# Tags that end a line, so "<p>One</p><p>Two</p>" becomes two lines instead of "OneTwo".
_BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "tr", "table", "blockquote", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6", "hr", "section", "article", "header", "footer",
}  # fmt: skip
_SKIPPED_TAGS = {"script", "style", "noscript", "template", "head", "iframe", "object", "svg"}
_SPACES = re.compile(r"[^\S\n]+")  # runs of whitespace other than newlines
_BLANK_LINES = re.compile(r"\n{3,}")


class _TextExtractor(HTMLParser):
    """Collects the visible text of an HTML fragment and throws the markup away.

    This only *reads* HTML to get text out; the result is stored as plain text and is never
    rendered as HTML, so nothing here needs to be "sanitized HTML".
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)  # &amp; &#39; etc. become real characters
        self._parts: list[str] = []
        self._skip_depth = 0  # >0 while inside <script>, <style>, ...

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)


def html_to_text(html: str) -> str:
    """Plain text from an HTML fragment (or from text that is not HTML at all)."""
    extractor = _TextExtractor()
    extractor.feed(html[: MAX_TEXT_CHARS * 5])  # markup is bulky: look at a bounded amount of it
    extractor.close()
    text = _SPACES.sub(" ", extractor.text())
    lines = (line.strip() for line in text.split("\n"))
    text = _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
    return text[:MAX_TEXT_CHARS]


def safe_post_url(value: object) -> str | None:
    """The post's link if it is an ordinary web address, else None.

    A source is untrusted: this keeps `javascript:` links, links with a user name in them (which
    disguise where they go) and links with spaces or control characters out of the database. The
    web app checks again before it makes anything clickable."""
    link = value.strip() if isinstance(value, str) else ""
    if not link or len(link) > MAX_POST_URL_LENGTH:
        return None
    if not link.isprintable() or " " in link or "\\" in link:
        return None
    try:
        parts = urlsplit(link)
    except ValueError:  # for example an unclosed "[" in the host
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return None
    return link
