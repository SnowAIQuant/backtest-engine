"""Market data tables: instruments, ohlcv (hypertable), corporate_actions.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "instruments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("exchange", sa.String(8), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("segment", sa.String(8), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("tick_size", sa.Numeric(12, 4), nullable=False),
        sa.Column("lot_size", sa.Integer, nullable=False, server_default="1"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("exchange", "symbol", name="uq_instruments_exchange_symbol"),
        sa.CheckConstraint("exchange IN ('NSE', 'BSE')", name="ck_instruments_exchange"),
        sa.CheckConstraint("segment IN ('EQ', 'INDEX')", name="ck_instruments_segment"),
        sa.CheckConstraint("tick_size > 0", name="ck_instruments_tick_size"),
        sa.CheckConstraint("lot_size >= 1", name="ck_instruments_lot_size"),
    )
    op.create_table(
        "ohlcv",
        sa.Column(
            "instrument_id",
            sa.Integer,
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("timeframe", sa.String(4), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Float, nullable=False),
        sa.Column("high", sa.Float, nullable=False),
        sa.Column("low", sa.Float, nullable=False),
        sa.Column("close", sa.Float, nullable=False),
        sa.Column("volume", sa.BigInteger, nullable=False),
        sa.PrimaryKeyConstraint("instrument_id", "timeframe", "ts", name="pk_ohlcv"),
        sa.CheckConstraint(
            "open > 0 AND high > 0 AND low > 0 AND close > 0", name="ck_ohlcv_positive"
        ),
        sa.CheckConstraint("high >= low", name="ck_ohlcv_high_low"),
        sa.CheckConstraint("volume >= 0", name="ck_ohlcv_volume"),
        sa.CheckConstraint(
            "timeframe IN ('1m', '3m', '5m', '15m', '30m', '1h', '1d')", name="ck_ohlcv_timeframe"
        ),
    )
    op.execute(
        "SELECT create_hypertable('ohlcv', by_range('ts', INTERVAL '90 days'), if_not_exists => TRUE)"
    )
    op.create_table(
        "corporate_actions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "instrument_id",
            sa.Integer,
            sa.ForeignKey("instruments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ex_date", sa.Date, nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("ratio_new", sa.Float, nullable=True),
        sa.Column("ratio_old", sa.Float, nullable=True),
        sa.Column("amount", sa.Float, nullable=True),
        sa.Column("source", sa.String(32), nullable=False, server_default=""),
        sa.UniqueConstraint("instrument_id", "ex_date", "kind", name="uq_corporate_actions"),
        sa.CheckConstraint(
            "kind IN ('split', 'bonus', 'dividend')", name="ck_corporate_actions_kind"
        ),
        sa.CheckConstraint(
            "(kind = 'dividend' AND amount IS NOT NULL AND amount >= 0) OR "
            "(kind IN ('split', 'bonus') AND ratio_new > 0 AND ratio_old > 0)",
            name="ck_corporate_actions_values",
        ),
    )
    op.create_index("ix_corporate_actions_instrument", "corporate_actions", ["instrument_id"])


def downgrade() -> None:
    op.drop_table("corporate_actions")
    op.drop_table("ohlcv")
    op.drop_table("instruments")
