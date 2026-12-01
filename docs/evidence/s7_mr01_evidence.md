# S7-MR01 Migration Evidence

## Scope

Adds the reversible `finex.alert_events` table for the S7 alert evaluator. Each event is owned by a user and an alert rule, records one of the supported evaluator sources (`price`, `drift`, `goal`, or `streak`), and carries a JSONB payload plus a creation timestamp. A unique `(user_id, dedupe_key)` constraint makes repeat delivery of the same condition idempotent per user. The composite rule foreign key prevents attaching an event to another user's rule.

The task calls this `fx_011`, but that revision identifier is already used by the S5-MR01 full-text search migration; S6-MR01 also consumes `fx_012`. This implementation therefore uses `s7mr01_fx013` after the current merged S6 head and preserves the existing migration history.

## Verification

Run from `backend/`:

```text
python -m ruff check .
python -m pytest -q
```

Unit/contract coverage checks the revision parent, user-scoped uniqueness, rule ownership, supported event types, nonblank dedupe keys, lookup indexes, offline upgrade SQL, and reverse-order downgrade SQL. The PostgreSQL contract test verifies that same-user duplicate keys and cross-user rule references are rejected, while another user may use the same dedupe key. It runs when `DATABASE_URL` points to a database upgraded to the current Alembic head; otherwise the existing `postgres_db` fixture skips it.

### Results

- `python -m ruff check .` — passed.
- `python -m pytest -q --no-cov tests/unit/test_s7_mr01_migrations.py tests/test_alembic_heads.py` — 5 passed.
- `python -m pytest -q` — did not complete. The verbose rerun collected 3,577 tests and stalled at the pre-existing `tests/contract/test_auth_contract.py::TestSuccessEnvelope::test_google_callback_success_shape` before reaching the migration tests; it was interrupted. PostgreSQL integration tests require `DATABASE_URL` and are skipped when it is unset.

