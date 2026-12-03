# S8-ALL Evidence: Sprint 8 Primary Journey UAT & Tester Sign-Off

## 1. Governance, Scope, and Authority Check

- **Issue:** `#112` — `[Sprint 8] [S8-ALL] UAT on the primary journeys` (and Sprint Overview Issue `#9`)
- **Pull Request:** `#214` (`feature/s8-all` -> `dev`)
- **PR Head SHA Reviewed:** `f37fb8ed13abb7d0ba87c78861673b7e0162f88c` (after `db9ceb33` merged `dev` including `S6-PA01`/`S6-NI01`/`S7-NI03`, and `f37fb8ed` fixed `e2e-2-alert-flow.spec.ts`)
- **Live Interactive Tested Build / Commit SHA (Section 3):** `2a81dfbe94675db0da87c78861673b7e01476c47` (incorporating `8120906cb59013327b1fed5d2d67209d0c3de98e`; pre-`db9ceb33`/`f37fb8ed` merge of `dev`)
- **Assigned UAT Tester / Reviewer:** Mitali Dobale (`@mitali2701`)
- **Execution Date:** `2026-12-03`

### Official Final UAT Approvers & Delegation Audit

1. **Handbook & Governance Rules Reviewed:**
   - [`docs/FinEx_Combined_Implementation_Handbook_v1.pdf`](../FinEx_Combined_Implementation_Handbook_v1.pdf) (pp. 3, 34, 37, 38)
   - [`Sprint_Deliverables/Sprint-8_Final_Release_Handover/`](../../Sprint_Deliverables/Sprint-8_Final_Release_Handover/README.md) (`S8-UAT-01_Final_Production_UAT_Demo`, `S8-REL-01`, `S8-REL-02`, `S8-DOC-01`, `S8-PROD-01`, `S8-RET-01`)
   - Issue `#9`, Issue `#112`, PR `#214`, and [`.github/CODEOWNERS`](../../.github/CODEOWNERS)
2. **Officially Authorized UAT Approvers:**
   - **Syona (BA/UAT Lead):** *"Syona accepts user-visible behavior or records an approved exception"* and *"Coordinate full release UAT, exception decisions, help content, known limitations and release sign-off"* (Handbook pp. 3, 34, 38).
   - **Anand Sharma (Delivery & UAT Owner):** Named as `Delivery & UAT Owner: Anand` across `Sprint-8_Final_Release_Handover/*/README.md` and *"Anand Sharma persona UAT handover sign-off"* in Issue `#9`. *(Note: the static historical record `Sprint_Deliverables/Sprint-8_Final_Release_Handover/S8-UAT-01_Final_Production_UAT_Demo/evidence.md` dated `2026-11-09` predates Sprint 8 PRs and does not constitute sign-off for PR `#214`.)*
3. **Documented Alternate Approver / Delegation Process:**
   - **NONE DOCUMENTED.** Neither the Handbook, `Sprint_Deliverables/`, Issue `#9`, Issue `#112`, nor `.github/CODEOWNERS` defines an alternate final UAT approver or delegation workflow when Anand Sharma and Syona are unavailable.
   - Handbook p. 38 permits the Sprint Lead only to reorder work or approve a temporary mock contract during blockers exceeding 1 working day; it does **not** authorize waiving final Sprint 8 release UAT acceptance or signing off on behalf of Syona / Anand Sharma.
   - Accordingly, final stakeholder UAT acceptance remains **PENDING**, no delegation is assumed or fabricated, and mandatory UAT review thread `PRRT_kwDOVn-tSc6_IQ6h` remains **UNRESOLVED**.

---

## 2. Live Execution Environments & Boundaries

1. **Live FastAPI Backend (`127.0.0.1:8010`) + Isolated SQLite DBs:**
   - Command: `.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8010 --no-proxy-headers --no-access-log`
   - Settings: `APP_ENV=local`, `LOCAL_APP_ENABLED=true`, `LOCAL_SESSION_TTL_MINUTES=30`, isolated temp `LOCAL_DB_PATH`, `ALLOWED_ORIGINS=["http://127.0.0.1:3011","http://127.0.0.1:3012"]`, `ALLOW_CREDENTIALS=false`, `LLM_PROVIDER=none`, `MARKET_DATA_PROVIDER=mock`, `app_persistence="sqlite"`, runtime-generated `SECRET_KEY`.
2. **React Web Client (`127.0.0.1:3011`) against Live FastAPI:**
   - Built production SPA (`craco build`) with `REACT_APP_FINEX_API_BASE_URL=http://127.0.0.1:8010`, `REACT_APP_MARKET_MODE=api`, `REACT_APP_ONBOARDING_MODE=api`, `REACT_APP_RISK_MODE=api`, `REACT_APP_DIGITAL_TWIN_MODE=api`, `REACT_APP_RETIREMENT_MODE=api`, `REACT_APP_ENABLE_REAL_AUTH=false`. **No `fixture-server.mjs` was used in live UAT.**
3. **Flutter Client (`127.0.0.1:3012`) against Live FastAPI + Local Toolchain (`C:\src\flutter`, Flutter `3.47.0` / Dart `3.13.0`):**
   - Built compiled web target (`flutter build web --no-pub --dart-define=FINEX_API_BASE_URL=http://127.0.0.1:8010`) and exercised interactively in headless Chromium (`1280x800`) against the live FastAPI backend.
   - Also executed local `flutter analyze --no-pub --fatal-infos`, `flutter test --no-pub --concurrency=1`, and attempted `flutter build windows --debug --no-pub`.
