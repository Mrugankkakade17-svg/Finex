# S8-ALL Evidence: Primary Journey UAT

## Scope and status

- **Issue:** #112 — `[Sprint 8] [S8-ALL] UAT on the primary journeys`
- **Pull Request:** #214 (`feature/s8-all` → `dev`)
- **Primary-journey baseline commit (`Playwright` & repo Postgres ledger test):** `3e0f67a0c5c2ab2356dd3ac5536c054c60a037cb`
- **Latest application-code & test commit verified by full CI:** `c3c8aaf527706052e9ebec60c536b1488b02f51f` (adds `f177ab8d`, `479921f6`, `c3c8aaf5` on top of `3424896ca7373c69117ee031b1aea1b0d80c12ab`)
- **Evidence date:** 2026-12-03
- **Decision:** Automated backend, API-to-PostgreSQL cross-user isolation, React unit/build, and Flutter unit/journey checks passed on `c3c8aaf5`. **Human/deployed UAT and the Sprint 8 exit gate remain NOT VERIFIED / BLOCKED.** No stakeholder sign-off or Sprint-exit exception exists.

> **Important:** `React E2E Tests` (`Playwright E2E (Fixture Provider)`) ran on earlier commit `3e0f67a` (`47088892504`) because `frontend-react/**` has no changes after `3e0f67a`. Playwright runs against `frontend-react/e2e/fixture-server.mjs`, not FastAPI/PostgreSQL. Neither fixture tests nor CI workflows are treated as human or deployed UAT.

---

## Automated verification (`c3c8aaf5` and cited earlier Playwright SHA `3e0f67a`)

