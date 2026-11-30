"""S6-MR01: create news_articles, sentiment_scores, fraud_checks, and fraud_feedback tables.

Note: The Sprint 6 task title references ``fx_009``, which is already occupied by
``fx_009_s2_pa06_watchlists.py`` (and ``fx_010``/``fx_011`` by S5-MR01). This
migration uses the next free ``fx_`` sequence (``fx_012``) and extends the
single Alembic head ``s4li02_retirement_plans``.

Revision ID: s6mr01_fx012
Revises: s4li02_retirement_plans
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

from alembic import op

revision: str = "s6mr01_fx012"
down_revision: Union[str, Sequence[str], None] = "s4li02_retirement_plans"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. User-independent market news articles (S6-MR02 RSS ingest, deduped by url_hash)
    op.create_table(
        "news_articles",
        sa.Column("article_id", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("url_hash", sa.String(length=64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("ticker", sa.String(length=32), nullable=True),
        sa.Column("published_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("article_id", name="pk_news_articles"),
        sa.UniqueConstraint("url_hash", name="uq_news_articles_url_hash"),
        schema="finex",
    )
    op.create_index(
        "ix_news_articles_published_at",
        "news_articles",
        ["published_at"],
        unique=False,
        schema="finex",
    )
    op.create_index(
        "ix_news_articles_ticker_published_at",
        "news_articles",
        ["ticker", "published_at"],
        unique=False,
        schema="finex",
    )

    # 2. Pre-computed informational sentiment scores (S6-MI01 / S6-PA01)
    op.create_table(
        "sentiment_scores",
        sa.Column("score_id", sa.Text(), nullable=False),
        sa.Column("article_id", sa.Text(), nullable=False),
        sa.Column("ticker", sa.String(length=32), nullable=True),
        sa.Column("label", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column(
            "is_informational",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("scored_at", TIMESTAMP(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["finex.news_articles.article_id"],
            name="fk_sentiment_scores_article_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("score_id", name="pk_sentiment_scores"),
        sa.UniqueConstraint(
            "article_id",
            "model_version",
            name="uq_sentiment_scores_article_model",
        ),
        sa.CheckConstraint(
            "label IN ('positive', 'negative', 'neutral')",
            name="ck_sentiment_scores_label",
        ),
        sa.CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_sentiment_scores_confidence",
        ),
        schema="finex",
    )
    op.create_index(
        "ix_sentiment_scores_ticker_scored_at",
        "sentiment_scores",
        ["ticker", "scored_at"],
        unique=False,
        schema="finex",
    )
    op.create_index(
        "ix_sentiment_scores_article_id",
        "sentiment_scores",
        ["article_id"],
        unique=False,
        schema="finex",
    )

    # 3. User-scoped fraud / scam analysis checks (S6-PA02, stores redacted text only)
    op.create_table(
        "fraud_checks",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("check_id", sa.Text(), nullable=False),
        sa.Column("redacted_text", sa.Text(), nullable=False),
        sa.Column("risk_score", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column(
            "matched_rules_json",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column("classifier_label", sa.String(length=40), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["finex.users.user_id"],
            name="fk_fraud_checks_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "check_id", name="pk_fraud_checks"),
        sa.CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_fraud_checks_risk_level",
        ),
        sa.CheckConstraint(
            "risk_score >= 0.0 AND risk_score <= 1.0",
            name="ck_fraud_checks_risk_score",
        ),
        schema="finex",
    )
    op.create_index(
        "ix_fraud_checks_user_created_at",
        "fraud_checks",
        ["user_id", "created_at"],
        unique=False,
        schema="finex",
    )

    # 4. User-scoped false-positive & fraud feedback (S6-PA02)
    op.create_table(
        "fraud_feedback",
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("feedback_id", sa.Text(), nullable=False),
        sa.Column("check_id", sa.Text(), nullable=False),
        sa.Column("is_false_positive", sa.Boolean(), nullable=False),
        sa.Column("feedback_label", sa.String(length=40), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "check_id"],
            ["finex.fraud_checks.user_id", "finex.fraud_checks.check_id"],
            name="fk_fraud_feedback_check_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "feedback_id", name="pk_fraud_feedback"),
        schema="finex",
    )
    op.create_index(
        "ix_fraud_feedback_user_check_id",
        "fraud_feedback",
        ["user_id", "check_id"],
        unique=False,
        schema="finex",
    )


def downgrade() -> None:
    op.drop_index("ix_fraud_feedback_user_check_id", table_name="fraud_feedback", schema="finex")
    op.drop_table("fraud_feedback", schema="finex")

    op.drop_index("ix_fraud_checks_user_created_at", table_name="fraud_checks", schema="finex")
    op.drop_table("fraud_checks", schema="finex")

    op.drop_index("ix_sentiment_scores_article_id", table_name="sentiment_scores", schema="finex")
    op.drop_index(
        "ix_sentiment_scores_ticker_scored_at", table_name="sentiment_scores", schema="finex"
    )
    op.drop_table("sentiment_scores", schema="finex")

    op.drop_index(
        "ix_news_articles_ticker_published_at", table_name="news_articles", schema="finex"
    )
    op.drop_index("ix_news_articles_published_at", table_name="news_articles", schema="finex")
    op.drop_table("news_articles", schema="finex")
