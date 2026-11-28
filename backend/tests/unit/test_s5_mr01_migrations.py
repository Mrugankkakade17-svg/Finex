"""Contract checks for the S5-MR01 pgvector and full-text migrations."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

VERSIONS = Path(__file__).parents[2] / "alembic" / "versions"


def load_migration(filename: str, monkeypatch: pytest.MonkeyPatch) -> tuple[ModuleType, Mock]:
    spec = importlib.util.spec_from_file_location(filename[:-3], VERSIONS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    recorder = Mock()
    monkeypatch.setattr(module, "op", recorder)
    return module, recorder


def test_vector_migration_follows_current_head_and_creates_hnsw(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration("fx_010_s5_mr01_pgvector_chunks.py", monkeypatch)

    assert migration.revision == "s5mr01_fx010"
    assert migration.down_revision == "s3li02_goal_contributions"
    migration.upgrade()

    sql = "\n".join(call.args[0] for call in recorder.execute.call_args_list)
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "embedding vector(384) NOT NULL" in sql
    assert "UNIQUE (document_id, chunk_index, model_version)" in sql
    assert "USING hnsw (embedding vector_cosine_ops)" in sql


def test_vector_migration_downgrade_removes_index_before_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration("fx_010_s5_mr01_pgvector_chunks.py", monkeypatch)

    migration.downgrade()

    statements = [call.args[0] for call in recorder.execute.call_args_list]
    assert statements == [
        "DROP INDEX IF EXISTS finex.ix_document_chunks_embedding_hnsw",
        "DROP TABLE IF EXISTS finex.document_chunks",
    ]


def test_tsvector_migration_adds_generated_search_column_and_gin_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration("fx_011_s5_mr01_tsvector_search.py", monkeypatch)

    assert migration.revision == "s5mr01_fx011"
    assert migration.down_revision == "s5mr01_fx010"
    migration.upgrade()

    sql = "\n".join(call.args[0] for call in recorder.execute.call_args_list)
    assert "GENERATED ALWAYS AS (to_tsvector('english', content)) STORED" in sql
    assert "USING gin (search_vector)" in sql


def test_tsvector_migration_downgrade_removes_index_before_column(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    migration, recorder = load_migration("fx_011_s5_mr01_tsvector_search.py", monkeypatch)

    migration.downgrade()

    statements = [call.args[0] for call in recorder.execute.call_args_list]
    assert statements == [
        "DROP INDEX IF EXISTS finex.ix_document_chunks_search_vector_gin",
        "ALTER TABLE finex.document_chunks DROP COLUMN IF EXISTS search_vector",
    ]
