"""Contract tests for FinEx S5-MI01: Chunking and Embedding Job.

Verifies:
1. Compatibility with EmbeddingPort protocol and MiniLMEmbeddingAdapter.
2. Embedding output dimension (384), model metadata, and license.
3. Invariant constraints of finex.document_chunks table schema.
"""

from __future__ import annotations

from app.adapters.minilm_embedding_adapter import (
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    MiniLMEmbeddingAdapter,
)
from app.jobs.embed_corpus import CorpusEmbeddingJob, DocumentChunk
from app.ports.embedding_port import EmbeddingPort


def test_minilm_adapter_satisfies_embedding_port_contract():
    adapter = MiniLMEmbeddingAdapter(use_fake=True)
    assert isinstance(adapter, EmbeddingPort)
    assert adapter.dimension == 384
    assert adapter.model_name == DEFAULT_MODEL_NAME

    meta = adapter.get_metadata()
    assert meta.dimension == 384
    assert meta.model_name == DEFAULT_MODEL_NAME
    assert meta.license == "Apache-2.0"
    assert meta.model_version == DEFAULT_MODEL_REVISION


def test_document_chunk_contract_schema_and_types():
    chunk = DocumentChunk(
        chunk_id="chunk_doc1_0_e4ce9877",
        document_id="1",
        chunk_index=0,
        content="Educational text about equity investing.",
        embedding=[0.05] * 384,
        model_version="e4ce9877abf3ed59ced85d227e74ce20d8059e63",
        metadata={
            "doc_id": 1,
            "title": "Global Equity Fund Factsheet",
            "section_title": "Overview",
            "licence": "Apache-2.0",
            "version": "1.0",
        },
    )
    chunk.validate()

    assert chunk.chunk_id.startswith("chunk_")
    assert chunk.document_id == "1"
    assert chunk.chunk_index == 0
    assert len(chunk.embedding) == 384
    assert chunk.metadata["doc_id"] == 1
    assert chunk.metadata["licence"] == "Apache-2.0"


def test_job_adapter_injection_preserves_contract():
    fake_adapter = MiniLMEmbeddingAdapter(use_fake=True)
    job = CorpusEmbeddingJob(embedding_port=fake_adapter)
    assert job.embedding_port is fake_adapter
    assert job.embedding_port.dimension == 384
