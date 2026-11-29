"""PostgreSQL Hybrid Retriever with Reciprocal Rank Fusion (S5-MI02).

Implements the authoritative Retriever port adapter behind `app/ports/retriever.py`:
1. Semantic / Vector Search: 384-dimensional dense embeddings via pgvector `<=>` cosine distance.
2. Keyword / Full-Text Search: PostgreSQL `search_vector` TSVECTOR matching via `plainto_tsquery`.
3. Deterministic Rank Fusion: Reciprocal Rank Fusion (RRF) with configurable k (default 60).
4. Multi-Tenant Security: In-database row filtering strictly preventing cross-user data leakage.
5. Production Robustness: Full query validation, finite vector verification, resource bounding.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
from typing import Any, Callable, Sequence

import psycopg
from psycopg.rows import dict_row

from app.adapters.minilm_embedding_adapter import (
    EXPECTED_DIMENSION,
    MiniLMEmbeddingAdapter,
)
from app.config.settings import get_settings
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.embedding_port import EmbeddingPort
from app.ports.retriever import RetrievedChunk, Retriever

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & Defaults
# ---------------------------------------------------------------------------

DEFAULT_RETRIEVER_VERSION = "postgres-hybrid-rrf-v1.0"
DEFAULT_RRF_K = 60  # Standard Cormack et al. (2009) RRF constant
DEFAULT_VECTOR_WEIGHT = 1.0
DEFAULT_KEYWORD_WEIGHT = 1.0
DEFAULT_CANDIDATE_MULTIPLIER = 4
MIN_CANDIDATE_LIMIT = 20
MAX_QUERY_LENGTH = 4000
MAX_TOP_K = 100


# ---------------------------------------------------------------------------
# Exception Hierarchy
# ---------------------------------------------------------------------------


class RetrieverError(Exception):
    """Base exception for all retriever operations."""


class QueryValidationError(RetrieverError, ValueError):
    """Raised when query text, top_k, or filter parameters are invalid."""


class DatabaseUnavailableError(RetrieverError, RuntimeError):
    """Raised when the PostgreSQL database connection fails or queries time out."""


class EmbeddingRetrievalError(RetrieverError, RuntimeError):
    """Raised when query embedding generation fails or returns invalid dimensions."""


# ---------------------------------------------------------------------------
# Deterministic Reciprocal Rank Fusion (RRF)
# ---------------------------------------------------------------------------


def reciprocal_rank_fusion(
    vector_results: Sequence[RetrievedChunk],
    keyword_results: Sequence[RetrievedChunk],
    *,
    top_k: int = 5,
    rrf_k: int = DEFAULT_RRF_K,
    vector_weight: float = DEFAULT_VECTOR_WEIGHT,
    keyword_weight: float = DEFAULT_KEYWORD_WEIGHT,
    retriever_version: str = DEFAULT_RETRIEVER_VERSION,
) -> list[RetrievedChunk]:
    """Combine vector and keyword results using Reciprocal Rank Fusion (RRF).

    Formula:
        RRF_score(d) = (vector_weight / (rrf_k + rank_v(d))) +
                       (keyword_weight / (rrf_k + rank_k(d)))

    Guarantees:
    1. Single merged entry per unique `chunk_id`.
    2. Preservation of original text, document_id, title, source, and metadata.
    3. Channel ranks tracked (`vector_rank`, `keyword_rank`, `channel`).
    4. Deterministic tie-breaking: `(-score, min_rank, chunk_id)`.
    5. Safe handling when either or both channels return empty results.
    """
    if top_k <= 0:
        return []
    if rrf_k <= 0:
        raise ValueError(f"rrf_k must be a positive integer, got {rrf_k}")
    if vector_weight < 0.0 or keyword_weight < 0.0:
        raise ValueError("Channel weights must be non-negative.")
    if vector_weight == 0.0 and keyword_weight == 0.0:
        raise ValueError("At least one channel weight must be positive.")

    scores: dict[str, float] = {}
    chunk_map: dict[str, RetrievedChunk] = {}
    v_ranks: dict[str, int] = {}
    k_ranks: dict[str, int] = {}

    for rank, chunk in enumerate(vector_results, start=1):
        cid = chunk.chunk_id
        v_ranks[cid] = rank
        chunk_map[cid] = chunk
        scores[cid] = scores.get(cid, 0.0) + (vector_weight / (rrf_k + rank))

    for rank, chunk in enumerate(keyword_results, start=1):
        cid = chunk.chunk_id
        k_ranks[cid] = rank
        if cid not in chunk_map:
            chunk_map[cid] = chunk
        scores[cid] = scores.get(cid, 0.0) + (keyword_weight / (rrf_k + rank))

    if not scores:
        return []

    # Sort key: (-rrf_score, best_channel_rank, chunk_id_alphabetical)
    def _fusion_sort_key(cid: str) -> tuple[float, int, str]:
        best_rank = min(v_ranks.get(cid, 999999), k_ranks.get(cid, 999999))
        # Negative score so highest score comes first
        return (-scores[cid], best_rank, cid)

    sorted_chunk_ids = sorted(scores.keys(), key=_fusion_sort_key)
    fused_results: list[RetrievedChunk] = []

    for cid in sorted_chunk_ids[:top_k]:
        base = chunk_map[cid]
        in_vec = cid in v_ranks
        in_kw = cid in k_ranks
        if in_vec and in_kw:
            channel = "hybrid"
        elif in_vec:
            channel = "vector"
        else:
            channel = "keyword"

        fused_results.append(
            RetrievedChunk(
                chunk_id=base.chunk_id,
                text=base.text,
                source=base.source,
                score=round(scores[cid], 6),
                retriever_version=retriever_version,
                document_id=base.document_id,
                title=base.title,
                metadata=base.metadata,
                vector_rank=v_ranks.get(cid),
                keyword_rank=k_ranks.get(cid),
                channel=channel,
            )
        )

    return fused_results


# ---------------------------------------------------------------------------
# PostgreSQL Hybrid Retriever Adapter
# ---------------------------------------------------------------------------


class PostgresRetriever(Retriever):
    """Production PostgreSQL Hybrid Retriever behind the standard Retriever port.

    Combines HNSW pgvector semantic search and GIN tsvector keyword search
    with deterministic Reciprocal Rank Fusion and database-enforced multi-tenant isolation.
    """

    def __init__(
        self,
        database_url: str | None = None,
        *,
        db_url: str | None = None,
        embedding_port: EmbeddingPort | None = None,
        embedding_adapter: EmbeddingPort | None = None,
        default_user_id: str | None = None,
        retriever_version: str = DEFAULT_RETRIEVER_VERSION,
        rrf_k: int = DEFAULT_RRF_K,
        vector_weight: float = DEFAULT_VECTOR_WEIGHT,
        keyword_weight: float = DEFAULT_KEYWORD_WEIGHT,
        candidate_multiplier: int = DEFAULT_CANDIDATE_MULTIPLIER,
        include_public: bool = True,
        connection_factory: Callable[[], Any] | None = None,
        use_fake_embeddings: bool = False,
    ) -> None:
        if candidate_multiplier < 1:
            raise QueryValidationError(
                f"candidate_multiplier must be >= 1, got {candidate_multiplier}"
            )
        if rrf_k <= 0:
            raise ValueError(f"rrf_k must be a positive integer, got {rrf_k}")

        self._database_url = database_url or db_url
        self._default_user_id = default_user_id
        self._retriever_version = retriever_version
        self._rrf_k = rrf_k
        self._vector_weight = vector_weight
        self._keyword_weight = keyword_weight
        self._candidate_multiplier = candidate_multiplier
        self._include_public = include_public
        self._connection_factory = connection_factory

        active_port = embedding_port or embedding_adapter
        if active_port is not None:
            self._embedding_port = active_port
        else:
            self._embedding_port = MiniLMEmbeddingAdapter(use_fake=use_fake_embeddings)

    @property
    def embedding_port(self) -> EmbeddingPort:
        return self._embedding_port

    @property
    def retriever_version(self) -> str:
        return self._retriever_version

    def _resolve_dsn(self) -> str:
        """Resolve and normalize connection DSN from configuration or environment."""
        if self._database_url:
            return postgres_dsn(self._database_url)

        env_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
        if env_url:
            return postgres_dsn(env_url)

        settings = get_settings()
        if settings.app_database_url:
            return postgres_dsn(settings.app_database_url)

        raise DatabaseUnavailableError(
            "No PostgreSQL database URL configured for PostgresRetriever. "
            "Set APP_DATABASE_URL or DATABASE_URL."
        )

    def _connect(self) -> Any:
        """Internal connection hook for testing and execution."""
        return self._get_connection()

    def _get_connection(self) -> Any:
        """Acquire a database connection with dict_row factory."""
        if self._connection_factory is not None:
            return self._connection_factory()
        dsn = self._resolve_dsn()
        try:
            return psycopg.connect(dsn, row_factory=dict_row)
        except Exception as exc:
            raise DatabaseUnavailableError(
                f"Failed to connect to PostgreSQL database: {exc}"
            ) from exc

    def _validate_inputs(self, query: str, top_k: int) -> tuple[str, int]:
        """Validate search query and result limits."""
        if not isinstance(query, str):
            raise QueryValidationError("query must be a string.")

        sanitized_query = query.strip()
        if len(sanitized_query) > MAX_QUERY_LENGTH:
            raise QueryValidationError(
                f"query exceeds maximum allowed length of {MAX_QUERY_LENGTH} characters."
            )

        if not isinstance(top_k, int) or top_k <= 0:
            raise QueryValidationError(f"top_k must be a positive integer, got {top_k}.")

        bounded_top_k = min(top_k, MAX_TOP_K)
        return sanitized_query, bounded_top_k

    # -----------------------------------------------------------------------
    # Channel A: Semantic / Vector Search
    # -----------------------------------------------------------------------

    def retrieve_vector_sync(
        self,
        query: str,
        top_k: int = 5,
        index_name: str | None = None,
        *,
        user_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Execute synchronous semantic vector search via PostgreSQL pgvector."""
        clean_query, bounded_k = self._validate_inputs(query, top_k)
        if not clean_query:
            return []

        # 1. Generate query embedding
        try:
            if hasattr(self._embedding_port, "embed_text"):
                query_vec = self._embedding_port.embed_text(clean_query)
            elif hasattr(self._embedding_port, "embed"):
                query_vec = getattr(self._embedding_port, "embed")(clean_query)
            else:
                raise AttributeError("Embedding adapter must provide embed_text or embed method.")
        except Exception as exc:
            raise EmbeddingRetrievalError(f"Failed to generate query embedding: {exc}") from exc

        if len(query_vec) != EXPECTED_DIMENSION:
            raise EmbeddingRetrievalError(
                f"Query embedding dimension mismatch: expected {EXPECTED_DIMENSION}, "
                f"got {len(query_vec)}."
            )

        for i, val in enumerate(query_vec):
            if not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val):
                raise EmbeddingRetrievalError(
                    f"Query embedding component at index {i} is invalid (NaN/Inf): {val}."
                )

        vector_str = f"[{','.join(f'{x:.8f}' for x in query_vec)}]"
        eff_user_id = user_id if user_id is not None else self._default_user_id

        # 2. Parameterized SQL with database-level tenant isolation
        # Cosine distance operator <=> uses ix_document_chunks_embedding_hnsw index
        sql = """
            SELECT
                c.chunk_id,
                c.document_id,
                c.chunk_index,
                c.content,
                c.metadata,
                (c.embedding <=> %(query_vector)s::vector) AS distance
            FROM finex.document_chunks c
            WHERE (
                -- Tenant isolation: own chunks or global public corpus
                (%(user_id)s::text IS NOT NULL AND (
                    c.metadata->>'user_id' = %(user_id)s::text
                    OR c.metadata->>'uploaded_by' = %(user_id)s::text
                ))
                OR (
                    %(include_public)s::boolean = TRUE
                    AND (c.metadata->>'user_id' IS NULL OR c.metadata->>'user_id' = '')
                    AND (c.metadata->>'is_private' IS NULL OR c.metadata->>'is_private' != 'true')
                )
            )
            AND (
                %(index_name)s::text IS NULL
                OR c.metadata->>'index_name' = %(index_name)s::text
                OR c.metadata->>'doc_type' = %(index_name)s::text
            )
            ORDER BY c.embedding <=> %(query_vector)s::vector ASC, c.chunk_id ASC
            LIMIT %(limit)s;
        """

        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        {
                            "query_vector": vector_str,
                            "user_id": eff_user_id,
                            "include_public": self._include_public,
                            "index_name": index_name,
                            "limit": bounded_k,
                        },
                    )
                    rows = cur.fetchall()
        except DatabaseUnavailableError:
            raise
        except Exception as exc:
            raise DatabaseUnavailableError(f"PostgreSQL vector search failed: {exc}") from exc

        results: list[RetrievedChunk] = []
        for rank, r in enumerate(rows, start=1):
            meta = r["metadata"] if isinstance(r["metadata"], dict) else {}
            dist = float(r["distance"]) if r["distance"] is not None else 1.0
            sim_score = max(0.0, min(1.0, 1.0 - dist))
            source_id = str(meta.get("source") or r["document_id"])
            title = meta.get("title")

            results.append(
                RetrievedChunk(
                    chunk_id=str(r["chunk_id"]),
                    text=str(r["content"]),
                    source=source_id,
                    score=round(sim_score, 6),
                    retriever_version=self._retriever_version,
                    document_id=str(r["document_id"]),
                    title=str(title) if title else None,
                    metadata=meta,
                    vector_rank=rank,
                    keyword_rank=None,
                    channel="vector",
                )
            )

        return results

    async def retrieve_vector(
        self,
        query: str,
        top_k: int = 5,
        index_name: str | None = None,
        *,
        user_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Execute asynchronous semantic vector search."""
        return await asyncio.to_thread(
            self.retrieve_vector_sync,
            query,
            top_k,
            index_name,
            user_id=user_id,
        )

    # -----------------------------------------------------------------------
    # Channel B: Keyword / Full-Text Search
    # -----------------------------------------------------------------------

    def retrieve_keyword_sync(
        self,
        query: str,
        top_k: int = 5,
        index_name: str | None = None,
        *,
        user_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Execute synchronous full-text search via PostgreSQL tsvector and plainto_tsquery."""
        clean_query, bounded_k = self._validate_inputs(query, top_k)
        if not clean_query:
            return []

        eff_user_id = user_id if user_id is not None else self._default_user_id

        # Parameterized query utilizing generated search_vector and GIN index.
        # WITH query_ts ensures empty token queries (e.g. stop-words-only) return cleanly.
        sql = """
            WITH query_ts AS (
                SELECT plainto_tsquery('english', %(query)s) AS tsq
            )
            SELECT
                c.chunk_id,
                c.document_id,
                c.chunk_index,
                c.content,
                c.metadata,
                ts_rank_cd(c.search_vector, q.tsq) AS rank_score
            FROM finex.document_chunks c, query_ts q
            WHERE q.tsq != ''::tsquery
              AND c.search_vector @@ q.tsq
              AND (
                  -- Tenant isolation: own chunks or global public corpus
                  (%(user_id)s::text IS NOT NULL AND (
                      c.metadata->>'user_id' = %(user_id)s::text
                      OR c.metadata->>'uploaded_by' = %(user_id)s::text
                  ))
                  OR (
                      %(include_public)s::boolean = TRUE
                      AND (c.metadata->>'user_id' IS NULL OR c.metadata->>'user_id' = '')
                      AND (c.metadata->>'is_private' IS NULL OR c.metadata->>'is_private' != 'true')
                  )
              )
              AND (
                  %(index_name)s::text IS NULL
                  OR c.metadata->>'index_name' = %(index_name)s::text
                  OR c.metadata->>'doc_type' = %(index_name)s::text
              )
            ORDER BY rank_score DESC, c.chunk_id ASC
            LIMIT %(limit)s;
        """

        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        {
                            "query": clean_query,
                            "user_id": eff_user_id,
                            "include_public": self._include_public,
                            "index_name": index_name,
                            "limit": bounded_k,
                        },
                    )
                    rows = cur.fetchall()
        except DatabaseUnavailableError:
            raise
        except Exception as exc:
            raise DatabaseUnavailableError(f"PostgreSQL keyword search failed: {exc}") from exc

        results: list[RetrievedChunk] = []
        for rank, r in enumerate(rows, start=1):
            meta = r["metadata"] if isinstance(r["metadata"], dict) else {}
            score = float(r["rank_score"]) if r["rank_score"] is not None else 0.0
            source_id = str(meta.get("source") or r["document_id"])
            title = meta.get("title")

            results.append(
                RetrievedChunk(
                    chunk_id=str(r["chunk_id"]),
                    text=str(r["content"]),
                    source=source_id,
                    score=round(score, 6),
                    retriever_version=self._retriever_version,
                    document_id=str(r["document_id"]),
                    title=str(title) if title else None,
                    metadata=meta,
                    vector_rank=None,
                    keyword_rank=rank,
                    channel="keyword",
                )
            )

        return results

    async def retrieve_keyword(
        self,
        query: str,
        top_k: int = 5,
        index_name: str | None = None,
        *,
        user_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Execute asynchronous full-text search."""
        return await asyncio.to_thread(
            self.retrieve_keyword_sync,
            query,
            top_k,
            index_name,
            user_id=user_id,
        )

    # -----------------------------------------------------------------------
    # Hybrid Retrieval with Rank Fusion
    # -----------------------------------------------------------------------

    def retrieve_sync(
        self,
        query: str,
        top_k: int = 5,
        index_name: str | None = None,
        *,
        user_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Execute synchronous hybrid retrieval combining vector and keyword search with RRF."""
        clean_query, bounded_k = self._validate_inputs(query, top_k)
        if not clean_query:
            return []

        candidate_limit = max(MIN_CANDIDATE_LIMIT, bounded_k * self._candidate_multiplier)

        # Retrieve candidates from both channels
        vector_candidates = self.retrieve_vector_sync(
            clean_query,
            top_k=candidate_limit,
            index_name=index_name,
            user_id=user_id,
        )
        keyword_candidates = self.retrieve_keyword_sync(
            clean_query,
            top_k=candidate_limit,
            index_name=index_name,
            user_id=user_id,
        )

        return reciprocal_rank_fusion(
            vector_candidates,
            keyword_candidates,
            top_k=bounded_k,
            rrf_k=self._rrf_k,
            vector_weight=self._vector_weight,
            keyword_weight=self._keyword_weight,
            retriever_version=self._retriever_version,
        )

    async def retrieve(
        self,
        query: str,
        top_k: int = 5,
        index_name: str | None = None,
        *,
        user_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Primary port interface: execute asynchronous hybrid retrieval with RRF."""
        return await asyncio.to_thread(
            self.retrieve_sync,
            query,
            top_k,
            index_name,
            user_id=user_id,
        )


# Global singleton adapter instance
postgres_retriever = PostgresRetriever()


def get_postgres_retriever() -> PostgresRetriever:
    """Dependency injection factory for FastAPI or downstream service wiring."""
    return postgres_retriever


__all__ = [
    "DEFAULT_CANDIDATE_MULTIPLIER",
    "DEFAULT_KEYWORD_WEIGHT",
    "DEFAULT_RETRIEVER_VERSION",
    "DEFAULT_RRF_K",
    "DEFAULT_VECTOR_WEIGHT",
    "DatabaseUnavailableError",
    "EmbeddingRetrievalError",
    "PostgresRetriever",
    "QueryValidationError",
    "RetrieverError",
    "get_postgres_retriever",
    "postgres_retriever",
    "reciprocal_rank_fusion",
]
