# S8-ALL Evidence: UAT on the Primary Journeys

## Issue Details

- **Issue:** #112 — `[Sprint 8] [S8-ALL] UAT on the primary journeys`
- **Task ID:** `S8-ALL`
- **Sprint:** Sprint 8: Final Release, Anand Handover & Operator Runbooks
- **Feature Branch:** `feature/s8-all`
- **Target Base Branch:** `dev`
- **Evidence Date:** 2026-12-02

## Scope

This UAT record verifies the existing primary product journeys on the current
`origin/dev` baseline without changing frozen routes or persistent-storage
behavior. No application source or database migration was required.

The primary journey coverage inspected and executed includes:

1. Sign-in and onboarding.
2. Consent/profile and dashboard access.
3. Market search and watchlist operations.
4. Paper trading account, order, position, and ledger operations.
5. Cross-feature user isolation and cross-user access rejection.
6. Loading, empty, success, and error behavior already covered by the journey
   and contract suites.

## Primary Journey Verification

| Journey | Verification | Result |
| --- | --- | --- |
| Sign-in / onboarding | Existing S1-S2 pilot journey and React E2E definitions | Contract suite passed; browser execution unavailable in this host |
| Consent / profile / dashboard | S1-S2 pilot and cross-feature contract tests | Passed |
| Market / watchlist | Existing React primary-journey E2E and backend cross-feature contracts | Test definitions inspected; backend contracts passed |
| Paper trading / ledger | S1-S2 pilot and cross-feature contract tests | Passed |
| Cross-user isolation | Cross-feature contract and principal-isolation tests | Passed |
| Empty/loading/error states | Existing frontend and backend state tests | Inspected; automated host execution unavailable for Flutter/React tooling |

## Quality Commands

The required backend quality command was run from the repository root:

```powershell
cd backend
python -m ruff check .
python -m pytest -q
```

### Results

- `python -m ruff check .` — **passed**, `All checks passed!`
- `python -m pytest -q` — **4055 passed, 45 failed, 38 skipped, 2 xfailed, 2 xpassed**
- Total coverage: **83.34%**
- The 45 failures are in Windows PowerShell launcher boundary and acceptance-
  launcher tests. The host returned `UnauthorizedAccess`/execution-policy errors
  before the launchers could invoke `run-backend.ps1` or `verify-s1.ps1`.
- No application assertion failure from the primary S1/S2 journey or
  cross-feature contract coverage was reported.

## Targeted Journey Verification

The primary pilot and cross-feature contract files were run separately without
the repository-wide coverage gate:

```powershell
cd backend
python -m pytest -q --no-cov tests/integration/test_s1_s2_pilot_journey.py tests/integration/test_cross_feature_contracts.py
```

Result:

```text
20 passed, 84 warnings in 21.13s
```

## Frontend UAT Limitation

The source-level React Playwright primary journey is
`frontend-react/e2e/e2e-1-core-journey.spec.ts`. It covers login, onboarding,
consent, dashboard, market search, outage handling, watchlist, paper trading,
ledger persistence, and unauthenticated paper-trading rejection.

This authoring host does not expose `node`, `npm`, `flutter`, or the Flutter
SDK on `PATH`, so the React Playwright and Flutter suites could not be executed
locally. This evidence does not claim browser, native-device, human, or deployed
UAT approval.

## Isolation and Security

- Cross-feature contract coverage passed for principal/user isolation.
- Protected application routes continue to require the authenticated principal.
- No client-provided user ID or cross-user object ID is accepted as an
  authorization substitute.
- No secrets or environment-specific credentials were added.
- No database migration is included; reversible migration verification is not
  applicable.

## Definition-of-Done Assessment

- [x] UAT scope and primary journeys documented.
- [x] Existing frozen routes and persistent storage left unchanged.
- [x] Backend lint gate passed.
- [x] Targeted primary journey and cross-feature contracts passed.
- [x] Cross-user isolation verified by contract coverage.
- [ ] Full pytest suite green; blocked by 45 host execution-policy launcher
  failures.
- [ ] Browser, native-device, and human UAT; unavailable in this environment.
- [ ] Peer review; no secondary reviewer is assigned.

