from fastapi import APIRouter, Response, status

from app.api_deps import CurrentUserDep, SessionDep, SignInLimitDep
from app.schemas.auth import AccountDelete, PasswordChange, UserRead
from app.services import account_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
async def read_me(user: CurrentUserDep) -> UserRead:
    return UserRead.model_validate(user)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChange,
    user: CurrentUserDep,
    session: SessionDep,
    sign_in_limit: SignInLimitDep,
) -> Response:
    """Change your password. Every session you have, this one included, ends: sign in again.

    A wrong `current_password` is a 403 `wrong_password` (not a 401) and counts against the same
    limit as failed sign-ins (429 `rate_limited` once it is used up).
    """
    async with sign_in_limit(user.email):
        await account_service.change_password(
            session, user, body.current_password, body.new_password
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    body: AccountDelete,
    user: CurrentUserDep,
    session: SessionDep,
    sign_in_limit: SignInLimitDep,
) -> Response:
    """Delete your account and everything it owns (sources, jobs, CV, preferences, matches,
    applications), for good. Needs your password. Backups made earlier keep a copy until they
    expire."""
    async with sign_in_limit(user.email):
        await account_service.delete_account(session, user, body.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
