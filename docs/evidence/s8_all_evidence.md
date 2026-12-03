# S8-ALL Evidence: Primary Journey UAT

## Scope and status

- **Issue:** #112 — `[Sprint 8] [S8-ALL] UAT on the primary journeys`
- **Pull Request:** #214 (`feature/s8-all` → `dev`)
- **Backend / PostgreSQL & MiniLM CI baseline commits:** `c3c8aaf527706052e9ebec60c536b1488b02f51f` (PostgreSQL API isolation) and `4ae8a51a23b7c48fe58168c6b9bb9609dfc06415` (MiniLM negative regression + evidence)
- **Browser Playwright E2E expansion:** `frontend-react/e2e/s8-all-journeys.spec.ts`, `frontend-react/e2e/s8-all-api-watchlist.spec.ts`, `frontend-react/playwright.config.ts`, `frontend-react/playwright.api.config.ts`, `frontend-react/package.json`
- **Evidence date:** 2026-12-03
- **Decision:** Automated backend, API-to-PostgreSQL cross-user isolation, expanded React Playwright browser journeys (against `fixture-server.mjs`), React Jest/build, and Flutter unit/journey checks pass. **Human/deployed UAT and the Sprint 8 exit gate remain NOT VERIFIED / BLOCKED.** No stakeholder sign-off or Sprint-exit exception exists.

> **Important:** All Playwright browser specs execute against `frontend-react/e2e/fixture-server.mjs` with synthetic personas (`learner-a`, `learner-b`, `REACT_APP_ENABLE_REAL_AUTH=false`), **not** live FastAPI + PostgreSQL 16 or deployed staging infrastructure. Neither fixture browser E2E nor CI runs substitute for human/deployed UAT.

---

## Automated verification (`4ae8a51a` CI + local expanded Playwright/React checks)

