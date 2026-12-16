import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import exception_name

logger = logging.getLogger(__name__)


class DomainError(Exception):
    """Base class for business-rule errors raised by services.

    Services never import FastAPI, so they raise these instead of HTTP errors. Subclasses set
    `status_code` and `code`; the handler below turns them into the API error shape.
    """

    status_code: int = 400
    code: str = "domain_error"

    def __init__(
        self,
        detail: str,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.headers = headers
        # Extra JSON fields next to `detail` and `code`, for the few errors that name something
        # the client needs (for example the id of the application that already exists).
        self.extra = extra


class AuthenticationError(DomainError):
    """The caller is not who they claim to be (bad credentials, missing or invalid token)."""

    status_code = 401
    code = "authentication_failed"

    def __init__(self, detail: str) -> None:
        super().__init__(detail, headers={"WWW-Authenticate": "Bearer"})


class WrongPasswordError(AuthenticationError):
    """The signed-in user gave the wrong current password (to change it, or to delete the account).

    An AuthenticationError, so the failed-sign-in limiter counts it, but a **403**, not a 401, and
    without `WWW-Authenticate`: the web app treats a 401 as "the session is over" and would sign
    the user out for a typo.
    """

    status_code = 403
    code = "wrong_password"

    def __init__(self) -> None:
        DomainError.__init__(self, "The password is not correct.")


class PasswordUnchangedError(DomainError):
    """The new password is the current one."""

    status_code = 422
    code = "password_unchanged"


class RegistrationClosedError(DomainError):
    """Sign-up is switched off (REGISTRATION_ENABLED=false). The same answer for every request."""

    status_code = 403
    code = "registration_closed"


class InvalidTokenError(DomainError):
    """A link from an account email is wrong, used, or expired. ONE answer for every reason, so
    the response says nothing about which."""

    status_code = 400
    code = "invalid_token"

    def __init__(self) -> None:
        super().__init__("This link is not valid or has expired. Ask for a new one.")


class EmailNotVerifiedError(DomainError):
    """The password was right, but the address was never confirmed. Only raised after the password
    check, so it cannot be used to find out which addresses have an account. A **403**, not a 401
    (the web proxy treats any 401 as an ended session), and not an AuthenticationError, so the
    failed-sign-in limiter does not count it."""

    status_code = 403
    code = "email_not_verified"

    def __init__(self) -> None:
        super().__init__("Confirm your email address first. We sent you a link.")


class EmailUnavailableError(DomainError):
    """Email is not set up on this server (EMAIL_PROVIDER=none), so a reset link cannot be sent.
    Says nothing about any account."""

    status_code = 503
    code = "email_unavailable"

    def __init__(self) -> None:
        super().__init__("Email is not set up on this server, so a reset link cannot be sent.")


class NotFoundError(DomainError):
    """Also used for rows that exist but belong to someone else: 404, never 403, so the API
    does not reveal which ids exist."""

    status_code = 404
    code = "not_found"


class InvalidConfigError(DomainError):
    status_code = 422
    code = "invalid_config"


class ConflictError(DomainError):
    """The request clashes with existing data (e.g. an email that is already registered)."""

    status_code = 409
    code = "conflict"


class DuplicateSourceError(ConflictError):
    code = "duplicate_source"


class AlreadyTrackedError(ConflictError):
    """The user already tracks this job. The body carries the id of that application."""

    code = "already_tracked"

    def __init__(self, application_id: uuid.UUID) -> None:
        super().__init__(
            "You already track this job.", extra={"application_id": str(application_id)}
        )


class QuotaExceededError(ConflictError):
    """The user already owns as many of something as is allowed. The body names which one and
    the limit (`quota`, `limit`), so a client can say so. Nothing is deleted to make room."""

    code = "quota_exceeded"

    def __init__(self, quota: str, limit: int, noun: str) -> None:
        super().__init__(
            f"You have reached the limit of {limit} {noun}. Delete one to add another.",
            extra={"quota": quota, "limit": limit},
        )


class NotRetryableError(ConflictError):
    """The job is not in a state a retry can change (it is not failed and not skipped)."""

    code = "not_retryable"


class RetriesExhaustedError(ConflictError):
    """The job has already been retried as often as allowed."""

    code = "retries_exhausted"


class CvTooLargeError(DomainError):
    """The uploaded CV is bigger than the byte limit."""

    status_code = 413
    code = "cv_too_large"


class CvUnsupportedTypeError(DomainError):
    """The upload is not a PDF or UTF-8 plain text."""

    status_code = 415
    code = "cv_unsupported_type"


class CvUnreadableError(DomainError):
    """The CV is the right type but cannot be used. The detail is always a fixed phrase chosen
    by the service, never text taken from the file or from a parser's error message."""

    status_code = 422
    code = "cv_unreadable"


class CvBusyError(DomainError):
    """Too many CVs are being read at this moment; trying again shortly will work."""

    status_code = 503
    code = "cv_busy"


class QueueUnavailableError(DomainError):
    """The background-job system (Redis) cannot be reached right now."""

    status_code = 503
    code = "queue_unavailable"


class NotReadyError(DomainError):
    """Something this instance depends on does not answer. `extra` says which."""

    status_code = 503
    code = "not_ready"

    def __init__(self, checks: dict[str, str]) -> None:
        super().__init__("The service is not ready.")
        self.extra = {"checks": checks}


class DatabaseUnavailableError(DomainError):
    """The database could not answer in time (down, overloaded, or a query ran too long).

    Not raised by services: `handle_database_failure` turns the driver's own errors into it, so
    the answer is a 503 the client can retry, not a bare 500.
    """

    status_code = 503
    code = "database_unavailable"

    def __init__(self) -> None:
        super().__init__("The database is not answering. Try again shortly.", {"Retry-After": "5"})


class RateLimitError(DomainError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            "Too many requests. Try again later.",
            headers={"Retry-After": str(retry_after_seconds)},
        )


def error_response(
    status_code: int,
    detail: Any,
    code: str,
    headers: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build the one error shape the whole API uses: {"detail": ..., "code": ...}, plus the
    `extra` fields of the few errors that carry one (they can never replace those two)."""
    content = {**(extra or {}), "detail": detail, "code": code}
    return JSONResponse(status_code=status_code, content=content, headers=headers)


async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)  # narrows the type; Starlette passes a plain Exception
    return error_response(exc.status_code, exc.detail, exc.code, exc.headers, exc.extra)


async def handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    # Covers unknown routes (404), wrong methods (405) and any HTTPException raised in routers.
    assert isinstance(exc, StarletteHTTPException)
    return error_response(
        exc.status_code, exc.detail, f"http_{exc.status_code}", dict(exc.headers or {})
    )


async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return error_response(422, jsonable_errors(exc), "validation_error")


def jsonable_errors(exc: RequestValidationError) -> list[dict[str, Any]]:
    """Keep only the JSON-safe parts of each validation error (type, location, message)."""
    return [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]


# SQLSTATEs that mean "the database could not do this now", not "this statement is wrong":
# query cancelled by statement_timeout, idle-in-transaction timeout, server shutting down or
# restarting, too many connections, and connection failures.
_UNAVAILABLE_SQLSTATES = frozenset(
    {"57014", "25P03", "57P01", "57P02", "57P03", "53300", "08000", "08001", "08003", "08006"}
)
_DRIVER_PACKAGES = ("sqlalchemy", "asyncpg")


def is_database_unavailable(error: BaseException) -> bool:
    """Did this error come from the database being unreachable or too slow?

    A refused or timed-out connection reaches us as a plain `OSError`/`TimeoutError` (the driver
    does not wrap it), so those count only when the driver's own code is in the traceback: an
    `OSError` from anywhere else is a bug and stays a 500.
    """
    if isinstance(error, sa_exc.TimeoutError | sa_exc.InterfaceError | sa_exc.OperationalError):
        return True  # the pool ran dry, the connection broke, or it could not be made
    if isinstance(error, sa_exc.DBAPIError):
        return getattr(error.orig, "sqlstate", None) in _UNAVAILABLE_SQLSTATES
    if isinstance(error, OSError):  # includes TimeoutError and ConnectionError
        frames = error.__traceback__
        while frames is not None:
            if any(name in frames.tb_frame.f_code.co_filename for name in _DRIVER_PACKAGES):
                return True
            frames = frames.tb_next
    return False


async def handle_database_failure(request: Request, exc: Exception) -> JSONResponse:
    """503 for a database that did not answer; any other error goes on as the 500 it is."""
    if not is_database_unavailable(exc):
        raise exc
    # The type only: an exception's message can quote what was sent (app/core/logging.py).
    logger.warning("The database did not answer: %s", exception_name(exc))
    return await handle_domain_error(request, DatabaseUnavailableError())


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(sa_exc.SQLAlchemyError, handle_database_failure)
    app.add_exception_handler(OSError, handle_database_failure)
    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
