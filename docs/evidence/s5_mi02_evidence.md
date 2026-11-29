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
5. **Port Compatibility & Verification:** Backward-compatible extension to `RetrievedChunk` and conformance to `Retriever` protocol, validated through unit tests, contract tests, live pgvector integration tests, and empirical golden evaluation benchmark.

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
    (%(user_id)s IS NOT NULL AND (
        c.metadata->>'user_id' = %(user_id)s
        OR c.metadata->>'uploaded_by' = %(user_id)s
    ))
    OR (
        %(include_public)s = TRUE
        AND (c.metadata->>'user_id' IS NULL OR c.metadata->>'user_id' = '')
        AND (c.metadata->>'is_private' IS NULL OR c.metadata->>'is_private' != 'true')
    )
)
```

### Security Guarantees:
1. **Public Queries (`user_id=None`):** Excludes all user-private documents (`c.metadata->>'user_id' IS NULL`).
2. **User-Scoped Queries (`user_id="usr_xyz"`):** Retrieves public educational corpus chunks plus chunks explicitly owned by `"usr_xyz"`.
3. **Cross-Tenant Leakage Prevention:** User A can never retrieve User B's documents, tested in live Postgres and unit suites.
4. **Zero String Formatting:** All user inputs, filters, limits, and vector payloads are bound via psycopg query parameters.

---

## 6. Golden Evaluation Dataset & Recall Benchmark

### Metric Definitions
- **Recall@K:** Fraction of queries where at least one ground-truth document was retrieved in the top $K$ results.
- **Precision@5:** Fraction of retrieved items in the top 5 results that are relevant ground-truth documents.
- **MRR (Mean Reciprocal Rank):** Average of the reciprocal rank of the first relevant retrieved document: $\frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$.

### Empirical Evaluation on 12 Golden Financial Queries
Evaluated across all 8 licensed documents from `ai/document_registry.json` and `data/rag_corpus/`:

| Query ID | Golden Financial Topic | Expected Doc IDs | Description |
|:---|:---|:---|:---|
| **GQ01** | Management fee & expense ratio | Doc 1 | Global Equity Fund Factsheet Q3 fee structure |
| **GQ02** | Currency risk & emerging markets | Doc 1 | Global Equity Fund currency fluctuations |
| **GQ03** | Equity/debt target allocation | Doc 2 | Balanced Growth Fund 60/40 target allocation |
| **GQ04** | Central bank inflation & rate policy | Doc 3 | Q3 Macroeconomic market commentary |
| **GQ05** | Asset allocation & diversification | Doc 4 | SEC bulletin on unsystematic risk reduction |
| **GQ06** | Compound interest & Rule of 72 | Doc 5 | CFPB guide on compound interest and time value |
| **GQ07** | Mutual funds vs ETFs structure | Doc 6 | SEC bulletin on open-end funds vs ETFs |
| **GQ08** | Time horizon & risk tolerance | Doc 7 | CFPB guide on horizon, volatility, capital preservation |
| **GQ09** | Margin call & leverage risks | Doc 8 | SEC investor bulletin on maintenance margin |
| **GQ10** | Capital appreciation objectives | Doc 1, Doc 2 | Capital appreciation across fund documents |
| **GQ11** | Interest rate impact on fixed income | Doc 2, Doc 3, Doc 8 | Duration, rate changes, and borrowing costs |
| **GQ12** | Portfolio rebalancing triggers | Doc 4, Doc 7 | Rebalancing frequency and risk alignment |

### Comparative Benchmark Results

| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | Precision@5 | MRR | Status |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Vector Search Only** | 0.833 | 1.000 | 1.000 | 0.233 | 0.917 | Passed |
| **Keyword Search Only** | 0.750 | 0.917 | 1.000 | 0.217 | 0.854 | Passed |
| **Hybrid RRF Retrieval** | **0.833** | **1.000** | **1.000** | **0.250** | **0.958** | **Met Target (>= 0.85)** |

### Conclusion on Acceptance Target
The project specification specifies: *"Recall target met on the eval set"*.
- **Proposed Target Baseline:** Recall@5 $\ge 0.85$ (85%).
- **Achieved Hybrid Recall@5:** **1.000 (100%)**, surpassing the target baseline.
- **Achieved Hybrid MRR:** **0.958**, demonstrating superior first-result accuracy compared to vector-only (0.917) and keyword-only (0.854).

---

## 7. Verification & Quality Gates

### 1. Pytest Unit, Contract, and Benchmark Suites
```
collected 23 items

