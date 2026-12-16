"""The links in account emails: how a token is made and checked. Pure functions, no database.

A token is `<id>.<signature>`: the id of its `email_tokens` row (32 hex digits) and 32 hex digits
(128 bits) of an HMAC-SHA256 over purpose, id and user id. The key is DERIVED from `SECRET_KEY`
with a label of its own, so a signature made here can never be mistaken for a JWT or for the
digest the sign-in limiter makes from the same secret.

The database stores no part of the signature: a leaked copy of it yields no working link, and the
queue only carries the id (the worker re-derives the token to put it in the email).
"""

import hashlib
import hmac
import uuid

_KEY_LABEL = b"remote-job-radar/email-token/v1"
SIGNATURE_CHARS = 32
_HEX = frozenset("0123456789abcdef")


def token_key(secret_key: str) -> bytes:
    """The signing key for email tokens, derived from the app's secret."""
    return hmac.new(secret_key.encode(), _KEY_LABEL, hashlib.sha256).digest()


def _signature(key: bytes, purpose: str, token_id: uuid.UUID, user_id: uuid.UUID) -> str:
    message = f"{purpose}|{token_id}|{user_id}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()[:SIGNATURE_CHARS]


def make_token(key: bytes, purpose: str, token_id: uuid.UUID, user_id: uuid.UUID) -> str:
    return f"{token_id.hex}.{_signature(key, purpose, token_id, user_id)}"


def parse_token(raw: str) -> tuple[uuid.UUID, str] | None:
    """Split a token into its id and signature, or None if it is not shaped like one. This says
    nothing about whether it is valid: only `signature_matches` (against the stored row) does."""
    id_part, dot, signature = raw.partition(".")
    if not dot or len(id_part) != 32 or len(signature) != SIGNATURE_CHARS:
        return None
    if not (set(id_part) <= _HEX and set(signature) <= _HEX):
        return None
    return uuid.UUID(hex=id_part), signature


def signature_matches(
    key: bytes, purpose: str, token_id: uuid.UUID, user_id: uuid.UUID, signature: str
) -> bool:
    """Is `signature` the one for exactly this purpose, token and user? Constant-time."""
    return hmac.compare_digest(_signature(key, purpose, token_id, user_id), signature)
