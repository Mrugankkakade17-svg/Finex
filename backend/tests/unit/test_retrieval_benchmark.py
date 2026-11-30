"""RRF algorithm correctness tests using synthetic rankings.

These tests verify rank-fusion behavior and metric arithmetic only. They are
not a retrieval-quality benchmark and do not measure PostgreSQL or embeddings.
The live retrieval evaluation is in
``tests/integration/test_postgres_retriever_integration.py``.
"""

from __future__ import annotations

from app.ports.adapters.postgres_retriever import reciprocal_rank_fusion
from app.ports.retriever import RetrievedChunk
from tests.support.retrieval_metrics import compute_retrieval_metrics


def _chunk(chunk_id: str, document_id: str) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        text=f"Synthetic text for {chunk_id}",
        source="synthetic",
        score=1.0,
        retriever_version="unit-test",
        document_id=document_id,
    )


def test_rrf_algorithm_correctness_with_synthetic_rankings():
    """Verify RRF score ordering, deduplication, ranks, and channel attribution."""
    vector_results = [_chunk("vector-first", "doc-a"), _chunk("shared", "doc-relevant")]
    keyword_results = [
        _chunk("keyword-first", "doc-b"),
        _chunk("shared", "doc-relevant"),
    ]

    fused = reciprocal_rank_fusion(
        vector_results=vector_results,
        keyword_results=keyword_results,
        top_k=3,
        rrf_k=60,
    )

    assert [chunk.chunk_id for chunk in fused] == ["shared", "keyword-first", "vector-first"]
    assert fused[0].vector_rank == 2
    assert fused[0].keyword_rank == 2
    assert fused[0].channel == "hybrid"
    assert fused[1].vector_rank is None
    assert fused[1].keyword_rank == 1
    assert fused[1].channel == "keyword"
    assert fused[2].vector_rank == 1
    assert fused[2].keyword_rank is None
    assert fused[2].channel == "vector"


def test_retrieval_metrics_use_unique_document_ranks():
    """Check document-level Recall@K, Precision@K, and MRR arithmetic."""
    metrics = compute_retrieval_metrics(
        retrieved_doc_ids=("irrelevant", "relevant-b", "irrelevant", "relevant-a"),
        expected_doc_ids=("relevant-a", "relevant-b"),
    )

    assert metrics == {
        "recall@1": 0.0,
        "precision@1": 0.0,
        "recall@3": 1.0,
        "precision@3": 2 / 3,
        "recall@5": 1.0,
        "precision@5": 0.4,
        "mrr": 0.5,
    }
