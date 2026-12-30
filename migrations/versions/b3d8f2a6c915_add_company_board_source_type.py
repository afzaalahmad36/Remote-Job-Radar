"""add company_board to source_type

Revision ID: b3d8f2a6c915
Revises: a7c4e1f9b362
Create Date: 2026-12-30 18:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "b3d8f2a6c915"
down_revision: str | Sequence[str] | None = "a7c4e1f9b362"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NO_COMPANY_BOARDS = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM sources WHERE type::text = 'company_board') THEN
        RAISE EXCEPTION 'Delete the company_board sources first: older code cannot read them';
    END IF;
END $$
"""


def upgrade() -> None:
    """Upgrade schema."""
    # A new enum value cannot be used in the transaction that adds it: it gets its own.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE source_type ADD VALUE IF NOT EXISTS 'company_board'")


def downgrade() -> None:
    """Downgrade schema.

    Postgres cannot remove a value from an enum, so the type keeps it (harmless: the next upgrade
    uses IF NOT EXISTS). It refuses to run while a source uses the value, instead of deleting the
    user's sources with their jobs.
    """
    op.execute(NO_COMPANY_BOARDS)
