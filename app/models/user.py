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
