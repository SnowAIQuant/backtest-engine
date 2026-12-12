"""optimisations and optimisation_trials: grid search, walk-forward and holdout.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    op.create_table(
        "optimisations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "strategy_version_id",
            sa.Integer,
            sa.ForeignKey("strategy_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("params", JSONB, nullable=False),
        sa.Column("result", JSONB, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("holdout_status", sa.String(16), nullable=False, server_default="none"),
        sa.Column("holdout_result", JSONB, nullable=True),
        _ts("holdout_revealed_at"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        _ts("started_at"),
        _ts("finished_at"),
        sa.CheckConstraint("kind IN ('grid', 'walk_forward')", name="optimisations_kind"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="optimisations_status"
        ),
        sa.CheckConstraint(
            "holdout_status IN ('none', 'hidden', 'running', 'revealed', 'failed')",
            name="optimisations_holdout",
        ),
    )
    op.create_index("ix_optimisations_owner_id", "optimisations", ["owner_id"])
    op.create_index(
        "ix_optimisations_strategy_version_id", "optimisations", ["strategy_version_id"]
    )
    op.create_table(
        "optimisation_trials",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "optimisation_id",
            sa.Integer,
            sa.ForeignKey("optimisations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("window", sa.Integer, nullable=False, server_default="-1"),
        sa.Column("values", JSONB, nullable=False),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("metrics", JSONB, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
    )
    op.create_index(
        "ix_optimisation_trials_optimisation_id", "optimisation_trials", ["optimisation_id"]
    )


def downgrade() -> None:
    op.drop_table("optimisation_trials")
    op.drop_table("optimisations")
