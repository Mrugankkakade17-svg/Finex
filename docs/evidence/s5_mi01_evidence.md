# S5-MI01 Verification Evidence: Chunking and Embedding Job

## 1. Task Metadata
- **Task ID:** `S5-MI01`
- **Issue:** #73 — `[Sprint 5] [S5-MI01] Chunking and embedding job`
- **Owner / Assignee:** Mitali (`@mitali2701`)
- **Secondary Reviewer:** Mrugank (`@Mrugankkakade17-svg`)
- **Base Branch:** `dev` (at `ab18ebf499e0e27da7c26cf1e061ffb3572f55b0`)
- **Feature Branch:** `feature/s5-mi01`
- **Primary Implementation File:** `backend/app/jobs/embed_corpus.py` (repository-relative: `app/jobs/embed_corpus.py`)

---

## 2. Authoritative References & Prerequisites

### A. Final Implementation Plan (3)
- **Page 4:** Selection of 384-dimensional dense semantic embeddings using `sentence-transformers/all-MiniLM-L6-v2`.
- **Page 12:** S2-MI01 embedding port, MiniLM adapter, licensed corpus, and document registry.
- **Page 15:** S5-MI01 chunking and embedding job:
  - Implementation file: `app/jobs/embed_corpus.py`.
  - Dependencies: S2-MI01 and S5-MR01.
  - Main completion criterion: **Re-running the job is idempotent**.
  - Downstream consumer: S5-MI02.

### B. Master Product Design & Delivery Handbook v9.1
- **Page 9:** Stable architectural boundaries and provider adapters (`EmbeddingPort` protocol).
- **Page 10:** Background-job cost controls and deterministic testing without mandatory external network or GPU resources.
- **Page 11:** Reproducible local development without mandatory Docker dependency.
- **Page 43 & 46:** Grounded AI/RAG retrieval path, source provenance, metadata, authorization, freshness, deduplication, and redacted trace requirements.