| Area | CI run & commit | Result | Boundaries |
| --- | --- | --- | --- |
| Backend full & PostgreSQL 16 suite | [Backend Postgres Tests run 47131610451](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47131610451) (`c3c8aaf5`) | **`@pytest.mark.postgres`:** **39 passed** (`4,371 deselected`). **Full suite:** **4,402 passed, 4 skipped, 2 xfailed, 2 xpassed, 0 failed**. | Runs against PostgreSQL 16 + `pgvector` with Alembic migrations applied (`finex` schema). Includes API-to-PostgreSQL cross-user isolation (`backend/tests/db/test_s8_api_postgres_isolation.py`) across paper trading (`BUY` + `SELL` + ledger SQL), portfolios, goals, watchlists, and local onboarding (`draft` + `consent`). The 2 `xpassed` checks are stale `xfail` markers on `/api/v1/ai/chat` and `/api/v1/ai/feedback` in `tests/security/test_prototype_routes_require_auth.py`. |
| Backend quality & migrations | [Backend Quality Gates run 47131610392](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47131610392) (`c3c8aaf5`) | **`pytest -m "not postgres"`:** **4,363 passed, 4 skipped, 39 deselected, 2 xfailed, 2 xpassed, 0 failed**. Ruff lint/format, `mypy` (243 files, 0 issues), Alembic migration `upgrade`/`downgrade`/`upgrade`, and Fake-LLM AI eval (**77 / 77 passed**) passed. | The 39 deselected cases are `@pytest.mark.postgres`, verified in run `47131610451`. |
| React quality, parity & build | [S1 UAT Evidence run 47131610446](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47131610446) — React job (`c3c8aaf5`) | Native S1/S2 parity: **2 suites / 569 tests passed**. Full React unit/a11y suite: **51 suites / 977 tests passed**. Production build compiled (`299.82 kB` JS, `7.82 kB` CSS gzip). | Unit, native-byte parity, accessibility, and production bundle verification only; does not launch a browser against FastAPI/PostgreSQL. |
| React Playwright browser E2E | [React E2E run 47088892504](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47088892504) (`3e0f67a`, latest commit touching `frontend-react/**`) | **5 passed** (`e2e-1-core-journey.spec.ts`, `s8-ni01-responsive.spec.ts`). | Runs against `frontend-react/e2e/fixture-server.mjs`, **not** FastAPI/PostgreSQL, and manually mirrors `finex_access_token` into `sessionStorage`. Covers `learner-a` mock login, consent accept/onboarding, `MSFT`/`DOWN` search, `Add to Watchlist` + `/watchlist`, 1 paper `BUY`, 1 unauthenticated paper rejection, and responsive/axe checks. Does **not** cover invalid credentials, logout/revocation, consent decline/withdrawal, two-user browser isolation, watchlist removal/empty/error states, or paper `SELL`, insufficient cash, and idempotency replay in the browser (**NOT VERIFIED**). |
| Flutter unit, parity & analysis | [S1 UAT Evidence run 47131610446](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47131610446) — Flutter job (`c3c8aaf5`) | `flutter analyze` and `flutter test`: **901 passed, 4 skipped**. | 4 optional native S1/S2/S3 corpus-replay tests skipped cleanly when native capture pairs are absent. `flutter build windows --debug` (`frontend-flutter-quality.yml`) and live Flutter-to-backend/device GUI E2E were **not run** (**NOT VERIFIED**). |
| Release & secret gate | [R0-S2 Release Evidence run 47131610629](https://github.com/Mrugankkakade17-svg/Finex/actions/runs/47131610629) (`c3c8aaf5`) | **Passed**, including Gitleaks `v8.30.0` synthetic red probe + committed HEAD snapshot secret scan. | Checks tracked `HEAD` snapshot only (`0` JWT occurrences in `docs/` at `c3c8aaf5`), not intermediate branch commits (`f9c3d36`). |

The earlier historical report of 45 failures and its Windows PowerShell-launcher attribution (`docs/evidence/artifacts/s8_all_a73a957/`) had no preserved raw tracebacks or test IDs and could not be reproduced; the later CI runs above completed with `0 failed`.

---

## Coverage boundaries

| Requirement | Evidence available | Status |
| --- | --- | --- |
| Automated backend unit, contract, migration & PostgreSQL suite | `4,402 passed` in Postgres CI `47131610451`; `4,363 passed` in Quality CI `47131610392`; `39 passed` in `@pytest.mark.postgres`. | Verified for automated suite only |
| PostgreSQL two-user HTTP API isolation — Paper orders (`BUY` & `SELL`), account, positions & SQL ledger | `test_paper_api_isolates_jwt_users_and_postgres_ledger` in `backend/tests/db/test_s8_api_postgres_isolation.py` (`47131610451`): authenticated User A & User B JWTs against `/api/v1/paper/orders` (`BUY` + `SELL`), `/account`, `/positions`, `/orders`, unauthenticated `401`, and `finex.paper_ledger` / `finex.paper_orders` SQL row isolation; repo idempotency in `test_s2_pa04_paper_orders.py`. | **Verified (automated API + Postgres 16 CI)** |
| PostgreSQL two-user HTTP API isolation — Portfolios, Goals, Watchlists & Local Onboarding (`draft` + `consent`) | `test_portfolio_goal_and_watchlist_apis_isolate_jwt_users_in_postgres` (`POST` + cross-user `GET` `[]` and `GET /{id}` `404` on `/api/v1/portfolios`, `/api/v1/goals`, `/api/v1/watchlists`) and `test_local_onboarding_api_isolates_postgres_backed_personas` (`/api/v1/local-auth/mock-login`, `/api/v1/local-onboarding/state`, `PUT /draft`, `POST /consent` backed by `PostgresLocalApplicationStore`). Cross-user HTTP `PATCH`/`DELETE`, Postgres `/api/v1/alerts`, and legacy in-memory `/api/v1/users/me/profile` + `/api/v1/onboarding/complete` were not added to this suite. | **Verified for covered routes; listed sub-flows out of scope** |
| MiniLM fallback (`3424896`) | `minilm_embedding_adapter.py` catches only `TypeError` matching `Pooling.__init__()` + `word_embedding_dimension` and falls back to `AutoTokenizer`/`AutoModel`; `tests/unit/test_minilm_adapter.py` verifies both the pooling-config fallback and non-fallback on unrelated `TypeError`. | **Verified (unit tests)** |
| React Playwright primary journey vs missing negative/CRUD/real-backend browser flows | `47088892504` (`5 passed`) exercises happy-path `fixture-server.mjs` only; real FastAPI+Postgres browser E2E and negative/CRUD cases (`SELL`, insufficient cash, idempotency replay, watchlist remove/empty/error, credential failure/logout, consent decline/withdrawal, two-user browser session isolation) did not run. | **PARTIAL / listed gaps NOT VERIFIED** |
| Flutter Windows desktop build (`flutter build windows --debug`) and live Flutter-to-backend/device GUI E2E | `frontend-flutter-quality.yml` did not run on PR #214; `flutter test` (`901 passed, 4 skipped`) ran with fake/harness layers. | **NOT VERIFIED** |
| Human / deployed UAT & Sprint 8 exit-gate stakeholder sign-off (FinEx Handbook v1 pp. 3, 34, 37; Issue #112) | No human tester session in a deployed/staging environment, no timestamped manual test report, no stakeholder acceptance (Syona / Anand), and no approved Sprint-exit-gate exception exist. Hardcoded prototype records in `backend/app/routers/release_handover.py` (`_SIGNOFF_STORE`) are NOT deployed UAT evidence. | **NOT VERIFIED / BLOCKED** |

---

## Security & history disposition

- Intermediate commit `f9c3d36a` introduced 20 generated JWT lines in `docs/evidence/artifacts/s8_all_a73a957/backend-pytest-full.txt`.
- Commit `1be982cb` redacted all 20 lines (`0` JWT matches under `docs/` from `1be982cb` onward, confirmed at `c3c8aaf5` and verified by `R0-S2 Release Evidence` run `47131610629`).
- Git history was not rewritten; PR `#214` **must be squash-merged** (never merge-committed) once unblocked so intermediate commit `f9c3d36a` does not enter `dev`.

---

## Remaining blockers to merge / close Issue #112

- [ ] **MANDATORY BLOCKER:** Execute genuine human/deployed UAT across primary journeys in a deployed/staging environment and record stakeholder sign-off (named tester, environment, timestamps, journey results, and Syona/stakeholder approval), **or** record an authorized Sprint 8 exit-gate exception with named owner and accepted mitigation.
- [ ] Optional / Issue #112 completion scope: Expand Playwright browser E2E to cover real backend/negative/CRUD/two-user cases (or formally scope them into an approved exception) and run `flutter build windows --debug` + live Flutter-to-backend verification.
