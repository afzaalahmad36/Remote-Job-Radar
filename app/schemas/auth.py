import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field


def _normalize_email(value: Any) -> Any:
    """Strip and lowercase before validation, so "  Ann@Example.COM " is "ann@example.com".

    Every email is stored lowercase, so the unique constraint on `users.email` is effectively
    case-insensitive and no extra database index is needed.
    """
    return value.strip().lower() if isinstance(value, str) else value


# EmailStr checks the format; the BeforeValidator runs first and normalizes the raw input.
NormalizedEmail = Annotated[EmailStr, BeforeValidator(_normalize_email)]
# The upper bound matters: argon2 hashes whatever it is given, so unbounded input is a DoS risk.
Password = Annotated[str, Field(min_length=8, max_length=128)]


class UserCreate(BaseModel):
    email: NormalizedEmail
    password: Password


class LoginCreate(BaseModel):
    email: NormalizedEmail
    # No length rules on login: a wrong password should be a 401, not a 422 that hints at rules.
    password: Annotated[str, Field(max_length=128)]


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # No rules on the current one: a wrong guess is a 403, not a 422 that hints at them.
    current_password: Annotated[str, Field(max_length=128)]
    new_password: Password


class AccountDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Annotated[str, Field(max_length=128)]


class EmailRequest(BaseModel):
    """Resend a confirmation link, or ask for a password reset: just the address."""

    model_config = ConfigDict(extra="forbid")

    email: NormalizedEmail


class TokenRedeem(BaseModel):
    """The token from the link in an email (`verify`, `reset-password`)."""

    model_config = ConfigDict(extra="forbid")

    # A real token is 65 characters; the bound only keeps a huge body away from the parser.
    token: Annotated[str, Field(max_length=200)]


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, Field(max_length=200)]
    new_password: Password


class CheckYourEmail(BaseModel):
    """The one answer of sign-up (with email on), resend and forgot: the same for an address that
    has an account and one that has not, so it cannot be used to find out which exist."""

    status: Literal["check_your_email"] = "check_your_email"


class RefreshCreate(BaseModel):
    refresh_token: Annotated[str, Field(max_length=256)]


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds until the access token expires


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # allows UserRead.model_validate(orm_user)

    id: uuid.UUID
    email: str
    created_at: datetime
