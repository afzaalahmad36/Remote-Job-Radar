"""The log formatter: one JSON object per line, and never the text of an exception."""

import ast
import io
import json
import logging
import logging.config
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from celery import Celery
from celery.app.trace import build_tracer
from celery.signals import setup_logging as celery_setup_logging
from uvicorn.config import LOGGING_CONFIG

import app.tasks.celery_app  # noqa: F401  (importing it connects the logging signal)
from app.core.logging import JsonFormatter, safe_traceback, setup_logging

ROOT = Path(__file__).resolve().parent.parent.parent
CANARY = "CANARY-7c1d-secret-value"
TOUCHED = ("", "uvicorn", "uvicorn.error", "uvicorn.access")


@pytest.fixture
def restored_logging() -> Iterator[None]:
    """These tests reconfigure global loggers: put them back as they were."""
    before = {
        name: (lg.handlers[:], lg.level, lg.propagate)
        for name, lg in ((n, logging.getLogger(n)) for n in TOUCHED)
    }
    yield
    for name, (handlers, level, propagate) in before.items():
        logger = logging.getLogger(name)
        logger.handlers, logger.propagate = handlers, propagate
        logger.setLevel(level)


def capture() -> io.StringIO:
    """After `setup_logging`: send the one root handler to a buffer."""
    stream = io.StringIO()
    handler = logging.getLogger().handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)
    return stream


def formatted(msg: object, args: object = (), exc: bool = False, name: str = "app.test") -> str:
    record = logging.LogRecord(
        name,
        logging.ERROR,
        __file__,
        1,
        msg,  # type: ignore[arg-type]
        args,  # type: ignore[arg-type]
        sys.exc_info() if exc else None,
    )
    return JsonFormatter().format(record)


def test_the_celery_logging_setup_needs_no_settings(
    restored_logging: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worker with a broken configuration must still not fall back to unsafe logging."""

    def broken() -> None:
        raise AssertionError("logging must not read the settings")

    monkeypatch.setattr("app.tasks.celery_app.get_settings", broken)
    logging.getLogger().handlers = []

    celery_setup_logging.send(sender=None, loglevel=None)

    assert isinstance(logging.getLogger().handlers[0].formatter, JsonFormatter)
    assert logging.getLogger().level == logging.INFO


def raise_with_causes() -> None:
    try:
        try:
            raise KeyError(CANARY)
        except KeyError as error:
            raise RuntimeError(f"while saving {CANARY}") from error
    except RuntimeError:
        raise ValueError(CANARY)  # noqa: B904  (an implicit context, on purpose)


def test_json_formatter_outputs_one_json_object() -> None:
    payload = json.loads(formatted("hello %s", ("world",)))

    assert payload["message"] == "hello world"
    assert payload["level"] == "ERROR"
    assert payload["logger"] == "app.test"
    assert "time" in payload and "exception" not in payload


def test_a_traceback_names_the_types_and_places_but_no_message() -> None:
    try:
        raise_with_causes()
    except ValueError:
        line = formatted("failed", exc=True)

    shown = json.loads(line)["exception"]
    assert CANARY not in line.replace("raise KeyError(CANARY)", "")  # source code may name it
    for expected in ("builtins.ValueError", "builtins.RuntimeError", "builtins.KeyError"):
        assert expected in shown
    assert shown.count("caused by ") == 2
    assert "raise_with_causes" in shown and "test_logging.py" in shown


def test_a_group_of_errors_hides_every_message() -> None:
    try:
        raise ExceptionGroup(CANARY, [ValueError(CANARY), TypeError(CANARY)])
    except ExceptionGroup:
        line = formatted("failed", exc=True)

    assert CANARY not in line
    assert "builtins.ValueError" in line and "builtins.TypeError" in line


def test_errors_that_point_back_at_each_other_end() -> None:
    member = ValueError(CANARY)
    group = ExceptionGroup(CANARY, [member])
    member.__context__ = group  # a cycle through a group
    first, second = TypeError(CANARY), KeyError(CANARY)
    first.__cause__, second.__cause__ = second, first  # and a plain one

    for error in (group, first):
        shown = safe_traceback(error)

        assert CANARY not in shown
        assert len(shown.splitlines()) <= 2


def test_a_huge_group_is_cut_short() -> None:
    shown = safe_traceback(ExceptionGroup("many", [ValueError(str(n)) for n in range(500)]))

    assert shown.count("in the group: ") == 19


@pytest.mark.parametrize(
    ("msg", "args"),
    [
        ("saving failed: %s", (ValueError(CANARY),)),
        ("saving failed: %r (%d)", (ValueError(CANARY), 3)),
        ("%(what)s failed: %(error)s", ({"what": "saving", "error": ValueError(CANARY)},)),
        (ValueError(CANARY), ()),
    ],
)
def test_an_exception_passed_as_a_message_or_argument_becomes_its_type(
    msg: object, args: tuple[object, ...]
) -> None:
    line = formatted(msg, args)

    assert CANARY not in line
    assert "builtins.ValueError" in line


def test_uvicorns_own_error_lines_go_through_the_formatter(restored_logging: None) -> None:
    logging.config.dictConfig(LOGGING_CONFIG)  # what `uvicorn` does before it builds the app
    setup_logging("production")
    stream = capture()

    try:
        raise ValueError(CANARY)
    except ValueError:
        logging.getLogger("uvicorn.error").exception("Exception in ASGI application")
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "ip", "GET", "/x", "1.1", 200
    )

    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert [line["logger"] for line in lines] == ["uvicorn.error", "uvicorn.access"]
    assert "builtins.ValueError" in lines[0]["exception"]
    assert CANARY not in stream.getvalue()


def test_a_failing_celery_task_is_logged_without_its_message(restored_logging: None) -> None:
    celery_setup_logging.send(sender=None, loglevel=logging.INFO)  # what a worker does at start
    stream = capture()
    throwaway = Celery("logging-test", broker="memory://", set_as_current=False)

    @throwaway.task(name="explode", shared=False)  # not on the real app
    def explode() -> None:
        raise ValueError(CANARY)

    tracer = build_tracer("explode", explode, app=throwaway, eager=False, propagate=False)
    tracer("task-1", (), {}, {"id": "task-1"})

    output = stream.getvalue()
    assert "explode" in output and "builtins.ValueError" in output
    assert CANARY not in output.replace("raise ValueError(CANARY)", "")


def test_celery_keeps_the_level_it_was_started_with(restored_logging: None) -> None:
    celery_setup_logging.send(sender=None, loglevel=logging.WARNING)

    assert logging.getLogger().level == logging.WARNING
    assert isinstance(logging.getLogger().handlers[0].formatter, JsonFormatter)


def test_every_database_engine_hides_query_parameters() -> None:
    without = []
    found = 0
    for folder in ("app", "scripts", "migrations"):
        for path in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                if getattr(node.func, "id", None) != "create_async_engine":
                    continue
                found += 1
                # Either written out, or taken from engine_options(...), which sets it (checked
                # in tests/unit/test_engine_options.py).
                hidden = any(
                    (
                        k.arg == "hide_parameters"
                        and isinstance(k.value, ast.Constant)
                        and k.value.value is True
                    )
                    or (
                        k.arg is None
                        and isinstance(k.value, ast.Call)
                        and getattr(k.value.func, "id", None) == "engine_options"
                    )
                    for k in node.keywords
                )
                if not hidden:
                    without.append(str(path.relative_to(ROOT)))

    assert found >= 5
    assert without == []
