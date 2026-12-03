# S7-NI01 Evidence: Alerts Page with Real Data and Notification Indicator

- **Task ID:** `S7-NI01`
- **Issue:** `#98` (`[Sprint 7] [S7-NI01] Alerts page with real data and notification indicator`)
- **Sprint:** Sprint 7: Production Hardening, Observability & RC Gate
- **Owner:** Nilisha (`@NilishaBhole`)
- **Secondary Reviewer:** Payal (`@payalmude14-star`)
- **Feature Branch:** `feature/s7-ni01` (branched from `origin/dev` SHA `786d8faf4c4624fb829314c63fe4bc79a24b8856`; updated with `origin/dev` SHA `a83e7fa68d0d80b816fc489fa96979a91935ec61` including `S7-PA02` merge commit `870f94958f8d5f0e51666982b92ecec5ac06aa87`)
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
  - Confirmed-unsupported rule `PATCH` (`404`/`405`) handling (`rulePatchUnavailable` state): disables `Pause`/`Resume` and `Edit` buttons, closes any active edit form, preserves displayed server rule state without fabricating updates, avoids repeat `PATCH` requests until `Refresh`/reload, renders an accessible `role="status"` (`aria-live="polite"`) endpoint-unavailable banner (`alerts-rule-patch-unavailable`), and keeps `401`/`403`/`409`/`422`/`500`/network failures routed to `alerts-action-error` with controls still usable.
  - Persisted notification delivery channel preferences (`GET` / `PATCH /api/v1/alerts/preferences` for `in_app_enabled`, `push_enabled`, `email_enabled`) with graceful `404`/`405` fallback if an unpatched backend is connected.
  - Deduplicated evaluated alert events history (`GET /api/v1/alerts/events`) with rule filtering (`rule_id`), empty state, and graceful `404`/`405` fallback.
  - Preserved `ANALYTICAL` `CapabilityBanner`, `LoadingState`, `EmptyState`, `ErrorState`, and `Retry` flows.
- `frontend-react/src/components/LocalApplicationShell.tsx` & `frontend-react/src/components/LocalApplication.css` — Added live header notification indicator (`nav-notification-indicator`) and sidebar `Smart Alerts` unread count badge (`sidebar-alerts-unread-badge`) with light/dark theme tokens, settle delay avoiding SQLite session-refresh contention, and automatic reset on sign-out.
- `frontend-react/src/components/AppShell.tsx` — Subscribed `Smart Alerts` nav link to the unread notification indicator (`appshell-alerts-unread-badge`).
- `frontend-react/src/pages/AlertsPage.test.tsx`, `frontend-react/src/services/platformApi.test.ts`, `frontend-react/src/components/AppShell.test.tsx` — Added unit and integration/contract tests covering reload persistence, rule patch, preferences, events, shell notification indicator sync/reset on sign-out, `404`/`403` handling, `Authorization: Bearer` headers across all alerts endpoints, and regression coverage for HTTP `404`/`405` unsupported rule `PATCH` detection, control disabling, non-misclassification of `401`/`403`/`409`/`422`/`500`/network failures, and recovery on `Refresh`.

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

## 3. Review Resolution & Verification Commands (`2026-12-03`)

