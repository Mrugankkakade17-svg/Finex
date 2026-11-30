"""S7-MI01: Operational feature flags table for cross-process kill switches.

Revision ID: s7mi01_fx013
Revises: s5mr02_fx012
"""

from typing import Sequence, Union

from alembic import op

revision: str = "s7mi01_fx013"
down_revision: Union[str, Sequence[str], None] = "s5mr02_fx012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS finex.operational_feature_flags (
            flag_key VARCHAR(100) PRIMARY KEY,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            description TEXT NOT NULL,
            owner VARCHAR(100) NOT NULL,
            safe_fallback TEXT NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_by VARCHAR(100) NOT NULL DEFAULT 'system'
        );
        """
    )
    op.execute(
        """
        INSERT INTO finex.operational_feature_flags (
            flag_key, enabled, description, owner, safe_fallback, updated_at, updated_by
        )
        VALUES
            (
                'FEATURE_AI_ASSISTANT',
                TRUE,
                'Enable Grounded RAG conversational learning assistant',
                'P6-AI-QA',
                'Show static curriculum directory if disabled',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_PAPER_TRADING',
                TRUE,
                'Simulated order placement and virtual balance ledger',
                'P2-API-Identity',
                'Show read-only simulated holdings if disabled',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_SPENDING_IMPORT',
                TRUE,
                'CSV upload for monthly spending categorization',
                'P3-Data-Quality',
                'Manual transaction input only',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_PROVIDER_OLLAMA',
                TRUE,
                'Local Ollama LLM provider (Primary tier)',
                'P6-AI-Cascade',
                'Cascade to Google Gemini hosted provider',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_PROVIDER_GEMINI',
                TRUE,
                'Google Gemini hosted LLM provider (Hosted tier 1)',
                'P6-AI-Cascade',
                'Cascade to Groq hosted provider',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_PROVIDER_GROQ',
                TRUE,
                'Groq hosted LLM provider (Hosted tier 2)',
                'P6-AI-Cascade',
                'Cascade to Cloudflare Workers AI provider',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_PROVIDER_CLOUDFLARE',
                TRUE,
                'Cloudflare Workers AI LLM provider (Hosted tier 3)',
                'P6-AI-Cascade',
                'Cascade to offline deterministic fallback',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_PROVIDER_DETERMINISTIC',
                TRUE,
                'Offline deterministic fallback provider (Final tier)',
                'P6-AI-Cascade',
                'Clean unavailable response',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_JOB_EMBED_CORPUS',
                TRUE,
                'Corpus chunking and vector embedding background job',
                'P5-Search-RAG',
                'Skip job execution safely with zero side effects',
                CURRENT_TIMESTAMP,
                'migration'
            ),
            (
                'FEATURE_JOB_SNAPSHOT_PORTFOLIOS',
                TRUE,
                'Daily portfolio valuation and asset allocation snapshots job',
                'P2-Portfolio-Ledger',
                'Skip job execution safely with zero side effects',
                CURRENT_TIMESTAMP,
                'migration'
            )
        ON CONFLICT (flag_key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS finex.operational_feature_flags CASCADE;")
