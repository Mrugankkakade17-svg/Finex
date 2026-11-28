"""S5-MR01: store document chunks and MiniLM embeddings in pgvector.

Revision ID: s5mr01_fx010
Revises: s3li02_goal_contributions
"""

from typing import Sequence, Union

from alembic import op

revision: str = "s5mr01_fx010"
down_revision: Union[str, Sequence[str], None] = "s3li02_goal_contributions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # pgvector is shared database infrastructure, so downgrade deliberately
    # leaves the extension installed for any other tables that may use it.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE finex.document_chunks (
            chunk_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
            content TEXT NOT NULL,
            embedding vector(384) NOT NULL,
            model_version TEXT NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_document_chunks_document_position_model
                UNIQUE (document_id, chunk_index, model_version)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX ix_document_chunks_embedding_hnsw
        ON finex.document_chunks
        USING hnsw (embedding vector_cosine_ops)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS finex.ix_document_chunks_embedding_hnsw")
    op.execute("DROP TABLE IF EXISTS finex.document_chunks")
