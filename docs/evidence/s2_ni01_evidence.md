# S2-NI01 Verification Evidence

- **Task ID:** `S2-NI01`
- **Sprint:** Sprint 2: Real market data, watchlist, paper trading
- **Assignee:** Nilisha (`@NilishaBhole`)
- **Reviewer:** Payal
- **Pre-requisites:** `S2-PA03` (#39) (API endpoints `/api/v1/market/*` and `/api/v1/watchlists`)

## 1. Summary of Changes

1. **[frontend-react/src/types/market.ts](../../frontend-react/src/types/market.ts)**
   - Extended `DataStatus` to cover all FinEx freshness states (`LIVE`, `DELAYED`, `END_OF_DAY`, `CACHED`, `MARKET_CLOSED`, `STALE`, `UNAVAILABLE`).
   - Added `DataFreshness` (`{ status, source, as_of, fetched_at, reason? }`), `MarketMode` (`'fixture' | 'api'`), `MarketServiceConfig`, `normalizeDataStatus`, and `getFreshnessBadgeMeta` (`FRESHNESS_BADGE_META`).
   - Extended `MarketQuote` (`priceAvailable`, `fetchedAt`, `reason`, `freshness`) and `WatchlistItem` (`securityId`, `exchange`, `currency`, `price`, `changeValue`, `changePercent`, `source`, `dataAsOf`, `dataStatus`, `freshness`) while preserving all existing fields.

2. **[frontend-react/src/services/marketService.ts](../../frontend-react/src/services/marketService.ts)**
   - Preserved all existing `marketService` method names and signatures: `search`, `getQuote`, `getWatchlist`, `addToWatchlist`, `removeFromWatchlist`.
   - Added configurable `fixture` and `api` modes (`REACT_APP_MARKET_MODE`, `REACT_APP_FINEX_API_BASE_URL`, `getMarketConfig()`, `configureMarketService()`, `resetMarketServiceConfig()`, `resetFixtureWatchlist()`).
   - Wired API mode to `/api/v1/market/search`, `/api/v1/market/quotes/{symbol}`, and `/api/v1/watchlists` (`GET`, `POST`, `DELETE`) with envelope unwrapping, Bearer authorization header support, request timeout handling, and strict `UNAVAILABLE` degradation on provider/network outages without fabricating prices.
   - Kept deterministic fixture mode with NSE (`.NS`), BSE (`.BO`), US, and outage (`DOWN`) fixtures covering `CACHED`, `DELAYED`, `END_OF_DAY`, `MARKET_CLOSED`, `STALE`, and `UNAVAILABLE`.

3. **[frontend-react/src/pages/MarketPage.tsx](../../frontend-react/src/pages/MarketPage.tsx)**
   - Added true freshness status badge (`data-testid="quote-freshness-badge"` with `data-status`) displaying `Live`, `Delayed`, `End of day`, `Cached`, `Market closed`, `Stale`, or `Unavailable`.
   - Displayed `ANALYTICAL` capability & mode badge (`data-testid="market-mode-badge"`), exchange and currency in search results, `DataFreshness` source/timestamp/reason metadata, and honest unavailable price handling (never showing a fake `0.00` price when `UNAVAILABLE`).
   - Handled watchlist add busy/error states and search retry gracefully.

4. **[frontend-react/src/pages/WatchlistPage.tsx](../../frontend-react/src/pages/WatchlistPage.tsx)**
   - Added per-item freshness status badges (`data-testid="watchlist-freshness-badge-<SYMBOL>"` with `data-status`) resolved from `/watchlists` payload freshness or `marketService.getQuote(item.symbol)` fallback.
   - Displayed truthful price or `"Price unavailable"` when `UNAVAILABLE`, source/timestamp metadata, `ANALYTICAL` capability label, loading/empty/error/retry states, and per-item remove disabled/error handling.

5. **Unit & Component Tests**
   - Updated [frontend-react/src/services/marketService.test.ts](../../frontend-react/src/services/marketService.test.ts)
   - Updated [frontend-react/src/pages/MarketPage.test.tsx](../../frontend-react/src/pages/MarketPage.test.tsx)
   - Updated [frontend-react/src/pages/WatchlistPage.test.tsx](../../frontend-react/src/pages/WatchlistPage.test.tsx)

## 2. Verification Commands & Results

Executed from `frontend-react/`:

```powershell
npm.cmd test -- --watchAll=false
npx.cmd tsc --noEmit
npm.cmd run build
```

### Observed Output

- **Full Jest test suite (`npm.cmd test -- --watchAll=false`):**
  - `Test Suites: 25 passed, 25 total`
  - `Tests: 773 passed, 773 total`
  - `Snapshots: 0 total`
  - `Time: 103.159 s`
- **TypeScript type check (`npx.cmd tsc --noEmit`):**
  - Exited with code `0` (no errors).
- **Production build (`npm.cmd run build`):**
  - `Compiled successfully.`
  - `build/static/js/main.f0f6a6f3.js` (`101.81 kB` gzip)
  - `build/static/css/main.fc059074.css` (`3.79 kB` gzip)

## 3. Workspace & Git Notes

- Verified in extracted workspace `Finex-main (4)/Finex-main` (no `.git` directory or remote configured in this archive).
- Before opening the PR targeting `dev`, copy/commit the modified files on branch `feature/s2-ni01` (or `feature/S2-NI01-market-service`) branched from `dev` and verify against the live `S2-PA03` / `S2-PA06` backend routes.
