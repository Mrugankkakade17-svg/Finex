"""Authoritative Chunking and Embedding Job (S5-MI01).

Implements:
1. Loading and validating approved documents from `ai/document_registry.json`.
2. Section-aware text chunking with heading preservation and Unicode resilience.
3. Generation of dense 384-dimensional embeddings using MiniLM via `EmbeddingPort`.
4. Storing chunks, metadata, and vectors in PostgreSQL `finex.document_chunks`.
5. Idempotent re-runs guaranteed by composite unique constraint and upsert semantics.
6. Complete dependency injection for testability without external downloads.

Usage:
    python -m app.jobs.embed_corpus [--use-fake] [--database-url <url>]
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

import psycopg

from app.adapters.minilm_embedding_adapter import (
    DEFAULT_MODEL_NAME,
    DEFAULT_MODEL_REVISION,
    EXPECTED_DIMENSION,
    MiniLMEmbeddingAdapter,
)
from app.config.settings import Settings, get_settings
from app.core.document_registry import (
    DocumentEntry,
    compute_file_sha256,
    get_default_repo_root,
    load_document_registry,
    resolve_corpus_file_path,
)
from app.ports.adapters.postgres_local_store import postgres_dsn
from app.ports.embedding_port import (
    DimensionMismatchError,
    EmbeddingError,
    EmbeddingPort,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data Models & Results
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    """A validated, single chunk of an authoritative document."""

    chunk_id: str
    document_id: str
    chunk_index: int
    content: str
    embedding: list[float]
    model_version: str
    metadata: dict[str, Any]

    def validate(self) -> None:
        """Enforce chunk invariants."""
        if not self.chunk_id.strip():
            raise ValueError("chunk_id must be a non-empty string.")
        if not self.document_id.strip():
            raise ValueError("document_id must be a non-empty string.")
        if self.chunk_index < 0:
            raise ValueError(f"chunk_index must be non-negative, got {self.chunk_index}.")
        if not self.content.strip():
            raise ValueError("content must be non-empty text.")
        if len(self.embedding) != EXPECTED_DIMENSION:
            raise DimensionMismatchError(
                f"Embedding dimension mismatch: expected {EXPECTED_DIMENSION}, "
                f"got {len(self.embedding)}."
            )
        for i, val in enumerate(self.embedding):
            if not isinstance(val, (int, float)) or math.isnan(val) or math.isinf(val):
                raise ValueError(
                    f"Embedding component at index {i} must be a finite number: {val}."
                )
        if not self.model_version.strip():
            raise ValueError("model_version must be non-empty.")


@dataclass(frozen=True, slots=True)
class FailedDocumentRecord:
    """Record of a document that failed validation, reading, or embedding."""

    doc_id: int | str
    title: str
    reason: str


@dataclass(frozen=True, slots=True)
class CorpusEmbeddingJobResult:
    """Detailed summary of the corpus chunking and embedding execution."""

    total_documents_discovered: int
    total_documents_processed: int
    total_chunks_created: int
    total_chunks_upserted: int
    failed_documents: tuple[FailedDocumentRecord, ...] = field(default_factory=tuple)
    model_name: str = DEFAULT_MODEL_NAME
    model_version: str = DEFAULT_MODEL_REVISION
    dimension: int = EXPECTED_DIMENSION
    duration_seconds: float = 0.0

    @property
    def is_successful(self) -> bool:
        """True if all discovered documents were processed without error."""
        return len(self.failed_documents) == 0 and self.total_documents_processed > 0


# Type aliases for dependency injection
RegistryLoader = Callable[..., list[DocumentEntry]]
ChunkWriter = Callable[[str, Sequence[DocumentChunk]], int]


# ---------------------------------------------------------------------------
# Section-Aware Chunking Engine
# ---------------------------------------------------------------------------

# Patterns for identifying explicit sections in FinEx corpus and markdown documents
SECTION_PATTERN = re.compile(
    r"^\[(?:Section|Subsection):\s*(.+?)\]$|"  # e.g. [Section: Overview]
    r"^(?:#{1,3})\s+(.+)$",  # e.g. # Heading 1 or ## Heading 2
    re.MULTILINE | re.IGNORECASE,
)


def _split_oversized_text(text: str, max_chars: int) -> list[str]:
    """Break oversized text without sentence punctuation into pieces <= max_chars."""
    words = text.split()
    if not words:
        return []
    parts: list[str] = []
    current_words: list[str] = []
    current_len = 0
    for w in words:
        add_len = len(w) + (1 if current_words else 0)
        if current_len + add_len > max_chars and current_words:
            parts.append(" ".join(current_words))
            current_words = [w]
            current_len = len(w)
        else:
            current_words.append(w)
            current_len += add_len
    if current_words:
        parts.append(" ".join(current_words))

    # Guard against single words/tokens that individually exceed max_chars
    final_parts: list[str] = []
    for p in parts:
        if len(p) <= max_chars:
            final_parts.append(p)
        else:
            for i in range(0, len(p), max_chars):
                slice_part = p[i : i + max_chars].strip()
                if slice_part:
                    final_parts.append(slice_part)
    return final_parts


def chunk_document_text(
    text: str,
    doc_id: str,
    *,
    max_chunk_chars: int = 1200,
    min_chunk_chars: int = 10,
    base_metadata: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Segment document text into semantically cohesive, section-aware chunks.

    Requirements:
    1. Respects [Section: ...] and markdown heading boundaries.
    2. Groups lines belonging to the same section.
    3. Breaks excessively large sections along paragraph boundaries.
    4. Eliminates empty / whitespace-only chunks.
    5. Preserves deterministic chunk order and stable section headings.
    """
    if not isinstance(text, str):
        raise TypeError(f"Document text must be string, got {type(text).__name__}.")
    trimmed = text.strip()
    if not trimmed:
        return []

    lines = text.splitlines()
    raw_sections: list[tuple[str, list[str]]] = []
    current_heading = "Preamble"
    current_lines: list[str] = []
    heading_count = 0

    for line in lines:
        stripped_line = line.strip()
        match = SECTION_PATTERN.match(stripped_line)
        if match:
            heading_count += 1
            if current_lines:
                raw_sections.append((current_heading, current_lines))
                current_lines = []
            current_heading = match.group(1) or match.group(2) or "Section"
            current_heading = current_heading.strip()
        else:
            if stripped_line:
                current_lines.append(stripped_line)

    if current_lines:
        raw_sections.append((current_heading, current_lines))

    # If no section headings were found, fallback to paragraph blocks
    if heading_count == 0:
        raw_sections = []
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", trimmed) if p.strip()]
        for idx, p in enumerate(paragraphs, 1):
            raw_sections.append((f"Paragraph {idx}", [p]))

    # Now assemble chunks from section text
    chunks: list[dict[str, Any]] = []
    global_index = 0

    for section_title, s_lines in raw_sections:
        section_text = " ".join(s_lines).strip()
        if not section_text:
            continue
        if len(section_text) < min_chunk_chars and chunks:
            # Skip negligible trailing fragments if preceding chunks already exist
            continue

        # If section fits within max_chunk_chars, keep as a single chunk
        if len(section_text) <= max_chunk_chars:
            chunk_dict = {
                "chunk_index": global_index,
                "content": section_text,
                "section_title": section_title,
            }
            if base_metadata:
                chunk_dict.update(base_metadata)
            chunks.append(chunk_dict)
            global_index += 1
        else:
            # Split long sections into paragraph/sentence blocks
            raw_sentences = re.split(r"(?<=[.!?])\s+", section_text)
            # Expand any sentence that by itself exceeds max_chunk_chars
            sentences: list[str] = []
            for s in raw_sentences:
                s_trimmed = s.strip()
                if not s_trimmed:
                    continue
                if len(s_trimmed) > max_chunk_chars:
                    sentences.extend(_split_oversized_text(s_trimmed, max_chunk_chars))
                else:
                    sentences.append(s_trimmed)

            current_chunk_words: list[str] = []
            current_len = 0

            for sent in sentences:
                add_len = len(sent) + (1 if current_chunk_words else 0)
                if current_len + add_len > max_chunk_chars and current_chunk_words:
                    part_content = " ".join(current_chunk_words)
                    chunk_dict = {
                        "chunk_index": global_index,
                        "content": part_content,
                        "section_title": section_title,
                    }
                    if base_metadata:
                        chunk_dict.update(base_metadata)
                    chunks.append(chunk_dict)
                    global_index += 1
                    current_chunk_words = [sent]
                    current_len = len(sent)
                else:
                    current_chunk_words.append(sent)
                    current_len += add_len

            if current_chunk_words:
                part_content = " ".join(current_chunk_words)
                chunk_dict = {
                    "chunk_index": global_index,
                    "content": part_content,
                    "section_title": section_title,
                }
                if base_metadata:
                    chunk_dict.update(base_metadata)
                chunks.append(chunk_dict)
                global_index += 1

    return chunks


