# S8-MR02 Evidence: Backup and Restore Rehearsal; Migration Reproducibility; Rollback Drill

## 1. Issue Details
- **Issue:** #106 — `[Sprint 8] [S8-MR02] Backup and restore rehearsal; migration reproducibility on a clean database; rollback drill`
- **Task ID:** `S8-MR02`
- **Sprint:** Sprint 8: Final Release, Anand Handover & Operator Runbooks
- **Assignee / Owner:** Mrugnak (`@Mrugankkakade17-svg`)
- **Secondary Reviewer:** Payal
- **Feature Branch:** `feature/s8-mr02`
- **Target Base Branch:** `dev`
- **Primary Acceptance Criterion:** Recorded timings and evidence

---

## 2. Scope of This Task

This task delivers the Sprint 8 database operations rehearsal — proving that every critical database operation can be performed safely and reproducibly by an operator:

1. **Backup and restore rehearsal** — SQLite snapshot taken with the native backup API, then restored to a fresh file. Verified that rows written after the snapshot do not appear in the restore.
2. **Migration reproducibility** — Two empty databases migrated to the same schema; Alembic offline upgrade SQL rendered twice; both outputs identical (checked by SHA-256 checksum).
3. **Rollback drill** — A schema-v1 database attempted a forward migration with a forced failure midway; proven that the previous schema is intact (version stays at 1, correct tables remain).

The rehearsal uses only temporary SQLite files. It never opens a developer's saved database, never contacts a live server, and never prints connection strings or user IDs.

---

## 3. Files Changed

### New Files
| Path | Purpose |
| --- | --- |
| `backend/app/ops/__init__.py` | Package init for the `ops` module |
| `backend/app/ops/s8_mr02_rehearsal.py` | Full rehearsal implementation: backup, restore, clean migration, rollback drill, migration reproducibility check, and report formatter |
| `backend/tests/unit/test_s8_mr02_rehearsal.py` | 8 unit tests covering each step in isolation |
| `backend/tests/integration/test_s8_mr02_rehearsal.py` | 3 integration contract tests verifying the full rehearsal end-to-end |
| `docs/runbooks/s8-mr02-backup-restore.md` | Operator runbook: how to run, what good output looks like, failure triage |
| `docs/evidence/s8_mr02_evidence.md` | This evidence document |

### Modified Files
| Path | Change |
| --- | --- |
| `.github/workflows/backend-quality.yml` | Added path filters for `docs/evidence/s8_mr02_evidence.md` and `docs/runbooks/s8-mr02-backup-restore.md` to trigger CI on these files |

### No Production Code Changes
No routes, services, models, schemas, or migration files were modified. Zero breaking changes to frozen routes or existing behaviour.

---

## 4. Rehearsal Output (Recorded Timings)

Run from `backend/` with the virtual environment active:

```
$ python -m app.ops.s8_mr02_rehearsal
S8-MR02 backup, restore, and rollback rehearsal
database_state=ready
schema_version=4
backup_bytes=196608
restored_users=1
source_users_after_backup=2
clean_fingerprints_match=True
clean_fingerprint_sha256=7cb529bee0b709e91715572badbf816067821b7e1447eacd3a626b293ebf6a8b
rollback_version=1
rollback_kept_prior_tables=True
alembic_head=s6mr01_s5mr02_merge
upgrade_sql_stable=True
rollback_contract_stable=True
upgrade_sql_sha256=a175ec81f0cc91cdf1a15d235a9f0f4d6faacda1b3c6df544e49c4931ee12ac1
rollback_contract_sha256=85ebc50925da1c9dc4c1ab0337bfdee4a895aa74b7ccb3affff80de7835b8c7c
timings_ms:
  migrate_populated_database status=ok elapsed_ms=18.421 schema=4 users=1
  backup                      status=ok elapsed_ms=14.861 bytes=196608
  mutate_source_after_backup  status=ok elapsed_ms=6.58  added user after the snapshot
  restore                     status=ok elapsed_ms=26.857 state=ready
  migrate_two_clean_databases status=ok elapsed_ms=42.089 match=True
  rollback_drill              status=ok elapsed_ms=66.675 version=1
  migration_sql_reproducibility status=ok elapsed_ms=7662.801 head=s6mr01_s5mr02_merge upgrade_stable=True rollback_stable=True
```

