"""The shell scripts in deploy/ (backup, restore, health check), run for real under bash with
stand-ins for `docker`, `age`, `curl` and `logger` put first on PATH. The stand-ins record what they
were called with, so a test can say what the script did without Docker, a key or a network."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
DEPLOY = ROOT / "deploy"
PUBLIC_KEY = "age1qyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqszqgpqyqs3290gq"
PRIVATE_KEY = "AGE-SECRET-KEY-1QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ"


def _bash() -> str | None:
    found = shutil.which("bash")
    if found is None:
        return None
    try:  # Windows can have a WSL stub called bash that cannot run anything
        ok = subprocess.run([found, "-c", "echo ok"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return found if ok.stdout.strip() == "ok" else None


BASH = _bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="needs a working bash")

# What each stand-in does. They write their calls to $STUB_LOG/<name>.log, one line per call.
STUBS = {
    "docker": r"""#!/bin/sh
echo "$*" >> "$STUB_LOG/docker.log"
case "$*" in
  *pg_dump*) [ -n "$STUB_DUMP_FAIL" ] && exit 1; echo "PGDUMP-DATA"; exit 0 ;;
  *"from pg_database"*) [ -n "$STUB_DB_EXISTS" ] && echo 1; exit 0 ;;
  *"-f -"*) cat > "$STUB_LOG/grants.sql"; [ -n "$STUB_GRANTS_FAIL" ] && exit 1; exit 0 ;;
  *pg_restore*) cat > "$STUB_LOG/restored.txt"; exit 0 ;;
  *"from users"*) echo "users|2"; exit 0 ;;
  *"health/ready"*) [ -n "$STUB_API_DOWN" ] && exit 1; exit 0 ;;
  *"exists heartbeat:beat"*) [ -n "$STUB_NO_HEARTBEAT" ] && echo 0 || echo 1; exit 0 ;;
  *"ps -q"*) for last; do :; done; echo "cid-$last"; exit 0 ;;
  inspect*)
    for last; do :; done
    if [ "cid-${STUB_UNHEALTHY:-}" = "$last" ]; then echo unhealthy; else echo healthy; fi
    exit 0 ;;
  *"from sources"*) echo "${STUB_SOURCES:-2|1}"; exit 0 ;;
esac
exit 0
""",
    "age": r"""#!/bin/sh
echo "$*" >> "$STUB_LOG/age.log"
if [ "$1" = "-d" ]; then
  # age -d -i KEY FILE: only works if the file is "ENC(...)"; prints what was inside
  case "$(cat "$4")" in "ENC("*) sed 's/^ENC(//; s/)$//' "$4" ;; *) exit 1 ;; esac
else
  echo "ENC($(cat))"
fi
""",
    "curl": r"""#!/bin/sh
for last; do :; done
echo "$last" >> "$STUB_LOG/curl.log"
case "$last" in */login) [ -n "$STUB_SITE_DOWN" ] && exit 22 ;; esac
exit 0
""",
    "logger": r"""#!/bin/sh
