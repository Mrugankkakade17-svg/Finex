"""Unit coverage for the S8-MR02 backup, empty-database, and rollback drill."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.ops.s8_mr02_rehearsal import (
    OWNER_A,
    RehearsalError,
    _rollback_contract,
    _sql_fingerprint,
    alembic_head,
    bootstrap_clean,
    drill_rollback,
    inspect_database_state,
    sqlite_backup,
    sqlite_restore,
)
from app.ports.adapters.sqlite_local_schema import SCHEMA_VERSION


def test_missing_and_blank_databases_are_empty(tmp_path: Path) -> None:
    assert inspect_database_state(tmp_path / "missing.sqlite3") == "empty"
    blank = tmp_path / "blank.sqlite3"
    blank.write_bytes(b"")
    assert inspect_database_state(blank) == "empty"


def test_garbage_database_is_an_error(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.sqlite3"
    garbage.write_text("this is not a database", encoding="utf-8")
    assert inspect_database_state(garbage) == "error"


def test_backup_refuses_a_missing_source_and_an_existing_destination(tmp_path: Path) -> None:
    source = tmp_path / "missing.sqlite3"
    destination = tmp_path / "backup.sqlite3"
    with pytest.raises(RehearsalError, match="Source database is missing"):
        sqlite_backup(source, destination)
    assert not destination.exists()

    live = tmp_path / "live.sqlite3"
    bootstrap_clean(live)
    destination.write_bytes(b"keep")
    with pytest.raises(RehearsalError, match="already exists"):
        sqlite_backup(live, destination)
    assert destination.read_bytes() == b"keep"


def test_clean_migration_is_current_and_has_no_users(tmp_path: Path) -> None:
    database = tmp_path / "clean.sqlite3"
    assert bootstrap_clean(database) == SCHEMA_VERSION
    assert inspect_database_state(database) == "ready"
    with sqlite3.connect(database) as connection:
        count = connection.execute("SELECT COUNT(*) FROM local_users").fetchone()
    assert count is not None
    assert count[0] == 0


def test_backup_and_restore_round_trip_keeps_only_the_owner(tmp_path: Path) -> None:
    live = tmp_path / "live.sqlite3"
    backup = tmp_path / "live.backup.sqlite3"
    restored = tmp_path / "restored.sqlite3"

    def seed(connection: sqlite3.Connection) -> None:
        connection.execute(
            "INSERT INTO local_users(user_id,alias,active,created_at) VALUES(?,?,1,?)",
            (OWNER_A, "rehearsal-owner", "2026-01-01T00:00:00+00:00"),
        )

    bootstrap_clean(live, seed)
    size = sqlite_backup(live, backup)
    assert size > 0
    sqlite_restore(backup, restored)
    with sqlite3.connect(restored) as connection:
        rows = connection.execute("SELECT user_id FROM local_users").fetchall()
    assert [row[0] for row in rows] == [OWNER_A]


def test_failed_forward_migration_rolls_back_to_schema_one(tmp_path: Path) -> None:
    database = tmp_path / "rollback.sqlite3"
    version, kept = drill_rollback(database)
    assert version == 1
    assert kept is True
    with sqlite3.connect(database) as connection:
        names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'"
            )
        }
    assert "local_users" in names
    assert "local_watchlists" not in names
    assert "local_paper_accounts" not in names


def test_alembic_graph_has_the_locked_single_head() -> None:
    assert alembic_head() == "s7pa02_mi01_merge"


def test_restore_refuses_an_existing_destination(tmp_path: Path) -> None:
    live = tmp_path / "live.sqlite3"
    backup = tmp_path / "live.backup.sqlite3"
    restored = tmp_path / "restored.sqlite3"
    bootstrap_clean(live)
    sqlite_backup(live, backup)
    restored.write_bytes(b"keep")
    with pytest.raises(RehearsalError, match="already exists"):
        sqlite_restore(backup, restored)
    assert restored.read_bytes() == b"keep"


def test_sql_fingerprint_preserves_statement_order() -> None:
    first = "CREATE TABLE alpha (id INTEGER);\nCREATE TABLE beta (id INTEGER);\n"
    second = "CREATE TABLE beta (id INTEGER);\nCREATE TABLE alpha (id INTEGER);\n"

    assert _sql_fingerprint(first) != _sql_fingerprint(second)


def test_sql_fingerprint_normalizes_only_index_order() -> None:
    first = (
        "CREATE TABLE alpha (id INTEGER);\n"
        "CREATE INDEX ix_alpha_id ON alpha (id);\n"
        "CREATE INDEX ix_alpha_name ON alpha (name);\n"
    )
    second = (
        "CREATE TABLE alpha (id INTEGER);\n"
        "CREATE INDEX ix_alpha_name ON alpha (name);\n"
        "CREATE INDEX ix_alpha_id ON alpha (id);\n"
    )

    assert _sql_fingerprint(first) == _sql_fingerprint(second)


def test_rollback_contract_includes_migration_implementations() -> None:
    first = _rollback_contract()
    second = _rollback_contract()

    assert len(first) == 64
    assert first == second
