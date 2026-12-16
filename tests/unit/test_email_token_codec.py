"""How the links in account emails are made and checked (no database)."""

import hashlib
import hmac
import uuid

import pytest

from app.core.email_token_codec import (
    SIGNATURE_CHARS,
    make_token,
    parse_token,
    signature_matches,
    token_key,
)

SECRET = "a-test-secret-that-is-long-enough-1234567890"
KEY = token_key(SECRET)
TOKEN_ID = uuid.UUID("11111111-2222-3333-4444-555555555555")
USER_ID = uuid.UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")


def split(token: str) -> tuple[uuid.UUID, str]:
    parsed = parse_token(token)
    assert parsed is not None
    return parsed


def test_a_token_is_the_row_id_and_a_signature_and_it_round_trips() -> None:
    token = make_token(KEY, "verify", TOKEN_ID, USER_ID)

    token_id, signature = split(token)

    assert token == f"{TOKEN_ID.hex}.{signature}"
    assert len(signature) == SIGNATURE_CHARS
    assert token_id == TOKEN_ID
    assert signature_matches(KEY, "verify", token_id, USER_ID, signature)


@pytest.mark.parametrize(
    ("purpose", "user_id"),
    [("reset", USER_ID), ("verify", uuid.uuid4())],
    ids=["another purpose", "another user"],
)
def test_the_signature_is_bound_to_its_purpose_and_its_user(
    purpose: str, user_id: uuid.UUID
) -> None:
    _, signature = split(make_token(KEY, "verify", TOKEN_ID, USER_ID))

    assert not signature_matches(KEY, purpose, TOKEN_ID, user_id, signature)


def test_the_signature_is_bound_to_its_row_id() -> None:
    _, signature = split(make_token(KEY, "verify", TOKEN_ID, USER_ID))

    assert not signature_matches(KEY, "verify", uuid.uuid4(), USER_ID, signature)


def test_one_changed_character_of_the_signature_fails() -> None:
    _, signature = split(make_token(KEY, "verify", TOKEN_ID, USER_ID))
    flipped = signature[:-1] + ("0" if signature[-1] != "0" else "1")

    assert not signature_matches(KEY, "verify", TOKEN_ID, USER_ID, flipped)


def test_another_secret_key_cannot_make_or_check_the_signature() -> None:
    _, signature = split(make_token(KEY, "verify", TOKEN_ID, USER_ID))

    assert not signature_matches(token_key(SECRET + "x"), "verify", TOKEN_ID, USER_ID, signature)


def test_the_signing_key_is_derived_not_the_secret_itself() -> None:
    """The same secret also signs JWTs and keys the sign-in limiter: this key must differ from
    both, so a token cannot be mistaken for either of them."""
    assert KEY != SECRET.encode()
    assert KEY != hashlib.sha256(SECRET.encode()).digest()
    message = f"verify|{TOKEN_ID}|{USER_ID}".encode()
    with_the_raw_secret = hmac.new(SECRET.encode(), message, hashlib.sha256).hexdigest()
    assert split(make_token(KEY, "verify", TOKEN_ID, USER_ID))[1] != with_the_raw_secret[:32]


@pytest.mark.parametrize(
    "raw",
    [
        "",
        ".",
        "abc",
        f"{TOKEN_ID.hex}",
        f"{TOKEN_ID.hex}.",
        f"{TOKEN_ID.hex}.{'a' * 31}",  # one character short
        f"{TOKEN_ID.hex}.{'a' * 33}",  # one too long
        f"{TOKEN_ID.hex[:-1]}.{'a' * 32}",
        f"{TOKEN_ID.hex}.{'g' * 32}",  # not hexadecimal
        f"{'ABCDEF' * 5 + 'AB'}.{'a' * 32}",  # only the lowercase form is ever issued
        f"{TOKEN_ID}.{'a' * 32}",  # a dashed uuid
        f"{TOKEN_ID.hex}.{'a' * 32}.extra",
        "x" * 10_000,
    ],
)
def test_a_string_not_shaped_like_a_token_is_not_parsed(raw: str) -> None:
    assert parse_token(raw) is None
