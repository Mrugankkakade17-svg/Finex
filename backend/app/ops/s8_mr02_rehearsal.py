"""S8-MR02 backup, clean-database migration, and rollback rehearsal.

The drill uses temporary SQLite files and Alembic's offline SQL renderer.
It never opens LOCAL_DB_PATH, never contacts a live database, and never prints
connection strings.
"""

from __future__ import annotations

import hashlib
import inspect
import io
import sqlite3
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from alembic.script import ScriptDirectory

from app.domain.local_application import LocalStoreUnavailable
from app.ports.adapters.sqlite_local_schema import (
    S1_SCHEMA_STATEMENTS,
    SCHEMA_VERSION,
    bootstrap_schema,
    inspect_schema,
)

OWNER_A = "11111111-1111-4111-8111-111111111111"
OWNER_B = "22222222-2222-4222-8222-222222222222"
ALIAS_A = "rehearsal-owner"
ALIAS_B = "rehearsal-other"
CREATED_AT = "2026-01-01T00:00:00+00:00"
OFFLINE_DATABASE_URL = "postgresql://rehearsal:rehearsal@127.0.0.1:5432/finex_rehearsal"


class RehearsalError(Exception):
    """Safe operator failure. The message never includes file contents or secrets."""


@dataclass(frozen=True)
class TimedStep:
    name: str
    elapsed_ms: float
    status: str
    detail: str


@dataclass(frozen=True)
class RehearsalReport:
    steps: tuple[TimedStep, ...]
    schema_version: int
    backup_bytes: int
    restored_user_ids: tuple[str, ...]
    source_user_ids_after_backup: tuple[str, ...]
    clean_fingerprint: str
    clean_fingerprints_match: bool
    rollback_version: int
    rollback_kept_prior_tables: bool
    alembic_head: str
    upgrade_sql_sha256: str
    rollback_contract_sha256: str
    upgrade_sql_stable: bool
    rollback_contract_stable: bool
    database_state: str


def _backend_dir() -> Path:
    return Path(__file__).resolve().parents[2]


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


def _timed(name: str, action: Callable[[], str]) -> TimedStep:
    started = time.perf_counter()
    detail = action()
    return TimedStep(name=name, elapsed_ms=_elapsed_ms(started), status="ok", detail=detail)


def _insert_user(connection: sqlite3.Connection, user_id: str, alias: str) -> None:
    connection.execute(
        "INSERT INTO local_users(user_id,alias,active,created_at) VALUES(?,?,1,?)",
        (user_id, alias, CREATED_AT),
    )


def _user_ids(path: Path) -> tuple[str, ...]:
    with closing(_connect(path)) as connection:
        rows = connection.execute("SELECT user_id FROM local_users ORDER BY user_id").fetchall()
    return tuple(str(row["user_id"]) for row in rows)


def _schema_fingerprint(path: Path) -> str:
    with closing(_connect(path)) as connection:
        rows = connection.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' ORDER BY name"
        ).fetchall()
    payload = "\n".join(f"{row['type']}|{row['name']}|{row['sql']}" for row in rows)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def inspect_database_state(path: Path) -> str:
    """Return empty, ready, or error without changing the file."""
    if not path.exists() or path.stat().st_size == 0:
        return "empty"
    try:
        with closing(_connect(path)) as connection:
            version = inspect_schema(connection)
    except (sqlite3.DatabaseError, sqlite3.Error, LocalStoreUnavailable):
        return "error"
    if version == 0:
        return "empty"
    return "ready"