# ---------------------------------------------------------------------------
# Database Persistence Engine
# ---------------------------------------------------------------------------


def write_chunks_to_postgres(
    database_url: str,
    chunks: Sequence[DocumentChunk],
) -> int:
    """Atomically upsert document chunks into finex.document_chunks.

    Uses `ON CONFLICT (document_id, chunk_index, model_version) DO UPDATE` to guarantee
    idempotent re-runs without duplicate row generation or constraint violations,
    and removes any stale chunks for each processed document and model version
    within the same atomic transaction.
    """
    if not chunks:
        return 0

    dsn = postgres_dsn(database_url)
    upsert_sql = """
        INSERT INTO finex.document_chunks (
            chunk_id,
            document_id,
            chunk_index,
            content,
            embedding,
            model_version,
            metadata,
            created_at
        ) VALUES (
            %s, %s, %s, %s, %s::vector, %s, %s::jsonb, NOW()
        )
        ON CONFLICT (document_id, chunk_index, model_version) DO UPDATE SET
            chunk_id = EXCLUDED.chunk_id,
            content = EXCLUDED.content,
            embedding = EXCLUDED.embedding,
            metadata = EXCLUDED.metadata;
    """
    stale_cleanup_sql = """
        DELETE FROM finex.document_chunks
        WHERE document_id = %s
          AND model_version = %s
          AND chunk_index > %s;
    """

    # Track maximum chunk index per (document_id, model_version) for stale pruning
    doc_model_max_index: dict[tuple[str, str], int] = {}
    for c in chunks:
        key = (c.document_id, c.model_version)
        if key not in doc_model_max_index or c.chunk_index > doc_model_max_index[key]:
            doc_model_max_index[key] = c.chunk_index

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            for c in chunks:
                c.validate()
                # Format embedding vector as pgvector string: '[0.123456, -0.654321, ...]'
                vector_str = f"[{','.join(f'{x:.8f}' for x in c.embedding)}]"
                metadata_json = json.dumps(
                    c.metadata, allow_nan=False, sort_keys=True, separators=(",", ":")
                )
                cur.execute(
                    upsert_sql,
                    (
                        c.chunk_id,
                        c.document_id,
                        c.chunk_index,
                        c.content,
                        vector_str,
                        c.model_version,
                        metadata_json,
                    ),
                )

            # Atomic stale chunk deletion for modified/shortened documents
            for (doc_id, mv), max_idx in doc_model_max_index.items():
                cur.execute(stale_cleanup_sql, (doc_id, mv, max_idx))

        conn.commit()

    return len(chunks)


