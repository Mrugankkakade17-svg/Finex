# S7-NI02 Evidence: Dashboard Summary (Goals, Labelled Net Worth, Alerts, Learning Progress)

- **Task ID:** `S7-NI02`
- **Issue:** `#99` (`[Sprint 7] [S7-NI02] Dashboard summary: goals, labelled net worth, alerts, learning progress`)
- **Sprint:** Sprint 7: Production Hardening, Observability & RC Gate
- **Owner:** Nilisha (`@NilishaBhole`)
- **Secondary Reviewer:** Mitali (`@mitali2701`) *(per FinEx Final Implementation Plan Addendum 1, p. 2)*
- **Feature Branch:** `feature/s7-ni02` (branched from `origin/dev` SHA `47d5164`)
- **Target Branch:** `dev`
- **Pre-requisites:** `S4-LI03` (`#67`), `S7-PA02` (`#96`)

---

## 1. Files Modified & Created

### Modified
- `frontend-react/src/pages/LocalDashboardPage.tsx` — Upgraded the dashboard summary to load and display source-labelled live summaries across all four required areas while preserving existing onboarding summary cards, `Your learning space` test heading, and `What comes next` navigation contracts:
  - **Labelled Net Worth (`GET /api/v1/twin`, S4-LI03):** Displays each asset figure separately with its currency, `kind` badge (`MANUAL ASSETS` vs `SIMULATED`), explicit `Source:` label (`manual_portfolios` vs `paper_account`), `as_of_date`, and `data_status`. Preserves `combined_net_worth: Not calculated` and `combined_net_worth_note` so manual holdings, simulated paper balances, and multi-currency balances are never summed into an unlabelled total. Also displays **Cash Runway** (`paper_account` cash & spending trailing lookback) and **Liabilities** (`liabilities_registry`) with explicit completeness status.
  - **Goals Summary (`GET /api/v1/goals`):** Displays saved goal count, on-track vs needs-attention counts, and top goal progress cards (`current_amount`, `target_amount`, progress %, monthly contribution, horizon), each labelled `Source: goals_service`.
  - **Alerts Summary (`GET /api/v1/alerts/notifications`, `GET /api/v1/alerts/rules`, `GET /api/v1/alerts/events?limit=5`, S7-PA02):** Displays unread notification count (`Source: alerts_notifications`), active/total rules (`Source: alerts_rules`), and recent deduplicated alert events (`Source: alerts_events`), with graceful `404`/`405` degradation if `/api/v1/alerts/events` is not yet mounted on the connected server.
  - **Learning Progress (`GET /api/v1/learning/progress`):** Displays completion percentage, completed/total lessons, passed quizzes, and attempt counts labelled `EDUCATIONAL · Source: learning_progress`.
  - **Resilience & Isolation:** Independent per-section `LoadingState`, `EmptyState`, and `ErrorState` with per-section `Retry`, global `Refresh summary` action, `Authorization: Bearer` token forwarding, `AbortController` cleanup, and request-sequence/session-epoch guards to discard stale previous-user responses on user switch.

### Created
- `frontend-react/src/pages/LocalDashboardPage.test.tsx` — 13 unit, HTTP contract, and component integration tests, including regression cases for malformed financial figures and alerts response envelopes, legitimate zero/empty values, retry recovery, HTTP fallback rules, and existing dashboard behavior.
- `docs/evidence/s7_ni02_evidence.md` — Verification and contract evidence document.

---

## 2. Acceptance Criteria Checklist

- [x] **Dashboard summary covers goals, labelled net worth, alerts, and learning progress** (`LocalDashboardPage.tsx`)
- [x] **Each figure labelled by source** (`manual_portfolios`, `paper_account`, `liabilities_registry`, `goals_service`, `alerts_notifications`, `alerts_rules`, `alerts_events`, `learning_progress`; manual and simulated figures never summed without labels)
- [x] **Existing working routes and local-mode contracts preserved** (`App.journey.test.tsx`, `App.s2.journey.test.tsx`, `App.digitalTwin.test.tsx`, `App.local.test.tsx` all pass unmodified)

---

## 3. Verification Commands & Observed Results

Original implementation verification is retained above as historical context. Review-fix verification was run from `frontend-react/` on 2026-12-03:

```powershell
node node_modules/typescript/bin/tsc --noEmit
$env:CI="true"
npm.cmd test -- --watchAll=false --testMatch '**/src/pages/LocalDashboardPage.test.tsx' --verbose
npm.cmd test -- --watchAll=false --testMatch '**/src/**/*.{spec,test}.{js,jsx,ts,tsx}'
npm.cmd run build
npx.cmd playwright test
git diff --check
```

| Check | Command | Outcome | Notes |
|---|---|---|---|
| **TypeScript Type Check** | `node node_modules/typescript/bin/tsc --noEmit` | **PASS** (`exit 0`) | 0 type errors |
| **Focused S7-NI02 Suite** | `npm.cmd test -- --watchAll=false --testMatch '**/src/pages/LocalDashboardPage.test.tsx' --verbose` | **PASS** (`1/1` suite, `13/13` tests, `11.601 s`) | Exercises invalid financial fields and alerts envelopes in the user-visible dashboard, valid zero/empty data, retry, and 401/403/500 event failures. |
| **Full React Test Suite** | `npm.cmd test -- --watchAll=false --testMatch '**/src/**/*.{spec,test}.{js,jsx,ts,tsx}'` | **PASS** (`48/48` suites, `946/946` tests, `81.353 s`) | Full frontend suite. Existing React Router deprecation and jsdom/network console warnings were emitted; tests passed. |
| **Production Build** | `npm.cmd run build` | **PASS** (`exit 0`) | `Compiled successfully.` JS `281.91 kB` gzip; CSS `7.18 kB` gzip. |
| **Playwright E2E** | `npx.cmd playwright test` | **PASS** (`2/2` tests, `38.3 s`) | Chromium fixture-provider workflow. Required elevated execution because sandbox blocked Node's `AppData` temp-path lookup. |
| **Diff Hygiene** | `git diff --check` | **PASS** (`exit 0`) | No whitespace errors. |