| Area | Command / CI run | Result | Boundaries |
| --- | --- | --- | --- |
| Backend full & PostgreSQL 16 suite | [Backend Postgres Tests run 47138423518](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47138423518) (`4ae8a51a`) | **`@pytest.mark.postgres`:** **39 passed** (`4,372 deselected`). **Full suite:** **4,403 passed, 4 skipped, 2 xfailed, 2 xpassed, 0 failed**. | Runs against PostgreSQL 16 + `pgvector` with Alembic migrations applied (`finex` schema). Includes API-to-PostgreSQL cross-user isolation (`backend/tests/db/test_s8_api_postgres_isolation.py`) across paper trading (`BUY` + `SELL` + SQL ledger), portfolios, goals, watchlists, and local onboarding (`draft` + `consent`). The 2 `xpassed` checks are stale `xfail` markers on `/api/v1/ai/chat` and `/api/v1/ai/feedback` in `tests/security/test_prototype_routes_require_auth.py`. |
| Backend quality & migrations | [Backend Quality Gates run 47138423163](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47138423163) (`4ae8a51a`) | **`pytest -m "not postgres"`:** **4,364 passed, 4 skipped, 39 deselected, 2 xfailed, 2 xpassed, 0 failed**. Ruff lint/format, `mypy` (243 files, 0 issues), Alembic migration `upgrade`/`downgrade`/`upgrade`, and Fake-LLM AI eval (**77 / 77 passed**) passed. | The 39 deselected cases are `@pytest.mark.postgres`, verified in run `47138423518`. |
| React unit, TypeScript, parity & build (local pre-commit & CI) | Local (`4ae8a51a` + E2E commit): `tsc.cmd --noEmit`; `CI=true node .\node_modules\react-scripts\bin\react-scripts.js test --watchAll=false --runInBand`; `CI=true npm.cmd run build`. CI PR merge-ref (`47138423104` on `4ae8a51a`): React job | Local (`feature/s8-all` base `cc95250c`): `tsc --noEmit` **0 errors**; Jest **50 suites / 950 tests passed**; `craco build` **Compiled successfully** (`288.74 kB` JS, `7.69 kB` CSS gzip). CI PR merge-ref (`47138423104`): **52 suites / 991 tests passed** + **2 native-parity suites / 569 tests passed**. | Unit, native-byte parity, accessibility, and production bundle checks only; see Playwright rows below for real browser flows. |
| React Playwright E2E — Fixture Market & Auth/Paper Flows (`playwright.config.ts`) | Local (`3120`/`8120`): `$env:CI="true"; $env:FINEX_E2E_APP_PORT="3120"; $env:FINEX_E2E_API_PORT="8120"; .\node_modules\.bin\playwright.cmd test` + CI `React E2E Tests` (`frontend-react-e2e.yml`) | **10 passed (2.7m), 0 failed** (`e2e-1-core-journey.spec.ts` `2 passed`; `s8-all-journeys.spec.ts` `5 passed`; `s8-ni01-responsive.spec.ts` `3 passed`). | Exercises Chromium against `fixture-server.mjs`: mock-login (`learner-a`/`learner-b`), unknown-alias `422`, consent decline & withdrawal gating, logout & server token revocation (`401`), two-user concurrent context isolation (profile & paper account), market search/outage (`DOWN`), watchlist add/remove/empty state, paper `BUY`, `SELL`, invalid quantity (`0`/empty/server `422`), insufficient cash (`409`), over-sell (`409`), and idempotency replay (`200` after transient `503` without double-debit). Runs against `fixture-server.mjs` and `REACT_APP_MARKET_MODE=fixture` (watchlist list/remove in memory), not FastAPI/PostgreSQL. |
| React Playwright E2E — API-mode Watchlist Error & Two-User Isolation (`playwright.api.config.ts`) | Local (`3121`/`8121`): `$env:CI="true"; $env:FINEX_E2E_APP_PORT="3121"; $env:FINEX_E2E_API_PORT="8121"; .\node_modules\.bin\playwright.cmd test --config=playwright.api.config.ts` | **2 passed (1.2m), 0 failed** (`s8-all-api-watchlist.spec.ts`). | Runs Chromium with `REACT_APP_MARKET_MODE=api` against `fixture-server.mjs`: Watchlist HTTP `503` error banner + `Retry` recovery (`watchlist-error` -> `watchlist-empty`) and cross-user HTTP `/api/v1/watchlists` isolation (`learner-a` adds/removes `AAPL`, `learner-b` sees empty watchlist). Uses `fixture-server.mjs` HTTP state, not PostgreSQL. |
| Flutter unit, parity & analysis | [S1 UAT Evidence run 47138423104](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47138423104) — Flutter job (`4ae8a51a`) | `flutter analyze` and `flutter test`: **901 passed, 4 skipped**. | 4 optional native S1/S2/S3 corpus-replay tests skipped when native capture pairs are absent. `flutter build windows --debug` (`frontend-flutter-quality.yml`) and live Flutter-to-backend/device GUI E2E were **not run** (**NOT VERIFIED**). |
| Release & secret gate | [R0-S2 Release Evidence run 47138422786](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47138422786) (`4ae8a51a`) | **Passed**, including Gitleaks `v8.30.0` synthetic red probe + committed HEAD snapshot secret scan. | Checks tracked `HEAD` snapshot only (`0` JWT occurrences in `docs/`), not intermediate branch commit `f9c3d36a`. |

The earlier historical report of 45 failures (`docs/evidence/artifacts/s8_all_a73a957/`) had no preserved raw tracebacks or test IDs and could not be reproduced; later full backend CI runs completed with `0 failed`.

---

## Coverage boundaries

