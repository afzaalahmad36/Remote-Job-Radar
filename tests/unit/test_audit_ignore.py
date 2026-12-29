"""The list of advisories the dependency audit may skip: format, and that it cannot rot."""

import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from scripts.audit_ignore import IgnoreFileError, parse

ROOT = Path(__file__).resolve().parent.parent.parent
TODAY = date(2026, 12, 14)
GOOD = (
    "GHSA-aaaa-bbbb-cccc | only reachable through a feature this app does not use "
    "| review by 2027-03-01"
)


def test_a_good_line_is_read() -> None:
    [entry] = parse(f"# a comment\n\n{GOOD}\n", today=TODAY)

    assert entry.advisory == "GHSA-aaaa-bbbb-cccc"
    assert entry.review_by == date(2027, 3, 1)
    assert "does not use" in entry.reason


def test_an_empty_file_accepts_nothing() -> None:
    assert parse("# nothing\n", today=TODAY) == []


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("GHSA-aaaa-bbbb-cccc", "expected"),  # no reason, no date
        ("GHSA-aaaa-bbbb-cccc | long enough reason here | 2027-03-01", "review by"),
        ("GHSA-aaaa-bbbb-cccc | n/a | review by 2027-03-01", "say why"),  # not a reason
        ("GHSA-aaaa-bbbb-cccc | long enough reason here | review by 01/03/2027", "YYYY-MM-DD"),
        ("--ignore-vuln x | long enough reason here | review by 2027-03-01", "not an advisory ID"),
        ("GHSA bad id | long enough reason here | review by 2027-03-01", "not an advisory ID"),
        ("GHSA-aaaa-bbbb-cccc | long enough reason here | review by 2026-12-13", "has passed"),
    ],
)
def test_a_bad_or_overdue_line_is_refused_and_named(line: str, why: str) -> None:
    with pytest.raises(IgnoreFileError, match=why) as error:
        parse(f"# header\n{line}\n", today=TODAY)

    assert "line 2" in str(error.value)


def test_the_review_date_itself_is_still_allowed() -> None:
    line = GOOD.replace("2027-03-01", "2026-12-14")

    assert len(parse(line, today=TODAY)) == 1  # overdue only the day AFTER


def test_the_same_advisory_twice_is_refused() -> None:
    with pytest.raises(IgnoreFileError, match="twice"):
        parse(f"{GOOD}\n{GOOD}\n", today=TODAY)


def run(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "scripts.audit_ignore", str(path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_the_real_file_accepts_exactly_these_advisories() -> None:
    text = (ROOT / ".github" / "audit-ignore.txt").read_text(encoding="utf-8")

    # A fixed date: an overdue line must fail the audit, not the tests of every pull request.
    entries = parse(text, today=TODAY)

    # Accepting another one is a decision, so it has to be written here too.
    assert [entry.advisory for entry in entries] == ["CVE-2026-137940"]


def test_the_command_prints_one_argument_per_advisory(tmp_path: Path) -> None:
    path = tmp_path / "ignore.txt"
    path.write_text(f"{GOOD}\n{GOOD.replace('aaaa', 'dddd')}\n", encoding="utf-8")

    result = run(path)

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [
        "--ignore-vuln",
        "GHSA-aaaa-bbbb-cccc",
        "--ignore-vuln",
        "GHSA-dddd-bbbb-cccc",
    ]


def test_the_command_fails_loudly_on_a_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "ignore.txt"
    path.write_text("GHSA-aaaa-bbbb-cccc\n", encoding="utf-8")

    result = run(path)

    assert result.returncode == 1
    assert "line 1" in result.stderr and result.stdout == ""
    assert run(tmp_path / "missing.txt").returncode == 1
