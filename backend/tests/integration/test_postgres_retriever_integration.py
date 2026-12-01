"""Live integration tests for FinEx S5-MI02: PostgreSQL Hybrid Retriever.

Runs against live PostgreSQL + pgvector + tsvector:
1. Verifies dense vector retrieval using `<=>` cosine distance on 384-dimensional embeddings.
2. Verifies full-text keyword retrieval using tsvector and `plainto_tsquery`.
3. Verifies hybrid Reciprocal Rank Fusion combining both channels.
4. Verifies database-level tenant isolation between distinct users and public documents.
5. Verifies cleanup of inserted test rows.
6. Measures live retrieval quality with real MiniLM embeddings on PostgreSQL 16 + pgvector.
"""

from __future__ import annotations

import json
import math
import os
import uuid
from statistics import mean
from typing import Any, Sequence

import psycopg
import pytest

from app.adapters.minilm_embedding_adapter import (
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    EXPECTED_DIMENSION,
    MiniLMEmbeddingAdapter,
)
from app.core.document_registry import (
    get_default_repo_root,
    load_document_registry,
    resolve_corpus_file_path,
)
from app.jobs.embed_corpus import DocumentChunk, chunk_document_text, write_chunks_to_postgres
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.adapters.postgres_retriever import PostgresRetriever
from app.ports.retriever import RetrievedChunk
from tests.support.retrieval_metrics import compute_retrieval_metrics

EVALUATION_DOCUMENT_IDS = ("1", "2", "3", "4", "5", "6", "7", "8")
GOLDEN_BENCHMARK_QUERIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "GQ01",
        "For the global equity fund, what recurring management cost applies, and does it impose "
        "an upfront sales load?",
        ("1",),
    ),
    (
        "GQ02",
        "How is the balanced growth fund's portfolio allocated between equities and bond "
        "investments?",
        ("2",),
    ),
    (
        "GQ03",
        "When might policymakers move from tight monetary conditions toward easing, given the "
        "inflation outlook?",
        ("3",),
    ),
    (
        "GQ04",
        "How does diversifying sectors reduce company-specific investment losses?",
        ("4",),
    ),
    (
        "GQ05",
        "How does the Rule of 72 estimate the years needed for an investment to double?",
        ("5",),
    ),
    (
        "GQ06",
        "How do exchange-traded funds trade during the day compared with "
        "mutual funds priced once daily?",
        ("6",),
    ),
    (
        "GQ07",
        "What determines an investor's capacity to withstand market losses before "
        "funds are needed?",
        ("7",),
    ),
    (
        "GQ08",
        "When does a broker issue a margin call, and what is the maintenance margin?",
        ("8",),
    ),
)


def _get_postgres_url() -> str | None:
    return os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")


def _build_evaluation_chunks(
    adapter: MiniLMEmbeddingAdapter,
    run_id: str,
) -> tuple[list[DocumentChunk], dict[str, str]]:
    entries = {
        str(entry.doc_id): entry
        for entry in load_document_registry(repo_root=get_default_repo_root())
        if entry.is_active
    }
    if set(entries) != set(EVALUATION_DOCUMENT_IDS):
        raise AssertionError(
            "EVALUATION_DOCUMENT_IDS must include every active registered corpus document."
        )

    doc_ids = {
        registry_doc_id: f"mi02_eval_{run_id}_doc_{registry_doc_id}"
        for registry_doc_id in EVALUATION_DOCUMENT_IDS
    }
    pending_chunks: list[tuple[str, int, str, dict[str, Any]]] = []
    for registry_doc_id in EVALUATION_DOCUMENT_IDS:
        entry = entries[registry_doc_id]
        corpus_path = resolve_corpus_file_path(
            entry.filename,
            repo_root=get_default_repo_root(),
        )
        if corpus_path is None and entry.filepath:
            corpus_path = resolve_corpus_file_path(
                entry.filepath,
                repo_root=get_default_repo_root(),
            )
        if corpus_path is None:
            raise FileNotFoundError(
                f"Corpus file for registered document {registry_doc_id} is missing."
            )

        source_text = corpus_path.read_text(encoding="utf-8")
        for chunk in chunk_document_text(
            source_text,
            registry_doc_id,
        ):
            metadata: dict[str, object] = {
                "doc_id": entry.doc_id,
                "title": entry.title,
                "source": entry.source,
                "section_title": chunk["section_title"],
                "eval_run_id": run_id,
            }
            pending_chunks.append(
                (
                    registry_doc_id,
                    int(chunk["chunk_index"]),
                    str(chunk["content"]),
                    metadata,
                )
            )

    if not pending_chunks:
        raise AssertionError("The registered evaluation documents produced no corpus chunks.")

    embeddings = adapter.embed_batch([chunk[2] for chunk in pending_chunks])
    if len(embeddings) != len(pending_chunks):
        raise AssertionError("The configured embedding adapter returned an incomplete batch.")

    embedding_metadata = adapter.get_metadata()
    if (
        embedding_metadata.dimension != EXPECTED_DIMENSION
        or not embedding_metadata.model_version
        or embedding_metadata.provider == "mock"
    ):
        raise AssertionError(
            "The evaluation requires the configured 384-dimensional model version."
        )

    chunks = [
        DocumentChunk(
            chunk_id=f"mi02_eval_{run_id}_{registry_doc_id}_{chunk_index}",
            document_id=doc_ids[registry_doc_id],
            chunk_index=chunk_index,
            content=content,
            embedding=embedding,
            model_version=embedding_metadata.model_version,
            metadata=metadata,
        )
        for (registry_doc_id, chunk_index, content, metadata), embedding in zip(
            pending_chunks,
            embeddings,
            strict=True,
        )
    ]
    return chunks, doc_ids


