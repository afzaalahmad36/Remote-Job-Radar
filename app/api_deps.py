import hashlib
import hmac
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_address import client_address
from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError, RegistrationClosedError
from app.core.quotas import Quotas
from app.core.rate_limit import AttemptStore, counting_failures, enforce
from app.core.security import decode_access_claims
from app.core.url_safety import Resolver, system_resolver
from app.db.session import get_session
from app.models import User
from app.schemas.pagination import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, MAX_PAGE_OFFSET, PageParams
from app.services import auth_service
from app.services.account_recovery_service import AccountMailQueue
from app.services.embedding_service import CvEmbeddingQueue
from app.services.extraction_retry import ExtractionQueue
from app.services.match_status_service import MatchScoringQueue
from app.services.readiness import Check
from app.services.sync_service import TaskQueue
from app.tasks.locking import redis_job_locks_for, redis_locks_for
from app.tasks.queue import CeleryTaskQueue
from app.tasks.rate_limits import redis_attempt_store_for
from app.tasks.readiness import redis_check_for

# `Depends` is FastAPI's dependency injection: FastAPI calls get_settings() for each request
# and passes the result in. Tests can swap it via `app.dependency_overrides`.
# `Annotated[...]` bundles the type and the Depends so endpoints just write `settings: SettingsDep`.
SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]

# Reads "Authorization: Bearer <token>" and shows the Authorize button in the API docs.
# auto_error=False so a missing header reaches our code and gets our {detail, code} error shape.
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: SessionDep,
    settings: SettingsDep,
) -> User:
    """The logged-in user, from the access token. Raises 401 if absent, invalid or expired."""
    if credentials is None:
        raise AuthenticationError("Not authenticated")
    claims = decode_access_claims(credentials.credentials, settings.secret_key.get_secret_value())
    user = await auth_service.get_user(session, claims.user_id)
    if user is None:  # a valid token whose user has since been deleted
        raise AuthenticationError("Not authenticated")
    if user.password_changed_at is not None and claims.issued_at < int(
        user.password_changed_at.timestamp()
    ):
        # Issued before the last password change. Both are in whole seconds, so a token made in
        # the same second as the change, before it, is still accepted: a window of under a second.
        raise AuthenticationError("Not authenticated")
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def get_quotas(settings: SettingsDep) -> Quotas:
    """What one user may own; tests override it to use small numbers."""
    return settings.quotas


QuotasDep = Annotated[Quotas, Depends(get_quotas)]


def get_resolver() -> Resolver:
    """The DNS resolver used to check user-supplied URLs; tests override it so DNS is never hit."""
    return system_resolver


ResolverDep = Annotated[Resolver, Depends(get_resolver)]


def get_page_params(
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
) -> PageParams:
    """Reads and bounds `?limit=&offset=`; out-of-range values get a 422."""
    return PageParams(limit=limit, offset=offset)


PageDep = Annotated[PageParams, Depends(get_page_params)]


def get_task_queue(settings: SettingsDep) -> TaskQueue:
    """The background-job queue; tests override this so no broker is needed."""
    return CeleryTaskQueue(redis_locks_for(settings.redis_url))


QueueDep = Annotated[TaskQueue, Depends(get_task_queue)]


def get_extraction_queue(settings: SettingsDep) -> ExtractionQueue:
    """The same queue, seen from the extraction endpoint; tests override this too."""
    return CeleryTaskQueue(
        redis_locks_for(settings.redis_url), job_locks=redis_job_locks_for(settings.redis_url)
    )


ExtractionQueueDep = Annotated[ExtractionQueue, Depends(get_extraction_queue)]


def get_cv_embedding_queue(settings: SettingsDep) -> CvEmbeddingQueue:
    """The same queue, seen from the CV upload; tests override this too."""
    return CeleryTaskQueue(redis_locks_for(settings.redis_url))


CvEmbeddingQueueDep = Annotated[CvEmbeddingQueue, Depends(get_cv_embedding_queue)]


def get_match_queue(settings: SettingsDep) -> MatchScoringQueue:
    """The same queue, seen from the endpoints that change what a score reads; tests
    override it."""
    return CeleryTaskQueue(redis_locks_for(settings.redis_url))


MatchQueueDep = Annotated[MatchScoringQueue, Depends(get_match_queue)]


def get_redis_check(settings: SettingsDep) -> Check:
    """Does Redis answer? Tests override this."""
    return redis_check_for(settings.redis_url)


RedisCheckDep = Annotated[Check, Depends(get_redis_check)]


def get_attempt_store(settings: SettingsDep) -> AttemptStore:
    """Where rate-limit attempts are counted; tests override this."""
    return redis_attempt_store_for(settings.redis_url)


AttemptStoreDep = Annotated[AttemptStore, Depends(get_attempt_store)]