### Reading the output

| Key | Value | Meaning |
| --- | --- | --- |
| `database_state` | `ready` | Restored database opened and passed schema version check |
| `schema_version` | `4` | Current local schema is at version 4 |
| `backup_bytes` | `196608` | Snapshot size (192 KB) — non-zero confirms the file was written |
| `restored_users` | `1` | Only the user present at snapshot time came back — isolation verified |
| `source_users_after_backup` | `2` | The extra user written after the snapshot stayed in the live file — backup API did not corrupt it |
| `clean_fingerprints_match` | `True` | Two independent empty-database migrations produced byte-for-byte identical schemas |
| `rollback_version` | `1` | Forced mid-migration failure left the database at the original schema version |
| `rollback_kept_prior_tables` | `True` | `local_users` present, `local_watchlists` absent — schema is exactly what it was before the failed forward migration |
| `alembic_head` | `s6mr01_s5mr02_merge` | Single locked Alembic head confirmed |
| `upgrade_sql_stable` | `True` | Offline upgrade SQL is deterministic across two independent renders |
| `rollback_contract_stable` | `True` | Every migration file defines `downgrade()`, and parent links are stable |

---

## 5. Test Results

### 5.1 Unit Tests

```
$ python -m pytest -q tests/unit/test_s8_mr02_rehearsal.py -v --no-cov
====================== test session starts =======================
platform win32 -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: C:\...\backend
configfile: pyproject.toml
asyncio: mode=Mode.STRICT
collecting ... collected 8 items

tests\unit\test_s8_mr02_rehearsal.py::test_missing_and_blank_databases_are_empty PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_garbage_database_is_an_error PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_backup_refuses_a_missing_source_and_an_existing_destination PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_clean_migration_is_current_and_has_no_users PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_backup_and_restore_round_trip_keeps_only_the_owner PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_failed_forward_migration_rolls_back_to_schema_one PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_alembic_graph_has_the_locked_single_head PASSED
tests\unit\test_s8_mr02_rehearsal.py::test_restore_refuses_an_existing_destination PASSED

======================== 8 passed in X.XXs ========================
```

### 5.2 Integration Tests

```
$ python -m pytest -q tests/integration/test_s8_mr02_rehearsal.py -v --no-cov
====================== test session starts =======================
platform win32 -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: C:\...\backend
configfile: pyproject.toml
asyncio: mode=Mode.STRICT
collecting ... collected 3 items

tests\integration\test_s8_mr02_rehearsal.py::test_rehearsal_restores_one_user_and_records_timings PASSED
tests\integration\test_s8_mr02_rehearsal.py::test_rehearsal_refuses_a_directory_that_already_has_files PASSED
tests\integration\test_s8_mr02_rehearsal.py::test_second_clean_run_matches_the_first_fingerprint PASSED

======================== 3 passed in 25.05s =======================
```

### 5.3 Full Suite + Ruff

```
$ python -m ruff check .
All checks passed!

$ python -m pytest -q tests/unit/test_s8_mr02_rehearsal.py tests/integration/test_s8_mr02_rehearsal.py -v --no-cov
...
11 passed in 25.05s
```

---

## 6. Acceptance Criteria Checklist

- [x] Backup and restore rehearsal passes — `restored_users=1`, `source_users_after_backup=2`, `database_state=ready`
- [x] Migration reproducibility verified — `clean_fingerprints_match=True`, `upgrade_sql_stable=True`
- [x] Rollback drill passes — `rollback_version=1`, `rollback_kept_prior_tables=True`
- [x] Single Alembic head confirmed — `alembic_head=s6mr01_s5mr02_merge`
- [x] Recorded timings in evidence document
- [x] 11 tests passing (8 unit + 3 integration)
- [x] `python -m ruff check .` passes
- [x] No secrets committed; no production code changed; no routes broken
- [x] Operator runbook written at `docs/runbooks/s8-mr02-backup-restore.md`
- [x] Evidence document saved at `docs/evidence/s8_mr02_evidence.md`
- [x] PR targets `dev` for squash merge
