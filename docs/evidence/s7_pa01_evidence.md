# S7-PA01 Alert Rule Evaluator Evidence

## Implementation

- Added a rule evaluation service with finite numeric comparisons for GT, GTE,
  LT, LTE, and EQ, plus service adapters for price, drift, goal, and streak facts.
- Added deterministic event IDs and SHA-256 dedupe keys. Persistence uses the
  `finex.alert_events` unique `(user_id, dedupe_key)` constraint with
  `ON CONFLICT DO NOTHING`; an identical matching condition therefore creates
  at most one event per user.
- Added `python -m app.jobs.evaluate_alerts`, which evaluates configured users
  independently and writes events without joining or querying feature tables.
- Price, portfolio/suitability drift, and goal facts are obtained through their
  existing service APIs. A streak adapter is optional because the current
  repository has no streak domain service; a STREAK rule fails clearly until
  that service is provided.

## Configuration

Set `ALERT_EVALUATOR_USER_IDS` to comma-separated user IDs. PostgreSQL mode
requires the S7-MR01 migration to be applied. SQLite developer mode stores the
same event fields in a local `alert_events` table.

## Verification

Run from `backend/`:

```text
python -m ruff check .
python -m pytest -q --no-cov tests/unit/test_s7_pa01_alert_service.py
```

Results on the authoring host:

- `ruff check .` — passed.
- `mypy app/jobs/evaluate_alerts.py app/services/alert_service.py app/repositories/alert_repository.py` — passed.
- Focused evaluator tests — 20 passed.
- Full `pytest -q` — 3,609 passed, 35 skipped, 2 xfailed, 2 xpassed, and 45 failed. The failures were in existing local S2/S3 schema, acceptance-launcher, and evidence-validation tests; no S7-PA01 tests failed. The failures are preserved in the local test output and should be checked in CI.
