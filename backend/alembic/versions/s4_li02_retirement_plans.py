"""S4-LI02: Persist principal-owned retirement plans.

Revision ID: s4li02_retirement_plans
Revises: s5pa01_ai_conversations
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

from alembic import op

revision: str = "s4li02_retirement_plans"
down_revision: Union[str, Sequence[str], None] = "s5pa01_ai_conversations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "retirement_plans",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("plan_id", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["finex.users.user_id"],
            name="fk_retirement_plans_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "plan_id", name="pk_retirement_plans"),
        schema="finex",
    )
    op.create_index(
        "ix_retirement_plans_user_created",
        "retirement_plans",
        ["user_id", "created_at"],
        unique=False,
        schema="finex",
    )


def downgrade() -> None:
    op.drop_index("ix_retirement_plans_user_created", table_name="retirement_plans", schema="finex")
    op.drop_table("retirement_plans", schema="finex")