4. **Local PostgreSQL 16 (`pgvector:pg16`) Status:**
   - Docker Desktop CLI (`29.7.2`) is installed, but the Docker Linux engine pipe (`npipe:////./pipe/dockerDesktopLinuxEngine`) was unavailable and no local `psql`/PostgreSQL server service is installed. Therefore, **live interactive PostgreSQL 16 UAT is BLOCKED locally** (automated PostgreSQL 16 integration verification relies on CI runs `47159656115` and `47152906851`).

---

## 3. Tester-Side UAT Checklist & Detailed Execution Records

> Per UAT policy: fixture-server tests (`fixture-server.mjs`) and automated CI unit/integration runs are listed separately in Section 5 and are **never** counted as live backend human/tester UAT.

### 3.1 React Web Client against Live FastAPI Backend (`127.0.0.1:3011` -> `127.0.0.1:8010`)

#### UAT-WEB-01 — Unauthenticated Guard, Local Login, Consent Decline/Accept, SQLite Draft Reload & Dashboard
- **Test case ID & journey:** `UAT-WEB-01` — Authentication guard, synthetic persona login, consent decline & accept, draft save across browser reload, completion -> `/dashboard`
- **Environment & commit SHA:** React SPA (`http://127.0.0.1:3011`) -> Live FastAPI (`http://127.0.0.1:8010`, SQLite); Windows Chromium `1440x900`; SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Clean isolated SQLite DB; synthetic persona `learner-a`, display label `"Mitali UAT Learner A"`, experience `"intermediate"`
- **Steps performed:**
  1. Navigate to `/dashboard` unauthenticated.
  2. Click `Sign in as learner-a`.
  3. On `/onboarding`, leave consent unchecked and click `Save consent choice` (explicit decline).
  4. Fill `Display label = "Mitali UAT Learner A"`, select `Intermediate`, click `Save draft`.
  5. Reload page (`page.reload()`), verify redirect to `/login` (in-memory token not persisted), sign back in as `learner-a`, verify saved label resumed from SQLite.
  6. Check `"I accept the educational notice"`, click `Save consent choice`, then click `Complete onboarding`.
