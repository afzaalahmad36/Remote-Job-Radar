"""Time limits for database connections, chosen together in one place.

Without them a request waits on asyncpg's default 60 s connect timeout when the database is down,
and for ever on a query that never ends. They are constants, not settings: like the sweep interval
they are safety limits, not something to tune per deployment.

Two profiles, because the API and a Celery task have different budgets:
  * the API answers a person (the web server gives up after 10 s), so it fails fast;
  * a task may run up to its 60 s soft limit (app/tasks/celery_app.py), so its statements get that.

Migrations use neither: a schema change can legitimately take minutes (migrations/env.py).
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DbTimeouts:
    connect_seconds: float  # opening a connection (asyncpg `timeout`)
    statement_seconds: float  # one statement, enforced by the server (`statement_timeout`)
    idle_in_transaction_seconds: float  # a transaction left open doing nothing, ended by the server
    pool_wait_seconds: float | None  # waiting for a free pooled connection; None: no pool


API = DbTimeouts(
    connect_seconds=5,
    statement_seconds=15,
    idle_in_transaction_seconds=30,
    pool_wait_seconds=5,
)
TASK = DbTimeouts(
    connect_seconds=10,
    statement_seconds=60,  # the Celery soft time limit
    idle_in_transaction_seconds=120,
    pool_wait_seconds=None,  # a task uses NullPool
)


def engine_options(timeouts: DbTimeouts) -> dict[str, Any]:
    """Keyword arguments for `create_async_engine` that apply these limits.

    `command_timeout` is asyncpg's own client-side deadline for a call. It is set a little above
    the server's `statement_timeout`, so the server's clear "cancelled" answer normally comes
    first and the client-side one only catches a connection that has gone silent.
    """
    options: dict[str, Any] = {
        "hide_parameters": True,  # an error must not carry the query's values
        "connect_args": {
            "timeout": timeouts.connect_seconds,
            "command_timeout": timeouts.statement_seconds + 5,
            "server_settings": {
                # milliseconds, as Postgres wants them
                "statement_timeout": str(int(timeouts.statement_seconds * 1000)),
                "idle_in_transaction_session_timeout": str(
                    int(timeouts.idle_in_transaction_seconds * 1000)
                ),
            },
        },
    }
    if timeouts.pool_wait_seconds is not None:
        options["pool_timeout"] = timeouts.pool_wait_seconds
    return options
