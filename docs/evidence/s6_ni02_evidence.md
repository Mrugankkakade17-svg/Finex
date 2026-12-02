# S6-NI02 — Scam-Check Page & Spending Anomaly Insights Evidence

## 1. Task & PR Identification
- **Task ID:** `S6-NI02`
- **Issue:** `#93` (`[Sprint 6] [S6-NI02] Scam-check page; anomalies on Spending`)
- **PR:** `#210` (`https://github.com/Mrugankkakade17-svg/Finex/pull/210`)
- **Owner:** Nilisha (`@NilishaBhole`) — Authorized implementation by `@mitali2701`
- **Secondary Reviewer:** Mitali (`@mitali2701`)
- **Branch:** `feature/s6-ni02` (branched from `origin/dev` SHA `08bee6ef2954e85a02ed6ebd5511397cd69349de`)
- **Target Branch:** `dev`
- **Dependencies:**
  - `S6-PA02` (`#89`, merged via PR `#193`) — `backend/app/routers/fraud.py` (`POST /api/v1/fraud/analyze`, `POST /api/v1/fraud/feedback`, `GET /api/v1/fraud/feedback`, `GET /api/v1/fraud/feedback/{feedback_id}`)
  - `S6-PA03` (`#90`, merged via PR `#185`) — `backend/app/services/anomaly_service.py` (`detect_spending_anomalies`, `get_spending_anomalies`)

---

## 2. Final Implementation & Files Changed

### Created
- `frontend-react/src/pages/ScamCheckPage.tsx` — Authenticated scam & fraud message analysis and false-positive feedback page (`createScamCheckApi` covering `analyzeMessage`, `submitFeedback`, `listFeedback`, `getFeedback`, `getCapabilities`; `ScamCheckPage`; `validateScamMessageInput`; `CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER`).
- `frontend-react/src/pages/ScamCheckPage.test.tsx` — Unit and API contract tests covering validation, loading/empty/success/error states, incomplete/malformed response handling, `401`/`404`/`503` handling, `getFeedback` lookup, Bearer auth headers, PII redaction rendering, and clearing prior results on `401` refresh.
- `frontend-react/src/App.scamCheck.test.tsx` — Guarded `/scam-check` routing integration tests verifying unauthenticated redirect to `/login`, incomplete onboarding redirect to `/onboarding`, and onboarded sidebar navigation.
- `docs/evidence/s6_ni02_evidence.md` — Verification and contract evidence document.

### Modified
- `frontend-react/src/pages/SpendingPage.tsx` — Preserved existing CSV import, masked transaction list, chart/table views, and category editing; added `detectSpendingAnomalies` (exact S6-PA03 modified z-score parity) and **Monthly Spending Anomaly Insights** UI section (`spending-anomalies-section`).
- `frontend-react/src/pages/SpendingPage.test.tsx` — Preserved existing SpendingPage tests and added S6-PA03 parity tests (spike, refunds/zeros, zero-MAD undefined z-score UI state, insufficient baseline, within-baseline normal state, malformed date resilience).
- `frontend-react/src/App.tsx` — Registered guarded `<Route path="/scam-check">` inside `LocalApplicationGuard`.
- `frontend-react/src/components/LocalApplicationShell.tsx` — Added `Scam Check` sidebar link (`/scam-check`).
- `frontend-react/src/components/AppShell.tsx` — Added `Scam Check` navigation link (`/scam-check`).
- `frontend-react/src/components/AppShell.test.tsx` — Added assertion verifying `/scam-check` link renders inside `AppShell`.

---

## 3. Verified Contracts, Security & UX Compliance

### Fraud Check (`S6-PA02`)
- **API Endpoints Consumed (`finexApiClient` + Bearer Token):**
  - `POST /api/v1/fraud/analyze` (`{ message, channel }`, `1..5000` chars)
  - `POST /api/v1/fraud/feedback` (`{ analysis_id, feedback_category, user_comments }`, allowed categories `FALSE_ALARM`, `BENIGN_COMMUNICATION`, `LEGITIMATE_TRANSACTION`, `OTHER`, comments `<= 1000` chars)
  - `GET /api/v1/fraud/feedback?limit=50`
  - `GET /api/v1/fraud/feedback/{feedback_id}`
- **Limitations Text:** Displays canonical `LIMITATIONS_DISCLAIMER` (`CANONICAL_FRAUD_LIMITATIONS_DISCLAIMER`) continuously on `/scam-check` and renders server-returned `result.disclaimer` after analysis.
- **Privacy & User Isolation:** Sends `Authorization: Bearer <token>` without storing tokens in `localStorage`; raw PII/OTPs/phones are redacted server-side and displayed solely from `redaction.redacted_text`; clears `analysisResult`, `feedbackHistory`, and `feedbackConfirmation` on `401 Unauthorized` refresh or API/session changes.

