"""add the link to the original post

Revision ID: c6f1d8a3e472
Revises: a9c3e5f7b1d4
Create Date: 2026-12-29 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c6f1d8a3e472"
down_revision: str | Sequence[str] | None = "a9c3e5f7b1d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("jobs", sa.Column("post_url", sa.Text(), nullable=True))
    op.add_column("applications", sa.Column("job_post_url", sa.Text(), nullable=True))
    # A sync skips posts that are already stored, so old rows would never get a link. Most feeds
    # use the post's address as its id: take it where it is one (http or https, a host without
    # "user@", no spaces or backslashes), the same rule as `_post_url` in app/ingestion/rss.py.
    op.execute(
        r"""
        UPDATE jobs
           SET post_url = external_id
         WHERE external_id ~* '^https?://[^\s@/?#\\]+([/?#][^\s\\]*)?$'
        """
    )
    # `updated_at` is not touched, so the board keeps its order.
    op.execute(
        """
        UPDATE applications AS a
           SET job_post_url = j.post_url
          FROM jobs AS j
         WHERE j.id = a.job_id
           AND j.post_url IS NOT NULL
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("applications", "job_post_url")
    op.drop_column("jobs", "post_url")