def _unique_document_ids(results: Sequence[RetrievedChunk]) -> list[str]:
    ranked_ids: list[str] = []
    seen: set[str] = set()
    for result in results:
        document_id = result.document_id
        if document_id is None:
            continue
        if document_id not in seen:
            seen.add(document_id)
            ranked_ids.append(document_id)
    return ranked_ids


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
        class TestEmbeddingAdapter(MiniLMEmbeddingAdapter):
            def __init__(self, target_vector: list[float]):
                super().__init__(use_fake=True)
                self._vec = target_vector

            def embed_text(self, text: str) -> list[float]:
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
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id IN (%s, %s, %s);",
                    (doc_public, doc_user_a, doc_user_b),
                )
                remaining = cur.fetchone()
                assert remaining is not None and remaining[0] == 0, (
                    "Tenant-isolation test rows were not cleaned up."
                )


@pytest.mark.postgres
def test_live_postgres_uploaded_by_only_tenant_isolation():
    """Verify uploaded_by-only rows (with user_id and is_private omitted) never leak as public.

    Tests vector, keyword, and hybrid retrieval independently for:
    - User A (must not retrieve User B's uploaded_by-only row)
    - User B (must retrieve own uploaded_by-only row)
    - Anonymous/public query (must not retrieve User B's uploaded_by-only row)
    """
    db_url = _get_postgres_url()
    if not db_url:
        pytest.skip("PostgreSQL DATABASE_URL not set in this environment.")

    dsn = postgres_dsn(db_url)
    run_id = uuid.uuid4().hex[:8]
    user_a = f"alice_up_{run_id}"
    user_b = f"bob_up_{run_id}"
    doc_public = f"doc_up_pub_{run_id}"
    doc_bob_uploaded = f"doc_up_bob_{run_id}"
    doc_private_flag = f"doc_up_priv_{run_id}"

    # Shared deterministic unit vector so all chunks match vector similarity
    v_shared = [0.0] * EXPECTED_DIMENSION
    v_shared[0] = 1.0

    # Shared distinctive keyword token so all chunks match full-text keyword search
    search_phrase = f"xfinexisomarker{run_id}"

    chunks = [
        # Genuinely public chunk: no user_id, no uploaded_by, not private
        DocumentChunk(
            chunk_id=f"chunk_{doc_public}_0",
            document_id=doc_public,
            chunk_index=0,
            content=f"Public financial literacy guide referencing {search_phrase}.",
            embedding=v_shared,
            model_version="test_v1",
            metadata={"title": "Public Guide", "source": "public_guide"},
        ),
        # User B uploaded-only chunk: uploaded_by set, user_id and is_private keys OMITTED
        DocumentChunk(
            chunk_id=f"chunk_{doc_bob_uploaded}_0",
            document_id=doc_bob_uploaded,
            chunk_index=0,
            content=f"Bob uploaded-only statement referencing {search_phrase}.",
            embedding=v_shared,
            model_version="test_v1",
            metadata={"uploaded_by": user_b, "title": "Bob Uploaded Statement"},
        ),
        # Explicitly private chunk without owner keys: must never be returned as public
        DocumentChunk(
            chunk_id=f"chunk_{doc_private_flag}_0",
            document_id=doc_private_flag,
            chunk_index=0,
            content=f"Restricted private note referencing {search_phrase}.",
            embedding=v_shared,
            model_version="test_v1",
            metadata={"is_private": True, "title": "Restricted Note"},
        ),
    ]

    public_chunk_id = f"chunk_{doc_public}_0"
    bob_chunk_id = f"chunk_{doc_bob_uploaded}_0"
    private_chunk_id = f"chunk_{doc_private_flag}_0"

    class FixedVectorAdapter(MiniLMEmbeddingAdapter):
        def __init__(self, vec: list[float]) -> None:
            super().__init__(use_fake=True)
            self._vec = vec

        def embed_text(self, text: str) -> list[float]:
            return self._vec

    try:
        inserted = write_chunks_to_postgres(db_url, chunks)
        assert inserted == 3

        retriever = PostgresRetriever(
            db_url=db_url,
            embedding_adapter=FixedVectorAdapter(v_shared),
        )

        # A. Vector retrieval (independent channel check)
        vec_anon = {
            r.chunk_id
            for r in retriever.retrieve_vector_sync(search_phrase, top_k=10, user_id=None)
        }
        vec_a = {
            r.chunk_id
            for r in retriever.retrieve_vector_sync(search_phrase, top_k=10, user_id=user_a)
        }
        vec_b = {
            r.chunk_id
            for r in retriever.retrieve_vector_sync(search_phrase, top_k=10, user_id=user_b)
        }

        assert public_chunk_id in vec_anon
        assert bob_chunk_id not in vec_anon
        assert private_chunk_id not in vec_anon

        assert public_chunk_id in vec_a
        assert bob_chunk_id not in vec_a
        assert private_chunk_id not in vec_a

        assert public_chunk_id in vec_b
        assert bob_chunk_id in vec_b
        assert private_chunk_id not in vec_b

        # B. Keyword retrieval (independent channel check)
        kw_anon = {
            r.chunk_id
            for r in retriever.retrieve_keyword_sync(search_phrase, top_k=10, user_id=None)
        }
        kw_a = {
            r.chunk_id
            for r in retriever.retrieve_keyword_sync(search_phrase, top_k=10, user_id=user_a)
        }
        kw_b = {
            r.chunk_id
            for r in retriever.retrieve_keyword_sync(search_phrase, top_k=10, user_id=user_b)
        }

        assert public_chunk_id in kw_anon
        assert bob_chunk_id not in kw_anon
        assert private_chunk_id not in kw_anon

        assert public_chunk_id in kw_a
        assert bob_chunk_id not in kw_a
        assert private_chunk_id not in kw_a

        assert public_chunk_id in kw_b
        assert bob_chunk_id in kw_b
        assert private_chunk_id not in kw_b

        # C. Hybrid retrieval (RRF combined check)
        hyb_anon = {
            r.chunk_id for r in retriever.retrieve_sync(search_phrase, top_k=10, user_id=None)
        }
        hyb_a = {
            r.chunk_id for r in retriever.retrieve_sync(search_phrase, top_k=10, user_id=user_a)
        }
        hyb_b = {
            r.chunk_id for r in retriever.retrieve_sync(search_phrase, top_k=10, user_id=user_b)
        }

        assert public_chunk_id in hyb_anon
        assert bob_chunk_id not in hyb_anon
        assert private_chunk_id not in hyb_anon

        assert public_chunk_id in hyb_a
        assert bob_chunk_id not in hyb_a
        assert private_chunk_id not in hyb_a

        assert public_chunk_id in hyb_b
        assert bob_chunk_id in hyb_b
        assert private_chunk_id not in hyb_b
    finally:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM finex.document_chunks WHERE document_id IN (%s, %s, %s);",
                    (doc_public, doc_bob_uploaded, doc_private_flag),
                )
            conn.commit()
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id IN (%s, %s, %s);",
                    (doc_public, doc_bob_uploaded, doc_private_flag),
                )
                remaining = cur.fetchone()
                assert remaining is not None and remaining[0] == 0, (
                    "Uploaded-by tenant-isolation test rows were not cleaned up."
                )


