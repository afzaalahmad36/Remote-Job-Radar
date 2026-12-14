"""Guards for the properties of .github/workflows/ci.yml that must not silently change."""

import re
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


# --- supply chain: pinned actions, minimal permissions, the dependency audits ------------------

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
PINNED = re.compile(r"^\s*-?\s*uses:\s+([\w./-]+)@([0-9a-f]{40})\s+# v\d+(\.\d+)*\s*$")


def workflow(name: str) -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load(
        (ROOT / ".github" / "workflows" / name).read_text("utf-8")
    )
    return loaded


def test_there_are_workflows_to_check() -> None:
    assert {path.name for path in WORKFLOWS} >= {"ci.yml", "security.yml"}


def test_every_action_is_pinned_to_a_full_commit_with_its_version_in_a_comment() -> None:
    """A tag can be moved to other code; a commit cannot. The comment lets Dependabot (and a
    reader) see which version the commit is."""
    found = 0
    for path in WORKFLOWS:
        for number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
            if "uses:" not in line or line.strip().startswith("#"):
                continue
            found += 1
            assert PINNED.match(line), f"{path.name}:{number} is not pinned to a commit: {line!r}"
    assert found >= 9  # it looked at the real lines (a check that finds nothing passes)


@pytest.mark.parametrize("name", [path.name for path in WORKFLOWS])
def test_workflows_may_only_read_the_repository(name: str) -> None:
    assert workflow(name)["permissions"] == {"contents": "read"}


def test_the_audit_workflow_runs_on_lockfile_changes_and_every_week() -> None:
    triggers = workflow("security.yml")[True]  # YAML reads the key `on` as the boolean True

    assert {
        "uv.lock",
        "pyproject.toml",
        "frontend/package.json",
        "frontend/package-lock.json",
        ".github/audit-ignore.txt",
    } <= set(triggers["pull_request"]["paths"])
    assert len(triggers["schedule"]) == 1  # new advisories appear without any change of ours
    assert "workflow_dispatch" in triggers


def test_the_audit_jobs_are_short_and_cannot_be_made_to_pass_by_ignoring_errors() -> None:
    jobs = workflow("security.yml")["jobs"]

    assert set(jobs) == {"python", "npm"}
    for name, job in jobs.items():
        assert 0 < job["timeout-minutes"] <= 15, name
        assert "continue-on-error" not in job, name
        assert all("continue-on-error" not in step for step in job["steps"]), name


def test_the_python_audit_is_strict_hashed_pinned_and_checks_the_ignore_file_first() -> None:
    steps = workflow("security.yml")["jobs"]["python"]["steps"]
    names = [step.get("name", "") for step in steps]
    check = next(s for s in steps if s.get("id") == "ignores")
    audit = next(s for s in steps if s.get("name", "").startswith("Audit"))
    run = audit["run"]

    assert names.index(check["name"]) < names.index(audit["name"])  # a bad ignore file stops it
    # a bare assignment: `echo "x=$(cmd)"` would hide a failing checker
    assert 'args="$(python3 -m scripts.audit_ignore .github/audit-ignore.txt)"' in check["run"]
    assert "uv export --locked --no-dev --no-emit-project" in run  # what the image gets
    assert re.search(r"pip-audit==\d+\.\d+\.\d+", run)  # a tool, at a fixed version
    for flag in ("--require-hashes", "--no-deps", "--disable-pip", "--strict"):
        assert flag in run
    assert audit["env"]["IGNORES"] == "${{ steps.ignores.outputs.args }}"  # not put in the script


def test_the_npm_audit_fails_on_high_and_covers_development_packages_too() -> None:
    job = workflow("security.yml")["jobs"]["npm"]
    audit = next(s for s in job["steps"] if s.get("name") == "Audit")

    assert job["defaults"]["run"]["working-directory"] == "frontend"
    assert audit["run"].strip() == "npm audit --audit-level=high"  # no --omit=dev


def test_dependabot_covers_every_ecosystem_and_leaves_the_pinned_images_alone() -> None:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text("utf-8"))
    updates = {(u["package-ecosystem"], u["directory"]): u for u in config["updates"]}

    assert set(updates) == {
        ("uv", "/"),
        ("npm", "/frontend"),
        ("docker", "/"),
        ("docker", "/frontend"),
        ("github-actions", "/"),
    }
    assert all(u["schedule"]["interval"] == "weekly" for u in updates.values())
    # the Node image must equal .nvmrc (frontend/src/dockerfile.test.ts): never bumped alone
    assert updates[("docker", "/frontend")]["ignore"] == [{"dependency-name": "node"}]
    # the Python image's version must equal .python-version: only patch-level tags move
    [python] = updates[("docker", "/")]["ignore"]
    assert python["dependency-name"] == "python"
    assert set(python["update-types"]) == {
        "version-update:semver-major",
        "version-update:semver-minor",
    }
    for key in (("uv", "/"), ("npm", "/frontend")):
        assert updates[key]["groups"]  # grouped, so a week is not twenty pull requests


def test_the_security_policy_names_what_to_do_and_which_settings_to_turn_on() -> None:
    text = (ROOT / "docs" / "SECURITY.md").read_text("utf-8")

    for heading in ("## Reporting a problem", "## A failed audit", "## Settings to turn on"):
        assert heading in text
    assert "audit-ignore.txt" in text and "not a required check" in text
