# Sprint 3 Evidence — `S3-NI03`

- **Task ID:** `S3-NI03`
- **Title:** Goals page progress charts; Spending page and CSV upload on real endpoints
- **Owner:** Nilisha (`@NilishaBhole`)
- **Reviewer:** Payal (`@payalmude14-star`)
- **Branch:** `feature/s3-ni03` (rebased onto `dev` at `3dc4c08`)

---

## 1. Summary of Changes

1. **[frontend-react/src/pages/GoalsPage.tsx](../../frontend-react/src/pages/GoalsPage.tsx)**
   - Built on top of the `S1-NI03` `GoalsPage` shared UI foundation (`CapabilityBanner`, `LoadingState`, `EmptyState`, `ErrorState`, `getActivePlatformBearerToken` + `sessionStorage` token resolution, and `/api/v1/capabilities` status check), with zero hard-coded goal cards.
   - Wired all real `S3-LI02` goal endpoints via `createGoalsApi` / `defaultGoalsApi` (`finexApiClient`):
     - `GET /api/v1/goals`
     - `POST /api/v1/goals`
     - `PUT /api/v1/goals/{goal_id}`
     - `DELETE /api/v1/goals/{goal_id}`
     - `GET /api/v1/goals/{goal_id}/progress`
     - `GET /api/v1/goals/{goal_id}/contributions`
     - `POST /api/v1/goals/{goal_id}/contributions`
   - Added Recharts visualizations with accessible table alternatives:
     - Overview `BarChart` comparing Current Saved vs Projected Final vs Target Amount across all saved goals (`Chart` / `Table` toggle).
     - Per-goal `AreaChart` plotting yearly `projected_balance`, `contributions_total`, and `growth_total` (`Growth Chart` / `Yearly Schedule` toggle).
   - Added deterministic progress metrics (`progress_pct`, `remaining_amount`, `total_contributed`, `months_remaining`, `required_monthly_contribution` with `null` fallback handling, `monthly_contribution_gap`, `formula_summary`), inline goal editing, two-step goal deletion, contribution recording, and `EDUCATIONAL` capability notice.

2. **[frontend-react/src/pages/SpendingPage.tsx](../../frontend-react/src/pages/SpendingPage.tsx)**
   - Removed all hard-coded spending categories (`Housing & Utilities`, `Groceries & Dining`, `Investment & Savings`, `Weekend & Leisure`) and the simulated upload banner (`42 transactions categorized`).
   - Wired shared UI states (`CapabilityBanner` with `kind="ANALYTICAL"`, `LoadingState`, `EmptyState`, `ErrorState`), `/api/v1/capabilities` check, and `createSpendingApi` / `defaultSpendingApi` (`finexApiClient`, `getActivePlatformBearerToken` + `sessionStorage` fallback):
     - `GET /api/v1/spending/transactions`
     - `GET /api/v1/spending/trends`
     - `POST /api/v1/spending/imports`
     - `POST /api/v1/spending/correct-category`
   - Added client-side CSV validation (`validateCsvFileSelection`: non-empty, `.csv`/CSV MIME, 5 MiB limit matching backend `MAX_UPLOAD_BYTES`), real multipart `FormData` upload with `SpendingUploadSummary` display (`filename`, `total_rows_imported`, `quarantined_rows`, `total_spend_amount`, `categories_detected`), automatic refresh of transactions and trends after upload, Recharts category breakdown `BarChart` + `Table` toggle, and inline category correction (`Corrected` badge).

3. **Unit & Component Tests**
   - **[frontend-react/src/pages/GoalsPage.test.tsx](../../frontend-react/src/pages/GoalsPage.test.tsx):** 8 tests covering loading/empty/capability-limited states with zero hard-coded cards, error/retry state, overview `BarChart` + table toggle, create-goal validation & persistence across reload, progress `AreaChart` + `null` `required_monthly_contribution` handling + contribution recording, edit/delete flows, and Bearer header propagation for both `realAuthService` and `LocalSessionProvider`.
   - **[frontend-react/src/pages/SpendingPage.test.tsx](../../frontend-react/src/pages/SpendingPage.test.tsx):** 7 tests covering CSV file validation, real spending data + `ANALYTICAL` capability banner with zero hard-coded items, error/retry + empty state, real CSV upload + summary + automatic refresh, inline category correction + trend refresh, multipart `FormData` + Bearer header transmission, and `LocalSessionProvider` Bearer header integration.

---

## 2. Acceptance Criteria Verification

- [x] `GoalsPage.tsx`: No hard-coded cards remain; all goal data, progress charts, schedules, and contributions come from `/api/v1/goals*`.
- [x] `SpendingPage.tsx`: No hard-coded categories or simulated CSV upload remain; transactions, trends, category corrections, and CSV imports use `/api/v1/spending/*`.
- [x] Shared loading, empty, error, validation, and `EDUCATIONAL` / `ANALYTICAL` capability states integrated.
- [x] Branch cleanly rebased onto latest `dev` (`3dc4c08`); only `S3-NI03` files included in PR diff.

---

## 3. Verification Commands & Observed Output

### Frontend Checks (`frontend-react/`)

```powershell
Set-Location "frontend-react"
$env:CI = "true"
npx.cmd tsc --noEmit
npm.cmd test -- --watchAll=false
npm.cmd run build
```

- **TypeScript (`npx.cmd tsc --noEmit`):** Exited with code `0` (0 errors).
- **Jest Suite (`CI=true npm.cmd test -- --watchAll=false`):**
  - `Test Suites: 41 passed, 41 total`
  - `Tests:       884 passed, 884 total`
  - `Snapshots:   0 total`
  - `Time:        34.484 s`
  - Includes `src/pages/GoalsPage.test.tsx`, `src/pages/SpendingPage.test.tsx`, and all existing React suites (`platformApi.test.ts`, `SuitabilityPage.test.tsx`, `PortfolioAnalyticsPanel.test.tsx`, `App.s2.journey.test.tsx`, etc.).
- **Production Build (`CI=true npm.cmd run build`):**
  - `Compiled successfully.`
  - `259.63 kB  build\static\js\main.61a22bb4.js`
  - `7.19 kB    build\static\css\main.d3edfb0d.css`

### Backend Checks (`backend/`)

No backend files were modified in this task; existing backend quality gates and goals/spending suites were executed for contract verification:

```powershell
Set-Location "backend"
python -m ruff check .
python -m ruff format --check .
python -m mypy app
python -m pytest tests/unit/test_goal_service_s3_li02.py tests/integration/test_s3_li02_goals_api.py tests/unit/test_csv_import_service.py tests/test_s1_pa01_persistence.py -q --no-cov
```

- **Ruff Lint (`python -m ruff check .`):** `All checks passed!`
- **Ruff Format (`python -m ruff format --check .`):** `399 files already formatted`
- **Mypy (`python -m mypy app`):** `Success: no issues found in 196 source files`
- **Goals & Spending Backend Suite:** `30 passed, 17 warnings in 8.89s`
