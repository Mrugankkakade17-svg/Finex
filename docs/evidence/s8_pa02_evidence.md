# S8-PA02 evidence

## Scope

This evidence record covers documentation for provider limits, data freshness,
known limitations, disclaimers, and operator runbooks for Sprint 8 task
`S8-PA02`.

## Deliverables

- `docs/market-data/provider-limits-and-freshness.md`
- `docs/runbooks/provider-and-data-freshness.md`
- `Sprint_Deliverables/Sprint-8_Final_Release_Handover/S8-PA02_Provider_Limits_Freshness_Runbooks/README.md`
- Sprint 8 index link in
  `Sprint_Deliverables/Sprint-8_Final_Release_Handover/README.md`

## Implementation review

Reviewed source and configuration surfaces:

- `backend/app/adapters/market_data_adapter.py`
- `backend/app/adapters/yfinance_adapter.py`
- `backend/app/services/market_service.py`
- `backend/app/ports/market_data_port.py`
- `backend/app/adapters/llm/__init__.py`
- `backend/app/adapters/llm/composite_provider.py`
- `backend/app/config/settings.py`
- `backend/.env.example`
- `docs/market-data/providers.md`
- `docs/runbooks/s8-mr02-backup-restore.md`

## Acceptance mapping

| Criterion | Evidence |
| --- | --- |
| Provider limits documented | Provider and limit table names upstream and repository-level limits. |
| Data freshness documented | Timestamp, stale flag, cache TTL, stale TTL, and source limitations are explicit. |
| Known limitations documented | Fixture-only market behavior, canonical contract gaps, and process-local limits are listed. |
| Disclaimers documented | Educational use, no financial advice, no brokerage, and no implied license are explicit. |
| Operator runbooks documented | LLM, market, quota, API-limit, escalation, and recovery procedures are included. |
| Application contracts unchanged | Documentation-only task; no route or migration changes. |

## Quality commands

Repository-standard command:

```powershell
cd backend
python -m ruff check .
python -m pytest -q
```

Execution recorded on 2026-12-02:

- `python -m ruff check .`: passed, `All checks passed!`.
- `python -m pytest -q`: completed with
  `48 failed, 4051 passed, 38 skipped, 2 xfailed, 2 xpassed`.
- The run completed in `1959.92s`.

Representative failures were unrelated to documentation and included Windows
PowerShell execution policy blocking repository launcher scripts, a local-store
unavailability result, and migration-head assertions (`s7mi01_fx014` versus
the test expectation `s7mr01_fx013`). No source or route files were changed for
this task, so these failures require separate branch/environment investigation
and are not silently treated as passing.
