# S8-NI01 Evidence — Accessibility and Responsive Sweep

## Task and status

- Issue: [#109 — S8-NI01](https://github.com/Mrugankkakade17-svg/Finex/issues/109)
- Task: S8-NI01, Sprint 8
- Verified issue owner: Nilisha (`@NilishaBhole`)
- Required independent reviewer: Payal
- Base branch and SHA: `dev` at `786d8faf4c4624fb829314c63fe4bc79a24b8856`
- Work branch: `feature/s8-ni01`
- Pull request: [PR #217 — feat(s8-ni01): accessibility and responsive UI sweep](https://github.com/Mrugankkakade17-svg/Finex/pull/217)
- Initial implementation commit: `1d6c56b64b606294b1645c7069ce0568b78e499f`
- Acceptance: **pending independent review & human signoff** — local frontend, Playwright, backend Ruff, and non-Postgres backend pytest checks pass; local `@pytest.mark.postgres` (`31` tests) remained deselected without Docker/PostgreSQL on this host; Payal (`@payalmude14-star`) review and Nilisha/Payal human checklist signoff remain pending.

The live issue still assigns Nilisha and names Payal as secondary reviewer. No ownership or reviewer fields were changed. The Updated Assignments PDF contains no replacement assignment for S8-NI01. This evidence was prepared by Codex and updated after follow-up verification; it is not a human signature from Nilisha or Payal.

## Source documents and scope

- `FinEx_Master_Product_Design_Delivery_Handbook_v9.1.pdf`, especially UI states, accessibility, responsive checks and release evidence requirements.
- `FinEx Final Implementation Plan.pdf`, page 19, S8-NI01 row: accessibility, responsive and loading/empty/error sweep; Nilisha owner, Payal reviewer; checklist signed.
- `FinEx Final Implementation Plan - Updated Assignments.pdf`, checked for changes to the S8-NI01 assignment.
- Repository route definitions: `frontend-react/src/App.tsx`.
- React quality workflow: `.github/workflows/frontend-react-quality.yml`.
- React E2E workflow and configuration: `.github/workflows/frontend-react-e2e.yml`, `frontend-react/playwright.config.ts`.
- Current application setup and trust boundary: `frontend-react/README.md` and repository `README.md`.

Implementation is limited to shared React accessibility and responsive behavior. No API routes, service methods, DTOs, persistence, authorization logic or database schema were changed. No migration is required.

## Route and screen inventory

All active routes below are declared in `App.tsx`. The shared local shell provides the header, quick links, navigation, skip link, main landmark, theme control and footer. The local application guard wraps active feature routes except login; the three `/pilot/*` routes are compatibility flows. Route-level tests listed below are pre-existing unless marked S8-NI01.

| Route | Screen component | Data/loading and state boundary | Existing test coverage |
|---|---|---|---|
| `/login` | `LocalLoginPage` or `RealAccountLoginPage` when opt-in real auth is enabled | Local persona service or auth service; busy, failure and success feedback | `App.local`, `App.journey`, `RealAccountLoginPage` |
| `/onboarding` | `LocalOnboardingPage` | `LocalSessionContext` / `LocalApplicationClient`; guarded session, consent/profile validation and save feedback | `App.local`, `App.journey`, `App.s2.journey` |
| `/consent` | Redirect to `/onboarding#consent` | Alias only; no independent data state | Journey tests |
| `/dashboard` | `LocalDashboardPage` | Displays server-confirmed saved onboarding state; guard handles loading and access failure | `App.local`, `App.journey` |
| `/risk` | `LocalRiskPage` | Local S2 risk models/client and guarded session; loading, validation and failure handling | `App.s2`, `App.s2.journey`, `App.s2.http` |
| `/portfolio` | `LocalPortfolioPage` | Local S2 client and portfolio API; guarded session, load and action states | `App.s2`, `App.s2.journey`, `App.s2.http` |
| `/market` | `MarketPage` | `marketService`; search, quote freshness/unavailable states and recovery | `MarketPage`, `App.s2.journey` |
| `/watchlist` | `WatchlistPage` | `marketService`; loading, empty, error and quote freshness states | `WatchlistPage`, `App.s2.journey` |
| `/paper-trading` | `PaperTradingPage` | `apiClient` and auth session; loading, empty account/ledger, errors and order feedback | `PaperTradingPage`, `App.s2.journey`, `App.s2.http` |
| `/goals` | `GoalsPage` | `apiClient` / platform API; loading, empty, error, validation and save behavior | `GoalsPage`, `App.journey` |
| `/spending` | `SpendingPage` | `apiClient` / platform API; loading, import/validation, error and empty transaction states | `SpendingPage` |
| `/learning` | `LearningPage` | `learningApi`; asynchronous module load, completion and error feedback | `LearningPage` |
| `/quiz/:id` | `QuizPage` | `learningApi`; quiz validation, results and unavailable item behavior | `QuizPage` |
| `/chat` | `ChatPage` | `apiClient` / platform token; send/loading, response and error feedback | `ChatPage` |
| `/alerts` | `AlertsPage` | Platform API; loading, empty, errors, retry, rule validation and success feedback | `AlertsPage` |
| `/ops` | `OpsPage` | Platform API; preflight/load and unavailable/error states | `OpsPage` |
| `/release` | `ReleasePage` | `apiClient`; live status, error and refresh behavior | `ReleasePage` |
| `/suitability` | `SuitabilityPage` | `suitabilityService`; input validation, load failure, capability and chart/table alternatives | `SuitabilityPage` |
| `/digital-twin` | `DigitalTwinPage` | Platform API and local session token; loading, unavailable/error and simulated output states | `DigitalTwinPage`, `App.digitalTwin` |
| `/pilot/consent` | `ConsentPage` | Compatibility onboarding contract and browser journey storage; validation and submission feedback | `ConsentPage` |
| `/pilot/onboarding` | `OnboardingPage` | Compatibility onboarding contract and browser journey storage; field errors and success | `OnboardingPage` |
| `/pilot/risk` | `RiskPage` | Compatibility risk contract and browser journey storage; loading, validation, retry and result | `RiskPage` |
| `/` and `*` | Redirect to `/login` | Navigation only | `App.local`, `App.journey` |

`DashboardPage`, `PortfolioPage`, `LoginPage`, `SimulationsPage` and `RetirementPage` exist in the source tree but are not wired to an `App.tsx` route at this base. Their files were not treated as active routes for this inventory. Existing regression tests for them remain included in the React suite.

## Changes made

- Added a global visible `:focus-visible` treatment, a forced-colors outline and a reduced-motion fallback. Removed the global horizontal overflow clip so real overflow is observable instead of silently hidden.
- Added higher-contrast semantic link/action color tokens; darkened the light-theme violet, local eyebrow labels and savings-card figures where the browser audit found low contrast. Primary action text remains readable in light and dark themes.
- Added narrow-width shell/card/shared-state spacing and retained 44px minimum control height for local-app links and buttons.
- Changed route-change focus from a possibly non-focusable page heading to the main landmark. Converted the hero CTA from a clickable `span` to a real link; the illustrative visual is decorative and no longer pointer-clickable.
- Gave `EmptyState` a named group with its message associated as its description. Removed the redundant explicit live-region attribute from the native `role="status"` loading state.
- Added a dark-theme error-card palette (`SharedStates.css`), dark-theme `.fx-capability-banner` surface/border tokens, and AA `--status-success` / `--status-warning` / `--status-error` contrast tokens across light and dark themes (`index.css`).
- Stabilized the Playwright E2E accessibility and screenshot spec (`e2e/s8-ni01-responsive.spec.ts`) after GitHub Actions run `46948901390` detected a race where `axe-core` ran before `.gme-hero__content`'s `fadeInUp` opacity animation settled; now polls until `.gme-hero__content`, `.local-card`, and `#local-navigation` reach `opacity === '1'` and resets `window.scrollTo(0, 0)` before full-page captures.

No focus trap or dialog behavior was added because the active route inventory has no modal dialog flow requiring one. Native links, buttons and form controls remain the interaction primitives.

## State and accessibility checklist

| Requirement | Route/component | Verification | Result | Evidence / notes |
|---|---|---|---|---|
| Semantic loading announcement and busy state | `LoadingState` | Shared-state unit test | PASS | Test asserts `role=status`, `aria-busy=true`, title and message. Native status semantics supply polite announcement. |
| Empty state has an accessible name and description | `EmptyState` | Shared-state unit test | PASS | Test asserts named group, accessible description and usable action callback. |
| Error state is announced and retry action is wired | `ErrorState` | Shared-state unit test | PASS | Test asserts alert, readable message, code and retry callback. |
| Error card remains readable in dark theme | `SharedStates.css` | Production build | PASS (compiled) | Palette uses explicit dark-theme foreground/background. Screenshot/contrast inspection remains pending. |
| Main landmark receives focus after navigation | `LocalApplicationShell` | New `LocalApplicationShell.a11y.test.tsx` | PASS | Verifies initial focus remains at the document start for the skip link, navigation collapses and focus moves to `main` after route selection. |
| Skip link and navigation respond to keyboard | Login shell | New Playwright spec | PASS | Chromium run verifies the skip link is first in the tab order, activates it, opens the mobile menu, navigates, closes the menu and focuses `main`. Initial mount focus was adjusted after the first browser run exposed that it skipped the skip link. |
| Responsive shell at 320, 360, 390, 768, 1024, 1280 and 1440px | Login shell | New Playwright spec checks document/body scroll width and menu visibility | PASS | Chromium run passed at all seven widths; screenshots are stored under `docs/evidence/images/`. |
| Field validation, permission and success states | Existing route forms and `LocalApplicationGuard` | Existing React regression suite | PASS for covered component tests | Full React suite passed; this does not substitute for end-to-end server authorization tests. |
| Market freshness/unavailable state | Market and watchlist | Existing page tests | PASS for unit tests | Existing provider freshness contract and unavailable responses are asserted by page tests. |
| Automated accessibility audit | Login shell | Playwright `axe-core` 4.13.0, WCAG 2.2 A/AA tags, light and dark themes | PASS (route-scoped) | 0 axe violations after waiting for the theme transition. The initial audit identified low-contrast hero/local eyebrow text and savings-card labels; those colors were adjusted and the audit passed again. Other routes were not included. |
| Accessible contrast across every route and theme | All active routes | Targeted axe audit on login, token checks in both themes, source review | PARTIAL | Login screen passes axe in light and dark. Full route-by-route contrast scanning remains pending. |
| New shared text/indicator color tokens | `index.css` | Relative-luminance calculation and Playwright checks in both themes | PASS (shared tokens) | Browser assertions verify shared link and action text tokens reach at least 4.5:1 in light and dark themes. Calculated: light link 7.30:1, light action 6.23:1, dark link 9.82:1, dark action 6.43:1; light focus violet 5.80:1 and dark focus 6.45:1. Savings-card label/gain/goal tokens reach 5.80:1, 4.98:1 and 5.04:1 against the card surface. This does not cover every page element. |
| Dialog/menu focus trap and Escape handling | Active routes | Route inventory | N/A | No modal dialog flow is present in the active route inventory; responsive navigation is a collapsible sidebar, not a modal. |

## Tests and quality commands

The React test dependencies were initially exposed through a junction into the original checkout. The default Windows Jest discovery reported zero matches for all 117 checked files. A source-root/test-pattern override made Jest run the complete tracked React test set without changing the package configuration.

| Gate | Command / environment | Result | Output |
|---|---|---|---|
| React unit tests | `npm test -- --watchAll=false --runInBand --roots=src --testMatch=**/*.test.tsx --testPathIgnorePatterns=(?!)`; Node `v22.19.0`, npm `11.6.0`, `CI=true` | PASS | 34 suites passed; 268 tests passed; 0 snapshots; 134.746s; exit 0. |
| Default React test command | `npm test -- --watchAll=false` | FAIL (worktree path discovery) | Jest exited 1 on this Windows `.codex` worktree path (`C:/Users/ASUS\.codex/...`, 117 files ignored, 0 matched); Ubuntu GitHub Actions `React Quality Gates` runs `npm test -- --watchAll=false` cleanly (`PASS`). |
| TypeScript | `node ./node_modules/typescript/bin/tsc --noEmit` | PASS | No diagnostics; exit 0. |
| Lockfile repair | `npm install --package-lock-only --ignore-scripts --no-audit --no-fund`; Node `24.22.3`, npm `10.9.3` | PASS | npm added only the missing nested optional peer `tailwindcss/node_modules/yaml@2.9.1` (17 lockfile lines); `package.json` and unrelated dependency versions were unchanged. |
| Locked React dependency install | `npm ci --package-lock=true --cache ./.npm-cache --no-audit --no-fund`; Node `24.22.3`, npm `10.9.3`, `CI=true` | PASS | Added 1,383 locked packages. The cache was worktree-local and removed after verification. |
| React production build | `npm run build`; Node `v22.19.0`, `CI=true` | PASS | Compiled successfully; JS `275.22 kB` gzip and CSS `7.69 kB` gzip; exit 0. |
| Playwright E2E | `npx playwright test`; Node `v22.19.0`, `CI=true`; Chromium | PASS | `5 passed (1.1m)`, including two fixture journey regressions, keyboard/route focus, seven viewport widths (`scrollTo(0, 0)`), reduced motion, shared contrast tokens, and `axe-core` WCAG 2.2 A/AA audits in both themes; exit 0. |
| Backend Ruff | `backend\.venv\Scripts\python.exe -m ruff check . ../scripts/serve-s1-web-probe.py` & `ruff format --check . ../scripts/serve-s1-web-probe.py`; Python `3.13.17` | PASS | `All checks passed!` (exit `0`); `486 files already formatted` (exit `0`). |
| Backend pytest (non-Postgres) | `backend\.venv\Scripts\python.exe -m pytest -m "not postgres" -q`; Python `3.13.17` | PASS (non-Postgres suite) | `4165 passed, 4 skipped, 31 deselected, 2 xfailed, 2 xpassed`, total coverage `83.69%` in `907.31s`; exit `0`. |
| Backend pytest (`postgres`) | `pytest -m postgres` | NOT RUN / BLOCKED locally | `31` `@pytest.mark.postgres` tests deselected because Docker Desktop daemon and PostgreSQL (`127.0.0.1:5432`) were unavailable on this host. |
| Migrations | No schema/backend files changed | N/A | No database migration is applicable. |
| Secret scan | Repository workflow/config inspection and changed-file review | PARTIAL | No dedicated local secret-scan command was identified. No environment or secret file is in the change set; no automated secret scan is claimed. |
| GitHub Actions (prior HEAD `1d6c56b6`) | `React Quality Gates`, `R0-S2 Release Evidence`, `S1 UAT Evidence`, `React E2E Tests` | PARTIAL (pre-fix) | `17/18` check-runs passed; `pull_request` `React E2E Tests` (`46948901390`) failed due to the `fadeInUp` race now fixed in `e2e/s8-ni01-responsive.spec.ts`. `Backend Quality Gates` / `Backend Postgres Tests` do not trigger on frontend/docs-only paths. CI re-runs on the follow-up commit. |

## Persistence, API, isolation and release checks

- Routes, API client methods, request/response shapes and storage behavior were not modified.
- No backend authorization or repository code was modified. Existing client tests and the full non-Postgres backend pytest suite (`4165 passed, 4 skipped, 31 deselected, 2 xfailed, 2 xpassed`, coverage `83.69%`, Python `3.13.17`) passed, while `@pytest.mark.postgres` (`31` tests) remained deselected locally because Docker/PostgreSQL was unavailable on this host.
- Migration applicability: N/A; no schema or migration file changed.
- Environment variables: none added or changed.
- Screenshots: genuine Chromium captures from the final passing run are saved under `docs/evidence/images/`: `login-320px.png`, `login-360px.png`, `login-390px.png`, `login-768px.png`, `login-1024px.png`, `login-1280px.png`, `login-1440px.png`, and `navigation-open-320px.png`.
- Known validation gap: axe audit was run on the login shell in both themes, not every active route; local `@pytest.mark.postgres` tests (`31` deselected) require Docker/pgvector (`pg16`) and are path-filtered out of CI when no backend files change.

## Review and signature

- Implementation checklist: **prepared, not signed by the assigned human owner**.
- Nilisha ownership: retained on issue #109; no reassignment.
- Payal independent review: **requested and pending** on PR `#217` (`@payalmude14-star`).
- PR URL: https://github.com/Mrugankkakade17-svg/Finex/pull/217 (`feature/s8-ni01` -> `dev`).

This record does not assert S8-NI01 final signoff. It records the verified implementation and test results; independent peer review and human checklist signoff remain pending.