### Mitali Review Findings Addressed

- **HIGH — malformed financial data:** `/api/v1/twin` figures must be an array of valid records. Each record must have a finite numeric amount (number or numeric string, including explicit zero), a three-letter alphabetic currency, a non-empty label and kind, and one of the backend's supported sources (`manual_portfolios` or `paper_account`). Any malformed figure rejects the entire twin section; records are not silently dropped and no amount/currency/source fallback is supplied. Runway financial values and required snapshot labels are also validated so malformed cash fields cannot appear as a fabricated zero. Manual and paper-account values remain separately labelled.
- **MEDIUM — malformed alerts data:** notifications must include a finite, non-negative integer `unread_count` and a notifications array with valid record shapes; rules must be a valid array of records; successful events responses must be arrays of valid event records. Malformed success responses fail the alerts section and preserve its retry state. Only events HTTP 404/405 are treated as the documented optional-endpoint fallback. HTTP 401/403/500 and network errors propagate as failures.
- **Backend contract sources inspected:** `backend/app/services/twin_service.py`, `backend/app/routers/twin.py`, `backend/app/routers/alerts.py`, and `backend/app/schemas/sprint6_ai_alerts.py`.
- **Local runner note:** CRA generated a `testMatch` path containing the Windows `.codex` directory and discovered zero tests with its default pattern. The equivalent focused and full test runs used explicit Jest `--testMatch` patterns. The React Quality Gates GitHub workflow uses a normal Linux checkout path and runs the standard command. The first local Playwright attempt was blocked at Node's AppData lookup; the retry with required system-path access completed both tests.
- **CI/review state:** These local results are not GitHub Actions results. Fresh PR checks, Mitali thread replies, independent review, and merge are pending the authorized commit and push.

## Follow-up Review Fix Verification (Goals & Learning Validation)

Resolved Payal's PR #219 follow-up review (`issuecomment-7376549582`) in `frontend-react/src/pages/LocalDashboardPage.tsx` and `frontend-react/src/pages/LocalDashboardPage.test.tsx`:

- **`/api/v1/goals` (`listGoals`) strict validation (`normalizeGoalsPayload`):**
  - Rejects non-array top-level envelopes (`null`, `undefined`, objects, primitives) with `DashboardApiError(..., 'RESPONSE_INVALID')` instead of silently coercing to `[]`.
  - Validates every item in the list without dropping invalid rows or coercing malformed numbers to `0`: non-empty `goal_id`, `title`, and `assumptions_statement`, strict boolean `is_on_track`, array `projections` (with finite projection fields if present), finite `target_amount > 0`, finite non-negative `current_amount`, `monthly_contribution`, `projected_final_amount`, `expected_annual_return_pct` in `[0, 30]`, finite integer `horizon_years` in `[1, 50]`, and finite `shortfall_or_surplus` (allowing valid explicit `0` amounts and negative shortfall).
- **`/api/v1/learning/progress` (`getLearningProgress`) strict validation (`normalizeLearningProgressPayload`):**
  - Rejects non-object envelopes (`null`, `undefined`, arrays, primitives), missing/blank `user_id`, missing/null/boolean/non-numeric/negative/fractional/`NaN`/`Infinity` counts (`completed_lessons`, `total_lessons`, `passed_quizzes`, `attempt_count`), out-of-range or non-finite `progress_percent` outside `[0, 100]`, and inconsistent invariants (`completed_lessons > total_lessons`, `passed_quizzes > attempt_count`, or `total_lessons === 0` with non-zero `progress_percent`), while preserving valid explicit `0` progress and empty curriculum states.
- **Component Regression Tests & Quality Gates (run locally in `frontend-react/`):**
  - TypeScript typecheck: `.\node_modules\.bin\tsc.cmd --noEmit` — passed (0 errors)
  - Focused dashboard suite: `npm.cmd test -- --watchAll=false --testMatch="**/src/pages/LocalDashboardPage.test.tsx" --verbose` — 17/17 tests passed
  - Full React suite: `CI=true npm.cmd test -- --watchAll=false --runInBand --testMatch="**/src/**/*.test.{ts,tsx}"` — 48/48 suites passed, 950/950 tests passed
  - Production build: `npm.cmd run build` — compiled cleanly (`282.49 kB` JS `build/static/js/main.6d7be53f.js`, `7.18 kB` CSS `build/static/css/main.d02dd0bf.css`)
  - Playwright E2E: `.\node_modules\.bin\playwright.cmd test` — 2/2 passed (42.8s)
  - Whitespace/conflict marker check: `git diff --check` — passed (exit code 0)
- **Merge-preview compatibility fix (`origin/dev` `react-router-dom@^7.18.7`):** Removed v6-only `future` prop from `<MemoryRouter>` in `LocalDashboardPage.test.tsx` so TypeScript compilation succeeds on both `feature/s7-ni02` and the `dev` merge preview; re-ran `tsc --noEmit`, `48/48` suites (`950/950` tests), `npm run build`, and Playwright (`2/2`) cleanly.
