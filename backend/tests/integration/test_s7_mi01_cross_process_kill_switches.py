"""Cross-process regression tests for Sprint 7 (S7-MI01) operational kill switches.

Verifies that:
1. An admin toggle in one process is immediately observed at execution time by
   an independent Python subprocess (separate process space, separate memory).
2. Standalone job processes (embed_corpus, snapshot_portfolios) observe disabled
   kill switches in shared storage and skip execution safely with zero side effects.
3. New process startup / restarts seed missing defaults via `ON CONFLICT DO NOTHING`,
   never overwriting an already-persisted admin decision (`False` is never reset to `True`).
4. Real PostgreSQL persistence cross-process verification when PostgreSQL is configured.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Generator

import pytest

from app.repositories.feature_flag_repository import (
    FeatureFlagRepository,
)


@pytest.fixture
def shared_sqlite_env() -> Generator[dict[str, str], None, None]:
    """Provide an isolated shared SQLite database file and environment variables."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = str(Path(tmpdir) / "shared_flags.db")
        env = os.environ.copy()
        env["LOCAL_DB_PATH"] = db_path
        env["APP_PERSISTENCE"] = "sqlite"
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
        yield env


def test_cross_process_admin_toggle_observed_by_worker_subprocess(
    shared_sqlite_env: dict[str, str],
):
    """Test that Process A toggling a flag is immediately observed by Process B subprocess."""
    db_path = shared_sqlite_env["LOCAL_DB_PATH"]
    repo = FeatureFlagRepository(db_path=db_path)

    # 1. Initially enabled
    assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is True

    # 2. Process A toggles to False
    repo.set_flag("FEATURE_AI_ASSISTANT", False, updated_by="admin-user-1")
    assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is False

    # 3. Process B (independent subprocess) reads the flag at execution time
    worker_script = (
        "import os\n"
        "from app.repositories.feature_flag_repository import FeatureFlagRepository\n"
        "repo = FeatureFlagRepository(db_path=os.environ['LOCAL_DB_PATH'])\n"
        "enabled = repo.is_flag_enabled('FEATURE_AI_ASSISTANT')\n"
        "print(f'FLAG_STATE:{enabled}')\n"
    )

    res = subprocess.run(
        [sys.executable, "-c", worker_script],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "FLAG_STATE:False" in res.stdout, f"Subprocess output was: {res.stdout}"

    # 4. Process A toggles back to True
    repo.set_flag("FEATURE_AI_ASSISTANT", True, updated_by="admin-user-1")
    assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is True

    # 5. Process B sees the re-enabled state
    res2 = subprocess.run(
        [sys.executable, "-c", worker_script],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "FLAG_STATE:True" in res2.stdout, f"Subprocess output was: {res2.stdout}"


def test_cross_process_startup_does_not_overwrite_persisted_false(
    shared_sqlite_env: dict[str, str],
):
    """Process initialization must NEVER reset a persisted `False` to default `True`."""
    db_path = shared_sqlite_env["LOCAL_DB_PATH"]
    repo = FeatureFlagRepository(db_path=db_path)

    # Disable flag
    repo.set_flag("FEATURE_JOB_EMBED_CORPUS", False, updated_by="admin-ops")
    assert repo.is_flag_enabled("FEATURE_JOB_EMBED_CORPUS") is False

    # Simulate fresh process startup / restart
    startup_script = (
        "import os\n"
        "from app.repositories.feature_flag_repository import FeatureFlagRepository\n"
        "# Fresh repository instance simulates startup seeding\n"
        "fresh_repo = FeatureFlagRepository(db_path=os.environ['LOCAL_DB_PATH'])\n"
        "fresh_repo._ensure_initialized()\n"
        "val = fresh_repo.is_flag_enabled('FEATURE_JOB_EMBED_CORPUS')\n"
        "print(f'PERSISTED_STATE:{val}')\n"
    )

    res = subprocess.run(
        [sys.executable, "-c", startup_script],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "PERSISTED_STATE:False" in res.stdout, f"Subprocess output was: {res.stdout}"


def test_cross_process_embed_corpus_job_subprocess_skips_when_disabled(
    shared_sqlite_env: dict[str, str],
):
    """Actual CLI runner `python -m app.jobs.embed_corpus` observes kill switch."""
    db_path = shared_sqlite_env["LOCAL_DB_PATH"]
    repo = FeatureFlagRepository(db_path=db_path)

    # Disable corpus embedding flag
    repo.set_flag("FEATURE_JOB_EMBED_CORPUS", False, updated_by="admin-safety")

    # Run embed corpus job via real CLI entry point in subprocess
    res = subprocess.run(
        [sys.executable, "-m", "app.jobs.embed_corpus", "--use-fake"],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    combined_output = f"{res.stdout}\n{res.stderr}"
    assert res.returncode == 0, (
        f"Expected returncode 0, got {res.returncode}. Output:\n{combined_output}"
    )
    assert (
        "Corpus embedding job skipped: FEATURE_JOB_EMBED_CORPUS is disabled" in combined_output
    ), f"Expected skip message not found in output:\n{combined_output}"


def test_direct_embed_corpus_job_class_skips_when_disabled(
    shared_sqlite_env: dict[str, str],
):
    """Direct CorpusEmbeddingJob class also skips when flag is disabled in separate process."""
    db_path = shared_sqlite_env["LOCAL_DB_PATH"]
    repo = FeatureFlagRepository(db_path=db_path)
    repo.set_flag("FEATURE_JOB_EMBED_CORPUS", False, updated_by="admin-safety")

    cli_script = (
        "import os, sys\n"
        "from app.jobs.embed_corpus import CorpusEmbeddingJob\n"
        "from unittest.mock import MagicMock\n"
        "job = CorpusEmbeddingJob(embedding_port=MagicMock(), chunk_writer=MagicMock())\n"
        "result = job.run()\n"
        "print(f'PROCESSED_DOCS:{result.total_documents_processed}')\n"
        "print(f'UPSERTED_CHUNKS:{result.total_chunks_upserted}')\n"
    )

    res = subprocess.run(
        [sys.executable, "-c", cli_script],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert "PROCESSED_DOCS:0" in res.stdout
    assert "UPSERTED_CHUNKS:0" in res.stdout


def test_cross_process_snapshot_portfolios_job_skips_when_disabled(
    shared_sqlite_env: dict[str, str],
):
    """Actual CLI runner `python -m app.jobs.snapshot_portfolios` observes kill switch."""
    db_path = shared_sqlite_env["LOCAL_DB_PATH"]
    repo = FeatureFlagRepository(db_path=db_path)

    # Disable portfolio snapshot flag
    repo.set_flag("FEATURE_JOB_SNAPSHOT_PORTFOLIOS", False, updated_by="admin-ops")

    res = subprocess.run(
        [sys.executable, "-m", "app.jobs.snapshot_portfolios"],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    combined_output = f"{res.stdout}\n{res.stderr}"
    assert res.returncode == 0, (
        f"Expected returncode 0, got {res.returncode}. Output:\n{combined_output}"
    )
    assert '"portfolios_snapshotted": 0' in res.stdout, (
        f"Expected 0 portfolios snapshotted in stdout:\n{combined_output}"
    )


def test_direct_snapshot_portfolios_job_skips_when_disabled(
    shared_sqlite_env: dict[str, str],
):
    """Direct run_daily_snapshot_job skips when flag is disabled in separate process."""
    db_path = shared_sqlite_env["LOCAL_DB_PATH"]
    repo = FeatureFlagRepository(db_path=db_path)
    repo.set_flag("FEATURE_JOB_SNAPSHOT_PORTFOLIOS", False, updated_by="admin-ops")

    snapshot_script = (
        "import asyncio, os\n"
        "from app.jobs.snapshot_portfolios import run_daily_snapshot_job\n"
        "result = asyncio.run(run_daily_snapshot_job())\n"
        "print(f'PORTFOLIOS_SNAPSHOTTED:{result.portfolios_snapshotted}')\n"
    )

    res = subprocess.run(
        [sys.executable, "-c", snapshot_script],
        env=shared_sqlite_env,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert "PORTFOLIOS_SNAPSHOTTED:0" in res.stdout


@pytest.mark.postgres
def test_postgres_cross_process_admin_toggle_and_startup():
    """Real PostgreSQL cross-process admin toggle and startup resilience."""
    db_url = os.getenv("APP_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not db_url:
        pytest.skip("PostgreSQL DATABASE_URL not set in this environment.")

    # Process A initializes and writes to PostgreSQL
    repo = FeatureFlagRepository(database_url=db_url)
    repo._ensure_initialized()

    # Reset to default
    repo.reset_flags_to_default()
    assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is True

    # Process A toggles to False
    repo.set_flag("FEATURE_AI_ASSISTANT", False, updated_by="pg-admin-test")
    assert repo.is_flag_enabled("FEATURE_AI_ASSISTANT") is False

    # Process B (independent subprocess) reads from PostgreSQL
    worker_script = (
        "import os\n"
        "from app.repositories.feature_flag_repository import FeatureFlagRepository\n"
        "db_url = os.environ.get('APP_DATABASE_URL') or os.environ.get('DATABASE_URL')\n"
        "repo = FeatureFlagRepository(database_url=db_url)\n"
        "enabled = repo.is_flag_enabled('FEATURE_AI_ASSISTANT')\n"
        "print(f'PG_FLAG_STATE:{enabled}')\n"
    )

    env = os.environ.copy()
    env["APP_PERSISTENCE"] = "postgresql"
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])

    res = subprocess.run(
        [sys.executable, "-c", worker_script],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "PG_FLAG_STATE:False" in res.stdout, f"Subprocess output: {res.stdout}"

    # Verify startup resilience in Process B
    startup_script = (
        "import os\n"
        "from app.repositories.feature_flag_repository import FeatureFlagRepository\n"
        "db_url = os.environ.get('APP_DATABASE_URL') or os.environ.get('DATABASE_URL')\n"
        "fresh_repo = FeatureFlagRepository(database_url=db_url)\n"
        "fresh_repo._ensure_initialized()\n"
        "val = fresh_repo.is_flag_enabled('FEATURE_AI_ASSISTANT')\n"
        "print(f'PG_PERSISTED:{val}')\n"
    )

    res_startup = subprocess.run(
        [sys.executable, "-c", startup_script],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "PG_PERSISTED:False" in res_startup.stdout

    # Clean up: restore to True
    repo.set_flag("FEATURE_AI_ASSISTANT", True, updated_by="pg-admin-cleanup")
