"""S5-PA01: persist owner-scoped AI conversations and messages.

Revision ID: s5pa01_ai_conversations
Revises: s5mr01_fx011
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

from alembic import op

revision: str = "s5pa01_ai_conversations"
down_revision: Union[str, Sequence[str], None] = "s5mr01_fx011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_conversations",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("conversation_id", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["finex.users.user_id"],
            name="fk_ai_conversations_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "conversation_id", name="pk_ai_conversations"),
        schema="finex",
    )
    op.create_index(
        "ix_ai_conversations_user_updated",
        "ai_conversations",
        ["user_id", "updated_at"],
        unique=False,
        schema="finex",
    )
    op.create_table(
        "ai_conversation_messages",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("conversation_id", sa.Text(), nullable=False),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.Text(), nullable=False),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "conversation_id"],
            ["finex.ai_conversations.user_id", "finex.ai_conversations.conversation_id"],
            name="fk_ai_conversation_messages_conversation",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "conversation_id", "message_id", name="pk_ai_conversation_messages"
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_ai_conversation_message_role"),
        schema="finex",
    )
    op.create_index(
        "ix_ai_conversation_messages_order",
        "ai_conversation_messages",
        ["user_id", "conversation_id", "created_at", "message_id"],
        unique=False,
        schema="finex",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ai_conversation_messages_order", table_name="ai_conversation_messages", schema="finex"
    )
    op.drop_table("ai_conversation_messages", schema="finex")
    op.drop_index("ix_ai_conversations_user_updated", table_name="ai_conversations", schema="finex")
    op.drop_table("ai_conversations", schema="finex")
