# S8-MR02 Backup, restore, and rollback rehearsal

This runbook is the operator check for three things:

1. A SQLite snapshot taken with the backup API can be restored, and it does not include rows written after the snapshot.
2. Two empty databases migrate to the same schema.
3. A migration that fails halfway leaves the previous schema in place.

The rehearsal creates temporary files only. It does not open a developer's saved database, and it does not change Git branches or application routes.

## Run it

From the `backend` directory, with the project virtual environment active:

```powershell
python -m app.ops.s8_mr02_rehearsal
```

The command prints timings and checksums. It does not print user ids or database URLs. A zero exit code means every step passed.

## What good looks like

- `database_state=ready`
- `schema_version=4`
- `restored_users=1` and `source_users_after_backup=2` (the extra user was written after the snapshot and must not come back)
- `clean_fingerprints_match=True`
- `rollback_version=1` and `rollback_kept_prior_tables=True`
- `upgrade_sql_stable=True` and `rollback_contract_stable=True`
- one Alembic head: `s6mr01_s5mr02_merge`

## If it fails

- **empty**: the file is missing, zero bytes, or has no schema yet. Pick a new temporary path. Do not delete a saved developer database.
- **loading**: the drill is still running. Wait for `ready` or `error`.
- **error**: the destination already exists, the file is not a database, or a migration did not roll back. Leave the saved database untouched and rerun the drill in a new empty folder.

Postgres upgrade and downgrade against a real server stays in the backend quality workflow. This rehearsal renders the empty-database upgrade script twice and checks that both copies match. The current head joins two branches, and Alembic's offline downgrade of that merge can pick either parent, so that generated text is not used as the checksum. The rollback contract instead checks that every migration file defines a downgrade function and that the parent links of the graph stay the same.
