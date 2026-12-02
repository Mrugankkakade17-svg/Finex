# S7-NI01 Evidence: Alerts Page with Real Data and Notification Indicator

- **Task ID:** `S7-NI01`
- **Issue:** `#98` (`[Sprint 7] [S7-NI01] Alerts page with real data and notification indicator`)
- **Sprint:** Sprint 7: Production Hardening, Observability & RC Gate
- **Owner:** Nilisha (`@NilishaBhole`)
- **Secondary Reviewer:** Payal (`@payalmude14-star`)
- **Feature Branch:** `feature/s7-ni01` (branched from `origin/dev` SHA `786d8faf4c4624fb829314c63fe4bc79a24b8856`)
- **Target Branch:** `dev`
- **Pull Request:** `#218` (`https://github.com/Mrugankkakade17-svg/Finex/pull/218`)
- **Dependencies:**
  - Pre-requisite: `S7-PA02` (`#96` / PR `#206`: `PATCH /api/v1/alerts/rules/{rule_id}`, `GET` & `PATCH /api/v1/alerts/preferences`, `GET /api/v1/alerts/events`)
  - Blocks: `S7-NI03` (`#100`)

---

## 1. Files Created & Modified

### Created
- `docs/evidence/s7_ni01_evidence.md` — Task verification and contract evidence document.
- `docs/evidence/screenshots/s7_ni01/dashboard-notification-indicator.png` — Live Microsoft Edge screenshot showing header (`nav-notification-indicator`) and sidebar unread badge populated from the `S7-PA02` backend after login.
- `docs/evidence/screenshots/s7_ni01/alerts-initial.png` — Live `/alerts` view with seeded notifications, `2 unread`, active rule (`AAPL Price Above 200`), delivery preferences, and real `alert_events` row (`Observed: 204.75`).
- `docs/evidence/screenshots/s7_ni01/alerts-updated.png` — Live `/alerts` state after `Mark All as Read` (`0 unread` / `All Caught Up`), rule creation/pause/edit (`NVDA Drop Edited`, `Paused`, `NVDA LT 175`), and `Push notifications` preference update.
- `docs/evidence/screenshots/s7_ni01/alerts-persisted-after-reload.png` — Live `/alerts` view after full browser reload (`page.reload()`) and re-authentication confirming all mutations persisted on the backend.

### Modified
- `frontend-react/src/services/platformApi.ts` — Added `S7-PA02` typed client methods (`updateAlertRule`, `getNotificationPreferences`, `updateNotificationPreferences`, `listAlertEvents`), `PATCH` request support, and in-memory unread notification indicator subscription state (`getLatestUnreadNotificationCount`, `setLatestUnreadNotificationCount`, `subscribeUnreadNotificationCount`) that resets automatically when the active session token is cleared or changed.
- `frontend-react/src/pages/AlertsPage.tsx` — Upgraded Smart Alerts & Notification Center with:
  - Live unread notification indicator badge (`alerts-unread-count`, `alerts-indicator-status`) and `All` / `Unread only` notification filters synced to the shell indicator.
  - Persistent rule creation, deletion, pause/resume (`PATCH /api/v1/alerts/rules/{rule_id}` with `{ is_active }`), and inline rule editing (`rule_name`, `comparison_operator`, `threshold_value`, `cooldown_minutes`) with shared client validation.
  - Persisted notification delivery channel preferences (`GET` / `PATCH /api/v1/alerts/preferences` for `in_app_enabled`, `push_enabled`, `email_enabled`) with graceful `404`/`405` fallback if an unpatched backend is connected.
  - Deduplicated evaluated alert events history (`GET /api/v1/alerts/events`) with rule filtering (`rule_id`), empty state, and graceful `404`/`405` fallback.
  - Preserved `ANALYTICAL` `CapabilityBanner`, `LoadingState`, `EmptyState`, `ErrorState`, and `Retry` flows.
- `frontend-react/src/components/LocalApplicationShell.tsx` & `frontend-react/src/components/LocalApplication.css` — Added live header notification indicator (`nav-notification-indicator`) and sidebar `Smart Alerts` unread count badge (`sidebar-alerts-unread-badge`) with light/dark theme tokens, settle delay avoiding SQLite session-refresh contention, and automatic reset on sign-out.
- `frontend-react/src/components/AppShell.tsx` — Subscribed `Smart Alerts` nav link to the unread notification indicator (`appshell-alerts-unread-badge`).
- `frontend-react/src/pages/AlertsPage.test.tsx`, `frontend-react/src/services/platformApi.test.ts`, `frontend-react/src/components/AppShell.test.tsx` — Added unit and integration/contract tests covering reload persistence, rule patch, preferences, events, shell notification indicator sync/reset on sign-out, `404`/`403` handling, and `Authorization: Bearer` headers across all alerts endpoints.

