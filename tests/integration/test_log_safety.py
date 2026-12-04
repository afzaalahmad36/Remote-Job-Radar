"""Real Postgres errors that quote the values: none of it may reach a log line.

The engine here shows parameters on purpose: the formatter alone has to be enough, because the
database's own message quotes the row whatever the engine does.
"""

import json
import logging
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.logging import JsonFormatter

CANARY = "CANARY-5e2a-private-text"
SETUP = (
    "CREATE TEMP TABLE leak_check (a text CONSTRAINT leak_check_short CHECK (char_length(a) < 5))",
    "CREATE TEMP TABLE leak_unique (a text CONSTRAINT leak_unique_a UNIQUE)",
    "CREATE TYPE pg_temp.leak_colour AS ENUM ('red')",
)


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        # "Failing row contains (...)"
        ("INSERT INTO leak_check (a) VALUES (:v)", "constraint_name leak_check_short"),
        # "Key (a)=(...) already exists."
        ("INSERT INTO leak_unique (a) VALUES (:v), (:v)", "constraint_name leak_unique_a"),
        # 'invalid input value for enum ...: "..."'
        ("SELECT CAST(CAST(:v AS text) AS pg_temp.leak_colour)", "sqlstate 22P02"),
    ],
    ids=["check", "unique", "enum"],
)
async def test_a_database_error_is_logged_without_the_values(
    test_database_url: str, statement: str, expected: str
) -> None:
    engine = create_async_engine(test_database_url, poolclass=NullPool, hide_parameters=False)
    line = ""
    try:
        async with engine.connect() as connection:
            for command in SETUP:
                await connection.execute(text(command))
            try:
                await connection.execute(text(statement), {"v": CANARY})
            except DBAPIError as error:
                assert CANARY in str(error)  # the message really does quote it
                record = logging.LogRecord(
                    "app.test", logging.ERROR, __file__, 1, "write failed", (), sys.exc_info()
                )
                line = JsonFormatter().format(record)
    finally:
        await engine.dispose()

    assert line, "the statement was expected to fail"
    assert CANARY not in line
    assert expected in json.loads(line)["exception"]
