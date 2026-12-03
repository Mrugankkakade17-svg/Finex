# S6-PA01 News and ticker sentiment routes

## Delivered

- Added public, user-independent `GET /api/v1/news` and
  `GET /api/v1/news/tickers/{ticker}/sentiment` read routes.
- Both routes support bounded page/page-size pagination, ticker and label
  filtering, stable ordering, and empty-page responses.
- News results include source and publication time. Sentiment is read only from
  the latest informational score persisted by S6-MI01 and includes its model
  version, scoring time, and informational disclaimer.
- Database access is read-only and parameterized. PostgreSQL/configuration
  failures return an explicit `503`; no sentiment inference is run in an HTTP
  request.
- Registered the router and classified both routes in the explicit public
  access-policy inventory.

## Verification

Commands were run from `backend` unless stated otherwise.

| Command | Result |
| --- | --- |
| `python -m ruff check .` | Passed: `All checks passed!` |
| `python -m ruff format --check .` | Passed: `501 files already formatted` after formatting the new route tests. |
| `python -m pytest -q --no-cov tests\test_s6_pa01_news_routes.py` | Passed: `6 passed, 4 warnings` |
| `python -m pytest -q --no-cov tests\security\test_s8_li01_auth_matrix.py -k "test_every_route and news"` | Passed: `2 passed, 225 deselected` (anonymous, user A, user B, and admin access probes) |
| `python -m pytest -q --no-cov tests\security\test_s8_li01_auth_matrix.py::test_route_inventory_is_explicit_and_complete tests\test_s6_pa01_news_routes.py` | Passed before the access-matrix case was extended for unavailable PostgreSQL: `7 passed` |
| `git diff --check` | Passed |
| `python -m pytest -q` | Full suite executed before the final access-matrix adjustment: `4279 passed, 46 failed, 41 skipped, 2 xfailed, 2 xpassed`; coverage was `83.80%`. One failure was the now-updated route inventory assertion; the other 45 failures were in existing launcher tests. Focused route and access-matrix tests passed after the adjustment. |

When the backend is configured without PostgreSQL, the public news endpoints
return `503 News data is unavailable`; the access matrix accepts this expected
unavailable state as well as a successful response when the database is
available.
