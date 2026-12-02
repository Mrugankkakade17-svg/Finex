# S7-NI01 Evidence: Alerts Page with Real Data and Notification Indicator

- **Task ID:** `S7-NI01`
- **Issue:** `#98` (`[Sprint 7] [S7-NI01] Alerts page with real data and notification indicator`)
- **Sprint:** Sprint 7: Production Hardening, Observability & RC Gate
- **Owner:** Nilisha (`@NilishaBhole`)
- **Secondary Reviewer:** Payal (`@payalmude14-star`)
- **Feature Branch:** `feature/s7-ni01` (branched from `origin/dev` SHA `786d8faf4c4624fb829314c63fe4bc79a24b8856`)
- **Target Branch:** `dev`
- **Dependencies:**
  - Pre-requisite: `S7-PA02` (`#96` / PR `#206`: `PATCH /api/v1/alerts/rules/{rule_id}`, `GET` & `PATCH /api/v1/alerts/preferences`, `GET /api/v1/alerts/events`)
  - Blocks: `S7-NI03` (`#100`)

---

## 1. Files Created & Modified

### Created
- `docs/evidence/s7_ni01_evidence.md` — Task verification and contract evidence document.

### Modified
- `frontend-react/src/services/platformApi.ts` — Added `S7-PA02` typed client methods (`updateAlertRule`, `getNotificationPreferences`, `updateNotificationPreferences`, `listAlertEvents`), `PATCH` request support, and in-memory unread notification indicator subscription state (`getLatestUnreadNotificationCount`, `setLatestUnreadNotificationCount`, `subscribeUnreadNotificationCount`) that resets automatically when the active session token is cleared or changed.
- `frontend-react/src/pages/AlertsPage.tsx` — Upgraded Smart Alerts & Notification Center with:
  - Live unread notification indicator badge (`alerts-unread-count`, `alerts-indicator-status`) and `All` / `Unread only` notification filters synced to the shell indicator.
  - Persistent rule creation, deletion, pause/resume (`PATCH /api/v1/alerts/rules/{rule_id}` with `{ is_active }`), and inline rule editing (`rule_name`, `comparison_operator`, `threshold_value`, `cooldown_minutes`) with shared client validation.
  - Persisted notification delivery channel preferences (`GET` / `PATCH /api/v1/alerts/preferences` for `in_app_enabled`, `push_enabled`, `email_enabled`) with graceful `404`/`405` fallback if an unpatched backend is connected.
  - Deduplicated evaluated alert events history (`GET /api/v1/alerts/events`) with rule filtering (`rule_id`), empty state, and graceful `404`/`405` fallback.
  - Preserved `ANALYTICAL` `CapabilityBanner`, `LoadingState`, `EmptyState`, `ErrorState`, and `Retry` flows.
- `frontend-react/src/components/LocalApplicationShell.tsx` & `frontend-react/src/components/LocalApplication.css` — Added live header notification indicator (`nav-notification-indicator`) and sidebar `Smart Alerts` unread count badge (`sidebar-alerts-unread-badge`) with light/dark theme tokens and automatic reset on sign-out.
- `frontend-react/src/components/AppShell.tsx` — Subscribed `Smart Alerts` nav link to the unread notification indicator (`appshell-alerts-unread-badge`).
- `frontend-react/src/pages/AlertsPage.test.tsx`, `frontend-react/src/services/platformApi.test.ts`, `frontend-react/src/components/AppShell.test.tsx` — Added unit and integration/contract tests covering reload persistence, rule pause/edit, preferences, event filtering, `404`/`403` handling, shell notification indicator sync/reset on sign-out, and `Authorization: Bearer` headers across all alerts endpoints.

---

## 2. Verification Commands & Results

Executed from `frontend-react/` after final edits:

```powershell
$env:CI="true"
npm.cmd test -- --watchAll=false
node node_modules/typescript/bin/tsc --noEmit
npm.cmd run build
```

| Check | Command | Outcome | Notes |
|---|---|---|---|
| **Focused S7-NI01 Suites** | `npm.cmd test -- --watchAll=false src/pages/AlertsPage.test.tsx src/services/platformApi.test.ts src/components/AppShell.test.tsx --verbose` | **PASS** (`3/3` suites, `19/19` tests, `6.703 s`) | Covers reload persistence, rule patch, preferences, events, indicator sync & reset, `404`/`403` errors, Bearer auth |
| **Full React Test Suite** | `npm.cmd test -- --watchAll=false` | **PASS** (`47/47` suites, `939/939` tests, `46.147 s`) | Zero regressions across existing local/S2/S3/S4/S5/S6 suites |
| **TypeScript Type Check** | `node node_modules/typescript/bin/tsc --noEmit` | **PASS** (`exit 0`) | Zero type errors |
| **Production Build & CRA Lint** | `npm.cmd run build` | **PASS** (`exit 0`) | Compiled `278.79 kB` JS, `7.32 kB` CSS (gzip) |
| **Diff Hygiene** | `git diff --check` | **PASS** (`exit 0`) | No whitespace/conflict markers |

> **Note:** Local Playwright E2E (`npx.cmd playwright test`) did not complete within 120s in the local sandbox environment and was cancelled; the CI workflow (`Playwright E2E (Fixture Provider)`) exercises the full Playwright suite on the PR. Note also that `S7-PA02` (PR `#206`) adds the backend `PATCH /alerts/rules/{id}`, `GET`/`PATCH /alerts/preferences`, and `GET /alerts/events` routes; `AlertsPage.tsx` handles `404`/`405` gracefully until PR `#206` is merged to `dev`.
