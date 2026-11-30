"""S7-MR01: persist owner-scoped alert events with deterministic deduplication.

The requested ``fx_011`` filename/revision is already assigned to S5-MR01 full-
text search, and S6-MR01 uses ``fx_012``. Continue the existing Alembic lineage
with the next available sequence instead of reusing a live revision identifier.

Revision ID: s7mr01_fx013
Revises: s6mr01_s5mr02_merge
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

from alembic import op

revision: str = "s7mr01_fx013"
down_revision: Union[str, Sequence[str], None] = "s6mr01_s5mr02_merge"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "alert_events",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("rule_id", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.Text(), nullable=False),
        sa.Column("event_type", sa.String(length=20), nullable=False),
        sa.Column(
            "payload",
            JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "event_type IN ('price', 'drift', 'goal', 'streak')",
            name="ck_alert_events_event_type",
        ),
        sa.CheckConstraint("length(btrim(dedupe_key)) > 0", name="ck_alert_events_dedupe_key"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["finex.users.user_id"],
            name="fk_alert_events_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "rule_id"],
            ["finex.alert_rules.user_id", "finex.alert_rules.rule_id"],
            name="fk_alert_events_rule_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "event_id", name="pk_alert_events"),
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_alert_events_user_dedupe_key"),
        schema="finex",
    )
    op.create_index(
        "ix_alert_events_user_created_at",
        "alert_events",
        ["user_id", "created_at"],
        unique=False,
        schema="finex",
    )
    op.create_index(
        "ix_alert_events_user_rule_created_at",
        "alert_events",
        ["user_id", "rule_id", "created_at"],
        unique=False,
        schema="finex",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_alert_events_user_rule_created_at", table_name="alert_events", schema="finex"
    )
    op.drop_index("ix_alert_events_user_created_at", table_name="alert_events", schema="finex")
    op.drop_table("alert_events", schema="finex")