def sqlite_backup(source: Path, destination: Path) -> int:
    """Copy a live database with SQLite's backup API, then check integrity."""
    if not source.is_file():
        raise RehearsalError("Source database is missing.")
    if destination.exists():
        raise RehearsalError("Backup destination already exists.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(_connect(source)) as src, closing(_connect(destination)) as dst:
            src.execute("PRAGMA wal_checkpoint(PASSIVE)")
            src.backup(dst)
            check = dst.execute("PRAGMA integrity_check").fetchone()
            if check is None or check[0] != "ok":
                raise RehearsalError("Backup failed integrity check.")
        return destination.stat().st_size
    except RehearsalError:
        destination.unlink(missing_ok=True)
        raise
    except sqlite3.Error as exc:
        destination.unlink(missing_ok=True)
        raise RehearsalError("Backup could not be completed.") from exc


def sqlite_restore(backup: Path, destination: Path) -> int:
    """Restore by backing the snapshot up into a new file. The snapshot stays unchanged."""
    if destination.exists():
        raise RehearsalError("Restore destination already exists.")
    size = sqlite_backup(backup, destination)
    with closing(_connect(destination)) as connection:
        check = connection.execute("PRAGMA integrity_check").fetchone()
        if check is None or check[0] != "ok":
            destination.unlink(missing_ok=True)
            raise RehearsalError("Restored database failed integrity check.")
        if inspect_schema(connection) != SCHEMA_VERSION:
            destination.unlink(missing_ok=True)
            raise RehearsalError("Restored database schema is not the current version.")
    return size


def bootstrap_clean(path: Path, seed: Callable[[sqlite3.Connection], None] | None = None) -> int:
    """Apply the current local schema to an empty file."""
    if path.exists():
        raise RehearsalError("Clean database path already exists.")

    def before_commit(connection: sqlite3.Connection) -> None:
        if seed is not None:
            seed(connection)

    with closing(_connect(path)) as connection:
        bootstrap_schema(connection, before_commit)
        version = inspect_schema(connection)
    if version != SCHEMA_VERSION:
        raise RehearsalError("Clean database did not reach the current schema.")
    return version


def drill_rollback(path: Path) -> tuple[int, bool]:
    """Fail a schema-1 to current migration and prove the old generation remains."""
    if path.exists():
        raise RehearsalError("Rollback database path already exists.")
    with closing(_connect(path)) as connection:
        for statement in S1_SCHEMA_STATEMENTS:
            connection.execute(statement)
        connection.execute("INSERT INTO schema_metadata(version) VALUES(1)")
        connection.commit()

    def fail_closed(_connection: sqlite3.Connection) -> None:
        raise RuntimeError("rehearsal rollback")

    with closing(_connect(path)) as connection:
        try:
            bootstrap_schema(connection, fail_closed)
        except RuntimeError:
            rolled_back = True
        else:
            rolled_back = False
        if not rolled_back:
            raise RehearsalError("Rollback drill did not fail closed.")
        version = inspect_schema(connection)
        names = {
            str(row["name"])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'"
            )
        }
    kept_prior = version == 1 and "local_watchlists" not in names and "local_users" in names
    if not kept_prior:
        raise RehearsalError("Rollback drill changed the prior schema.")
    return version, True


def _script_directory() -> ScriptDirectory:
    backend = _backend_dir()
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    return ScriptDirectory.from_config(config)


def _parents(down_revision: object) -> tuple[str, ...]:
    if down_revision is None:
        return ()
    if isinstance(down_revision, str):
        return (down_revision,)
    if isinstance(down_revision, (tuple, list)):
        return tuple(sorted(str(parent) for parent in down_revision))
    raise RehearsalError("Migration parent list is not readable.")


def alembic_head() -> str:
    heads = _script_directory().get_heads()
    if len(heads) != 1:
        raise RehearsalError("Migration graph does not have one head.")
    return heads[0]


def _graph_digest() -> str:
    """Checksum of every revision and its parents, in a fixed order."""
    lines: list[str] = []
    for revision in _script_directory().walk_revisions():
        parents = ",".join(_parents(revision.down_revision))
        lines.append(f"{revision.revision}<-{parents}")
    return _sha256("\n".join(sorted(lines)))


