from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.rate_limit import RateLimiter
from app.core.request_id import add_request_ids
from app.routers import (
    applications,
    auth,
    cv,
    health,
    jobs,
    matches,
    preferences,
    profile,
    sources,
    users,
)

API_V1_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app (the "app factory" pattern).

    Importing this module builds nothing; Uvicorn calls the factory itself:
    `uvicorn app.main:create_app --factory`. Tests call it too, so each gets a fresh app.

    `settings` is only for construction-time wiring (CORS, logging); request handlers get
    theirs through `Depends(get_settings)`, which tests replace via `app.dependency_overrides`.
    """
    settings = settings or get_settings()
    setup_logging(settings.env)

    # In production the interactive docs and the schema are not served: a public site has no need
    # to show every route. `app.openapi()` still works in code, which scripts/export_openapi uses.
    docs_enabled = settings.env != "production"
    app = FastAPI(
        title="Remote Job Radar",
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    # allow_credentials stays False (the default): auth will use an Authorization header, not
    # cookies, and browsers reject credentials combined with a wildcard origin anyway.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    add_request_ids(app)  # after CORS, so it wraps it: preflight answers get an ID too
    # Each limiter holds the numbers of one limit. Attempts are counted in Redis, and in the
    # limiter's own memory while Redis is unavailable (app/core/rate_limit.py).
    app.state.auth_rate_limiter = RateLimiter(
        settings.auth_rate_limit_attempts, settings.auth_rate_limit_window_seconds
    )
    app.state.login_failure_limiter = RateLimiter(
        settings.login_failure_limit_attempts, settings.login_failure_limit_window_seconds
    )
    app.state.sync_rate_limiter = RateLimiter(
        settings.sync_rate_limit_attempts, settings.sync_rate_limit_window_seconds
    )
    # Retrying an extraction is limited like a sync (the same numbers) but counted separately.
    app.state.extract_rate_limiter = RateLimiter(
        settings.sync_rate_limit_attempts, settings.sync_rate_limit_window_seconds
    )
    # Manual re-scores: the same numbers as a sync, a bucket of their own.
    app.state.rescore_rate_limiter = RateLimiter(
        settings.sync_rate_limit_attempts, settings.sync_rate_limit_window_seconds
    )
    # Every other write of a user (sources, applications, preferences, skills, profile).
    app.state.write_rate_limiter = RateLimiter(
        settings.write_rate_limit_attempts, settings.write_rate_limit_window_seconds
    )
    # CV uploads: their own bucket, counted per user.
    app.state.cv_rate_limiter = RateLimiter(
        settings.cv_rate_limit_attempts, settings.cv_rate_limit_window_seconds
    )
    # Account emails to one address (confirmation, reset, "someone tried to sign up"): counted per
    # address, not per visitor.
    app.state.email_request_limiter = RateLimiter(
        settings.email_request_limit_attempts, settings.email_request_limit_window_seconds
    )
    app.include_router(health.router, prefix=API_V1_PREFIX)
    app.include_router(auth.router, prefix=API_V1_PREFIX)
    app.include_router(users.router, prefix=API_V1_PREFIX)
    app.include_router(sources.router, prefix=API_V1_PREFIX)
    app.include_router(jobs.router, prefix=API_V1_PREFIX)
    app.include_router(cv.router, prefix=API_V1_PREFIX)
    app.include_router(preferences.router, prefix=API_V1_PREFIX)
    app.include_router(profile.router, prefix=API_V1_PREFIX)
    app.include_router(matches.router, prefix=API_V1_PREFIX)
    app.include_router(applications.router, prefix=API_V1_PREFIX)
    return app