- **Expected result:** Unauthenticated redirect to `/login`; decline displays `"Current notice not accepted"`; reload clears in-memory session and re-login resumes `"Mitali UAT Learner A"`; completion opens `/dashboard` showing confirmed onboarding & profile.
- **Actual result:** Unauthenticated `/dashboard` redirected to `/login`; consent decline showed `"Current notice not accepted"` (`POST /api/v1/local-onboarding/consent` `200`); `Save draft` saved (`PUT /api/v1/local-onboarding/draft` `200`); reload redirected to `/login` and re-login resumed `"Mitali UAT Learner A"`; completion navigated to `/dashboard` displaying `<h1>Welcome back, Mitali UAT Learner A</h1>`.
- **Status:** **PASS**
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/web-01-dashboard.png`](screenshots/s8_uat/web-01-dashboard.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-02 — Saved Risk Questionnaire, Partial Draft & Immutable Assessment
- **Test case ID & journey:** `UAT-WEB-02` — Risk questionnaire, draft save & immutable score generation (`/risk`)
- **Environment & commit SHA:** React SPA (`3011`) -> Live FastAPI (`8010`, SQLite); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Completed onboarding for `learner-a`; 10 server-supplied questions (`risk_questionnaire_v1`)
- **Steps performed:**
  1. Navigate via shell link `Risk profile` to `/risk`.
  2. Answer first 2 questions and click `Save answers draft`.
  3. Answer all remaining 8 questions and click `Save immutable assessment`.
- **Expected result:** `GET /api/v1/local-risk/questionnaire`, `/draft`, `/assessments?limit=2`, `PUT /draft`, and `POST /assessments` return `200`, rendering server-calculated category, scores, explanation, rules SHA-256, and history.
- **Actual result:** All 7 API calls returned `200`. Page rendered `Saved assessment · Conservative` (`Willingness 15/100`, `Capacity 25/100`, `Composite 20/100`), educational limitation copy, and saved rules SHA-256 (`9b137f50...`).
- **Status:** **PASS**
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/web-02-risk.png`](screenshots/s8_uat/web-02-risk.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-03 — Manual Portfolio CRUD, Decimal Holdings & Valuation Snapshot
- **Test case ID & journey:** `UAT-WEB-03` — Portfolio creation, holding entry & backend valuation/analytics (`/portfolio`)
- **Environment & commit SHA:** React SPA (`3011`) -> Live FastAPI (`8010`, SQLite); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Completed onboarding; portfolio `"S8 UAT Core Portfolio"`, default instrument `SYN:AAPL`, quantity `"12.500000"`, avg cost `"100.2500"`
- **Steps performed:**
  1. Click `Portfolio` in nav -> enter `"S8 UAT Core Portfolio"` -> click `Create portfolio`.
  2. Click `Open S8 UAT Core Portfolio`.
  3. Enter quantity `"12.500000"` and avg cost `"100.2500"` -> click `Add holding`.
- **Expected result:** `POST /api/v1/local-portfolios` (`201`), `POST .../holdings` (`201`), and `GET .../metrics` (`200`) display saved decimal holding and `Valuation: COMPLETE`.
- **Actual result:** Displayed `12.500000 units · average cost USD 100.2500`, `Valuation: COMPLETE · data status: CACHED`, Cost basis `1253.13`, Market value `2500.00`, Gain/loss `1246.87` (`99.50%`), and `Portfolio analytics` panel (`Current value $2,500.00`, `HHI 1.000000`; historical return/VaR marked `Unavailable`).
- **Status:** **PASS**
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/web-03-portfolio.png`](screenshots/s8_uat/web-03-portfolio.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-04 — Market Search in API Mode
- **Test case ID & journey:** `UAT-WEB-04` — Market instrument search in `REACT_APP_MARKET_MODE=api` (`/market`)
- **Environment & commit SHA:** React SPA (`3011`) -> Live FastAPI (`8010`, Databricks unconfigured -> bundled catalog fallback); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Authenticated `learner-a`, query `"AAPL"`
- **Steps performed:**
  1. Click `Market Data` in nav.
  2. Type `"AAPL"` in search input and click `Search`.
- **Expected result:** `GET /api/v1/market/instruments?query=AAPL` returns `200` and renders `"Apple Inc."`.
- **Actual result:** Backend logged Databricks connection failure (`NotImplementedError: OAuth is not supported for host $https:///`), fell back to bundled catalog, returned `200`, and React rendered `AAPL Apple Inc. NASDAQ · USD`.
- **Status:** **PASS** *(Note: Databricks warehouse fallback triggered, `DEFECT-03` telemetry latency)*
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/web-04-market.png`](screenshots/s8_uat/web-04-market.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-05 — Watchlist & Paper Trading in API Mode (Live Auth Integration Failure)
- **Test case ID & journey:** `UAT-WEB-05` — Watchlist (`/watchlist`) and Paper Trading (`/paper-trading`) against live FastAPI
- **Environment & commit SHA:** React SPA (`3011`, `REACT_APP_MARKET_MODE=api`, `REACT_APP_ENABLE_REAL_AUTH=false`) -> Live FastAPI (`8010`); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Logged in as synthetic persona `learner-a` via `/api/v1/local-auth/mock-login`
- **Steps performed:**
  1. Click `Watchlist` in nav and wait for load.
  2. Click `Paper Trading` in nav and wait for load.
- **Expected result:** Either `/watchlist` and `/paper-trading` authenticate using the active session and load live account/watchlist data, or capabilities hide/disable undelivered pages (`capabilities.watchlist=false`, `capabilities.paper_trading=false`).
- **Actual result:** Both pages attempted HTTP requests with JWT-requiring endpoints: `GET /api/v1/watchlists` returned **`401 Unauthorized`** (UI displayed `"Authorization header missing"` with `Retry`), and `GET /api/v1/paper/account` + `GET /api/v1/paper/orders?limit=20` both returned **`401 Unauthorized`**.
- **Status:** **FAIL** *(Reproduces **DEFECT-02**)*
- **Evidence:** Screenshots [`docs/evidence/screenshots/s8_uat/web-05-watchlist.png`](screenshots/s8_uat/web-05-watchlist.png), [`docs/evidence/screenshots/s8_uat/web-06-paper-trading.png`](screenshots/s8_uat/web-06-paper-trading.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-06 — Consent Withdrawal Re-lock & Two-User Cross-Persona Browser Isolation
- **Test case ID & journey:** `UAT-WEB-06` — Consent withdrawal gating & two-context isolation (`learner-a` vs `learner-b`)
- **Environment & commit SHA:** Two isolated Chromium contexts (`ctxA`, `ctxB`) -> Live FastAPI (`8010`, SQLite); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** `learner-a` has saved profile, risk assessment, and portfolio `"S8 UAT Core Portfolio"`; fresh `learner-b` persona
- **Steps performed:**
  1. In `ctxA`, navigate to `Onboarding` and click `Withdraw consent`, then click `Dashboard`.
  2. In fresh `ctxB`, open `/login`, sign in as `learner-b`, inspect empty draft, complete onboarding as `"Mitali UAT Learner B"`, and inspect `/portfolio` and `/risk`.
- **Expected result:** `ctxA` dashboard access redirects back to `/onboarding` after withdrawal; `ctxB` starts blank (`""`) and sees zero portfolios or risk assessments from `learner-a`.
- **Actual result:** `ctxA` showed `"Current notice not accepted"` and Dashboard click redirected to `/onboarding`; `ctxB` initial display label was `""`, `/portfolio` showed no `"S8 UAT Core Portfolio"`, and `/risk` showed `"No saved assessments on this page."`
- **Status:** **PASS**
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/web-07-isolation-learner-b.png`](screenshots/s8_uat/web-07-isolation-learner-b.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-07 — Smart Alerts Interaction Corrupts Shared SQLite Local Store (`DEFECT-01` Reproduction)
- **Test case ID & journey:** `UAT-WEB-07` — Navigating to `Smart Alerts` (`/alerts`) followed by other local-guarded routes
- **Environment & commit SHA:** React SPA (`3011`) -> Live FastAPI (`8010`, SQLite); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Re-accepted consent and re-completed onboarding for `learner-a`
- **Steps performed:**
  1. Click `Smart Alerts` in nav (`/alerts`).
  2. Click `AI Assistant` in nav (`/chat`) immediately afterward.
- **Expected result:** `/alerts` checks `/api/v1/capabilities` cleanly without corrupting the local SQLite database; `/local-auth/me` continues returning `200`.
- **Actual result:** `GET /api/v1/alerts/rules` returned `401`, `GET /api/v1/capabilities` returned `200`, and `GET /api/v1/alerts/notifications` returned **`200`** — lazily creating 4 tables (`alert_rules`, `alerts`, `alert_preferences`, `alert_events`) inside `settings.local_db_path`. Because `backend/app/ports/adapters/sqlite_local_schema.py:258-262` (`SIBLING_APP_OBJECTS`) does not whitelist those tables, the immediately following `GET /api/v1/local-auth/me` returned **`HTTP 503 LOCAL_STORE_UNAVAILABLE`** (`"Server check needed: The local application could not confirm the operation. Please retry."`), permanently locking all `/api/v1/local-*` endpoints on that database file!
- **Status:** **FAIL** *(Reproduces **DEFECT-01 — Severity 1/High**)*
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/web-08-post-alerts-503-defect.png`](screenshots/s8_uat/web-08-post-alerts-503-defect.png) & log [`docs/evidence/artifacts/s8_uat/react_live_uat_report.json`](artifacts/s8_uat/react_live_uat_report.json)

#### UAT-WEB-08 — React Explicit Logout & Revocation / Real Auth Login UI
- **Test case ID & journey:** `UAT-WEB-08` — `Sign out` flow in `LocalSessionContext` and real auth login mode (`REACT_APP_ENABLE_REAL_AUTH=true`)
- **Environment & commit SHA:** Local SQLite DB was corrupted by `UAT-WEB-07` before React `Sign out` was re-invoked in the same session; `RealAccountLoginPage` runs with `REACT_APP_ENABLE_REAL_AUTH=true`.
- **Preconditions & test data:** —
- **Steps performed:** Live React `Sign out` HTTP revocation was tested via live backend API & Flutter Web (`UAT-FL-03`) and in fixture E2E (`s8-all-journeys.spec.ts` Test 2), whereas live browser UI click in the `2a81dfbe` clean React UAT script did not re-execute after `UAT-WEB-07` hit `503`. `RealAccountLoginPage.tsx` (disclosed in source: *"Real-account sessions are not connected to the local educational application"*) was not separately built/served with `REACT_APP_ENABLE_REAL_AUTH=true` in browser (`UAT-API-03` tested live FastAPI `/api/v1/auth/register` & `/login`).
- **Expected result:** `Sign out` revokes local bearer and redirects to `/login`; real-account login authenticates against live FastAPI.
- **Actual result:** **NOT TESTED** as a standalone clean live React browser flow after `UAT-WEB-07` hit `DEFECT-01` (though live backend revocation `POST /api/v1/local-auth/logout` passed in Flutter `UAT-FL-03`, and real auth HTTP passed in `UAT-API-03`).
- **Status:** **NOT TESTED** *(React browser live session blocked post-`UAT-WEB-07`; real-auth React UI mode unserved)*
- **Evidence:** See `UAT-FL-03`, `UAT-API-03`, and `frontend-react/src/pages/RealAccountLoginPage.tsx:98`.

---

### 3.2 Flutter Client against Live FastAPI Backend (`127.0.0.1:3012` -> `127.0.0.1:8010`) & Local SDK

#### UAT-FL-01 — Flutter Web Login, Consent, Profile & Dashboard (Live FastAPI)
- **Test case ID & journey:** `UAT-FL-01` — Flutter Web `learner-a` sign-in, `consent.v1` acceptance, profile completion & dashboard
- **Environment & commit SHA:** Flutter `3.47.0` / Dart `3.13.0` (`flutter build web --no-pub --dart-define=FINEX_API_BASE_URL=http://127.0.0.1:8010`) at `http://127.0.0.1:3012` -> Live FastAPI (`http://127.0.0.1:8010`, fresh SQLite); Chromium `1280x800`; SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Clean isolated SQLite DB; synthetic persona `learner-a`, label `"Mitali Flutter Learner A"`, experience `"Intermediate"`
- **Steps performed:**
  1. Load `http://127.0.0.1:3012`, activate Flutter ARIA semantics tree (`flt-semantics-placeholder`).
  2. Click `Sign in to local application`.
  3. Accept education notice checkbox, click `Record current consent`, fill `"Mitali Flutter Learner A"`, select `"Intermediate"`, click `Complete onboarding`, click `Continue to saved dashboard`.
- **Expected result:** `POST /api/v1/local-auth/mock-login`, `POST /consent`, `PUT /draft`, `POST /complete`, and `GET /state` return `200`, reaching `#/dashboard` showing confirmed synthetic learner details.
- **Actual result:** All onboarding/auth endpoints returned `200`. Dashboard rendered `Saved onboarding dashboard`, `Synthetic learner: learner-a`, `Display label: Mitali Flutter Learner A`, `Experience: intermediate`, UTC completion timestamp, and explicit non-monetary/synthetic disclosure.
- **Status:** **PASS**
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/flutter-02-dashboard.png`](screenshots/s8_uat/flutter-02-dashboard.png) & log [`docs/evidence/artifacts/s8_uat/flutter_live_uat_report.json`](artifacts/s8_uat/flutter_live_uat_report.json)

#### UAT-FL-02 — Flutter Web Navigation Across Owned S2 & S3 Screens (Live FastAPI)
- **Test case ID & journey:** `UAT-FL-02` — Flutter Web drawer navigation & live FastAPI data loading on `/risk`, `/portfolio`, `/market`, `/watchlist`, `/account`
- **Environment & commit SHA:** Flutter Web (`3012`) -> Live FastAPI (`8010`, SQLite); Chromium `1280x800`; SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Authenticated & onboarded `learner-a`
- **Steps performed:**
  1. Open navigation menu and visit `Saved S2 risk`, `Manual S2 portfolios`, `S3 synthetic market`, `S3 owned watchlists`, and `S3 simulated account`.
- **Expected result:** Each screen fetches its `/api/v1/local-*` API cleanly (`200`) and displays server state + explicit educational/synthetic disclosures without client-side financial fabrication.
- **Actual result:** All 5 routes loaded live FastAPI `200` responses: `/local-risk/questionnaire` & `/assessments`, `/local-portfolios` & `/instruments`, `/local-market/instruments?query&limit=20` (`SYN:AAPL`, `SYN:BND`, `SYN:MSFT`, `SYN:UNAVAILABLE` with `fixture 2026-01-01T00:00:00.000Z`), `/local-watchlists`, and `/local-paper/account` (`"No simulated account has been opened"`, `"Open simulated account once"`). Note: console telemetry recorded one framework web semantics `Null check operator used on a null value` stack frame in `main.dart.js` without blocking navigation.
- **Status:** **PASS**
- **Evidence:** Screenshots [`flutter-03-risk.png`](screenshots/s8_uat/flutter-03-risk.png), [`flutter-04-portfolio.png`](screenshots/s8_uat/flutter-04-portfolio.png), [`flutter-05-market.png`](screenshots/s8_uat/flutter-05-market.png), [`flutter-06-watchlists.png`](screenshots/s8_uat/flutter-06-watchlists.png), [`flutter-07-account.png`](screenshots/s8_uat/flutter-07-account.png) & log [`flutter_live_uat_report.json`](artifacts/s8_uat/flutter_live_uat_report.json)

#### UAT-FL-03 — Flutter Web Sign-Out & Server Session Revocation
- **Test case ID & journey:** `UAT-FL-03` — Explicit sign-out from Flutter Web clearing bearer & revoking session
- **Environment & commit SHA:** Flutter Web (`3012`) -> Live FastAPI (`8010`, SQLite); SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Preconditions & test data:** Authenticated `learner-a` session
- **Steps performed:** Click `Sign out` button in AppBar.
- **Expected result:** `POST /api/v1/local-auth/logout` returns `200` and app returns to `#/login`.
- **Actual result:** `POST /api/v1/local-auth/logout` returned `200`; URL transitioned to `http://127.0.0.1:3012/#/login`.
- **Status:** **PASS**
- **Evidence:** Screenshot [`docs/evidence/screenshots/s8_uat/flutter-08-signed-out.png`](screenshots/s8_uat/flutter-08-signed-out.png) & log [`flutter_live_uat_report.json`](artifacts/s8_uat/flutter_live_uat_report.json)

#### UAT-FL-SDK-01 & UAT-FL-SDK-02 — Local Flutter Static Analysis, Widget/Service Tests & Windows Desktop Build Attempt
- **Test case ID & journey:** `UAT-FL-SDK-01` (analyze + `flutter test`), `UAT-FL-SDK-02` (`flutter build windows --debug`)
- **Environment & commit SHA:** Windows 11 x64 (`Flutter 3.47.0` / `Dart 3.13.0`; repo `.flutter-version`: `3.47.2`), `frontend_flutter/`; SHA `2a81dfbe94675db0da87c78861673b7e01476c47`
- **Steps & Expected vs Actual:**
  1. `flutter analyze --no-pub --fatal-infos` -> Expected 0 issues -> Actual: **`No issues found! (ran in 152.6s)`**, exit `0` -> **PASS**.
  2. `flutter test --no-pub --concurrency=1` -> Expected all non-corpus-gated tests pass -> Actual: **`901 passed, 4 skipped, 0 failed` (`05:45`)**, exit `0` -> **PASS** (automated suite only).
  3. `flutter build windows --debug --no-pub` -> Expected Windows desktop build -> Actual: exited `1` with `Building with plugins requires symlink support. Please enable Developer Mode in your system settings.` (`WIN_BUILD_EXIT:1`) -> **BLOCKED** (per `frontend_flutter/README.md`, OS settings were not altered).

#### UAT-FL-DEVICE — Native Android / iOS / Physical Windows Desktop App GUI UAT
- **Test case ID & journey:** `UAT-FL-DEVICE` — Mobile emulator/physical device & Windows desktop executable GUI UAT
- **Environment & commit SHA:** `flutter devices` detected `Windows (windows-x64)`, `Chrome`, `Edge` only; `adb: MISSING`, zero Android/iOS devices or emulators attached; Windows desktop build blocked by symlink/Developer Mode policy.
- **Expected / Actual:** Interactive mobile device or desktop binary execution did not occur.
- **Status:** **NOT TESTED** *(Flutter web checks do NOT substitute for native desktop or mobile device testing.)*

---

### 3.3 Live FastAPI HTTP Backend Contracts & Real Auth (`127.0.0.1:8010`)

Executed via [`docs/evidence/artifacts/s8_uat/backend_live_uat_report.json`](artifacts/s8_uat/backend_live_uat_report.json) directly against live `uvicorn` (`2a81dfbe`):

- **`UAT-API-01` (`Health & Capabilities`):** `GET /api/v1/health` (`200`, `environment: "local"`), `GET /api/v1/capabilities` (`200`, `login/onboarding/dashboard/risk/portfolio: true`, all Sprint 3–8 flags `false`) -> **PASS**.
- **`UAT-API-02` (`Owned S1–S3 Local Endpoints + Isolation`):** `mock-login learner-a` (`200`), `unknown-user` (`422`), `consent` (`200`), `draft` (`200`), `complete` (`200`), `GET /api/v1/local-market/instruments?query=MSFT` (`200`), `POST /api/v1/local-watchlists` (`201`), `POST /api/v1/local-paper/account/open` (`200`), uncompleted `learner-b` watchlist (`409 ONBOARDING_REQUIRED`) -> **PASS** *(minor test-input note: adding item `MSFT_SYNTH` returned `404` because valid seeded local catalog ID is `SYN:MSFT`)*.
- **`UAT-API-03` (`Real Auth Register/Login/Me/Bad Password`):** `POST /api/v1/auth/register` (`200` for User A & B with `@example.com`), `POST /api/v1/auth/login` (`200` JWT issued), `GET /api/v1/auth/me` (`200`), wrong password (`401`) -> **PASS**.
- **`UAT-API-04` (`Market Instruments & OHLCV with Real JWT`):** `GET /api/v1/market/instruments?query=AAPL` (`200`, returned `AAPL / Apple Inc. / NASDAQ`), `GET /api/v1/market/instruments/AAPL/ohlcv` (`503 SERVICE_UNAVAILABLE`, expected without external warehouse/live provider) -> **PASS** (honest fallback & outage behavior).
- **`UAT-API-05` (`Platform Watchlists CRUD & Cross-User JWT Isolation`):** `POST /api/v1/watchlists` (`201`), `POST .../items` `AAPL` (`201`), User B `GET` on User A's watchlist (`404`), User B list (`0` items), User A `DELETE` (`200`), anonymous (`401`) -> **PASS**.
- **`UAT-API-06` (`Platform Paper Trading /api/v1/paper/* on SQLite`):** `GET /api/v1/paper/account` returned **`503 PAPER_STORE_UNAVAILABLE`** (`"Paper trading persistence is not configured."`); order schema validation returned `422` (`instrument_id` required). Demonstrates live paper ledger routes require PostgreSQL (`APP_PERSISTENCE=postgresql`) and are unavailable in native SQLite mode -> **FAIL** (PostgreSQL dependency / configuration defect on SQLite runtime).
- **`UAT-API-07` (`Goals, Privacy Export & Grounded AI Chat with Real JWT`):** `POST /api/v1/goals` (`200`), User B `GET /api/v1/goals` isolated (`goalBIsolated: true`), `POST /api/v1/ai/chat` (`200`, `CONCEPT_EDUCATION` with `LLM_PROVIDER=none`), `GET /api/v1/privacy/consent` (`200`), `POST /api/v1/privacy/action` `EXPORT` (`200`, `"Data export..."`) -> **PASS**.

### 3.4 PostgreSQL 16 Live UAT & Remaining Unverified Journeys

- **`UAT-PG-LIVE` (`Live FastAPI + PostgreSQL 16 Interactive Browser/API UAT`):**
  - **Environment:** Local Windows 11 host (`2a81dfbe`)
  - **Actual:** Docker Desktop Linux engine (`//./pipe/dockerDesktopLinuxEngine`) not running; no local `postgresql` service / `psql` installed.
  - **Status:** **BLOCKED** *(Cannot substitute CI automated runs for live interactive tester UAT against PostgreSQL 16, though CI `Pytest Postgres` runs cleanly — see Section 5.)*
- **`UAT-DEPLOYED-UAT` (`Deployed / Staging Human UAT with Anand & Syona`):** **NOT TESTED** (no staging deployment available; Anand Sharma and Syona unavailable).

---

## 4. Outstanding Defects Found During Live UAT

1. **`DEFECT-01` (Severity 1 — Critical / Integration Blocker): Opening `/alerts` corrupts shared `local_db_path` SQLite store (`503 LOCAL_STORE_UNAVAILABLE`)**
   - **Location:** [`backend/app/ports/adapters/sqlite_local_schema.py`](../../backend/app/ports/adapters/sqlite_local_schema.py#L258-L262) (`SIBLING_APP_OBJECTS`) and Alerts SQLite persistence.
   - **Observed behavior:** Calling `GET /api/v1/alerts/notifications` (triggered automatically when visiting `/alerts` in React) creates `alert_rules`, `alerts`, `alert_preferences`, and `alert_events` inside `settings.local_db_path`. Because those 4 tables are omitted from `SIBLING_APP_OBJECTS`, `inspect_schema()` raises `LocalStoreUnavailable`, causing **all** `/api/v1/local-*` endpoints (`local-auth`, `local-onboarding`, `local-risk`, `local-portfolios`, `local-market`, `local-watchlists`, `local-paper`) to fail permanently with HTTP `503 LOCAL_STORE_UNAVAILABLE`.
2. **`DEFECT-02` (Severity 2 — High / Auth Seam Mismatch): React `/watchlist` and `/paper-trading` fail `401` under local persona auth; `RealAccountLoginPage` disconnects from local app**
   - **Observed behavior:** Under default `REACT_APP_ENABLE_REAL_AUTH=false` + `REACT_APP_MARKET_MODE=api`, `platformApi.ts` sends the opaque `/api/v1/local-auth/mock-login` bearer token to `/api/v1/watchlists` and `/api/v1/paper/*`, which expect JWTs and fail with `401 Unauthorized` (`"Authorization header missing"` in UI). Meanwhile `RealAccountLoginPage.tsx:98` states *"Real-account sessions are not connected to the local educational application."*
3. **`DEFECT-03` (Severity 3 — Medium / Capabilities & Paper Persistence Boundary): `/api/v1/capabilities` disables S3–S8 flags while React nav exposes routes; `/api/v1/paper/*` returns `503 PAPER_STORE_UNAVAILABLE` in SQLite mode**
   - **Observed behavior:** Live `/api/v1/capabilities` returns `false` for `market`, `watchlist`, `paper_trading`, `goals`, `spending`, `ai_assistant`, `alerts`, `operations`, `release`, yet React sidebar keeps all links enabled; `/market` also waits through an unconfigured Databricks OAuth exception before falling back to bundled catalog (`NOT TESTED` latency impact if slow); `/api/v1/paper/*` returns `503 PAPER_STORE_UNAVAILABLE` when `APP_PERSISTENCE=sqlite`.
4. **`DEFECT-04` (Resolved in `f37fb8ed` — Previously Upstream `origin/dev` Regression):** `e2e/e2e-2-alert-flow.spec.ts:128` failed on `2a81dfbe` merge-ref (`47159656423`) and `dev` (`47149644050`); resolved by `f37fb8ed` (`test(e2e): disambiguate Smart Alerts navigation`), with `Playwright E2E (Fixture Provider)` passing on `f37fb8ed` (`47163949424`).
5. **`DEFECT-05` (Low — UI Telemetry): Flutter Web emits one `Null check operator used on a null value` console error (`flutter_live_uat_report.json`) and React sticky header overlaps mid-page on full-page scrolled captures.**

---

## 5. Automated CI & Fixture-Server Regression Evidence (Separate from Live Backend UAT)

| Check / Environment | Reference / Command | Verified Outcome | Scope & Boundaries |
| --- | --- | --- | --- |
| Backend Postgres 16 CI (`pgvector:pg16`) | [Run `47152906851`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906851) (`8120906c`); [Run `47163949480`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47163949480) (`f37fb8ed`) | `8120906c`: `@pytest.mark.postgres` **39 passed**; full **4,403 passed, 4 skipped, 2 xfailed, 2 xpassed, 0 failed**. `f37fb8ed`: **pass (11m19s)** | Automated `finex_test` PostgreSQL 16 CI (includes `test_s8_api_postgres_isolation.py` cross-user JWT isolation on `/api/v1/paper/*`, `/portfolios`, `/goals`, `/watchlists`, `/local-onboarding/*`). Not interactive human UAT. |
| Backend Quality Gates CI | [Run `47152906723`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906723) (`8120906c`); [Run `47163949446`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47163949446) (`f37fb8ed`) | `8120906c`: **4,364 passed, 4 skipped, 39 deselected**; Ruff, mypy (243 files), Alembic round-trip, Fake-LLM **77/77** passed. `f37fb8ed`: **pass (9m1s)** | Non-Postgres automated suite. |
| React Quality & Playwright E2E (**Fixture Server**) | `8120906c`: [Quality `47152906701`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906701), [E2E `47152906689`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906689); `f37fb8ed`: [Quality `47163949483`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47163949483), [E2E `47163949424`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47163949424) | `8120906c`: 52 suites / 991 Jest tests passed; Playwright fixture **12 passed**. `f37fb8ed`: Quality **pass (1m18s)**; Playwright E2E **pass (2m35s)** (`DEFECT-04` fixed in `f37fb8ed`). | **Fixture-server (`fixture-server.mjs`) proof only — NOT counted as live backend UAT.** |
| S1 UAT Evidence & Release Secret Gate | `f37fb8ed`: [S1 UAT `47163949405`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47163949405) (all 6 jobs pass); [R0-S2 `47163949333`](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47163949333) | **Pass**, including Gitleaks HEAD snapshot (`0` leaked tokens on `HEAD`). | PR `#214` **must be squash-merged** (never merge-committed) once unblocked so intermediate commit `f9c3d36a` (later redacted in `1be982cb`) is not imported into `dev`. |

---

## 6. Tester Sign-off

- **Tester:** Mitali Dobale
- **Role:** Assigned UAT tester
- **Status:** Partially completed / blocked
- **Tested build:** `2a81dfbe94675db0da87c78861673b7e01476c47` (live interactive React Web, Flutter Web, and FastAPI HTTP execution; upstream `f37fb8ed13abb7d0ba87c78861673b7e0162f88c` passed all CI checks after merging `dev` and resolving `DEFECT-04`)
- **Date:** `2026-12-03`
- **Outstanding defects:** `DEFECT-01` (Severity 1 — `/alerts` SQLite table creation triggers permanent `503 LOCAL_STORE_UNAVAILABLE` across `/api/v1/local-*` routes), `DEFECT-02` (Severity 2 — React `/watchlist` and `/paper-trading` `401` token mismatch under local persona auth; `RealAccountLoginPage` isolated from local app), `DEFECT-03` (Severity 3 — `/api/v1/capabilities` disables S3–S8 flags while links stay active; `/api/v1/paper/*` returns `503 PAPER_STORE_UNAVAILABLE` in SQLite mode; unconfigured Databricks fallback overhead on `/market`), `DEFECT-05` (Low — Flutter Web single semantics null-check console log; React sticky header scroll overlap in full-page screenshots). *(`DEFECT-04` resolved in `f37fb8ed`.)*
- **Not-tested journeys:** Live interactive React/Flutter UAT against PostgreSQL 16 (`BLOCKED` locally — Docker Linux engine unavailable); Windows desktop Flutter build GUI execution (`BLOCKED` — Developer Mode symlink privilege required); Native Android/iOS mobile device Flutter UAT (`NOT TESTED` — no emulator/device); Deployed/staging environment human UAT with Anand Sharma / Syona (`NOT TESTED` — environment & approvers unavailable); Isolated React live Sign-out post-reset, `RealAccountLoginPage` browser UI (`REACT_APP_ENABLE_REAL_AUTH=true`), and newly merged `NewsPage` live browser UI on `f37fb8ed`.

"I confirm that this document records the UAT tests I personally executed and the results I observed. This is tester-submitted evidence, not a substitute for final stakeholder acceptance where the project governance requires a separate authorized approver."

---

## 7. Final Approval Status & Maintainer Approval Request

- **Final Stakeholder UAT Gate:** **PENDING / BLOCKED** (Anand Sharma and Syona are unavailable; no alternate final UAT approver or delegation process exists in FinEx governance).
- **Mandatory UAT Thread (`PRRT_kwDOVn-tSc6_IQ6h`):** Kept **UNRESOLVED**.
- **CODEOWNER Review Note:** `@NilishaBhole`'s prior approval on `2a81dfbe` was dismissed when `f37fb8ed` pushed (`reviewDecision` is currently empty); `/frontend-react/` CODEOWNER re-approval is also required before merge.
- **PR `#214` Merge Disposition:** **DO NOT MERGE** while mandatory stakeholder UAT approval, CODEOWNER review, and blocking defects (`DEFECT-01`, `DEFECT-02`) remain unresolved.

### Draft Approval / Exception Request for Project Owner / Authorized Maintainer (`@Mrugankkakade17-svg`)

> **Subject:** Sprint 8 Exit Gate & PR `#214` Approval / Exception Request (Syona & Anand Unavailable)
> **To:** Mrugank Kakade (`@Mrugankkakade17-svg`, Repository Owner / Maintainer)
> **From:** Mitali Dobale (`@mitali2701`, Assigned UAT Tester)
> **Reference:** FinEx PR `#214` (`feature/s8-all` -> `dev`), Issue `#112`, [`docs/evidence/s8_all_evidence.md`](./s8_all_evidence.md)
>
> **Summary:**
> Assigned tester UAT execution has been completed on build `2a81dfbe` against live native FastAPI + SQLite for both React Web (`UAT-WEB-01..07`) and Flutter Web (`UAT-FL-01..03`, `flutter analyze`, `flutter test` `901 passed, 4 skipped`), alongside live HTTP API contracts (`UAT-API-01..07`) and CI PostgreSQL 16 verification (`47163949480` on `f37fb8ed`). Both **Anand Sharma** and **Syona** (the only final UAT approvers documented in FinEx governance) are unavailable, and no alternate approver or delegation rule is documented in the Handbook or repo deliverables.
>
> **Action / Decision Requested before Unblocking Merge:**
> 1. Either obtain **Syona / Anand Sharma’s** stakeholder sign-off or issue a **written Sprint 8 Governance Delegation / Exception** naming the authorized alternate approver, accepted risk, and mitigation for:
>    - **`DEFECT-01`** (`sqlite_local_schema.py` missing Alert tables in `SIBLING_APP_OBJECTS` causing `503 LOCAL_STORE_UNAVAILABLE` if `/alerts` shares `local_db_path`),
>    - **`DEFECT-02`** (`Watchlist` / `Paper Trading` JWT-vs-local-session `401` seam under `REACT_APP_ENABLE_REAL_AUTH=false`),
>    - Unexecuted live interactive PostgreSQL 16, Windows desktop executable, mobile device, and `f37fb8ed` `NewsPage` live browser UAT scope.
> 2. Obtain fresh CODEOWNER approval (`@NilishaBhole` for `/frontend-react/`, dismissed by `f37fb8ed`).
> 3. Confirm final `resolveReviewThread` on `PRRT_kwDOVn-tSc6_IQ6h` and **squash-merge** PR `#214` only after items 1–2 are resolved.