### Spending Anomaly Insights (`S6-PA03`)
- `S6-PA03` (`backend/app/services/anomaly_service.py`) exposes deterministic modified z-score detection (`0.6745 × (observed − median) / MAD`, 6-month lookback, minimum `3` baseline months, threshold `|z| > 3.5`, refunds/zeros excluded, `robust_z_score = null` when `MAD = 0`) with no HTTP route added to frozen `backend/app/routers/spending.py` (which is locked by `S8-LI01` `test_s8_li01_auth_matrix.py`).
- `SpendingPage.tsx` consumes authenticated, owner-scoped transactions from `GET /api/v1/spending/transactions`, runs `detectSpendingAnomalies()` deterministically, renders insufficient-baseline (`<3` months), zero-anomaly normal state, zero-variance undefined z-score, and flagged anomaly alerts without fabricating values or modifying balances, and displays an informational disclaimer.

---

## 4. Verification Results & Status Summary

| Check | Command | Result | Status |
|---|---|---|---|
| **Focused S6-NI02 React tests** | `npx react-scripts test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}" --testPathPattern="ScamCheckPage\|SpendingPage\|scamCheck\|AppShell" --verbose` | `4 passed suites, 27 passed tests`, `exit 0` | **PASS** |
| **Full React test suite** | `npx react-scripts test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}"` | `49 passed suites, 949 passed tests` (`76.417s`), `exit 0` | **PASS** |
| **TypeScript type check** | `npx tsc --noEmit` | `exit 0` | **PASS** |
| **Production build & CRA lint** | `npm run build` | `Compiled successfully.` (`281.4 kB` JS, `7.19 kB` CSS), `exit 0` | **PASS** |
| **Standalone `npx eslint`** | `npx eslint src/pages/ScamCheckPage.tsx ...` | `exit 2` — no standalone `.eslintrc*` config in `frontend-react`; CRA runs `eslint-config-react-app` via `react-scripts build` | **BLOCKED (repo config)** |
| **Backend fraud/scam/anomaly tests** | `python -m pytest -o addopts="" tests/unit/test_fraud_routes.py tests/unit/test_scam_service.py tests/unit/test_scam_rules_and_redaction.py tests/unit/test_scam_classifier.py tests/unit/test_anomaly_service.py tests/integration/test_s6_pa03_anomaly_service.py tests/integration/test_fraud_repository_integration.py -q` | `74 passed, 1 skipped` (`1.30s`), `exit 0` (`1` skip = `@pytest.mark.postgres` `test_fraud_repository_integration.py` when `DATABASE_URL` unset locally) | **PASS** (unit/SQLite); PG integration verified via CI |
| **Git diff hygiene** | `git diff --check` | Clean, `exit 0` | **PASS** |
| **Live Browser + Full Postgres E2E & Screenshots** | Attempted local FastAPI (`:8000`) + React (`:3001`) + `chrome_devtools` MCP (`browser` subagent) + Playwright check | Local FastAPI `:8000` & React `:3001` booted (`GET /api/v1/spending/transactions` -> `200`, `4` seeded rows), **BUT** live browser screenshots & PostgreSQL-backed `/api/v1/fraud/*` live tests are blocked locally: (1) Chrome remote debugging (`DevToolsActivePort`) not enabled and `@playwright/test` binaries not installed locally; (2) no local PostgreSQL 16 service / `DATABASE_URL` (`FraudRepository` requires PostgreSQL) | **BLOCKED** |

*(Note: Running bare `npm test -- --watchAll=false` inside a `.gemini` worktree on Windows fails pattern matching because `react-scripts` escapes backslashes before `.gemini` (`C:/Users/ASUS\.gemini/...`). GitHub Actions Ubuntu CI runs bare `npm test -- --watchAll=false` cleanly.)*

---

## 5. CI Checks Status

- **Baseline Commit `b873a49b12e1ff1b5e5a225d061bdbf3acb6c3c3` on PR `#210` (`18/18` checks passed prior to the follow-up gap-closure commit):**
  - `quality` (`React Quality Gates`, push `46863446053` & PR `46863461718`): **PASS**
  - `Playwright E2E (Fixture Provider)` (`46863446369` & `46863461586`): **PASS**
  - `Compatibility pilot contract and fixture proof`: **PASS**
  - `Flutter journey and accessibility proof`: **PASS**
  - `Owned S1 and S2 native TCP, restart, expiry and wire capture`: **PASS**
  - `Owned S3 synthetic API native TCP and durable foundation`: **PASS**
  - `React journey and accessibility proof`: **PASS**
  - `evidence`: **PASS**
  - `Publish S1 UAT evidence summary`: **PASS**
- **Latest Gap-Closure Commit:** Monitored on PR `#210` after pushing (updated below via PR `#210` status).

---

## 6. Known Limitations
1. Spending anomaly detection computes modified z-scores client-side over owner-scoped transactions returned by `GET /api/v1/spending/transactions` because `S6-PA03` implemented `anomaly_service.py` without modifying frozen `backend/app/routers/spending.py`.
2. Full live browser screenshots of `/scam-check` (PostgreSQL persistence) and `/spending` remain **BLOCKED** in this local workstation session due to missing Chrome DevTools remote-debugging port / installed Playwright browser binaries and no local PostgreSQL 16 instance (`Playwright E2E (Fixture Provider)` and `React Quality Gates` run headlessly in GitHub Actions CI).