def _offline_sql(direction: str, target: str) -> str:
    """Render migration SQL in-process using Alembic's offline context.

    Uses a plain psycopg2 URL so no driver needs to connect.  The offline
    context writes SQL to a StringIO buffer and never opens a network socket.

    We set config_file_name=None so that alembic/env.py skips its
    fileConfig() call.  That call uses disable_existing_loggers=True by
    default, which marks every currently-registered logger as disabled and
    breaks caplog-based tests that run afterwards.
    """
    import logging

    backend = _backend_dir()
    config = Config(str(backend / "alembic.ini"))
    # Clear config_file_name so env.py's `if config.config_file_name: fileConfig(...)`
    # guard is skipped, preventing global logger mutation.
    config.config_file_name = None  # type: ignore[assignment]
    config.set_main_option("script_location", str(backend / "alembic"))
    config.set_main_option("sqlalchemy.url", OFFLINE_DATABASE_URL)
    script = ScriptDirectory.from_config(config)

    # Snapshot root handlers in case anything else adds them.
    root_handlers_before = logging.root.handlers[:]

    buf = io.StringIO()

    try:
        if direction == "upgrade":
            base_rev = None
            head_rev = target.split(":")[-1] if ":" in target else target

            def do_upgrade(rev: tuple[str, ...], context: object) -> list[object]:  # type: ignore[type-arg]
                return script._upgrade_revs(head_rev, rev)  # type: ignore[attr-defined, return-value, arg-type]

            with EnvironmentContext(
                config,
                script,
                fn=do_upgrade,
                as_sql=True,
                starting_rev=base_rev,
                destination_rev=head_rev,
                output_buffer=buf,
            ):
                script.run_env()
        else:
            raise RehearsalError("Only upgrade direction is supported for SQL rendering.")
    finally:
        # Remove any handlers added by alembic during run_env.
        for handler in logging.root.handlers[:]:
            if handler not in root_handlers_before:
                logging.root.removeHandler(handler)

    sql = buf.getvalue()
    if not sql.strip():
        raise RehearsalError("Migration SQL could not be rendered.")
    return sql


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rollback_contract() -> str:
    """Checksum every revision's rollback implementation plus the parent graph.

    Alembic's offline downgrade of a merge revision can pick one parent at random,
    so rollback SQL is not necessarily a stable artifact. The contract therefore
    checks the actual downgrade implementation and source location for every
    revision, and verifies that the migration parent graph does not change.
    """
    lines: list[str] = []
    for revision in _script_directory().walk_revisions():
        downgrade = getattr(revision.module, "downgrade", None)
        if not callable(downgrade):
            raise RehearsalError("A migration is missing a rollback function.")
        try:
            rollback_source = inspect.getsource(downgrade)
        except (OSError, TypeError) as exc:
            raise RehearsalError("A migration rollback implementation is unreadable.") from exc
        lines.append(f"{revision.revision}:downgrade:{_sha256(rollback_source)}")
    return _sha256("\n".join(sorted(lines)) + "\n" + _graph_digest())


def _sql_fingerprint(sql: str) -> str:
    """Hash SQL while normalizing only independently ordered CREATE INDEX statements."""
    lines = sql.splitlines(keepends=True)
    index_positions: list[int] = []
    index_lines: list[str] = []
    for position, line in enumerate(lines):
        stripped = line.strip().upper()
        if stripped.startswith("CREATE INDEX ") or stripped.startswith("CREATE UNIQUE INDEX "):
            index_positions.append(position)
            index_lines.append(line)

    normalized = list(lines)
    for position, line in zip(index_positions, sorted(index_lines), strict=True):
        normalized[position] = line
    return _sha256("".join(normalized))


def migration_reproducibility() -> tuple[str, str, str, bool, bool]:
    """Render clean-database upgrade SQL twice and checksum the rollback contract twice."""
    head = alembic_head()
    upgrade_first = _sql_fingerprint(_offline_sql("upgrade", "base:head"))
    upgrade_second = _sql_fingerprint(_offline_sql("upgrade", "base:head"))
    rollback_first = _rollback_contract()
    rollback_second = _rollback_contract()
    return (
        head,
        upgrade_first,
        rollback_first,
        upgrade_first == upgrade_second,
        rollback_first == rollback_second,
    )


