# S7-PA02 Alert Persistence and Preferences Evidence

## Delivered

- Added owner-scoped `PATCH /api/v1/alerts/rules/{rule_id}`. Updates are partial, preserve
  unspecified fields, reject empty/null patches, and return 404 when the rule is not owned by the
  authenticated principal.
- Added persisted `GET` and `PATCH /api/v1/alerts/preferences` for in-app, push, and email channel
  preferences. Defaults are in-app enabled and push/email disabled.
- Added `GET /api/v1/alerts/events` with a bounded result limit (1–100), optional `rule_id`
  filtering, newest-first ordering, and principal-scoped results.
- Connected the S7-PA01 evaluator writer to the alert repository. Event deduplication and event
  persistence remain atomic; when in-app notifications are enabled, a matching notification is
  persisted in the same transaction. Disabling in-app notifications still preserves the event.
- Added reversible PostgreSQL migration `s7pa02_fx014` for per-user delivery preferences. SQLite
  creates the matching preference/event tables through the existing repository bootstrap.

## Verification

From `backend`:

```text
python -m pytest tests/unit/test_s7_pa02_alerts.py --no-cov -vv
6 S7-PA02 tests passed

python -m pytest tests/unit/test_s7_pa01_alert_service.py --no-cov -vv -x
26 S7-PA01 evaluator regression tests passed

python -m pytest tests/test_s1_pa01_persistence.py --no-cov -vv -x
3 existing persistence and route isolation tests passed

python -m ruff check --no-cache .
All checks passed!

python -m ruff format --check --no-cache .
488 files already formatted

python -m alembic heads
s7pa02_mi01_merge (head)

python -m alembic upgrade head --sql
Offline PostgreSQL migration SQL rendered through s7pa02_mi01_merge
```

After merging current `dev`, the focused alert, evaluator, persistence, Alembic-head,
and S8 rehearsal regression tests were rerun together:

```text
python -m pytest -q --no-cov tests/unit/test_s7_pa02_alerts.py tests/unit/test_s7_pa01_alert_service.py tests/test_s1_pa01_persistence.py tests/test_alembic_heads.py tests/unit/test_s8_mr02_rehearsal.py tests/integration/test_s8_mr02_rehearsal.py
50 passed
```

The PostgreSQL upgrade/downgrade round trip is also exercised by the repository's backend CI
workflow after this branch is pushed.
