"""Can this instance do its work right now? One yes or no per thing it depends on.

Only yes or no: the reason a check failed can name hosts and users, so it is never returned, and
the log gets the exception's type alone.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# A dependency that has not answered by then counts as down. Short: a probe must not pile up.
CHECK_TIMEOUT_SECONDS = 2.0

Check = Callable[[], Awaitable[None]]  # returns if the dependency answers, raises otherwise


def database_check(session: AsyncSession) -> Check:
    async def check() -> None:
        await session.execute(text("SELECT 1"))

    return check


async def run_checks(
    checks: Mapping[str, Check], deadline_seconds: float = CHECK_TIMEOUT_SECONDS
) -> dict[str, bool]:
    """Run the checks side by side, each with its own deadline. Never raises for a failed one."""

    async def passes(name: str, check: Check) -> bool:
        try:
            await asyncio.wait_for(check(), deadline_seconds)
        # Whatever went wrong, the answer is the same: not ready. (Cancellation is not caught.)
        except Exception as error:
            logger.warning("Readiness check %s failed: %s", name, type(error).__name__)
            return False
        return True

    results = await asyncio.gather(*(passes(name, check) for name, check in checks.items()))
    return dict(zip(checks, results, strict=True))
