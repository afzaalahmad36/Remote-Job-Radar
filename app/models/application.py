import enum
import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum

# Size limits of the user's own text. The service and the schemas apply them first (with a clear
# message); a check constraint backs them so no code path can store more.
MAX_NOTES_CHARS = 5_000
MAX_DRAFT_CHARS = 10_000


class ApplicationStatus(enum.StrEnum):
    """Where one application stands. A job nobody has acted on is "new": it has no row at all, so
    there is no `new` value here. Order is the usual path, but any move is allowed."""

    SHORTLISTED = "shortlisted"
    APPLIED = "applied"
    REPLIED = "replied"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"


class Application(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One user's tracking of one job. The app never sends anything: the user applies by hand and
    moves the card.

    `notes` and `email_draft` are the user's own words, so like the CV they are personal data:
    never logged, never sent to a provider, hidden from `repr`.

    The application outlives its job: when the job is deleted (with its feed), `job_id` becomes
    NULL and the `job_*` copies (`services/application_snapshot.py`) are what is left of it.
    """

    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_applications_user_job"),
        CheckConstraint(
            f"notes IS NULL OR char_length(notes) <= {MAX_NOTES_CHARS}", name="notes_size"
        ),
        CheckConstraint(
            f"email_draft IS NULL OR char_length(email_draft) <= {MAX_DRAFT_CHARS}",
            name="draft_size",
        ),
        # The unique constraint serves "this user's applications"; this one serves the board
        # (one column = one status of one user) and the per-status counts.
        Index("ix_applications_user_status", "user_id", "status"),
        Index("ix_applications_job_id", "job_id"),
        # A row without a job must hold the copy of one. The feed name is the field to test:
        # every job has a source, while a title and a company may both be unknown.
        CheckConstraint(
            "job_id IS NOT NULL OR job_source_name IS NOT NULL", name="job_or_snapshot"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # NULL once the job has been deleted (for example with its feed); the application stays.
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    status: Mapped[ApplicationStatus] = mapped_column(
        pg_enum(ApplicationStatus, "application_status")
    )
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    email_draft: Mapped[str | None] = mapped_column(Text, default=None)
    # The day to follow up, or NULL. A date and not a moment: "in a week" has no time of day.
    follow_up_on: Mapped[date | None] = mapped_column(default=None)
    # The copy of the job (public post fields; the apply email is a third party's address). The
    # types are those of `jobs` and `sources.name`. Written only by `refresh_snapshots`.
    job_title: Mapped[str | None] = mapped_column(String(500), default=None)
    job_company: Mapped[str | None] = mapped_column(String(255), default=None)
    job_apply_url: Mapped[str | None] = mapped_column(Text, default=None)
    job_apply_email: Mapped[str | None] = mapped_column(String(320), default=None)
    job_source_name: Mapped[str | None] = mapped_column(String(255), default=None)
    job_post_url: Mapped[str | None] = mapped_column(Text, default=None)

    def __repr__(self) -> str:
        # Notes and draft are the user's words: say only what is safe to print.
        return f"<Application id={self.id} user={self.user_id} status={self.status}>"


class ApplicationEvent(UUIDPrimaryKeyMixin, Base):
    """The audit trail: one row each time an application is created or changes status.

    `from_status` is NULL for the first row (tracking started). Rows are only ever added, in the
    same transaction as the change they record. `clock_timestamp()` (not `now()`) keeps two events
    of one transaction in order.
    """

    __tablename__ = "application_events"
    __table_args__ = (
        Index("ix_application_events_application_created", "application_id", "created_at"),
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    from_status: Mapped[ApplicationStatus | None] = mapped_column(
        pg_enum(ApplicationStatus, "application_status", create_type=False), default=None
    )
    to_status: Mapped[ApplicationStatus] = mapped_column(
        pg_enum(ApplicationStatus, "application_status", create_type=False)
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())

    def __repr__(self) -> str:
        return (
            f"<ApplicationEvent application={self.application_id} "
            f"{self.from_status} -> {self.to_status}>"
        )