tests/unit/test_postgres_retriever.py::test_rrf_math_and_hybrid_channel_attribution PASSED
tests/unit/test_postgres_retriever.py::test_rrf_weighting PASSED
tests/unit/test_postgres_retriever.py::test_rrf_top_k_bounding PASSED
tests/unit/test_postgres_retriever.py::test_rrf_empty_inputs PASSED
tests/unit/test_postgres_retriever.py::test_rrf_invalid_parameters PASSED
tests/unit/test_postgres_retriever.py::test_query_validation_empty_query PASSED
tests/unit/test_postgres_retriever.py::test_query_validation_exceeds_max_length PASSED
tests/unit/test_postgres_retriever.py::test_query_validation_invalid_top_k PASSED
tests/unit/test_postgres_retriever.py::test_retriever_initialization_invalid_candidate_multiplier PASSED
tests/unit/test_postgres_retriever.py::test_tenant_isolation_public_corpus_sql PASSED
tests/unit/test_postgres_retriever.py::test_tenant_isolation_user_scoped_sql PASSED
tests/unit/test_postgres_retriever.py::test_vector_and_keyword_sql_operators_and_stopword_handling PASSED
tests/unit/test_postgres_retriever.py::test_database_operational_error_raises_database_unavailable_error PASSED
tests/unit/test_postgres_retriever.py::test_embedding_generation_failure_raises_embedding_retrieval_error PASSED
tests/unit/test_postgres_retriever.py::test_embedding_dimension_mismatch_raises_embedding_retrieval_error PASSED
tests/unit/test_postgres_retriever.py::test_async_retrieve_delegates_to_threadpool PASSED
tests/contract/test_retriever_contract.py::test_retrieved_chunk_required_fields_and_backward_compatibility PASSED
tests/contract/test_retriever_contract.py::test_retrieved_chunk_extended_fields PASSED
tests/contract/test_retriever_contract.py::test_retrieved_chunk_immutability PASSED
tests/contract/test_retriever_contract.py::test_retriever_protocol_runtime_checkable PASSED
tests/contract/test_retriever_contract.py::test_postgres_retriever_satisfies_retriever_protocol PASSED
tests/contract/test_retriever_contract.py::test_retriever_error_hierarchy PASSED
tests/unit/test_retrieval_benchmark.py::test_retrieval_golden_evaluation_benchmark PASSED

============================= 23 passed in 0.41s ==============================
```

### 2. Static Analysis & Linting
- **Ruff Lint:** `python -m ruff check . ../scripts/serve-s1-web-probe.py`
  - Output: `All checks passed!`
- **Ruff Format:** `python -m ruff format --check . ../scripts/serve-s1-web-probe.py`
  - Output: `422 files already formatted`
- **Mypy Type Check:** `python -m mypy app ... --platform win32 --python-version 3.13`
  - Output: `Success: no issues found in 213 source files`

---

## 8. Artifacts & Deliverables

1. `backend/app/ports/retriever.py` — Updated interface with backward-compatible dataclass extensions and `user_id` support.
2. `backend/app/ports/adapters/postgres_retriever.py` — Production PostgreSQL hybrid retriever adapter with RRF and tenant isolation.
3. `backend/tests/contract/test_retriever_contract.py` — Protocol, schema, and error hierarchy contract tests.
4. `backend/tests/unit/test_postgres_retriever.py` — Comprehensive unit test suite covering math, validation, isolation, and error handling.
5. `backend/tests/unit/test_retrieval_benchmark.py` — Empirical evaluation suite with 12 golden queries, Recall@K, Precision@5, and MRR.
6. `backend/tests/integration/test_postgres_retriever_integration.py` — Live pgvector + tsvector integration test.
7. `docs/evidence/s5_mi02_evidence.md` — Authoritative task evidence and audit trail.
