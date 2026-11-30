# S6-PA02 Fraud Routes and Feedback

## Implementation
- Added authenticated \`POST /api/v1/fraud/analyze\`; it runs S6-MI02 analysis and persists only the redacted message with risk and classifier metadata to \`finex.fraud_checks\`.
- Added authenticated feedback create/list/get routes backed by \`finex.fraud_feedback\`.
- Feedback notes are redacted before persistence. Feedback writes are accepted only when the referenced check belongs to the caller; database composite ownership keys enforce the same boundary.
- Registered the router in \`app/main.py\`. Responses use the standard FinEx success envelope.

## Verification
- Focused fraud-route tests pass locally, including unauthenticated access, analyzer failure handling, invalid inputs, and persistence error mapping.
- PostgreSQL integration and full-suite CI are running on the updated branch; final CI results will be added after completion.

```text
$ python -m pytest tests/unit/test_fraud_routes.py --no-cov -q
15 passed, 1 warning in 1.32s

$ python -m ruff check app/routers/fraud.py app/schemas/scam.py tests/unit/test_fraud_routes.py
All checks passed!

$ python -m ruff format --check app/routers/fraud.py app/schemas/scam.py tests/unit/test_fraud_routes.py
3 files already formatted
```

## API
- \`POST /api/v1/fraud/analyze\`
- \`POST /api/v1/fraud/feedback\`
- \`GET /api/v1/fraud/feedback?limit=50\`
- \`GET /api/v1/fraud/feedback/{feedback_id}\`

All routes require an authenticated principal.