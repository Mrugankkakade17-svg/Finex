"""Persist owner-scoped Monte Carlo simulation runs.

Revision ID: s4pa01_simulation_runs
Revises: s3li02_goal_contributions
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

from alembic import op

revision: str = "s4pa01_simulation_runs"
down_revision: Union[str, Sequence[str], None] = "s3li02_goal_contributions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "simulation_runs",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("config_json", JSONB(), nullable=False),
        sa.Column("result_json", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["finex.users.user_id"],
            name="fk_simulation_runs_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "run_id", name="pk_simulation_runs"),
        schema="finex",
    )
    op.create_index(
        "ix_simulation_runs_user_created",
        "simulation_runs",
        ["user_id", "created_at", "run_id"],
        unique=False,
        schema="finex",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_simulation_runs_user_created",
        table_name="simulation_runs",
        schema="finex",
    )
    op.drop_table("simulation_runs", schema="finex")