async def rate_limit_sync(request: Request, user: CurrentUserDep, store: AttemptStoreDep) -> None:
    """Limit manual syncs per user: each one makes outbound HTTP requests on the server."""
    await enforce(request.app.state.sync_rate_limiter, store, f"sync:{user.id}")


async def rate_limit_extract(
    request: Request, user: CurrentUserDep, store: AttemptStoreDep
) -> None:
    """Limit extraction retries per user, in a bucket of their own (not shared with syncs)."""
    await enforce(request.app.state.extract_rate_limiter, store, f"extract:{user.id}")


async def rate_limit_rescore(
    request: Request, user: CurrentUserDep, store: AttemptStoreDep
) -> None:
    """Limit manual re-scores per user, in a bucket of their own."""
    await enforce(request.app.state.rescore_rate_limiter, store, f"rescore:{user.id}")


async def rate_limit_cv(request: Request, user: CurrentUserDep, store: AttemptStoreDep) -> None:
    """Limit CV uploads per user: each PDF is read in a separate process."""
    await enforce(request.app.state.cv_rate_limiter, store, f"cv:{user.id}")


async def rate_limit_write(request: Request, user: CurrentUserDep, store: AttemptStoreDep) -> None:
    """Limit a user's writes to sources, applications, preferences and skills, in one bucket."""
    await enforce(request.app.state.write_rate_limiter, store, f"write:{user.id}")


def require_registration_open(settings: SettingsDep) -> None:
    """Refuse sign-up when it is closed. As a dependency it runs before the body is validated and
    before the database is touched, so the answer is the same whatever was sent: it cannot show
    whether an email is registered."""
    if not settings.registration_open:
        raise RegistrationClosedError("Registration is closed.")


async def rate_limit_auth(request: Request, settings: SettingsDep, store: AttemptStoreDep) -> None:
    """Limit each client IP per auth endpoint.

    The address is the connection's own, unless the web app's server names the visitor and proves
    itself with PROXY_SHARED_SECRET (app/core/client_address.py). Uvicorn must run with
    `--no-proxy-headers` (as the Dockerfile does), or it would rewrite the connection's address
    from a client-supplied X-Forwarded-For header and let anyone dodge the limit.
    """
    peer = request.client.host if request.client else "unknown"
    address = client_address(peer, request.headers, settings.proxy_shared_secret.get_secret_value())
    await enforce(request.app.state.auth_rate_limiter, store, f"{request.url.path}:{address}")


def _email_digest(secret: str, email: str) -> str:
    """What a rate-limit key holds instead of an address: an HMAC made with the app's secret, so
    the store never holds an address that could be read or guessed back."""
    return hmac.new(secret.encode(), email.encode(), hashlib.sha256).hexdigest()


SignInLimit = Callable[[str], AbstractAsyncContextManager[None]]


def get_sign_in_limit(
    request: Request, settings: SettingsDep, store: AttemptStoreDep
) -> SignInLimit:
    """Limit failed sign-ins per account, whatever address they come from (`rate_limit_auth`
    limits each address). The login endpoint wraps its work in `sign_in_limit(email)`.

    The key holds a digest of the email made with the app's secret, so the store never holds an
    address that could be read or guessed back. Unknown emails are counted like real ones, so the
    limit does not tell which accounts exist.
    """
    secret = settings.secret_key.get_secret_value()

    def limit(email: str) -> AbstractAsyncContextManager[None]:
        digest = _email_digest(secret, email)
        return counting_failures(
            request.app.state.login_failure_limiter, store, f"login-account:{digest}"
        )

    return limit


SignInLimitDep = Annotated[SignInLimit, Depends(get_sign_in_limit)]


EmailRequestLimit = Callable[[str], Awaitable[None]]


def get_email_request_limit(
    request: Request, settings: SettingsDep, store: AttemptStoreDep
) -> EmailRequestLimit:
    """Limit how many account emails ONE address can be sent in a window, whoever asks and from
    wherever (`rate_limit_auth` limits each asking address). The endpoints that send mail call
    `await limit(email)` before they look the address up, so an address with an account and one
    without are refused alike: 429 `rate_limited`. Every request counts, sent or not."""
    secret = settings.secret_key.get_secret_value()

    async def limit(email: str) -> None:
        digest = _email_digest(secret, email)
        await enforce(request.app.state.email_request_limiter, store, f"mail-to:{digest}")

    return limit


EmailRequestLimitDep = Annotated[EmailRequestLimit, Depends(get_email_request_limit)]


def get_account_mail_queue(settings: SettingsDep) -> AccountMailQueue:
    """The queue that sends account emails; tests override this so no broker is needed."""
    return CeleryTaskQueue(redis_locks_for(settings.redis_url))


AccountMailQueueDep = Annotated[AccountMailQueue, Depends(get_account_mail_queue)]
