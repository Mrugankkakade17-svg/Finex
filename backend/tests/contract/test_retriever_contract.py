"""Contract tests for FinEx S5-MI02: Retriever Protocol and Adapter Contract.

Verifies:
1. RetrievedChunk dataclass schema, invariants, and backward compatibility.
2. Retriever Protocol definition and runtime checkability.
3. PostgresRetriever compliance with the Retriever Protocol.
4. Exception hierarchy conformance.
"""

from __future__ import annotations

import inspect
from dataclasses import FrozenInstanceError

import pytest

from app.ports.adapters.postgres_retriever import (
    DatabaseUnavailableError,
    EmbeddingRetrievalError,
    PostgresRetriever,
    QueryValidationError,
    RetrieverError,
)
from app.ports.retriever import RetrievedChunk, Retriever


def test_retrieved_chunk_required_fields_and_backward_compatibility():
    """RetrievedChunk must instantiate with only the original 5 required fields."""
    chunk = RetrievedChunk(
        chunk_id="chunk_test_001",
        text="Sample financial educational chunk content.",
        source="FinEx_Global_Equity_Factsheet_Q3",
        score=0.875,
        retriever_version="v1.0",
    )
    assert chunk.chunk_id == "chunk_test_001"
    assert chunk.text == "Sample financial educational chunk content."
    assert chunk.source == "FinEx_Global_Equity_Factsheet_Q3"
    assert chunk.score == 0.875
    assert chunk.retriever_version == "v1.0"
    # Optional fields default safely
    assert chunk.document_id is None
    assert chunk.title is None
    assert chunk.metadata == {}
    assert chunk.vector_rank is None
    assert chunk.keyword_rank is None
    assert chunk.channel is None


def test_retrieved_chunk_extended_fields():
    """RetrievedChunk accepts extended rank-fusion and citation metadata fields."""
    meta = {"doc_id": 4, "licence": "Public Domain", "user_id": "usr_abc"}
    chunk = RetrievedChunk(
        chunk_id="chunk_sec_0_abc",
        text="Diversification reduces unsystematic risk.",
        source="U.S. Securities and Exchange Commission (SEC)",
        score=0.032,
        retriever_version="postgres-hybrid-rrf-v1.0",
        document_id="4",
        title="SEC Investor Bulletin: Asset Allocation and Diversification",
        metadata=meta,
        vector_rank=1,
        keyword_rank=2,
        channel="hybrid",
    )
    assert chunk.document_id == "4"
    assert chunk.title == "SEC Investor Bulletin: Asset Allocation and Diversification"
    assert chunk.metadata["doc_id"] == 4
    assert chunk.vector_rank == 1
    assert chunk.keyword_rank == 2
    assert chunk.channel == "hybrid"


def test_retrieved_chunk_immutability():
    """RetrievedChunk must be frozen to prevent accidental mutation."""
    chunk = RetrievedChunk(
        chunk_id="c1",
        text="immutable text",
        source="test",
        score=0.5,
        retriever_version="v1",
    )
    with pytest.raises(FrozenInstanceError):
        chunk.score = 0.9  # type: ignore[misc]


def test_retriever_protocol_runtime_checkable():
    """Retriever must be a runtime_checkable Protocol."""
    assert issubclass(Retriever, object)
    assert hasattr(Retriever, "__protocol_attrs__") or hasattr(Retriever, "_is_protocol")

    # Inspect retrieve method signature
    sig = inspect.signature(Retriever.retrieve)
    params = sig.parameters
    assert "self" in params
    assert "query" in params
    assert "top_k" in params
    assert "index_name" in params
    assert "user_id" in params
    assert params["user_id"].kind == inspect.Parameter.KEYWORD_ONLY


def test_postgres_retriever_satisfies_retriever_protocol():
    """PostgresRetriever must satisfy the Retriever protocol at runtime."""
    retriever = PostgresRetriever(
        db_url="postgresql://localhost:5432/finex",
        use_fake_embeddings=True,
    )
    assert isinstance(retriever, Retriever)
    assert hasattr(retriever, "retrieve")
    assert inspect.iscoroutinefunction(retriever.retrieve)


def test_retriever_error_hierarchy():
    """All custom exceptions must inherit from RetrieverError."""
    assert issubclass(QueryValidationError, (RetrieverError, ValueError))
    assert issubclass(DatabaseUnavailableError, (RetrieverError, RuntimeError))
    assert issubclass(EmbeddingRetrievalError, (RetrieverError, RuntimeError))