### Payal's Review Findings Addressed (`PR #218`)
1. **S7-PA02 Dependency Resolved:** Confirmed PR `#206` (`feature/s7-pa02`) merged into `dev` (`870f94958f8d5f0e51666982b92ecec5ac06aa87`) and present in `origin/dev` (`a83e7fa68d0d80b816fc489fa96979a91935ec61`), exposing `PATCH /api/v1/alerts/rules/{rule_id}`, `GET /api/v1/alerts/preferences`, `PATCH /api/v1/alerts/preferences`, and `GET /api/v1/alerts/events` in `backend/app/routers/alerts.py`. Merged latest `origin/dev` into `feature/s7-ni01` cleanly.
2. **Unsupported `PATCH` (`404`/`405`) Handling in `AlertsPage.tsx`:** On `404` or `405` from `updateAlertRule` (Pause/Resume or Edit), sets `rulePatchUnavailable = true`, closes any active rule edit form, preserves displayed server rule state, disables `Pause`/`Resume` and `Edit` buttons without repeated `PATCH` calls, renders accessible `role="status"` (`aria-live="polite"`, `data-testid="alerts-rule-patch-unavailable"`) notice, resets on `Refresh`/reload, and routes `401`/`403`/`409`/`422`/`500`/network errors to `alerts-action-error` without misclassifying them as endpoint-unavailable.
3. **Regression Tests in `AlertsPage.test.tsx`:** Added 4 new tests covering `404` on Pause/Resume `PATCH`, `405` on Edit `PATCH` + `Refresh` recovery, distinction from `401`/`403`/`409`/`422`/`500`/`API_UNAVAILABLE` on both Pause/Resume and Edit, and end-to-end `default platformApi` HTTP `405` propagation with Bearer authentication.

### Verification Commands & Results

Executed from clean `feature/s7-ni01` worktree after syncing `origin/dev` (`a83e7fa`) and applying final edits:

| Check | Command | Outcome | Notes |
|---|---|---|---|
| **TypeScript Type Check** | `node node_modules/typescript/bin/tsc --noEmit` | **PASS** (`exit 0`) | Zero type errors |
| **Focused `AlertsPage` Tests** | `.\node_modules\.bin\react-scripts.cmd test --watchAll=false --testMatch="**/src/pages/AlertsPage.test.tsx" --verbose` | **PASS** (`1/1` suite, `12/12` tests, `14.241 s`) | Includes 4 new `404`/`405` `PATCH` regression tests |
| **API & Shell Regressions** | `.\node_modules\.bin\react-scripts.cmd test --watchAll=false --testMatch="**/{services/platformApi,components/AppShell,App.journey}.test.{ts,tsx}" --verbose` | **PASS** (`3/3` suites, `26/26` tests, `38.819 s`) | Verifies `platformApi`, `AppShell`, and journey flows |
| **Full React Test Suite** | `.\node_modules\.bin\react-scripts.cmd test --watchAll=false --testMatch="**/src/**/*.test.{ts,tsx}" --maxWorkers=2` | **PASS** (`49/49` suites, `959/959` tests, `137.784 s`) | Passed cleanly with `--maxWorkers=2` *(unthrottled default workers timed out on 5 `App.s2.journey.test.tsx` cases under CPU contention)* |
| **Production Build** | `npm.cmd run build` | **PASS** (`exit 0`) | Compiled `285.22 kB` JS, `7.32 kB` CSS (gzip) |
| **Playwright E2E** | `npx.cmd playwright test` | **PASS** (`2/2` tests, `2.0 m`) | Fixture provider primary journey & auth guard (`e2e-1-core-journey.spec.ts`) |
| **Backend `S7-PA02` & Auth Matrix** | `pytest tests/unit/test_s7_pa02_alerts.py tests/unit/test_s7_pa01_alert_service.py tests/security/test_s8_li01_auth_matrix.py -q --no-cov` | **PASS** (`257 passed`, `142.80 s`) | Executed against merged `origin/dev` backend in `feature/s7-ni01` |
| **Backend Router Contract Check** | Ephemeral FastAPI `TestClient` against `app.main:create_app` (SQLite + JWT Bearer) | **PASS** (`exit 0`) | Verified `POST /rules`, `PATCH /rules/{id}` (pause/edit/resume `200`), `GET`/`PATCH /preferences` (`200`), `GET /events` (`200`), missing/cross-user `PATCH` (`404`), and anonymous `PATCH` (`401`) |

- **Not re-run locally:** PostgreSQL Docker container integration suite (verified via GitHub Actions `Pytest Postgres` workflow) and live Edge screenshot recapture (existing 4 screenshots remain representative of supported `S7-PA02` rendering).
