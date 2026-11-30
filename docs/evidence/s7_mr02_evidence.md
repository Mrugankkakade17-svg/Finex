# S7-MR02 Evidence: Flutter Market and Watchlist Screens on the New API

## 1. Issue Details
- **Issue:** #101 — `[Sprint 7] [S7-MR02] Flutter: market and watchlist screens on the new API`
- **Task ID:** `S7-MR02`
- **Sprint:** Sprint 7: Production Hardening, Observability & RC Gate
- **Assignee / Owner:** Mrugnak (`@Mrugankkakade17-svg`)
- **Secondary Reviewer:** Nilisha (`@NilishaBhole`)
- **Feature Branch:** `feature/s7-mr02`
- **Target Base Branch:** `dev`
- **Primary Acceptance Criterion:** `flutter test green`

---

## 2. Dependency Verification (S2-PA03)
- **Task:** `S2-PA03` — Instrument master, search (NSE, BSE, US), OHLCV history, market calendar
- **Issue:** #39
- **Backend Verified Endpoints:**
  - `GET /api/v1/market/instruments?query=&exchange=&limit=` (`backend/app/routers/market.py`) — Cross-market instrument search returning `{ items: [{ symbol, name, exchange, asset_class, currency }], count }` inside the FinEx `APIResponse` envelope.
  - `GET /api/v1/watchlists` & `POST /api/v1/watchlists` (`backend/app/routers/watchlists.py`) — User-scoped watchlist listing and creation behind `get_current_principal`.
  - `GET /api/v1/watchlists/{id}/items`, `PUT /api/v1/watchlists/{id}/items/{instrument_id}`, `DELETE /api/v1/watchlists/{id}/items/{instrument_id}` — Idempotent watchlist item CRUD with user isolation.

---

## 3. Existing Flutter Architecture & Scope
- Inspected `frontend_flutter/lib/features/market/` and `frontend_flutter/lib/core/router/app_router.dart`.
- Preserved existing working routes (`/market` -> `LocalMarketPage`, `/watchlist` -> `LocalWatchlistsPage`) and persistent storage in `app_router.dart` with zero breaking changes.
- Refactored the legacy mock-only `MarketService`, `MarketPage`, and `WatchlistPage` to use the production HTTP API (`/api/v1/market/instruments` and `/api/v1/watchlists`) with `LocalSession` bearer token injection, following the established `PaperTradingService` / `PaperTradingPage` pattern.
- Note on Quotes: `backend/app/routers/market.py` does not currently expose a `GET /api/v1/market/quotes/{symbol}` route, so `MarketService.getQuote()` continues to serve deterministic fixture quotes (including `kUnavailableSymbol = 'DOWN'` for testing `PRICE_UNAVAILABLE` UI states).

---

## 4. Files Changed

### Modified Source Files
- `frontend_flutter/lib/features/market/models/market_models.dart`
  - Added `parseDataStatus()` helper mapping backend `DataFreshness` strings (`LIVE`, `DELAYED`, `END_OF_DAY`, `CACHED`, `STALE`, `UNAVAILABLE`).
  - Added `MarketSecurity.fromJson` & `toJson`, `MarketQuote.fromJson`, `WatchlistItem.fromJson`, and `WatchlistSummary.fromJson`.
- `frontend_flutter/lib/features/market/services/market_service.dart`
  - Added `MarketException` for structured API error propagation.
  - Replaced mock-only singleton with an HTTP-backed `MarketService({baseUri, client, tokenProvider})` constructor, retaining `MarketService.fixture()` for backward-compatible fixture mode.
  - Added fail-closed `_headers()` requiring a valid bearer token when `tokenProvider` is configured (`UNAUTHENTICATED` 401 otherwise).
  - Added `_unwrap()` to unwrap the standard FinEx `{ status, message, data }` response envelope.
  - Wired `search()` to `GET /api/v1/market/instruments?query=...`.
  - Wired `getWatchlist()`, `addToWatchlist()`, and `removeFromWatchlist()` to `/api/v1/watchlists` and `/api/v1/watchlists/{id}/items/{symbol}`, auto-creating a default `"My Watchlist"` when the user has none.
- `frontend_flutter/lib/features/market/presentation/market_page.dart`
  - Added optional `LocalSession? session`, `MarketService? service`, and `http.Client? client` parameters and `_initService()` wiring `session.getBearerToken()`.
  - Loaded initial watchlist symbols dynamically on init instead of hardcoding `{'AAPL'}`.
  - Added `mounted` guards and graceful error handling (including `SnackBar` feedback if adding to watchlist fails).
- `frontend_flutter/lib/features/market/presentation/watchlist_page.dart`
  - Added optional `LocalSession? session`, `MarketService? service`, and `http.Client? client` parameters and `_initService()`.
  - Added `mounted` guards and graceful error handling on item removal.

### Updated & Added Test Files
- `frontend_flutter/test/market_service_test.dart`: Covers fixture mode, HTTP API mode with `MockClient` (`search`, `getWatchlist` auto-create, `addToWatchlist`, `removeFromWatchlist`), fail-closed `UNAUTHENTICATED` check, `403 FORBIDDEN` propagation, and model `fromJson` parsing.
- `frontend_flutter/test/market_page_test.dart`: Covers validation, empty state, quote freshness, provider-outage state, production API search, and API search error banner.
- `frontend_flutter/test/watchlist_page_test.dart`: Covers loading, loaded, empty, remove item, production API CRUD, and 403 error state.
- `frontend_flutter/test/market_watchlist_session_auth_test.dart`: Verifies `MarketPage` and `WatchlistPage` attach `Authorization: Bearer <token>` from `LocalSession` and fail closed without sending HTTP when unauthenticated.

---

## 5. Verification Status
- **Local Environment:** Flutter SDK is not installed in the local development environment; local `flutter analyze` / `flutter test` execution was not available.
- **CI Verification:** Automated verification runs via GitHub Actions workflow `.github/workflows/frontend-flutter-quality.yml` (`flutter analyze --fatal-infos` and `flutter test`) on the PR targeting `dev`.
