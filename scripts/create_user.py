"""Create or delete an account by hand, for a site where sign-up is closed.

Run by hand, never by app code or CI. It makes no network request. With `REGISTRATION_ENABLED=false`
the API refuses sign-up, so the owner makes the accounts here:

    uv run python -m scripts.create_user reviewer@example.com
    uv run python -m scripts.create_user reviewer@example.com --delete

Create: the account gets a random password, printed ONCE (it is not stored anywhere else, only its
argon2 hash is). An email that already has an account is refused and its password is not changed.

Delete: removes the account and everything it owns (sources, jobs, CV, matches, applications, ...)
through the database's cascade. It asks you to type the email first (`--yes` skips the question).
A deleted CV or application also stays in older database backups (docs/DEPLOYMENT.md).

Where it writes: a database named `jobradar`, on this machine. With `ENV=production` it refuses to
run at all unless you pass `--allow-production`, which also lifts the "this machine" rule (run it
inside the server's own container, next to its database). The name check always stays.
"""

import argparse
import asyncio
import secrets
import sys
from collections.abc import Callable, Sequence

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.models import User
from app.schemas.auth import NormalizedEmail
from app.services import auth_service
from scripts.db_guard import (
    ScriptError,
    database_target,
    ensure_reachable,
    local_database_target,
    writing_engine,
)

PASSWORD_BYTES = 12  # token_urlsafe(12) is 16 characters: above the API's minimum of 8
_EMAIL = TypeAdapter(NormalizedEmail)  # the same cleaning and checks as the sign-up request


def clean_email(raw: str) -> str:
    """The email as the API would store it (trimmed, lower case), or a ScriptError."""
    try:
        return str(_EMAIL.validate_python(raw))
    except ValidationError:  # its message would repeat what was typed
        raise ScriptError("that is not a valid email address") from None


def check_target(settings: Settings, *, allow_production: bool) -> str:
    """ "host:port/name" of the database this run may write to, or a ScriptError."""
    if settings.env == "production":
        if not allow_production:
            raise ScriptError(
                "refusing to run with ENV=production without --allow-production "
                "(this changes accounts on a live site)"
            )
        return database_target(settings.database_url)  # the name is still checked
    return local_database_target(settings.database_url)


async def create_user(factory: async_sessionmaker[AsyncSession], email: str) -> str:
    """Create the account and return its new random password (shown once by the caller)."""
    password = secrets.token_urlsafe(PASSWORD_BYTES)
    async with factory() as session:
        try:
            await auth_service.register_user(session, email, password)
        except ConflictError:
            raise ScriptError(
                "an account with this email already exists; its password was not changed"
            ) from None
    return password


async def delete_user(factory: async_sessionmaker[AsyncSession], email: str) -> int:
    """Delete the account and all it owns. Returns how many accounts were deleted (0 or 1)."""
    async with factory() as session, session.begin():
        result = await session.execute(delete(User).where(User.email == email))
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


def confirmed(email: str, ask: Callable[[str], str] | None = None) -> bool:
    """True only if the person types the email back: a deletion cannot be undone."""
    try:
        answer = (ask or input)(f"Delete {email} and ALL its data? Type the email to confirm: ")
    except EOFError:  # no terminal to ask: do nothing
        return False
    return answer.strip().lower() == email


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="create_user", description="Create or delete an account (sign-up may be closed)."
    )
    parser.add_argument("email", help="the account's email address")
    parser.add_argument(
        "--delete", action="store_true", help="delete the account and everything it owns"
    )
    parser.add_argument("--yes", action="store_true", help="with --delete: do not ask first")
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="needed when ENV=production; also allows a database that is not on this machine",
    )
    return parser


async def _run(settings: Settings, args: argparse.Namespace) -> int:
    email = clean_email(args.email)
    print(f"Database: {check_target(settings, allow_production=args.allow_production)}")
    if args.delete and not args.yes and not confirmed(email):
        print("Nothing was deleted.")
        return 1
    engine = writing_engine(settings.database_url)
    try:
        await ensure_reachable(engine)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        if args.delete:
            if await delete_user(factory, email) == 0:
                print(f"No account with the email {email}.")
                return 1
            print(f"Deleted {email} and everything it owned.")
            return 0
        password = await create_user(factory, email)
    finally:
        await engine.dispose()
    print(f"Created {email}")
    print(f"Password: {password}")
    print("This password is shown once and not stored anywhere else.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(_run(get_settings(), args))
    except ScriptError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
