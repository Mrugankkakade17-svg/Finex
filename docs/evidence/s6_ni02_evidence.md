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
- `docs/evidence/screenshots/s6_ni02/*.png` — Genuine Chrome Playwright screenshots from live PostgreSQL 16 + FastAPI + React verification (`scam-check-initial.png`, `scam-check-validation.png`, `scam-check-result.png`, `spending-import.png`, `spending-anomalies.png`).

### Modified
- `frontend-react/src/pages/SpendingPage.tsx` — Preserved existing CSV import, masked transaction list, chart/table views, and category editing; added `detectSpendingAnomalies` (exact S6-PA03 modified z-score parity) and **Monthly Spending Anomaly Insights** UI section (`spending-anomalies-section`).
- `frontend-react/src/pages/SpendingPage.test.tsx` — Preserved existing SpendingPage tests and added S6-PA03 parity tests (spike, refunds/zeros, zero-MAD undefined z-score UI state, insufficient baseline, within-baseline normal state, malformed date resilience).
- `frontend-react/src/App.tsx` — Registered guarded `<Route path="/scam-check">` inside `LocalApplicationGuard`.
- `frontend-react/src/components/LocalApplicationShell.tsx` — Added `Scam Check` sidebar link (`/scam-check`).
- `frontend-react/src/components/AppShell.tsx` — Added `Scam Check` navigation link (`/scam-check`).
- `frontend-react/src/components/AppShell.test.tsx` — Added assertion verifying `/scam-check` link renders inside `AppShell`.

---

## 3. Verified Live Verification Environment

- **OS & Architecture:** Microsoft Windows 11 Home Single Language (`10.0.26200`, 64-bit)
- **Runtimes:** Python `3.13.17`, Node.js `v22.19.0`, npm `11.6.0`
- **Browser:** Google Chrome `158.0.8127.38` (`C:\Program Files\Google\Chrome\Application\chrome.exe`, invoked via Playwright `channel: 'chrome'`)
- **Playwright Version:** `@playwright/test` `1.65.1`
- **Database Type & Version:** Isolated Docker (`29.7.2`) container `finex-s6-ni02-postgres` running `pgvector/pgvector:pg16` -> `PostgreSQL 16.16 (Debian 16.16-1.pgdg12+1) on x86_64-pc-linux-gnu` with `vector` extension `0.8.7` and isolated test DB `finex_s6_ni02_test`
- **Alembic Migration State:** `s7mi01_fx014 (head)` (`alembic upgrade head` applied cleanly across all revisions)

### Sanitized Startup Commands
- **PostgreSQL 16 Container:**
  ```powershell
  docker run -d --name finex-s6-ni02-postgres `
    -e POSTGRES_DB=finex_s6_ni02_test `
    -e POSTGRES_USER=<TEST_DB_USER> `
    -e POSTGRES_PASSWORD=<TEST_DB_PASSWORD> `
    -p 127.0.0.1:5432:5432 pgvector/pgvector:pg16
  ```
- **Alembic Migrations (`backend/`):**
  ```powershell
  $env:DATABASE_URL = "postgresql+asyncpg://<TEST_DB_USER>:<TEST_DB_PASSWORD>@127.0.0.1:5432/finex_s6_ni02_test"
  python -m alembic upgrade head
  ```
- **FastAPI Backend (repo root):**
  ```powershell
  $env:APP_ENV = "local"
  $env:LOCAL_APP_ENABLED = "true"
  $env:APP_PERSISTENCE = "postgresql"
  $env:APP_DATABASE_URL = "postgresql+psycopg://<TEST_DB_USER>:<TEST_DB_PASSWORD>@127.0.0.1:5432/finex_s6_ni02_test"
  $env:DATABASE_URL = "postgresql+asyncpg://<TEST_DB_USER>:<TEST_DB_PASSWORD>@127.0.0.1:5432/finex_s6_ni02_test"
  $env:ALLOWED_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
  python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
  ```
- **React Frontend (`frontend-react/`):**
  ```powershell
  $env:HOST = "127.0.0.1"; $env:PORT = "3000"; $env:BROWSER = "none"
  $env:REACT_APP_FINEX_API_BASE_URL = "http://127.0.0.1:8000"
  npm start
  ```

---

## 4. Live Browser Walkthrough, API & PostgreSQL Verification (`S6-NI02`)

