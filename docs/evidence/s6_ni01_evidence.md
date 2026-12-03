# S6-NI01 Evidence: News Page and Sentiment Badge on Market Views

- **Task ID:** `S6-NI01`
- **Issue:** `#92` (`[Sprint 6] [S6-NI01] News page and sentiment badge on market views`)
- **Sprint:** Sprint 6 — Grounded AI Assistant & Controlled Smart Alerts
- **Assignee:** Nilisha Bhole (`@NilishaBhole`)
- **Reviewer:** Payal (`@payalmude14-star`)
- **Feature Branch:** `feature/s6-ni01` (branched cleanly from `origin/dev` at `b18d5c3d8ed1955b78853fa0e0e9fb5cb049f278`)
- **Target Branch:** `dev`

---

## 1. Verified Prerequisites on `origin/dev`

1. **S6-MI01 (`#86` / PR `#204`)** — Merged into `dev` at commit `5bb8af54cb7e98af996443d593092a9428f4329b`. Provides pre-computed informational sentiment scoring (`positive`, `negative`, `neutral`, `is_informational: true`, disclaimer, model version).
2. **S6-PA01 (`#87` / PR `#221`)** — Merged into `dev` at commit `b18d5c3d8ed1955b78853fa0e0e9fb5cb049f278`. Provides:
   - `GET /api/v1/news?ticker=&sentiment=&page=1&page_size=20`
   - `GET /api/v1/news/tickers/{ticker}/sentiment?sentiment=&page=1&page_size=20`
   - Public user-independent read contract (`200` with identical responses across anonymous/authenticated roles in backend PR `#221` CI `backend/tests/security/test_s8_li01_auth_matrix.py` `228 passed`; `503` when PostgreSQL storage is unavailable).

---

## 2. Files Created & Modified

### Created
- `frontend-react/src/pages/NewsPage.tsx` — Educational Market News & Sentiment page wired to `GET /api/v1/news`.
- `frontend-react/src/pages/NewsPage.test.tsx` — Unit and API-contract tests for `NewsPage` and default `platformApi`.
- `docs/evidence/s6_ni01_evidence.md` — Verification and contract evidence document.

### Modified
- `frontend-react/src/services/platformApi.ts` — Added `SentimentLabel`, `NewsSentiment`, `NewsArticleItem`, `NewsPageResult`, `NewsQueryOptions`, `TickerSentimentQueryOptions`, `normalizeNewsTicker`, `parseNewsPageResult`, `listNews`, and `listTickerSentiment`.
- `frontend-react/src/pages/MarketPage.tsx` — Added compact ticker sentiment badge (`market-sentiment-panel`, `market-sentiment-loading`, `market-sentiment-badge`, `market-sentiment-note`) consuming `GET /api/v1/news/tickers/{ticker}/sentiment` inside `loadQuote(security)` without breaking quotes, freshness badges, watchlists, or N+1 requests.
- `frontend-react/src/App.tsx` — Wired protected `/news` route (`NewsPage`).
- `frontend-react/src/components/AppShell.tsx` & `frontend-react/src/components/LocalApplicationShell.tsx` — Added `/news` (`News`) navigation item.
- `frontend-react/src/pages/MarketPage.test.tsx` — Added ticker sentiment badge, empty/null fallback, non-inference under negative price moves, loading/error degradation, abort/stale-response protection, and regression assertions.
- `frontend-react/src/services/platformApi.test.ts` — Added `listNews` / `listTickerSentiment` HTTP query, bearer header, `503` propagation, ticker normalization/validation, and strict sentiment payload validation tests.
- `frontend-react/src/components/AppShell.test.tsx` — Added `/news` navigation link test.

---

## 3. Acceptance Criteria & Guardrails Coverage

1. **News page source, publication time, and informational note shown:**
   - Every article card renders headline, source (`Source unavailable` fallback if blank), `<time dateTime={published_at}>` formatted publication time (`Publication time unavailable` fallback if invalid), optional ticker badge and summary, safe external `http:`/`https:` links (`javascript:`/`data:` links rendered as non-clickable text), pre-computed sentiment badge (`Sentiment: Positive|Negative|Neutral|Unavailable`), and informational disclaimer note (`article.sentiment.disclaimer` or `DEFAULT_NEWS_INFORMATIONAL_NOTE`), plus top `EDUCATIONAL` `CapabilityBanner`.
