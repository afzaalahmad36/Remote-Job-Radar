"""add follow_up_on to applications

Revision ID: a7c4e1f9b362
Revises: f3a9d2c7b581
Create Date: 2026-12-30 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c4e1f9b362"
down_revision: str | Sequence[str] | None = "f3a9d2c7b581"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema. Applications that already exist get no reminder."""
    op.add_column("applications", sa.Column("follow_up_on", sa.Date(), nullable=True))


def downgrade() -> None:
    """Downgrade schema. It deletes every reminder."""
    op.drop_column("applications", "follow_up_on")