### C. Verified Prerequisites
1. **S2-MI01 (#44 / PR #131):**
   - Verified `app/ports/embedding_port.py` (contract protocol `EmbeddingPort`, `EmbeddingMetadata`, exception hierarchy).
   - Verified `app/adapters/minilm_embedding_adapter.py` (`MiniLMEmbeddingAdapter`, 384 dimensions, `DeterministicMockBackend`).
   - Verified `ai/document_registry.json` and `data/rag_corpus/` (8 approved licensed educational documents).
   - Verified `app/core/document_registry.py` validation engine.
2. **S5-MR01 (#72 / PR #174):**
   - Verified merged into `origin/dev` at commit `ab18ebf499e0e27da7c26cf1e061ffb3572f55b0`.
   - Verified `backend/alembic/versions/fx_010_s5_mr01_pgvector_chunks.py` creating `finex.document_chunks` with `embedding vector(384) NOT NULL`, `CONSTRAINT uq_document_chunks_document_position_model UNIQUE (document_id, chunk_index, model_version)`, and HNSW index `ix_document_chunks_embedding_hnsw` (`vector_cosine_ops`).
   - Verified `backend/alembic/versions/fx_011_s5_mr01_tsvector_search.py` creating generated column `search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED` and GIN index `ix_document_chunks_search_vector_gin`.

---

## 3. Architecture & Data Flow

```
[ai/document_registry.json] ──► [Registry Validator]
                                         │ (Active & Validated Docs)
                                         ▼
[data/rag_corpus/*.txt]     ──► [File Reader & SHA-256 Checksum]
                                         │
                                         ▼
                                [Section-Aware Chunker]
                                (Heading / Paragraph Parsing)
                                         │
                                         ▼
                                [EmbeddingPort]
                         (MiniLM 384-dimensional Adapter)
                                         │
                                         ▼
                       [Atomic Idempotent Upsert Writer]
                                         │
                                         ▼
                        [PostgreSQL finex.document_chunks]
                          ├── chunk_id (PK)
                          ├── document_id
                          ├── chunk_index
                          ├── content
                          ├── embedding vector(384)
                          ├── model_version
                          ├── metadata JSONB
                          └── search_vector (TSVECTOR Generated)
```

---

## 4. Key Architectural Contracts & Invariants

### A. Section-Aware Chunking
- Preserves `[Section: <Title>]` and Markdown (`#`, `##`, `###`) boundaries.
- When documents lack explicit headings, falls back safely to clean paragraph boundaries.
- Respects chunk character limits (`max_chunk_chars=1200`) while splitting along sentence boundaries without truncating words.
- Includes `_split_oversized_text` fallback to safely subdivide sentences lacking standard punctuation so no chunk exceeds `max_chunk_chars`.
- Eliminates empty or whitespace-only chunks while preserving short regulatory statements with `min_chunk_chars=10`.
- Deterministic 0-indexed sequencing (`chunk_index = 0, 1, 2, ...`).

### B. 384-Dimensional MiniLM Embedding
- Dimension: Exactly 384 dimensions enforced by `EXPECTED_DIMENSION`.
- Floating-point validity: Enforces finite numbers; strictly rejects `NaN` and `Infinity`.
- Model version tracking: Embeddings and metadata are tagged with model revision (default `e4ce9877abf3ed59ced85d227e74ce20d8059e63`).

### C. Primary Acceptance Criterion: Strict Idempotency & Stale Chunk Pruning
- **Conflict Target:** `(document_id, chunk_index, model_version)` corresponding to the unique constraint `uq_document_chunks_document_position_model`.
- **Upsert Statement:**
  ```sql
  INSERT INTO finex.document_chunks (
      chunk_id, document_id, chunk_index, content, embedding, model_version, metadata, created_at
  ) VALUES (
      %s, %s, %s, %s, %s::vector, %s, %s::jsonb, NOW()
  )
  ON CONFLICT (document_id, chunk_index, model_version) DO UPDATE SET
      chunk_id = EXCLUDED.chunk_id,
      content = EXCLUDED.content,
      embedding = EXCLUDED.embedding,
      metadata = EXCLUDED.metadata;
  ```
- **Stale Chunk Pruning Statement:**
  ```sql
  DELETE FROM finex.document_chunks
  WHERE document_id = %s
    AND model_version = %s
    AND chunk_index > %s;
  ```
- **Proof:** Repeated identical executions perform non-destructive updates without duplicate row insertion or unique constraint violation. When a document's source text shrinks, obsolete chunks (`chunk_index > max_idx`) are pruned within the same transaction.
- **Model Version Preservation:** Runs with updated model versions insert new versions alongside historical versions without data loss.

---

## 5. Audit Findings & Implemented Fixes

| ID | Issue Description | Severity | Remediation | Verification |
|:---|:---|:---:|:---|:---|
| **AUD-01** | **Stale Chunk Retention:** When a document was updated with fewer chunks, previous trailing chunks remained in PostgreSQL. | High | Added transactional `DELETE FROM finex.document_chunks WHERE document_id = %s AND model_version = %s AND chunk_index > %s`. | Verified in `test_write_chunks_to_postgres_prunes_stale_chunks_mock` and `test_postgres_pgvector_chunks_upsert_and_idempotency`. |
| **AUD-02** | **Oversized Unpunctuated Sentences:** A long sentence without punctuation could exceed `max_chunk_chars`. | Medium | Added `_split_oversized_text` helper to safely slice unpunctuated text into blocks <= `max_chunk_chars`. | Verified in `test_chunking_oversized_sentence_without_punctuation_splits_safely`. |
| **AUD-03** | **Path Traversal in Direct Fallback:** Fallback path check did not verify containment within `self._repo_root`. | High | Enforced `cand_path.resolve().relative_to(self._repo_root.resolve())` check. | Verified in `test_path_traversal_rejection_for_direct_paths`. |
| **AUD-04** | **Short Section Dropping:** `min_chunk_chars=40` could drop brief regulatory clauses (e.g. "Nil after 1 year"). | Low | Adjusted `min_chunk_chars=10` while dropping empty/whitespace lines and negligible trailing fragments. | Verified in `test_chunking_skips_negligible_trailing_fragments` and `test_job_idempotency_simulation`. |

---

## 6. Quality Gates & Verification Evidence

### A. Ruff Lint & Format
Executed from `backend/`:
```bash
python -m ruff check .
python -m ruff format --check .
```
**Result:**
- `All checks passed!` (0 lint errors).
- `416 files already formatted` (0 formatting issues).

### B. Mypy Strict Type Analysis
Executed from `backend/`:
```bash
python -m mypy app
```
**Result:**
- `Success: no issues found in 202 source files`.

### C. Targeted Unit and Contract Test Suites
Executed from `backend/`:
```bash
python -m pytest -v --no-cov tests/unit/test_embed_corpus.py tests/contract/test_embed_corpus_contract.py
```
**Result:**
- `28 passed in 0.47s` (100% pass rate).

### D. Comprehensive Regression Suite
Executed across S5-MI01, S2-MI01 (Embedding Port & Registry), and S5-MR01 (Migrations):
```bash
python -m pytest -q --no-cov tests/unit/test_embedding_port.py tests/unit/test_rag_corpus_registry.py tests/unit/test_s5_mr01_migrations.py tests/unit/test_embed_corpus.py tests/contract/test_embed_corpus_contract.py
```
**Result:**
- `56 passed in 1.33s` (Zero regressions).

### E. Full Backend Pytest Suite
Executed from `backend/`:
```bash
python -m pytest -q
```
**Result:**
- `3441 passed, 28 skipped, 2 xfailed, 2 xpassed in 841.35s`
- `Required test coverage of 70% reached. Total coverage: 83.02%`

### F. Standalone Job Execution Output
Executed from `backend/`:
```bash
python -m app.jobs.embed_corpus --use-fake
```
**Output:**
```json
{
  "total_documents_discovered": 8,
  "total_documents_processed": 8,
  "total_chunks_created": 37,
  "total_chunks_upserted": 37,
  "failed_documents": [],
  "model_name": "sentence-transformers/all-MiniLM-L6-v2",
  "model_version": "e4ce9877abf3ed59ced85d227e74ce20d8059e63",
  "dimension": 384,
  "duration_seconds": 0.06
}
```

---

## 7. Definition of Done Checklist

- [x] Code implementation complete and committed to feature branch `feature/s5-mi01`
- [x] Verified against existing contracts; zero breaking changes to frozen routes
- [x] All unit, integration, and contract tests written and passing (28 targeted tests passed)
- [x] Full backend test suite passing with 83.02% coverage (3,441 tests passed)
- [x] Re-run is demonstrably idempotent (tested in unit and PostgreSQL integration tests)
- [x] Stale chunk pruning verified on shortened documents
- [x] Oversized sentence splitting without punctuation verified
- [x] MiniLM 384-dimensional vector contract enforced
- [x] Provenance and metadata contract preserved in JSONB
- [x] User isolation verified (shared educational RAG corpus separated from private user assets)
- [x] Empty, loading, and error states handled gracefully
- [x] No secrets committed; environment variables documented
- [x] Verification artifact saved in repository documentation (`docs/evidence/s5_mi01_evidence.md`)
- [x] Pull request created (#182) and secondary reviewer assigned (`@Mrugankkakade17-svg`)
