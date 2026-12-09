"""Guards for the properties of .github/workflows/ci.yml that must not silently change."""

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def jobs() -> dict[str, dict[str, Any]]:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    result: dict[str, dict[str, Any]] = workflow["jobs"]
    return result


# web-e2e builds an image, a stack and the web app, and may download a browser: allowed longer
# until its real duration on GitHub is known.
LONGER_JOBS = {"web-e2e": 25}


def test_every_ci_job_has_a_short_timeout(jobs: dict[str, Any]) -> None:
    # Without one a hung step runs for GitHub's default 6 hours (a Celery test once did).
    assert jobs  # there are jobs to check
    for name, job in jobs.items():
        limit = LONGER_JOBS.get(name, 15)
        assert 0 < job.get("timeout-minutes", 0) <= limit, f"job {name!r} needs timeout-minutes"


def test_ci_has_no_redis_service_because_tests_never_use_one(jobs: dict[str, Any]) -> None:
    services = jobs["quality"].get("services", {})

    assert set(services) == {"postgres"}


def test_coverage_of_the_three_core_packages_is_held_at_80_percent(jobs: dict[str, Any]) -> None:
    """CLAUDE.md asks for 80% on services, matching and llm; this step is what enforces it."""
    names = [step.get("name", "") for step in jobs["quality"]["steps"]]
    floors = next(s for s in jobs["quality"]["steps"] if s.get("name", "").startswith("Coverage"))
    lines = [line.strip() for line in floors["run"].splitlines() if line.strip()]

    assert names.index(floors["name"]) == names.index("Tests (pytest)") + 1  # reads its data
    assert lines == [
        f'uv run coverage report --include="app/{package}/*" --fail-under=80'
        for package in ("services", "matching", "llm")
    ]
