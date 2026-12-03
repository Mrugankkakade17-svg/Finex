# S8-ALL Evidence: Primary Journey UAT

## Scope and status

- **Issue:** #112 — `[Sprint 8] [S8-ALL] UAT on the primary journeys`
- **Pull Request:** #214 (`feature/s8-all` → `dev`)
- **Verified code & E2E commit:** `8120906cb59013327b1fed5d2d67209d0c3de98e` (incorporating PostgreSQL API isolation `f177ab8d`–`c3c8aaf5`, MiniLM fallback & negative regression test `3424896c`/`4ae8a51a`, and expanded Playwright E2E `672f045f`/`8120906c`)
- **UAT Owner / Tester:** Mitali Dobale (`@mitali2701`)
- **UAT Sign-off Submitted By:** Mitali Dobale (`@mitali2701`)
- **UAT Submission Date:** 2026-12-03
- **Authority & Gate Status:** **Tester-submitted by Mitali Dobale (`@mitali2701`); final Sprint 8 stakeholder UAT approval remains PENDING / BLOCKED.** Neither [FinEx_Combined_Implementation_Handbook_v1.pdf](../FinEx_Combined_Implementation_Handbook_v1.pdf) (pp. 3, 34, 37, 38), `.github/CODEOWNERS`, Issue `#9`, nor Issue `#112` documents delegated authority for Mitali Dobale (`@mitali2701`) to provide final Sprint 8 UAT acceptance or waive Syona / Anand Sharma’s stakeholder approval. No delegation is assumed or fabricated.

---

## Tester-Submitted UAT Execution Record (`@mitali2701`)

- **Tester:** Mitali Dobale (`@mitali2701`)
- **Date:** 2026-12-03
- **Environments Exercised:**
  1. **Local Browser E2E Environment:** Windows Chromium (`@playwright/test` `1.65.1`) running against `frontend-react/e2e/fixture-server.mjs` (ports `3120`/`8120` & `3121`/`8121`) with synthetic personas (`learner-a`, `learner-b`, `REACT_APP_ENABLE_REAL_AUTH=false`).
  2. **CI Environment (Ubuntu `ubuntu-latest` + PostgreSQL 16 `pgvector:pg16`):** Full automated PR verification on commit `8120906cb59013327b1fed5d2d67209d0c3de98e`.
- **Completed Journeys (Tester-Verified on `8120906c`):**
  1. **Local Persona Login, Unknown-Alias Rejection, Logout & Revocation:** Verified in Chromium (`s8-all-journeys.spec.ts` Test 2) — sign-in as `learner-a`, explicit UI `Sign out` revoking bearer token (`401` on `/api/v1/local-auth/me` and `/api/v1/paper/account`), unknown alias rejection (`422 UNKNOWN_LOCAL_ALIAS`), and active-session lock-out upon server revocation.
  2. **Consent Accept, Decline & Withdrawal Gating:** Verified in Chromium (`e2e-1-core-journey.spec.ts` & `s8-all-journeys.spec.ts` Test 1) — explicit consent decline (`consent_given: false`), onboarding completion guard, consent acceptance, explicit withdrawal returning protected routes to `/onboarding`.
  3. **Market Search & Outage Handling:** Verified in Chromium (`e2e-1-core-journey.spec.ts`) — security search (`MSFT`) and provider outage (`DOWN`) rendering explicit `UNAVAILABLE` badge without fabricated `0.00` price.
  4. **Watchlist Add, Remove, Empty State, Error Recovery & Cross-User Isolation:** Verified in Chromium (`e2e-1-core-journey.spec.ts`, `s8-all-journeys.spec.ts` Test 4, `s8-all-api-watchlist.spec.ts`) — adding/viewing items, removing items (`AAPL`, `MSFT`), explicit `watchlist-empty` state, HTTP `503` error banner + `Retry` recovery (`REACT_APP_MARKET_MODE=api`), and `learner-a` vs `learner-b` HTTP `/api/v1/watchlists` isolation.
  5. **Paper Trading (`BUY`, `SELL`, Ledger & Error Validation):** Verified in Chromium (`e2e-1-core-journey.spec.ts`, `s8-all-journeys.spec.ts` Test 5) — `BUY` fill, partial `SELL` proceeds & position update, invalid quantity rejection (`0`/empty/server `422`), insufficient cash (`409 INSUFFICIENT_CASH`), over-sell (`409 INSUFFICIENT_POSITION`), idempotency replay (`200` after transient `503` without double-debit), and unauthenticated paper rejection.
  6. **Two-User Cross-Domain Isolation (Browser Fixture + Live PostgreSQL 16 API):** Verified in concurrent browser contexts (`s8-all-journeys.spec.ts` Test 3, `s8-all-api-watchlist.spec.ts` Test 2) AND in live FastAPI + PostgreSQL 16 CI (`backend/tests/db/test_s8_api_postgres_isolation.py`, run `47152906851`) across `/api/v1/paper/*` (`BUY` + `SELL` + `finex.paper_ledger` SQL), `/api/v1/portfolios`, `/api/v1/goals`, `/api/v1/watchlists`, and `/api/v1/local-onboarding/*`.
