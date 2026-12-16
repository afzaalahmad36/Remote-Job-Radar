import enum
import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, pg_enum


class EmailTokenPurpose(enum.StrEnum):
    VERIFY = "verify"  # confirms that the user owns the address
    RESET = "reset"  # lets the user choose a new password


class EmailToken(UUIDPrimaryKeyMixin, Base):
    """One link that was (or is about to be) emailed. The row holds NO token material.

    The token the user receives is `<id>.<signature>`, where the signature is made with a key
    derived from `SECRET_KEY` (app/core/email_token_codec.py). So a copy of this table lets nobody
    build a working link, and the broker only ever carries the id.

    A token works once: `used_at` is set in the same transaction as what it allows. Issuing a new
    token of a purpose sets `used_at` on the user's older open ones, so only the newest email
    works.
    """

    __tablename__ = "email_tokens"
    __table_args__ = (
        Index("ix_email_tokens_user_id_purpose", "user_id", "purpose"),
        Index("ix_email_tokens_expires_at", "expires_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[EmailTokenPurpose] = mapped_column(
        pg_enum(EmailTokenPurpose, "email_token_purpose")
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None] = mapped_column(default=None)
