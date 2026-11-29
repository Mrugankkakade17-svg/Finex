# S4-LI04 evidence: What-if and life-event simulation

## Implementation

- Added authenticated `POST /api/v1/twin/what-if` for caller-provided financial assumptions and future one-time cash events.
- Runs baseline and event-adjusted projections through the seeded S4-MI01 Monte Carlo engine.
- Returns reproducible results explicitly marked `SIMULATED` in both the result and standard response metadata.
- Documents the present-value approximation for event timing. Scenarios are not stored and do not mutate account data.
- Bounds event count and simulation workload; validates event timing, finite inputs, seed, and positive scenario starting value.
- No database schema or migration changes are needed.

## Verification

Run from `backend/`:

- `python -m ruff check app/routers/twin.py app/services/twin_service.py app/schemas/envelope.py tests/unit/test_twin_service.py tests/contract/test_twin_api.py` — passed.
- `python -m ruff format --check app/routers/twin.py app/services/twin_service.py app/schemas/envelope.py tests/unit/test_twin_service.py tests/contract/test_twin_api.py` — passed.
- `python -m mypy app` — passed (196 source files).
- `python -m pytest tests/unit/test_twin_service.py tests/contract/test_twin_api.py -q --no-cov` — 12 passed.
- `python -m pytest -q` — started but interrupted at about 2% after slow local progress; no full-suite pass is claimed. Run the full suite in CI.

There is no PostgreSQL-only integration test for this change because it introduces no persistence.
