# S4-LI02 Evidence — Retirement routes and persistence

**GitHub issue:** [#66](https://github.com/Mrugankkakade17-svg/Finex/issues/66)

**Feature branch:** `feature/s4-li02`

**Pull request base:** `dev`

## Delivered

- Added authenticated retirement plan endpoints under `/api/v1/retirement/plans` to calculate and save a plan, list saved plans, retrieve a plan, and delete a plan.
- Added typed request and response schemas and a deterministic projection service. The response states its constant-return, constant-inflation, and initial-withdrawal-rate assumptions.
- Added SQLite persistence for local runs and a PostgreSQL repository path for deployed runs. Every read, write, and delete is scoped by the authenticated principal's `user_id`.
- Added a reversible PostgreSQL migration creating `finex.retirement_plans` with a composite owner/plan key, cascading user foreign key, and owner/date index.
- Updated the Alembic head integrity test to expect the new S4-LI02 migration revision.
- Registered the router in the FastAPI application and added unit and API integration coverage for validation, persistence, response envelopes, and cross-user isolation.

## Verification

Focused retirement tests:

```text
python -m pytest -q -o addopts='' tests/test_alembic_heads.py tests/unit/test_retirement_service.py tests/integration/test_retirement_api.py
10 passed, 1 warning in 4.38s
```

The warning is a Starlette deprecation notice from the installed `httpx` test client.

Repository Ruff check:

```text
python -m ruff check .
All checks passed!
```

The migration graph and offline PostgreSQL SQL were checked:

```text
python -m alembic heads
s4li02_retirement_plans (head)

python -m alembic upgrade head --sql
Generated PostgreSQL SQL through s4li02_retirement_plans, including CREATE TABLE and CREATE INDEX.

python -m alembic downgrade s4li02_retirement_plans:s3li02_goal_contributions --sql
Generated downgrade SQL with DROP INDEX, DROP TABLE, and Alembic version reset to s3li02_goal_contributions.
```

The full backend test command was attempted, but collection is blocked in this local Python environment by missing repository requirements: `databricks-sql-connector` (imported by existing market routes) and `numpy` (imported by existing S4-MI01 tests). Pytest reported 58 collection errors for those missing dependencies before running the full suite. No PostgreSQL service was available, so the schema migration was validated in offline SQL mode rather than against a live database.

## Ownership and compatibility

All new paths are authenticated through the existing principal dependency and use the existing FinEx success envelope (`data` and `meta`), with `CACHED` status for stored estimates. Existing router behavior is unchanged. An owner cannot read or delete another user's plan; foreign-owned and missing plan IDs return 404.

The parent issue S4-LI01 (#65) is still open on `dev`. This PR includes the service contract required to make the retirement routes executable while that upstream calculator implementation is absent from the selected base branch. The projection in this PR is an educational constant-rate estimate; it does not model variable glidepath allocations, dated scheme parameters, tax, fees, or market volatility.
