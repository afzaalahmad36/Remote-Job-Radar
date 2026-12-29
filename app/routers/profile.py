from fastapi import APIRouter, Depends, status

from app.api_deps import CurrentUserDep, SessionDep, rate_limit_write
from app.schemas.profile import ProfileRead, ProfileWrite
from app.services import profile_service

# There is no profile id in the API, so a user can only ever reach their own.
router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("")
async def get_profile(user: CurrentUserDep, session: SessionDep) -> ProfileRead:
    """Your saved details for job forms, or empty ones (`updated_at` is null) before you save."""
    saved = await profile_service.get_profile(session, user.id)
    return ProfileRead.model_validate(saved) if saved else ProfileRead()


@router.put("", dependencies=[Depends(rate_limit_write)])
async def put_profile(body: ProfileWrite, user: CurrentUserDep, session: SessionDep) -> ProfileRead:
    """Save your details. The body replaces what was stored: a field left out is cleared,
    except `projects`, which then stay as they are (send an empty list to delete them). A link
    without `https://` gets it."""
    return ProfileRead.model_validate(await profile_service.save_profile(session, user.id, body))


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit_write)])
async def delete_profile(user: CurrentUserDep, session: SessionDep) -> None:
    """Delete your details (204, also when there were none)."""
    await profile_service.delete_profile(session, user.id)