echo "$*" >> "$STUB_LOG/logger.log"
""",
}


class Sandbox:
    """A folder with the stand-ins first on PATH, a recipients file and a backup folder."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.log = root / "log"
        self.bin = root / "bin"
        self.backups = root / "backups"
        self.recipients = root / "recipients.txt"
        for folder in (self.log, self.bin):
            folder.mkdir()
        for name, body in STUBS.items():
            script = self.bin / name
            script.write_text(body, encoding="utf-8", newline="\n")
            script.chmod(0o755)
        self.recipients.write_text(f"# public keys only\n{PUBLIC_KEY}\n", encoding="utf-8")
        self.env = {
            **os.environ,
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "STUB_LOG": self.log.as_posix(),
            "BACKUP_RECIPIENTS": self.recipients.as_posix(),
            "BACKUP_DIR": self.backups.as_posix(),
            "COMPOSE_CMD": "docker compose -f prod.yml",
            "SITE_ADDRESS": "jobs.example.com",
        }

    def run(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        assert BASH is not None
        return subprocess.run(
            [BASH, (DEPLOY / script).as_posix(), *args],
            env={**self.env, **env},
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def called(self, name: str) -> list[str]:
        path = self.log / f"{name}.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def backup_files(self) -> list[Path]:
        return sorted(self.backups.glob("jobradar-*.dump.age")) if self.backups.exists() else []


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


# ---- backup.sh ---------------------------------------------------------------------------


def test_a_backup_is_encrypted_as_it_is_written_and_nothing_readable_is_left(box: Sandbox) -> None:
    result = box.run("backup.sh", BACKUP_PING_URL="https://ping.example/abc")

    assert result.returncode == 0, result.stderr
    [written] = box.backup_files()
    assert written.name.startswith("jobradar-") and written.name.endswith(".dump.age")
    assert written.read_text(encoding="utf-8").strip() == "ENC(PGDUMP-DATA)"  # went through age
    assert sorted(p.name for p in box.backups.iterdir()) == [written.name]  # no .partial, no .dump
    assert result.stdout.strip().endswith(written.name)
    assert box.called("curl") == ["https://ping.example/abc"]  # success was reported
    assert f"-R {box.recipients.as_posix()}" in box.called("age")[0]  # to the public keys


def test_the_cv_free_variant_leaves_out_the_cv_and_the_details_for_job_forms(box: Sandbox) -> None:
    box.run("backup.sh")
    box.run("backup.sh", "--exclude-cv-data")

    dumps = [line for line in box.called("docker") if "pg_dump" in line]
    for table in ("cvs", "application_profiles"):
        assert f"--exclude-table-data={table}" not in dumps[0]
        assert f"--exclude-table-data={table}" in dumps[1]
    names = [p.name for p in box.backup_files()]
    assert [n.endswith("-without-cv-data.dump.age") for n in names].count(True) == 1  # named so


def test_a_private_key_in_the_recipients_file_stops_the_backup(box: Sandbox) -> None:
    box.recipients.write_text(f"{PUBLIC_KEY}\n{PRIVATE_KEY}\n", encoding="utf-8")

    result = box.run("backup.sh", BACKUP_PING_URL="https://ping.example/abc")

    assert result.returncode != 0
    assert "PRIVATE key" in result.stderr
    assert box.backup_files() == []
    assert not [line for line in box.called("docker") if "pg_dump" in line]  # nothing was dumped
    assert box.called("curl") == ["https://ping.example/abc/fail"]  # and you are told


def test_a_recipients_file_without_a_public_key_stops_the_backup(box: Sandbox) -> None:
    box.recipients.write_text("# nothing here\n", encoding="utf-8")

    result = box.run("backup.sh")

    assert result.returncode != 0 and "no age public key" in result.stderr
    assert box.backup_files() == []


def test_a_failing_dump_leaves_no_file_and_reports_failure(box: Sandbox) -> None:
    result = box.run("backup.sh", STUB_DUMP_FAIL="1", BACKUP_PING_URL="https://ping.example/abc")

    assert result.returncode != 0  # pipefail: the dump's failure is not hidden by age's success
    assert box.backup_files() == []
    assert not list(box.backups.glob(".partial-*"))
    assert box.called("curl") == ["https://ping.example/abc/fail"]
    assert any("FAILED" in line for line in box.called("logger"))


def test_old_backups_are_deleted_and_new_and_foreign_files_stay(box: Sandbox) -> None:
    box.backups.mkdir()
    old = box.backups / "jobradar-20200101T000000Z.dump.age"
    recent = box.backups / "jobradar-20200102T000000Z.dump.age"
    foreign = box.backups / "notes.txt"
    for file in (old, recent, foreign):
        file.write_text("x", encoding="utf-8")
    ten_days_ago = time.time() - 10 * 86400
    os.utime(old, (ten_days_ago, ten_days_ago))
    os.utime(foreign, (ten_days_ago, ten_days_ago))

    result = box.run("backup.sh", BACKUP_KEEP_DAYS="7")

    assert result.returncode == 0, result.stderr
    assert not old.exists()
    assert recent.exists() and foreign.exists()


def test_the_backup_script_never_writes_a_plain_dump_or_makes_keys() -> None:
    text = (DEPLOY / "backup.sh").read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))

    assert "age-keygen" not in code  # keys are made on your machine
    assert "pg_dump" in code and '"$AGE_BIN" -R' in code  # the dump goes straight into age
    assert "-f /tmp" not in code and '.dump"' not in code.replace(".dump.age", "")


