"""How much one user may own. One small object, so a service takes a single argument.

The defaults here are also the settings' defaults (app/core/config.py). A function that is called
without `quotas` therefore uses these, never "no limit": forgetting to pass them is safe.

Lowering a limit never deletes anything: it only stops new data from being added.
"""

from dataclasses import dataclass

DEFAULT_MAX_SOURCES = 20
DEFAULT_MAX_APPLICATIONS = 1_000
# About 3 KB of text a post on average, 20 KB at worst: this is tens of MB per user, not a GB.
DEFAULT_MAX_JOBS = 5_000


@dataclass(frozen=True)
class Quotas:
    max_sources: int = DEFAULT_MAX_SOURCES
    max_applications: int = DEFAULT_MAX_APPLICATIONS
    max_jobs: int = DEFAULT_MAX_JOBS


DEFAULT_QUOTAS = Quotas()
