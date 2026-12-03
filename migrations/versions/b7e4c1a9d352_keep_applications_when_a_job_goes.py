"""keep applications when their job is deleted

Revision ID: b7e4c1a9d352
Revises: a4d7e19c2b60
Create Date: 2026-12-03 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7e4c1a9d352"
down_revision: str | Sequence[str] | None = "a4d7e19c2b60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOREIGN_KEY = "fk_applications_job_id_jobs"
CHECK = "ck_applications_job_or_snapshot"
# The same types as the columns they copy (jobs.title, ..., sources.name), so no value can be too
# long for its copy.
SNAPSHOT_COLUMNS: tuple[tuple[str, sa.types.TypeEngine[str]], ...] = (
    ("job_title", sa.String(length=500)),
    ("job_company", sa.String(length=255)),
    ("job_apply_url", sa.Text()),
    ("job_apply_email", sa.String(length=320)),
    ("job_source_name", sa.String(length=255)),
)


def upgrade() -> None:
    """Upgrade schema."""
    for name, column_type in SNAPSHOT_COLUMNS:
        op.add_column("applications", sa.Column(name, column_type, nullable=True))
    # Backfill before the check exists. Every application has a job today, and every job a source.
    # `updated_at` is not touched, so the board keeps its order.
    op.execute(
        """
        UPDATE applications AS a
           SET job_title = j.title,
               job_company = j.company,
               job_apply_url = j.apply_url,
               job_apply_email = j.apply_email,
               job_source_name = s.name
          FROM jobs AS j
          JOIN sources AS s ON s.id = j.source_id
         WHERE j.id = a.job_id
        """
    )
    op.alter_column("applications", "job_id", existing_type=sa.Uuid(), nullable=True)
    op.drop_constraint(FOREIGN_KEY, "applications", type_="foreignkey")
    op.create_foreign_key(
        FOREIGN_KEY, "applications", "jobs", ["job_id"], ["id"], ondelete="SET NULL"
    )
    op.create_check_constraint(
        op.f(CHECK), "applications", "job_id IS NOT NULL OR job_source_name IS NOT NULL"
    )


def downgrade() -> None:
    """Downgrade schema. Refuses while any application has lost its job: going back would mean
    deleting that history, which must be somebody's decision and not a migration's."""
    orphans = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM applications WHERE job_id IS NULL")
    )
    if orphans:
        raise RuntimeError(
            f"cannot downgrade: {orphans} application(s) have no job any more and the old schema "
            "cannot hold them. Delete them first, if losing that history is really what you want."
        )
    op.drop_constraint(op.f(CHECK), "applications", type_="check")
    op.drop_constraint(FOREIGN_KEY, "applications", type_="foreignkey")
    op.create_foreign_key(
        FOREIGN_KEY, "applications", "jobs", ["job_id"], ["id"], ondelete="CASCADE"
    )
    op.alter_column("applications", "job_id", existing_type=sa.Uuid(), nullable=False)
    for name, _ in reversed(SNAPSHOT_COLUMNS):
        op.drop_column("applications", name)