### Test Account & Fixture Data (No Secrets)
- **Personas Used:** Isolated synthetic personas `learner-a` (primary UI walkthrough, onboarded as `"Nilisha S6NI02 Live"`) and `learner-b` (cross-user API isolation check), with matching test-only parent rows provisioned in `finex.users` alongside `finex.local_users` in `finex_s6_ni02_test`.
- **Spending CSV Fixture (`13` rows, `$1,700.00` net imported, `0` quarantined):**
  - `Groceries` baseline (`2026-04`..`2026-09`): `$120.00`, `$125.00`, `$118.00`, `$122.00`, `$124.00`, `$119.00` (includes synthetic card/ref patterns masked server-side to `****` / `#****`)
  - `Utilities` baseline (`2026-05`..`2026-09`): `$112.00`, `$115.00`, `$110.00`, `$114.00`, `$116.00`
  - `Groceries` target month (`2026-10`): `$420.00` imported spike (`+ $84.50` seeded = `$504.50` observed; coupon refund `-$15.00` excluded per `S6-PA03`)
- **Scam Message Sample:** Synthetic SMS urgent-suspension prompt containing mock OTP (`482910`), synthetic phone (`+1-555-0199`), and mock phishing URL (`http://verify-bank-login.example`).

### URLs Visited & Live HTTP Request/Response Statuses
- **UI Routes Visited:** `http://127.0.0.1:3000/login`, `/onboarding`, `/dashboard`, `/scam-check`, `/spending`
- **API Statuses Verified Against Real FastAPI + PostgreSQL 16:**
  - `GET /api/v1/health` -> `200` (`healthy`, `environment=local`)
  - `POST /api/v1/local-auth/mock-login` -> `200`
  - `GET /api/v1/local-auth/me`, `GET/PUT/POST /api/v1/local-onboarding/*` -> `200`
  - `POST /api/v1/fraud/analyze` -> `401` (unauthenticated), `201` (authenticated `learner-a`, persisted check `scam_an_70ab5a17cae0`, `risk_level=critical`, `risk_score=0.94`, `redacted_items_count=1`, raw OTP scrubbed to `[REDACTED_OTP_PIN]`)
  - `POST /api/v1/fraud/feedback` -> `201` (`fb_84e0f477b01c439fb94b313a3f0a0b68`, `FALSE_ALARM`, `is_false_positive=true`)
  - `GET /api/v1/fraud/feedback?limit=50` -> `200` (persisted across refresh for `learner-a`; excluded for `learner-b`; direct `GET /api/v1/fraud/feedback/{id}` returned `404` for `learner-b`)
  - `GET /api/v1/spending/transactions` -> `401` (unauthenticated), `200` (`17` rows for `learner-a` post-import, `4` seeded rows for `learner-b` with zero cross-user leakage)
  - `POST /api/v1/spending/imports` -> `200` (`13` rows imported, `0` quarantined, card digits masked to `****`)
  - `GET /api/v1/spending/trends` -> `200`
  - `POST /api/v1/spending/correct-category` -> `200` (`METRO TRANSIT PASS #***01` updated to `Transit & Commute`, `Corrected` badge persisted)
  - UI error & unauthorized checks: verified empty/`>5000` validation alerts, loading state, `503` analyze outage alert, `401` refresh unauthorized alert, empty CSV alert, and `500` category-save alert without uncaught `pageerror` exceptions.
- **PostgreSQL Table Checks:** Verified persisted rows in `finex.fraud_checks`, `finex.fraud_feedback`, and `finex.spending_transactions`, and verified `finex.local_paper_accounts` (`0` rows) / `finex.local_paper_ledger` (`0` rows) had zero balance mutations.

### Captured Screenshots (Real Chrome Walkthrough)
- Initial `/scam-check` render & model limitations disclaimer: [scam-check-initial.png](screenshots/s6_ni02/scam-check-initial.png)
- Client-side message validation (>5,000 characters): [scam-check-validation.png](screenshots/s6_ni02/scam-check-validation.png)
- Real `S6-PA02` analysis result (`RISK: CRITICAL`, `94%`, `[REDACTED_OTP_PIN]`): [scam-check-result.png](screenshots/s6_ni02/scam-check-result.png)
- `/spending` CSV fixture import (`13` rows imported, PII card masking `****`): [spending-import.png](screenshots/s6_ni02/spending-import.png)
- `/spending` `S6-PA03` anomaly detection (`Groceries` `Modified z-score: 103.4683` & `Transit & Commute CORRECTED`): [spending-anomalies.png](screenshots/s6_ni02/spending-anomalies.png)

---

## 5. Verification Results & CI Summary

