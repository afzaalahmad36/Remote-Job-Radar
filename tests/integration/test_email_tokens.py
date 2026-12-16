"""The email token rows: issuing, redeeming once, expiry, purpose, and clearing out."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.email_token_codec import make_token, token_key
from app.core.exceptions import InvalidTokenError
from app.email.templates import RESET_VALID_HOURS, VERIFY_VALID_HOURS
from app.models import EmailToken, EmailTokenPurpose, User
from app.services import email_token_service as tokens

KEY = token_key("a-test-secret-that-is-long-enough-1234567890")
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
VERIFY, RESET = EmailTokenPurpose.VERIFY, EmailTokenPurpose.RESET


@pytest.fixture
async def user(db_session: AsyncSession) -> User:
    user = User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    db_session.add(user)
    await db_session.flush()
    return user


async def issue_raw(
    session: AsyncSession, user: User, purpose: EmailTokenPurpose = VERIFY, now: datetime = NOW
) -> str:
    token_id = await tokens.issue(session, user.id, purpose, now)
    row = await session.get(EmailToken, token_id)
    assert row is not None
    return tokens.build_token(KEY, row)


def test_the_lifetimes_are_the_ones_the_emails_state() -> None:
    assert tokens.VALID_FOR[VERIFY] == timedelta(hours=VERIFY_VALID_HOURS) == timedelta(hours=24)
    assert tokens.VALID_FOR[RESET] == timedelta(hours=RESET_VALID_HOURS) == timedelta(hours=1)


async def test_a_token_redeems_once_and_names_its_user(
    db_session: AsyncSession, user: User
) -> None:
    raw = await issue_raw(db_session, user)

    assert await tokens.redeem(db_session, KEY, raw, VERIFY, NOW) == user.id
    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, raw, VERIFY, NOW)


async def test_the_row_holds_no_token_material(db_session: AsyncSession, user: User) -> None:
    raw = await issue_raw(db_session, user)
    signature = raw.split(".")[1]

    columns = EmailToken.__table__.columns.keys()
    row = await db_session.scalar(select(EmailToken))
    assert row is not None
    stored = " ".join(str(getattr(row, name)) for name in columns)
    assert signature not in stored
    assert sorted(columns) == [
        "created_at",
        "expires_at",
        "id",
        "purpose",
        "used_at",
        "user_id",
    ]


@pytest.mark.parametrize(
    ("purpose", "lifetime"), [(VERIFY, timedelta(hours=24)), (RESET, timedelta(hours=1))]
)
async def test_a_token_works_up_to_its_expiry_and_not_at_it(
    db_session: AsyncSession, user: User, purpose: EmailTokenPurpose, lifetime: timedelta
) -> None:
    raw = await issue_raw(db_session, user, purpose)

    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, raw, purpose, NOW + lifetime)  # the instant it ends
    assert await tokens.redeem(db_session, KEY, raw, purpose, NOW + lifetime - timedelta(seconds=1))


async def test_a_token_of_one_purpose_never_works_for_the_other(
    db_session: AsyncSession, user: User
) -> None:
    verify_link = await issue_raw(db_session, user, VERIFY)
    reset_link = await issue_raw(db_session, user, RESET)

    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, verify_link, RESET, NOW)
    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, reset_link, VERIFY, NOW)
    assert await tokens.redeem(db_session, KEY, verify_link, VERIFY, NOW) == user.id  # still good


async def test_a_wrong_signature_unknown_id_or_other_key_is_refused(
    db_session: AsyncSession, user: User
) -> None:
    raw = await issue_raw(db_session, user)
    token_id, signature = raw.split(".")
    tampered = f"{token_id}.{'0' * 32 if signature != '0' * 32 else '1' * 32}"
    unknown = make_token(KEY, "verify", uuid.uuid4(), user.id)
    other_key = make_token(
        token_key("another-secret-another-secret-12345"), "verify", uuid.UUID(token_id), user.id
    )

    for bad in (tampered, unknown, other_key, "garbage", ""):
        with pytest.raises(InvalidTokenError):
            await tokens.redeem(db_session, KEY, bad, VERIFY, NOW)

    assert await tokens.redeem(db_session, KEY, raw, VERIFY, NOW) == user.id  # the real one lives


async def test_a_token_made_for_another_user_does_not_redeem(
    db_session: AsyncSession, user: User
) -> None:
    raw = await issue_raw(db_session, user)
    token_id = uuid.UUID(raw.split(".")[0])
    forged = make_token(KEY, "verify", token_id, uuid.uuid4())  # a signature for someone else

    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, forged, VERIFY, NOW)


async def test_issuing_again_stops_the_older_open_token_of_that_purpose_only(
    db_session: AsyncSession, user: User
) -> None:
    old_verify = await issue_raw(db_session, user, VERIFY)
    old_reset = await issue_raw(db_session, user, RESET)

    new_verify = await issue_raw(db_session, user, VERIFY)

    with pytest.raises(InvalidTokenError):
        await tokens.redeem(db_session, KEY, old_verify, VERIFY, NOW)
    assert await tokens.redeem(db_session, KEY, new_verify, VERIFY, NOW) == user.id
    assert await tokens.redeem(db_session, KEY, old_reset, RESET, NOW) == user.id


async def test_void_open_tokens_stops_both_purposes_of_one_user_only(
    db_session: AsyncSession, user: User
) -> None:
    other = User(email=f"{uuid.uuid4()}@example.com", hashed_password="x")
    db_session.add(other)
    await db_session.flush()
    mine = [await issue_raw(db_session, user, VERIFY), await issue_raw(db_session, user, RESET)]
    theirs = await issue_raw(db_session, other, RESET)

    await tokens.void_open_tokens(db_session, user.id, NOW)

    for raw, purpose in zip(mine, (VERIFY, RESET), strict=True):
        with pytest.raises(InvalidTokenError):
            await tokens.redeem(db_session, KEY, raw, purpose, NOW)
    assert await tokens.redeem(db_session, KEY, theirs, RESET, NOW) == other.id


async def test_purge_deletes_only_tokens_expired_for_more_than_the_grace(
    db_session: AsyncSession, user: User
) -> None:
    fresh = await tokens.issue(db_session, user.id, RESET, NOW)  # expires at NOW + 1h
    just_expired = await tokens.issue(db_session, user.id, VERIFY, NOW - timedelta(hours=25))
    boundary = EmailToken(user_id=user.id, purpose=VERIFY, expires_at=NOW - tokens.PURGE_GRACE)
    long_gone = EmailToken(
        user_id=user.id,
        purpose=VERIFY,
        expires_at=NOW - tokens.PURGE_GRACE - timedelta(seconds=1),
    )
    db_session.add_all([boundary, long_gone])
    await db_session.flush()

    deleted = await tokens.purge_expired(db_session, NOW)

    left = set((await db_session.scalars(select(EmailToken.id))).all())
    assert deleted == 1 and long_gone.id not in left
    assert {fresh, just_expired, boundary.id} <= left


async def test_purge_works_through_a_backlog_in_batches(
    db_session: AsyncSession, user: User
) -> None:
    db_session.add_all(
        EmailToken(user_id=user.id, purpose=VERIFY, expires_at=NOW - timedelta(days=9))
        for _ in range(7)
    )
    await db_session.flush()

    assert await tokens.purge_expired(db_session, NOW, batch_size=3) == 7
    assert await db_session.scalar(select(func.count()).select_from(EmailToken)) == 0


async def test_deleting_the_user_deletes_their_tokens(db_session: AsyncSession, user: User) -> None:
    await tokens.issue(db_session, user.id, VERIFY, NOW)
    await db_session.delete(user)
    await db_session.flush()

    assert await db_session.scalar(select(func.count()).select_from(EmailToken)) == 0


async def test_two_clicks_at_once_cannot_both_use_the_link(factory: Any) -> None:
    """Two real transactions on one token: the row lock lets exactly one win."""
    async with factory() as session, session.begin():
        user = User(email=f"{uuid.uuid4()}@extraction.test", hashed_password="x")
        session.add(user)
    async with factory() as session, session.begin():
        token_id = await tokens.issue(session, user.id, RESET)
        row = await session.get(EmailToken, token_id)
        assert row is not None
        raw = tokens.build_token(KEY, row)

    async def click() -> str:
        async with factory() as session:
            try:
                await tokens.redeem(session, KEY, raw, RESET)
                await asyncio.sleep(0.3)  # holding the lock while the other click waits
                await session.commit()
            except InvalidTokenError:
                return "refused"
        return "used"

    outcomes = await asyncio.gather(*(click() for _ in range(4)))

    assert sorted(outcomes) == ["refused", "refused", "refused", "used"]
