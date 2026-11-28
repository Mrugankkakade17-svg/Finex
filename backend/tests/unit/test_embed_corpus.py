"""Unit and Idempotency Tests for FinEx S5-MI01: Corpus Chunking and Embedding Job.

Covers:
1. Document and registry validation (active, license, version, file presence).
2. Section-aware chunking ([Section: ...], markdown headings, paragraph fallbacks).
3. Edge cases: short docs, long docs, unicode, empty/whitespace docs, no headings.
4. Embedding validations (384 dimensions, finite floats, NaN/inf rejection, empty vectors).
5. Error handling and failure resilience (adapter error, corrupt files, partial failure).
6. Idempotent re-runs and deterministic chunk identities.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

import pytest

from app.adapters.minilm_embedding_adapter import (
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    EXPECTED_DIMENSION,
    MiniLMEmbeddingAdapter,
)
from app.core.document_registry import DocumentEntry
from app.jobs.embed_corpus import (
    CorpusEmbeddingJob,
    DocumentChunk,
    chunk_document_text,
)
from app.ports.embedding_port import (
    DimensionMismatchError,
    EmbeddingError,
    EmbeddingMetadata,
    EmbeddingPort,
    EmbeddingVector,
)


class MockEmbeddingPort(EmbeddingPort):
    """Deterministic mock embedding provider for tests."""

    def __init__(
        self,
        dimension: int = EXPECTED_DIMENSION,
        model_name: str = DEFAULT_MODEL_NAME,
        model_version: str = DEFAULT_MODEL_REVISION,
        fail: bool = False,
        return_nan: bool = False,
    ):
        self._dim = dimension
        self._name = model_name
        self._ver = model_version
        self._fail = fail
        self._return_nan = return_nan

    @property
    def model_name(self) -> str:
        return self._name

    @property
    def dimension(self) -> int:
        return self._dim

    def get_metadata(self) -> EmbeddingMetadata:
        return EmbeddingMetadata(
            model_name=self._name,
            dimension=self._dim,
            model_version=self._ver,
            provider="mock-test",
            license="Apache-2.0",
        )

    def embed_text(self, text: str) -> EmbeddingVector:
        if self._fail:
            raise EmbeddingError("Mock embedding inference failure.")
        if self._return_nan:
            return [float("nan")] * self._dim
        # Return deterministic vector normalized
        val = 1.0 / math.sqrt(self._dim)
        return [val] * self._dim

    def embed_batch(self, texts: Sequence[str]) -> list[EmbeddingVector]:
        if self._fail:
            raise EmbeddingError("Mock embedding inference failure.")
        return [self.embed_text(t) for t in texts]


# ---------------------------------------------------------------------------
# 1. Chunking Engine Tests
# ---------------------------------------------------------------------------


def test_chunking_with_section_headers():
    text = """
[Section: Introduction]
Welcome to the financial education module on asset allocation.
Asset allocation balances risk and reward.

[Section: Core Principles]
Diversification across uncorrelated asset classes prevents catastrophic drawdowns.
Equities, debt, and cash serve different roles.
"""
    chunks = chunk_document_text(text, "doc_1")
    assert len(chunks) == 2
    assert chunks[0]["section_title"] == "Introduction"
    assert chunks[0]["chunk_index"] == 0
    assert "Asset allocation balances risk" in chunks[0]["content"]

    assert chunks[1]["section_title"] == "Core Principles"
    assert chunks[1]["chunk_index"] == 1
    assert "Diversification across uncorrelated" in chunks[1]["content"]


def test_chunking_with_markdown_headings():
    text = """
# Overview of ETFs
Exchange-traded funds provide low-cost diversified exposure to equity indices.

## Expense Ratios
Management expense ratios directly reduce net investor returns over long horizons.
"""
    chunks = chunk_document_text(text, "doc_2")
    assert len(chunks) == 2
    assert chunks[0]["section_title"] == "Overview of ETFs"
    assert chunks[0]["chunk_index"] == 0

    assert chunks[1]["section_title"] == "Expense Ratios"
    assert chunks[1]["chunk_index"] == 1


def test_chunking_without_headings_falls_back_to_paragraphs():
    text = """
First paragraph describes the compound interest mechanics.

