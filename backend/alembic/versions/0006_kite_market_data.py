"""Kite as the price source: its instrument list, and which prices are already stored.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("instruments", sa.Column("kite_token", sa.BigInteger, nullable=True))
    op.add_column("instruments", sa.Column("kite_symbol", sa.String(64), nullable=True))
    op.create_table(
        "price_coverage",
        sa.Column(
            "instrument_id",
            sa.Integer,
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("timeframe", sa.String(4), primary_key=True),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade() -> None:
    op.drop_table("price_coverage")
    op.drop_column("instruments", "kite_symbol")
    op.drop_column("instruments", "kite_token")
