# S8-PA01: Market and analytics load/latency check

## Scope

This check measures the existing public market instrument search and exchange
calendar routes and deterministic suitability allocation analytics. It also
measures the authenticated portfolio analytics route when an operator supplies
a portfolio ID and bearer token. It does not change API contracts or storage.
No numeric latency or throughput target was supplied, so the report records
observed values without declaring an assumed SLA.

## Run

Start the backend using the repository's supported local command, then run from
the repository root:

```powershell
python backend/s8_pa01_benchmark.py --duration-seconds 10 --concurrency 4 --output docs/evidence/s8_pa01_measurements.json
```

To include portfolio analytics, set `FINEX_BENCHMARK_PORTFOLIO_ID` and
`FINEX_BENCHMARK_BEARER_TOKEN` in the shell. The token is sent only as an
Authorization header and is never written to the JSON report. When a bearer
token is configured, non-loopback targets must use HTTPS; HTTP remains
available for loopback testing. The probe is bounded to 300 seconds, 64
concurrent requests, and 250 requests per route;
defaults are 10 seconds, four concurrent requests, and 200 requests per route.
Each route runs separately after a short warm-up. The default cap keeps the
default run below the API's default per-client rate limit across all selected
routes; increase it only when the target environment's limit permits.
The benchmark does not follow redirects, so an authenticated request cannot
forward its bearer token to a redirect target. Redirect responses are recorded
as their returned HTTP status.

## Recorded metrics

The JSON report contains request count, successful and failed requests, error
rate, requests per second, HTTP status counts, and min/mean/p50/p95/p99/max
latency for each route. Connection failures are reported by exception type
without response bodies or credentials.

## Local measurement

Recorded at `2026-12-02T13:39:46Z` against a loopback Uvicorn process on Windows
10 (AMD64), Python 3.11.3. The market instrument route fell back to the bundled
catalogue because Databricks credentials were not configured; these results
therefore describe the local fallback path, not a provisioned market warehouse.

| Route | Requests | Success/error | Requests/sec | Mean latency | p95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Market instrument search | 80 | 80 / 0 | 7.93 | 503.167 ms | 767.976 ms |
| NSE market calendar | 200 | 200 / 0 | 269.94 | 14.421 ms | 28.358 ms |
| Conservative suitability allocation | 200 | 200 / 0 | 218.69 | 17.984 ms | 35.507 ms |

All measured responses were HTTP 200. The authenticated portfolio analytics
route was skipped because no benchmark portfolio and bearer token were
configured. The full per-request aggregates and run configuration are saved in
[`s8_pa01_measurements.json`](s8_pa01_measurements.json).

## Verification

Unit coverage for percentile calculation, error accounting, throughput,
authenticated-route selection, and authenticated transport validation is in
`backend/tests/unit/test_s8_pa01_benchmark.py`.
Run it from the repository root with:

```powershell
backend/.venv/Scripts/python.exe -m pytest -q backend/tests/unit/test_s8_pa01_benchmark.py
```

The benchmark unit tests passed (15 tests), including a two-server regression
that confirms an Authorization header is not forwarded when an authenticated
request receives a redirect. After merging current `dev`, the focused
benchmark and S8 rehearsal unit/integration tests passed (29 tests), and the
rehearsal tests verify the current Alembic head (`s7pa02_mi01_merge`). Full
backend Ruff lint and format checks passed (501 files formatted). The complete
local backend suite before the dev merge reported 4,061 passed, 38
skipped, and 45 failed on this Windows/Python 3.11 run. Two failures were stale
S8 Alembic-head assertions; those were updated, and the focused benchmark plus
S8 migration tests passed in that run (22 tests). Other failures were in
existing native launcher and S2/S3 evidence-validation tests. Measurements
are environment-specific and should be compared only with a later run under
the same configuration and test data.
