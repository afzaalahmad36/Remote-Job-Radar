"""Structured logging that cannot quote data.

An exception's message is never written. It often repeats the values that caused it: SQLAlchemy
adds the query parameters, and Postgres itself says `Failing row contains (...)`, which for a CV
or an application is the user's own text. What is logged instead is the exception's type, where it
happened (file, line, source line of the code) and, for a database error, the SQLSTATE and the
names of the constraint, table and column. Those are identifiers, never values.
"""

import json
import logging
import traceback
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

# The ID of the HTTP request being handled, if any (set by app/core/request_id.py). A context
# variable is like a global, but each asyncio task sees its own value.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Loggers that bring their own handlers; ours must be the only one that writes.
_FOREIGN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")
# What a Postgres error may tell us about itself without quoting any value.
_SAFE_DB_FIELDS = ("sqlstate", "constraint_name", "table_name", "column_name")
_MAX_ERRORS = 20  # exceptions shown for one record: causes and members of groups together


def exception_name(error: BaseException) -> str:
    kind = type(error)
    return f"{kind.__module__}.{kind.__qualname__}"


def _describe(error: BaseException) -> str:
    """The type, and the database identifiers if it carries any. Never `str(error)`."""
    found = []
    for name in _SAFE_DB_FIELDS:
        value = getattr(error, name, None)
        if isinstance(value, str) and value:
            found.append(f"{name} {value}")
    return exception_name(error) + (f" ({', '.join(found)})" if found else "")


def safe_traceback(error: BaseException, trace: TracebackType | None = None) -> str:
    """The traceback of an exception and of what caused it, without any message."""
    return _chain(error, trace or error.__traceback__, set())


def _chain(error: BaseException, frames: TracebackType | None, seen: set[int]) -> str:
    """`seen` is shared by the whole record: a member of a group can point back to its group, and
    that must end here and not recurse for ever."""
    blocks: list[str] = []
    current: BaseException | None = error
    while current is not None and id(current) not in seen and len(seen) < _MAX_ERRORS:
        seen.add(id(current))
        lines = [_describe(current)]
        lines += (line.rstrip("\n") for line in traceback.format_list(traceback.extract_tb(frames)))
        if isinstance(current, BaseExceptionGroup):
            for member in current.exceptions:
                if id(member) not in seen and len(seen) < _MAX_ERRORS:
                    lines.append("in the group: " + _chain(member, member.__traceback__, seen))
        blocks.append("\n".join(lines))
        if current.__cause__ is not None:
            current = current.__cause__
        else:
            current = None if current.__suppress_context__ else current.__context__
        frames = current.__traceback__ if current is not None else None
    return "\ncaused by ".join(blocks)


def _without_error_text(value: object) -> object:
    return exception_name(value) if isinstance(value, BaseException) else value


def _safe_message(record: logging.LogRecord) -> str:
    """`record.getMessage()`, except that no exception is ever turned into text."""
    if isinstance(record.msg, BaseException):
        return exception_name(record.msg)
    args: Any = record.args
    if isinstance(args, Mapping):
        args = {key: _without_error_text(value) for key, value in args.items()}
        # Celery's task failure and retry lines arrive with the exception already turned into
        # text (`exc`), so it is replaced by the type from the record, if there is one.
        if record.name.startswith("celery.") and "exc" in args:
            error = record.exc_info[1] if record.exc_info else None
            args["exc"] = exception_name(error) if error else "(error text withheld)"
    elif isinstance(args, tuple):
        args = tuple(_without_error_text(value) for value in args)
    return str(record.msg) % args if args else str(record.msg)


class JsonFormatter(logging.Formatter):
    """Format each log record as one JSON object per line (easy to search in log tools)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str] = {
            "time": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _safe_message(record),
        }
        if request_id := request_id_var.get():
            payload["request_id"] = request_id
        if record.exc_info and record.exc_info[1] is not None:
            payload["exception"] = safe_traceback(record.exc_info[1], record.exc_info[2])
        return json.dumps(payload)


def setup_logging(env: str, level: int | str | None = None) -> None:
    """Send all logs to stdout as JSON; DEBUG in development, INFO elsewhere, unless `level`.

    Uvicorn's own handlers are removed, so its lines (and the tracebacks of unhandled errors) go
    through the formatter above.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]  # replace, so calling this twice doesn't duplicate lines
    root.setLevel(level or (logging.DEBUG if env == "development" else logging.INFO))
    for name in _FOREIGN_LOGGERS:
        foreign = logging.getLogger(name)
        foreign.handlers = []
        foreign.propagate = True
