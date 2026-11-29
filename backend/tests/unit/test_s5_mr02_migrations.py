"""Contract checks for the reversible S5-MR02 learning migration."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import Mock

import pytest

VERSIONS = Path(__file__).parents[2] / "alembic" / "versions"


def test_learning_migration_creates_and_downgrades_tables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = importlib.util.spec_from_file_location(
        "fx_012_s5_mr02_learning_tables",
        VERSIONS / "fx_012_s5_mr02_learning_tables.py",
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    recorder = Mock()
    monkeypatch.setattr(migration, "op", recorder)

    assert migration.revision == "s5mr02_fx012"
    assert migration.down_revision == "s4li02_retirement_plans"

    migration.upgrade()
    sql = "\n".join(call.args[0] for call in recorder.execute.call_args_list)
    for table in (
        "learning_modules",
        "learning_lessons",
        "learning_quizzes",
        "learning_quiz_questions",
        "learning_quiz_attempts",
        "learning_lesson_progress",
    ):
        assert f"CREATE TABLE finex.{table}" in sql

    recorder.reset_mock()
    migration.downgrade()
    statements = [call.args[0] for call in recorder.execute.call_args_list]
    assert statements[-1] == "DROP TABLE IF EXISTS finex.learning_modules"

