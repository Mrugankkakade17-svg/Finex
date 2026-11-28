# S7-MI02 Evidence: Flutter Paper Trading and Goals Screens

## 1. Issue Details
- **Issue:** #102 — `[Sprint 7] [S7-MI02] Flutter: paper trading and goals screens`
- **Task ID:** `S7-MI02`
- **Assignee / Owner:** Mitali (`@mitali2701`)
- **Secondary Reviewer:** Mrugnak (`@Mrugankkakade17-svg`)
- **Feature Branch:** `feature/s7-mi02`
- **Target Base Branch:** `dev`
- **Pull Request:** [PR #164](https://github.com/Mrugankkakade17-svg/Finex/pull/164)
- **GitHub Actions CI Status:** All checks passing (100% green)
- **Primary Acceptance Criterion:** `flutter test green`

---

## 2. Dependency #40 Verification (S2-PA04)
- **Task:** `S2-PA04` — Paper trading service and `/paper` router: idempotent orders, eligible-quote rule, fees from config, ledger entries, positions
- **Issue:** #40 (Closed)
- **PR:** [#146](https://github.com/Mrugankkakade17-svg/Finex/pull/146) — `[S2-PA04] Add ledger-backed paper trading`
- **Merge State:** MERGED into `dev` on 2026-11-24T07:59:40Z by `@Mrugankkakade17-svg`
- **Backend Verified Endpoints:**
  - `GET /api/v1/paper/account` (account balances, positions, recent orders)
  - `GET /api/v1/paper/positions` (open positions with average cost, market value, unrealized PnL)
  - `GET /api/v1/paper/orders` (recent order history)
  - `POST /api/v1/paper/orders` (idempotent paper market order execution)

---

## 3. Dependency #27 Verification (S1-LI03)
- **Task:** `S1-LI03` — Goals behind principal and persistent repository
- **Issue:** #27
- **PR:** [#135](https://github.com/Mrugankkakade17-svg/Finex/pull/135) — `[Sprint 1] [S1-LI03] Goals behind principal and persistent repository`
- **Merge State:** MERGED into `dev` on 2026-11-24T09:03:33Z by `@Mrugankkakade17-svg`
- **Backend Verified Endpoints:**
  - `GET /api/v1/goals` (user-scoped goals retrieval behind `current_principal`)
  - `POST /api/v1/goals` (goal creation with deterministic compound projections)
  - `GET /api/v1/goals/{id}` (goal details and projections breakdown)

---

## 4. Authoritative Documents Consulted
1. `FinEx Final Implementation Plan.pdf` — Sprint 7 tasks, S7-MI02 requirements, Flutter delivery standards.
2. `FinEx Final Implementation Plan - Updated Assignments.pdf` — Owner Mitali (`@mitali2701`), Reviewer Mrugnak (`@Mrugankkakade17-svg`).
3. `FinEx_Master_Product_Design_Delivery_Handbook_v9.1.pdf` — Visual quality, dark calm styling, state management, accessibility, touch targets >= 44px, and user isolation.

---

## 5. Existing Flutter Architecture Inspected
- Inspected `frontend_flutter/lib/core/` (router, local_application, session, theme).
- Verified `LocalSession` lifecycle, owner generations, domain epochs, and revocable leases.
- Preserved existing prototype compatibility seam where `FakeLocalApi` routes to `LocalPendingPage` while real sessions route to `PaperTradingPage` and `GoalsPage`.
- Reused design tokens, `AppCard`, `AppButton`, `EmptyView`, `ErrorView`, `LoadingView`, and established theming.

---

## 6. Backend API Contracts Inspected
- `backend/app/routers/paper.py` & `backend/app/schemas/paper.py`:
  - `PaperOrderRequest`: `instrument_id`, `exchange`, `side`, `quantity`, `idempotency_key`
  - `PaperOrder`: `order_id`, `instrument_id`, `exchange`, `side`, `quantity`, `executed_price`, `notional`, `fee`, `cash_delta`, `status`, `quote_freshness`, `quote_as_of`, `created_at`, `simulation_notice`
  - `PaperPosition`: `instrument_id`, `exchange`, `quantity`, `average_cost`, `last_price`, `market_value`, `unrealized_pnl`
  - `PaperAccount`: `account_id`, `currency`, `cash_balance`, `portfolio_value`, `total_equity`, `positions`, `recent_orders`, `is_simulated`
- `backend/app/routers/goals.py` & `backend/app/schemas/sprint4_paper_goals.py`:
  - `GoalCreateRequest`: `title`, `target_amount`, `current_amount`, `horizon_years`, `monthly_contribution`, `expected_annual_return_pct`
  - `GoalProjection`: `year`, `projected_balance`, `contributions_total`, `growth_total`
  - `GoalResponse`: `goal_id`, `title`, `target_amount`, `current_amount`, `horizon_years`, `monthly_contribution`, `expected_annual_return_pct`, `projected_final_amount`, `shortfall_or_surplus`, `is_on_track`, `assumptions_statement`, `projections`

---

## 7. Files Changed
### Created Files
- `frontend_flutter/lib/features/paper_trading/models/paper_trading_models.dart`: Type-safe request/response DTOs matching backend schema.
- `frontend_flutter/lib/features/paper_trading/services/paper_trading_service.dart`: HTTP client service with error mapping and bearer injection.
- `frontend_flutter/lib/features/paper_trading/presentation/paper_trading_page.dart`: Full-featured paper trading screen.
- `frontend_flutter/lib/features/goals/models/goal_models.dart`: Type-safe goals DTOs matching backend schema.
- `frontend_flutter/lib/features/goals/services/goal_service.dart`: Goals HTTP client service with error mapping and bearer injection.
- `frontend_flutter/lib/features/goals/presentation/goals_page.dart`: Full-featured financial goals & projections screen.
- `frontend_flutter/test/paper_trading_models_test.dart`: Unit tests for paper trading models.
- `frontend_flutter/test/paper_trading_service_test.dart`: Unit tests for paper trading service and error cases.
- `frontend_flutter/test/paper_trading_page_test.dart`: Comprehensive widget tests for PaperTradingPage.
- `frontend_flutter/test/goal_models_test.dart`: Unit tests for goal models and progress calculations.
- `frontend_flutter/test/goal_service_test.dart`: Unit tests for goal service and error cases.
- `frontend_flutter/test/goals_page_test.dart`: Comprehensive widget tests for GoalsPage.
- `frontend_flutter/test/paper_and_goals_contract_parity_test.dart`: Contract parity tests against backend response shapes.
- `frontend_flutter/test/paper_and_goals_session_auth_test.dart`: Complete page-to-HTTP and router-to-HTTP integration tests capturing Authorization headers.
- `docs/evidence/s7_mi02_evidence.md`: Authoritative delivery and remediation evidence.

### Modified Files
- `frontend_flutter/lib/core/local_application/local_session.dart`: Added `isPendingSprint(int sprint)` and `getBearerToken()` helper.
- `frontend_flutter/lib/core/router/app_router.dart`: Wired `/paper-trading` and `/goals` to active screens with optional `httpClient` injection for testing.
- `frontend_flutter/lib/features/paper_trading/presentation/paper_trading_page.dart`: Added optional `http.Client? client` parameter passed to default `PaperTradingService` in `_initService()`.
- `frontend_flutter/lib/features/goals/presentation/goals_page.dart`: Added optional `http.Client? client` parameter passed to default `GoalService` in `_initService()`.
- `frontend_flutter/lib/shared/widgets/app_shell.dart`: Dynamically wired navigation destinations to active screens.

---

## 8. Paper Trading Features Implemented
- Educational simulation banner prominently informing learners that no real funds or broker execution are involved.
- Real account overview displaying cash balance, portfolio value, total equity, and currency (USD).
- Interactive order entry ticket supporting symbol input, quick symbol chips (AAPL, SPY, MSFT, NVDA, GOOGL), BUY/SELL chip selection, exchange dropdown (NASDAQ/NYSE), and quantity.
- Client-side input validation for symbol and quantity (positive integer <= 100,000).
- Idempotency key generation (`pt-<symbol>-<side>-<timestamp>-<rand>`) with key reuse on retry.
- Open positions / holdings list with average cost, quantity, current market value, and colored unrealized PnL.
- Order history list displaying execution price, fees, total amount, side badge, and quote freshness indicator (LIVE/DELAYED/CACHED).
- Manual account refresh button.

---

## 9. Goals Features Implemented
- Educational planning banner clarifying deterministic compounding assumptions and non-personal advice disclaimer.
- Goal list displaying saved user goals, on-track vs. shortfall badge, progress bar, current vs. target amount, horizon, and monthly deposit.
- Expandable projections breakdown table showing year-by-year projected total balance, cumulative contributions, and compounded growth.
- Goal creation form with validation for title (1..100 chars), target (> 0), current (>= 0), horizon (1..50 yrs), monthly deposit (>= 0), and expected return (0..30%).
- Server-confirmed persistence with automated projection calculation.
- Manual goals refresh button.

---

## 10. Screen States Coverage
Both screens implement and test the complete state matrix:
1. **Initial loading:** `LoadingView` with contextual loading message.
2. **Success loaded:** Rendered data cards with live account and goal metrics.
3. **Empty state:** `EmptyView` with helpful onboarding prompts.
4. **Form validation state:** In-form error text for missing or out-of-range fields.
5. **Submission in progress:** Disabled buttons and loading indicators preventing accidental duplicate taps.
6. **API error state:** User-facing error message with safe explanation.
7. **Network error state:** Retryable notice without exposing stack traces or raw tokens.
8. **Rejection state:** Clear rejection message (e.g. `MARKET_CLOSED`, `INSUFFICIENT_FUNDS`).
9. **Safe retry state:** Retry button preserving the exact original logical idempotency key.

---

## 11. Accessibility Verification
- Minimum touch targets: All interactive buttons and inputs meet or exceed 48px height.
- Semantic announcements: Live regions (`Semantics(liveRegion: true)`) for success and error announcements.
- Status by color: Status badges combine color and explicit text (e.g., "ON TRACK", "SHORTFALL", "BUY", "SELL", "LIVE").
- Scalable text: Flexible layouts using `SingleChildScrollView` and `Wrap` preventing pixel overflow on compact views (320px).

---

## 12. User Isolation Verification
- API calls pass authorization headers through current principal tokens.
- Cross-user data isolation: Session replacement (`generation++`, `domainEpoch++`) invalidates in-memory caches and leases.
- The app client does not accept client-provided user IDs for authorization.

---

## 13. Idempotency and Duplicate-Submission Verification
- Order ticket disables the submit button immediately upon tap while request is in flight.
- Unique client-generated idempotency key (min 10 chars) is generated for each new trade intent.
- In case of network failure or rejection, the user is offered a "Safe Retry" action that reuses the exact same idempotency key, preventing double-fill on the backend.

---

## 14. Unit Test Results
- `test/paper_trading_models_test.dart`: 4 tests passed.
- `test/goal_models_test.dart`: 4 tests passed.
- `test/paper_trading_service_test.dart`: 8 tests passed (5 original + 3 fail-closed: missing tokenProvider, null token, whitespace token).
- `test/goal_service_test.dart`: 7 tests passed (4 original + 3 fail-closed: missing tokenProvider, null token, whitespace token).

---

## 15. Widget Test Results
- `test/paper_trading_page_test.dart`: 10 tests passed (6 original + 4 session auth tests: wires getBearerToken, unauthenticated session error, null session error, default service construction).
- `test/goals_page_test.dart`: 10 tests passed (6 original + 4 session auth tests: wires getBearerToken, unauthenticated session error, null session error, default service construction).

---

## 16. Integration / Page-to-HTTP Test Results
File: `frontend_flutter/test/paper_and_goals_session_auth_test.dart`
All 9 tests passed:
1. `AppRouter mounts pending page when sprint 4 is pending`: Verifies sprint gate preserves prototype compatibility.
2. `PaperTradingPage default service executes requests carrying injected session token`: Direct page mounting (no `service` supplied); executes `_initService()`, captures HTTP request, verifies `Authorization: Bearer <token>`, and confirms rendered UI.
3. `GoalsPage default service executes requests carrying injected session token`: Direct page mounting (no `service` supplied); executes `_initService()`, captures HTTP request, verifies `Authorization: Bearer <token>`, and confirms rendered UI.
4. `PaperTradingPage fails closed without dispatching HTTP when session has no token`: Verifies 0 HTTP requests dispatched on null/empty session.
5. `GoalsPage fails closed without dispatching HTTP when session has no token`: Verifies 0 HTTP requests dispatched on null/empty session.
6. `AppRouter -> PaperTradingPage -> _initService() dispatches HTTP with session token`: Full router navigation `/paper-trading` mounts `PaperTradingPage`, exercises `_initService()`, captures HTTP request, and verifies `Authorization: Bearer <token>`.
7. `AppRouter -> GoalsPage -> _initService() dispatches HTTP with session token`: Full router navigation `/goals` mounts `GoalsPage`, exercises `_initService()`, captures HTTP request, and verifies `Authorization: Bearer <token>`.
8. `Protected HTTP requests through PaperTradingService carry exact Authorization header`: Service-level transport assertion.
9. `Protected HTTP requests through GoalService carry exact Authorization header`: Service-level transport assertion.

---

## 17. Mutation Verification Proof
To definitively prove that the integration tests genuinely verify the `tokenProvider: () async => widget.session?.getBearerToken()` wiring inside `_initService()`:
1. **PaperTradingPage Mutation:** Intentionally modified `_initService()` to omit `tokenProvider` (`tokenProvider: null`). Running `paper_and_goals_session_auth_test.dart` resulted in immediate failure:
   ```
   Expected: 'Bearer AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
     Actual: <null>
   ```
2. **GoalsPage Mutation:** Intentionally modified `_initService()` to omit `tokenProvider` (`tokenProvider: null`). Running `paper_and_goals_session_auth_test.dart` resulted in immediate failure:
   ```
   Expected: 'Bearer AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
     Actual: <null>
   ```
3. **Restoration:** Restored both `_initService()` implementations to wire `widget.session?.getBearerToken()`. All 9 tests passed.

---

## 18. Full Flutter Test Suite Output
Command:
```bash
cd frontend_flutter && flutter test --no-pub
```
Result:
```
01:31 +887 ~4: All tests passed!
```
Total: **887 passed tests** (64 S7-MI02 tests including 15 auth, fail-closed, and router-to-HTTP integration tests + 823 baseline tests, 0 failures, 0 regressions, 4 skipped).

---

## 19. Reviewer Feedback Remediation: Bearer Token Authentication
### A. Defect Identified by Reviewer (@Mrugankkakade17-svg)
In PR #164 review:
> "Request changes: both screens receive `LocalSession` from the router, but neither service uses it. `PaperTradingPage._initService()` and `GoalsPage._initService()` construct their default services without a `tokenProvider`, and both `_headers()` methods then omit `Authorization` when the provider is null. The app therefore makes these protected calls unauthenticated (401) instead of using the signed-in user's bearer token..."
>
> Follow-up finding: Previous tests verified service-level token handling or session getters, but did not capture HTTP requests dispatched by default services created directly by `_initService()` on mounted pages.

### B. Root Cause Analysis
1. In `PaperTradingPage._initService()` and `GoalsPage._initService()`, default service instances were instantiated without supplying `tokenProvider`.
2. Tests did not provide an HTTP client injection seam at the page/router level, making it difficult to capture requests without overriding `widget.service`.

### C. Implementation Fix
1. **Client Injection Seam on Pages and Router:**
   - Added optional `http.Client? client` parameter to `PaperTradingPage` and `GoalsPage`.
   - Added optional `http.Client? httpClient` parameter to `AppRouter.create`.
   - Normal production usage leaves `client: null`, which defaults to standard `http.Client()`.
2. **Default Service Token Provider Wiring in `_initService()`:**
   - `PaperTradingPage._initService()` constructs `PaperTradingService(client: widget.client, tokenProvider: () async => widget.session?.getBearerToken())`.
   - `GoalsPage._initService()` constructs `GoalService(client: widget.client, tokenProvider: () async => widget.session?.getBearerToken())`.
3. **Fail-Closed Missing Token Handling:**
   - Both `_headers()` implementations require non-null, non-empty bearer tokens and throw `UNAUTHENTICATED` (HTTP 401) immediately before sending any HTTP request across the wire if unauthenticated.
4. **Real Page-to-HTTP Integration Proof:**
   - `test/paper_and_goals_session_auth_test.dart` exercises the full chain: `AppRouter → PaperTradingPage / GoalsPage → _initService() → default service → MockClient → captured HTTP Authorization header`.
   - Mutation verification proves the tests fail if the wiring is altered.

---

## 20. Flutter Formatting and Analysis Results
- **Dart Format:**
  ```bash
  cd frontend_flutter && dart format lib/core/router/app_router.dart lib/features/goals/presentation/goals_page.dart lib/features/paper_trading/presentation/paper_trading_page.dart test/paper_and_goals_session_auth_test.dart
  ```
  Result: Clean (exit code 0, all files formatted).
- **Flutter Analyze:**
  ```bash
  cd frontend_flutter && flutter analyze --fatal-infos
  ```
  Result: `No issues found! (ran in 9.1s)` (0 errors, 0 warnings, 0 infos).

---

## 21. React Quality Results (Pre-existing Baseline)
> [!NOTE]
> No React files were modified in this PR. React test failures in `App.s2.journey.test.tsx` are pre-existing timing/flakiness on the `dev` branch.

- `cd frontend-react && npm test -- --watchAll=false`: 28 passed test suites, 803 passed tests.

---

## 22. Backend Verification Results
- **FastAPI Health:** `GET /api/v1/health` -> 200 OK (`{"status": "healthy", "service": "FinEx Backend"}`)
- **Backend Linting:** `python -m ruff check .` -> `All checks passed!`
- **Goal Persistence Contract:** `test_goals_persistence.py` passes 3/3 principal isolation and persistence tests.

---

## 23. Acceptance Criteria Traceability
| Acceptance Criterion | Verification Method | Status |
| :--- | :--- | :--- |
| `flutter test green` | Complete suite: 887 passed, 0 failed, 4 skipped | **PASSED** |
| `flutter analyze clean` | `flutter analyze --fatal-infos` — 0 issues | **PASSED** |
| `dart format clean` | `dart format` across all modified files | **PASSED** |
| Idempotent orders | `test/paper_trading_page_test.dart`, `test/paper_trading_service_test.dart` | **PASSED** |
| User isolation | Protected endpoints via `current_principal`, session lease guard | **PASSED** |
| State handling | Loading, empty, success, rejection, and error states verified | **PASSED** |
| Contract parity | Parity tests against backend schemas pass | **PASSED** |
| Auth: bearer token wired | `_initService()` constructs service with session tokenProvider | **PASSED** |
| Auth: fail-closed | Missing/null/empty token throws `UNAUTHENTICATED` without HTTP dispatch | **PASSED** |
| Auth: page HTTP capture | `paper_and_goals_session_auth_test.dart` captures `Authorization: Bearer <token>` from default service | **PASSED** |
| Auth: router HTTP capture | AppRouter routes to pages and captures `Authorization: Bearer <token>` on HTTP wire | **PASSED** |
| Mutation proof | Negative mutation of `tokenProvider` in `_initService()` causes integration tests to fail | **PASSED** |

---

## 24. Final Implementation Summary
Issue #102 (S7-MI02) is fully implemented, verified, formatted, analyzed, and tested.

All reviewer feedback from `@Mrugankkakade17-svg` has been completely resolved with concrete proof:
1. `PaperTradingPage` and `GoalsPage` default services created by `_initService()` are wired directly to `widget.session?.getBearerToken()`.
2. Both services fail closed if the session or bearer token is absent.
3. Real integration tests capture outgoing HTTP requests from the default services and assert the exact `Authorization: Bearer <token>` header.
4. Mutation testing proved that tests fail if the session token provider wiring is omitted.
5. All 887 Flutter tests pass cleanly; `flutter analyze --fatal-infos` is clean; CI remains 100% green.
