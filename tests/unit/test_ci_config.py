"""Guards for the properties of .github/workflows/ci.yml that must not silently change."""

import re
from datetime import UTC, date, datetime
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

    for heading in (
        "## Reporting a problem",
        "## A failed audit",
        "## A failed image scan",
        "## Settings to turn on",
    ):
        assert heading in text
    assert "audit-ignore.txt" in text and ".trivyignore.yaml" in text
    # the three path-filtered or non-blocking workflows must never be made required checks
    assert "are **not required checks**" in text
    assert "Do **not** add `Security audits`, `Image scan` or" in text
    assert 'leave its **"default setup" off**' in text  # it conflicts with codeql.yml


# --- supply chain, part 2: image scanning and code scanning ------------------------------------

TRIVY = "aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25"
CODEQL = "github/codeql-action"
READ_AND_REPORT = {"contents": "read", "security-events": "write"}


def steps_using(job: dict[str, Any], action: str) -> list[dict[str, Any]]:
    return [step for step in job["steps"] if str(step.get("uses", "")).startswith(action)]


def test_only_the_two_scanning_jobs_may_write_security_events_and_nothing_else() -> None:
    """The top level of every workflow is read-only (tested above). A job may add one permission,
    to upload scan results to the Security tab, and only in the two workflows that do."""
    allowed = {"image-scan.yml": {"scan"}, "codeql.yml": {"analyze"}}
    for path in WORKFLOWS:
        for name, job in workflow(path.name)["jobs"].items():
            if "permissions" not in job:
                continue
            assert name in allowed.get(path.name, set()), f"{path.name}:{name} adds permissions"
            assert job["permissions"] == READ_AND_REPORT, f"{path.name}:{name}"


def test_the_image_scan_runs_when_an_image_changes_and_every_week() -> None:
    triggers = workflow("image-scan.yml")[True]
    wanted = {
        "Dockerfile",
        "frontend/Dockerfile",
        ".dockerignore",
        "uv.lock",
        "pyproject.toml",
        "frontend/package-lock.json",
        ".trivyignore.yaml",
        ".github/workflows/image-scan.yml",
    }

    assert wanted <= set(triggers["pull_request"]["paths"])
    assert wanted <= set(triggers["push"]["paths"]) and triggers["push"]["branches"] == ["main"]
    assert len(triggers["schedule"]) == 1 and "workflow_dispatch" in triggers


def test_the_image_scan_builds_both_images_the_way_ci_does() -> None:
    job = workflow("image-scan.yml")["jobs"]["scan"]
    build = next(s for s in job["steps"] if s.get("name") == "Build the image")
    matrix = {(m["image"], m["context"]) for m in job["strategy"]["matrix"]["include"]}

    assert matrix == {("api", "."), ("web", "./frontend")}
    assert build["run"] == 'docker build --tag "scan-${{ matrix.image }}" "${{ matrix.context }}"'
    assert 0 < job["timeout-minutes"] <= 25
    assert job["strategy"]["fail-fast"] is False  # one image failing must not hide the other


def test_the_two_checks_fail_the_job_and_only_for_what_can_be_fixed() -> None:
    steps = steps_using(workflow("image-scan.yml")["jobs"]["scan"], "aquasecurity/trivy-action")
    by_name = {s["name"]: s for s in steps}
    vuln = by_name["Check, no fixable critical vulnerability"]["with"]
    secret = by_name["Check, no secret in the image"]["with"]

    assert vuln["scanners"] == "vuln" and vuln["severity"] == "CRITICAL"
    assert vuln["ignore-unfixed"] is True  # unfixed ones could never be cleared: red for good
    assert vuln["exit-code"] == "1" and vuln["trivyignores"] == ".trivyignore.yaml"
    assert secret["scanners"] == "secret" and secret["severity"] == "HIGH,CRITICAL"
    assert secret["exit-code"] == "1"
    for name in ("Check, no fixable critical vulnerability", "Check, no secret in the image"):
        assert "continue-on-error" not in by_name[name], name
        assert "if" not in by_name[name], name  # they run on every trigger, pull requests too


