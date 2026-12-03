# S8-ALL Evidence: Primary Journey UAT Review

## Issue and revision

- **Issue:** #112 — `[Sprint 8] [S8-ALL] UAT on the primary journeys`
- **Task:** S8-ALL
- **Branch:** `feature/s8-all`
- **Target:** `dev`
- **Reviewed commit:** `a73a957d473961431a57404542772f727f4bca9f`
- **Evidence run date:** 2026-12-03
- **Handbook:** FinEx Combined Implementation Handbook v1, Sprint 8 UAT and exit-gate guidance (pp. 34, 37–38)

## Review outcome

This record replaces the prior unsupported browser-UAT and failure-root-cause claims. Backend checks were rerun on the reviewed commit. The full suite passed with no failed tests. React browser tests, Flutter checks, PostgreSQL-backed isolation, and human/deployed UAT were not verified in this environment. The Handbook’s Sprint 8 exit gate requires critical UAT/security/data checks to pass and exceptions to have an owner and accepted mitigation; this record does not claim release sign-off.

## Verification environment

- Windows PowerShell, Python 3.13.15, project `backend/.venv`.
- Backend persistence available to tests: temporary SQLite and in-memory test repositories. `DATABASE_URL` and `APP_DATABASE_URL` were unset; no PostgreSQL service was available on localhost:5432.
- Repository pins Node 24.20.0 (`.nvmrc`). A local Node 24.20.0 runtime was installed in the ignored task artifact directory. The system runtime was Node 22.19.0.
- React dependencies could not be installed from the lockfile. Online `npm ci` attempts exited 1 with `ERR_SSL_CIPHER_OPERATION_FAILED` (first under Node 22, then under Node 24.20.0). Offline `npm ci` exited 1 because `webpack-manifest-plugin@4.1.1` was not cached (`ENOTCACHED`). A final Node 24 retry with retries and a pre-populated cache also exited 1 with the same TLS cipher error. TLS verification remained enabled; no proxy, certificate, registry, or machine-wide settings were changed. The Playwright and React Scripts launchers were therefore unavailable. The attempted `npm test -- --watchAll=false`, `npm run build`, and `npm run test:e2e` scripts each exited 1 because the corresponding `react-scripts` or `playwright` executable was absent; these were setup failures, not test results.
- Flutter SDK was not installed. `flutter --version`, `flutter analyze --fatal-infos`, `flutter test`, and `flutter build windows --debug` each exited 1 because `flutter` was not recognized. The React, Flutter, and backend GitHub workflows do not select this evidence-only PR path; no workflow_dispatch trigger is defined in those workflow files.

## Backend verification on the reviewed commit

Commands were run from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=long -rA
.\.venv\Scripts\python.exe -m ruff check --no-cache .
.\.venv\Scripts\python.exe -m ruff format --check --no-cache .
```

Results:

- Full backend suite: **4,103 passed, 35 skipped, 2 xfailed, 2 xpassed**, **0 failed**, exit code **0**, in 1,928.11 seconds. Pytest reported 3,492 warnings. The xfails were the two demo error routes; two AI route authentication checks unexpectedly passed (xpassed).
- The 35 skipped cases identify missing PostgreSQL `DATABASE_URL` or `APP_DATABASE_URL`; their skip reasons are recorded in the raw output.
- Ruff lint: **passed**, `All checks passed!`, exit code **0**.
- Ruff format: **passed**, `483 files already formatted`, exit code **0**.

Focused scope command:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --no-cov --tb=short tests\integration\test_s1_s2_pilot_journey.py tests\integration\test_cross_feature_contracts.py tests\security\test_s8_li01_auth_matrix.py tests\integration\test_local_s3_foundation_atomicity.py tests\contract\test_paper_api.py tests\unit\test_paper_trading_service.py tests\contract\test_watchlist_api.py tests\integration\test_watchlists_postgres.py
```

Result: **258 passed, 1 skipped, 0 failed**, exit code **0**, in 64.49 seconds; 685 warnings. The skipped PostgreSQL test requires an application/database URL.

Raw command output:

- `docs/evidence/artifacts/s8_all_a73a957/backend-pytest-full.txt` — complete full-suite output, including test IDs, skip reasons, and summary.
- `docs/evidence/artifacts/s8_all_a73a957/backend-focused.txt` — focused suite output.
- `docs/evidence/artifacts/s8_all_a73a957/backend-ruff.txt` — Ruff output and exit codes.
- `docs/evidence/artifacts/s8_all_a73a957/frontend-commands.txt` — React unit, build, and E2E script launch output and exit codes.
- `docs/evidence/artifacts/s8_all_a73a957/frontend-environment.txt` — npm setup attempts and Flutter command output.

The two pytest text artifacts contain the complete captured command output. The local absolute worktree prefix is normalized to `<worktree>`, and trailing whitespace is trimmed before publication; test IDs, results, skip reasons, warnings, summaries, and exit codes are preserved.