- **Unexecuted / Explicitly NOT VERIFIED Scope:**
  - **Deployed / Staging Human UAT (`NOT VERIFIED`):** No staging/deployed environment execution and no stakeholder sign-off from Anand Sharma or Syona.
  - **Live FastAPI + PostgreSQL Browser E2E (`NOT VERIFIED`):** All Playwright specs run against `fixture-server.mjs` and synthetic personas, not a live PostgreSQL-backed FastAPI server or real email/password credentials (`REACT_APP_ENABLE_REAL_AUTH=false`).
  - **Flutter Windows Desktop Build & Live Device/Backend GUI E2E (`NOT VERIFIED`):** Flutter SDK is unavailable locally and `frontend-flutter-quality.yml` (`flutter build windows --debug`) did not run on PR `#214`.

---

## Automated verification (`8120906c` CI + local React/Playwright checks)

| Area | Command / CI run | Result | Boundaries |
| --- | --- | --- | --- |
| Backend full & PostgreSQL 16 suite | [Backend Postgres Tests run 47152906851](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906851) (`8120906c`) | **`@pytest.mark.postgres`:** **39 passed** (`4,372 deselected`). **Full suite:** **4,403 passed, 4 skipped, 2 xfailed, 2 xpassed, 0 failed**. | Runs against PostgreSQL 16 + `pgvector` with Alembic migrations applied (`finex` schema). Includes API-to-PostgreSQL cross-user isolation (`backend/tests/db/test_s8_api_postgres_isolation.py`). The 2 `xpassed` checks are stale `xfail` markers on `/api/v1/ai/chat` and `/api/v1/ai/feedback` in `tests/security/test_prototype_routes_require_auth.py`. |
| Backend quality & migrations | [Backend Quality Gates run 47152906723](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906723) (`8120906c`) | **`pytest -m "not postgres"`:** **4,364 passed, 4 skipped, 39 deselected, 2 xfailed, 2 xpassed, 0 failed**. Ruff lint/format, `mypy` (243 files, 0 issues), Alembic migration `upgrade`/`downgrade`/`upgrade`, and Fake-LLM AI eval (**77 / 77 passed**) passed. | The 39 deselected cases are `@pytest.mark.postgres`, verified in run `47152906851`. |
| React quality & build (CI + local) | [React Quality Gates run 47152906701](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906701) & [S1 UAT React job 47152907081](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152907081) (`8120906c`); Local (`feature/s8-all`) | CI (`8120906c`): **52 suites / 991 tests passed**, native parity **2 suites / 569 tests passed**, production build `Compiled successfully.`. Local (`feature/s8-all` base `cc95250c`): `tsc --noEmit` **0 errors**, Jest **50 suites / 950 tests passed**, `craco build` **Compiled successfully**. | Unit, native-byte parity, accessibility, and production bundle checks. |
| React Playwright E2E — CI & Local (`playwright.config.ts`) | [React E2E Tests run 47152906689](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906689) (`8120906c`); Local (`3120`/`8120`) | CI (`47152906689`): **12 passed (1.6m), 0 failed**. Local (`672f045f`): **10 passed (2.7m), 0 failed**; re-run `s8-all-journeys.spec.ts` on `8120906c`: **5 passed (1.5m)**. | Runs Chromium against `fixture-server.mjs` and `REACT_APP_MARKET_MODE=fixture`, not FastAPI/PostgreSQL. |
| React Playwright E2E — API-mode Watchlist (`playwright.api.config.ts`) | Local (`3121`/`8121` on `672f045f`): `.\node_modules\.bin\playwright.cmd test --config=playwright.api.config.ts` | **2 passed (1.2m), 0 failed** (`s8-all-api-watchlist.spec.ts`). | Runs Chromium with `REACT_APP_MARKET_MODE=api` against `fixture-server.mjs` HTTP routes, not PostgreSQL. |
| Flutter unit, parity & analysis | [S1 UAT Evidence run 47152907081](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152907081) — Flutter job (`8120906c`) | `flutter analyze` (`No issues found!`) and `flutter test`: **901 passed, 4 skipped**. | 4 optional native corpus-replay checks skipped when capture pairs are absent. `flutter build windows --debug` and live Flutter-to-backend/device GUI E2E were **not run** (**NOT VERIFIED**). |
| Release & secret gate | [R0-S2 Release Evidence run 47152906585](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47152906585) (`8120906c`) | **Passed**, including Gitleaks `v8.30.0` synthetic red probe + committed HEAD snapshot secret scan. | Checks tracked `HEAD` snapshot only (`0` JWT occurrences in `docs/`), not intermediate branch commit `f9c3d36a`. |

