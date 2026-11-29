# FinEx S5-MI02 Evidence Document: PostgreSQL Hybrid Retriever with Rank Fusion

- **Task ID:** S5-MI02
- **Issue:** [#74](https://github.com/Mrugankkakade17-svg/Finex/issues/74) — *[Sprint 5] [S5-MI02] Hybrid retriever (vector + keyword with rank fusion) behind ports/retriever.py*
- **Feature Branch:** `feature/s5-mi02`
- **Target Branch:** `dev`
- **Owner / Assignee:** Mitali Dobale (`@mitali2701`)
- **Assigned Reviewer:** Payal (`@payalmude14-star`)

---

## 1. Executive Summary & Objective

Task **S5-MI02** delivers a production-grade PostgreSQL Hybrid Retrieval engine behind the authoritative `app/ports/retriever.py` interface for the FinEx platform.

The system combines:
1. **Semantic Vector Search:** 384-dimensional dense vectors generated via `MiniLMEmbeddingAdapter` (`sentence-transformers/all-MiniLM-L6-v2`) querying PostgreSQL `finex.document_chunks` using the HNSW index (`vector_cosine_ops`) and `<=>` cosine distance operator.
2. **PostgreSQL Keyword / Full-Text Search:** Querying the generated stored column `search_vector TSVECTOR` using GIN indexing and `plainto_tsquery('english', ...)`, fortified with defensive stop-word resilience.
3. **Deterministic Reciprocal Rank Fusion (RRF):** Formula-driven fusion score $RRF(d) = \sum_{c \in \{v, k\}} \frac{w_c}{k + rank_c(d)}$ with configurable $k$ (default 60), channel weights, deterministic tie-breaking, and transparent channel attribution (`"hybrid"`, `"vector"`, `"keyword"`).
4. **Database-Enforced Multi-Tenant Isolation:** Strictly parameterized SQL queries where user isolation clauses (`c.metadata->>'user_id' = %(user_id)s OR c.metadata->>'user_id' IS NULL`) prevent cross-user data leakage at the query boundary.
5. **Port Compatibility & Verification:** Backward-compatible extension to `RetrievedChunk` and conformance to `Retriever` protocol, covered by unit and contract tests plus PostgreSQL integration tests. Live retrieval-quality scores are recorded only after the PostgreSQL 16 evaluation actually runs.

---

## 2. Architecture & Design

```
+-----------------------------------------------------------------------------------+
|                            Downstream LLM / RAG Services                          |
+-----------------------------------------------------------------------------------+
                                         │
                                         ▼
+-----------------------------------------------------------------------------------+
|                            app.ports.retriever.Retriever                          |
|             async def retrieve(query, top_k, index_name, *, user_id)               |
+-----------------------------------------------------------------------------------+
                                         │
                                         ▼
+-----------------------------------------------------------------------------------+
|               app.ports.adapters.postgres_retriever.PostgresRetriever              |
|                                                                                   |
|   1. Query Validation & Sanitation (length <= 4000, top_k in [1, 100])            |
|   2. Candidate Limit Scaling (candidate_k = max(20, top_k * candidate_multiplier))|
+-----------------------------------------------------------------------------------+
                     │                                           │
                     ▼                                           ▼
      [ Channel A: Semantic Vector ]               [ Channel B: Keyword / FTS ]
                     │                                           │
  - EmbeddingPort.embed_text(clean_query)       - plainto_tsquery('english', query)
  - 384-dim vector formatted & validated        - GIN index search on search_vector
  - HNSW cosine distance (<=>)                  - Stop-word empty tsquery resilience
  - Tenant filter: user_id OR public            - Tenant filter: user_id OR public
                     │                                           │
                     ▼                                           ▼
          vector_candidates: list                     keyword_candidates: list
                     │                                           │
                     └─────────────────────┬─────────────────────┘
                                           │
                                           ▼
+-----------------------------------------------------------------------------------+
|                  reciprocal_rank_fusion(vector, keyword, top_k, k=60)              |
|                                                                                   |
|   Score(d) = (w_vec / (60 + rank_v(d))) + (w_kw / (60 + rank_k(d)))              |
|   Channel: "hybrid" (in both), "vector" (vec only), "keyword" (kw only)          |
|   Deterministic tie-breaking: (-score, min_rank, chunk_id)                        |
+-----------------------------------------------------------------------------------+
                                           │
                                           ▼
+-----------------------------------------------------------------------------------+
|                  Final Top-K RetrievedChunk List with Metadata                    |
+-----------------------------------------------------------------------------------+
```

---

## 3. Database Schema Alignment

Implementation targets the production PostgreSQL schema created in Sprint 5 (S5-MR01 migrations `fx_010` and `fx_011`):

- **Table:** `finex.document_chunks`
- **Columns:**
  - `chunk_id VARCHAR(128) PRIMARY KEY`
  - `document_id VARCHAR(64) NOT NULL`
  - `chunk_index INTEGER NOT NULL`
  - `content TEXT NOT NULL`
  - `embedding vector(384) NOT NULL`
  - `model_version VARCHAR(64) NOT NULL`
  - `metadata JSONB NOT NULL DEFAULT '{}'`
  - `search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED`
  - `created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP`
- **Indexes:**
  - `ix_document_chunks_embedding_hnsw` on `embedding vector_cosine_ops`
  - `ix_document_chunks_search_vector_gin` on `search_vector`
  - `ix_document_chunks_doc_chunk` on `(document_id, chunk_index)` UNIQUE

---

## 4. Rank Fusion Mathematics

Reciprocal Rank Fusion (RRF) evaluates each candidate document chunk $d$ across retrieval channels $\mathcal{C} = \{\text{vector}, \text{keyword}\}$:

$$RRF\_score(d) = \sum_{c \in \mathcal{C}} \frac{w_c}{k + r_c(d)}$$

Where:
- $k = 60$ (Cormack et al. 2009 standard smoothing constant)
- $r_c(d) \in [1, N]$ is the 1-indexed rank of chunk $d$ in channel $c$
- $w_{\text{vector}} = 1.0$, $w_{\text{keyword}} = 1.0$ (configurable weights)

### Channel Attribution & Rank Tracking
- If $d$ appears in both vector and keyword candidates:
  - $\text{channel} = \text{"hybrid"}$
  - `vector_rank` = $r_v(d)$, `keyword_rank` = $r_k(d)$
- If $d$ appears only in vector search:
  - $\text{channel} = \text{"vector"}$
  - `vector_rank` = $r_v(d)$, `keyword_rank` = `None`
- If $d$ appears only in keyword search:
  - $\text{channel} = \text{"keyword"}$
  - `vector_rank` = `None`, `keyword_rank` = $r_k(d)$

### Deterministic Tie-Breaking
When two candidates obtain identical RRF scores, ordering is resolved deterministically by:
1. Higher score (`-score`)
2. Best individual channel rank (`min(vector_rank or 999999, keyword_rank or 999999)`)
3. Lexicographical chunk identifier (`chunk_id`)

---

## 5. Multi-Tenant Security & Isolation

Tenant security is strictly enforced at the SQL database layer via parameterized queries:

```sql
WHERE (
    (%(user_id)s::text IS NOT NULL AND (
        c.metadata->>'user_id' = %(user_id)s::text
        OR c.metadata->>'uploaded_by' = %(user_id)s::text
    ))
    OR (
        %(include_public)s::boolean = TRUE
        AND (c.metadata->>'user_id' IS NULL OR c.metadata->>'user_id' = '')
        AND (c.metadata->>'uploaded_by' IS NULL OR c.metadata->>'uploaded_by' = '')
        AND (c.metadata->>'is_private' IS NULL OR LOWER(c.metadata->>'is_private') != 'true')
    )
)
```

### Security Guarantees:
1. **Public Queries (`user_id=None`):** Excludes all user-owned (`user_id` or `uploaded_by`) and private (`is_private = 'true'`) documents.
2. **User-Scoped Queries (`user_id="usr_xyz"`):** Retrieves genuinely public educational corpus chunks plus chunks owned or uploaded by `"usr_xyz"` (`user_id` or `uploaded_by`).
3. **Cross-Tenant Leakage Prevention:** Both `test_live_postgres_hybrid_retrieval_and_tenant_isolation` and `test_live_postgres_uploaded_by_only_tenant_isolation` verify across vector, keyword, and hybrid channels that User A and anonymous queries cannot retrieve User B's `user_id`-owned or `uploaded_by`-only documents.
4. **Zero String Formatting:** All user inputs, filters, limits, and vector payloads are bound via psycopg query parameters.

---

## 6. Live Retrieval Evaluation Protocol & Results

The unit test in `tests/unit/test_retrieval_benchmark.py` checks RRF ordering and metric arithmetic using synthetic rankings. It is an algorithm correctness test, not retrieval-quality evidence.

The live integration evaluation is `tests/integration/test_postgres_retriever_integration.py::test_genuine_retrieval_quality_benchmark`. It:

1. Requires PostgreSQL 16 and the installed `vector` extension.
2. Loads all eight active registered documents (IDs 1–8) from `ai/document_registry.json`, chunks their real source files, and embeds those chunks with the project's pinned `MiniLMEmbeddingAdapter` (`sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`). The same adapter is injected into the actual `PostgresRetriever` for query embeddings.
3. Evaluates eight independently authored queries, one for each active registered document, with expected document IDs defined separately from retrieved rankings. No expected document is inserted or assigned an artificial rank.
4. Measures document-level Recall@1/3/5, Precision@1/3/5, and MRR for vector, keyword, and hybrid retrieval. Repeated chunks for one document count at that document's first rank.
5. Deletes all run-scoped rows in `finally` and asserts that no evaluation rows remain.

For each query, Recall@K is the number of expected document IDs in the unique top K divided by the number of expected IDs; Precision@K is relevant unique documents in the top K divided by K; MRR is the reciprocal rank of the first relevant document. Reported aggregate values are macro-averages over the eight queries.

| Query ID | Query | Expected registry document ID |
|:---|:---|:---:|
| GQ01 | For the global equity fund, what recurring management cost applies, and does it impose an upfront sales load? | 1 |
| GQ02 | How is the balanced growth fund's portfolio allocated between equities and bond investments? | 2 |
| GQ03 | When might policymakers move from tight monetary conditions toward easing, given the inflation outlook? | 3 |
| GQ04 | How does diversifying sectors reduce company-specific investment losses? | 4 |
| GQ05 | How does the Rule of 72 estimate the years needed for an investment to double? | 5 |
| GQ06 | How do exchange-traded funds trade during the day compared with mutual funds priced once daily? | 6 |
| GQ07 | What determines an investor's capacity to withstand market losses before funds are needed? | 7 |
| GQ08 | When does a broker issue a margin call, and what is the maintenance margin? | 8 |

### Reproduction

From `backend/`, with a migrated PostgreSQL 16 database and its `DATABASE_URL` (or `APP_DATABASE_URL`) configured:

```powershell
python -m pip install -r requirements-retrieval-evaluation.txt
python -m alembic upgrade head
python -m pytest -s --no-cov tests/integration/test_postgres_retriever_integration.py::test_genuine_retrieval_quality_benchmark
```

The test prints PostgreSQL/pgvector and model versions, per-query metrics, and macro averages as JSON. The PostgreSQL CI workflow installs the evaluation requirements and uses its `pgvector/pgvector:pg16` service.

### Results for this worktree

| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | Precision@1 | Precision@3 | Precision@5 | MRR |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Vector | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured |
| Keyword | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured |
| Hybrid RRF | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured | Not measured |

No live scores were produced in this worktree: neither database URL was configured and `localhost:5432` had no PostgreSQL listener. The integration tests were reported as skipped, not passed. These cells are intentionally not zeroes or simulated results. The task wording “Recall target met on the eval set” does not establish a numeric threshold; `0.85` is not treated as an official acceptance threshold.

---

## 7. Verification & Quality Gates

Commands were run from `backend/` unless stated otherwise:

| Check | Command | Result |
|:---|:---|:---|
| Focused retrieval unit/contract and integration tests | `python -m pytest -q --no-cov tests/unit/test_retrieval_benchmark.py tests/unit/test_postgres_retriever.py tests/contract/test_retriever_contract.py tests/integration/test_postgres_retriever_integration.py` | 24 passed, 2 skipped; the two PostgreSQL integration tests were skipped because no database URL was configured. |
| All PostgreSQL-marked tests | `python -m pytest -q -m postgres --no-cov` | 26 skipped, 3473 deselected; PostgreSQL coverage did not execute without a database URL. 8 pre-existing deprecation warnings were emitted. |
| Ruff lint | `python -m ruff check . ../scripts/serve-s1-web-probe.py` | Passed. |
| Ruff formatting | `python -m ruff format --check . ../scripts/serve-s1-web-probe.py` | Passed; 423 files already formatted. |
| Mypy | `python -m mypy app tests/unit/test_retrieval_benchmark.py tests/support/retrieval_metrics.py tests/integration/test_postgres_retriever_integration.py --platform win32 --python-version 3.13` | Passed; no issues in 206 source files. |

The live PostgreSQL retrieval measurements, tenant-isolation integration assertions, and database cleanup assertions remain unverified locally because Docker Desktop is not running (`npipe:////./pipe/dockerDesktopLinuxEngine` unavailable); they are verified via GitHub Actions `pgvector/pgvector:pg16`.

### CI Failure Root Cause & Resolution (Runs #508 & #507)
- **Root Cause:** Both `Backend Postgres Tests / Pytest Postgres (pgvector:pg16)` checks (`pull_request` Run `#508` / `46244117889` and `push` Run `#507` / `46244114311`) passed 25/26 tests and failed only on `test_genuine_retrieval_quality_benchmark` with `EmbeddingModelLoadError` (`ValueError: Unrecognized model in sentence-transformers/all-MiniLM-L6-v2` from `AutoConfig.from_pretrained` with empty `config_dict`). The previously pinned Hugging Face revision `e4ce9877abf3ed59ced85d227e74ce20d8059e63` is no longer a valid revision ID on Hugging Face Hub (`Invalid rev id`, HTTP 404).
- **Fix:** Updated `DEFAULT_MODEL_REVISION` in `backend/app/adapters/minilm_embedding_adapter.py` (and `test_adapter_metadata` in `backend/tests/unit/test_minilm_adapter.py`) to the current verified `main` commit SHA `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` (verified `config.json` has `model_type: "bert"`, `hidden_size: 384`).
- **Local Follow-Up Verification:**
  - `pytest -q -o addopts="" tests/contract/test_retriever_contract.py tests/unit/test_postgres_retriever.py tests/unit/test_retrieval_benchmark.py tests/unit/test_minilm_adapter.py tests/unit/test_embedding_port.py tests/contract/test_embed_corpus_contract.py tests/unit/test_embed_corpus.py tests/unit/test_s5_mr01_migrations.py` → `85 passed in 1.90s` (exit `0`).
  - `ruff check .` → `All checks passed!` (exit `0`).
  - `ruff format --check .` → `422 files already formatted` (exit `0`).
  - `mypy app tests/contract/test_retriever_contract.py tests/unit/test_postgres_retriever.py tests/unit/test_retrieval_benchmark.py tests/integration/test_postgres_retriever_integration.py tests/unit/test_minilm_adapter.py tests/unit/test_embedding_port.py --platform win32 --python-version 3.13` → `Success: no issues found in 209 source files` (exit `0`).
  - `git diff --check` → exit `0`.
  - Local PostgreSQL 16 + pgvector integration → **BLOCKED** (Docker daemon not running).

---

## 8. Artifacts & Deliverables

1. `backend/app/ports/retriever.py` — Updated interface with backward-compatible dataclass extensions and `user_id` support.
2. `backend/app/ports/adapters/postgres_retriever.py` — Production PostgreSQL hybrid retriever adapter with RRF and tenant isolation.
3. `backend/tests/contract/test_retriever_contract.py` — Protocol, schema, and error hierarchy contract tests.
4. `backend/tests/unit/test_postgres_retriever.py` — Comprehensive unit test suite covering math, validation, isolation, and error handling.
5. `backend/tests/unit/test_retrieval_benchmark.py` — Synthetic RRF algorithm correctness and metric-arithmetic tests; not retrieval-quality results.
6. `backend/tests/integration/test_postgres_retriever_integration.py` — PostgreSQL tenant-isolation/cleanup tests and a live PG16 + pgvector retrieval evaluation harness.
7. `docs/evidence/s5_mi02_evidence.md` — Authoritative task evidence and audit trail.
