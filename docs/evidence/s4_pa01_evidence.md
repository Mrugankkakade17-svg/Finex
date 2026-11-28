# S4-PA01: Simulation routes and saved runs

## Delivered

- Added authenticated `POST /api/v1/simulations` to validate a request, run the S4-MI01 seeded
  Monte Carlo engine, and persist the complete result for the current principal.
- Added owner-scoped `GET /api/v1/simulations`, `GET /api/v1/simulations/{run_id}`, and
  `DELETE /api/v1/simulations/{run_id}` endpoints. History responses contain compact summaries;
  detail responses return the full saved result.
- Added SQLite persistence for local development and tests, plus a reversible Alembic migration
  for PostgreSQL `finex.simulation_runs` storage.
- The saved row is keyed by `(user_id, run_id)`, references the owning PostgreSQL user with cascade
  deletion, and stores the request configuration and full result as JSON.
- Added API tests for authentication, OpenAPI contract shape, reproducible seeded results,
  persistence across repository instances, and cross-user access isolation; added a PostgreSQL
  owner-isolation test.

## Verification

- `python -m pytest tests/integration/test_s4_pa01_simulations_api.py tests/db/test_s4_pa01_simulation_runs.py -q -o addopts=''` — 5 passed, 1 skipped. The PostgreSQL isolation test skipped because no database URL is configured locally.
- `python -m ruff check .` — passed.
- `python -m ruff format --check .` — passed.
- `python -m mypy app` — passed with no issues in 200 source files.
- `python -m alembic heads` — reports one head: `s4pa01_simulation_runs`.
- Offline Alembic upgrade and downgrade SQL generation for `s3li02_goal_contributions` ↔ `s4pa01_simulation_runs` — passed.
- The full backend pytest suite was started, then stopped at approximately 2% because the local run was taking too long. No full-suite pass is claimed; PR CI must complete the full suite and PostgreSQL tests.
- `git diff --check` — passed.

## Data and safety boundaries

- Every read and delete query includes the authenticated `user_id`; identifiers supplied by clients
  never select another user's run.
- Invalid configurations and workload-limit violations are rejected before simulation allocation
  or persistence.
- No broker, external market-data request, or global random state is used. The engine seed and
  complete result are saved to support repeatability and later retrieval.
