"""add projects to application_profiles

Revision ID: f3a9d2c7b581
Revises: e8b2f4c6a019
Create Date: 2026-12-29 20:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f3a9d2c7b581"
down_revision: str | Sequence[str] | None = "e8b2f4c6a019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema. Details that are already saved get an empty list."""
    op.add_column(
        "application_profiles",
        sa.Column(
            "projects",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_application_profiles_projects_size"),
        "application_profiles",
        "CASE WHEN jsonb_typeof(projects) = 'array' "
        "THEN jsonb_array_length(projects) <= 10 ELSE false END",
    )


def downgrade() -> None:
    """Downgrade schema. It deletes every user's saved projects."""
    op.drop_constraint(
        op.f("ck_application_profiles_projects_size"), "application_profiles", type_="check"
    )
    op.drop_column("application_profiles", "projects")