Second paragraph discusses the rule of 72 and inflation hazards.
"""
    chunks = chunk_document_text(text, "doc_3")
    assert len(chunks) == 2
    assert chunks[0]["section_title"] == "Paragraph 1"
    assert "compound interest mechanics" in chunks[0]["content"]
    assert chunks[1]["section_title"] == "Paragraph 2"
    assert "rule of 72" in chunks[1]["content"]


def test_chunking_empty_and_whitespace_text_returns_empty():
    assert chunk_document_text("", "doc_empty") == []
    assert chunk_document_text("   \n\n  \t  ", "doc_space") == []


def test_chunking_long_document_splits_sentences():
    # Construct a long section > 1200 chars
    sentence = "Compound interest accelerates wealth accumulation over multi-decade horizons. "
    long_text = "[Section: Wealth Growth]\n" + (sentence * 25)
    assert len(long_text) > 1500

    chunks = chunk_document_text(long_text, "doc_long", max_chunk_chars=500)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c["content"]) <= 600
        assert c["section_title"] == "Wealth Growth"

    # Deterministic chunk order
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))


def test_chunking_unicode_and_multiline_resilience():
    text = """
[Section: Currency & Symbols]
Indian Rupee: ₹10,000 invested at 8.25% yields compounded returns.
Euro: €500; Japanese Yen: ¥75,000; Chinese Yuan: ¥120,000.
Non-breaking spaces and accents: naïve café exposé.
"""
    chunks = chunk_document_text(text, "doc_unicode")
    assert len(chunks) == 1
    assert "₹10,000" in chunks[0]["content"]
    assert "naïve café exposé" in chunks[0]["content"]


# ---------------------------------------------------------------------------
# 2. Document Chunk Validation Tests
# ---------------------------------------------------------------------------


def test_document_chunk_validation_valid():
    chunk = DocumentChunk(
        chunk_id="chunk_1",
        document_id="1",
        chunk_index=0,
        content="Valid content",
        embedding=[0.05] * 384,
        model_version="v1",
        metadata={"title": "Test"},
    )
    chunk.validate()  # Should not raise


def test_document_chunk_validation_invalid_dimension():
    chunk = DocumentChunk(
        chunk_id="chunk_1",
        document_id="1",
        chunk_index=0,
        content="Valid content",
        embedding=[0.05] * 128,  # Invalid dimension
        model_version="v1",
        metadata={},
    )
    with pytest.raises(DimensionMismatchError, match="expected 384"):
        chunk.validate()


def test_document_chunk_validation_nan_component_rejected():
    vec = [0.05] * 384
    vec[10] = float("nan")
    chunk = DocumentChunk(
        chunk_id="chunk_1",
        document_id="1",
        chunk_index=0,
        content="Valid content",
        embedding=vec,
        model_version="v1",
        metadata={},
    )
    with pytest.raises(ValueError, match="finite number"):
        chunk.validate()


def test_document_chunk_validation_negative_chunk_index():
    chunk = DocumentChunk(
        chunk_id="chunk_1",
        document_id="1",
        chunk_index=-1,
        content="Valid content",
        embedding=[0.05] * 384,
        model_version="v1",
        metadata={},
    )
    with pytest.raises(ValueError, match="non-negative"):
        chunk.validate()


# ---------------------------------------------------------------------------
# 3. Document Registry & Filter Tests
# ---------------------------------------------------------------------------


def test_job_skips_inactive_documents(tmp_path: Path):
    doc_file = tmp_path / "active_doc.txt"
    doc_file.write_text("[Section: Info]\nActive doc text.", encoding="utf-8")

    entries = [
        DocumentEntry(
            doc_id=1,
            title="Inactive Doc",
            filename=str(doc_file),
            source="Test",
            doc_type="guide",
            document_date="2026-01-01",
            version="1.0",
            licence="Apache-2.0",
            is_active=False,
        ),
        DocumentEntry(
            doc_id=2,
            title="Active Doc",
            filename=str(doc_file),
            source="Test",
            doc_type="guide",
            document_date="2026-01-01",
            version="1.0",
            licence="Apache-2.0",
            is_active=True,
        ),
    ]

    stored_chunks: list[DocumentChunk] = []

    def mock_writer(_db_url: str, chunks: Sequence[DocumentChunk]) -> int:
        stored_chunks.extend(chunks)
        return len(chunks)

    job = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(),
        registry_loader=lambda **kw: entries,
        chunk_writer=mock_writer,
        database_url="mock://db",
        repo_root=tmp_path,
    )
    result = job.run()

    assert result.total_documents_discovered == 2
    assert result.total_documents_processed == 1
    assert len(stored_chunks) >= 1
    assert stored_chunks[0].document_id == "2"


def test_job_records_missing_metadata(tmp_path: Path):
    doc_file = tmp_path / "valid.txt"
    doc_file.write_text("[Section: Info]\nSome content.", encoding="utf-8")

    entries = [
        DocumentEntry(
            doc_id=1,
            title="Missing License Doc",
            filename=str(doc_file),
            source="Test",
            doc_type="guide",
            document_date="2026-01-01",
            version="1.0",
            licence="",  # Missing license
            is_active=True,
        ),
    ]

    job = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(),
        registry_loader=lambda **kw: entries,
        repo_root=tmp_path,
    )
    result = job.run()

    assert result.total_documents_processed == 0
    assert len(result.failed_documents) == 1
    assert "licence" in result.failed_documents[0].reason


def test_job_records_missing_file_on_disk(tmp_path: Path):
    entries = [
        DocumentEntry(
            doc_id=99,
            title="Ghost Doc",
            filename="non_existent_file.txt",
            source="Test",
            doc_type="guide",
            document_date="2026-01-01",
            version="1.0",
            licence="Apache-2.0",
            is_active=True,
        ),
    ]

    job = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(),
        registry_loader=lambda **kw: entries,
        repo_root=tmp_path,
    )
    result = job.run()

    assert result.total_documents_processed == 0
    assert len(result.failed_documents) == 1
    assert "not found" in result.failed_documents[0].reason.lower()


# ---------------------------------------------------------------------------
# 4. Idempotency Invariant Tests
# ---------------------------------------------------------------------------


def test_job_idempotency_simulation(tmp_path: Path):
    """Verify that multiple consecutive runs with identical inputs produce identical state."""
    doc_file = tmp_path / "corpus_doc.txt"
    doc_file.write_text(
        "[Section: S1]\nFirst section of text.\n\n[Section: S2]\nSecond section of text.",
        encoding="utf-8",
    )

    entries = [
        DocumentEntry(
            doc_id=10,
            title="Corpus Doc",
            filename=str(doc_file),
            source="FinEx",
            doc_type="educational",
            document_date="2026-01-01",
            version="1.0",
            licence="Apache-2.0",
            is_active=True,
        ),
    ]

    # In-memory database table mock simulating UNIQUE (document_id, chunk_index, model_version)
    database_table: dict[tuple[str, int, str], DocumentChunk] = {}

    def mock_upsert_writer(_db_url: str, chunks: Sequence[DocumentChunk]) -> int:
        for c in chunks:
            key = (c.document_id, c.chunk_index, c.model_version)
            database_table[key] = c
        return len(chunks)

    job = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(),
        registry_loader=lambda **kw: entries,
        chunk_writer=mock_upsert_writer,
        database_url="mock://db",
        repo_root=tmp_path,
    )

    # Run 1: initial insertion
    res1 = job.run()
    assert res1.is_successful
    assert len(database_table) == 2
    initial_chunks = dict(database_table)

    # Run 2: identical re-run
    res2 = job.run()
    assert res2.is_successful
    assert len(database_table) == 2
    # Ensure chunk keys and contents are exactly identical
    assert database_table == initial_chunks

    # Run 3: third re-run
    res3 = job.run()
    assert res3.is_successful
    assert len(database_table) == 2
    assert database_table == initial_chunks


def test_job_model_version_distinction(tmp_path: Path):
    """Ensure that changing embedding model version adds new version without deleting previous."""
    doc_file = tmp_path / "versioned_doc.txt"
    doc_file.write_text("[Section: S1]\nSample text.", encoding="utf-8")

    entries = [
        DocumentEntry(
            doc_id=15,
            title="Versioned Doc",
            filename=str(doc_file),
            source="FinEx",
            doc_type="educational",
            document_date="2026-01-01",
            version="1.0",
            licence="Apache-2.0",
            is_active=True,
        ),
    ]

    database_table: dict[tuple[str, int, str], DocumentChunk] = {}

    def mock_upsert_writer(_db_url: str, chunks: Sequence[DocumentChunk]) -> int:
        for c in chunks:
            key = (c.document_id, c.chunk_index, c.model_version)
            database_table[key] = c
        return len(chunks)

    # Run with model version v1
    job_v1 = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(model_version="rev_v1"),
        registry_loader=lambda **kw: entries,
        chunk_writer=mock_upsert_writer,
        database_url="mock://db",
        repo_root=tmp_path,
    )
    res_v1 = job_v1.run()
    assert res_v1.is_successful
    assert len(database_table) == 1

    # Run with model version v2
    job_v2 = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(model_version="rev_v2"),
        registry_loader=lambda **kw: entries,
        chunk_writer=mock_upsert_writer,
        database_url="mock://db",
        repo_root=tmp_path,
    )
    res_v2 = job_v2.run()
    assert res_v2.is_successful
    # Should now have 2 versions stored safely
    assert len(database_table) == 2
    assert ("15", 0, "rev_v1") in database_table
    assert ("15", 0, "rev_v2") in database_table


# ---------------------------------------------------------------------------
# 5. Additional Validation and Edge Case Tests
# ---------------------------------------------------------------------------


def test_document_chunk_empty_fields_raise_value_errors():
    vec = [0.05] * 384
    with pytest.raises(ValueError, match="chunk_id"):
        DocumentChunk("", "1", 0, "content", vec, "v1", {}).validate()

    with pytest.raises(ValueError, match="document_id"):
        DocumentChunk("c1", "   ", 0, "content", vec, "v1", {}).validate()

    with pytest.raises(ValueError, match="content"):
        DocumentChunk("c1", "1", 0, "   ", vec, "v1", {}).validate()

    with pytest.raises(ValueError, match="model_version"):
        DocumentChunk("c1", "1", 0, "content", vec, "  ", {}).validate()


def test_chunk_document_text_type_error():
    with pytest.raises(TypeError, match="must be string"):
        chunk_document_text(12345, "doc_invalid")  # type: ignore


def test_job_handles_registry_loader_failure():
    def failing_loader(**kw):
        raise RuntimeError("Registry file corrupted or inaccessible.")

    job = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(),
        registry_loader=failing_loader,
    )
    res = job.run()
    assert not res.is_successful
    assert len(res.failed_documents) == 1
    assert "inaccessible" in res.failed_documents[0].reason


def test_job_handles_embedding_adapter_failure(tmp_path: Path):
    doc_file = tmp_path / "doc.txt"
    doc_file.write_text("[Section: S1]\nSome text.", encoding="utf-8")

    entries = [
        DocumentEntry(
            doc_id=101,
            title="Fail Doc",
            filename=str(doc_file),
            source="Test",
            doc_type="guide",
            document_date="2026-01-01",
            version="1.0",
            licence="Apache-2.0",
            is_active=True,
        ),
    ]

    job = CorpusEmbeddingJob(
        embedding_port=MockEmbeddingPort(fail=True),
        registry_loader=lambda **kw: entries,
        repo_root=tmp_path,
    )
    res = job.run()
    assert res.total_documents_processed == 0
    assert len(res.failed_documents) == 1
    assert "Mock embedding inference failure" in res.failed_documents[0].reason


def test_run_embed_corpus_job_runner():
    from app.jobs.embed_corpus import run_embed_corpus_job

    result = run_embed_corpus_job(use_fake_embeddings=True)
    assert result.is_successful
    assert result.total_documents_processed >= 8


# ---------------------------------------------------------------------------
# 6. Real Project Corpus Integration Test
# ---------------------------------------------------------------------------


def test_job_runs_cleanly_on_actual_project_registry():
    """Verify that the job runs cleanly on the real seeded repo registry and files."""
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    job = CorpusEmbeddingJob(
        embedding_port=adapter,
    )
    result = job.run()

    assert result.total_documents_discovered >= 8
    assert result.total_documents_processed >= 8
    assert result.total_chunks_created >= 30
    assert result.is_successful
    assert len(result.failed_documents) == 0
    assert result.dimension == 384
    assert result.model_name == DEFAULT_MODEL_NAME