## Journey coverage and limits

| Journey | Automated evidence on this commit | Status and limit |
| --- | --- | --- |
| Sign-in and onboarding | S1–S2 pilot journey backend tests passed; React Playwright spec inspected | Backend contract verified; browser execution not verified |
| Consent, profile, dashboard | Security matrix and cross-feature contracts passed | Backend fixture coverage passed; deployed/browser UAT not verified |
| Market search and watchlists | Watchlist contract, cross-feature, and auth matrix tests passed | Backend tests passed; Playwright browser test not executed |
| Paper account, order, positions, ledger | Paper API/service and local S3 foundation tests passed; React core journey spec inspected | Backend fixture behavior passed; end-to-end browser execution and PostgreSQL persistence not verified |
| Cross-user isolation | Security auth matrix and cross-feature owner tests passed | Verified against temporary SQLite/in-memory fixtures; PostgreSQL-backed verification not run |
| Empty, loading, unavailable, unauthorized states | Backend contract/security tests passed; React journey spec contains outage and unauthenticated checks | Browser state behavior not executed in this environment |
| Flutter client and human UAT | No Flutter SDK or human/deployed session available | Not verified |

The backend ownership tests exercise user A/user B boundaries for profile, consent, goals, portfolios, alerts, and watchlists. Paper API tests exercise account/order/position isolation with `MemoryPaperTradingRepository`; local paper account/ledger tests use test repositories and SQLite. These results establish the exercised test-fixture behavior. They do not establish PostgreSQL behavior or production isolation.

The React Playwright source at `frontend-react/e2e/e2e-1-core-journey.spec.ts` describes the browser journey, including login/onboarding, consent/profile, market outage, watchlist, filled paper order, positions, ledger reload, and unauthenticated rejection. Inspection of a test definition is not execution evidence.

## Prior full-suite failure claim

The previous evidence reported 45 failures and attributed them to PowerShell launcher restrictions, but it did not include the raw failing test IDs or tracebacks. A fresh full run on this exact reviewed commit completed with **0 failed tests**. The earlier 45-failure count and its claimed root cause were not reproduced; this evidence does not invent a retrospective failure inventory for output that was not preserved.

## Secret-scan correction

The push and pull-request evidence runs on commit `f9c3d36a8d7135cb9d20236cd45e7a5358a8e53e` failed at the committed-snapshot secret gate. The retained, redacted scanner report identified **20 generic `jwt` matches**, all in `backend-pytest-full.txt` on HTTPX request-log lines for the local `testserver` auth refresh contract. These are test-generated refresh JWTs emitted by the local test run; no deployed host was involved. The generic scanner does not establish whether a token is valid outside that test context, so the values are treated as exposed and redacted. The redacted CI report is saved at `docs/evidence/artifacts/s8_all_a73a957/snapshot-scan-failure-f9c3d36.json`.

The current pytest artifact replaces all 20 token strings with `<JWT_REDACTED>` while preserving the request path/status, test output, and summary. The earlier pushed commit `f9c3d36` still contains the original test output in shared Git history; that history was not rewritten. The next CI snapshot scan must pass before this evidence update is considered CI-clean.
## Review comments

- **#4779844235 — watchlist marked passed without browser run:** backend watchlist tests now have fresh passing results; the React Playwright run remains unverified because the locked install could not complete.
- **#4779844241 — paper order/position/ledger test coverage:** backend API, service, and local account/ledger tests ran and passed. The browser journey test was inspected but not executed; PostgreSQL persistence was not tested.
- **#4779844244 — 45 full-suite failures:** a complete fresh exact-commit output is attached and has zero failures. The old, undocumented failure list cannot be reconstructed from the prior evidence.
- **#4779844249 — React and Flutter not run:** remains open; npm registry TLS failure prevented React setup and Flutter is unavailable. The workflows are not triggered by this docs-only path.
- **#4779846992 — temporary SQLite/in-memory fallback and incomplete PostgreSQL owner boundaries:** remains open; test-fixture owner checks passed, but no PostgreSQL environment was available.

## Completion assessment

- [x] Current full backend suite rerun with raw output and exit code.
- [x] Current focused journey, security, watchlist, and paper suites rerun with raw output and exit code.
- [x] Ruff lint and formatting rerun.
- [x] Previous 45-failure claim corrected; current run had zero failures.
- [ ] React unit tests, production build, and Playwright E2E run on this commit.
- [ ] Flutter analyze, tests, and desktop build on this commit.
- [ ] PostgreSQL-backed owner isolation and persistence verification.
- [ ] Human/deployed UAT and independent review approval.

Issue #112 remains open. The checked boxes show backend test evidence only; this document is not UAT sign-off and does not claim the Sprint 8 exit gate is complete.

