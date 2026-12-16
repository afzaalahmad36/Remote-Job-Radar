from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    # Set when the user changes their password. An access token issued before it (by its `iat`,
    # in whole seconds) is refused, so a password change ends every session, not only the ones
    # whose refresh token it revokes. NULL: never changed.
    password_changed_at: Mapped[datetime | None] = mapped_column(default=None)
    # When the user proved they own the address (with a link sent to it), or when the account was
    # made by a path that needs no proof (email switched off, `scripts/create_user.py`, the demo).
    # NULL: not confirmed. The migration set it for every account that existed before, so nobody
    # was locked out. Signing in needs it only while email is switched on (EMAIL_PROVIDER).
    email_verified_at: Mapped[datetime | None] = mapped_column(default=None)