# ---------------------------------------------------------------------------
# Core Job Pipeline
# ---------------------------------------------------------------------------


class CorpusEmbeddingJob:
    """Orchestrator for corpus validation, chunking, embedding, and idempotent storage."""

    def __init__(
        self,
        *,
        embedding_port: EmbeddingPort | None = None,
        chunk_writer: ChunkWriter | None = None,
        registry_loader: RegistryLoader | None = None,
        database_url: str | None = None,
        repo_root: Path | None = None,
        use_fake_embeddings: bool = False,
    ):
        self._repo_root = repo_root or get_default_repo_root()
        self._database_url = database_url
        self._chunk_writer = chunk_writer or write_chunks_to_postgres
        self._registry_loader = registry_loader or load_document_registry

        if embedding_port is not None:
            self._embedding_port = embedding_port
        else:
            # Default to MiniLM embedding adapter
            self._embedding_port = MiniLMEmbeddingAdapter(use_fake=use_fake_embeddings)

    @property
    def embedding_port(self) -> EmbeddingPort:
        return self._embedding_port

    def validate_document(self, entry: DocumentEntry) -> tuple[bool, str, Path | None]:
        """Verify document metadata, license, and physical file presence."""
        if not entry.is_active:
            return False, "Document marked is_active=False.", None

        if not entry.licence or not entry.licence.strip():
            return False, "Missing mandatory licence metadata.", None

        if not entry.version or not entry.version.strip():
            return False, "Missing mandatory version metadata.", None

        resolved_path = resolve_corpus_file_path(entry.filename, repo_root=self._repo_root)
        if resolved_path is None and entry.filepath:
            resolved_path = resolve_corpus_file_path(entry.filepath, repo_root=self._repo_root)

        # Fallback check for direct file paths strictly contained within repo_root
        if resolved_path is None:
            for cand_path_str in (entry.filename, entry.filepath):
                if not cand_path_str:
                    continue
                cand_path = Path(cand_path_str)
                if cand_path.is_file():
                    try:
                        resolved_cand = cand_path.resolve()
                        resolved_cand.relative_to(self._repo_root.resolve())
                        resolved_path = resolved_cand
                        break
                    except ValueError:
                        continue

        if resolved_path is None or not resolved_path.is_file():
            return False, f"File not found on disk: {entry.filename}", None

        return True, "Valid", resolved_path

    def run(self) -> CorpusEmbeddingJobResult:
        """Execute the chunking and embedding pipeline across all registered documents."""
        from app.repositories.feature_flag_repository import is_flag_enabled

        if not is_flag_enabled("FEATURE_JOB_EMBED_CORPUS"):
            logger.warning("Corpus embedding job skipped: FEATURE_JOB_EMBED_CORPUS is disabled.")
            model_meta = self._embedding_port.get_metadata()
            return CorpusEmbeddingJobResult(
                total_documents_discovered=0,
                total_documents_processed=0,
                total_chunks_created=0,
                total_chunks_upserted=0,
                failed_documents=(),
                model_name=model_meta.model_name,
                model_version=model_meta.model_version or DEFAULT_MODEL_REVISION,
                dimension=self._embedding_port.dimension,
                duration_seconds=0.0,
            )

        start_time = time.monotonic()
        logger.info("Starting Corpus Embedding Job (S5-MI01)...")

        # 1. Load registry entries
        try:
            entries = self._registry_loader(repo_root=self._repo_root)
        except Exception as exc:
            logger.error("Failed to load document registry: %s", exc)
            return CorpusEmbeddingJobResult(
                total_documents_discovered=0,
                total_documents_processed=0,
                total_chunks_created=0,
                total_chunks_upserted=0,
                failed_documents=(
                    FailedDocumentRecord(
                        doc_id="REGISTRY", title="Document Registry", reason=str(exc)
                    ),
                ),
            )

        model_meta = self._embedding_port.get_metadata()
        model_name = model_meta.model_name
        model_version = model_meta.model_version or DEFAULT_MODEL_REVISION
        dimension = self._embedding_port.dimension

        total_discovered = len(entries)
        processed_docs = 0
        all_chunks: list[DocumentChunk] = []
        failed_records: list[FailedDocumentRecord] = []

        # 2. Iterate through documents
        for entry in entries:
            is_valid, reason, file_path = self.validate_document(entry)
            if not is_valid or file_path is None:
                logger.warning(
                    "Skipping document ID %s ('%s'): %s", entry.doc_id, entry.title, reason
                )
                failed_records.append(
                    FailedDocumentRecord(doc_id=entry.doc_id, title=entry.title, reason=reason)
                )
                continue

            try:
                content = file_path.read_text(encoding="utf-8")
                trimmed = content.strip()
                if not trimmed:
                    logger.warning("Document ID %s file is empty: %s", entry.doc_id, file_path)
                    failed_records.append(
                        FailedDocumentRecord(
                            doc_id=entry.doc_id,
                            title=entry.title,
                            reason="File content is empty or whitespace only.",
                        )
                    )
                    continue

                file_sha = compute_file_sha256(file_path)

                base_meta = {
                    "doc_id": entry.doc_id,
                    "title": entry.title,
                    "source": entry.source,
                    "doc_type": entry.doc_type,
                    "document_date": entry.document_date,
                    "version": entry.version,
                    "licence": entry.licence,
                    "source_url": entry.source_url,
                    "file_sha256": file_sha,
                    "uploaded_by": entry.uploaded_by,
                }

                # Section-aware chunking
                raw_chunks = chunk_document_text(
                    content,
                    str(entry.doc_id),
                    base_metadata=base_meta,
                )

                if not raw_chunks:
                    logger.warning("No chunks produced for document ID %s", entry.doc_id)
                    failed_records.append(
                        FailedDocumentRecord(
                            doc_id=entry.doc_id,
                            title=entry.title,
                            reason="Chunking produced zero valid chunks.",
                        )
                    )
                    continue

                # Batch embedding
                chunk_texts = [c["content"] for c in raw_chunks]
                vectors = self._embedding_port.embed_batch(chunk_texts)

                if len(vectors) != len(raw_chunks):
                    raise EmbeddingError(
                        f"Adapter returned {len(vectors)} vectors for {len(raw_chunks)} chunks."
                    )

                # Assemble DocumentChunk objects
                for rc, vec in zip(raw_chunks, vectors):
                    # Deterministic chunk identity
                    c_idx = rc["chunk_index"]
                    chunk_id = f"doc_{entry.doc_id}_chunk_{c_idx}_{model_version[:8]}"
                    chunk_meta = {
                        k: v for k, v in rc.items() if k not in {"chunk_index", "content"}
                    }
                    chunk_meta["char_length"] = len(rc["content"])
                    chunk_meta["token_estimate"] = len(rc["content"].split())

                    doc_chunk = DocumentChunk(
                        chunk_id=chunk_id,
                        document_id=str(entry.doc_id),
                        chunk_index=c_idx,
                        content=rc["content"],
                        embedding=vec,
                        model_version=model_version,
                        metadata=chunk_meta,
                    )
                    doc_chunk.validate()
                    all_chunks.append(doc_chunk)

                processed_docs += 1

            except Exception as exc:
                logger.exception("Error processing document ID %s: %s", entry.doc_id, exc)
                failed_records.append(
                    FailedDocumentRecord(doc_id=entry.doc_id, title=entry.title, reason=str(exc))
                )

        # 3. Persist to database if chunks exist and writer configured
        total_upserted = 0
        if all_chunks:
            if self._database_url:
                total_upserted = self._chunk_writer(self._database_url, all_chunks)
            else:
                logger.info(
                    "No database_url provided; chunks embedded in memory (%d chunks).",
                    len(all_chunks),
                )
                total_upserted = len(all_chunks)

        duration = time.monotonic() - start_time
        logger.info(
            "Job finished in %.2fs: %d/%d documents processed, %d chunks created, %d upserted.",
            duration,
            processed_docs,
            total_discovered,
            len(all_chunks),
            total_upserted,
        )

        return CorpusEmbeddingJobResult(
            total_documents_discovered=total_discovered,
            total_documents_processed=processed_docs,
            total_chunks_created=len(all_chunks),
            total_chunks_upserted=total_upserted,
            failed_documents=tuple(failed_records),
            model_name=model_name,
            model_version=model_version,
            dimension=dimension,
            duration_seconds=round(duration, 3),
        )


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


