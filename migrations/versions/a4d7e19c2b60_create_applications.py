"""create applications and application_events

Revision ID: a4d7e19c2b60
Revises: 5f2b8c41d7a3
Create Date: 2026-12-02 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a4d7e19c2b60"
down_revision: str | Sequence[str] | None = "5f2b8c41d7a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = ("shortlisted", "applied", "replied", "interview", "offer", "rejected")


def upgrade() -> None:
    """Upgrade schema."""
    # The enum type is created once, here; the columns below reuse it (create_type=False).
    status = postgresql.ENUM(*STATUSES, name="application_status", create_type=False)
    status.create(op.get_bind(), checkfirst=False)

    op.create_table(
        "applications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("email_draft", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "email_draft IS NULL OR char_length(email_draft) <= 10000",
            name=op.f("ck_applications_draft_size"),
        ),
        sa.CheckConstraint(
            "notes IS NULL OR char_length(notes) <= 5000",
            name=op.f("ck_applications_notes_size"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_applications_job_id_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_applications_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_applications")),
        sa.UniqueConstraint("user_id", "job_id", name="uq_applications_user_job"),
    )
    op.create_index("ix_applications_job_id", "applications", ["job_id"], unique=False)
    op.create_index(
        "ix_applications_user_status", "applications", ["user_id", "status"], unique=False
    )

    op.create_table(
        "application_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", status, nullable=True),
        sa.Column("to_status", status, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f("fk_application_events_application_id_applications"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_events")),
    )
    op.create_index(
        "ix_application_events_application_created",
        "application_events",
        ["application_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_application_events_application_created", table_name="application_events")
    op.drop_table("application_events")
    op.drop_index("ix_applications_user_status", table_name="applications")
    op.drop_index("ix_applications_job_id", table_name="applications")
    op.drop_table("applications")
    # Hand-added: Alembic does not drop the enum type when its tables go.
    op.execute("DROP TYPE application_status")
