"""The web app recognises the "job limit reached" notice by its first words
(frontend/src/lib/sources.ts), because the API puts it in `last_error` like any feed error. The
two are kept equal here: change the wording on one side and this fails."""

import re
from pathlib import Path

from app.services.ingestion_service import JOB_LIMIT_NOTICE

WEB_FILE = Path(__file__).resolve().parent.parent.parent / "frontend" / "src" / "lib" / "sources.ts"


def web_prefix() -> str:
    found = re.search(r'JOB_LIMIT_PREFIX = "([^"]+)"', WEB_FILE.read_text(encoding="utf-8"))
    assert found, "frontend/src/lib/sources.ts no longer defines JOB_LIMIT_PREFIX"
    return found.group(1)


def test_the_notice_starts_with_the_words_the_web_app_looks_for() -> None:
    assert JOB_LIMIT_NOTICE.format(limit=5000).startswith(web_prefix())


def test_the_web_prefix_is_not_so_short_that_a_feed_error_could_match() -> None:
    assert len(web_prefix().split()) >= 3
