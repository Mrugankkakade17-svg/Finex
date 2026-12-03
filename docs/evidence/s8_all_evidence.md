# S8-ALL Evidence: Primary Journey UAT

## Scope and status

- **Issue:** #112 — `[Sprint 8] [S8-ALL] UAT on the primary journeys`
- **Branch:** `feature/s8-all` → `dev`
- **Primary-journey implementation commit:** `3e0f67a0c5c2ab2356dd3ac5536c054c60a037cb`
- **Latest code-bearing commit with passing CI:** `3424896ca7373c69117ee031b1aea1b0d80c12ab`
- **Evidence date:** 2026-12-03
- **Decision:** Automated evidence is recorded below. Human/deployed UAT and the Sprint 8 exit gate remain **NOT VERIFIED / BLOCKED**. No sign-off or exception is claimed.

The Playwright result below ran on `3e0f67a`, not on the latest code-bearing commit. The later backend adapter fix does not add browser coverage or turn fixture-backed Playwright tests into deployed UAT. The evidence does not present source inspection or fixture tests as deployed UAT.

## Automated verification

| Area | Run and result | Boundaries |
| --- | --- | --- |
| Backend full suite | [PostgreSQL 16 CI run 47114697122](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47114697122), on code commit `3424896`: **4,373 passed, 4 skipped, 2 xfailed, 2 xpassed, 0 failed**. | PostgreSQL-marked tests and the subsequent full suite both passed. The two `xpassed` cases are the stale expected-failure checks for `/api/v1/ai/chat` and `/api/v1/ai/feedback` in `tests/security/test_prototype_routes_require_auth.py`; they are not failures but should be reviewed separately. |
| Backend quality | [Backend Quality Gates run 47114697256](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47114697256), on code commit `3424896`: **4,338 passed, 4 skipped, 35 deselected, 2 xfailed, 2 xpassed, 0 failed**. Ruff, Ruff format, mypy, and the fake-LLM evaluation step passed. | The 35 deselected tests are the PostgreSQL-marked slice, exercised by the PostgreSQL workflow above. |
| React quality | [React journey/accessibility job in run 47114697284](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47114697284): **51 suites, 977 tests passed**, production build compiled successfully. | This is unit/accessibility/build evidence, not the Playwright E2E run. |
| React Playwright | [Run 47088892504](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47088892504), on code commit `3e0f67a`: **5 passed**. | Runs against `frontend-react/e2e/fixture-server.mjs`, not FastAPI/PostgreSQL. It covers the documented happy-path learner flow, market search, watchlist add/view, one paper `BUY`, and unauthenticated paper rejection. It does not cover real credential login/logout, consent decline/withdrawal, two-user browser isolation, watchlist removal/empty/error cases, or paper `SELL`, insufficient cash, and idempotency replay. These cases are **NOT VERIFIED** in browser UAT. |
| Flutter | [Flutter journey/accessibility job in run 47114697284](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47114697284): `flutter test` **901 passed, 4 skipped**; analysis and configured journey/parity checks passed. | `flutter build windows --debug` and live Flutter-to-backend/device GUI E2E were not run. |
| Release evidence | [R0-S2 run 47114697156](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47114697156) passed on code commit `3424896`; all 18 reported PR check runs on that head passed. | Automated release-evidence CI is not a human UAT approval. |

The earlier report of 45 failures and its PowerShell-launcher attribution could not be reconstructed because the raw failure output was not preserved. The later full backend run above completed with zero failures; this document does not infer a root cause for the missing historical output.

## Coverage boundaries

| Requirement | Evidence available | Status |
| --- | --- | --- |
| Automated backend and PostgreSQL suite | CI runs linked above; paper two-user test is repository-level PostgreSQL coverage. | Verified only for those automated tests. |
| PostgreSQL two-user HTTP isolation for paper account/orders/positions/ledger | No authenticated API-to-PostgreSQL integration test; repository test is `BUY`-focused. | **NOT VERIFIED** |
| PostgreSQL two-user HTTP isolation for portfolio, goals, consent/profile | Existing owner-boundary tests use fixture storage; no two-user API-to-PostgreSQL coverage is attached. | **NOT VERIFIED** |
| Browser journey against a real backend/database | Playwright run uses `fixture-server.mjs`. | **NOT VERIFIED** |
| Browser negative/CRUD cases listed above | Not exercised by the cited Playwright run. | **NOT VERIFIED** |
| Flutter Windows desktop build and live backend E2E | Not run. | **NOT VERIFIED** |
| Human/deployed UAT and stakeholder sign-off | No named tester, deployed environment, timestamped execution record, stakeholder approval, or approved Sprint-exit exception is attached. | **NOT VERIFIED / BLOCKED** |

In particular, SQLite/in-memory fixtures establish only the behaviors tested against those fixtures. The repository-level PostgreSQL paper test establishes only its covered repository operations. Neither establishes API-to-PostgreSQL isolation across the other domains or production isolation.

## Evidence history and security note

- The previous full-suite run reporting 45 failures has no preserved test IDs or tracebacks; it cannot be inventoried retrospectively. The later CI run is the reproducible full-suite evidence.
- The snapshot scan passed on code commit `3424896` in the R0-S2 run linked above. An earlier branch commit (`f9c3d36`) contains an unredacted test log with generated refresh JWTs; the later evidence snapshot redacts those values, but does not erase the earlier commit from branch history. History was not rewritten. Prefer squash-merging this PR so that intermediate artifact commit is not introduced into `dev`.
- No CI result in this document is a substitute for the human/deployed UAT sign-off required by Issue #112 and the Sprint 8 exit gate. An authorized stakeholder must perform and record that sign-off, or approve a documented exception with an owner and mitigation.

## Completion checklist

- [x] Corrected the Flutter test claim: the cited workflow ran `flutter test` (901 passed, 4 skipped).
- [x] Consolidated the status against the current reviewed code lineage and removed contradictory historical “not run” claims.
- [x] Qualified the Playwright run as fixture-server coverage and listed browser gaps.
- [x] Restricted PostgreSQL claims to the repository-level paper test and marked missing API-to-PostgreSQL boundaries unverified.
- [x] Recorded current full-suite results and identified the `xpassed` test location.
- [ ] Complete human/deployed UAT or obtain an approved Sprint-exit exception.
- [ ] Complete the missing API-to-PostgreSQL isolation and browser cases if those acceptance criteria are required for sign-off.
- [ ] Run the Flutter Windows desktop build and live Flutter-to-backend E2E.

Issue #112 remains open. This evidence is intentionally candid about unmet criteria and does not claim that S8-ALL is ready for release approval.
