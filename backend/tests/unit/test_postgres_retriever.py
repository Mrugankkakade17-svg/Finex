"""Unit tests for FinEx S5-MI02: PostgreSQL Hybrid Retriever with Rank Fusion.

Tests:
1. Pure Reciprocal Rank Fusion (RRF) math, rank tracking, weights, tie-breaking.
2. Input validation for queries, top_k, candidate limits, and lengths.
3. Multi-tenant isolation at SQL query generation and parameter binding level.
4. Stop-word resilience and full-text tsquery construction.
5. Error handling: DB disconnection -> DatabaseUnavailableError,
   embedding failure -> EmbeddingRetrievalError.
6. Sync and async retrieval execution.
"""

from __future__ import annotations

import math
from typing import Any
from unittest.mock import MagicMock, patch

import psycopg
import pytest

from app.ports.adapters.postgres_retriever import (
    DatabaseUnavailableError,
    EmbeddingRetrievalError,
    PostgresRetriever,
    QueryValidationError,
    reciprocal_rank_fusion,
)
from app.ports.embedding_port import EmbeddingPort
from app.ports.retriever import RetrievedChunk

# ===========================================================================
# 1. Reciprocal Rank Fusion (RRF) Pure Math & Logic Tests
# ===========================================================================


def test_rrf_math_and_hybrid_channel_attribution():
    """Verify exact formula: score = 1/(k + r_v) + 1/(k + r_k)."""
    k = 60
    c1_v = RetrievedChunk(
        chunk_id="chunk_1",
        text="Text 1",
        source="doc1",
        score=0.9,
        retriever_version="test",
        document_id="1",
        title="Doc 1",
        metadata={"user_id": None},
    )
    c2_v = RetrievedChunk(
        chunk_id="chunk_2",
        text="Text 2",
        source="doc2",
        score=0.8,
        retriever_version="test",
    )

    c1_k = RetrievedChunk(
        chunk_id="chunk_1",
        text="Text 1",
        source="doc1",
        score=0.5,
        retriever_version="test",
        document_id="1",
        title="Doc 1",
    )
    c3_k = RetrievedChunk(
        chunk_id="chunk_3",
        text="Text 3",
        source="doc3",
        score=0.4,
        retriever_version="test",
    )

    # Vector results: [chunk_1 (rank 1), chunk_2 (rank 2)]
    # Keyword results: [chunk_1 (rank 1), chunk_3 (rank 2)]
    fused = reciprocal_rank_fusion(
        vector_results=[c1_v, c2_v],
        keyword_results=[c1_k, c3_k],
        top_k=5,
        rrf_k=k,
    )

    assert len(fused) == 3

    # chunk_1 is rank 1 in both: 1/(60+1) + 1/(60+1) = 2/61 ≈ 0.03278688
    expected_score_c1 = (1.0 / (60 + 1)) + (1.0 / (60 + 1))
    assert fused[0].chunk_id == "chunk_1"
    assert math.isclose(fused[0].score, round(expected_score_c1, 6), abs_tol=1e-5)
    assert fused[0].vector_rank == 1
    assert fused[0].keyword_rank == 1
    assert fused[0].channel == "hybrid"
    assert fused[0].document_id == "1"
    assert fused[0].title == "Doc 1"

    # chunk_2 is rank 2 in vector only: 1/(60+2) = 1/62 ≈ 0.016129
    # chunk_3 is rank 2 in keyword only: 1/(60+2) = 1/62 ≈ 0.016129
    # Ties broken by min_rank (both 2), then alphabetically by chunk_id ("chunk_2" < "chunk_3")
    assert fused[1].chunk_id == "chunk_2"
    assert math.isclose(fused[1].score, round(1.0 / 62, 6), abs_tol=1e-5)
    assert fused[1].vector_rank == 2
    assert fused[1].keyword_rank is None
    assert fused[1].channel == "vector"

    assert fused[2].chunk_id == "chunk_3"
    assert math.isclose(fused[2].score, round(1.0 / 62, 6), abs_tol=1e-5)
    assert fused[2].vector_rank is None
    assert fused[2].keyword_rank == 2
    assert fused[2].channel == "keyword"