| Check | Command | Result | Status |
|---|---|---|---|
| **Focused S6-NI02 React tests** | `npx react-scripts test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}" --testPathPattern="ScamCheckPage\|SpendingPage\|scamCheck\|AppShell" --verbose` | `4 passed suites, 27 passed tests`, `exit 0` | **PASS** |
| **Full React test suite** | `npx react-scripts test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}"` | `49 passed suites, 949 passed tests`, `exit 0` | **PASS** |
| **TypeScript type check** | `npx tsc --noEmit` | `exit 0` | **PASS** |
| **Production build & CRA lint** | `npm run build` | `Compiled successfully.` (`281.4 kB` JS, `7.19 kB` CSS), `exit 0` | **PASS** |
| **Playwright live Chrome walkthrough** | `npx playwright test --config=.../scratch/playwright.live.config.mjs` (Chrome `158.0.8127.38`) | `1 passed`, `exit 0`, `5` screenshots captured, `pageErrors: []` | **PASS** |
| **PostgreSQL Fraud Integration (`S6-PA02`)** | `python -m pytest tests/integration/test_fraud_repository_integration.py -v --no-cov` | `1 passed`, `exit 0` (`PostgreSQL 16.16`, `pgvector 0.8.7`) | **PASS** |
| **Full `@pytest.mark.postgres` suite** | `python -m pytest -m postgres -v --no-cov` | `30 passed, 1 failed` (`test_genuine_retrieval_quality_benchmark` -> `EmbeddingModelLoadError`; optional `requirements-retrieval-evaluation.txt` / MiniLM model weights not installed in standard `.venv`) | **30/31 PASS** (non-S6-NI02 retrieval model weight missing) |
| **Backend fraud/scam/anomaly unit & SQLite tests** | `python -m pytest -o addopts="" tests/unit/test_fraud_routes.py tests/unit/test_scam_service.py tests/unit/test_scam_rules_and_redaction.py tests/unit/test_scam_classifier.py tests/unit/test_anomaly_service.py tests/integration/test_s6_pa03_anomaly_service.py tests/integration/test_fraud_repository_integration.py -q` | `75 passed` with live `DATABASE_URL` (`0` skipped), `exit 0` | **PASS** |
| **Git diff hygiene** | `git diff --check` | Clean, `exit 0` | **PASS** |
| **Standalone `npx eslint`** | `npx eslint ...` | `exit 2` — no standalone `.eslintrc*` in `frontend-react`; CRA runs `eslint-config-react-app` via `npm run build` | **BLOCKED (repo config)** |
| **PR `#210` CI Baseline (`d1fd3e17bc5f2d17505356ad3d3a4a7780feeaaf`)** | `gh pr checks 210` | `18/18` checks passed (`quality`, `Playwright E2E (Fixture Provider)`, `Compatibility pilot`, `Flutter`, `Owned S1 and S2`, `Owned S3`, `React journey`, `evidence`, `Publish S1 UAT`) | **PASS** |

---

## 6. Remaining Limitations
1. Spending anomaly detection computes modified z-scores client-side over owner-scoped transactions returned by `GET /api/v1/spending/transactions` because `S6-PA03` implemented `anomaly_service.py` without modifying frozen `backend/app/routers/spending.py` (locked by `S8-LI01`).
2. `PostgresLocalApplicationStore` writes synthetic personas (`learner-a`, `learner-b`) to `finex.local_users` without creating parent rows in `finex.users`, while `finex.fraud_checks` and `finex.spending_transactions` enforce foreign keys to `finex.users(user_id)`. For live local verification, matching test-only parent rows were inserted into `finex.users` in the isolated `finex_s6_ni02_test` DB without modifying backend local-auth code outside `S6-NI02` scope.
3. Live Chrome walkthrough used Playwright `channel: 'chrome'` (`158.0.8127.38`) because `npx playwright install chromium` hit `ETIMEDOUT` against Azure CDN `150.171.109.130`.
4. Full `@pytest.mark.postgres` had `30` passing tests and `1` unrelated `S5-MR01` retrieval failure (`test_genuine_retrieval_quality_benchmark` / `EmbeddingModelLoadError`) because `requirements-retrieval-evaluation.txt` / MiniLM embedding model weights are not installed in the standard local `.venv` (installed separately in `.github/workflows/backend-postgres.yml`).
5. Standalone `npx eslint` exits `2` because `frontend-react` does not ship a standalone `.eslintrc*` file and lints via `react-scripts build`.