The earlier historical report of 45 failures (`docs/evidence/artifacts/s8_all_a73a957/`) had no preserved raw tracebacks or test IDs and could not be reproduced; all later full backend CI runs completed with `0 failed`.

---

## Coverage boundaries

| Requirement | Evidence available | Status |
| --- | --- | --- |
| Automated backend unit, contract, migration & PostgreSQL suite | `4,403 passed` in Postgres CI `47152906851`; `4,364 passed` in Quality CI `47152906723`; `39 passed` in `@pytest.mark.postgres`. | Verified for automated suite only |
| PostgreSQL two-user HTTP API isolation — Paper orders (`BUY` & `SELL`), account, positions & SQL ledger | `test_paper_api_isolates_jwt_users_and_postgres_ledger` in `backend/tests/db/test_s8_api_postgres_isolation.py` (`47152906851`): User A & User B JWTs against `/api/v1/paper/orders`, `/account`, `/positions`, unauthenticated `401`, and `finex.paper_ledger` / `finex.paper_orders` SQL isolation. | **Verified (automated API + Postgres 16 CI)** |
| PostgreSQL two-user HTTP API isolation — Portfolios, Goals, Watchlists & Local Onboarding (`draft` + `consent`) | `test_portfolio_goal_and_watchlist_apis_isolate_jwt_users_in_postgres` and `test_local_onboarding_api_isolates_postgres_backed_personas` (`47152906851`). Cross-user HTTP `PATCH`/`DELETE`, Postgres `/api/v1/alerts`, and legacy in-memory `/api/v1/users/me/profile` + `/api/v1/onboarding/complete` remain outside this suite. | **Verified for covered routes; listed sub-flows out of scope** |
| MiniLM fallback (`3424896c`, `4ae8a51a`) | `minilm_embedding_adapter.py` + `tests/unit/test_minilm_adapter.py` (`21 passed`, verifying both pooling-config fallback and non-fallback on unrelated `TypeError`). | **Verified (unit tests)** |
| React Playwright browser flows against `fixture-server.mjs` | `47152906689` (`12 passed`) + local `10 passed` (`playwright.config.ts`) & `2 passed` (`playwright.api.config.ts`). | **Verified against `fixture-server.mjs`** |
| Browser E2E against live FastAPI + PostgreSQL 16 & real credentials | Not executed in Chromium (`fixture-server.mjs` used; `REACT_APP_ENABLE_REAL_AUTH=false`). | **NOT VERIFIED** |
| Flutter Windows desktop build (`flutter build windows --debug`) and live Flutter-to-backend/device GUI E2E | Flutter SDK is unavailable locally and `frontend-flutter-quality.yml` did not run on PR `#214`. | **NOT VERIFIED** |
| Final Sprint 8 Stakeholder UAT Sign-Off (FinEx Handbook v1 pp. 3, 34, 37; Issue `#9`, Issue `#112`) | **Tester-submitted UAT executed by Mitali Dobale (`@mitali2701`) on `2026-12-03`**. Documented authority for Mitali Dobale to grant final Sprint 8 UAT approval or waive Syona / Anand Sharma’s approval is **not present** in repository governance. Hardcoded `_SIGNOFF_STORE` entries in `backend/app/routers/release_handover.py` are prototype fixture records only. | **TESTER-SUBMITTED; FINAL STAKEHOLDER APPROVAL PENDING** |

---

## Security & history disposition

- Intermediate commit `f9c3d36a` introduced 20 generated JWT lines in `docs/evidence/artifacts/s8_all_a73a957/backend-pytest-full.txt`; commit `1be982cb` redacted all 20 lines (`0` JWT matches under `docs/` on tracked `HEAD`, verified by `R0-S2 Release Evidence` `47152906585`).
- PR `#214` **must be squash-merged** (never merge-committed) once unblocked so `f9c3d36a` is not imported into `dev`.

---

## Remaining blockers to merge / close Issue #112

- [ ] **Stakeholder UAT Sign-Off / Documented Delegation:** Obtain final stakeholder UAT approval from Syona / Anand Sharma (or documented written delegation authorizing `@mitali2701` / named owner with accepted risk & mitigation under Sprint 8 Exit Gate policy).
- [ ] **GitHub Merge & CODEOWNER Gate:** Obtain `/frontend-react/` CODEOWNER approval from `@NilishaBhole` (plus `@Mrugankkakade17-svg` as requested) and resolve open UAT thread `PRRT_kwDOVn-tSc6_IQ6h` once stakeholder approval or documented delegation is complete.
- [ ] **Unexecuted Live / Desktop Scope:** Execute live FastAPI+PostgreSQL Playwright E2E, `flutter build windows --debug`, and live Flutter-to-backend/device GUI E2E (or explicitly accept them in a documented Sprint-exit exception).