# ---- restore.sh --------------------------------------------------------------------------


def make_backup(box: Sandbox) -> tuple[Path, Path]:
    box.run("backup.sh")
    [dump] = box.backup_files()
    key = box.root / "my-private-key.txt"
    key.write_text(f"# created: now\n{PRIVATE_KEY}\n", encoding="utf-8")
    return dump, key


def test_a_restore_decrypts_here_and_restores_into_a_new_database(box: Sandbox) -> None:
    dump, key = make_backup(box)

    result = box.run("restore.sh", "--identity", key.as_posix(), dump.as_posix())

    assert result.returncode == 0, result.stderr
    assert (box.log / "restored.txt").read_text(encoding="utf-8").strip() == "PGDUMP-DATA"
    assert "restored into jobradar_restored" in result.stdout
    calls = "\n".join(box.called("docker"))
    assert "create database jobradar_restored" in calls
    assert PRIVATE_KEY not in calls  # the key never went to the server
    assert f"-d -i {key.as_posix()}" in box.called("age")[-1]


def test_a_restore_applies_the_roles_and_grants_to_the_new_database(box: Sandbox) -> None:
    key, dump = box.root / "key.txt", box.root / "x.dump.age"
    key.write_text(PRIVATE_KEY, encoding="utf-8")
    dump.write_text("ENC(PGDUMP-DATA)", encoding="utf-8")

    result = box.run("restore.sh", "--identity", key.as_posix(), dump.as_posix())

    assert result.returncode == 0, result.stderr
    calls = box.called("docker")
    grants = [c for c in calls if "-d jobradar_restored" in c and "-f -" in c]
    assert len(grants) == 1 and "-U postgres" in grants[0]
    assert calls.index(grants[0]) > next(i for i, c in enumerate(calls) if "pg_restore" in c)
    sent = (box.log / "grants.sql").read_text(encoding="utf-8")
    assert sent == (DEPLOY / "postgres" / "grants.sql").read_text(encoding="utf-8")


def test_a_restore_whose_grants_fail_removes_the_new_database(box: Sandbox) -> None:
    key, dump = box.root / "key.txt", box.root / "x.dump.age"
    key.write_text(PRIVATE_KEY, encoding="utf-8")
    dump.write_text("ENC(PGDUMP-DATA)", encoding="utf-8")

    result = box.run(
        "restore.sh", "--identity", key.as_posix(), dump.as_posix(), STUB_GRANTS_FAIL="1"
    )

    assert result.returncode != 0
    assert "restored into" not in result.stdout
    assert "drop database if exists jobradar_restored" in "\n".join(box.called("docker"))


def test_a_restore_refuses_an_existing_database_and_a_bad_name(box: Sandbox) -> None:
    dump, key = make_backup(box)

    taken = box.run("restore.sh", "--identity", key.as_posix(), dump.as_posix(), STUB_DB_EXISTS="1")
    bad = box.run("restore.sh", "--identity", key.as_posix(), "--into", "x; drop", dump.as_posix())

    assert taken.returncode == 1 and "already exists" in taken.stderr
    assert bad.returncode == 2 and "a-z, 0-9" in bad.stderr
    assert not (box.log / "restored.txt").exists()


def test_a_wrong_key_restores_nothing(box: Sandbox) -> None:
    dump, key = make_backup(box)
    dump.write_text("not an age file", encoding="utf-8")  # what a wrong or damaged file looks like

    result = box.run("restore.sh", "--identity", key.as_posix(), dump.as_posix())

    assert result.returncode != 0
    assert "restored into" not in result.stdout
    # the half-made database is removed again
    assert "drop database if exists jobradar_restored" in "\n".join(box.called("docker"))


