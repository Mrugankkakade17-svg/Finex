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
python -m ruff format --check .
python -m pytest -q --no-cov tests/unit/test_s7_pa01_alert_service.py
```

Results on the authoring host:

- `ruff check .` — passed.
- `ruff format --check .` — passed.
- `mypy app/jobs/evaluate_alerts.py app/services/alert_service.py app/schemas/sprint6_ai_alerts.py app/repositories/alert_repository.py` — passed.
- Focused evaluator tests — 26 passed.
- Full `pytest -q` — 3,615 passed, 35 skipped, 2 xfailed, 2 xpassed, and 45 failed. The failures were in existing local S2/S3 schema, acceptance-launcher, and evidence-validation tests; no S7-PA01 tests failed. The failures are preserved in the local test output and should be checked in CI.

## PR #202 Review Feedback Addressed

1. **Percentage Change Comparison**:
   - `quote.change_pct` in market data providers is already expressed in percentage points (e.g. `0.75` for `0.75%`). Removed `* 100` multiplication so rules with `PCT_CHANGE` directly compare against percentage points. Added focused unit test verifying that `0.75` triggers a threshold of `0.5%` but correctly does not trigger `50.0%`.
2. **Cooldown Enforcement & Idempotency**:
   - Added `get_last_event_time` to `DatabaseAlertEventWriter` (for PostgreSQL `finex.alert_events` and SQLite `alert_events`) leveraging the `(user_id, rule_id, created_at)` index.
   - Enforced `cooldown_minutes` in `AlertService`: within the cooldown period from the prior event time, new events are suppressed even if fluctuating prices or recurring ticks re-evaluate the condition.
   - Deduplication key now incorporates the prior event's timestamp (or `"initial"`). Once the cooldown expires, stable/binary conditions (like `GOAL_OFF_TRACK`) are able to generate a fresh alert event with a new dedupe key, avoiding permanent suppression while maintaining idempotency for concurrent worker ticks.
   - Condition keys for price, drift, and streak sources no longer embed fluctuating observed values (`value:.8f`), preventing spurious duplicate events on tick price jitters.
3. **Execution Context Documentation**:
   - Documented in `evaluate_alerts.py` module and `run_alert_evaluation` docstrings that the evaluator job is intended for pure synchronous CLI / scheduled-job execution, bridging async services via `asyncio.run()`, and raises a `RuntimeError` if invoked from within an active asyncio event loop.
4. **Drift Adapter & Schema Threshold Units**:
   - Documented on `AlertRuleCreate` and `AlertRule` schemas that `threshold_value` for `CONCENTRATION_LIMIT` (drift) and `PCT_CHANGE` is specified in percentage points (e.g. `5.0` for 5%).
   - Added explanatory comments in the drift adapter confirming that fractional `max_drift` is converted by `* 100` to percentage points.
