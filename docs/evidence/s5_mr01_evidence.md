# S5-MR01 Migration Evidence

## Changes

- Added `s5mr01_fx010` to enable pgvector and persist document chunks with 384-dimensional MiniLM embeddings, idempotency key `(document_id, chunk_index, model_version)`, and an HNSW cosine index.
- Added `s5mr01_fx011` with a generated English `tsvector` and GIN index for full-text search.
- Kept both revisions reversible. Downgrade removes the indexes and table/column in dependency order. The shared `vector` extension is intentionally retained so other database objects can continue using it.
- The task text referred to `fx_007` and `fx_008`, but those identifiers are already occupied by the Sprint 3 merge and checkpoint in the current `origin/dev` history. These revisions use the next free sequence, `fx_010` and `fx_011`, and follow the current single Alembic head.

## Verification

Commands were run from `backend/`.

| Command | Result |
| --- | --- |
| `python -m ruff check .` | Passed: `All checks passed!` |
| `python -m pytest -q --no-cov tests/unit/test_s5_mr01_migrations.py` | Passed: `4 passed in 1.24s` |
| `python -m alembic -c alembic.ini heads` | Passed: `s5mr01_fx011 (head)` |
| `python -m alembic -c alembic.ini upgrade head --sql` | Passed: generated PostgreSQL SQL includes the vector extension, `vector(384)` column, HNSW cosine index, generated `tsvector`, and GIN index. |
| `python -m alembic -c alembic.ini downgrade --sql s5mr01_fx011:base` | Passed: generated downgrade SQL removes the GIN index and search column before the HNSW index and chunk table. |
| `python -m pytest -q` | Could not collect the full suite in this environment: 55 modules fail to import because `databricks` is not installed (`ModuleNotFoundError`). |

`DATABASE_URL` was not configured, so no live PostgreSQL upgrade/downgrade/upgrade was run. The SQL generation and focused tests verify the migration graph and emitted DDL; a database-backed round trip remains to be run in a configured PostgreSQL environment.