def run_rehearsal(workdir: Path) -> RehearsalReport:
    """Run the full drill inside an empty directory the caller owns."""
    if workdir.exists() and any(workdir.iterdir()):
        raise RehearsalError("Rehearsal directory must be empty.")
    workdir.mkdir(parents=True, exist_ok=True)
    steps: list[TimedStep] = []

    live = workdir / "live.sqlite3"
    backup = workdir / "live.backup.sqlite3"
    restored = workdir / "restored.sqlite3"
    clean_a = workdir / "clean-a.sqlite3"
    clean_b = workdir / "clean-b.sqlite3"
    rollback = workdir / "rollback.sqlite3"

    def migrate_live() -> str:
        def seed(connection: sqlite3.Connection) -> None:
            _insert_user(connection, OWNER_A, ALIAS_A)

        version = bootstrap_clean(live, seed)
        return f"schema={version} users=1"

    steps.append(_timed("migrate_populated_database", migrate_live))

    backup_size = 0

    def take_backup() -> str:
        nonlocal backup_size
        backup_size = sqlite_backup(live, backup)
        return f"bytes={backup_size}"

    steps.append(_timed("backup", take_backup))

    def mutate_after_backup() -> str:
        with closing(_connect(live)) as connection:
            _insert_user(connection, OWNER_B, ALIAS_B)
            connection.commit()
        return "added user after the snapshot"

    steps.append(_timed("mutate_source_after_backup", mutate_after_backup))

    def restore_snapshot() -> str:
        sqlite_restore(backup, restored)
        return f"state={inspect_database_state(restored)}"

    steps.append(_timed("restore", restore_snapshot))

    restored_ids = _user_ids(restored)
    source_ids = _user_ids(live)
    if restored_ids != (OWNER_A,):
        raise RehearsalError("Restore did not return only the backed-up owner.")
    if source_ids != (OWNER_A, OWNER_B):
        raise RehearsalError("Backup changed the live database.")

    fingerprints: list[str] = []

    def migrate_clean_pair() -> str:
        bootstrap_clean(clean_a)
        bootstrap_clean(clean_b)
        fingerprints.append(_schema_fingerprint(clean_a))
        fingerprints.append(_schema_fingerprint(clean_b))
        return f"match={fingerprints[0] == fingerprints[1]}"

    steps.append(_timed("migrate_two_clean_databases", migrate_clean_pair))
    if len(fingerprints) != 2 or fingerprints[0] != fingerprints[1]:
        raise RehearsalError("Two clean databases did not migrate to the same schema.")
    if inspect_database_state(clean_a) != "ready":
        raise RehearsalError("Clean database was not ready after migration.")
    if _user_ids(clean_a) != ():
        raise RehearsalError("Clean database was not empty of users.")

    rollback_version = 0

    def rollback_step() -> str:
        nonlocal rollback_version
        rollback_version, _kept = drill_rollback(rollback)
        return f"version={rollback_version}"

    steps.append(_timed("rollback_drill", rollback_step))

    migration_bits: list[tuple[str, str, str, bool, bool]] = []

    def migration_step() -> str:
        migration_bits.append(migration_reproducibility())
        step_head, _upgrade_sha, _rollback_sha, upgrade_stable, rollback_stable = migration_bits[0]
        return f"head={step_head} upgrade_stable={upgrade_stable} rollback_stable={rollback_stable}"

    steps.append(_timed("migration_sql_reproducibility", migration_step))
    head, upgrade_sha, rollback_sha, upgrade_stable, rollback_stable = migration_bits[0]
    if not upgrade_stable or not rollback_stable:
        raise RehearsalError("Migration SQL was not reproducible.")

    return RehearsalReport(
        steps=tuple(steps),
        schema_version=SCHEMA_VERSION,
        backup_bytes=backup_size,
        restored_user_ids=restored_ids,
        source_user_ids_after_backup=source_ids,
        clean_fingerprint=fingerprints[0],
        clean_fingerprints_match=True,
        rollback_version=rollback_version,
        rollback_kept_prior_tables=True,
        alembic_head=head,
        upgrade_sql_sha256=upgrade_sha,
        rollback_contract_sha256=rollback_sha,
        upgrade_sql_stable=upgrade_stable,
        rollback_contract_stable=rollback_stable,
        database_state=inspect_database_state(restored),
    )


def iter_rehearsal(workdir: Path) -> Iterator[tuple[str, RehearsalReport | None]]:
    """Yield loading, then ready or error. The caller still owns workdir."""
    yield ("loading", None)
    try:
        report = run_rehearsal(workdir)
    except RehearsalError:
        yield ("error", None)
        raise
    yield ("ready", report)


def format_report(report: RehearsalReport) -> str:
    lines = [
        "S8-MR02 backup, restore, and rollback rehearsal",
        f"database_state={report.database_state}",
        f"schema_version={report.schema_version}",
        f"backup_bytes={report.backup_bytes}",
        f"restored_users={len(report.restored_user_ids)}",
        f"source_users_after_backup={len(report.source_user_ids_after_backup)}",
        f"clean_fingerprints_match={report.clean_fingerprints_match}",
        f"clean_fingerprint_sha256={report.clean_fingerprint}",
        f"rollback_version={report.rollback_version}",
        f"rollback_kept_prior_tables={report.rollback_kept_prior_tables}",
        f"alembic_head={report.alembic_head}",
        f"upgrade_sql_stable={report.upgrade_sql_stable}",
        f"rollback_contract_stable={report.rollback_contract_stable}",
        f"upgrade_sql_sha256={report.upgrade_sql_sha256}",
        f"rollback_contract_sha256={report.rollback_contract_sha256}",
        "timings_ms:",
    ]
    for step in report.steps:
        lines.append(
            f"  {step.name} status={step.status} elapsed_ms={step.elapsed_ms} {step.detail}"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    import tempfile

    with tempfile.TemporaryDirectory(prefix="s8-mr02-") as temporary:
        report = run_rehearsal(Path(temporary))
    sys.stdout.write(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
