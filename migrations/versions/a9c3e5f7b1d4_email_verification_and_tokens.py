"""users.email_verified_at and the email_tokens table

Revision ID: a9c3e5f7b1d4
Revises: d5a8c2f1b9e3
Create Date: 2026-12-15 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a9c3e5f7b1d4"
down_revision: str | Sequence[str] | None = "d5a8c2f1b9e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Everyone who exists now signed up before email was checked at all: they stay able to sign in
    # when email is switched on. Only accounts made from now on can be unconfirmed.
    op.execute("UPDATE users SET email_verified_at = created_at")

    purpose = postgresql.ENUM("verify", "reset", name="email_token_purpose", create_type=False)
    purpose.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "email_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", purpose, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_email_tokens_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_tokens")),
    )
    op.create_index("ix_email_tokens_user_id_purpose", "email_tokens", ["user_id", "purpose"])
    op.create_index("ix_email_tokens_expires_at", "email_tokens", ["expires_at"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("email_tokens")
    postgresql.ENUM(name="email_token_purpose").drop(op.get_bind(), checkfirst=False)
    op.drop_column("users", "email_verified_at")
