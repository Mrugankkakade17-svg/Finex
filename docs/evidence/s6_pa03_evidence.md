# S6-PA03 Spending Anomaly Detection Evidence

## Implementation

- Added `backend/app/services/anomaly_service.py` with deterministic category-level monthly spend analysis.
- Uses the modified z-score `0.6745 × (observed − median) / MAD` against up to the previous six calendar months; months without spend count as zero once transaction history establishes that period. Users with fewer than three baseline months are not flagged.
- Credits and zero-value transactions are excluded. A zero-MAD baseline flags a differing value while returning a `null` score because the score is mathematically undefined.
- The user-scoped entry point calls the existing spending repository with the supplied user ID; no persistence schema or route changed.
- Added numerical fixtures and a SQLite integration test proving owner-scoped results.

## Verification

- `cd backend && python -m ruff check .` — passed.
- `cd backend && python -m pytest -q --no-cov tests/unit/test_anomaly_service.py tests/integration/test_s6_pa03_anomaly_service.py` — **13 passed**.
- Full backend `python -m pytest -q` — still running; two failures have appeared in unrelated existing tests so far. Final summary pending.