def run_embed_corpus_job(
    *,
    database_url: str | None = None,
    use_fake_embeddings: bool = False,
    settings: Settings | None = None,
) -> CorpusEmbeddingJobResult:
    """Callable entry point for scheduling and script execution."""
    active_settings = settings or get_settings()
    db_url = database_url or active_settings.app_database_url or None

    job = CorpusEmbeddingJob(
        database_url=db_url,
        use_fake_embeddings=use_fake_embeddings,
    )
    return job.run()


def main() -> None:
    """CLI runner for embed_corpus job."""
    from app.repositories.feature_flag_repository import is_flag_enabled

    parser = argparse.ArgumentParser(description="FinEx S5-MI01 Corpus Chunking and Embedding Job")
    parser.add_argument(
        "--use-fake",
        action="store_true",
        help="Use deterministic mock embedding backend (no PyTorch/model download).",
    )
    parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="PostgreSQL connection string (defaults to APP_DATABASE_URL).",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    if not is_flag_enabled("FEATURE_JOB_EMBED_CORPUS"):
        logger.info("Corpus embedding job skipped: FEATURE_JOB_EMBED_CORPUS is disabled.")
        sys.exit(0)

    result = run_embed_corpus_job(
        database_url=args.database_url,
        use_fake_embeddings=args.use_fake,
    )

    print(json.dumps(asdict(result), indent=2))
    if not result.is_successful:
        sys.exit(1)


if __name__ == "__main__":
    main()
