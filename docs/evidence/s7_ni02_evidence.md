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
- `frontend-react/src/pages/LocalDashboardPage.test.tsx` — 7 unit, HTTP contract, and component integration tests verifying currency/percentage/source-label helpers, `Authorization: Bearer` headers across all 6 backend endpoints, `404` fallback on `/api/v1/alerts/events` + `403` rejection, separate source-labelled net worth rendering without unlabelled summation, empty states, isolated section error + retry/refresh recovery, and cross-session stale-response rejection.
- `docs/evidence/s7_ni02_evidence.md` — Verification and contract evidence document.

---

## 2. Acceptance Criteria Checklist

- [x] **Dashboard summary covers goals, labelled net worth, alerts, and learning progress** (`LocalDashboardPage.tsx`)
- [x] **Each figure labelled by source** (`manual_portfolios`, `paper_account`, `liabilities_registry`, `goals_service`, `alerts_notifications`, `alerts_rules`, `alerts_events`, `learning_progress`; manual and simulated figures never summed without labels)
- [x] **Existing working routes and local-mode contracts preserved** (`App.journey.test.tsx`, `App.s2.journey.test.tsx`, `App.digitalTwin.test.tsx`, `App.local.test.tsx` all pass unmodified)

---

## 3. Verification Commands & Observed Results

Executed from `frontend-react/` after final edits to `LocalDashboardPage.tsx`:

```powershell
node node_modules/typescript/bin/tsc --noEmit
$env:CI="true"
npm.cmd test -- --watchAll=false
npm.cmd test -- --watchAll=false src/pages/LocalDashboardPage.test.tsx --verbose
npm.cmd run build
```

| Check | Command | Outcome | Notes |
|---|---|---|---|
| **TypeScript Type Check** | `node node_modules/typescript/bin/tsc --noEmit` | **PASS** (`exit 0`) | 0 type errors |
| **Full React Test Suite** | `npm.cmd test -- --watchAll=false` | **PASS** (`48/48` suites, `940/940` tests, `51.162 s`) | All existing local/S2/S3/S4/S5/S6/S7 suites + `LocalDashboardPage.test.tsx` |
| **Focused S7-NI02 Suite** | `npm.cmd test -- --watchAll=false src/pages/LocalDashboardPage.test.tsx --verbose` | **PASS** (`1/1` suite, `7/7` tests, `4.75 s`) | Covers helpers, HTTP Bearer contracts, `404`/`403` handling, source labels, empty/error/retry, user switch isolation |
| **Production Build & Lint** | `npm.cmd run build` | **PASS** (`exit 0`) | `Compiled successfully.` (`281.46 kB` JS, `7.18 kB` CSS gzip) |
| **Diff Hygiene** | `git diff --check` | **PASS** (`exit 0`) | Checked prior to commit |
