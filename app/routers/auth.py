from fastapi import APIRouter, Depends, Response, status

from app.api_deps import (
    AccountMailQueueDep,
    EmailRequestLimitDep,
    SessionDep,
    SettingsDep,
    SignInLimitDep,
    rate_limit_auth,
    require_registration_open,
)
from app.core.exceptions import EmailUnavailableError
from app.schemas.auth import (
    CheckYourEmail,
    EmailRequest,
    LoginCreate,
    PasswordReset,
    RefreshCreate,
    TokenOut,
    TokenRedeem,
    UserCreate,
    UserRead,
)
from app.services import account_recovery_service, auth_service
from app.services.auth_service import TokenPair

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(rate_limit_auth)])


def _token_out(pair: TokenPair) -> TokenOut:
    return TokenOut(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_in=pair.expires_in,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_202_ACCEPTED: {"model": CheckYourEmail}},
    dependencies=[Depends(require_registration_open)],
)
async def register(
    body: UserCreate,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    queue: AccountMailQueueDep,
    mail_limit: EmailRequestLimitDep,
) -> UserRead | CheckYourEmail:
    """Without email set up: create the account (confirmed) and answer 201 with it. With email
    set up: answer 202 `check_your_email` and nothing else, the same for a new address and one
    that has an account, and let the mailbox hold the real news."""
    if not settings.email_enabled:
        user = await auth_service.register_user(session, body.email, body.password)
        return UserRead.model_validate(user)
    await mail_limit(body.email)  # before anything is looked up: 429 for every address alike
    await account_recovery_service.sign_up(session, queue, body.email, body.password)
    response.status_code = status.HTTP_202_ACCEPTED
    return CheckYourEmail()


@router.post("/login")
async def login(
    body: LoginCreate, session: SessionDep, settings: SettingsDep, sign_in_limit: SignInLimitDep
) -> TokenOut:
    async with sign_in_limit(body.email):  # 429 once the account has failed too often
        pair = await auth_service.login(session, settings, body.email, body.password)
    return _token_out(pair)


@router.post("/verify", status_code=status.HTTP_204_NO_CONTENT)
async def verify_email(body: TokenRedeem, session: SessionDep, settings: SettingsDep) -> Response:
    """Confirm an address with the token from the link in its email: 204, or 400 `invalid_token`
    (the same for every reason a token can be wrong)."""
    await account_recovery_service.verify_email(session, settings, body.token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
async def resend_verification(
    body: EmailRequest,
    session: SessionDep,
    settings: SettingsDep,
    queue: AccountMailQueueDep,
    mail_limit: EmailRequestLimitDep,
) -> CheckYourEmail:
    """Send the confirmation link again. Always 202: whether the address has an unconfirmed
    account is not told. With email off there is nothing to resend and nothing is sent."""
    if settings.email_enabled:
        await mail_limit(body.email)
        await account_recovery_service.request_verification(session, queue, body.email)
    return CheckYourEmail()


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    body: EmailRequest,
    session: SessionDep,
    settings: SettingsDep,
    queue: AccountMailQueueDep,
    mail_limit: EmailRequestLimitDep,
) -> CheckYourEmail:
    """Send a password reset link. Always 202 when email is set up, whatever the address; 503
    `email_unavailable` when it is not (which says nothing about any account)."""
    if not settings.email_enabled:
        raise EmailUnavailableError
    await mail_limit(body.email)
    await account_recovery_service.request_reset(session, queue, body.email)
    return CheckYourEmail()


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    body: PasswordReset, session: SessionDep, settings: SettingsDep
) -> Response:
    """Choose a new password with the token from a reset email. Every session of the account ends.
    204, or 400 `invalid_token`."""
    await account_recovery_service.reset_password(session, settings, body.token, body.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/refresh")
async def refresh(body: RefreshCreate, session: SessionDep, settings: SettingsDep) -> TokenOut:
    return _token_out(await auth_service.refresh_tokens(session, settings, body.refresh_token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshCreate, session: SessionDep) -> Response:
    await auth_service.logout(session, body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