2. **Sentiment badge on market views (`MarketPage.tsx`):**
   - Selecting a security fetches `listTickerSentiment(security.symbol, { pageSize: 1 }, signal)` once per selection using `AbortController` + monotonic request ID guards.
   - Displays `Sentiment: Positive`, `Sentiment: Negative`, `Sentiment: Neutral`, `Sentiment: Loading…`, or `Sentiment: Unavailable` with accessible `aria-label` (`Informational sentiment: ...`), `data-sentiment-status`, and `market-sentiment-note`.
   - Never infers sentiment from quote price change, never fabricates sentiment on empty/null/error responses, and never renders buy/sell or return-prediction recommendations.
3. **Strict contract parsing (`platformApi.ts`):**
   - `normalizeNewsTicker` enforces `^[A-Za-z0-9][A-Za-z0-9.-]{0,31}$` (throws `PlatformApiError(..., 'VALIDATION_ERROR')` otherwise).
   - `parseNewsPageResult` validates pagination bounds and rejects unexpected sentiment labels (e.g. `"bullish"`) or non-informational records (`is_informational !== true`) with `RESPONSE_INVALID`.

---

## 4. Verification Results

All frontend checks were executed on branch `feature/s6-ni01` before committing:

1. **TypeScript compiler check (`tsc --noEmit`):**
   - Command: `.\node_modules\.bin\tsc.cmd --noEmit`
   - Result: Passed (`exit 0`, 0 errors).

2. **Focused S6-NI01 Jest suites:**
   - Command: `node .\node_modules\react-scripts\bin\react-scripts.js test --watchAll=false --verbose --testMatch="**/src/**/*.test.{ts,tsx}" --testPathPattern="(NewsPage|MarketPage|platformApi|AppShell)\.test"`
   - Result: `4 passed, 4 total` suites (`NewsPage.test.tsx`, `MarketPage.test.tsx`, `platformApi.test.ts`, `AppShell.test.tsx`), `32 passed, 32 total` tests.

3. **Full React Jest suite (`CI=true`):**
   - Command: `node .\node_modules\react-scripts\bin\react-scripts.js test --watchAll=false --runInBand --testMatch="**/src/**/*.test.{ts,tsx}"`
   - Result: `52 passed, 52 total` suites, `991 passed, 991 total` tests, `0` failures, `0` skipped.

4. **Production build & CRA ESLint gate (`CI=true`):**
   - Command: `$env:CI="true"; npm.cmd run build` (`craco build`)
   - Result: `Compiled successfully.` (`303.96 kB` `build\static\js\main.063879b9.js`, `7.82 kB` `build\static\css\main.6ee5513b.css` gzip).

5. **Playwright E2E regression suite (isolated ports `3100` / `8110`):**
   - Command: `$env:CI="true"; $env:FINEX_E2E_APP_PORT="3100"; $env:FINEX_E2E_API_PORT="8110"; .\node_modules\.bin\playwright.cmd test`
   - Result: `5 passed (1.4m)` (`e2e-1-core-journey.spec.ts` & `s8-ni01-responsive.spec.ts`; screenshot artifacts regenerated during test run were restored via `git checkout -- docs/evidence/images/` so unrelated binary files are omitted).

6. **Whitespace/conflict check:**
   - Command: `git diff --check`
   - Result: Passed (`exit 0`).

### Verification Scope Note
- Local workstation does not run PostgreSQL/Docker; therefore, end-to-end backend PostgreSQL storage & role-isolation behavior for `/api/v1/news` and `/api/v1/news/tickers/{ticker}/sentiment` relies on merged prerequisite `S6-PA01` PR `#221` CI verification, while all frontend rendering, routing, contract validation, error isolation, and race/abort handling were directly tested here with mocked HTTP/`PlatformApiClient` boundaries.