---

## 2. Live Full-Stack Verification (`S7-PA02` Backend + Real Browser)

- **Browser:** Microsoft Edge via Playwright (`@playwright/test`, `channel: 'msedge'`, headless)
- **Backend:** FastAPI `origin/feature/s7-pa02` (`d6c5ecb`) running at `http://127.0.0.1:8000` with `LOCAL_APP_ENABLED=true`, `APP_PERSISTENCE=sqlite`, and isolated local + alerts SQLite stores
- **Frontend:** Production build (`278.86 kB` JS, `7.32 kB` CSS gzip) served at `http://127.0.0.1:3000`
- **Verified Journey:**
  1. Signed in as `learner-a`, saved consent and onboarding, and navigated to `/dashboard`; confirmed `nav-notification-indicator` and `sidebar-alerts-unread-badge` rendered `1` unread notification from the live backend.
  2. Opened `/alerts` via `nav-notification-indicator`; seeded an `S7-PA02` `alert_events` record (`price:AAPL:live-verify`, `observed_value: 204.75`), refreshed, and confirmed `2 unread` and `Evaluated Alert Events` rendered live data.
  3. Clicked `Mark All as Read` (`0 unread`, header indicator cleared to `Alerts`), created `NVDA Drop Watch`, paused it (`PATCH /api/v1/alerts/rules/{id}`), edited it to `NVDA Drop Edited` / `LT 175` (`PATCH /api/v1/alerts/rules/{id}`), and enabled `Push notifications` (`PATCH /api/v1/alerts/preferences`).
  4. Executed `await page.reload()`, re-authenticated `learner-a`, navigated to `/alerts`, and verified `0 unread`, `NVDA Drop Edited` (`Paused`, `NVDA LT 175`), `Push notifications` checked, and the evaluated event persisted with `0` uncaught `pageerror`s and `0` `>= 400` API responses.

### Screenshots
- Dashboard notification indicator: [dashboard-notification-indicator.png](screenshots/s7_ni01/dashboard-notification-indicator.png)
- Initial `/alerts` live state with evaluated event: [alerts-initial.png](screenshots/s7_ni01/alerts-initial.png)
- Updated `/alerts` state (all read, rule paused/edited, preference enabled): [alerts-updated.png](screenshots/s7_ni01/alerts-updated.png)
- Persisted `/alerts` state after full browser reload: [alerts-persisted-after-reload.png](screenshots/s7_ni01/alerts-persisted-after-reload.png)

---

## 3. Verification Commands & Results

Executed from `frontend-react/` after final edits:

```powershell
$env:CI="true"
.\node_modules\.bin\react-scripts.cmd test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}"
node node_modules/typescript/bin/tsc --noEmit
npm.cmd run build
```

| Check | Command | Outcome | Notes |
|---|---|---|---|
| **Full React Test Suite** | `react-scripts.cmd test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}"` | **PASS** (`47/47` suites, `939/939` tests, `76.616 s`) | Zero regressions across existing local/S2/S3/S4/S5/S6 suites |
| **TypeScript Type Check** | `node node_modules/typescript/bin/tsc --noEmit` | **PASS** (`exit 0`) | Zero type errors |
| **Production Build & CRA Lint** | `npm.cmd run build` | **PASS** (`exit 0`) | Compiled `278.86 kB` JS, `7.32 kB` CSS (gzip) |
| **Live Browser + `S7-PA02` Walkthrough** | `node verify_s7_ni01_live.mjs` (Edge + `feature/s7-pa02` FastAPI) | **PASS** (`exit 0`) | Full reload persistence verified; 4 screenshots captured; `0` page errors |
| **Diff Hygiene** | `git diff --check` | **PASS** (`exit 0`) | No whitespace/conflict markers |

> **Note:** `S7-PA02` (PR `#206`) adds the backend `PATCH /alerts/rules/{id}`, `GET`/`PATCH /alerts/preferences`, and `GET /alerts/events` routes; `AlertsPage.tsx` handles `404`/`405` gracefully until PR `#206` is merged to `dev`.
