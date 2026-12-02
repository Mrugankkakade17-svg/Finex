# S6-NI02 — Scam-Check Page & Spending Anomaly Insights Evidence

## 1. Task Identification
- **Task ID:** `S6-NI02`
- **Issue:** `#93` (`[Sprint 6] [S6-NI02] Scam-check page; anomalies on Spending`)
- **Owner:** Nilisha (`@NilishaBhole`) — Authorized implementation by `@mitali2701`
- **Secondary Reviewer:** Mitali (`@mitali2701`)
- **Branch:** `feature/s6-ni02` (branched from `origin/dev` SHA `08bee6ef2954e85a02ed6ebd5511397cd69349de`)
- **Target Branch:** `dev`
- **Dependencies:**
  - `S6-PA02` (`#89`, merged via PR `#193`) — `backend/app/routers/fraud.py` (`POST /api/v1/fraud/analyze`, `POST /api/v1/fraud/feedback`, `GET /api/v1/fraud/feedback`, `GET /api/v1/fraud/feedback/{feedback_id}`)
  - `S6-PA03` (`#90`, merged via PR `#185`) — `backend/app/services/anomaly_service.py` (`detect_spending_anomalies`, `get_spending_anomalies`)

---

## 2. Implemented & Modified Files

### Created
- `frontend-react/src/pages/ScamCheckPage.tsx` — Authenticated scam & fraud message analysis and false-positive feedback page (`createScamCheckApi`, `ScamCheckPage`, `validateScamMessageInput`, `CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER`).
- `frontend-react/src/pages/ScamCheckPage.test.tsx` — Unit and API contract tests covering validation, loading/empty/success/error states, PII redaction display, false-positive feedback submission, 401/503/malformed response handling, Bearer auth headers, and cross-session isolation.
- `frontend-react/src/App.scamCheck.test.tsx` — Guarded `/scam-check` routing integration tests covering unauthenticated redirect to `/login`, incomplete onboarding redirect to `/onboarding`, and onboarded sidebar navigation.
- `docs/evidence/s6_ni02_evidence.md` — Verification and contract evidence document.

### Modified
- `frontend-react/src/pages/SpendingPage.tsx` — Preserved existing CSV import, masked transaction list, chart/table views, and category editing; added `detectSpendingAnomalies` (exact S6-PA03 modified z-score parity) and **Monthly Spending Anomaly Insights** UI section (`spending-anomalies-section`).
- `frontend-react/src/pages/SpendingPage.test.tsx` — Preserved all existing SpendingPage tests and added S6-PA03 parity and anomaly UI state tests.
- `frontend-react/src/App.tsx` — Registered guarded `<Route path="/scam-check">` inside `LocalApplicationGuard`.
- `frontend-react/src/components/LocalApplicationShell.tsx` — Added `Scam Check` sidebar link (`/scam-check`).
- `frontend-react/src/components/AppShell.tsx` — Added `Scam Check` navigation link (`/scam-check`).

---

## 3. Verified Contracts, Security & UX Compliance

### Fraud Check (`S6-PA02`)
- **API Endpoints Consumed (`finexApiClient` + Bearer Token):**
  - `POST /api/v1/fraud/analyze` (`{ message, channel }` validated `1..5000` chars client-side & server-side)
  - `POST /api/v1/fraud/feedback` (`{ analysis_id, feedback_category, user_comments }` across `FALSE_ALARM`, `BENIGN_COMMUNICATION`, `LEGITIMATE_TRANSACTION`, `OTHER`)
  - `GET /api/v1/fraud/feedback?limit=50`
- **Limitations Text:** Displays canonical `LIMITATIONS_DISCLAIMER` (`CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER`) continuously on `/scam-check` and renders server-returned `result.disclaimer` after analysis.
- **Privacy & User Isolation:** All requests send `Authorization: Bearer <token>` without storing tokens in `localStorage`; raw PII/OTPs/phones are redacted server-side and displayed solely from `redaction.redacted_text`; component state resets when active API/session context reloads or changes.

### Spending Anomaly Insights (`S6-PA03`)
- `S6-PA03` (`backend/app/services/anomaly_service.py`) exposes deterministic modified z-score detection (`0.6745 × (observed − median) / MAD`, 6-month lookback, minimum `3` baseline months, threshold `|z| > 3.5`, refunds/zeros excluded, `robust_z_score = null` when `MAD = 0`) with no new HTTP route added to frozen `backend/app/routers/spending.py`.
- `SpendingPage.tsx` consumes authenticated, owner-scoped transactions from `GET /api/v1/spending/transactions`, applies exact cent-level parity `detectSpendingAnomalies()`, renders insufficient-baseline (`<3` months), zero-anomaly normal state, and flagged anomaly alerts honestly without fabricating baselines or scores, and includes an explicit informational disclaimer.

---

## 4. Verification Results (Observed Outputs)

### 4.1 Focused S6-NI02 React Test Suites
Command (from `frontend-react/`):
```powershell
$env:CI="true"; npx react-scripts test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}" --testPathPattern="ScamCheckPage|SpendingPage|scamCheck" --verbose
```
Observed output:
```text
Test Suites: 3 passed, 3 total
Tests:       20 passed, 20 total
Snapshots:   0 total
Time:        22.247 s
EXIT_FOCUSED_ONLY=0
```
- `src/pages/ScamCheckPage.test.tsx`: `8 passed`
- `src/pages/SpendingPage.test.tsx`: `9 passed`
- `src/App.scamCheck.test.tsx`: `3 passed`

### 4.2 Full Frontend Test Suite
Command (from `frontend-react/`):
```powershell
$env:CI="true"; npx react-scripts test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}"
```
Observed output *(note: `--testMatch` avoids a Windows path-escaping mismatch in `react-scripts` when the linked worktree path contains `.gemini`; CI runs `npm test -- --watchAll=false` directly)*:
```text
Test Suites: 49 passed, 49 total
Tests:       946 passed, 946 total
Snapshots:   0 total
Time:        89.371 s
Ran all test suites.
```

### 4.3 TypeScript Check & Production Build
- `npx tsc --noEmit` (from `frontend-react/`): passed (`exit 0`).
- `npm run build` (from `frontend-react/`): `Compiled successfully.` (`281.3 kB` JS, `7.19 kB` CSS, `exit 0`).

### 4.4 Backend Dependency Contract Tests
Command (from `backend/`):
```powershell
.\.venv\Scripts\python.exe -m pytest -o addopts="" tests/unit/test_fraud_routes.py tests/unit/test_anomaly_service.py tests/integration/test_s6_pa03_anomaly_service.py -q
```
Observed output:
```text
28 passed, 1 warning in 1.10s
EXIT_BACKEND_CONTRACT=0
```

### 4.5 Git & Scope Checks
- `git diff --check`: clean (`exit 0`).
- No backend routes, schemas, or Alembic migrations modified.

---

## 5. Known Limitations
1. Spending anomaly detection runs deterministically client-side on the full transaction history returned by `GET /api/v1/spending/transactions` because `S6-PA03` delivered `anomaly_service.py` without modifying `backend/app/routers/spending.py` or S8-LI01's frozen route inventory.
2. Live end-to-end Playwright browser tests against a running FastAPI/PostgreSQL stack are verified separately by CI workflows (`frontend-react-quality.yml`, `Playwright E2E`).
