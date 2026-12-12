"""kite_accounts: each user's own Kite keys and the Zerodha account they're linked to.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kite_accounts",
        sa.Column(
            "user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("api_key", sa.String(64), nullable=False),
        sa.Column("api_secret", sa.Text, nullable=False),
        sa.Column("kite_user", sa.String(32), nullable=True, unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "uq_kite_accounts_api_key",
        "kite_accounts",
        ["api_key"],
        unique=True,
        postgresql_where=sa.text("kite_user IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("kite_accounts")
