from fastapi import APIRouter, Depends

from app.api_deps import CurrentUserDep, MatchQueueDep, SessionDep, rate_limit_write
from app.schemas.preferences import PreferencesRead, PreferencesWrite
from app.services import match_status_service, preferences_service

router = APIRouter(prefix="/preferences", tags=["preferences"])


def _empty() -> PreferencesRead:
    return PreferencesRead(
        seniority_levels=[],
        remote_policies=[],
        min_salary=None,
        salary_currency=None,
        salary_period=None,
        notes=None,
    )


@router.get("")
async def get_preferences(user: CurrentUserDep, session: SessionDep) -> PreferencesRead:
    """Your saved preferences, or empty ones (`updated_at` is null) if you never saved any."""
    saved = await preferences_service.get_preferences(session, user.id)
    return PreferencesRead.model_validate(saved) if saved else _empty()


@router.put("", dependencies=[Depends(rate_limit_write)])
async def put_preferences(
    body: PreferencesWrite, user: CurrentUserDep, session: SessionDep, match_queue: MatchQueueDep
) -> PreferencesRead:
    """Save your preferences. The body replaces what was stored: a field left out is cleared.
    Your matches are scored again in the background."""
    saved = await preferences_service.save_preferences(session, user.id, body)
    await match_status_service.publish_request(match_queue, user.id)
    return PreferencesRead.model_validate(saved)