# ---- health-check.sh ---------------------------------------------------------------------


def test_when_everything_answers_the_ping_is_sent_and_nothing_is_logged_as_an_error(
    box: Sandbox,
) -> None:
    result = box.run("health-check.sh", HEALTH_PING_URL="https://ping.example/hc")

    assert result.returncode == 0, result.stderr
    assert box.called("curl") == ["https://jobs.example.com/login", "https://ping.example/hc"]
    assert box.called("logger") == []


@pytest.mark.parametrize(
    ("broken", "expected"),
    [("STUB_API_DOWN", "the API is not ready"), ("STUB_SITE_DOWN", "/login does not answer")],
)
def test_when_something_is_down_the_failure_ping_is_sent_and_the_system_log_is_written(
    box: Sandbox, broken: str, expected: str
) -> None:
    result = box.run("health-check.sh", HEALTH_PING_URL="https://ping.example/hc", **{broken: "1"})

    assert result.returncode == 1
    assert expected in result.stderr
    assert box.called("curl")[-1] == "https://ping.example/hc/fail"
    assert any("UNHEALTHY" in line and expected in line for line in box.called("logger"))


@pytest.mark.parametrize(
    ("broken", "value", "expected"),
    [
        ("STUB_NO_HEARTBEAT", "1", "no beat heartbeat"),
        ("STUB_UNHEALTHY", "worker", "worker is not healthy (unhealthy)"),
        ("STUB_UNHEALTHY", "worker-embed", "worker-embed is not healthy"),
        ("STUB_UNHEALTHY", "web", "web is not healthy"),
        ("STUB_SOURCES", "3|0", "ingest has stopped"),
        ("STUB_SOURCES", "garbage", "could not read the sources table"),
    ],
)
def test_stalled_background_work_is_reported_and_the_failure_ping_is_sent(
    box: Sandbox, broken: str, value: str, expected: str
) -> None:
    result = box.run(
        "health-check.sh", HEALTH_PING_URL="https://ping.example/hc", **{broken: value}
    )

    assert result.returncode == 1
    assert expected in result.stderr
    assert box.called("curl")[-1] == "https://ping.example/hc/fail"


def test_no_active_sources_is_not_a_stalled_ingest(box: Sandbox) -> None:
    result = box.run(
        "health-check.sh", HEALTH_PING_URL="https://ping.example/hc", STUB_SOURCES="0|0"
    )

    assert result.returncode == 0, result.stderr


def test_the_ingest_window_is_two_intervals_and_is_read_from_the_settings(box: Sandbox) -> None:
    box.run("health-check.sh", INGEST_INTERVAL_MINUTES="10")
    box.run("health-check.sh", INGEST_INTERVAL_MINUTES="not-a-number")

    queries = [line for line in box.called("docker") if "from sources" in line]
    assert "interval '20 minutes'" in queries[0]
    assert "interval '60 minutes'" in queries[1]  # unusable value: the default of 30, twice


def test_every_problem_is_listed_not_only_the_first(box: Sandbox) -> None:
    result = box.run(
        "health-check.sh", STUB_NO_HEARTBEAT="1", STUB_UNHEALTHY="worker", STUB_API_DOWN="1"
    )

    for expected in ("API is not ready", "no beat heartbeat", "worker is not healthy"):
        assert expected in result.stderr


def test_without_a_site_name_it_is_unhealthy_and_nothing_is_asked_of_the_internet(
    box: Sandbox,
) -> None:
    result = box.run("health-check.sh", SITE_ADDRESS="", HEALTH_PING_URL="https://ping.example/hc")

    assert result.returncode == 1 and "SITE_ADDRESS is not set" in result.stderr
    assert box.called("curl") == ["https://ping.example/hc/fail"]  # no request to a public page


def test_without_a_ping_address_it_only_logs_and_sets_its_exit_status(box: Sandbox) -> None:
    result = box.run("health-check.sh", STUB_API_DOWN="1")

    assert result.returncode == 1
    assert [line for line in box.called("curl") if "ping" in line] == []
