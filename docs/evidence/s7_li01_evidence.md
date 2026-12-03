# S7-LI01 Cross-Feature Contract Evidence

## Scope

`backend/tests/integration/test_cross_feature_contracts.py` exercises the market,
portfolio, goals, and alerts contracts in one authenticated journey. It checks the market
instrument response shape, uses that symbol in a portfolio holding, verifies deterministic
portfolio valuation and goal persistence, and evaluates price, portfolio drift, and goal alert
rules through the S7-PA01 evaluator. The test also verifies cross-user isolation and evaluator
replay idempotency.

When `APP_DATABASE_URL` or `DATABASE_URL` is configured, repositories use the migrated
PostgreSQL schema. Without a PostgreSQL URL, local runs use temporary SQLite storage.

## Verification

From `backend`:

```text
python -m pytest tests/integration/test_cross_feature_contracts.py -q --no-cov
1 passed

python -m ruff check --no-cache tests/integration/test_cross_feature_contracts.py
All checks passed!

python -m ruff format --check --no-cache tests/integration/test_cross_feature_contracts.py
1 file already formatted
```

The local run used temporary SQLite storage because no PostgreSQL test URL was configured.
Backend CI configures PostgreSQL and runs this same integration test after applying migrations.
