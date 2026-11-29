# S6-PA02 Fraud Routes and Feedback

## Implementation
- Added authenticated \`POST /api/v1/fraud/analyze\`; it runs S6-MI02 analysis and persists only the redacted message with risk and classifier metadata to \`finex.fraud_checks\`.
- Added authenticated feedback create/list/get routes backed by \`finex.fraud_feedback\`.
- Feedback notes are redacted before persistence. Feedback writes are accepted only when the referenced check belongs to the caller; database composite ownership keys enforce the same boundary.
- Registered the router in \`app/main.py\`. Responses use the standard FinEx success envelope.

## Verification
- Unit tests cover analysis response shape, redacted-only check persistence, redacted feedback notes, and cross-user isolation.
- PostgreSQL integration test verifies the composite owner constraint in \`finex.fraud_feedback\`.
- CI verification: run the quality and PostgreSQL workflows for the PR head; add final run results here after completion.

## API
- \`POST /api/v1/fraud/analyze\`
- \`POST /api/v1/fraud/feedback\`
- \`GET /api/v1/fraud/feedback?limit=50\`
- \`GET /api/v1/fraud/feedback/{feedback_id}\`

All routes require an authenticated principal.