@pytest.mark.postgres
def test_genuine_retrieval_quality_benchmark():
    """Measure live vector, keyword, and hybrid retrieval against independent goldens."""
    golden_doc_ids = {
        doc_id for _, _, expected_ids in GOLDEN_BENCHMARK_QUERIES for doc_id in expected_ids
    }
    if golden_doc_ids != set(EVALUATION_DOCUMENT_IDS):
        raise AssertionError("Golden queries must cover every evaluated registered document.")

    db_url = _get_postgres_url()
    if not db_url:
        pytest.skip("APP_DATABASE_URL or DATABASE_URL is required for PostgreSQL evaluation.")

    dsn = postgres_dsn(db_url)
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_setting('server_version_num')::integer;")
            version_row = cur.fetchone()
            assert version_row is not None
            server_version_num = version_row[0]
            assert server_version_num // 10000 == 16, (
                f"The retrieval evaluation requires PostgreSQL 16, got "
                f"{server_version_num // 10000}."
            )
            cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
            extension_row = cur.fetchone()
            assert extension_row is not None, "The PostgreSQL vector extension is not installed."
            pgvector_version = extension_row[0]

    run_id = uuid.uuid4().hex
    runtime_doc_ids = {
        registry_doc_id: f"mi02_eval_{run_id}_doc_{registry_doc_id}"
        for registry_doc_id in EVALUATION_DOCUMENT_IDS
    }
    adapter = MiniLMEmbeddingAdapter(
        model_name=DEFAULT_MODEL_NAME,
        model_version=DEFAULT_MODEL_REVISION,
        device="cpu",
    )

    try:
        evaluation_chunks, runtime_doc_ids = _build_evaluation_chunks(adapter, run_id)
        assert write_chunks_to_postgres(db_url, evaluation_chunks) == len(evaluation_chunks)

        retriever = PostgresRetriever(db_url=db_url, embedding_adapter=adapter)
        results_by_mode: dict[str, list[dict[str, float]]] = {
            "vector": [],
            "keyword": [],
            "hybrid": [],
        }
        per_query_results: dict[str, dict[str, dict[str, float]]] = {}

        for query_id, query, expected_registry_ids in GOLDEN_BENCHMARK_QUERIES:
            expected_doc_ids = tuple(runtime_doc_ids[doc_id] for doc_id in expected_registry_ids)
            retrieved_by_mode = {
                "vector": retriever.retrieve_vector_sync(query, top_k=100, user_id=None),
                "keyword": retriever.retrieve_keyword_sync(query, top_k=100, user_id=None),
                "hybrid": retriever.retrieve_sync(query, top_k=100, user_id=None),
            }
            per_query_results[query_id] = {}
            for mode, retrieved_chunks in retrieved_by_mode.items():
                metrics = compute_retrieval_metrics(
                    _unique_document_ids(retrieved_chunks),
                    expected_doc_ids,
                )
                results_by_mode[mode].append(metrics)
                per_query_results[query_id][mode] = metrics

        aggregate_results = {
            mode: {
                metric: mean(query_metrics[metric] for query_metrics in query_results)
                for metric in query_results[0]
            }
            for mode, query_results in results_by_mode.items()
        }
        print(
            json.dumps(
                {
                    "postgresql_major_version": server_version_num // 10000,
                    "pgvector_version": pgvector_version,
                    "embedding_model": DEFAULT_MODEL_NAME,
                    "embedding_model_revision": DEFAULT_MODEL_REVISION,
                    "evaluation_documents": list(EVALUATION_DOCUMENT_IDS),
                    "queries": per_query_results,
                    "macro_average": aggregate_results,
                },
                indent=2,
                sort_keys=True,
            )
        )
    finally:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM finex.document_chunks WHERE document_id = ANY(%s);",
                    (list(runtime_doc_ids.values()),),
                )
            conn.commit()
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM finex.document_chunks WHERE document_id = ANY(%s);",
                    (list(runtime_doc_ids.values()),),
                )
                remaining = cur.fetchone()
                assert remaining is not None and remaining[0] == 0, (
                    "Benchmark rows were not cleaned up."
                )
