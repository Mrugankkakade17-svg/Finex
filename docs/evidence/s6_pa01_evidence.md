# S6-PA01 News and ticker sentiment routes

## Delivered

- Added public, user-independent `GET /api/v1/news` and
  `GET /api/v1/news/tickers/{ticker}/sentiment` read routes in
  `backend/app/routers/news.py`.
- Both routes support bounded page/page-size pagination (`page` in `[1, 10000]`,
  `page_size` in `[1, 100]`), ticker and sentiment-label filtering, deterministic
  ordering (`ORDER BY a.published_at DESC, a.article_id ASC`), and empty-page
  responses.
- News results include source and publication time. Sentiment is read only from
  the latest informational score (`is_informational IS TRUE`) persisted in
  `finex.sentiment_scores` with tie-breaking that prefers `finbert:*` over
  `lexicon:*` when `scored_at` ties, plus model version, scoring time, and
  informational disclaimer.
- Ticker filtering matches `finex.news_articles.ticker` as well as
  `finex.sentiment_scores.ticker` when `news_articles.ticker IS NULL` (per
  S6-MR02 ingestion behavior), returning non-duplicated articles with
  `COALESCE(a.ticker, latest.ticker) AS ticker` using index-friendly predicates
  against `ix_news_articles_ticker_published_at` and
  `ix_sentiment_scores_ticker_scored_at`.
- Database connections enforce a bounded `connect_timeout=5`. PostgreSQL and
  configuration failures (`sqlite` persistence, blank `app_database_url`, invalid
  DSN, connection timeout/operational outage) return an explicit HTTP `503`.
- Registered both routes in the explicit public access-policy inventory and
  replaced the `503` exemption in `tests/security/test_s8_li01_auth_matrix.py`
  with a deterministic in-memory `MatrixNewsStore` dependency override proving
  HTTP `200` and identical responses across `anonymous`, `user_a`, `user_b`, and
  `admin`.

## Verification (Latest Local Run)

Commands were run from `backend` on branch `feature/s6-pa01` using the
project Python 3.13 virtual environment (`backend/.venv/Scripts/python.exe`).

| Command / Check | Result |
| --- | --- |
| `python -m ruff check .` | Passed: `All checks passed!` |
| `python -m ruff format --check .` | Passed: `501 files already formatted` |
| `python -m mypy app/routers/news.py` | Passed: `Success: no issues found in 1 source file` |
| `python -m pytest tests/test_s6_pa01_news_routes.py -v --no-cov` | `22 passed, 1 skipped` (`test_news_routes_and_read_store_against_real_postgres` skipped locally because `DATABASE_URL`/PostgreSQL is not running locally; covers FakeNewsStore real filtering/sorting/pagination, `sentiment=None`, empty pages, invalid 422 bounds, `is_informational`, `get_news_store` config checks, `503` timeout/outage, FinBERT tie-break SQL, `NULL` article ticker SQL, `connect_timeout=5`, and `user_a`/`user_b` parity) |
| `python -m pytest tests/security/test_s8_li01_auth_matrix.py -q --no-cov` | Passed: `228 passed` (`0` skipped; includes route inventory check and HTTP `200` public access parity across `anonymous`, `user_a`, `user_b`, `admin` for both `/api/v1/news` and `/api/v1/news/tickers/AAPL/sentiment`) |
| `python -m pytest -m "not postgres" -q` (local full non-postgres suite) | `INTERRUPTED/INCOMPLETE` at `64%` (`0` failures observed prior to manual interruption due to Windows execution time; not counted as full pass) |
| Local PostgreSQL integration (`@pytest.mark.postgres`) | `NOT VERIFIED` locally (PostgreSQL service and Docker Desktop daemon are unavailable on the local workstation; scheduled to execute in GitHub Actions `Backend Postgres Tests / Pytest Postgres (pgvector:pg16)` on push) |
| `git diff --check` | Passed (exit code `0`) |
