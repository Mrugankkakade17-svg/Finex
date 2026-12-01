# S6-PA02 Fraud Routes and Feedback

## Implementation
- Added authenticated \`POST /api/v1/fraud/analyze\`; it runs S6-MI02 analysis and persists only the redacted message with risk and classifier metadata to \`finex.fraud_checks\`.
- Added authenticated feedback create/list/get routes backed by \`finex.fraud_feedback\`.
- Feedback notes are redacted before persistence. Feedback writes are accepted only when the referenced check belongs to the caller; database composite ownership keys enforce the same boundary.
- Registered the router in \`app/main.py\`. Responses use the standard FinEx success envelope.

## Verification
- Focused fraud-route tests cover unauthenticated access, analyzer failures, invalid inputs, and repository failure handling.
- GitHub Actions ran against commit `e7acadb80673206ae6e4bfb6907639a8db6d77e9`, which contains all code and test changes.

```text
Focused fraud-route tests (local):
15 passed, 1 warning in 1.32s
Ruff check: All checks passed!
Ruff format: 3 files already formatted

Backend Quality Gates, run 774:
Ruff lint: passed
Ruff format check: passed
Mypy type check: passed
PostgreSQL migration round-trip: passed
Pytest: 3685 passed, 29 deselected, 2 xfailed, 2 xpassed, 2870 warnings in 396.75s
Mypy: passed on Linux and Windows (229 source files)
AI evaluation harness: passed

Backend Postgres Tests, run 731:
PostgreSQL tests: 29 passed, 3689 deselected, 15 warnings in 16.61s
Full pytest suite: 3714 passed, 2 xfailed, 2 xpassed, 2876 warnings in 288.91s
```

## API
- \`POST /api/v1/fraud/analyze\`
- \`POST /api/v1/fraud/feedback\`
- \`GET /api/v1/fraud/feedback?limit=50\`
- \`GET /api/v1/fraud/feedback/{feedback_id}\`

All routes require an authenticated principal.