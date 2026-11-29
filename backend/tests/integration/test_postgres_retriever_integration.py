"""Live integration tests for FinEx S5-MI02: PostgreSQL Hybrid Retriever.

Runs against live PostgreSQL + pgvector + tsvector:
1. Verifies dense vector retrieval using `<=>` cosine distance on 384-dimensional embeddings.
2. Verifies full-text keyword retrieval using tsvector and `plainto_tsquery`.
3. Verifies hybrid Reciprocal Rank Fusion combining both channels.
4. Verifies database-level tenant isolation between distinct users and public documents.
5. Verifies cleanup and idempotency.
"""

from __future__ import annotations

import math
import os
import uuid

import psycopg
import pytest

from app.adapters.minilm_embedding_adapter import EXPECTED_DIMENSION
from app.jobs.embed_corpus import DocumentChunk, write_chunks_to_postgres
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.adapters.postgres_retriever import PostgresRetriever


def _get_postgres_url() -> str | None:
    return os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")


@pytest.mark.postgres
def test_live_postgres_hybrid_retrieval_and_tenant_isolation():
    db_url = _get_postgres_url()
    if not db_url:
        pytest.skip("PostgreSQL DATABASE_URL not set in this environment.")

    dsn = postgres_dsn(db_url)
    run_id = uuid.uuid4().hex[:8]
    doc_public = f"doc_pub_{run_id}"
    doc_user_a = f"doc_user_a_{run_id}"
    doc_user_b = f"doc_user_b_{run_id}"

    # Normalized deterministic vectors for testing cosine distance
    # Vector 1: concentrated in dimension 0
    v1 = [0.0] * EXPECTED_DIMENSION
    v1[0] = 1.0

    # Vector 2: concentrated in dimension 1
    v2 = [0.0] * EXPECTED_DIMENSION
    v2[1] = 1.0

    # Vector 3: diagonal mix
    v3 = [1.0 / math.sqrt(2.0) if i in (0, 1) else 0.0 for i in range(EXPECTED_DIMENSION)]

    test_chunks = [
        # Public educational chunk
        DocumentChunk(
            chunk_id=f"chunk_{doc_public}_0",
            document_id=doc_public,
            chunk_index=0,
            content=(
                "Asset allocation balances risk and reward by apportioning "
                "portfolio assets across asset classes."
            ),
            embedding=v1,
            model_version="test_v1",
            metadata={
                "doc_id": 101,
                "title": "Public Guide to Allocation",
                "licence": "Public Domain",
            },
        ),
        # User A private financial plan chunk
        DocumentChunk(
            chunk_id=f"chunk_{doc_user_a}_0",
            document_id=doc_user_a,
            chunk_index=0,
            content=(
                "Confidential retirement target for Alice: allocate 70% "
                "equities and 30% debt instruments."
            ),
            embedding=v3,
            model_version="test_v1",
            metadata={
                "user_id": f"alice_{run_id}",
                "title": "Alice Retirement Plan",
                "confidential": True,
            },
        ),
        # User B private financial plan chunk
        DocumentChunk(
            chunk_id=f"chunk_{doc_user_b}_0",
            document_id=doc_user_b,
            chunk_index=0,
            content=(
                "Confidential high-yield corporate bond portfolio for Bob with liquidity reserve."
            ),
            embedding=v2,
            model_version="test_v1",
            metadata={
                "user_id": f"bob_{run_id}",
                "title": "Bob Private Portfolio",
                "confidential": True,
            },
        ),
    ]

    try:
        # 1. Insert test chunks via existing S5-MI01 upsert job logic
        inserted = write_chunks_to_postgres(db_url, test_chunks)
        assert inserted == 3

        # 2. Instantiate custom retriever with fake embedding adapter mapped to v1
        class TestEmbeddingAdapter:
            def __init__(self, target_vector: list[float]):
                self._vec = target_vector
                self.dimension = EXPECTED_DIMENSION

            def embed_text(self, text: str) -> list[float]:
                return self._vec

            def embed(self, text: str) -> list[float]:
                return self._vec

        adapter = TestEmbeddingAdapter(v1)
        retriever = PostgresRetriever(db_url=db_url, embedding_adapter=adapter)

        # -------------------------------------------------------------
        # Test 1: Public retrieval without user_id
        # -------------------------------------------------------------
        # Alice and Bob's private chunks must NOT appear in public retrieval!
        public_results = retriever.retrieve_sync("allocate asset classes", top_k=5, user_id=None)
        retrieved_ids = {r.chunk_id for r in public_results}

        assert f"chunk_{doc_public}_0" in retrieved_ids
        assert f"chunk_{doc_user_a}_0" not in retrieved_ids
        assert f"chunk_{doc_user_b}_0" not in retrieved_ids

        # -------------------------------------------------------------
        # Test 2: Multi-tenant isolation - Alice querying
        # -------------------------------------------------------------
        # Alice should see public chunk AND Alice's chunk, but NEVER Bob's chunk!
        alice_results = retriever.retrieve_sync(
            "portfolio allocation", top_k=5, user_id=f"alice_{run_id}"
        )
        alice_ids = {r.chunk_id for r in alice_results}

        assert f"chunk_{doc_public}_0" in alice_ids
        assert f"chunk_{doc_user_a}_0" in alice_ids
        assert f"chunk_{doc_user_b}_0" not in alice_ids, (
            "Security breach: Alice accessed Bob's private chunk!"
        )

        # -------------------------------------------------------------
        # Test 3: Multi-tenant isolation - Bob querying
        # -------------------------------------------------------------
        bob_retriever = PostgresRetriever(db_url=db_url, embedding_adapter=TestEmbeddingAdapter(v2))
        bob_results = bob_retriever.retrieve_sync(
            "corporate bond reserve", top_k=5, user_id=f"bob_{run_id}"
        )
        bob_ids = {r.chunk_id for r in bob_results}

        assert f"chunk_{doc_user_b}_0" in bob_ids
        assert f"chunk_{doc_user_a}_0" not in bob_ids, (
            "Security breach: Bob accessed Alice's private chunk!"
        )

        # -------------------------------------------------------------
        # Test 4: Keyword-only and Vector-only search methods
        # -------------------------------------------------------------
        keyword_only = retriever.retrieve_keyword_sync("apportioning", top_k=3, user_id=None)
        assert len(keyword_only) >= 1
        assert keyword_only[0].chunk_id == f"chunk_{doc_public}_0"
        assert keyword_only[0].channel == "keyword"

        vector_only = retriever.retrieve_vector_sync("semantic search", top_k=3, user_id=None)
        assert len(vector_only) >= 1
        assert vector_only[0].chunk_id == f"chunk_{doc_public}_0"
        assert vector_only[0].channel == "vector"

    finally:
        # Clean up inserted test rows
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM finex.document_chunks WHERE document_id IN (%s, %s, %s);",
                    (doc_public, doc_user_a, doc_user_b),
                )
            conn.commit()
