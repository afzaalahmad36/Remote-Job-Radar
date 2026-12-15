"""Read .github/audit-ignore.txt: the advisories the dependency audit may skip, and why.

Run by the security workflow, never by the app:

    python3 -m scripts.audit_ignore .github/audit-ignore.txt

It prints the advisory IDs, one per `--ignore-vuln ID` argument, ready to be put on pip-audit's
command line, and exits 1 (printing why to stderr) if any line is malformed or overdue. Standard
library only, so the workflow needs no environment for it.
"""

import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

# An advisory ID: letters, digits and hyphens (GHSA-..., CVE-..., PYSEC-...).
ID_CHARACTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-")
MIN_REASON_CHARS = 15  # "n/a" is not a reason


class IgnoreFileError(ValueError):
    """A line of the file is not usable. The message names the line."""


@dataclass(frozen=True)
class Ignore:
    advisory: str
    reason: str
    review_by: date


def parse(text: str, today: date | None = None) -> list[Ignore]:
    """The entries of the file, or IgnoreFileError for the first bad or overdue line."""
    today = today or datetime.now(UTC).date()
    entries: list[Ignore] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3:
            raise IgnoreFileError(f"line {number}: expected `ID | reason | review by YYYY-MM-DD`")
        advisory, reason, due = parts
        if not advisory or not set(advisory) <= ID_CHARACTERS:
            raise IgnoreFileError(f"line {number}: {advisory!r} is not an advisory ID")
        if len(reason) < MIN_REASON_CHARS:
            raise IgnoreFileError(f"line {number}: say why {advisory} does not apply here")
        prefix = "review by "
        if not due.lower().startswith(prefix):
            raise IgnoreFileError(f"line {number}: the last part must be `review by YYYY-MM-DD`")
        try:
            review_by = date.fromisoformat(due[len(prefix) :].strip())
        except ValueError:
            raise IgnoreFileError(f"line {number}: the review date is not YYYY-MM-DD") from None
        if review_by < today:
            raise IgnoreFileError(
                f"line {number}: the review date of {advisory} ({review_by}) has passed: "
                "fix the dependency, or look again and set a new date"
            )
        entries.append(Ignore(advisory, reason, review_by))
    ids = [entry.advisory for entry in entries]
    if len(ids) != len(set(ids)):
        raise IgnoreFileError("an advisory is listed twice")
    return entries


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python3 -m scripts.audit_ignore FILE", file=sys.stderr)
        return 2
    try:
        entries = parse(Path(argv[1]).read_text(encoding="utf-8"))
    except (OSError, IgnoreFileError) as error:
        print(f"{argv[1]}: {error}", file=sys.stderr)
        return 1
    print(" ".join(f"--ignore-vuln {entry.advisory}" for entry in entries))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
