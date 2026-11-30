"""Integration contract for the S8-MR02 rehearsal report."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.ops.s8_mr02_rehearsal import (
    OWNER_A,
    OWNER_B,
    SCHEMA_VERSION,
    RehearsalError,
    format_report,
    iter_rehearsal,
    run_rehearsal,
)


def test_rehearsal_restores_one_user_and_records_timings(tmp_path: Path) -> None:
    workdir = tmp_path / "drill"
    phases: list[str] = []
    report = None
    for phase, current in iter_rehearsal(workdir):
        phases.append(phase)
        report = current or report

    assert phases == ["loading", "ready"]
    assert report is not None
    assert report.database_state == "ready"
    assert report.schema_version == SCHEMA_VERSION
    assert report.backup_bytes > 0
    assert report.restored_user_ids == (OWNER_A,)
    assert report.source_user_ids_after_backup == (OWNER_A, OWNER_B)
    assert report.clean_fingerprints_match is True
    assert len(report.clean_fingerprint) == 64
    assert report.rollback_version == 1
    assert report.rollback_kept_prior_tables is True
    assert report.alembic_head == "s6mr01_s5mr02_merge"
    assert report.upgrade_sql_stable is True
    assert report.rollback_contract_stable is True
    assert len(report.upgrade_sql_sha256) == 64
    assert len(report.rollback_contract_sha256) == 64
    assert [step.name for step in report.steps] == [
        "migrate_populated_database",
        "backup",
        "mutate_source_after_backup",
        "restore",
        "migrate_two_clean_databases",
        "rollback_drill",
        "migration_sql_reproducibility",
    ]
    assert all(step.status == "ok" and step.elapsed_ms >= 0 for step in report.steps)
    rendered = format_report(report)
    assert "S8-MR02 backup, restore, and rollback rehearsal" in rendered
    assert OWNER_A not in rendered
    assert "postgresql://" not in rendered


def test_rehearsal_refuses_a_directory_that_already_has_files(tmp_path: Path) -> None:
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "notes.txt").write_text("keep", encoding="utf-8")
    phases: list[str] = []
    with pytest.raises(RehearsalError, match="must be empty"):
        for phase, _report in iter_rehearsal(occupied):
            phases.append(phase)
    assert phases == ["loading", "error"]
    assert (occupied / "notes.txt").read_text(encoding="utf-8") == "keep"


def test_second_clean_run_matches_the_first_fingerprint(tmp_path: Path) -> None:
    first = run_rehearsal(tmp_path / "first")
    second = run_rehearsal(tmp_path / "second")
    assert first.clean_fingerprint == second.clean_fingerprint
    assert first.upgrade_sql_sha256 == second.upgrade_sql_sha256
    assert first.rollback_contract_sha256 == second.rollback_contract_sha256
    assert first.alembic_head == second.alembic_head
