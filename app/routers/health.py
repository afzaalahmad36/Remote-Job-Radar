from fastapi import APIRouter

from app.api_deps import RedisCheckDep, SessionDep, SettingsDep
from app.core.exceptions import NotReadyError
from app.schemas.health import HealthOut, ReadinessChecksOut, ReadinessOut
from app.services import readiness

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health(settings: SettingsDep) -> HealthOut:
    """Liveness check: returns 200 if the app is up. It asks nothing else: use `/health/ready`
    for that, and never restart the process because a dependency is down."""
    return HealthOut(status="ok", env=settings.env)


@router.get("/ready", responses={503: {"description": "A dependency does not answer."}})
async def ready(session: SessionDep, redis_check: RedisCheckDep) -> ReadinessOut:
    """Readiness check: 200 if the database and Redis answer within 2 seconds each, otherwise 503
    `not_ready`. Both bodies carry `checks`, one `ok` or `unavailable` each, and nothing else: no
    reason, host or version. No login needed."""
    results = await readiness.run_checks(
        {"database": readiness.database_check(session), "redis": redis_check}
    )
    states = {name: "ok" if passed else "unavailable" for name, passed in results.items()}
    if not all(results.values()):
        raise NotReadyError(states)
    return ReadinessOut(status="ready", checks=ReadinessChecksOut.model_validate(states))
