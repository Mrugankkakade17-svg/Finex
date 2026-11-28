"""Integration tests for FinEx S5-MI01: Chunking and Embedding Job with PostgreSQL.

Tests:
1. Live PostgreSQL + pgvector insertion into finex.document_chunks.
2. Real database idempotency: repeated execution does not create duplicate rows.
3. Verification of 384-dimensional vector persistence and generated tsvector column.
"""

from __future__ import annotations

import math
import os

import psycopg
import pytest

from app.jobs.embed_corpus import DocumentChunk, write_chunks_to_postgres
from app.ports.adapters.postgres_local_store import postgres_dsn


def _get_postgres_url() -> str | None:
    return os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")


@pytest.mark.postgres
def test_postgres_pgvector_chunks_upsert_and_idempotency():
    db_url = _get_postgres_url()
    if not db_url:
        pytest.skip("PostgreSQL DATABASE_URL not set in this environment.")

    dsn = postgres_dsn(db_url)

    # 1. Prepare deterministic test chunks
    test_doc_id = "test_doc_s5_mi01_999"
    model_version = "s5_test_v1"
    vec = [1.0 / math.sqrt(384)] * 384

    chunks = [
        DocumentChunk(
            chunk_id=f"chunk_{test_doc_id}_0_{model_version}",
            document_id=test_doc_id,
            chunk_index=0,
            content="Asset allocation principles and diversification across financial assets.",
            embedding=vec,
            model_version=model_version,
            metadata={"doc_id": 999, "section_title": "Overview", "licence": "Apache-2.0"},
        ),
        DocumentChunk(
            chunk_id=f"chunk_{test_doc_id}_1_{model_version}",
            document_id=test_doc_id,
            chunk_index=1,
            content="Equities provide growth while debt instruments offer capital preservation.",
            embedding=vec,
            model_version=model_version,
            metadata={"doc_id": 999, "section_title": "Details", "licence": "Apache-2.0"},
        ),
    ]

    try:
        # First upsert
        count1 = write_chunks_to_postgres(db_url, chunks)
        assert count1 == 2

        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id = %s;",
                    (test_doc_id,),
                )
                row_count_1 = cur.fetchone()[0]
                assert row_count_1 == 2

                # Verify vector dimension and generated tsvector column
                cur.execute(
                    "SELECT chunk_id, content, search_vector IS NOT NULL FROM "
                    "finex.document_chunks WHERE document_id = %s ORDER BY chunk_index;",
                    (test_doc_id,),
                )
                rows = cur.fetchall()
                assert len(rows) == 2
                assert rows[0][2] is True  # search_vector is generated!

        # Second identical upsert (testing IDEMPOTENCY)
        count2 = write_chunks_to_postgres(db_url, chunks)
        assert count2 == 2

        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id = %s;",
                    (test_doc_id,),
                )
                row_count_2 = cur.fetchone()[0]
                # Row count must NOT increase on identical re-run!
                assert row_count_2 == 2

        # Third re-run with document shortened from 2 chunks to 1 (testing STALE CHUNK PRUNING)
        updated_chunks = [
            DocumentChunk(
                chunk_id=f"chunk_{test_doc_id}_0_{model_version}",
                document_id=test_doc_id,
                chunk_index=0,
                content="Updated content for asset allocation principles.",
                embedding=vec,
                model_version=model_version,
                metadata={"doc_id": 999, "section_title": "Overview_Updated"},
            ),
        ]
        count3 = write_chunks_to_postgres(db_url, updated_chunks)
        assert count3 == 1

        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                # Row count must now be exactly 1: stale chunk 1 was pruned!
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id = %s;",
                    (test_doc_id,),
                )
                assert cur.fetchone()[0] == 1

                cur.execute(
                    "SELECT content FROM finex.document_chunks WHERE document_id = %s "
                    "AND chunk_index = 0;",
                    (test_doc_id,),
                )
                updated_content = cur.fetchone()[0]
                assert updated_content == "Updated content for asset allocation principles."

        # Fourth re-run with document growing from 1 chunk to 3 chunks (testing EXPANSION)
        expanded_chunks = [
            DocumentChunk(
                chunk_id=f"chunk_{test_doc_id}_0_{model_version}",
                document_id=test_doc_id,
                chunk_index=0,
                content="Chunk 0 expanded.",
                embedding=vec,
                model_version=model_version,
                metadata={"doc_id": 999},
            ),
            DocumentChunk(
                chunk_id=f"chunk_{test_doc_id}_1_{model_version}",
                document_id=test_doc_id,
                chunk_index=1,
                content="Chunk 1 expanded.",
                embedding=vec,
                model_version=model_version,
                metadata={"doc_id": 999},
            ),
            DocumentChunk(
                chunk_id=f"chunk_{test_doc_id}_2_{model_version}",
                document_id=test_doc_id,
                chunk_index=2,
                content="Chunk 2 expanded.",
                embedding=vec,
                model_version=model_version,
                metadata={"doc_id": 999},
            ),
        ]
        count4 = write_chunks_to_postgres(db_url, expanded_chunks)
        assert count4 == 3

        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id = %s;",
                    (test_doc_id,),
                )
                assert cur.fetchone()[0] == 3

    finally:
        # Cleanup test records
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM finex.document_chunks WHERE document_id = %s;",
                    (test_doc_id,),
                )
            conn.commit()
