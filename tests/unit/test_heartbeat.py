"""The beat heartbeat: what is written, for how long, and that the script reads the same key."""

from pathlib import Path

import pytest

from app.tasks import heartbeat
from app.tasks.celery_app import HEARTBEAT_INTERVAL_SECONDS, build_config
from tests.settings_helpers import settings_with

ROOT = Path(__file__).resolve().parent.parent.parent


class FakeStore:
    def __init__(self) -> None:
        self.written: list[tuple[str, str, int]] = []

    def beat(self, key: str, value: str, ttl_seconds: int) -> None:
        self.written.append((key, value, ttl_seconds))


def test_a_pulse_writes_the_time_under_the_key_with_an_expiry() -> None:
    store = FakeStore()

    stamp = heartbeat.run_heartbeat(store, now=1_700_000_000.9)

    assert stamp == 1_700_000_000
    assert store.written == [("heartbeat:beat", "1700000000", heartbeat.HEARTBEAT_TTL_SECONDS)]


def test_the_key_outlives_several_missed_pulses_but_not_a_stall() -> None:
    assert heartbeat.HEARTBEAT_TTL_SECONDS == 5 * HEARTBEAT_INTERVAL_SECONDS
    assert heartbeat.HEARTBEAT_TTL_SECONDS > 2 * HEARTBEAT_INTERVAL_SECONDS


def test_beat_sends_it_every_minute_and_drops_a_stale_one() -> None:
    entry = build_config(settings_with())["beat_schedule"]["beat-heartbeat"]

    assert entry["task"] == "beat_heartbeat"
    assert entry["schedule"] == 60.0
    assert entry["options"] == {"expires": 60}


def test_the_task_writes_through_the_current_store(monkeypatch: pytest.MonkeyPatch) -> None:
    store = FakeStore()
    monkeypatch.setattr(heartbeat, "current_store", lambda: store)

    heartbeat.beat_heartbeat()

    assert [key for key, _, _ in store.written] == ["heartbeat:beat"]


def test_the_task_runs_on_the_main_queue_where_the_model_is_never_loaded() -> None:
    routes = build_config(settings_with())["task_routes"]

    assert "beat_heartbeat" not in routes


def test_the_health_script_reads_the_key_the_task_writes() -> None:
    script = (ROOT / "deploy" / "health-check.sh").read_text(encoding="utf-8")

    assert f"exists {heartbeat.HEARTBEAT_KEY}" in script
