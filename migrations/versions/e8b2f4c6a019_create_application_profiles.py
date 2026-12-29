"""create application_profiles

Revision ID: e8b2f4c6a019
Revises: c6f1d8a3e472
Create Date: 2026-12-29 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e8b2f4c6a019"
down_revision: str | Sequence[str] | None = "c6f1d8a3e472"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "application_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=True),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("location", sa.String(length=200), nullable=True),
        sa.Column("linkedin_url", sa.String(length=500), nullable=True),
        sa.Column("github_url", sa.String(length=500), nullable=True),
        sa.Column("portfolio_url", sa.String(length=500), nullable=True),
        sa.Column("introduction", sa.Text(), nullable=True),
        sa.Column("notice_period", sa.String(length=200), nullable=True),
        sa.Column("salary_expectation", sa.String(length=200), nullable=True),
        sa.Column("work_permit", sa.String(length=200), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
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
            "introduction IS NULL OR char_length(introduction) <= 2000",
            name=op.f("ck_application_profiles_introduction_size"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_application_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_profiles")),
        sa.UniqueConstraint("user_id", name=op.f("uq_application_profiles_user_id")),
    )


def downgrade() -> None:
    """Downgrade schema. It deletes every user's saved details."""
    op.drop_table("application_profiles")