def test_rrf_weighting():
    """Verify vector_weight and keyword_weight scale the reciprocal rank."""
    c1 = RetrievedChunk("c1", "t", "s", 0.9, "v")
    c2 = RetrievedChunk("c2", "t", "s", 0.8, "v")

    # c1 is rank 1 vector, c2 is rank 1 keyword
    # vector_weight = 2.0, keyword_weight = 0.5
    fused = reciprocal_rank_fusion(
        vector_results=[c1],
        keyword_results=[c2],
        top_k=2,
        rrf_k=60,
        vector_weight=2.0,
        keyword_weight=0.5,
    )

    # c1: 2.0 / 61 ≈ 0.0327868
    # c2: 0.5 / 61 ≈ 0.0081967
    assert fused[0].chunk_id == "c1"
    assert math.isclose(fused[0].score, round(2.0 / 61, 6), abs_tol=1e-5)
    assert fused[1].chunk_id == "c2"
    assert math.isclose(fused[1].score, round(0.5 / 61, 6), abs_tol=1e-5)


def test_rrf_top_k_bounding():
    """Verify top_k bounds output length exactly."""
    v_chunks = [RetrievedChunk(f"v_{i}", f"Text {i}", "src", 0.5, "v") for i in range(10)]
    k_chunks = [RetrievedChunk(f"k_{i}", f"Text {i}", "src", 0.5, "v") for i in range(10)]

    fused = reciprocal_rank_fusion(v_chunks, k_chunks, top_k=3)
    assert len(fused) == 3


def test_rrf_empty_inputs():
    """Verify graceful handling when one or both channels return empty lists."""
    c1 = RetrievedChunk("c1", "t", "s", 0.9, "v")

    assert reciprocal_rank_fusion([], [], top_k=5) == []

    v_only = reciprocal_rank_fusion([c1], [], top_k=5)
    assert len(v_only) == 1
    assert v_only[0].chunk_id == "c1"
    assert v_only[0].channel == "vector"

    k_only = reciprocal_rank_fusion([], [c1], top_k=5)
    assert len(k_only) == 1
    assert k_only[0].chunk_id == "c1"
    assert k_only[0].channel == "keyword"


def test_rrf_invalid_parameters():
    """Verify rrf_k <= 0 or top_k <= 0 validations."""
    with pytest.raises(ValueError, match="rrf_k must be a positive integer"):
        reciprocal_rank_fusion([], [], rrf_k=0)

    assert reciprocal_rank_fusion([], [], top_k=0) == []
    assert reciprocal_rank_fusion([], [], top_k=-1) == []


# ===========================================================================
# 2. Input Validation Tests
# ===========================================================================


def test_query_validation_empty_query():
    """Blank or whitespace-only queries return empty list safely."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)
    assert retriever.retrieve_sync("") == []
    assert retriever.retrieve_sync("   \n\t  ") == []


def test_query_validation_exceeds_max_length():
    """Query exceeding 4000 characters raises QueryValidationError."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)
    long_query = "a" * 4001
    with pytest.raises(QueryValidationError, match="exceeds maximum allowed length"):
        retriever.retrieve_sync(long_query)


def test_query_validation_invalid_top_k():
    """Invalid top_k values raise QueryValidationError."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)
    with pytest.raises(QueryValidationError, match="top_k must be a positive integer"):
        retriever.retrieve_sync("valid query", top_k=0)

    with pytest.raises(QueryValidationError, match="top_k must be a positive integer"):
        retriever.retrieve_sync("valid query", top_k=-5)


def test_retriever_initialization_invalid_candidate_multiplier():
    """Candidate multiplier must be >= 1."""
    with pytest.raises(QueryValidationError, match="candidate_multiplier must be >= 1"):
        PostgresRetriever(
            "postgresql://localhost:5432/finex",
            candidate_multiplier=0,
            use_fake_embeddings=True,
        )


# ===========================================================================
# 3. Multi-Tenant SQL Isolation Tests
# ===========================================================================


def test_tenant_isolation_public_corpus_sql():
    """When user_id=None, SQL strictly filters for public documents (user_id IS NULL)."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)

    executed_queries: list[tuple[str, dict[str, Any]]] = []

    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    def fake_execute(query: str, params: dict[str, Any]) -> None:
        executed_queries.append((query, params))

    mock_cursor.execute.side_effect = fake_execute
    mock_cursor.fetchall.return_value = []

    with patch.object(retriever, "_connect", return_value=mock_conn):
        retriever.retrieve_sync("asset allocation", user_id=None)

    assert len(executed_queries) == 2  # 1 vector search, 1 keyword search
    vector_sql, vector_params = executed_queries[0]
    keyword_sql, keyword_params = executed_queries[1]

    # Check vector query tenant filter
    assert "c.metadata->>'user_id' IS NULL" in vector_sql
    assert "c.metadata->>'uploaded_by' IS NULL" in vector_sql
    assert vector_params["user_id"] is None

    # Check keyword query tenant filter
    assert "c.metadata->>'user_id' IS NULL" in keyword_sql
    assert "c.metadata->>'uploaded_by' IS NULL" in keyword_sql
    assert keyword_params["user_id"] is None


