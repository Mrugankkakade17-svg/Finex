"""S5-MR01: add indexed PostgreSQL full-text search to document chunks.

Revision ID: s5mr01_fx011
Revises: s5mr01_fx010
"""

from typing import Sequence, Union

from alembic import op

revision: str = "s5mr01_fx011"
down_revision: Union[str, Sequence[str], None] = "s5mr01_fx010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE finex.document_chunks
        ADD COLUMN search_vector TSVECTOR
        GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
        """
    )
    op.execute(
        """
        CREATE INDEX ix_document_chunks_search_vector_gin
        ON finex.document_chunks
        USING gin (search_vector)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS finex.ix_document_chunks_search_vector_gin")
    op.execute("ALTER TABLE finex.document_chunks DROP COLUMN IF EXISTS search_vector")
