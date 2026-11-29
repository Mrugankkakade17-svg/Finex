# S6-MR01 Migration Evidence

## Changes

- Added reversible Alembic migration `backend/alembic/versions/fx_012_s6_mr01_news_sentiment_fraud.py` (`revision = "s6mr01_fx012"`, `down_revision = "s4li02_retirement_plans"`).
  - Note: The issue title references `fx_009`, which is already occupied by `fx_009_s2_pa06_watchlists.py` (and `fx_010`/`fx_011` by `S5-MR01`). This migration uses the next free `fx_` sequence (`fx_012`) and extends the single Alembic head.
- Created four operational tables in the `finex` schema:
  - `finex.news_articles`: User-independent RSS news storage with `url_hash` uniqueness (`uq_news_articles_url_hash`), `source`, `ticker`, `published_at`, and indexes for time/ticker queries (`S6-MR02` / `S6-PA01`).
  - `finex.sentiment_scores`: Pre-computed informational sentiment scores linked via `fk_sentiment_scores_article_id` (`ON DELETE CASCADE`), `model_version`, idempotency key `uq_sentiment_scores_article_model`, label/confidence check constraints, and ticker/scored_at index (`S6-MI01` / `S6-PA01`).
  - `finex.fraud_checks`: User-scoped scam/fraud check history with composite PK `(user_id, check_id)`, `fk_fraud_checks_user_id_users` (`ON DELETE CASCADE`), and `redacted_text` storage (no raw PII/text column) (`S6-PA02`).
  - `finex.fraud_feedback`: User-scoped false-positive feedback linked via composite FK `(user_id, check_id)` to `finex.fraud_checks` (`ON DELETE CASCADE`) to prevent cross-user attachment (`S6-PA02`).
- Updated `backend/tests/test_alembic_heads.py` to expect the new single head `s6mr01_fx012`.
- Added unit and contract tests in `backend/tests/unit/test_s6_mr01_migrations.py` covering revision lineage, table/constraint/isolation contracts, reverse-dependency downgrade order, and Alembic offline SQL `upgrade`/`downgrade` round-trip.

## Verification

Commands were run from `backend/` on branch `feature/s6-mr01`:

| Command | Result |
| --- | --- |
| `python -m ruff check .` | Passed: `All checks passed!` |
| `python -m pytest -q --no-cov tests/test_alembic_heads.py tests/unit/test_s6_mr01_migrations.py tests/unit/test_s5_mr01_migrations.py` | Passed: `9 passed in 5.46s` |
| `python -m alembic -c alembic.ini heads` | Passed: `s6mr01_fx012 (head)` |

`DATABASE_URL` was not configured in this local environment, so a live PostgreSQL `upgrade -> downgrade -> upgrade` round-trip was verified via Alembic offline SQL generation in `test_alembic_offline_sql_upgrade_and_downgrade_roundtrip`.