def test_tenant_isolation_user_scoped_sql():
    """When user_id='usr_42', SQL allows either public documents OR usr_42 documents."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)

    executed_queries: list[tuple[str, dict[str, Any]]] = []

    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    def fake_execute(query: str, params: dict[str, Any]) -> None:
        executed_queries.append((query, params))

    mock_cursor.execute.side_effect = fake_execute
    mock_cursor.fetchall.return_value = []

    with patch.object(retriever, "_connect", return_value=mock_conn):
        retriever.retrieve_sync("asset allocation", user_id="usr_42")

    assert len(executed_queries) == 2
    vector_sql, vector_params = executed_queries[0]
    keyword_sql, keyword_params = executed_queries[1]

    assert "c.metadata->>'user_id' = %(user_id)s::text" in vector_sql
    assert vector_params["user_id"] == "usr_42"

    assert "c.metadata->>'user_id' = %(user_id)s::text" in keyword_sql
    assert keyword_params["user_id"] == "usr_42"


def test_vector_and_keyword_sql_operators_and_stopword_handling():
    """Verify <=> cosine distance operator, tsquery conversion, and stopword safety."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)

    executed_queries: list[tuple[str, dict[str, Any]]] = []
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    mock_cursor.execute.side_effect = lambda q, p: executed_queries.append((q, p))
    mock_cursor.fetchall.return_value = []

    with patch.object(retriever, "_connect", return_value=mock_conn):
        retriever.retrieve_sync("diversification")

    v_sql, v_params = executed_queries[0]
    k_sql, k_params = executed_queries[1]

    # Vector query: pgvector cosine distance operator <=>
    assert "embedding <=> %(query_vector)s::vector" in v_sql
    assert "query_vector" in v_params
    assert v_params["query_vector"].startswith("[") and v_params["query_vector"].endswith("]")

    # Keyword query: plainto_tsquery, search_vector @@ q.tsq,
    # and stopword check (q.tsq != ''::tsquery)
    assert "plainto_tsquery('english', %(query)s) AS tsq" in k_sql
    assert "q.tsq != ''::tsquery" in k_sql
    assert "c.search_vector @@ q.tsq" in k_sql
    assert k_params["query"] == "diversification"


# ===========================================================================
# 4. Error Handling Tests
# ===========================================================================


def test_database_operational_error_raises_database_unavailable_error():
    """Psycopg operational errors must map cleanly to DatabaseUnavailableError."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)

    with patch.object(
        retriever, "_connect", side_effect=psycopg.OperationalError("Connection refused")
    ):
        with pytest.raises(DatabaseUnavailableError, match="Connection refused"):
            retriever.retrieve_sync("equity")


def test_embedding_generation_failure_raises_embedding_retrieval_error():
    """Embedding generation failure must map cleanly to EmbeddingRetrievalError."""
    failing_adapter = MagicMock(spec=EmbeddingPort)
    failing_adapter.embed_text.side_effect = RuntimeError("Torch CUDA OOM")

    retriever = PostgresRetriever(
        "postgresql://localhost:5432/finex",
        embedding_adapter=failing_adapter,
    )

    with pytest.raises(EmbeddingRetrievalError, match="Failed to generate query embedding"):
        retriever.retrieve_sync("equity")


def test_embedding_dimension_mismatch_raises_embedding_retrieval_error():
    """If embedding dimension is not 384, EmbeddingRetrievalError is raised."""
    bad_dim_adapter = MagicMock(spec=EmbeddingPort)
    bad_dim_adapter.embed_text.return_value = [0.1] * 128  # Wrong dimension

    retriever = PostgresRetriever(
        "postgresql://localhost:5432/finex",
        embedding_adapter=bad_dim_adapter,
    )

    with pytest.raises(EmbeddingRetrievalError, match="expected 384, got 128"):
        retriever.retrieve_sync("equity")


# ===========================================================================
# 5. Async API Tests
# ===========================================================================


@pytest.mark.asyncio
async def test_async_retrieve_delegates_to_threadpool():
    """Async retrieve method runs retrieve_sync asynchronously."""
    retriever = PostgresRetriever("postgresql://localhost:5432/finex", use_fake_embeddings=True)

    expected_chunk = RetrievedChunk(
        chunk_id="c1",
        text="text",
        source="src",
        score=0.9,
        retriever_version="v1",
    )

    with patch.object(retriever, "retrieve_sync", return_value=[expected_chunk]) as mock_sync:
        results = await retriever.retrieve("growth fund", top_k=3, user_id="u1")
        assert results == [expected_chunk]
        mock_sync.assert_called_once_with("growth fund", 3, None, user_id="u1")