| Requirement | Evidence available | Status |
| --- | --- | --- |
| Automated backend unit, contract, migration & PostgreSQL suite | `4,403 passed` in Postgres CI `47138423518`; `4,364 passed` in Quality CI `47138423163`; `39 passed` in `@pytest.mark.postgres`. | Verified for automated suite only |
| PostgreSQL two-user HTTP API isolation — Paper orders (`BUY` & `SELL`), account, positions & SQL ledger | `test_paper_api_isolates_jwt_users_and_postgres_ledger` in `backend/tests/db/test_s8_api_postgres_isolation.py` (`47138423518`): authenticated User A & User B JWTs against `/api/v1/paper/orders` (`BUY` + `SELL`), `/account`, `/positions`, `/orders`, unauthenticated `401`, and `finex.paper_ledger` / `finex.paper_orders` SQL row isolation; repo idempotency in `test_s2_pa04_paper_orders.py`. | **Verified (automated API + Postgres 16 CI)** |
| PostgreSQL two-user HTTP API isolation — Portfolios, Goals, Watchlists & Local Onboarding (`draft` + `consent`) | `test_portfolio_goal_and_watchlist_apis_isolate_jwt_users_in_postgres` (`POST` + cross-user `GET` `[]` and `GET /{id}` `404` on `/api/v1/portfolios`, `/api/v1/goals`, `/api/v1/watchlists`) and `test_local_onboarding_api_isolates_postgres_backed_personas` (`/api/v1/local-auth/mock-login`, `/api/v1/local-onboarding/state`, `PUT /draft`, `POST /consent` backed by `PostgresLocalApplicationStore`). Cross-user HTTP `PATCH`/`DELETE`, Postgres `/api/v1/alerts`, and legacy in-memory `/api/v1/users/me/profile` + `/api/v1/onboarding/complete` remain outside this suite. | **Verified for covered routes; listed sub-flows out of scope** |
| MiniLM fallback (`3424896c`, `4ae8a51a`) | `minilm_embedding_adapter.py` catches only `TypeError` matching `Pooling.__init__()` + `word_embedding_dimension`; `tests/unit/test_minilm_adapter.py` (`21 passed`) covers both fallback and non-fallback on unrelated `TypeError`. | **Verified (unit tests)** |
| React Playwright browser flows against `fixture-server.mjs` | `10 passed` under `playwright.config.ts` (`s8-all-journeys.spec.ts` + existing specs) + `2 passed` under `playwright.api.config.ts` (`s8-all-api-watchlist.spec.ts`). Covers consent decline & withdrawal, logout & token revocation, two-user concurrent isolation, watchlist add/remove/empty/HTTP error+retry, paper `BUY` & `SELL`, invalid quantity, insufficient cash, over-sell, and idempotency replay. | **Verified against `fixture-server.mjs`** |
| Browser E2E against live FastAPI + PostgreSQL 16 & real email/password credentials | Not executed in Chromium (`fixture-server.mjs` used instead; `REACT_APP_ENABLE_REAL_AUTH=false`). Note: local workstation has no PostgreSQL/Docker service running. | **NOT VERIFIED** |
| Flutter Windows desktop build (`flutter build windows --debug`) and live Flutter-to-backend/device GUI E2E | Flutter SDK is not installed locally and `frontend-flutter-quality.yml` did not run on PR #214 (`flutter test` `901 passed, 4 skipped` ran via S1 UAT Evidence CI). | **NOT VERIFIED** |
| Human / deployed UAT & Sprint 8 exit-gate stakeholder sign-off (FinEx Handbook v1 pp. 3, 34, 37; Issue #112) | No human tester session in a deployed/staging environment, no timestamped manual test report, no stakeholder acceptance (Syona / Anand), and no approved Sprint-exit-gate exception exist. Hardcoded prototype records in `backend/app/routers/release_handover.py` (`_SIGNOFF_STORE`) are NOT deployed UAT evidence. | **NOT VERIFIED / BLOCKED** |

---

## Security & history disposition

- Intermediate commit `f9c3d36a` introduced 20 generated JWT lines in `docs/evidence/artifacts/s8_all_a73a957/backend-pytest-full.txt`.
- Commit `1be982cb` redacted all 20 lines (`0` JWT matches under `docs/` from `1be982cb` onward, verified by `R0-S2 Release Evidence` run `47138422786`).
- Git history was not rewritten; PR `#214` **must be squash-merged** (never merge-committed) once unblocked so intermediate commit `f9c3d36a` does not enter `dev`.

---

## Remaining blockers to merge / close Issue #112

- [ ] **MANDATORY BLOCKER:** Execute genuine human/deployed UAT across primary journeys in a deployed/staging environment and record stakeholder sign-off (named tester, environment, timestamps, journey results, and Syona/stakeholder approval), **or** record an authorized Sprint 8 exit-gate exception with named owner and accepted mitigation.
- [ ] Run `flutter build windows --debug`, live Flutter-to-backend E2E, and live FastAPI+PostgreSQL Playwright browser verification (or formally cover those exclusions under the authorized Sprint 8 exception).
