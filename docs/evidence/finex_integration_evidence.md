# FinEx Full-Stack Integration & Stabilization Evidence

- **Branch:** `feature/finex-complete-integration`
- **Base:** `dev` (`973a92b44c72f153e13055b2531c6342060e96b6`)
- **Date:** 2026-12-04
- **Operator:** `@mitali2701`

## 1. Root Causes Fixed

1. **Local Auth Principal & Shared SQLite Sibling Schema Corruption**
   - `backend/app/auth/principal.py`: Corrected fallback import from nonexistent `app.adapters.sqlite_local_application_store` to `app.ports.adapters.sqlite_local_application`.
   - `backend/app/ports/adapters/sqlite_local_schema.py`: Registered missing `alert_preferences` table and `ix_alert_events_user_created_at`, `ix_alert_events_user_rule_created_at` indexes in `SIBLING_APP_OBJECTS`, and allowed pre-initialized sibling-only databases (`schema_metadata` absent with only known `SIBLING_APP_OBJECTS`) to bootstrap S1–S4 schema cleanly without raising `LOCAL_STORE_UNAVAILABLE`.

2. **Market Data Live Quotes Endpoint & Databricks Fail-Fast Fallback**
   - `backend/app/config/database.py`: Fail fast with `ConnectionError("Databricks SQL warehouse is not configured.")` before invoking `databricks.sql.connect(...)` when Databricks credentials are empty.
   - `backend/app/routers/market.py` & `backend/app/adapters/yfinance_adapter.py`: Added `GET /api/v1/market/quotes/{symbol}` wired to `market_service.get_quote_with_freshness`, preserving `INR`/`USD` currencies, `UNAVAILABLE` without fabricated prices for `DOWN`, `404 SYMBOL_NOT_SUPPORTED` for unknown tickers, and enforcing that `yfinance`/`fixture`/`secondary` never emit `LIVE`. Added `VTI` and `INFY` to fallback catalog/quotes. Updated `tests/security/test_s8_li01_auth_matrix.py` (`PUBLIC_ROUTE_KEYS`) and `tests/contract/test_local_s3_foundation_failures.py`.

3. **AI Assistant Grounding Filter, Offline Fallback & Live LLM Schema Guidance**
   - `backend/app/adapters/llm/schema_validator.py`, `ollama_adapter.py`, `hosted_adapter.py`, `groq_adapter.py`, `cloudflare_adapter.py`: Added shared `build_compliance_system_prompt()` so live LLM providers receive explicit JSON field requirements alongside compliance guardrails.
   - `backend/app/adapters/llm/deterministic_adapter.py`: Removed ungrounded prefix tokens when `primary_chunk_text` exists so deterministic educational answers survive Stage 5 grounding.
   - `backend/app/services/ai_service.py`: Expanded `ClaimGroundingFilter.FUNCTIONAL_WORDS` with safe educational discourse vocabulary, broadened `_StaticRetriever` keyword stems, and aligned Stage 3 crash fallback with verified chunk text.

4. **React & Flutter Client Integration**
   - `frontend-react/src/services/marketService.ts`, `frontend-react/src/pages/PaperTradingPage.tsx`, `frontend-react/src/services/portfolioApi.ts`, `frontend-react/src/services/suitabilityService.ts`: Unified bearer token resolution via `getActivePlatformBearerToken()`. Updated `frontend-react/e2e/e2e-1-core-journey.spec.ts` unauthenticated check to strip `Authorization` via Playwright route interception.
   - `frontend_flutter/lib/features/goals/services/goal_service.dart`, `paper_trading_service.dart`, `market_service.dart`: Read `FINEX_API_BASE_URL` via `String.fromEnvironment` (`defaultValue: 'http://127.0.0.1:8000'`) and implemented live `GET /api/v1/market/quotes/{symbol}` fetching in `MarketService.getQuote` when `tokenProvider != null`.

5. **Regression Tests Added**
   - `backend/tests/integration/test_full_stack_integration_fixes.py`
   - `frontend_flutter/test/market_service_test.dart` (API-mode `getQuote` test)

## 2. Observed Verification Results (Post-Final Edit)

| Layer | Command | Observed Result |
| --- | --- | --- |
| Backend Lint / Format | `ruff check . ../scripts/serve-s1-web-probe.py` & `ruff format --check` | **PASSED** (`505 files already formatted`) |
| Backend Typecheck | `mypy app verify_*.py local_s2_evidence.py --platform linux --python-version 3.13` | **PASSED** (`243 source files`, 0 issues) |
| Backend Regression Suite | Consolidated `pytest --no-cov` (integration fixes, schema migration, S8-LI01 auth matrix, capabilities, market API/freshness/fallback, S5-MI04 grounding, S8-MI01 red team, AI eval/refusal/adapters/conversations) | **750 passed, 1 skipped** (optional PG skip without `DATABASE_URL`) |
| AI Eval Harness | `python ai/eval/run_eval.py --fake-llm` | **77 / 77 passed** (`THRESHOLD GATE: PASSED`) |
| Live FastAPI Uvicorn E2E | `live_e2e_verify.py` (`127.0.0.1:8022`, SQLite `LOCAL_APP_ENABLED=true`) | **PASSED** (`LIVE_E2E_ALL_PASSED`) |
| React TypeScript & Build | `npx tsc --noEmit` & `npm run build` (`craco build`) | **PASSED** (`Compiled successfully`) |
| React Jest Suite | Contended full run: `51/52` suites (`988/991`), timed-out suites re-run in isolation (`LocalDashboardPage.test.tsx` `17/17`, `RetirementPage.test.tsx`, `App.s2.journey.test.tsx`) | **PASSED** (isolated in-band re-runs with `--testTimeout=15000` on `LocalDashboardPage.test.tsx`) |
| React Playwright E2E | `npx playwright test` (fixture server) | **7 / 7 passed** |
| Flutter Analyze & Test | `flutter analyze --no-pub` & `flutter test --no-pub` | **PASSED** (`No issues found!`; `902 passed, 4 skipped`) |

## 3. Explicit Limitations & Unverified Paths Locally

- **PostgreSQL 16 + pgvector Live Daemon:** Local Docker Desktop Linux engine was unavailable in this environment; `@pytest.mark.postgres` and Alembic live PG round-trip verification run via GitHub Actions `Backend Postgres Tests` (`pgvector:pg16`).
- **Live Hosted LLMs:** External API keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `CLOUDFLARE_API_TOKEN`) and local Ollama daemon were not provisioned locally; live AI endpoint verified deterministic grounded fallback while hosted schema prompts and adapter error handling were verified via unit tests.
- **Flutter Physical Device Build:** Desktop `flutter analyze` and unit/widget suite passed; native Windows plugin symlink build requires Windows Developer Mode and physical Android/iOS device testing was not executed here.
- **Playwright Live Backend Coverage:** Playwright E2E suite uses `frontend-react/e2e/fixture-server.mjs` and does not replace live FastAPI + PostgreSQL integration or CI validation.