def test_the_report_lists_everything_but_never_fails_and_never_runs_on_a_pull_request() -> None:
    job = workflow("image-scan.yml")["jobs"]["scan"]
    report = next(s for s in job["steps"] if str(s.get("name", "")).startswith("Report"))
    upload = next(s for s in job["steps"] if str(s.get("name", "")).startswith("Upload"))

    assert report["with"]["severity"] == "HIGH,CRITICAL" and "ignore-unfixed" not in report["with"]
    assert report["with"]["exit-code"] == "0" and report["with"]["format"] == "sarif"
    assert report["with"]["limit-severities-for-sarif"] is True  # else SARIF lists everything
    for step in (report, upload):
        # a fork's pull request may not upload, and the whole image is not about the change
        assert "github.event_name != 'pull_request'" in step["if"]
        assert "!cancelled()" in step["if"]  # still reported when a check above failed
    assert upload["uses"].startswith(f"{CODEQL}/upload-sarif@")
    assert upload["with"]["category"] == "trivy-${{ matrix.image }}"


def test_every_trivy_step_uses_the_same_pinned_action() -> None:
    steps = steps_using(workflow("image-scan.yml")["jobs"]["scan"], "aquasecurity/trivy-action")

    assert len(steps) == 3
    assert {step["uses"].split(" ")[0] for step in steps} == {TRIVY}


def test_codeql_covers_both_languages_without_a_build_and_reports_to_the_security_tab() -> None:
    workflow_file = workflow("codeql.yml")
    triggers, job = workflow_file[True], workflow_file["jobs"]["analyze"]
    init = steps_using(job, f"{CODEQL}/init")[0]
    analyze = steps_using(job, f"{CODEQL}/analyze")[0]

    assert set(job["strategy"]["matrix"]["language"]) == {"python", "javascript-typescript"}
    assert init["with"]["build-mode"] == "none"
    assert init["with"]["languages"] == "${{ matrix.language }}"
    assert analyze["with"]["category"] == "/language:${{ matrix.language }}"
    assert triggers["pull_request"]["branches"] == ["main"]
    assert triggers["push"]["branches"] == ["main"] and len(triggers["schedule"]) == 1
    assert 0 < job["timeout-minutes"] <= 20
    assert "continue-on-error" not in job
    # init and analyze must be the same release of the action
    assert init["uses"].split("@")[1] == analyze["uses"].split("@")[1]


def test_the_trivy_ignore_file_exists_and_no_entry_can_rot() -> None:
    """The action stops with an error if the file is missing. Trivy stops honouring an entry after
    its `expired_at` (so the finding returns); this refuses an entry that has no reason or no
    date at all, and one that is already overdue."""
    config = yaml.safe_load((ROOT / ".trivyignore.yaml").read_text("utf-8"))
    today = datetime.now(UTC).date()

    assert set(config) <= {"vulnerabilities"}  # nothing else is wired up: say so if it is
    entries = config["vulnerabilities"] or []
    for entry in entries:
        assert re.fullmatch(r"[A-Za-z0-9-]+", str(entry.get("id", ""))), entry
        assert len(str(entry.get("statement", ""))) >= 15, (
            f"say why {entry.get('id')} does not apply"
        )
        assert isinstance(entry.get("expired_at"), date), f"{entry.get('id')} has no expiry"
        assert entry["expired_at"] >= today, f"{entry['id']} is past its date: fix it or look again"


def final_stage(dockerfile: str) -> str:
    """Everything after the last FROM: the image that is shipped."""
    text = (ROOT / dockerfile).read_text("utf-8")
    return text[text.rindex("\nFROM ") :]


def test_the_backend_image_gets_the_operating_system_security_updates() -> None:
    stage = final_stage("Dockerfile")

    assert "apt-get update" in stage and "apt-get upgrade -y --no-install-recommends" in stage
    assert "rm -rf /var/lib/apt/lists/*" in stage  # the package index is not left in the image
    assert stage.index("apt-get upgrade") < stage.index("USER app")  # root, before dropping to app


def test_the_web_image_gets_the_updates_and_has_no_npm_to_be_attacked_through() -> None:
    stage = final_stage("frontend/Dockerfile")
    removal = stage[stage.index("rm -rf /usr/local/lib/node_modules") :].split("\n\n")[0]

    assert "apt-get upgrade -y --no-install-recommends" in stage
    assert stage.index("apt-get upgrade") < stage.index("USER node")
    for removed in ("node_modules", "bin/npm", "bin/npx", "bin/corepack", "bin/yarn", "/opt/yarn-"):
        assert removed in removal, removed
    # what is left must run without npm: the command and the health check use node alone
    assert 'CMD ["node", "server.js"]' in stage
    for compose in ("docker-compose.yml", "docker-compose.prod.yml"):
        web = yaml.safe_load((ROOT / compose).read_text("utf-8"))["services"]["web"]
        assert "npm" not in str(web.get("command", "")) + str(web.get("healthcheck", ""))
        assert web["healthcheck"]["test"][:2] == ["CMD", "node"], compose
