import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

# Size limits of the user's details. The schema applies them first, with a clear message.
MAX_LINE_CHARS = 200
MAX_EMAIL_CHARS = 320
MAX_PHONE_CHARS = 50
MAX_LINK_CHARS = 500
MAX_INTRODUCTION_CHARS = 2_000
MAX_PROJECTS = 10
MAX_PROJECT_NAME_CHARS = 100
MAX_PROJECT_DESCRIPTION_CHARS = 300  # one or two sentences: they go into an email
MAX_PROJECT_SKILLS = 20


class ApplicationProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The details job forms keep asking for, kept so the user can copy them. One row per user.

    Unlike a CV these are stored exactly as written, because masking a phone number would make it
    useless. So this is personal data in its plainest form: never logged, never sent to a
    provider, never scored, hidden from `repr`. Only the profile service reads all of it; an email
    draft uses the name, the three links and the projects, nothing else (tests check both).
    """

    __tablename__ = "application_profiles"
    __table_args__ = (
        CheckConstraint(
            f"introduction IS NULL OR char_length(introduction) <= {MAX_INTRODUCTION_CHARS}",
            name="introduction_size",
        ),
        # CASE, because Postgres may evaluate both sides of an AND and the length of a JSON value
        # that is not an array is an error.
        CheckConstraint(
            "CASE WHEN jsonb_typeof(projects) = 'array' "
            f"THEN jsonb_array_length(projects) <= {MAX_PROJECTS} ELSE false END",
            name="projects_size",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    full_name: Mapped[str | None] = mapped_column(String(MAX_LINE_CHARS), default=None)
    # The address to give employers. It may differ from the one the user signs in with.
    email: Mapped[str | None] = mapped_column(String(MAX_EMAIL_CHARS), default=None)
    phone: Mapped[str | None] = mapped_column(String(MAX_PHONE_CHARS), default=None)
    location: Mapped[str | None] = mapped_column(String(MAX_LINE_CHARS), default=None)
    linkedin_url: Mapped[str | None] = mapped_column(String(MAX_LINK_CHARS), default=None)
    github_url: Mapped[str | None] = mapped_column(String(MAX_LINK_CHARS), default=None)
    portfolio_url: Mapped[str | None] = mapped_column(String(MAX_LINK_CHARS), default=None)
    introduction: Mapped[str | None] = mapped_column(Text, default=None)
    # Free text on purpose: these are answers to paste, not values anything compares.
    notice_period: Mapped[str | None] = mapped_column(String(MAX_LINE_CHARS), default=None)
    salary_expectation: Mapped[str | None] = mapped_column(String(MAX_LINE_CHARS), default=None)
    work_permit: Mapped[str | None] = mapped_column(String(MAX_LINE_CHARS), default=None)
    # In the user's order, each {name, description, skills, url}, validated by `ProjectWrite`. One
    # document and not a table of its own: it is always read, saved and deleted with this row.
    projects: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")

    def __repr__(self) -> str:
        return f"<ApplicationProfile id={self.id} user={self.user_id}>"
